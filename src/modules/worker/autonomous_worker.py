"""Autonomous background worker executing price evaluations, plan lifecycle tracking,
and periodic AI forecasting with dynamic settings stored in database."""
import asyncio
import time
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional, List
import httpx
from sqlalchemy import select, desc

from src.core.logging import get_logger
from src.database.session import async_session_factory
from src.database.models import MemeSocialSignal, MarketIntelligenceArticle
from src.modules.settings.service import TradeSettingsService
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.advisory.service import AdvisoryService
from src.modules.risk.circuit_breaker import circuit_breaker
from src.modules.risk.macro_sensor import macro_sensor
from src.modules.reporting.service import daily_report_service
from src.modules.security.anti_rug import AntiRugSecurityService
from src.modules.telegram.router import telegram_service

logger = get_logger("autonomous_worker")


class AutonomousTradingWorker:
    """Continuous background worker managing automated plan evaluations and periodic forecast synthesis."""

    def __init__(self):
        self._is_running = False
        self._scan_task: Optional[asyncio.Task] = None
        self._predict_task: Optional[asyncio.Task] = None
        self._radar_task: Optional[asyncio.Task] = None
        self._report_task: Optional[asyncio.Task] = None
        self.advisory_service = AdvisoryService()

        # Cooldown tracker (symbol -> timestamp) to avoid re-alerting within cooldown window (e.g. 2 hours)
        self._alert_cooldown_tracker: Dict[str, float] = {}
        # Last alerted price tracker to prevent re-alerting identical setups when price hasn't moved (<2%)
        self._last_alerted_prices: Dict[str, float] = {}
        # Track last notified circuit breaker state to avoid broadcast spam
        self._last_cb_notified_resumes_at: Optional[str] = None
        # Track last announced daily report date to avoid duplicate daily broadcast
        self._last_announced_report_date: Optional[str] = None
        # Track last daily LLM bucket allocation date
        self._last_llm_allocation_date: Optional[str] = None
        # Track consecutive live-price fetch failures per symbol (auto-exit after 3 consecutive failures)
        self._price_fail_streaks: Dict[str, int] = {}
        # Last evaluation time per symbol, for the traded range (1s candles) since the previous scan
        self._last_scan_at: Dict[str, datetime] = {}
        self._last_macro_scan_at: Dict[str, datetime] = {}
        # In-memory buffer storing recent broadcasted alerts for UI display and REST API
        self.recent_broadcasted_alerts: List[Dict[str, Any]] = []

        # Default fallback intervals (in seconds)
        self.default_scan_interval = 30  # Scan open plans every 30 seconds
        self.default_predict_interval = 300  # Generate fresh plans every 5 minutes (300s)
        self.default_radar_interval = 60  # Scan for new market opportunities every 60 seconds

    async def _get_worker_setting(self, key: str, default_val: Any) -> Any:
        """Fetch dynamic interval configuration from database trade_settings."""
        try:
            async with async_session_factory() as session:
                settings_service = TradeSettingsService(session=session)
                val = await settings_service.get_setting(key)
                if val is not None:
                    return val
        except Exception as exc:
            logger.debug("worker_setting_fetch_fallback", key=key, error=str(exc))
        return default_val

    def _upsert_recent_alert(self, alert_record: Dict[str, Any]):
        """Upsert alert record by symbol so 1 coin only has 1 active alert on the Dashboard."""
        sym = alert_record.get("symbol")
        existing_idx = None
        for idx, a in enumerate(self.recent_broadcasted_alerts):
            if a.get("symbol") == sym:
                existing_idx = idx
                break

        if existing_idx is not None:
            # Modify existing alert in-place rather than creating duplicate
            old_alert = self.recent_broadcasted_alerts.pop(existing_idx)
            old_alert.update(alert_record)
            old_alert["is_updated"] = True
            self.recent_broadcasted_alerts.insert(0, old_alert)
            logger.info("opportunity_radar_alert_modified_in_place", symbol=sym)
        else:
            self.recent_broadcasted_alerts.insert(0, alert_record)

        if len(self.recent_broadcasted_alerts) > 30:
            self.recent_broadcasted_alerts.pop()

    async def start(self):
        """Start the autonomous worker tasks."""
        if self._is_running:
            logger.warning("autonomous_worker_already_running")
            return

        self._is_running = True
        logger.info("autonomous_trading_worker_started")
        self._scan_task = asyncio.create_task(self._run_price_and_plan_monitor_loop())
        self._predict_task = asyncio.create_task(self._run_periodic_prediction_loop())
        self._radar_task = asyncio.create_task(self._run_market_opportunity_radar_loop())
        self._report_task = asyncio.create_task(self._run_daily_report_evaluation_loop())
        self._macro_news_task = asyncio.create_task(self._run_macro_news_loop())
        self._feeds_task = asyncio.create_task(self._run_market_feeds_loop())
        self._reconcile_task = asyncio.create_task(self._run_live_reconciliation_loop())

    def stop(self):
        """Stop worker tasks."""
        self._is_running = False
        if self._scan_task:
            self._scan_task.cancel()
        if self._predict_task:
            self._predict_task.cancel()
        if self._radar_task:
            self._radar_task.cancel()
        if self._report_task:
            self._report_task.cancel()
        if getattr(self, "_macro_news_task", None):
            self._macro_news_task.cancel()
        if getattr(self, "_feeds_task", None):
            self._feeds_task.cancel()
        if getattr(self, "_reconcile_task", None):
            self._reconcile_task.cancel()
        logger.info("autonomous_trading_worker_stopped")

    async def _run_live_reconciliation_loop(self):
        """Loop 7: live reconciliation every 30s (no-op unless CANARY / FULL_LIVE with a live-enabled account)."""
        logger.info("worker_live_reconciliation_loop_active")
        await asyncio.sleep(25)
        while self._is_running:
            try:
                from src.modules.execution.reconciliation import reconcile_all
                async with async_session_factory() as session:
                    await reconcile_all(session)
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("worker_live_reconciliation_error", error=str(exc))
                await asyncio.sleep(60)

    async def _run_market_feeds_loop(self):
        """Loop 6: real news (5 min), exchange wallet flows (10 min) and ETF flows (6 h)."""
        logger.info("worker_market_feeds_loop_active")
        await asyncio.sleep(30)
        last = {"news": 0.0, "onchain": 0.0, "etf": 0.0}
        every = {"news": 300, "onchain": 600, "etf": 6 * 3600}
        while self._is_running:
            try:
                import time as _time
                from src.modules.scraper.service import ScraperService

                now_ts = _time.time()
                due = {k: now_ts - last[k] >= every[k] for k in last}
                if any(due.values()):
                    async with async_session_factory() as session:
                        await ScraperService(session=session).refresh_market_feeds(**due)
                    for k, is_due in due.items():
                        if is_due:
                            last[k] = now_ts
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("worker_market_feeds_loop_error", error=str(exc))
                await asyncio.sleep(120)

    async def _traded_range_since(self, symbol: str, since: Optional[datetime], until: datetime) -> tuple:
        """(low, high) traded between `since` and `until` from Binance 1s candles; (None, None) when unknown."""
        if since is None or symbol.startswith("$"):
            return None, None
        seconds = int((until - since).total_seconds())
        if seconds <= 0:
            return None, None
        seconds = min(seconds, 900)  # cap to 15 minutes of 1s candles (one request)
        try:
            candles = await self.advisory_service.market.fetch_historical_candles(
                symbol, timeframe="1s", limit=seconds + 2, start_time=until - timedelta(seconds=seconds)
            )
        except Exception:
            return None, None
        if not candles:
            return None, None
        return min(c.low for c in candles), max(c.high for c in candles)

    async def _evaluate_macro_news_plans(self, session) -> bool:
        """Evaluate open MACRO_NEWS plans with live price + touched range. Returns True if any are open."""
        from src.database.models import TrackedTradingPlan as _TTP
        from sqlalchemy import select as _select

        open_plans = (await session.execute(
            _select(_TTP).where(_TTP.execution_strategy == "MACRO_NEWS",
                                _TTP.status.in_(["WAITING_ENTRY", "ACTIVE", "TP1_PARTIAL"]))
        )).scalars().all()
        if not open_plans:
            return False
        service = PlanTrackingService(session=session)
        for sym in sorted({pl.symbol for pl in open_plans}):
            price = await self._fetch_live_price_with_retry(sym, max_retries=2)
            if not price or price <= 0:
                continue
            scan_now = datetime.now(timezone.utc)
            low, high = await self._traded_range_since(sym, self._last_macro_scan_at.get(sym), scan_now)
            self._last_macro_scan_at[sym] = scan_now
            updated = await service.update_plans_with_market_price(
                sym, float(price), price_low=low, price_high=high, include_strategies=["MACRO_NEWS"]
            )
            for pl in updated or []:
                if pl.status not in ("WAITING_ENTRY", "ACTIVE"):
                    try:
                        await self._notify_plan_outcome_telegram(pl)
                    except Exception:
                        pass
        return True

    async def _run_macro_news_loop(self):
        """Loop 5: refresh the real macro calendar hourly and run the MACRO_NEWS strategy every 20s."""
        logger.info("worker_macro_news_loop_active")
        await asyncio.sleep(20)
        last_calendar_refresh = 0.0
        while self._is_running:
            try:
                import time as _time
                from src.modules.scraper.service import ScraperService
                from src.modules.strategies.macro_news import MacroNewsStrategy

                from datetime import timedelta as _td
                from src.modules.risk.macro_sensor import MacroVolatilitySensor
                from src.modules.strategies.macro_actuals import poll_actual_values

                near_release = False
                async with async_session_factory() as session:
                    if _time.time() - last_calendar_refresh >= 3600:
                        await ScraperService(session=session).refresh_macro_calendar()
                        last_calendar_refresh = _time.time()
                    # Official actual values (BLS / BEA / Fed) around release time, then the strategy decides
                    await poll_actual_values(session)
                    plan = await MacroNewsStrategy(session).run_once()
                    if plan is not None:
                        logger.info("worker_macro_news_plan_submitted", plan_code=plan.plan_code, direction=plan.direction)
                    now_utc = datetime.now(timezone.utc)
                    near_release = bool(await MacroVolatilitySensor.usd_high_impact_events(
                        session, now_utc - _td(minutes=25), now_utc + _td(minutes=6)))
                    # Open MACRO_NEWS plans (entry retest, 1R partial, 60m time stop) are managed here every 5s
                    macro_open = await self._evaluate_macro_news_plans(session)
                # 5s while a news trade is open, 10s around releases, otherwise 20s
                await asyncio.sleep(5 if macro_open else (10 if near_release else 20))
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("worker_macro_news_loop_error", error=str(exc))
                await asyncio.sleep(30)

    async def _run_daily_report_evaluation_loop(self):
        """Loop 4: Periodically evaluate yesterday's trades (1-day post-mortem), write report & notify."""
        logger.info("worker_daily_report_loop_active")
        # Initial delay on boot
        await asyncio.sleep(15)

        while self._is_running:
            try:
                yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
                async with async_session_factory() as session:
                    from src.modules.settings.service import TradeSettingsService
                    persisted_date = await TradeSettingsService.get_setting(session, "LAST_ANNOUNCED_DAILY_REPORT_DATE")
                    if persisted_date == yesterday:
                        self._last_announced_report_date = yesterday
                    else:
                        report = await daily_report_service.generate_daily_report(session, yesterday)
                        if report["total_trades"] > 0 and self._last_announced_report_date != yesterday:
                            self._last_announced_report_date = yesterday
                            await TradeSettingsService.set_setting(session, "LAST_ANNOUNCED_DAILY_REPORT_DATE", yesterday)
                            pnl_sign = "+" if report["total_pnl_pct"] >= 0 else ""
                            tg_msg = (
                                f"📊 <b>[BÁO CÁO TỔNG KẾT HIỆU SUẤT LỆNH SAU 1 NGÀY: {yesterday}]</b> 📊\n"
                                f"━━━━━━━━━━━━━━━━━━━━\n"
                                f"• Tổng số lệnh đã đặt: <b>{report['total_trades']}</b>\n"
                                f"• Kết quả: 🟢 <b>{report['winning_trades']} Lời</b> | 🔴 <b>{report['losing_trades']} Lỗ</b> | ⏳ <b>{report['pending_trades']} Đang chạy</b>\n"
                                f"• Tỷ lệ thắng (Win Rate): <b>{report['win_rate_pct']}%</b>\n"
                                f"• Tổng Lãi/Lỗ ròng: <b>{pnl_sign}{report['total_pnl_pct']:.2f}%</b>\n"
                                f"━━━━━━━━━━━━━━━━━━━━\n"
                                f"👉 <i>Đăng nhập Web Dashboard để xem chi tiết từng lệnh và nhận xét mô hình!</i>"
                            )
                            await telegram_service.broadcast_alert(tg_msg)
                            logger.info("worker_daily_report_broadcasted", date=yesterday)

                # Sleep 2 hours before checking again
                await asyncio.sleep(7200)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("worker_daily_report_error", error=str(exc))
                await asyncio.sleep(600)

    async def _run_price_and_plan_monitor_loop(self):
        """Loop 1: Continuously fetch live market prices and evaluate active/waiting plans."""
        logger.info("worker_price_monitor_loop_active")
        while self._is_running:
            try:
                # Check if worker is enabled in settings
                enabled = await self._get_worker_setting("worker.enabled", "true")
                if str(enabled).lower() in ["true", "1", "yes"]:
                    await self._evaluate_open_plans()

                # Dynamic scan interval (default 30s)
                interval_sec = int(float(await self._get_worker_setting("worker.scan_interval_seconds", self.default_scan_interval)))
                await asyncio.sleep(max(interval_sec, 5))
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("worker_price_monitor_error", error=str(exc))
                await asyncio.sleep(10)

    async def _run_periodic_prediction_loop(self):
        """Loop 2: Periodically analyze watchlist coins, formulate dual-scenarios, and register plans."""
        logger.info("worker_prediction_loop_active")
        # Initial small delay on boot
        await asyncio.sleep(5)

        while self._is_running:
            try:
                enabled = await self._get_worker_setting("worker.enabled", "true")
                auto_predict = await self._get_worker_setting("worker.auto_predict_enabled", "true")

                if str(enabled).lower() in ["true", "1", "yes"] and str(auto_predict).lower() in ["true", "1", "yes"]:
                    await self._generate_periodic_plans()

                # Dynamic prediction interval (default 5 minutes)
                interval_min = float(await self._get_worker_setting("worker.prediction_interval_minutes", 5.0))
                interval_sec = max(int(interval_min * 60), 60)
                await asyncio.sleep(interval_sec)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("worker_periodic_prediction_error", error=str(exc))
                await asyncio.sleep(30)

    async def _run_market_opportunity_radar_loop(self):
        """Loop 3: Continuously scans for high-conviction investment opportunities (Meme Breakouts & Whale Flows) and alerts the user."""
        logger.info("worker_opportunity_radar_loop_active")
        # Initial small delay to let scraper/db initialize
        await asyncio.sleep(6)

        while self._is_running:
            try:
                enabled = await self._get_worker_setting("worker.enabled", "true")
                radar_enabled = await self._get_worker_setting("worker.radar_enabled", "true")

                if str(enabled).lower() in ["true", "1", "yes"] and str(radar_enabled).lower() in ["true", "1", "yes"]:
                    await self._scan_and_alert_market_opportunities()

                # Dynamic radar interval (default 60s)
                interval_sec = int(float(await self._get_worker_setting("worker.radar_interval_seconds", self.default_radar_interval)))
                await asyncio.sleep(max(interval_sec, 15))
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("worker_opportunity_radar_error", error=str(exc))
                await asyncio.sleep(20)

    async def _scan_and_alert_market_opportunities(self):
        """Evaluate fresh meme signals and onchain CEX flows, formulate plans, and send warnings."""
        now_ts = time.time()
        cooldown_seconds = 7200  # 2 hours cooldown per coin to avoid spam

        async with async_session_factory() as session:
            from src.modules.settings.service import TradeSettingsService
            import json as _json
            if not self._alert_cooldown_tracker:
                raw_cd = await TradeSettingsService.get_setting(session, "MEME_ALERT_COOLDOWNS")
                if raw_cd:
                    try:
                        loaded_cd = _json.loads(raw_cd)
                        if isinstance(loaded_cd, dict):
                            self._alert_cooldown_tracker.update({str(k): float(v) for k, v in loaded_cd.items()})
                    except Exception:
                        pass
            # Check Circuit Breaker gatekeeper before scanning and alerting
            can_trade, block_reason = await circuit_breaker.can_issue_new_trade(session)
            if not can_trade:
                logger.info("circuit_breaker_active_suppressing_opportunity_radar", reason=block_reason)
                return

            # Check Macro Volatility Storm Sensor (BTC flash crash & red news shield)
            btc_live = await self._fetch_live_price("BTC/USDT")
            macro_cond = await macro_sensor.check_macro_market_condition(session, btc_current_price=btc_live)
            if macro_cond.get("is_storm_active", False):
                logger.info("macro_storm_sensor_suppressing_opportunity_radar", reason=macro_cond.get("trip_reason"))
                return

            # 1. Scan Top Meme Breakout Tokens
            from src.modules.execution.paper_simulator import is_bucket_trading_enabled
            raw_buckets = await TradeSettingsService.get_setting(session, "ACCURACY_FILTER_BUCKETS")
            if raw_buckets is not None and not is_bucket_trading_enabled("MEMECOIN", raw_buckets):
                top_memes = []
                logger.info("opportunity_radar_meme_skipped_disabled_on_dashboard")
            else:
                stmt_meme = select(MemeSocialSignal).where(
                    MemeSocialSignal.is_high_value.is_(True),
                    MemeSocialSignal.hype_score >= 80,
                    MemeSocialSignal.contract_address.isnot(None),
                ).order_by(desc(MemeSocialSignal.detected_at)).limit(3)
                res_meme = await session.execute(stmt_meme)
                top_memes = res_meme.scalars().all()

            for m in top_memes:
                sym_key = f"MEME:{m.token_symbol.upper()}"
                last_alerted = self._alert_cooldown_tracker.get(sym_key, 0.0)
                if (now_ts - last_alerted) < cooldown_seconds:
                    continue  # Cooldown active

                try:
                    # 5-Lock Anti-Rug & Honeypot On-Chain Gatekeeper Check
                    anti_rug = AntiRugSecurityService(session)
                    audit = await anti_rug.audit_token(
                        symbol=m.token_symbol,
                        contract_address=m.contract_address,
                        network="solana",
                    )
                    if not audit.get("is_safe", False):
                        logger.warning(
                            "meme_radar_anti_rug_blocked_token",
                            symbol=m.token_symbol,
                            score=audit.get("safety_score"),
                            status=audit.get("status"),
                            flags=audit.get("risk_flags"),
                        )
                        continue

                    live_meme_px = await self._fetch_live_price_with_retry(
                        m.token_symbol,
                        contract_address=m.contract_address,
                        max_retries=3,
                    )
                    if not live_meme_px or live_meme_px <= 0:
                        logger.warning(
                            "meme_radar_skipped_no_live_data_after_retries",
                            symbol=m.token_symbol,
                            contract_address=m.contract_address,
                        )
                        continue

                    plan = await self.advisory_service.generate_investment_plan(
                        symbol=m.token_symbol,
                        asset_class="MEME_COIN",
                        contract_address=m.contract_address,
                        session=session,
                    )

                    curr_price = float(plan.get("current_price", 0.0))
                    if curr_price <= 0:
                        continue
                    # Prevent re-alerting identical setup if price moved less than 2%
                    last_price = self._last_alerted_prices.get(sym_key)
                    if last_price and last_price > 0:
                        delta_pct = abs(curr_price - last_price) / last_price * 100.0
                        if delta_pct < 2.0:
                            logger.info(
                                "opportunity_radar_meme_skipped_price_unchanged",
                                symbol=m.token_symbol,
                                delta_pct=delta_pct,
                            )
                            continue

                    # Submit hunted meme signal as a TrackedTradingPlan (same pipeline as Watchlist)
                    from src.modules.execution.paper_simulator import MAINSTREAM_BASE_TICKERS
                    plan_service = PlanTrackingService(session=session)
                    meme_sym = str(plan.get("symbol") or m.token_symbol).upper()
                    meme_base = meme_sym.replace("$", "").split("/")[0].strip().upper()
                    if meme_base in MAINSTREAM_BASE_TICKERS:
                        logger.info("meme_radar_skipped_mainstream_coin", signal=m.token_symbol, resolved_symbol=meme_sym)
                        continue
                    meme_dir = str(plan.get("direction") or "BULLISH").upper()
                    meme_alloc = float(plan.get("suggested_allocation_pct", 5.0))
                    meme_rr = float(plan.get("risk_reward_ratio", 2.0))
                    allowed, _ = await plan_service.evaluate_capital_and_replace_if_needed(
                        symbol=meme_sym,
                        direction=meme_dir,
                        asset_class="MEME_COIN",
                        execution_strategy="FAST_SNIPING",
                        allocation_pct=meme_alloc,
                        initial_price=curr_price,
                        entry_low=float(plan["entry_low"]),
                        entry_high=float(plan["entry_high"]),
                        stop_loss=float(plan["stop_loss"]),
                        risk_reward_ratio=meme_rr,
                        take_profit_1=float(plan["take_profit_1"]),
                    )
                    entered_immediately = False
                    if allowed:
                        created_plan = await plan_service.create_plan(
                            symbol=meme_sym,
                            title=f"Radar Meme Hype {meme_sym} ({m.hype_score}/100)",
                            initial_price=curr_price,
                            entry_low=float(plan["entry_low"]),
                            entry_high=float(plan["entry_high"]),
                            take_profit_1=float(plan["take_profit_1"]),
                            take_profit_2=float(plan["take_profit_2"]) if plan.get("take_profit_2") else None,
                            take_profit_3=float(plan["take_profit_3"]) if plan.get("take_profit_3") else None,
                            stop_loss=float(plan["stop_loss"]),
                            invalidation_price=float(plan.get("invalidation_price") or plan["stop_loss"]),
                            direction=meme_dir,
                            timeframe="15m",
                            expires_in_hours=12.0,
                            risk_reward_ratio=meme_rr,
                            thesis=plan.get("bullish_thesis") or f"Săn meme theo tin/hype ({m.hype_score}/100 từ {m.source_platform})",
                            technical_reason=plan.get("technical_reason"),
                            sentiment_reason=plan.get("sentiment_reason"),
                            news_catalyst_reason=f"Hype Score {m.hype_score}/100 (+{m.velocity_pct}% vol) trên {m.source_platform}",
                            news_sources_cited=str(m.source_platform or "MemeSocialRadar"),
                            asset_class="MEME_COIN",
                            execution_strategy="FAST_SNIPING",
                            allocation_pct=meme_alloc,
                            meme_hype_context=f"Contract: {m.contract_address} | Network: {m.network} | Hype: {m.hype_score}/100",
                        )

                        # Vào lệnh luôn nếu meme có dự báo có khả năng sinh lời (BULLISH, R:R >= 2.0, an toàn On-chain)
                        # CHỈ đánh dấu ACTIVE nếu PaperTradingSimulator thực sự mở được vị thế (không vượt trần vị thế / rủi ro)
                        if meme_dir == "BULLISH" and meme_rr >= 2.0 and audit.get("is_safe", False):
                            # Resting post-only entry right away (maker, never chases); fills when price touches it
                            from src.modules.execution.backend import get_execution_backend
                            backend = get_execution_backend(session)
                            paper_pos = None
                            allowed, _gate_reason = await backend.entries_allowed(created_plan)
                            if allowed:
                                await backend.place_entry_orders(created_plan, curr_price)
                                paper_pos = await backend.sync_entry_orders(created_plan, curr_price)
                            if paper_pos:
                                created_plan.status = "ACTIVE"
                                created_plan.activated_at = datetime.now(timezone.utc)
                                created_plan.entry_executed_price = Decimal(str(round(float(paper_pos.entry_price or curr_price), 8)))
                                await session.commit()
                                entered_immediately = True
                                logger.info(
                                    "opportunity_radar_meme_auto_entered_immediately",
                                    symbol=meme_sym,
                                    price=float(created_plan.entry_executed_price),
                                    pos_id=paper_pos.id,
                                    allocated_usd=float(paper_pos.allocated_margin_usd),
                                )
                            else:
                                created_plan.status = "CANCELLED_RISK_CAP"
                                created_plan.prediction_result = "BLOCKED_BY_RISK_OR_SLOT_CAP"
                                created_plan.closed_at = datetime.now(timezone.utc)
                                await session.commit()
                                logger.info(
                                    "opportunity_radar_meme_blocked_by_risk_cap",
                                    symbol=meme_sym,
                                    plan_code=created_plan.plan_code,
                                )

                        logger.info("opportunity_radar_meme_plan_submitted", symbol=meme_sym, hype=m.hype_score, entered_immediately=entered_immediately)

                        alert_record = {
                            "id": f"alert_meme_{m.id}_{int(now_ts)}",
                            "symbol": plan["symbol"],
                            "token_name": plan.get("token_name") or m.token_name,
                            "action": plan.get("action", "BUY"),
                            "asset_class": "MEME",
                            "execution_strategy": "FAST_SNIPING",
                            "current_price": plan["current_price"],
                            "entry_range": f"${plan['entry_low']} - ${plan['entry_high']}",
                            "take_profit_1": plan["take_profit_1"],
                            "take_profit_2": plan.get("take_profit_2"),
                            "take_profit_3": plan.get("take_profit_3"),
                            "stop_loss": plan["stop_loss"],
                            "risk_reward_ratio": plan["risk_reward_ratio"],
                            "suggested_allocation_pct": plan["suggested_allocation_pct"],
                            "invalidation_condition": plan["invalidation_condition"],
                            "trigger_headline": f"Hype Score {m.hype_score}/100 từ {m.source_platform}",
                            "timestamp": datetime.now(timezone.utc).isoformat(),
                            "plan_payload": plan,
                        }

                        # Upsert to recent in-memory alerts by symbol (modifies existing alert if present)
                        self._upsert_recent_alert(alert_record)

                        # Record cooldown & price
                        self._alert_cooldown_tracker[sym_key] = now_ts
                        self._last_alerted_prices[sym_key] = curr_price

                        # Send Telegram Alert ONLY when plan was actually created/deployed
                        price_dec = 8 if plan["current_price"] < 0.001 else 6
                        exec_note = "⚡ <b>TRẠNG THÁI: ĐÃ TỰ ĐỘNG KHỚP LỆNH VÀO VỊ THẾ (FAST SNIPING ENTRY)!</b>\n\n" if entered_immediately else "⏳ <b>TRẠNG THÁI: ĐANG CHỜ KHỚP ENTRY (WAITING_ENTRY)</b>\n\n"
                        tg_msg = (
                            f"🚨 <b>[CẢNH BÁO TÍN HIỆU MEME ĐẦU TƯ: {plan['symbol']}]</b> 🐶 <b>[MEME]</b> 🚀\n\n"
                            f"{exec_note}"
                            f"• Tên token: <b>{m.token_name}</b> ({m.network})\n"
                            f"• Chiến lược: ⚡ <b>FAST SNIPING (MOONSHOT)</b>\n"
                            f"• Động lượng Hype: <b>{m.hype_score}/100</b> (+{m.velocity_pct}% volume)\n"
                            f"• Contract Address: <code>{m.contract_address}</code>\n"
                            f"• Giá Realtime: <b>${plan['current_price']:.{price_dec}f}</b>\n\n"
                            f"🎯 <b>KẾ HOẠCH ĐẦU TƯ & CHỐT LỜI ĐỀ XUẤT:</b>\n"
                            f"• Vùng gom Entry: <b>${plan['entry_low']} - ${plan['entry_high']}</b>\n"
                            f"• Chốt lời TP1 (+50%): <b>${plan['take_profit_1']}</b> <i>(Thu hồi vốn gốc)</i>\n"
                            f"• Chốt lời TP2 (2x): <b>${plan.get('take_profit_2')}</b>\n"
                            f"• Chốt lời TP3 (Moonbag): <b>${plan.get('take_profit_3')}</b>\n"
                            f"• Cắt lỗ cứng (SL): <b>${plan['stop_loss']}</b> (R:R 1:{plan['risk_reward_ratio']})\n"
                            f"• Phân bổ an toàn: <b>{plan['suggested_allocation_pct']}% NAV</b>\n\n"
                            f"🛡️ <i>Bảo vệ an toàn: 5-Lock Anti-Rug Sensor Passed (Điểm: {audit.get('safety_score', 85)}/100)</i>\n"
                            f"⚠️ <i>Điều kiện hủy kèo: {plan['invalidation_condition']}</i>\n\n"
                            f"👉 <i>Theo dõi trạng thái vị thế và lãi/lỗ trực tiếp trên Web Dashboard!</i>"
                        )
                        await telegram_service.broadcast_alert(tg_msg)
                        logger.info("opportunity_radar_meme_alerted", symbol=m.token_symbol, hype=m.hype_score)
                        try:
                            import json as _json
                            from src.modules.settings.service import TradeSettingsService
                            async with async_session_factory() as cd_sess:
                                pruned = {k: v for k, v in self._alert_cooldown_tracker.items() if (now_ts - v) < 86400}
                                await TradeSettingsService.set_setting(cd_sess, "MEME_ALERT_COOLDOWNS", _json.dumps(pruned))
                        except Exception:
                            pass
                    else:
                        logger.info("opportunity_radar_meme_blocked_by_capital_or_regime", symbol=meme_sym, hype=m.hype_score)

                except Exception as exc:
                    logger.warning("opportunity_radar_meme_failed", symbol=m.token_symbol, error=str(exc))

            # 2. Scan High-Impact On-chain CEX Whale Flows
            from src.integrations.market_data.feeds import real_feed_filter
            stmt_flow = select(MarketIntelligenceArticle).where(
                MarketIntelligenceArticle.category == "ONCHAIN_FLOW",
                MarketIntelligenceArticle.impact_level == "HIGH",
                real_feed_filter(),
            ).order_by(desc(MarketIntelligenceArticle.published_at)).limit(2)
            res_flow = await session.execute(stmt_flow)
            top_flows = res_flow.scalars().all()

            for flow in top_flows:
                flow_sym = flow.symbols_mentioned.split(",")[0].strip().upper() if flow.symbols_mentioned else "BTC"
                if flow_sym in ["USDT", "USDC", "USD", "DAI", "FDUSD"]:
                    flow_sym = "BTC"
                pair_sym = f"{flow_sym}/USDT" if not flow_sym.endswith("/USDT") else flow_sym
                # Cooldown tracked by pair_sym so 1 coin in a short timeframe is only alerted/updated once
                sym_key = f"FLOW:{pair_sym}"

                last_alerted = self._alert_cooldown_tracker.get(sym_key, 0.0)
                if (now_ts - last_alerted) < cooldown_seconds:
                    continue  # Cooldown active

                try:
                    plan = await self.advisory_service.generate_investment_plan(
                        symbol=pair_sym,
                        asset_class="MAINSTREAM_ALTCOIN",
                        session=session,
                    )

                    curr_price = float(plan.get("current_price", 0.0))
                    # Prevent re-alerting identical setup if price moved less than 2%
                    last_price = self._last_alerted_prices.get(sym_key)
                    if last_price and last_price > 0 and curr_price > 0:
                        delta_pct = abs(curr_price - last_price) / last_price * 100.0
                        if delta_pct < 2.0:
                            logger.info(
                                "opportunity_radar_flow_skipped_price_unchanged",
                                symbol=pair_sym,
                                delta_pct=delta_pct,
                            )
                            continue

                    alert_record = {
                        "id": f"alert_flow_{flow.id}_{int(now_ts)}",
                        "symbol": plan["symbol"],
                        "token_name": flow_sym,
                        "action": plan.get("action", "BUY"),
                        "asset_class": "MAINSTREAM",
                        "execution_strategy": plan.get("execution_strategy", "SWING_TRADE"),
                        "current_price": plan["current_price"],
                        "entry_range": f"${plan['entry_low']} - ${plan['entry_high']}",
                        "take_profit_1": plan["take_profit_1"],
                        "take_profit_2": plan.get("take_profit_2"),
                        "take_profit_3": plan.get("take_profit_3"),
                        "stop_loss": plan["stop_loss"],
                        "risk_reward_ratio": plan["risk_reward_ratio"],
                        "suggested_allocation_pct": plan["suggested_allocation_pct"],
                        "invalidation_condition": plan["invalidation_condition"],
                        "trigger_headline": flow.title,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "plan_payload": plan,
                    }

                    # Upsert to recent in-memory alerts by symbol (modifies existing alert if present)
                    self._upsert_recent_alert(alert_record)

                    self._alert_cooldown_tracker[sym_key] = now_ts
                    self._last_alerted_prices[sym_key] = curr_price
                    logger.info("opportunity_radar_flow_captured_dashboard_only", symbol=pair_sym, title=flow.title)

                except Exception as exc:
                    logger.warning("opportunity_radar_flow_failed", symbol=pair_sym, error=str(exc))

    async def _evaluate_open_plans(self):
        """Fetch current prices for tracked symbols and update execution, TP/SL, and Expiry."""
        async with async_session_factory() as session:
            service = PlanTrackingService(session=session)
            # Find symbols that currently have active or waiting plans
            all_open = await service.get_all_plans(status_filter="ACTIVE", limit=100)
            waiting = await service.get_all_plans(status_filter="WAITING_ENTRY", limit=100)
            symbols = list(set([p["symbol"] for p in all_open + waiting]))

            if not symbols:
                return

            from src.modules.quant.features import QuantFeatureEngine

            has_hit_sl = False
            failed_evals: List[tuple[str, int]] = []
            success_count = 0
            for sym in symbols:
                current_price = None
                trend_regime = None
                rsi_14 = None
                try:
                    candles = await self.advisory_service.market.fetch_historical_candles(sym, timeframe="1h", limit=30)
                    if candles:
                        feats = QuantFeatureEngine.extract_summary_features(candles)
                        current_price = float(feats.get("current_price", 0.0))
                        trend_regime = feats.get("market_regime")
                        rsi_14 = float(feats.get("rsi_14", 50.0))
                except Exception:
                    pass

                if not current_price or current_price <= 0:
                    current_price = await self._fetch_live_price_with_retry(sym, max_retries=3)

                if current_price and current_price > 0:
                    success_count += 1
                    self._price_fail_streaks[sym] = 0
                    scan_now = datetime.now(timezone.utc)
                    rng_low, rng_high = await self._traded_range_since(sym, self._last_scan_at.get(sym), scan_now)
                    self._last_scan_at[sym] = scan_now
                    updated = await service.update_plans_with_market_price(
                        sym,
                        current_price,
                        trend_regime=trend_regime,
                        rsi_14=rsi_14,
                        price_low=rng_low,
                        price_high=rng_high,
                        exclude_strategies=["MACRO_NEWS"],  # handled at 5s cadence by the macro-news loop
                    )
                    # Notify Telegram if any plan hit TP, SL, partial TP1, or exited/cancelled on trend reversal
                    for plan in updated:
                        if plan.status in ["HIT_TP1", "HIT_TP2", "HIT_TP1_TRAILING", "TP1_PARTIAL", "HIT_STOP_LOSS", "EARLY_EXIT_REVERSAL", "CANCELLED_TREND_REVERSAL"]:
                            await self._notify_plan_outcome_telegram(plan)
                            if plan.status == "HIT_STOP_LOSS":
                                has_hit_sl = True
                else:
                    streak = self._price_fail_streaks.get(sym, 0) + 1
                    self._price_fail_streaks[sym] = streak
                    failed_evals.append((sym, streak))
                    logger.warning(
                        "plan_price_fetch_failed_after_3_retries",
                        symbol=sym,
                        consecutive_failures=streak,
                    )

            # Broad API congestion guard (e.g. during high-impact news):
            # If >=2 symbols failed AND >=50% of symbols failed (or BTC/USDT failed), do NOT panic-close ACTIVE positions.
            if failed_evals:
                btc_failed = any("BTC" in s for s, _ in failed_evals)
                is_broad_congestion = len(failed_evals) >= 2 and (btc_failed or len(failed_evals) >= max(2, len(symbols) * 0.5))
                if is_broad_congestion:
                    logger.warning(
                        "broad_api_congestion_detected_preserving_active_positions",
                        failed_count=len(failed_evals),
                        total_symbols=len(symbols),
                        success_count=success_count,
                    )
                    await telegram_service.notify_system_error(
                        "MARKET_API_CONGESTION",
                        f"Nghẽn API giá thị trường ({len(failed_evals)}/{len(symbols)} coin lỗi): giữ nguyên các vị thế đang mở.",
                        cooldown_seconds=300,
                    )
                    # Cap streaks below 3 so congestion doesn't accumulate into a mass false-exit
                    for sym, _ in failed_evals:
                        self._price_fail_streaks[sym] = min(self._price_fail_streaks.get(sym, 1), 2)
                else:
                    for sym, streak in failed_evals:
                        if streak >= 3:
                            sym_plans = [p for p in (all_open + waiting) if p.get("symbol") == sym]
                            closed_codes = []
                            for p in sym_plans:
                                try:
                                    safe_exit = float(p.get("entry_executed_price") or p.get("initial_price") or 0.0)
                                    res = await service.manual_close_plan(
                                        plan_id=int(p["id"]),
                                        exit_price=safe_exit if safe_exit > 0 else None,
                                        reason="DATA_FEED_UNAVAILABLE_3X",
                                    )
                                    if res.get("success"):
                                        closed_codes.append(p.get("plan_code") or str(p["id"]))
                                except Exception as close_exc:
                                    logger.error("auto_exit_no_data_failed", symbol=sym, plan_id=p.get("id"), error=str(close_exc))
                            self._price_fail_streaks[sym] = 0
                            if closed_codes:
                                logger.warning("auto_exited_plans_no_data_3x", symbol=sym, plans=closed_codes)
                                try:
                                    await telegram_service.broadcast_alert(
                                        f"⚠️ <b>[BẢO VỆ VỐN - MẤT DỮ LIỆU GIÁ 3 LẦN LIÊN TIẾP]</b>\n"
                                        f"• Coin: <b>{sym}</b>\n"
                                        f"• Hành động: Đã tự động thoát/hủy an toàn {len(closed_codes)} lệnh ({', '.join(closed_codes)}) do mất feed giá cục bộ 3 chu kỳ liên tiếp (các coin khác vẫn bình thường)."
                                    )
                                except Exception:
                                    pass

            # If any plan hit Stop Loss, evaluate market health & trigger circuit breaker alert if tripped
            if has_hit_sl:
                try:
                    health = await circuit_breaker.evaluate_market_health(session)
                    if health["is_paused"] and health.get("resumes_at") != self._last_cb_notified_resumes_at:
                        self._last_cb_notified_resumes_at = health.get("resumes_at")
                        cb_msg = (
                            f"🚨 <b>[CẢNH BÁO BẢO VỆ TÀI KHOẢN - CIRCUIT BREAKER ĐÃ KÍCH HOẠT]</b> 🛑\n\n"
                            f"• Lý do: <b>{health['trip_reason']}</b>\n"
                            f"• Chuỗi thua gần nhất: <b>{health['consecutive_sl']} SL liên tiếp</b> (24h qua: {health['daily_sl_count']} SL)\n"
                            f"• Tỷ lệ thắng 10 lệnh gần nhất: <b>{health['recent_winrate_pct']}%</b>\n"
                            f"• Thời gian tạm ngừng mở lệnh: <b>{health['remaining_cooldown_minutes']} phút</b>\n\n"
                            f"🛡️ <i>Hệ thống tự động chuyển sang chế độ phòng thủ. Sẽ không phát tín hiệu mua mới cho đến khi cooldown kết thúc.</i>\n"
                            f"👉 <i>Admin có thể kiểm tra qua <code>/cb</code> hoặc gỡ bỏ sớm qua <code>/cb reset</code>.</i>"
                        )
                        await telegram_service.broadcast_alert(cb_msg)
                        logger.warning("circuit_breaker_alert_broadcasted", health=health)
                except Exception as cb_err:
                    logger.warning("circuit_breaker_evaluation_failed", error=str(cb_err))

    @staticmethod
    def resolve_weights_for_regime(regime: str) -> Dict[str, float]:
        """Return normalized bucket slot/capital weights for a given daily market regime."""
        r = (regime or "BALANCED").upper()
        table = {
            "BULLISH": {"STABLECOIN": 0.65, "MEMECOIN": 0.20, "MARGIN": 0.15},
            "BEARISH": {"STABLECOIN": 0.40, "MEMECOIN": 0.10, "MARGIN": 0.50},
            "ALTCOIN_SEASON": {"STABLECOIN": 0.45, "MEMECOIN": 0.40, "MARGIN": 0.15},
            "VOLATILE": {"STABLECOIN": 0.70, "MEMECOIN": 0.10, "MARGIN": 0.20},
            "BALANCED": {"STABLECOIN": 0.55, "MEMECOIN": 0.20, "MARGIN": 0.25},
        }
        return dict(table.get(r, table["BALANCED"]))

    async def evaluate_daily_llm_bucket_allocation(self, session, force: bool = False) -> Dict[str, Any]:
        """Once per UTC day, use LLM (with deterministic fallback) to set daily bucket weights."""
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if not force and self._last_llm_allocation_date == today_str:
            return {
                "regime": macro_sensor.daily_market_regime,
                "weights": dict(macro_sensor.daily_bucket_weights),
                "reason": macro_sensor.daily_allocation_reason,
            }

        enabled = TradeSettingsService.get_cached_bool("LLM_DAILY_ALLOCATION_ENABLED", True)
        if not enabled:
            regime = TradeSettingsService.get_cached_str("DAILY_LLM_MARKET_REGIME", "BALANCED").upper()
            weights = self.resolve_weights_for_regime(regime)
            macro_sensor.daily_market_regime = regime
            macro_sensor.daily_bucket_weights = weights
            macro_sensor.daily_allocation_reason = "Phân bổ cố định theo cấu hình DAILY_LLM_MARKET_REGIME."
            self._last_llm_allocation_date = today_str
            return {"regime": regime, "weights": weights, "reason": macro_sensor.daily_allocation_reason}

        regime = "BALANCED"
        reason = "Thị trường cân bằng; giữ tỷ trọng mặc định."
        try:
            btc_ctx = await self.advisory_service.market_data.get_symbol_market_snapshot("BTC/USDT", timeframe="4h")
            change_24h = float(btc_ctx.get("change_24h_pct", 0.0) or 0.0)
            btc_dom = float(btc_ctx.get("btc_dominance_pct", 55.0) or 55.0)
            if change_24h >= 2.0:
                regime = "BULLISH"
                reason = f"BTC 24h +{change_24h:.2f}% xu hướng tăng -> ưu tiên Spot Stablecoin."
            elif change_24h <= -2.0:
                regime = "BEARISH"
                reason = f"BTC 24h {change_24h:.2f}% suy yếu -> tăng tỷ trọng Margin x1 phòng hộ/Short."
            elif btc_dom < 52.0 and change_24h > -1.0:
                regime = "ALTCOIN_SEASON"
                reason = f"BTC.D {btc_dom:.1f}% thấp -> dòng tiền xoay sang Altcoin/Memecoin."

            llm = getattr(self.advisory_service, "llm_client", None)
            if llm and hasattr(llm, "generate_json"):
                prompt = (
                    f"Given BTC 24h change={change_24h:.2f}%, BTC dominance={btc_dom:.1f}%, "
                    "choose ONE regime from [BULLISH, BEARISH, ALTCOIN_SEASON, VOLATILE, BALANCED] "
                    "and return JSON: {\"regime\": \"...\", \"reason\": \"short Vietnamese reason\"}."
                )
                ai_resp = await llm.generate_json(prompt)
                if isinstance(ai_resp, dict) and ai_resp.get("regime") in ("BULLISH", "BEARISH", "ALTCOIN_SEASON", "VOLATILE", "BALANCED"):
                    regime = ai_resp["regime"]
                    reason = str(ai_resp.get("reason") or reason)[:180]
        except Exception as e:
            logger.warning("daily_llm_bucket_allocation_fallback", error=str(e))

        weights = self.resolve_weights_for_regime(regime)
        macro_sensor.daily_market_regime = regime
        macro_sensor.daily_bucket_weights = weights
        macro_sensor.daily_allocation_reason = reason
        self._last_llm_allocation_date = today_str
        try:
            await TradeSettingsService.set_setting(session, "DAILY_LLM_MARKET_REGIME", regime)
        except Exception:
            pass
        logger.info("daily_llm_bucket_allocation_updated", regime=regime, weights=weights)
        return {"regime": regime, "weights": weights, "reason": reason}

    async def _generate_periodic_plans(self):
        """Analyze configured mainstream, L1/L2, meme coins, and active watchlist items to save predictive plans."""
        from src.database.models import WatchlistItem
        from src.modules.execution.paper_simulator import MEMECOIN_BASE_TICKERS

        default_symbols = [
            # Large-cap & L1/L2/AI/DeFi (Spot Stablecoin + Margin x1)
            "BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT",
            "ADA/USDT", "AVAX/USDT", "LINK/USDT", "SUI/USDT", "NEAR/USDT",
            "APT/USDT", "ARB/USDT", "OP/USDT", "TON/USDT", "MNT/USDT",
            "AAVE/USDT", "FET/USDT",
            # Memecoins (Memecoin bucket)
            "DOGE/USDT", "PEPE/USDT", "SHIB/USDT", "WIF/USDT", "BONK/USDT", "FLOKI/USDT",
        ]
        expires_hrs = float(await self._get_worker_setting("worker.plan_expiration_hours", 24.0))

        async with async_session_factory() as session:
            # Check Circuit Breaker gatekeeper before generating periodic plans
            can_trade, block_reason = await circuit_breaker.can_issue_new_trade(session)
            if not can_trade:
                logger.info("circuit_breaker_active_suppressing_periodic_plans", reason=block_reason)
                return

            # Check Macro Volatility Storm Sensor
            macro_cond = await macro_sensor.check_macro_market_condition(session)
            if macro_cond.get("is_storm_active", False):
                logger.info("macro_storm_sensor_suppressing_periodic_plans", reason=macro_cond.get("trip_reason"))
                return

            # Refresh daily LLM bucket allocation (Bullish -> Stablecoin+, Bearish -> Margin+, Altcoin -> Meme+)
            await self.evaluate_daily_llm_bucket_allocation(session)

            # Merge any user-added active watchlist symbols
            symbols = list(default_symbols)
            try:
                wl_res = await session.execute(select(WatchlistItem.symbol).where(WatchlistItem.is_active.is_(True)))
                for wl_sym in wl_res.scalars().all():
                    s_clean = wl_sym.strip().upper()
                    if s_clean and "/" not in s_clean and not s_clean.startswith("$"):
                        s_clean = f"{s_clean}/USDT"
                    if s_clean and s_clean not in symbols:
                        symbols.append(s_clean)
            except Exception:
                pass

            # Tự động nạp thêm các meme coins có tín hiệu bùng nổ (Hype Score >= 65), KHÔNG CẦN CHỜ VÀO WATCHLIST!
            try:
                stmt_trending_memes = (
                    select(MemeSocialSignal.token_symbol)
                    .where(
                        MemeSocialSignal.is_high_value.is_(True),
                        MemeSocialSignal.hype_score >= 65,
                    )
                    .order_by(desc(MemeSocialSignal.detected_at))
                    .limit(10)
                )
                trending_memes_res = await session.execute(stmt_trending_memes)
                for t_sym in trending_memes_res.scalars().all():
                    s_clean = t_sym.strip().upper()
                    if s_clean and "/" not in s_clean and not s_clean.startswith("$"):
                        s_clean = f"{s_clean}/USDT"
                    if s_clean and s_clean not in symbols:
                        symbols.append(s_clean)
            except Exception as e:
                logger.debug("query_trending_memes_for_periodic_plans_failed", error=str(e))

            service = PlanTrackingService(session=session)

            from src.modules.execution.paper_simulator import is_bucket_trading_enabled
            from src.modules.settings.service import TradeSettingsService
            raw_buckets = await TradeSettingsService.get_setting(session, "ACCURACY_FILTER_BUCKETS")

            for sym in symbols:
                try:
                    base_sym = sym.replace("$", "").split("/")[0].strip().upper()
                    target_asset_class = "MEME_COIN" if (base_sym in MEMECOIN_BASE_TICKERS or sym.startswith("$")) else "MAINSTREAM_ALTCOIN"
                    if raw_buckets is not None:
                        if target_asset_class == "MEME_COIN" and not is_bucket_trading_enabled("MEMECOIN", raw_buckets):
                            continue
                        if target_asset_class != "MEME_COIN" and not (
                            is_bucket_trading_enabled("STABLECOIN", raw_buckets)
                            or is_bucket_trading_enabled("MARGIN", raw_buckets)
                        ):
                            continue
                    # Generate institutional-grade investment plan with dynamic direction & proper geometry
                    plan_data = await self.advisory_service.generate_investment_plan(
                        symbol=sym,
                        asset_class=target_asset_class,
                        timeframe="1h",
                        session=session,
                    )
                    curr_p = float(plan_data.get("current_price", 0.0))
                    if curr_p <= 0:
                        continue
                    # Stand-aside plans (downtrend without a valid short, oversold, shorts disabled) are never traded
                    if str(plan_data.get("action", "")).upper() == "STAND_ASIDE":
                        logger.info("worker_plan_skipped_stand_aside", symbol=sym, direction=plan_data.get("direction"))
                        continue

                    # Capital-constrained opportunity ranking: compare vs existing WAITING_ENTRY plans
                    allowed, replaced_plan = await service.evaluate_capital_and_replace_if_needed(
                        symbol=sym,
                        direction=plan_data.get("direction", "BULLISH"),
                        asset_class=plan_data.get("asset_class", target_asset_class),
                        execution_strategy=plan_data.get("execution_strategy", "SWING_TRADE"),
                        allocation_pct=float(plan_data.get("suggested_allocation_pct", 5.0)),
                        initial_price=curr_p,
                        entry_low=float(plan_data["entry_low"]),
                        entry_high=float(plan_data["entry_high"]),
                        stop_loss=float(plan_data["stop_loss"]),
                        risk_reward_ratio=float(plan_data.get("risk_reward_ratio", 2.2)),
                        take_profit_1=float(plan_data["take_profit_1"]),
                    )
                    if not allowed:
                        continue

                    # Create and track plan
                    plan = await service.create_plan(
                        symbol=sym,
                        title=f"Kế Hoạch Tự Động {sym} ({plan_data.get('execution_strategy')})",
                        initial_price=curr_p,
                        entry_low=float(plan_data["entry_low"]),
                        entry_high=float(plan_data["entry_high"]),
                        take_profit_1=float(plan_data["take_profit_1"]),
                        take_profit_2=float(plan_data["take_profit_2"]) if plan_data.get("take_profit_2") else None,
                        take_profit_3=float(plan_data["take_profit_3"]) if plan_data.get("take_profit_3") else None,
                        stop_loss=float(plan_data["stop_loss"]),
                        invalidation_price=float(plan_data["invalidation_price"]),
                        direction=plan_data.get("direction", "BULLISH"),
                        timeframe="1h",
                        expires_in_hours=expires_hrs,
                        risk_reward_ratio=float(plan_data.get("risk_reward_ratio", 2.2)),
                        thesis=plan_data.get("bullish_thesis") or "Tín hiệu xu hướng định lượng AI kết hợp",
                        technical_reason=plan_data.get("technical_reason"),
                        sentiment_reason=plan_data.get("sentiment_reason"),
                        news_catalyst_reason=plan_data.get("news_catalyst_reason"),
                        news_sources_cited=", ".join(plan_data.get("sources_cited", ["CoinDesk", "CoinTelegraph"])),
                        asset_class=plan_data.get("asset_class", "MAINSTREAM_ALTCOIN"),
                        execution_strategy=plan_data.get("execution_strategy", "SWING_TRADE"),
                        allocation_pct=float(plan_data.get("suggested_allocation_pct", 15.0)),
                        onchain_flow_context=plan_data.get("onchain_flow_context"),
                        etf_macro_context=plan_data.get("etf_macro_context"),
                        meme_hype_context=plan_data.get("meme_hype_context"),
                    )

                    # Nếu là meme coin có dự báo khả năng có lợi (BULLISH, R:R >= 2.0) -> VÀO LỆNH LUÔN!
                    if (
                        target_asset_class == "MEME_COIN"
                        and plan.direction == "BULLISH"
                        and float(plan.risk_reward_ratio or 0) >= 2.0
                        and curr_p <= float(plan.entry_high) * 1.05
                    ):
                        # Resting post-only entry right away (maker, never chases); fills when price touches it
                        from src.modules.execution.backend import get_execution_backend
                        backend = get_execution_backend(session)
                        paper_pos = None
                        allowed, _gate_reason = await backend.entries_allowed(plan)
                        if allowed:
                            await backend.place_entry_orders(plan, curr_p)
                            paper_pos = await backend.sync_entry_orders(plan, curr_p)
                        # Only mark ACTIVE when a position was actually opened (risk gate / capital may refuse)
                        if paper_pos:
                            plan.status = "ACTIVE"
                            plan.activated_at = datetime.now(timezone.utc)
                            plan.entry_executed_price = Decimal(str(round(float(paper_pos.entry_price or curr_p), 8)))
                            await session.commit()
                            logger.info(
                                "periodic_meme_plan_auto_entered_immediately",
                                plan_code=plan.plan_code,
                                symbol=sym,
                                price=curr_p,
                                pos_id=paper_pos.id,
                            )

                    logger.info("worker_auto_plan_generated", plan_code=plan.plan_code, symbol=sym, direction=plan.direction, strategy=plan.execution_strategy)
                    if replaced_plan is not None:
                        await self._notify_plan_outcome_telegram(replaced_plan)

                except Exception as exc:
                    logger.warning("worker_coin_predict_failed", symbol=sym, error=str(exc))
                    await telegram_service.notify_system_error("WORKER_PREDICT", str(exc), symbol=sym, cooldown_seconds=600)

    async def _fetch_live_price_with_retry(
        self,
        symbol: str,
        contract_address: Optional[str] = None,
        max_retries: int = 3,
    ) -> Optional[float]:
        """Retry fetching verified live market price up to max_retries times with backoff; never return fake fallback prices."""
        backoffs = (0.5, 1.5, 3.0)
        for attempt in range(max_retries):
            px = await self._fetch_live_price(symbol, contract_address=contract_address)
            if px and px > 0:
                return px
            if attempt < max_retries - 1:
                await asyncio.sleep(backoffs[min(attempt, len(backoffs) - 1)])
        return None

    async def _fetch_live_price(self, symbol: str, contract_address: Optional[str] = None) -> Optional[float]:
        """Fetch verified live ticker price across Binance -> Bybit -> MemePriceAggregator (OKX/DexScreener), no synthetic fallback."""
        clean_sym = symbol.replace("/", "").replace("$", "").upper()
        binance_sym = clean_sym if clean_sym.endswith("USDT") else f"{clean_sym}USDT"
        async with httpx.AsyncClient(timeout=3.5) as client:
            # 1. Binance Spot
            try:
                resp = await client.get(
                    "https://api.binance.com/api/v3/ticker/price",
                    params={"symbol": binance_sym}
                )
                if resp.status_code == 200:
                    val = float(resp.json().get("price", 0.0))
                    if val > 0:
                        return val
            except Exception:
                pass

            # 2. Bybit Spot fallback (when Binance is congested during news)
            try:
                b_resp = await client.get(
                    "https://api.bybit.com/v5/market/tickers",
                    params={"category": "spot", "symbol": binance_sym}
                )
                if b_resp.status_code == 200:
                    rows = (b_resp.json().get("result") or {}).get("list") or []
                    if rows:
                        val = float(rows[0].get("lastPrice", 0.0))
                        if val > 0:
                            return val
            except Exception:
                pass

        # 3. Multi-exchange MemePriceAggregator (OKX/DexScreener) WITHOUT synthetic 0.085 fallback
        try:
            query = contract_address or symbol
            q = await self.advisory_service.price_aggregator.fetch_token_quote(query, allow_fallback=False)
            if q and not q.get("is_fallback") and q.get("price_usd"):
                val = float(q["price_usd"])
                if val > 0:
                    return val
        except Exception:
            pass

        return None

    async def _notify_plan_outcome_telegram(self, plan):
        """Send immediate notification to Telegram Admin when a plan hits TP, SL, or reverses trend (deduplicated)."""
        try:
            from src.modules.execution.paper_simulator import resolve_capital_bucket
            from src.modules.settings.service import TradeSettingsService
            import json as _json

            outcome_key = f"{plan.plan_code}:{plan.status}"
            async with async_session_factory() as dedup_sess:
                raw_notified = await TradeSettingsService.get_setting(dedup_sess, "NOTIFIED_PLAN_OUTCOMES")
                notified_list = []
                if raw_notified:
                    try:
                        notified_list = _json.loads(raw_notified)
                        if not isinstance(notified_list, list):
                            notified_list = []
                    except Exception:
                        notified_list = []
                if outcome_key in notified_list:
                    logger.debug("telegram_outcome_already_notified_skipped", key=outcome_key)
                    return
                notified_list.append(outcome_key)
                if len(notified_list) > 200:
                    notified_list = notified_list[-200:]
                await TradeSettingsService.set_setting(dedup_sess, "NOTIFIED_PLAN_OUTCOMES", _json.dumps(notified_list))

            t_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
            bucket = resolve_capital_bucket(
                symbol=plan.symbol,
                asset_class=plan.asset_class,
                execution_strategy=plan.execution_strategy,
                direction=plan.direction,
                trading_mode=t_mode,
            )
            bucket_badge = "🐶 [MEME]" if bucket == "MEMECOIN" else ("⚡ [MARGIN]" if bucket == "MARGIN" else "💵 [STABLE]")

            is_win = "HIT_TP" in plan.status
            if plan.status == "TP1_PARTIAL":
                emoji = "🎯"
                title = "CHỐT TỪNG PHẦN TP1 & DỜI SL GỒNG LÊN TP2"
            elif plan.status == "HIT_TP1_TRAILING":
                emoji = "🟢"
                title = "CHỐT LÃI TRAILING SAU TP1"
            elif plan.status == "EARLY_EXIT_REVERSAL":
                emoji = "🛡️"
                title = "THOÁT LỆNH SỚM DO TREND ĐẢO CHIỀU (HẠN CHẾ SL)"
            elif plan.status == "CANCELLED_TREND_REVERSAL":
                emoji = "🚫"
                title = "HỦY LỆNH CHỜ DO TREND ĐẢO CHIỀU"
            elif plan.status == "REPLACED_BY_BETTER_SETUP":
                emoji = "🔄"
                title = "HỦY KÈO CHỜ ĐỂ NHƯỜNG VỐN CHO KÈO AN TOÀN HƠN"
            elif is_win:
                emoji = "🟢"
                title = "CHỐT LỜI THÀNH CÔNG"
            else:
                emoji = "🛑"
                title = "CHẠM CẮT LỖ (STOP LOSS)"
            pnl_sign = "+" if plan.realized_pnl_pct >= 0 else ""

            msg = (
                f"{emoji} {bucket_badge} <strong>[KẾT QUẢ KẾ HOẠCH DỰ BÁO: {plan.plan_code}]</strong> {emoji}\n\n"
                f"• Cặp giao dịch: <code>{plan.symbol}</code> | Quỹ: <b>{bucket_badge}</b>\n"
                f"• Trạng thái: <b>{emoji} {title} ({plan.status})</b>\n"
                f"• Lãi/Lỗ thực tế: <b>{pnl_sign}{float(plan.realized_pnl_pct):.2f}%</b>\n"
                f"• Thời gian đầu tư/giữ lệnh: <b>{plan.holding_duration_seconds // 60} phút</b>\n"
                f"• Đánh giá mô hình: <b>{emoji} {plan.prediction_result}</b>\n\n"
                f"📊 <i>Theo dõi chi tiết báo cáo độ đúng tại Web Dashboard.</i>"
            )
            await telegram_service.broadcast_alert(msg)
        except Exception as exc:
            logger.debug("telegram_outcome_notify_error", error=str(exc))


# Global singleton worker instance
autonomous_worker = AutonomousTradingWorker()
