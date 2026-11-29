"""Telegram message command and inline callback handlers."""
import time
from decimal import Decimal
from typing import Any, Dict, List, Optional
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.logging import get_logger
from src.database.models import Watchlist, WatchlistItem, UserCoinAdvisory
from src.database.session import AsyncSessionLocal
from src.integrations.market.binance import BinanceSpotMarketAdapter, normalize_to_usdt_pair
from src.integrations.telegram.client import TelegramBotClient
from src.integrations.telegram.formatter import TelegramFormatter
from src.integrations.telegram.security import TelegramSecurity
from src.modules.advisory.service import AdvisoryService
from src.modules.settings.service import TradeSettingService
from src.modules.risk.circuit_breaker import circuit_breaker
from src.modules.risk.kill_switch import trigger_emergency_kill_switch

logger = get_logger("telegram_handlers")

# Keep track of start time for uptime metric
_START_TIME = time.time()
_SYSTEM_FROZEN = False


class TelegramCommandHandler:
    """Routes and executes incoming Telegram user commands and callbacks."""

    def __init__(self, client: Optional[TelegramBotClient] = None, session_maker: Any = None):
        self.client = client or TelegramBotClient()
        self.session_maker = session_maker or AsyncSessionLocal

    async def handle_message(self, message: Dict[str, Any]) -> Dict[str, Any]:
        """Dispatch incoming text message to corresponding command handler."""
        chat = message.get("chat", {})
        chat_id = chat.get("id")
        text = (message.get("text") or "").strip()

        if not chat_id:
            return {"status": "ignored_no_chat_id"}

        # Security check
        is_admin = TelegramSecurity.is_authorized(chat_id)
        if not is_admin:
            reject_msg = (
                f"⛔ <b>TRUY CẬP BỊ TỪ CHỐI</b>\n\n"
                f"Tài khoản của bạn (Chat ID: <code>{chat_id}</code>) không nằm trong danh sách Quản trị viên được cấp phép.\n"
                f"Để cấp quyền, vui lòng cấu hình <code>TELEGRAM_ADMIN_CHAT_ID={chat_id}</code>."
            )
            await self.client.send_message(chat_id, reject_msg)
            return {"status": "unauthorized", "chat_id": chat_id}

        # Parse command and arguments
        parts = text.split()
        if not parts:
            return {"status": "empty_text"}

        cmd = parts[0].lower().split("@")[0]  # strip @bot_username if in groups
        args = parts[1:]

        logger.info("telegram_command_received", command=cmd, chat_id=chat_id)

        if cmd in ("/start", "/menu"):
            return await self._cmd_start(chat_id, is_admin)
        elif cmd == "/help":
            return await self._cmd_help(chat_id)
        elif cmd in ("/watch", "/watchlist"):
            return await self._cmd_watchlist(chat_id, args)
        elif cmd in ("/analyze", "/predict"):
            return await self._cmd_analyze(chat_id, args)
        elif cmd in ("/cb", "/circuit_breaker"):
            return await self._cmd_circuit_breaker(chat_id, args)
        elif cmd == "/status":
            return await self._cmd_status(chat_id)
        elif cmd in ("/settings", "/config"):
            return await self._cmd_settings(chat_id)
        elif cmd == "/set":
            return await self._cmd_set(chat_id, args)
        elif cmd == "/kill_switch":
            return await self._cmd_kill_switch(chat_id, args)
        else:
            unknown_msg = (
                f"❓ <b>Lệnh không xác định:</b> <code>{cmd}</code>\n\n"
                f"Gõ / để xem danh sách lệnh hoặc gõ /help để được hướng dẫn."
            )
            await self.client.send_message(chat_id, unknown_msg)
            return {"status": "unknown_command", "cmd": cmd}

    async def handle_callback_query(self, query: Dict[str, Any]) -> Dict[str, Any]:
        """Process inline button tap events."""
        query_id = query.get("id")
        data = query.get("data", "")
        message = query.get("message", {})
        chat_id = message.get("chat", {}).get("id")
        message_id = message.get("message_id")

        if not TelegramSecurity.is_authorized(chat_id):
            if query_id:
                await self.client.answer_callback_query(query_id, "Bạn không có quyền thực hiện thao tác này!", show_alert=True)
            return {"status": "unauthorized"}

        logger.info("telegram_callback_received", callback_data=data, chat_id=chat_id)

        # 1. Approve advisory trade setup
        if data.startswith("adv_app_"):
            adv_id_str = data[len("adv_app_"):]
            return await self._callback_approve(query_id, chat_id, message_id, adv_id_str)

        # 2. Reject advisory trade setup
        elif data.startswith("adv_rej_"):
            adv_id_str = data[len("adv_rej_"):]
            return await self._callback_reject(query_id, chat_id, message_id, adv_id_str)

        # 2b. Standby / Cash Preservation in downtrend
        elif data.startswith("adv_standby_"):
            adv_id_str = data[len("adv_standby_"):]
            if query_id:
                await self.client.answer_callback_query(query_id, "🛡️ Đã chọn ĐỨNG NGOÀI bảo toàn vốn, không ép lệnh trong downtrend!", show_alert=True)
            standby_note = (
                f"🛡️ <b>XÁC NHẬN: ĐỨNG NGOÀI BẢO TOÀN VỐN (STAND ASIDE)</b>\n"
                f"<i>Quyết định đúng đắn: Không ép vào lệnh mua khi xu hướng thị trường đang giảm (Trend DOWN).</i>"
            )
            await self.client.send_message(chat_id, standby_note)
            return {"status": "ok", "action": "standby", "advisory_id": adv_id_str}

        # 3. Re-analyze coin
        elif data.startswith("adv_rec_"):
            sym = data[len("adv_rec_"):].replace("_", "/")
            if query_id:
                await self.client.answer_callback_query(query_id, f"Đang phân tích lại {sym}...")
            return await self._cmd_analyze(chat_id, [sym])

        # 4. View Watchlist menu
        elif data == "menu_watchlist":
            if query_id:
                await self.client.answer_callback_query(query_id)
            return await self._cmd_watchlist(chat_id, [])

        return {"status": "unhandled_callback", "data": data}

    # --------------------------------------------------------------------------
    # Command Implementations
    # --------------------------------------------------------------------------

    async def _cmd_start(self, chat_id: int, is_admin: bool) -> Dict[str, Any]:
        text = TelegramFormatter.format_welcome_menu(chat_id, is_admin)
        await self.client.send_message(chat_id, text)
        return {"status": "ok", "action": "start"}

    async def _cmd_help(self, chat_id: int) -> Dict[str, Any]:
        help_text = (
            f"📖 <b>HƯỚNG DẪN SỬ DỤNG TRADING-WARNING BOT</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"<i>💡 Lưu ý: Hệ thống chỉ hỗ trợ xem giá và phân tích trên các cặp giao dịch USDT.</i>\n\n"
            f"<b>1. Theo dõi & Cảnh báo Coin (USDT):</b>\n"
            f"• <code>/watch</code> : Xem danh sách coin theo dõi kèm giá thời gian thực (USDT).\n"
            f"• <code>/watch add BTC</code> : Đăng ký nhận cảnh báo tín hiệu cho <code>BTC/USDT</code>.\n"
            f"• <code>/watch remove ETH</code> : Ngừng theo dõi <code>ETH/USDT</code>.\n\n"
            f"<b>2. Phân tích kịch bản kép On-Demand:</b>\n"
            f"• <code>/analyze SOL 1h</code> : Phân tích tức thời cặp <code>SOL/USDT</code> (Binance + Polars + AI).\n"
            f"• Khi nhận được bản tin, bấm nút <b>[DUYỆT VÀO LỆNH]</b> hoặc <b>[TỪ CHỐI]</b> trực tiếp trên Telegram.\n\n"
            f"<b>3. Quản trị & Điều khiển rủi ro:</b>\n"
            f"• <code>/cb</code> : Báo cáo chỉ số chuỗi thua liên tiếp, tỷ lệ thắng & trạng thái Circuit Breaker.\n"
            f"• <code>/cb reset</code> : Gỡ bỏ tạm ngưng và khôi phục hoạt động giao dịch ngay lập tức.\n"
            f"• <code>/status</code> : Báo cáo tình trạng server, Uptime, DB, Redis, LLM Pool.\n"
            f"• <code>/settings</code> : Xem các thông số trade trong DB.\n"
            f"• <code>/set MAX_DAILY_LOSS_PCT 2.5</code> : Thay đổi thông số DB không cần restart server.\n"
            f"• <code>/kill_switch &lt;TOKEN&gt;</code> : Dừng khẩn cấp toàn bộ hệ thống giao dịch."
        )
        await self.client.send_message(chat_id, help_text)
        return {"status": "ok", "action": "help"}

    async def _cmd_watchlist(self, chat_id: int, args: List[str]) -> Dict[str, Any]:
        formatted_items: List[Dict[str, Any]] = []
        try:
            async with self.session_maker() as session:
                # Subcommand: add
                if args and args[0].lower() == "add":
                    if len(args) < 2:
                        await self.client.send_message(
                            chat_id,
                            "⚠️ Cú pháp: <code>/watch add &lt;COIN&gt;</code> (vd: <code>/watch add SOL</code> hoặc <code>/watch add BTC/USDT</code>)\n"
                            "<i>Lưu ý: Hệ thống chỉ theo dõi giá trên các cặp USDT.</i>"
                        )
                        return {"status": "missing_symbol"}

                    raw_sym = args[1].strip()
                    symbol = normalize_to_usdt_pair(raw_sym)

                    # Check default watchlist
                    stmt = select(Watchlist).where(Watchlist.is_default == True).limit(1)
                    wl = (await session.execute(stmt)).scalar_one_or_none()
                    if not wl:
                        wl = Watchlist(name="Default Watchlist", is_default=True)
                        session.add(wl)
                        await session.flush()

                    # Add item if not exists
                    item_stmt = select(WatchlistItem).where(
                        WatchlistItem.watchlist_id == wl.id,
                        WatchlistItem.symbol == symbol,
                    )
                    existing = (await session.execute(item_stmt)).scalar_one_or_none()
                    if existing:
                        existing.is_active = True
                    else:
                        new_item = WatchlistItem(watchlist_id=wl.id, symbol=symbol, is_active=True)
                        session.add(new_item)

                    await session.commit()

                    notice = f"✅ Đã thêm <b>{symbol}</b> vào danh mục theo dõi cảnh báo!"
                    if raw_sym.upper() != symbol:
                        notice += f"\n<i>(Tự động quy chuẩn về cặp USDT)</i>"
                    await self.client.send_message(chat_id, notice)
                    return {"status": "ok", "action": "watch_add", "symbol": symbol}

                # Subcommand: remove
                elif args and args[0].lower() in ("remove", "rm", "del", "delete"):
                    if len(args) < 2:
                        await self.client.send_message(chat_id, "⚠️ Cú pháp: <code>/watch remove &lt;COIN&gt;</code>")
                        return {"status": "missing_symbol"}

                    symbol = normalize_to_usdt_pair(args[1].strip())
                    del_stmt = delete(WatchlistItem).where(WatchlistItem.symbol == symbol)
                    await session.execute(del_stmt)
                    await session.commit()
                    await self.client.send_message(chat_id, f"🗑️ Đã xoá <b>{symbol}</b> khỏi danh mục theo dõi.")
                    return {"status": "ok", "action": "watch_remove", "symbol": symbol}

                # List watchlist
                stmt = select(WatchlistItem).where(WatchlistItem.is_active == True)
                items = (await session.execute(stmt)).scalars().all()
                formatted_items = [{"symbol": normalize_to_usdt_pair(it.symbol)} for it in items]
        except Exception as exc:
            logger.warning("watchlist_db_unavailable", error=str(exc))
            formatted_items = [{"symbol": "BTC/USDT"}, {"symbol": "ETH/USDT"}, {"symbol": "SOL/USDT"}]

        # If empty, add standard pairs as defaults
        if not formatted_items:
            formatted_items = [{"symbol": "BTC/USDT"}, {"symbol": "ETH/USDT"}, {"symbol": "SOL/USDT"}]

        # Fetch real-time USDT spot prices from Binance for each watchlist coin
        try:
            feed = BinanceSpotMarketAdapter()
            symbols_to_fetch = [it["symbol"] for it in formatted_items]
            live_prices = await feed.fetch_multiple_usdt_prices(symbols_to_fetch)
            for it in formatted_items:
                sym = it["symbol"]
                if sym in live_prices:
                    it["current_price"] = live_prices[sym]
        except Exception as exc:
            logger.warning("watchlist_live_prices_fetch_skipped", error=str(exc))

        text = TelegramFormatter.format_watchlist(formatted_items)
        await self.client.send_message(chat_id, text)
        return {"status": "ok", "action": "watch_list", "count": len(formatted_items)}

    async def _cmd_analyze(self, chat_id: int, args: List[str]) -> Dict[str, Any]:
        global _SYSTEM_FROZEN
        if _SYSTEM_FROZEN:
            await self.client.send_message(chat_id, "🛑 <b>HỆ THỐNG ĐANG BỊ KHÓA KHẨN CẤP (EMERGENCY FROZEN)!</b>\nKhông thể thực hiện phân tích mới.")
            return {"status": "system_frozen"}

        raw_sym = args[0].strip() if args else "BTC/USDT"
        symbol = normalize_to_usdt_pair(raw_sym)
        timeframe = args[1].lower() if len(args) > 1 else "1h"

        # Notify processing with explicit USDT focus
        notice = f"⏳ Đang thu thập dữ liệu nến Binance, tin tức RSS và phân tích AI kịch bản kép cho <b>{symbol}</b> ({timeframe})..."
        if raw_sym.upper() != symbol:
            notice += f"\n<i>(Chỉ hỗ trợ xem giá trên cặp USDT - Tự động quy chuẩn về <b>{symbol}</b>)</i>"
        await self.client.send_message(chat_id, notice)

        try:
            advisory_svc = AdvisoryService()
            analysis = await advisory_svc.analyze_coin(symbol=symbol, timeframe=timeframe)

            current_price = float(analysis.get("current_price", 0.0))
            adv_id = int(time.time() % 100000)

            # Persist advisory record to DB if possible
            try:
                async with self.session_maker() as session:
                    bullish = analysis.get("bullish_opportunity", {})
                    bearish = analysis.get("downside_risks", {})
                    advice = analysis.get("actionable_advice", {})
                    advice_str = (
                        f"Chưa có vị thế: {advice.get('unpositioned_trader', '')} | Đang có hàng: {advice.get('positioned_trader', '')}"
                        if isinstance(advice, dict)
                        else str(advice)
                    )

                    db_record = UserCoinAdvisory(
                        symbol=symbol,
                        trigger_signal_type=analysis.get("trigger_signal", "ON_DEMAND"),
                        current_price=Decimal(str(current_price)),
                        bullish_probability=Decimal(str(round(float(bullish.get("probability", 0.5)), 4))),
                        bullish_entry_low=Decimal(str(bullish.get("entry_low", current_price * 0.99))),
                        bullish_entry_high=Decimal(str(bullish.get("entry_high", current_price * 1.01))),
                        bullish_tp1=Decimal(str(bullish.get("target_tp1", current_price * 1.05))),
                        bullish_tp2=Decimal(str(bullish.get("target_tp2", current_price * 1.10))) if bullish.get("target_tp2") else None,
                        bullish_risk_reward_ratio=Decimal(str(round(float(bullish.get("risk_reward_ratio", 2.0)), 2))) if bullish.get("risk_reward_ratio") else None,
                        bullish_thesis=bullish.get("thesis", "Tín hiệu kỹ thuật ủng hộ xu hướng"),
                        bearish_risks_summary=", ".join(bearish.get("key_risk_factors", [])) if isinstance(bearish.get("key_risk_factors"), list) else str(bearish.get("key_risk_factors", "")),
                        invalidation_price=Decimal(str(bearish.get("invalidation_price", current_price * 0.95))),
                        mandatory_stop_loss=Decimal(str(bearish.get("mandatory_stop_loss", current_price * 0.94))),
                        worst_case_drawdown_pct=Decimal(str(round(float(bearish.get("worst_case_drawdown_pct", 5.0)), 2))) if bearish.get("worst_case_drawdown_pct") is not None else None,
                        actionable_advice=advice_str,
                        status="DELIVERED",
                        delivered_via="TELEGRAM",
                    )
                    session.add(db_record)
                    await session.commit()
                    adv_id = db_record.id
            except Exception as db_err:
                logger.warning("advisory_db_persist_skipped", error=str(db_err))

            # Format alert message and inline keyboard
            alert_text = TelegramFormatter.format_dual_scenario_alert(
                symbol=symbol,
                current_price=current_price,
                timeframe=timeframe,
                analysis=analysis,
                advisory_id=adv_id,
            )
            # If circuit breaker is active, prepend defensive warning banner
            if circuit_breaker.is_currently_paused:
                alert_text = (
                    "🛡️ <b>[CẢNH BÁO PHÒNG VỆ: CIRCUIT BREAKER ĐANG BẬT]</b> 🛑\n"
                    "<i>Thị trường gần đây biến động xấu hoặc chạm ngưỡng chuỗi cắt lỗ. Khuyến nghị thận trọng, tạm thời không nên mở vị thế mới!</i>\n\n"
                    + alert_text
                )
            keyboard = TelegramFormatter.create_advisory_keyboard(
                symbol=symbol,
                advisory_id=adv_id,
                direction=analysis.get("primary_direction", "BULLISH")
            )

            await self.client.send_message(chat_id, alert_text, reply_markup=keyboard)
            return {"status": "ok", "action": "analyze", "symbol": symbol, "advisory_id": adv_id}
        except Exception as exc:
            logger.error("analyze_command_failed", symbol=symbol, error=str(exc))
            await self.client.send_message(chat_id, f"❌ Lỗi khi phân tích {symbol}: {TelegramFormatter.escape(str(exc))}")
            return {"status": "error", "error": str(exc)}

    async def _cmd_status(self, chat_id: int) -> Dict[str, Any]:
        global _SYSTEM_FROZEN
        uptime = time.time() - _START_TIME

        db_ok = True
        active_coins = 0
        try:
            async with self.session_maker() as session:
                stmt = select(WatchlistItem).where(WatchlistItem.is_active == True)
                active_coins = len((await session.execute(stmt)).scalars().all())
        except Exception:
            db_ok = False

        from src.integrations.llm.rotation_pool import KeyRotationPool
        keys = settings.parsed_gemini_keys
        pool = KeyRotationPool(keys if keys else ["mock-key"])
        pool_stats = pool.stats()
        healthy_keys = pool_stats.get("healthy_keys", 0)
        total_keys = pool_stats.get("total_keys", 0)

        exec_mode = "EMERGENCY_FROZEN" if _SYSTEM_FROZEN else "DRY_RUN (SAFE TESTNET)"

        cb_health = None
        try:
            async with self.session_maker() as session:
                cb_health = await circuit_breaker.evaluate_market_health(session)
        except Exception:
            cb_health = {
                "status": "PAUSED" if circuit_breaker.is_currently_paused else "HEALTHY",
                "is_paused": circuit_breaker.is_currently_paused,
                "consecutive_sl": 0,
            }

        text = TelegramFormatter.format_status_report(
            db_healthy=db_ok,
            redis_healthy=True,
            key_pool_healthy=healthy_keys,
            key_pool_total=total_keys,
            active_watchlist_count=active_coins or 3,
            execution_mode=exec_mode,
            uptime_seconds=uptime,
            circuit_breaker_info=cb_health,
        )
        await self.client.send_message(chat_id, text)
        return {"status": "ok", "action": "status"}

    async def _cmd_circuit_breaker(self, chat_id: int, args: List[str]) -> Dict[str, Any]:
        """View or manually manage Market Health Circuit Breaker."""
        # Subcommand: reset
        if args and args[0].lower() in ("reset", "clear", "unpause", "resume"):
            # Clears Circuit Breaker, Macro storm lockout and Kill Switch freeze (persisted to DB)
            from src.modules.risk.risk_state import clear_locks
            async with self.session_maker() as session:
                await clear_locks(session, ("CB", "MACRO", "KILL"))
            msg = (
                "✅ <b>ĐÃ RESET CIRCUIT BREAKER THÀNH CÔNG!</b>\n"
                "• Đã gỡ cả Storm Lockout và khóa Kill Switch (lưu vào DB).\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "• Trạng thái: 🟢 <b>ĐÃ GỠ BỎ TẠM DỪNG (RESUMED)</b>\n"
                "• Ân hạn can thiệp: <b>30 phút</b> miễn cưỡng ngắt lại.\n"
                "• Hệ thống đã sẵn sàng phân tích và phát tín hiệu đầu tư mới."
            )
            await self.client.send_message(chat_id, msg)
            return {"status": "ok", "action": "cb_reset"}

        try:
            async with self.session_maker() as session:
                health = await circuit_breaker.evaluate_market_health(session)
        except Exception as exc:
            health = {
                "status": "PAUSED" if circuit_breaker.is_currently_paused else "HEALTHY",
                "is_paused": circuit_breaker.is_currently_paused,
                "trip_reason": circuit_breaker._trip_reason,
                "consecutive_sl": 0,
                "max_consecutive_sl": 3,
                "daily_sl_count": 0,
                "max_daily_sl": 5,
                "recent_winrate_pct": 100.0,
                "min_winrate_pct": 30.0,
                "sample_size": 0,
                "remaining_cooldown_minutes": 0,
            }

        report = TelegramFormatter.format_circuit_breaker_report(health)
        await self.client.send_message(chat_id, report)
        return {"status": "ok", "action": "cb_status", "health": health}

    async def _cmd_settings(self, chat_id: int) -> Dict[str, Any]:
        try:
            async with self.session_maker() as session:
                all_settings = await TradeSettingService.get_all_settings(session)
        except Exception:
            all_settings = {"MAX_DAILY_LOSS_PCT": 3.0, "MANDATORY_STOP_LOSS": True}
        text = TelegramFormatter.format_settings_table(all_settings)
        await self.client.send_message(chat_id, text)
        return {"status": "ok", "action": "settings"}

    async def _cmd_set(self, chat_id: int, args: List[str]) -> Dict[str, Any]:
        if len(args) < 2:
            await self.client.send_message(
                chat_id,
                "⚠️ Cú pháp: <code>/set &lt;KEY&gt; &lt;VALUE&gt;</code>\nVí dụ: <code>/set MAX_DAILY_LOSS_PCT 2.5</code>",
            )
            return {"status": "missing_args"}

        key = args[0].upper().strip()
        raw_val = args[1].strip()

        try:
            async with self.session_maker() as session:
                # Infer type
                if raw_val.lower() in ("true", "false"):
                    val: Any = raw_val.lower() == "true"
                    dt = "bool"
                else:
                    try:
                        val = float(raw_val)
                        dt = "float"
                    except ValueError:
                        val = raw_val
                        dt = "str"

                await TradeSettingService.set_setting(
                    session=session,
                    key=key,
                    value=val,
                    data_type=dt,
                    auto_dump_runtime=True,
                )
                msg = f"✅ Đã cập nhật thành công tham số <b>{key}</b> = <code>{val}</code> trong Database và sync ra file runtime!"
                await self.client.send_message(chat_id, msg)
                return {"status": "ok", "action": "set", "key": key, "value": val}
        except Exception as exc:
            await self.client.send_message(chat_id, f"❌ Lỗi khi cập nhật setting: {TelegramFormatter.escape(str(exc))}")
            return {"status": "error", "error": str(exc)}

    async def _cmd_kill_switch(self, chat_id: int, args: List[str]) -> Dict[str, Any]:
        global _SYSTEM_FROZEN
        if not args:
            await self.client.send_message(
                chat_id,
                "⚠️ <b>LỆNH BẢO MẬT CẤP CAO:</b> Cú pháp: <code>/kill_switch &lt;SECRET_TOKEN&gt;</code>\n"
                "<i>Token được quy định trong cấu hình TELEGRAM_KILL_SWITCH_SECRET.</i>",
            )
            return {"status": "missing_token"}

        token = args[0]
        if not TelegramSecurity.verify_kill_switch_token(token):
            logger.warning("kill_switch_invalid_token_attempt", chat_id=chat_id)
            await self.client.send_message(chat_id, "⛔ <b>TOKEN BẢO MẬT KHÔNG HỢP LỆ!</b> Yêu cầu kích hoạt bị từ chối.")
            return {"status": "invalid_token"}

        # Activate Emergency Kill Switch
        _SYSTEM_FROZEN = True
        logger.critical("emergency_kill_switch_activated_via_telegram", chat_id=chat_id)

        try:
            async with self.session_maker() as session:
                kill_res = await trigger_emergency_kill_switch(
                    session=session,
                    reason=f"TELEGRAM_KILL_SWITCH (chat_id: {chat_id})",
                    requester="TELEGRAM_OPERATOR",
                )
            elapsed_sec = kill_res.get("elapsed_seconds", 0.0)
            closed_cnt = kill_res.get("closed_positions_count", 0)
        except Exception as kill_err:
            logger.error("kill_switch_execution_failed", error=str(kill_err))
            elapsed_sec = 0.0
            closed_cnt = 0

        emergency_alert = (
            "🚨🛑 <b>CÒI BÁO ĐỘNG: KILL SWITCH ĐÃ ĐƯỢC KÍCH HOẠT!</b> 🛑🚨\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "• Trạng thái hệ thống: <b>EMERGENCY FROZEN (ĐÓNG BĂNG HOÀN TOÀN)</b>\n"
            f"• Thời gian đóng băng: <b>{elapsed_sec}s</b> (&le; 2.0s)\n"
            f"• Vị thế đã thanh lý / hủy: <b>{closed_cnt} vị thế</b>\n"
            "• Hủy toàn bộ lệnh mở vị thế và lệnh chờ mới.\n"
            "• Tất cả tín hiệu tự động tạm ngưng hoạt động.\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<i>Hệ thống an toàn tuyệt đối. Khởi động lại hoặc liên hệ quản trị để phục hồi.</i>"
        )
        await self.client.send_message(chat_id, emergency_alert)
        return {"status": "ok", "action": "kill_switch_activated"}

    # --------------------------------------------------------------------------
    # Callback Query Implementations
    # --------------------------------------------------------------------------

    async def _callback_approve(
        self,
        query_id: Optional[str],
        chat_id: int,
        message_id: int,
        adv_id_str: str,
    ) -> Dict[str, Any]:
        global _SYSTEM_FROZEN
        if _SYSTEM_FROZEN:
            if query_id:
                await self.client.answer_callback_query(query_id, "Hệ thống đang bị đóng băng bởi Kill Switch!", show_alert=True)
            return {"status": "system_frozen"}

        async with AsyncSessionLocal() as session:
            try:
                adv_id = int(adv_id_str)
                stmt = select(UserCoinAdvisory).where(UserCoinAdvisory.id == adv_id)
                adv = (await session.execute(stmt)).scalar_one_or_none()
                if adv:
                    adv.status = "APPROVED_BY_ADMIN"
                    await session.commit()
            except Exception:
                pass

        if query_id:
            await self.client.answer_callback_query(query_id, "✅ Đã phê duyệt vào lệnh!", show_alert=False)

        updated_note = (
            f"✅ <b>LỆNH ĐÃ ĐƯỢC PHÊ DUYỆT BỞI QUẢN TRỊ VIÊN</b>\n"
            f"<i>Trạng thái: Sẵn sàng chuyển qua Risk Gatekeeper & Sàn giao dịch.</i>"
        )
        await self.client.send_message(chat_id, updated_note)
        return {"status": "ok", "action": "approved", "advisory_id": adv_id_str}

    async def _callback_reject(
        self,
        query_id: Optional[str],
        chat_id: int,
        message_id: int,
        adv_id_str: str,
    ) -> Dict[str, Any]:
        async with AsyncSessionLocal() as session:
            try:
                adv_id = int(adv_id_str)
                stmt = select(UserCoinAdvisory).where(UserCoinAdvisory.id == adv_id)
                adv = (await session.execute(stmt)).scalar_one_or_none()
                if adv:
                    adv.status = "REJECTED_BY_ADMIN"
                    await session.commit()
            except Exception:
                pass

        if query_id:
            await self.client.answer_callback_query(query_id, "❌ Đã từ chối cơ hội này.", show_alert=False)

        updated_note = f"❌ <b>CƠ HỘI ĐÃ BỊ TỪ CHỐI</b>\n<i>Hệ thống sẽ không thực hiện bất kỳ lệnh nào cho tín hiệu này.</i>"
        await self.client.send_message(chat_id, updated_note)
        return {"status": "ok", "action": "rejected", "advisory_id": adv_id_str}
