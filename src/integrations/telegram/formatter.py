"""Message and Inline Keyboard Formatter for Telegram."""
import html
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from src.core.config import settings

class TelegramFormatter:
    """Produces clean, highly readable HTML messages and inline keyboards."""

    @staticmethod
    def escape(text: str) -> str:
        """Escape HTML special entities."""
        return html.escape(str(text))

    @classmethod
    def format_welcome_menu(cls, chat_id: int, is_admin: bool) -> str:
        """Welcome message displaying system commands and admin status."""
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        admin_badge = "🛡️ <b>ADMIN PRIVILEGED</b>" if is_admin else "⚠️ <b>UNAUTHORIZED VISITOR</b>"

        return (
            f"🤖 <b>TRADING-WARNING INTELLIGENCE PLATFORM</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"{admin_badge}\n"
            f"🆔 <b>Chat ID:</b> <code>{chat_id}</code>\n"
            f"🕒 <b>Server Time:</b> {now_str}\n"
            f"⚙️ <b>Environment Profile:</b> <code>{settings.environment.upper()}</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n\n"
            f"📋 <b>MENU CÁC LỆNH HỆ THỐNG:</b>\n"
            f"• /watch : Xem danh sách coin đang theo dõi\n"
            f"• /watch <code>add &lt;COIN&gt;</code> : Thêm coin vào Watchlist (vd: <code>/watch add SOL/USDT</code>)\n"
            f"• /watch <code>remove &lt;COIN&gt;</code> : Xoá coin khỏi Watchlist\n"
            f"• /analyze <code>&lt;COIN&gt; [TIMEFRAME]</code> : Dự báo kịch bản kép tức thời\n"
            f"• /cb : Xem trạng thái Circuit Breaker (Bộ ngắt mạch phòng vệ rủi ro)\n"
            f"• /cb reset : Mở lại giao dịch ngay lập tức (gỡ tạm dừng)\n"
            f"• /status : Kiểm tra tình trạng sức khoẻ hệ thống\n"
            f"• /settings : Xem bảng tham số rủi ro & trade trong DB\n"
            f"• /set <code>&lt;KEY&gt; &lt;VALUE&gt;</code> : Chỉnh sửa tham số DB\n"
            f"• /kill_switch <code>&lt;TOKEN&gt;</code> : 🛑 DỪNG KHẨN CẤP toàn bộ hệ thống\n\n"
            f"<i>💡 Gõ / để mở nhanh thanh menu các lệnh bất cứ lúc nào!</i>"
        )

    @classmethod
    def format_status_report(
        cls,
        db_healthy: bool,
        redis_healthy: bool,
        key_pool_healthy: int,
        key_pool_total: int,
        active_watchlist_count: int,
        execution_mode: str,
        uptime_seconds: float,
        circuit_breaker_info: Optional[Dict[str, Any]] = None,
    ) -> str:
        """System health and operational metrics."""
        hours = int(uptime_seconds // 3600)
        minutes = int((uptime_seconds % 3600) // 60)
        secs = int(uptime_seconds % 60)
        uptime_str = f"{hours}h {minutes}m {secs}s"

        db_icon = "🟢" if db_healthy else "🔴"
        redis_icon = "🟢" if redis_healthy else "🔴"
        pool_icon = "🟢" if key_pool_healthy > 0 else "⚠️"

        cb_line = ""
        if circuit_breaker_info:
            is_paused = circuit_breaker_info.get("is_paused", False)
            cb_icon = "🛑" if is_paused else "🟢"
            cb_status = (
                f"PAUSED ({circuit_breaker_info.get('remaining_cooldown_minutes', 0)}m remaining)"
                if is_paused
                else f"HEALTHY ({circuit_breaker_info.get('consecutive_sl', 0)} consecutive SL)"
            )
            cb_line = f"🛡️ <b>Circuit Breaker Guard:</b> {cb_icon} <code>{cb_status}</code>\n"

        return (
            f"📊 <b>TRẠNG THÁI HỆ THỐNG TRADING-WARNING</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"⏱️ <b>Uptime:</b> <code>{uptime_str}</code>\n"
            f"🌍 <b>Environment:</b> <code>{settings.environment.upper()}</code>\n"
            f"🛡️ <b>Execution Safety Mode:</b> <code>{execution_mode}</code>\n"
            f"{cb_line}"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"💾 <b>PostgreSQL + TimescaleDB:</b> {db_icon} {'ONLINE' if db_healthy else 'OFFLINE'}\n"
            f"⚡ <b>Redis 7 In-Memory Cache:</b> {redis_icon} {'CONNECTED' if redis_healthy else 'DISCONNECTED'}\n"
            f"🤖 <b>LLM Key Rotation Pool:</b> {pool_icon} {key_pool_healthy}/{key_pool_total} keys healthy\n"
            f"🎯 <b>Active Coins Watchlist:</b> <code>{active_watchlist_count}</code> pairs\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"<i>Trạng thái hoạt động bình thường và sẵn sàng xử lý tín hiệu.</i>"
        )

    @classmethod
    def format_circuit_breaker_report(cls, health: Dict[str, Any]) -> str:
        """Format detailed Circuit Breaker market health status report."""
        is_paused = health.get("is_paused", False)
        status_icon = "🛑 <b>ĐANG TẠM NGƯNG (PAUSED)</b>" if is_paused else "🟢 <b>HOẠT ĐỘNG BÌNH THƯỜNG (HEALTHY)</b>"

        reason_block = ""
        if is_paused:
            reason_block = (
                f"⚠️ <b>LÝ DO KÍCH HOẠT:</b>\n"
                f"• {health.get('trip_reason') or 'Thị trường quá rủi ro'}\n"
                f"• Thời gian ngưng còn lại: <b>{health.get('remaining_cooldown_minutes', 0)} phút</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
            )

        return (
            f"🛡️ <b>BÁO CÁO BỘ NGẮT MẠCH BẢO VỆ (CIRCUIT BREAKER)</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"Trạng thái: {status_icon}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"{reason_block}"
            f"📊 <b>CHỈ SỐ THỰC TẾ GẦN ĐÂY:</b>\n"
            f"• Chuỗi thua liên tiếp: <b>{health.get('consecutive_sl', 0)} / {health.get('max_consecutive_sl', 3)} SL</b>\n"
            f"• Số lệnh Stop Loss (24h): <b>{health.get('daily_sl_count', 0)} / {health.get('max_daily_sl', 5)} SL</b>\n"
            f"• Tỷ lệ thắng (10 lệnh gần nhất): <b>{health.get('recent_winrate_pct', 100.0)}%</b> (Ngưỡng an toàn: &gt;={health.get('min_winrate_pct', 30.0)}%)\n"
            f"• Số lệnh đã phân tích đánh giá: <b>{health.get('sample_size', 0)} lệnh</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"💡 <i>Gõ <code>/cb reset</code> để mở lại giao dịch ngay lập tức nếu muốn can thiệp thủ công.</i>"
        )

    @classmethod
    def format_watchlist(cls, items: List[Dict[str, Any]]) -> str:
        """Render formatted watchlist table."""
        if not items:
            return (
                f"📋 <b>DANH SÁCH COIN THEO DÕI (WATCHLIST)</b>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"<i>Hiện chưa có coin nào trong danh mục theo dõi.</i>\n\n"
                f"Thêm coin bằng cú pháp: <code>/watch add BTC/USDT</code>"
            )

        lines = [
            f"📋 <b>DANH SÁCH COIN THEO DÕI ({len(items)} pairs)</b>",
            f"━━━━━━━━━━━━━━━━━━━━",
        ]
        for it in items:
            sym = it.get("symbol", "N/A")
            price = it.get("current_price")
            price_str = f"${float(price):,.2f}" if price else "N/A"
            regime = it.get("regime", "RANGING")
            breakout = "🚀 Breakout" if it.get("is_breakout") else "•"

            lines.append(f"• <b>{sym}</b>: {price_str} | <code>{regime}</code> {breakout}")

        lines.append(f"━━━━━━━━━━━━━━━━━━━━")
        lines.append(f"<i>Dùng <code>/analyze &lt;SYMBOL&gt;</code> để yêu cầu phân tích chi tiết.</i>")
        return "\n".join(lines)

    @classmethod
    def format_settings_table(cls, settings_dict: Dict[str, Any]) -> str:
        """Render current DB-backed trade parameters."""
        lines = [
            f"⚙️ <b>BẢNG THAM SỐ GIAO DỊCH & RỦI RO (DATABASE)</b>",
            f"━━━━━━━━━━━━━━━━━━━━",
        ]
        for k, v in sorted(settings_dict.items()):
            val_formatted = f"<code>{v}</code>" if not isinstance(v, bool) else ("<code>TRUE</code>" if v else "<code>FALSE</code>")
            lines.append(f"• <b>{k}</b> = {val_formatted}")

        lines.append(f"━━━━━━━━━━━━━━━━━━━━")
        lines.append(f"<i>Thay đổi giá trị: <code>/set &lt;KEY&gt; &lt;VALUE&gt;</code></i>")
        return "\n".join(lines)

    @classmethod
    def format_dual_scenario_alert(
        cls,
        symbol: str,
        current_price: float,
        timeframe: str,
        analysis: Dict[str, Any],
        advisory_id: Optional[int | str] = None,
    ) -> str:
        """
        Format comprehensive dual-scenario advisory alert (Bullish Opportunity vs Downside Risk).
        """
        bullish = analysis.get("bullish_scenario") or analysis.get("bullish_opportunity", {})
        bearish = analysis.get("bearish_scenario") or analysis.get("downside_risks", {})
        features = analysis.get("quant_features", {})
        action_raw = analysis.get("actionable_advice", "")

        prob = float(bullish.get("probability", 0.5)) * 100.0
        entry_low = float(bullish.get("entry_low") or bullish.get("entry_zone_low", current_price * 0.99))
        entry_high = float(bullish.get("entry_high") or bullish.get("entry_zone_high", current_price * 1.01))
        tp1 = float(bullish.get("target_tp1") or bullish.get("tp1", current_price * 1.05))
        tp2 = bullish.get("target_tp2") or bullish.get("tp2")
        tp2_str = f"${float(tp2):,.2f}" if tp2 else "N/A"
        rr = float(bullish.get("risk_reward_ratio", 2.0))
        thesis = cls.escape(str(bullish.get("thesis", "Tín hiệu kỹ thuật ủng hộ xu hướng.")))

        inval = float(bearish.get("invalidation_price") or bearish.get("invalidation_level", current_price * 0.95))
        sl = float(bearish.get("mandatory_stop_loss") or bearish.get("recommended_stop_loss", current_price * 0.94))
        drawdown = bearish.get("worst_case_drawdown_pct", 5.0)

        risk_factors = bearish.get("key_risk_factors")
        if isinstance(risk_factors, list):
            risk_summary = cls.escape(", ".join(risk_factors))
        else:
            risk_summary = cls.escape(str(bearish.get("risk_factors_summary", "Rủi ro biến động thị trường.")))

        regime = features.get("market_regime") or features.get("regime", "RANGING")
        rsi = float(features.get("rsi_14", 50.0))
        vol_spike = float(features.get("volume_spike_ratio", 1.0))
        adv_tag = f" #ID_{advisory_id}" if advisory_id else ""

        if isinstance(action_raw, dict):
            unpos = action_raw.get("unpositioned_trader", "")
            pos = action_raw.get("positioned_trader", "")
            action_lines = []
            if unpos:
                action_lines.append(f"• <b>Chưa có vị thế:</b> {cls.escape(unpos)}")
            if pos:
                action_lines.append(f"• <b>Đang có hàng:</b> {cls.escape(pos)}")
            action_text = "\n".join(action_lines) if action_lines else "Theo dõi phản ứng tại vùng hỗ trợ/kháng cự."
        else:
            action_text = cls.escape(str(action_raw))

        primary_dir = analysis.get("primary_direction") or ("BEARISH" if "BEARISH" in str(regime).upper() or rsi < 45 else "BULLISH")

        from src.modules.execution.paper_simulator import resolve_capital_bucket
        from src.modules.settings.service import TradeSettingsService
        t_mode = TradeSettingsService.get_cached_str("TRADING_MODE", "HYBRID_BOTH").upper()
        bucket = resolve_capital_bucket(
            symbol=symbol,
            asset_class=analysis.get("asset_class"),
            execution_strategy=analysis.get("execution_strategy"),
            direction=primary_dir,
            trading_mode=t_mode,
        )
        bucket_badge = "🐶 [MEME]" if bucket == "MEMECOIN" else ("⚡ [MARGIN]" if bucket == "MARGIN" else "💵 [STABLE]")

        if primary_dir.upper() == "BEARISH":
            d_prob = float(bearish.get("probability", 0.68)) * 100.0
            d_entry_low = float(bearish.get("entry_low") or (current_price * 1.005))
            d_entry_high = float(bearish.get("entry_high") or (current_price * 1.025))
            d_tp1 = float(bearish.get("target_tp1") or (current_price * 0.965))
            d_tp2 = bearish.get("target_tp2") or (current_price * 0.935)
            d_tp2_str = f"${float(d_tp2):,.2f}" if d_tp2 else "N/A"
            d_thesis = cls.escape(str(bearish.get("short_thesis") or "Cấu trúc giá suy yếu, áp lực bán chi phối; canh Short khi giá hồi về kháng cự hoặc đứng ngoài bảo toàn vốn."))

            return (
                f"🚨 <b>CẢNH BÁO TÍN HIỆU & DỰ BÁO XU HƯỚNG: ĐI XUỐNG (BEARISH / DOWNTREND)</b>{adv_tag}\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"🪙 <b>Coin:</b> <code>{symbol}</code> {bucket_badge} | ⏱️ <b>Khung:</b> <code>{timeframe}</code>\n"
                f"💵 <b>Giá Hiện Tại:</b> <b>${current_price:,.2f}</b>\n"
                f"📈 <b>Regime:</b> <code>{regime}</code> | RSI14: <code>{rsi:.1f}</code> | Vol Spike: <code>{vol_spike:.2f}x</code>\n"
                f"━━━━━━━━━━━━━━━━━━━━\n\n"
                f"🔴 <b>PHƯƠNG ÁN CHÍNH: DỰ BÁO GIÁ XUỐNG (BEARISH / SHORT) - Xác suất: {d_prob:.0f}%</b>\n"
                f"• <b>Vùng Canh Bán / Short:</b> ${d_entry_low:,.2f} - ${d_entry_high:,.2f}\n"
                f"• <b>Mục tiêu chốt lời xuống (TP1):</b> ${d_tp1:,.2f}\n"
                f"• <b>Mục tiêu chốt lời mở rộng (TP2):</b> {d_tp2_str}\n"
                f"• <b>Dừng Lỗ Bảo Vệ Vốn (SL):</b> <b>${sl:,.2f}</b>\n"
                f"• <b>Risk / Reward:</b> 1 : <b>{rr:.2f}</b>\n"
                f"• <b>Luận Điểm Giảm:</b> {d_thesis}\n\n"
                f"🟢 <b>PHƯƠNG ÁN PHỤ: KỊCH BẢN ĐẢO CHIỀU TĂNG (BULLISH) - Xác suất: {prob:.0f}%</b>\n"
                f"• <b>Vùng Kháng Cự Cần Bứt Phá:</b> ${entry_high:,.2f}\n"
                f"• <b>Mục Tiêu Kỳ Vọng:</b> ${tp1:,.2f}\n\n"
                f"⚠️ <b>NGUYÊN TẮC:</b> Trend đang DOWN - KHÔNG ÉP VÀO LỆNH MUA (LONG) ĐỂ BẮT ĐÁY!\n"
                f"Ưu tiên <b>ĐỨNG NGOÀI BẢO TOÀN VỐN</b> hoặc chỉ mở lệnh Short tại kháng cự nếu giao dịch phái sinh.\n\n"
                f"💡 <b>LỜI KHUYÊN HÀNH ĐỘNG:</b>\n"
                f"{action_text}\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"<i>Vui lòng chọn quyết định phù hợp bên dưới (Hiệu lực 10 phút):</i>"
            )

        return (
            f"🚨 <b>CẢNH BÁO TÍN HIỆU & DỰ BÁO KỊCH BẢN KÉP</b>{adv_tag}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🪙 <b>Coin:</b> <code>{symbol}</code> {bucket_badge} | ⏱️ <b>Khung:</b> <code>{timeframe}</code>\n"
            f"💵 <b>Giá Hiện Tại:</b> <b>${current_price:,.2f}</b>\n"
            f"📈 <b>Regime:</b> <code>{regime}</code> | RSI14: <code>{rsi:.1f}</code> | Vol Spike: <code>{vol_spike:.2f}x</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🟢 <b>PHƯƠNG ÁN 1: CƠ HỘI TĂNG GIÁ (BULLISH) - Xác suất: {prob:.0f}%</b>\n"
            f"• <b>Vùng Mua (Entry):</b> ${entry_low:,.2f} - ${entry_high:,.2f}\n"
            f"• <b>Mục tiêu 1 (TP1):</b> ${tp1:,.2f}\n"
            f"• <b>Mục tiêu 2 (TP2):</b> {tp2_str}\n"
            f"• <b>Risk / Reward:</b> 1 : <b>{rr:.2f}</b>\n"
            f"• <b>Luận Điểm:</b> {thesis}\n\n"
            f"🔴 <b>PHƯƠNG ÁN 2: KỊCH BẢN RỦI RO & PHÒNG THỦ (BEARISH)</b>\n"
            f"• <b>Mức Vi Phạm (Invalidation):</b> ${inval:,.2f}\n"
            f"• <b>Dừng Lỗ Bắt Buộc (SL):</b> <b>${sl:,.2f}</b>\n"
            f"• <b>Max Drawdown Dự Kiến:</b> -{float(drawdown):.1f}%\n"
            f"• <b>Yếu Tố Rủi Ro:</b> {risk_summary}\n\n"
            f"💡 <b>LỜI KHUYÊN HÀNH ĐỘNG:</b>\n"
            f"{action_text}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"<i>Vui lòng chọn phê duyệt hoặc từ chối vào lệnh bên dưới (Hiệu lực 10 phút):</i>"
        )

    @classmethod
    def create_advisory_keyboard(cls, symbol: str, advisory_id: int | str, direction: str = "BULLISH") -> Dict[str, Any]:
        """Generate interactive Inline Keyboard for user trade decision."""
        clean_sym = symbol.replace("/", "_")
        if direction.upper() == "BEARISH":
            return {
                "inline_keyboard": [
                    [
                        {
                            "text": "🛡️ ĐỨNG NGOÀI (BẢO TOÀN VỐN)",
                            "callback_data": f"adv_standby_{advisory_id}",
                        },
                        {
                            "text": "🔴 DUYỆT LỆNH SHORT",
                            "callback_data": f"adv_app_{advisory_id}",
                        },
                    ],
                    [
                        {
                            "text": "❌ TỪ CHỐI / BỎ QUA",
                            "callback_data": f"adv_rej_{advisory_id}",
                        },
                        {
                            "text": "🔄 Phân Tích Lại",
                            "callback_data": f"adv_rec_{clean_sym}",
                        },
                    ],
                    [
                        {
                            "text": "📋 Xem Watchlist",
                            "callback_data": "menu_watchlist",
                        },
                    ],
                ]
            }

        return {
            "inline_keyboard": [
                [
                    {
                        "text": "🟢 DUYỆT VÀO LỆNH",
                        "callback_data": f"adv_app_{advisory_id}",
                    },
                    {
                        "text": "🔴 TỪ CHỐI",
                        "callback_data": f"adv_rej_{advisory_id}",
                    },
                ],
                [
                    {
                        "text": "🔄 Phân Tích Lại",
                        "callback_data": f"adv_rec_{clean_sym}",
                    },
                    {
                        "text": "📋 Xem Watchlist",
                        "callback_data": "menu_watchlist",
                    },
                ],
            ]
        }
