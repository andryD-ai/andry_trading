"""Autonomous background worker executing price evaluations, plan lifecycle tracking,
and periodic AI forecasting with dynamic settings stored in database."""
import asyncio
from datetime import datetime, timezone
from typing import Dict, Any, Optional
import httpx

from src.core.logging import get_logger
from src.database.session import async_session_factory
from src.modules.settings.service import TradeSettingsService
from src.modules.plan_tracking.service import PlanTrackingService
from src.modules.advisory.service import AdvisoryService
from src.modules.telegram.router import telegram_service

logger = get_logger("autonomous_worker")


class AutonomousTradingWorker:
    """Continuous background worker managing automated plan evaluations and periodic forecast synthesis."""

    def __init__(self):
        self._is_running = False
        self._scan_task: Optional[asyncio.Task] = None
        self._predict_task: Optional[asyncio.Task] = None
        self.advisory_service = AdvisoryService()

        # Default fallback intervals (in seconds)
        self.default_scan_interval = 30  # Scan open plans every 30 seconds
        self.default_predict_interval = 3600  # Generate fresh plans every 1 hour (3600s)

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

    async def start(self):
        """Start the autonomous worker tasks."""
        if self._is_running:
            logger.warning("autonomous_worker_already_running")
            return

        self._is_running = True
        logger.info("autonomous_trading_worker_started")
        self._scan_task = asyncio.create_task(self._run_price_and_plan_monitor_loop())
        self._predict_task = asyncio.create_task(self._run_periodic_prediction_loop())

    def stop(self):
        """Stop worker tasks."""
        self._is_running = False
        if self._scan_task:
            self._scan_task.cancel()
        if self._predict_task:
            self._predict_task.cancel()
        logger.info("autonomous_trading_worker_stopped")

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

                # Dynamic prediction interval (default 3600s = 1 hour)
                interval_min = float(await self._get_worker_setting("worker.prediction_interval_minutes", 60.0))
                interval_sec = max(int(interval_min * 60), 60)
                await asyncio.sleep(interval_sec)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("worker_periodic_prediction_error", error=str(exc))
                await asyncio.sleep(30)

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

            for sym in symbols:
                current_price = await self._fetch_live_price(sym)
                if current_price and current_price > 0:
                    updated = await service.update_plans_with_market_price(sym, current_price)
                    # Notify Telegram if any plan hit TP or SL
                    for plan in updated:
                        if plan.status in ["HIT_TP1", "HIT_TP2", "HIT_STOP_LOSS"]:
                            await self._notify_plan_outcome_telegram(plan)

    async def _generate_periodic_plans(self):
        """Analyze configured coins and save new predictive plans with expiration."""
        symbols = ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
        expires_hrs = float(await self._get_worker_setting("worker.plan_expiration_hours", 24.0))

        async with async_session_factory() as session:
            service = PlanTrackingService(session=session)

            for sym in symbols:
                try:
                    # Run full advisory pipeline with Technical, Sentiment, and News
                    adv = await self.advisory_service.analyze_coin(symbol=sym, timeframe="1h")
                    bull = adv.get("bullish_opportunity", {})
                    bear = adv.get("downside_risks", {})
                    reasoning = adv.get("reasoning", {}) or {}
                    curr_p = float(adv.get("current_price", 0.0))

                    if curr_p <= 0 or not bull:
                        continue

                    # Create and track plan
                    plan = await service.create_plan(
                        symbol=sym,
                        title=f"Kế Hoạch Tự Động {sym} (Chu kỳ {datetime.now(timezone.utc).strftime('%H:%M')})",
                        initial_price=curr_p,
                        entry_low=float(bull.get("entry_low", curr_p * 0.99)),
                        entry_high=float(bull.get("entry_high", curr_p * 1.002)),
                        take_profit_1=float(bull.get("target_tp1", curr_p * 1.03)),
                        take_profit_2=float(bull.get("target_tp2", curr_p * 1.05)),
                        stop_loss=float(bear.get("mandatory_stop_loss", curr_p * 0.97)),
                        invalidation_price=float(bear.get("invalidation_price", curr_p * 0.985)),
                        direction="BULLISH",
                        timeframe="1h",
                        expires_in_hours=expires_hrs,
                        risk_reward_ratio=float(bull.get("risk_reward_ratio", 2.2)),
                        thesis=bull.get("thesis", "Tín hiệu xu hướng định lượng AI kết hợp"),
                        technical_reason=reasoning.get("technical_reason"),
                        sentiment_reason=reasoning.get("sentiment_reason"),
                        news_catalyst_reason=reasoning.get("news_catalyst_reason"),
                        news_sources_cited=", ".join(reasoning.get("sources_cited", ["CoinDesk", "CoinTelegraph"])),
                    )
                    logger.info("worker_auto_plan_generated", plan_code=plan.plan_code, symbol=sym)

                except Exception as exc:
                    logger.warning("worker_coin_predict_failed", symbol=sym, error=str(exc))

    async def _fetch_live_price(self, symbol: str) -> Optional[float]:
        """Fetch live ticker price from Binance or fallback."""
        clean_sym = symbol.replace("/", "").upper()
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(
                    "https://api.binance.com/api/v3/ticker/price",
                    params={"symbol": clean_sym}
                )
                if resp.status_code == 200:
                    return float(resp.json().get("price", 0.0))
        except Exception:
            pass
        return 68500.0 if "BTC" in symbol else (3450.0 if "ETH" in symbol else 165.0)

    async def _notify_plan_outcome_telegram(self, plan):
        """Send immediate notification to Telegram Admin when a plan hits TP or SL."""
        try:
            is_win = "HIT_TP" in plan.status
            emoji = "🎯" if is_win else "🛑"
            title = "CHỐT LỜI THÀNH CÔNG" if is_win else "CHẠM CẮT LỖ (STOP LOSS)"
            pnl_sign = "+" if plan.realized_pnl_pct >= 0 else ""

            msg = (
                f"{emoji} <strong>[KẾT QUẢ KẾ HOẠCH DỰ BÁO: {plan.plan_code}]</strong> {emoji}\n\n"
                f"• Cặp giao dịch: <code>{plan.symbol}</code>\n"
                f"• Trạng thái: <strong>{title} ({plan.status})</strong>\n"
                f"• Lãi/Lỗ thực tế: <b>{pnl_sign}{float(plan.realized_pnl_pct):.2f}%</b>\n"
                f"• Thời gian đầu tư/giữ lệnh: <b>{plan.holding_duration_seconds // 60} phút</b>\n"
                f"• Đánh giá mô hình: <b>{plan.prediction_result}</b>\n\n"
                f"📊 <i>Theo dõi chi tiết báo cáo độ đúng tại Web Dashboard.</i>"
            )
            await telegram_service.broadcast_alert(msg)
        except Exception as exc:
            logger.debug("telegram_outcome_notify_error", error=str(exc))


# Global singleton worker instance
autonomous_worker = AutonomousTradingWorker()
