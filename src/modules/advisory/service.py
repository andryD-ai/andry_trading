"""Advisory service orchestrating market data, news, quant, and AI scenarios."""
from typing import Dict, Any, List, Optional
from src.core.logging import get_logger
from src.integrations.market.binance import BinanceSpotMarketAdapter
from src.integrations.news.rss_scraper import RSSNewsScraper
from src.modules.quant.features import QuantFeatureEngine
from src.modules.ai.scenario_synthesizer import ScenarioSynthesizer, DualScenarioResult

logger = get_logger("advisory_service")

class AdvisoryService:
    """End-to-end service analyzing a coin and formulating dual-scenario proposals."""

    def __init__(
        self,
        market_adapter: Optional[BinanceSpotMarketAdapter] = None,
        news_scraper: Optional[RSSNewsScraper] = None,
        synthesizer: Optional[ScenarioSynthesizer] = None,
    ):
        self.market = market_adapter or BinanceSpotMarketAdapter()
        self.news = news_scraper or RSSNewsScraper()
        self.synthesizer = synthesizer or ScenarioSynthesizer()

    async def analyze_coin(self, symbol: str, timeframe: str = "1h", limit_candles: int = 100) -> Dict[str, Any]:
        """Fetch live market candles, compute features, gather news, and generate dual-scenario."""
        logger.info("advisory_analysis_started", symbol=symbol, timeframe=timeframe)

        # 1. Fetch candles
        candles = await self.market.fetch_historical_candles(
            symbol=symbol,
            timeframe=timeframe,
            limit=limit_candles
        )

        # 2. Extract technical features & signals
        quant_features = QuantFeatureEngine.extract_summary_features(candles)

        # 3. Gather relevant news headlines
        base_asset = symbol.split("/")[0].upper()
        all_news = await self.news.fetch_all_latest_news(limit_per_source=5)
        matched_headlines = [
            n.title for n in all_news
            if base_asset in n.symbols_mentioned or base_asset in n.title.upper()
        ]

        # 4. Synthesize dual scenarios
        scenario: DualScenarioResult = await self.synthesizer.generate_dual_scenario(
            symbol=symbol,
            quant_features=quant_features,
            news_headlines=matched_headlines,
        )

        # 5. Format Telegram-ready text message
        telegram_message = self.format_telegram_alert(scenario, quant_features)

        result = {
            "symbol": symbol,
            "timeframe": timeframe,
            "current_price": quant_features["current_price"],
            "market_regime": quant_features["market_regime"],
            "trigger_signal": quant_features["trigger_signal_type"],
            "quant_features": quant_features,
            "news_count": len(matched_headlines),
            "bullish_opportunity": scenario.bullish.model_dump(),
            "downside_risks": scenario.bearish.model_dump(),
            "actionable_advice": scenario.advice.model_dump(),
            "reasoning": scenario.reasoning.model_dump() if scenario.reasoning else None,
            "telegram_formatted_message": telegram_message,
        }

        logger.info("advisory_analysis_completed", symbol=symbol, price=result["current_price"])
        return result

    @staticmethod
    def format_telegram_alert(scenario: DualScenarioResult, quant_features: Dict[str, Any]) -> str:
        """Format an actionable, formatted markdown message for Telegram Bot."""
        sym = scenario.symbol
        price = scenario.current_price
        regime = scenario.market_regime
        trigger = quant_features.get("trigger_signal_type", "UPDATE")
        b = scenario.bullish
        d = scenario.bearish
        adv = scenario.advice

        return f"""🔔 [CẢNH BÁO TÍN HIỆU COIN THEO DÕI: ${sym}] 🔔
Giá hiện tại: ${price:,.4f} | Trạng thái: {regime}
Tín hiệu kích hoạt: {trigger}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🟢 PHƯƠNG ÁN CƠ HỘI (BULLISH - Xác suất: {int(b.probability * 100)}%):
• Vùng mua kỳ vọng: ${b.entry_low:,.4f} - ${b.entry_high:,.4f}
• Mục tiêu chốt lời (TP1): ${b.target_tp1:,.4f}
• Mục tiêu mở rộng (TP2): ${b.target_tp2 or b.target_tp1 * 1.05:,.4f}
• Tỷ lệ Lợi nhuận/Rủi ro (R:R): 1 : {b.risk_reward_ratio:.1f}
• Luận điểm: {b.thesis}

🔴 RỦI RO GIẢM GIÁ & PHÒNG THỦ (BEARISH):
• Mức giá vô hiệu hóa kịch bản: ${d.invalidation_price:,.4f}
• Cắt lỗ bắt buộc (Stop Loss): ${d.mandatory_stop_loss:,.4f}
• Kịch bản sụt giảm xấu nhất: {d.worst_case_drawdown_pct:.1f}%
• Yếu tố rủi ro: {", ".join(d.key_risk_factors)}

💡 ĐỀ XUẤT HÀNH ĐỘNG CỤ THỂ:
- Chưa có vị thế: {adv.unpositioned_trader}
- Đang có hàng: {adv.positioned_trader}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
[ ✅ DUYỆT ĐẶT LỆNH ]    [ 📊 XEM BIỂU ĐỒ ]    [ ❌ BỎ QUA ]"""
