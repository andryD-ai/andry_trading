"""Daily Trade Review & Performance Evaluation Service.
Assesses orders placed 1 day prior, calculates realized profit or loss,
synthesizes AI post-mortem critique, and stores daily reports.
"""
import json
from datetime import datetime, timezone, timedelta, date
from decimal import Decimal
from typing import Dict, Any, List, Optional
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.database.models import TrackedTradingPlan, DailyTradeReport, UserCoinAdvisory

logger = get_logger("reporting_service")


class DailyTradeReportService:
    """Evaluates trading performance after 1 day (24h) and generates daily post-mortem reports."""

    @staticmethod
    def _generate_trade_critique(plan: TrackedTradingPlan, outcome: str) -> str:
        """Formulate a concise post-mortem evaluation critique for a single trade."""
        sym = plan.symbol
        dur_min = (plan.holding_duration_seconds or 0) // 60

        if outcome == "PROFIT":
            return (
                f"Lệnh {sym} đạt mục tiêu chốt lời thành công ({plan.status}). "
                f"Mô hình nhận định đúng động lượng {plan.direction}. Thời gian giữ lệnh {dur_min} phút. "
                f"Kỷ luật chốt lời chuẩn xác theo kế hoạch."
            )
        elif outcome == "LOSS":
            return (
                f"Lệnh {sym} chạm Stop Loss ({float(plan.stop_loss):.4f}). "
                f"Biến động thị trường phá vỡ ngưỡng hỗ trợ/kháng cự dự kiến. "
                f"Cắt lỗ kịp thời giúp giới hạn rủi ro danh mục ở mức {float(plan.realized_pnl_pct or 0.0):.2f}%."
            )
        elif outcome == "RUNNING":
            return (
                f"Lệnh {sym} đang trong tiến trình khớp vị thế hoặc chờ chốt lời. "
                f"Giá hiện tại dao động ổn định trong biên độ quản lý rủi ro."
            )
        else:
            return f"Kế hoạch {sym} hết thời gian hiệu lực trước khi đạt mục tiêu hoặc bị hủy hợp lệ."

    @staticmethod
    def _synthesize_daily_summary(
        target_date_str: str,
        total: int,
        wins: int,
        losses: int,
        pending: int,
        win_rate: float,
        net_pnl: float,
        best_sym: Optional[str],
        best_pnl: Optional[float],
        worst_sym: Optional[str],
        worst_pnl: Optional[float],
    ) -> str:
        """Generate high-level executive summary critique of the day's performance."""
        if total == 0:
            return (
                f"Ngày {target_date_str}: Hệ thống không ghi nhận lệnh giao dịch nào được đặt hoặc kích hoạt. "
                f"Thị trường ở trạng thái theo dõi và tích lũy tiền mặt an toàn."
            )

        sentiment_grade = "XUẤT SẮC" if win_rate >= 70.0 and net_pnl > 0 else (
            "TÍCH CỰC" if win_rate >= 50.0 and net_pnl >= 0 else (
                "TRUNG TÍNH" if win_rate >= 40.0 else "CẦN THẬN TRỌNG"
            )
        )

        pnl_sign = "+" if net_pnl >= 0 else ""
        best_note = f"• Lệnh tốt nhất: <b>{best_sym}</b> ({'+' if (best_pnl or 0) > 0 else ''}{best_pnl:.2f}%)\n" if best_sym else ""
        worst_note = f"• Lệnh kéo lùi danh mục: <b>{worst_sym}</b> ({worst_pnl:.2f}%)\n" if worst_sym and worst_pnl and worst_pnl < 0 else ""

        critique = (
            f"📌 <b>ĐÁNH GIÁ TỔNG QUAN HIỆU SUẤT NGÀY {target_date_str} (XẾP LOẠI: {sentiment_grade})</b>\n\n"
            f"• Tổng số lệnh đã đặt: <b>{total}</b> (Thắng: 🟢 {wins} | Thua: 🔴 {losses} | Đang chạy: ⏳ {pending})\n"
            f"• Tỷ lệ thắng (Win Rate): <b>{win_rate:.1f}%</b>\n"
            f"• Tổng % Lãi/Lỗ ròng: <b>{pnl_sign}{net_pnl:.2f}%</b>\n"
            f"{best_note}{worst_note}\n"
            f"💡 <b>Bài học kinh nghiệm & Đề xuất hành động:</b>\n"
        )

        if losses >= 3 or net_pnl < -3.0:
            critique += (
                "- Thị trường ngày này có biến động ngược xu hướng mạnh hoặc xuất hiện rũ bỏ bất ngờ.\n"
                "- Hệ thống đã kích hoạt cơ chế bảo vệ rủi ro và cắt lỗ kỷ luật để bảo toàn NAV.\n"
                "- Khuyến nghị: Giảm quy mô phân bổ và tăng thời gian quan sát nến khung lớn trước khi mở lệnh mới."
            )
        elif win_rate >= 60.0:
            critique += (
                "- Các phân tích dòng tiền và nến kỹ thuật đồng thuận cao với hướng đi của thị trường.\n"
                "- Tỷ lệ Risk/Reward được đảm bảo tốt khi các lệnh chốt lời đều đạt tối thiểu TP1.\n"
                "- Tiếp tục duy trì kỷ luật phân bổ vốn 5-15% NAV theo khuyến nghị."
            )
        else:
            critique += (
                "- Hiệu suất ở mức cân bằng, một số lệnh bị kẹt trong vùng tích lũy sideway.\n"
                "- Cần ưu tiên các coin có volume breakout và dòng tiền CEX Whale rõ ràng hơn."
            )

        return critique

    async def generate_daily_report(self, session: AsyncSession, target_date_str: str) -> Dict[str, Any]:
        """
        Evaluate all orders/plans placed on `target_date_str` after 1 day (24h)
        and record/update in `daily_trade_reports`.
        """
        try:
            target_dt = datetime.strptime(target_date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            target_dt = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            target_date_str = target_dt.strftime("%Y-%m-%d")

        start_dt = target_dt
        end_dt = target_dt + timedelta(days=1)

        # 1. Fetch plans created on that target date
        stmt = (
            select(TrackedTradingPlan)
            .where(
                TrackedTradingPlan.created_at >= start_dt,
                TrackedTradingPlan.created_at < end_dt,
            )
            .order_by(TrackedTradingPlan.created_at.asc())
        )
        res = await session.execute(stmt)
        plans = res.scalars().all()

        evaluated_trades: List[Dict[str, Any]] = []
        winning_count = 0
        losing_count = 0
        pending_count = 0
        total_pnl = Decimal("0.0")

        best_sym: Optional[str] = None
        best_pnl: Optional[Decimal] = None
        worst_sym: Optional[str] = None
        worst_pnl: Optional[Decimal] = None

        for p in plans:
            pnl_val = Decimal(str(p.realized_pnl_pct or 0.0))
            total_pnl += pnl_val

            # Determine outcome
            if p.status in ["HIT_TP1", "HIT_TP2"] or p.prediction_result == "ACCURATE_WIN" or pnl_val > Decimal("0.0"):
                outcome = "PROFIT"
                winning_count += 1
            elif p.status == "HIT_STOP_LOSS" or p.prediction_result == "INACCURATE_LOSS" or pnl_val < Decimal("0.0"):
                outcome = "LOSS"
                losing_count += 1
            elif p.status in ["WAITING_ENTRY", "ACTIVE"]:
                outcome = "RUNNING"
                pending_count += 1
            else:
                outcome = "EXPIRED"

            if best_pnl is None or pnl_val > best_pnl:
                best_pnl = pnl_val
                best_sym = p.symbol

            if worst_pnl is None or pnl_val < worst_pnl:
                worst_pnl = pnl_val
                worst_sym = p.symbol

            bkt = "MEMECOIN" if (p.asset_class == "MEME" or any(k in (p.symbol or '') for k in ["PEPE", "DOGE", "SHIB", "WIF", "BONK"])) else ("MARGIN" if p.execution_strategy in ["SCALPING", "MOMENTUM_BREAKOUT", "BREAKOUT"] else "STABLECOIN")
            v_usd = 30.0 if bkt == "MEMECOIN" else (50.0 if bkt == "MARGIN" else 65.0)
            ref_px = float(p.entry_executed_price or p.initial_price or 1.0)
            q_coin = round(v_usd / ref_px, 6) if ref_px > 0 else 0.0

            trade_item = {
                "id": p.id,
                "plan_code": p.plan_code,
                "symbol": p.symbol,
                "title": p.title,
                "direction": p.direction,
                "asset_class": p.asset_class,
                "execution_strategy": p.execution_strategy,
                "timeframe": p.timeframe or "1h",
                "capital_bucket": bkt,
                "order_volume_usd": v_usd,
                "order_quantity": q_coin,
                "initial_price": float(p.initial_price),
                "entry_low": float(p.entry_low) if p.entry_low else None,
                "entry_high": float(p.entry_high) if p.entry_high else None,
                "entry_range": f"${float(p.entry_low):.4f} - ${float(p.entry_high):.4f}",
                "entry_executed_price": float(p.entry_executed_price) if p.entry_executed_price else None,
                "take_profit_1": float(p.take_profit_1),
                "take_profit_2": float(p.take_profit_2) if p.take_profit_2 else None,
                "take_profit_3": float(p.take_profit_3) if p.take_profit_3 else None,
                "stop_loss": float(p.stop_loss),
                "invalidation_price": float(p.invalidation_price) if p.invalidation_price else None,
                "risk_reward_ratio": float(p.risk_reward_ratio or 2.0),
                "status": p.status,
                "outcome": outcome,  # PROFIT | LOSS | RUNNING | EXPIRED
                "realized_pnl_pct": float(pnl_val),
                "holding_duration_minutes": (p.holding_duration_seconds or 0) // 60,
                "prediction_result": p.prediction_result,
                "thesis": p.thesis,
                "technical_reason": p.technical_reason or p.thesis,
                "sentiment_reason": p.sentiment_reason,
                "news_catalyst_reason": p.news_catalyst_reason,
                "news_sources_cited": p.news_sources_cited,
                "meme_hype_context": p.meme_hype_context,
                "onchain_flow_context": p.onchain_flow_context,
                "etf_macro_context": p.etf_macro_context,
                "created_at": p.created_at.isoformat() if p.created_at else None,
                "closed_at": p.closed_at.isoformat() if p.closed_at else None,
                "critique": self._generate_trade_critique(p, outcome),
            }
            evaluated_trades.append(trade_item)

        total_trades = len(evaluated_trades)
        decided_count = winning_count + losing_count
        win_rate = (winning_count / decided_count * 100.0) if decided_count > 0 else 0.0

        ai_summary = self._synthesize_daily_summary(
            target_date_str=target_date_str,
            total=total_trades,
            wins=winning_count,
            losses=losing_count,
            pending=pending_count,
            win_rate=win_rate,
            net_pnl=float(total_pnl),
            best_sym=best_sym,
            best_pnl=float(best_pnl) if best_pnl is not None else None,
            worst_sym=worst_sym,
            worst_pnl=float(worst_pnl) if worst_pnl is not None else None,
        )

        status = "FINALIZED" if pending_count == 0 else "PRELIMINARY"

        # 2. Check if report already exists in DB
        stmt_check = select(DailyTradeReport).where(DailyTradeReport.report_date == target_date_str)
        res_check = await session.execute(stmt_check)
        existing_report = res_check.scalar_one_or_none()

        json_details = json.dumps(evaluated_trades, ensure_ascii=False)

        if existing_report:
            existing_report.total_trades = total_trades
            existing_report.winning_trades = winning_count
            existing_report.losing_trades = losing_count
            existing_report.pending_trades = pending_count
            existing_report.win_rate_pct = Decimal(str(round(win_rate, 2)))
            existing_report.total_pnl_pct = total_pnl
            existing_report.best_trade_symbol = best_sym
            existing_report.best_trade_pnl_pct = best_pnl
            existing_report.worst_trade_symbol = worst_sym
            existing_report.worst_trade_pnl_pct = worst_pnl
            existing_report.trade_details = json_details
            existing_report.ai_summary_critique = ai_summary
            existing_report.status = status
            db_record = existing_report
        else:
            db_record = DailyTradeReport(
                report_date=target_date_str,
                total_trades=total_trades,
                winning_trades=winning_count,
                losing_trades=losing_count,
                pending_trades=pending_count,
                win_rate_pct=Decimal(str(round(win_rate, 2))),
                total_pnl_pct=total_pnl,
                best_trade_symbol=best_sym,
                best_trade_pnl_pct=best_pnl,
                worst_trade_symbol=worst_sym,
                worst_trade_pnl_pct=worst_pnl,
                trade_details=json_details,
                ai_summary_critique=ai_summary,
                status=status,
            )
            session.add(db_record)

        await session.commit()
        logger.info(
            "daily_trade_report_generated",
            date=target_date_str,
            total=total_trades,
            win_rate=win_rate,
            net_pnl=float(total_pnl),
        )

        return {
            "report_date": target_date_str,
            "total_trades": total_trades,
            "winning_trades": winning_count,
            "losing_trades": losing_count,
            "pending_trades": pending_count,
            "win_rate_pct": round(win_rate, 2),
            "total_pnl_pct": float(total_pnl),
            "best_trade_symbol": best_sym,
            "best_trade_pnl_pct": float(best_pnl) if best_pnl is not None else 0.0,
            "worst_trade_symbol": worst_sym,
            "worst_trade_pnl_pct": float(worst_pnl) if worst_pnl is not None else 0.0,
            "trade_details": evaluated_trades,
            "ai_summary_critique": ai_summary,
            "status": status,
        }

    async def get_report_by_date(self, session: AsyncSession, target_date_str: str) -> Dict[str, Any]:
        """Fetch report from database; if not yet generated, generate it automatically."""
        stmt = select(DailyTradeReport).where(DailyTradeReport.report_date == target_date_str)
        res = await session.execute(stmt)
        record = res.scalar_one_or_none()

        if record:
            trades = []
            if record.trade_details:
                try:
                    trades = json.loads(record.trade_details)
                except Exception:
                    trades = []

            return {
                "report_date": record.report_date,
                "total_trades": record.total_trades,
                "winning_trades": record.winning_trades,
                "losing_trades": record.losing_trades,
                "pending_trades": record.pending_trades,
                "win_rate_pct": float(record.win_rate_pct or 0.0),
                "total_pnl_pct": float(record.total_pnl_pct or 0.0),
                "best_trade_symbol": record.best_trade_symbol,
                "best_trade_pnl_pct": float(record.best_trade_pnl_pct or 0.0),
                "worst_trade_symbol": record.worst_trade_symbol,
                "worst_trade_pnl_pct": float(record.worst_trade_pnl_pct or 0.0),
                "trade_details": trades,
                "ai_summary_critique": record.ai_summary_critique,
                "status": record.status,
            }

        # Otherwise, dynamically generate report for this date
        return await self.generate_daily_report(session, target_date_str)

    async def list_available_dates(self, session: AsyncSession) -> List[str]:
        """List all distinct dates that have reports or trading activity."""
        # 1. Existing reports
        stmt_reports = select(DailyTradeReport.report_date).order_by(desc(DailyTradeReport.report_date))
        res_rep = await session.execute(stmt_reports)
        rep_dates = set(res_rep.scalars().all())

        # 2. Dates from TrackedTradingPlan
        stmt_plans = select(func.to_char(TrackedTradingPlan.created_at, "YYYY-MM-DD")).distinct()
        res_pl = await session.execute(stmt_plans)
        plan_dates = set([d for d in res_pl.scalars().all() if d])

        all_dates = sorted(list(rep_dates.union(plan_dates)), reverse=True)
        # Always ensure yesterday and today exist in suggestions
        now = datetime.now(timezone.utc)
        today = now.strftime("%Y-%m-%d")
        yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%d")

        if yesterday not in all_dates:
            all_dates.insert(0, yesterday)
        if today not in all_dates:
            all_dates.insert(0, today)

        return sorted(list(set(all_dates)), reverse=True)


# Global singleton instance
daily_report_service = DailyTradeReportService()
