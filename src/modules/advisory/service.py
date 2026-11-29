"""Advisory service orchestrating market data, news, quant, and AI scenarios."""
from typing import Dict, Any, List, Optional
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.integrations.market.binance import BinanceSpotMarketAdapter, normalize_to_usdt_pair
from src.integrations.news.rss_scraper import RSSNewsScraper
from src.modules.market.meme_price_aggregator import MemePriceAggregator
from src.modules.quant.features import QuantFeatureEngine
from src.modules.ai.scenario_synthesizer import ScenarioSynthesizer, DualScenarioResult, InvestmentPlanResult
from src.database.models import MarketIntelligenceArticle, MemeSocialSignal
from src.modules.risk.circuit_breaker import circuit_breaker

logger = get_logger("advisory_service")

class AdvisoryService:
    """End-to-end service analyzing a coin and formulating dual-scenario proposals."""

    def __init__(
        self,
        market_adapter: Optional[BinanceSpotMarketAdapter] = None,
        news_scraper: Optional[RSSNewsScraper] = None,
        synthesizer: Optional[ScenarioSynthesizer] = None,
        price_aggregator: Optional[MemePriceAggregator] = None,
    ):
        self.market = market_adapter or BinanceSpotMarketAdapter()
        self.news = news_scraper or RSSNewsScraper()
        self.synthesizer = synthesizer or ScenarioSynthesizer()
        self.price_aggregator = price_aggregator or MemePriceAggregator()

    async def analyze_coin(self, symbol: str, timeframe: str = "1h", limit_candles: int = 100) -> Dict[str, Any]:
        """Fetch live market candles, compute features, gather news, and generate dual-scenario strictly on USDT pair."""
        symbol = normalize_to_usdt_pair(symbol)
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
            "primary_direction": getattr(scenario, "primary_direction", "BULLISH"),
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
        is_bearish = getattr(scenario, "primary_direction", "BULLISH") == "BEARISH" or "BEARISH" in str(regime).upper()
        b = scenario.bullish
        d = scenario.bearish
        adv = scenario.advice

        if is_bearish:
            d_entry_low = d.entry_low if d.entry_low else round(price * 1.005, 4)
            d_entry_high = d.entry_high if d.entry_high else round(price * 1.025, 4)
            d_tp1 = d.target_tp1 if d.target_tp1 else round(price * 0.965, 4)
            d_tp2 = d.target_tp2 if d.target_tp2 else round(price * 0.935, 4)
            d_thesis = d.short_thesis or "Cấu trúc giá suy yếu, áp lực bán chi phối; canh Short khi giá hồi về kháng cự hoặc đứng ngoài bảo toàn vốn."

            return f"""🔔 [CẢNH BÁO TÍN HIỆU COIN THEO DÕI: ${sym}] 🔔
Giá hiện tại: ${price:,.4f} | Trạng thái: {regime}
Tín hiệu kích hoạt: {trigger}
📉 DỰ BÁO XU HƯỚNG: ĐI XUỐNG (BEARISH / DOWNTREND)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🔴 PHƯƠNG ÁN CHÍNH: DỰ BÁO GIÁ XUỐNG (BEARISH / SHORT - Xác suất: {int(d.probability * 100)}%):
• Vùng canh Bán / Short: ${d_entry_low:,.4f} - ${d_entry_high:,.4f}
• Mục tiêu chốt lời xuống (TP1): ${d_tp1:,.4f}
• Mục tiêu chốt lời mở rộng (TP2): ${d_tp2:,.4f}
• Cắt lỗ phòng vệ (Stop Loss): ${d.mandatory_stop_loss:,.4f}
• Tỷ lệ Lợi nhuận/Rủi ro (R:R): 1 : {d.risk_reward_ratio:.1f}
• Luận điểm giảm: {d_thesis}

🟢 KỊCH BẢN PHỤ: PHẢN ỨNG HỒI PHỤC (BULLISH - Xác suất: {int(b.probability * 100)}%):
• Vùng kháng cự cần vượt qua: ${b.entry_high:,.4f}
• Mục tiêu kỳ vọng nếu đảo chiều: ${b.target_tp1:,.4f}

⚠️ NGUYÊN TẮC: Trend đang DOWN - KHÔNG ÉP VÀO LỆNH MUA (LONG) ĐỂ BẮT ĐÁY!
Ưu tiên đứng ngoài bảo toàn vốn (Stand-Aside) hoặc chỉ mở lệnh Short nếu giao dịch phái sinh.

💡 ĐỀ XUẤT HÀNH ĐỘNG CỤ THỂ:
- Chưa có vị thế: {adv.unpositioned_trader}
- Đang có hàng: {adv.positioned_trader}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
[ 🛡️ ĐỨNG NGOÀI (BẢO TOÀN VỐN) ]    [ 🔴 DUYỆT LỆNH SHORT ]    [ ❌ BỎ QUA ]"""

        return f"""🔔 [CẢNH BÁO TÍN HIỆU COIN THEO DÕI: ${sym}] 🔔
Giá hiện tại: ${price:,.4f} | Trạng thái: {regime}
Tín hiệu kích hoạt: {trigger}
📈 DỰ BÁO XU HƯỚNG: TĂNG GIÁ (BULLISH)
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

    async def generate_investment_plan(
        self,
        symbol: str,
        asset_class: Optional[str] = None,
        contract_address: Optional[str] = None,
        timeframe: str = "1h",
        session: Optional[AsyncSession] = None,
    ) -> Dict[str, Any]:
        """Produce a comprehensive investment plan tailored for either Meme or Mainstream coins."""
        logger.info("generating_investment_plan_started", symbol=symbol, asset_class=asset_class)

        # 1. Fetch live quote via multi-exchange meme aggregator (no synthetic fallback)
        query = contract_address or symbol
        quote = await self.price_aggregator.fetch_token_quote(query, allow_fallback=False)
        current_price = float(quote.get("price_usd", 0.0)) if quote and not quote.get("is_fallback") else 0.0
        token_name = (quote or {}).get("name", symbol)
        network = (quote or {}).get("network", "SOLANA")
        ca = (quote or {}).get("contract_address") or contract_address

        if current_price <= 0 and (contract_address or symbol.startswith("$") or (asset_class or "").upper() == "MEME_COIN"):
            logger.warning("advisory_plan_skipped_no_live_quote", symbol=symbol, query=query)
            return {"symbol": symbol, "current_price": 0.0, "data_unavailable": True}

        # 2. Determine Asset Class if AUTO
        if not asset_class or asset_class.upper() == "AUTO":
            if contract_address or (quote and quote.get("exchange") == "DexScreener") or symbol.startswith("$") or "/" not in symbol:
                asset_class = "MEME_COIN"
            else:
                asset_class = "MAINSTREAM_ALTCOIN"
        else:
            asset_class = asset_class.upper()

        onchain_flows = []
        etf_items = []
        forex_items = []
        meme_signal = None

        # 3. Pull context from database if session is available
        if session:
            try:
                if asset_class == "MEME_COIN":
                    sym_clean = symbol.replace("$", "").split("/")[0]
                    stmt_m = select(MemeSocialSignal).where(
                        (MemeSocialSignal.token_symbol.ilike(f"%{sym_clean}%")) |
                        (MemeSocialSignal.contract_address == ca)
                    ).order_by(desc(MemeSocialSignal.detected_at)).limit(1)
                    res_m = await session.execute(stmt_m)
                    sig = res_m.scalar_one_or_none()
                    if sig:
                        meme_signal = {
                            "token_symbol": sig.token_symbol,
                            "token_name": sig.token_name,
                            "network": sig.network,
                            "contract_address": sig.contract_address,
                            "hype_score": sig.hype_score,
                            "velocity_pct": sig.velocity_pct,
                            "source_platform": sig.source_platform,
                            "raw_content": sig.raw_content,
                        }
                else:
                    from src.integrations.market_data.feeds import real_feed_filter
                    # Query ONCHAIN_FLOW
                    stmt_f = select(MarketIntelligenceArticle).where(
                        MarketIntelligenceArticle.category == "ONCHAIN_FLOW",
                        real_feed_filter(),
                    ).order_by(desc(MarketIntelligenceArticle.published_at)).limit(2)
                    res_f = await session.execute(stmt_f)
                    onchain_flows = [{"title": a.title, "impact_level": a.impact_level, "flow_volume_usd": float(a.flow_volume_usd or 0)} for a in res_f.scalars().all()]

                    # Query ETF_FLOW
                    stmt_e = select(MarketIntelligenceArticle).where(
                        MarketIntelligenceArticle.category == "ETF_FLOW",
                        real_feed_filter(),
                    ).order_by(desc(MarketIntelligenceArticle.published_at)).limit(2)
                    res_e = await session.execute(stmt_e)
                    etf_items = [{"title": a.title, "etf_net_inflow_usd": float(a.etf_net_inflow_usd or 0)} for a in res_e.scalars().all()]
            except Exception as exc:
                logger.warning("db_context_query_failed", error=str(exc))

        # 4. Fetch technical candles for mainstream coins
        quant_features = {"current_price": current_price, "market_regime": "RANGING_ACCUMULATION"}
        if asset_class == "MAINSTREAM_ALTCOIN":
            try:
                candles = await self.market.fetch_historical_candles(symbol, timeframe, limit=50)
                if candles:
                    quant_features = QuantFeatureEngine.extract_summary_features(candles)
            except Exception:
                atr_val = current_price * 0.025
                quant_features = {
                    "current_price": current_price,
                    "atr_14": atr_val,
                    "rsi_14": 52.5,
                    "market_regime": "BULLISH_CONSOLIDATION",
                    "trigger_signal_type": "PULLBACK_EMA_SUPPORT",
                }

        # 5. Synthesize investment plan
        plan_obj: InvestmentPlanResult = self.synthesizer.generate_investment_plan(
            symbol=symbol,
            asset_class=asset_class,
            current_price=current_price,
            quant_features=quant_features,
            onchain_flows=onchain_flows,
            etf_items=etf_items,
            forex_items=forex_items,
            meme_signal=meme_signal,
            quote_info=quote,
            timeframe=timeframe,
        )

        plan_dict = plan_obj.model_dump()
        plan_dict.update({
            "token_name": token_name,
            "network": network,
            "contract_address": ca,
            "exchange": (quote or {}).get("exchange", "Auto"),
            "change_24h_pct": (quote or {}).get("change_24h_pct", 0.0),
            "volume_24h_usd": (quote or {}).get("volume_24h_usd", 0.0),
            "liquidity_usd": (quote or {}).get("liquidity_usd", 0.0),
            "circuit_breaker_active": circuit_breaker.is_currently_paused,
            "circuit_breaker_reason": circuit_breaker._trip_reason if circuit_breaker.is_currently_paused else None,
        })

        logger.info("generating_investment_plan_completed", symbol=symbol, asset_class=asset_class)
        return plan_dict

    async def get_active_market_opportunities(self, session: AsyncSession) -> List[Dict[str, Any]]:
        """Scan top trending Meme signals and top Mainstream coins to deliver curated opportunities."""
        opportunities = []

        # 1. Top 3 Meme Opportunities with High Hype
        stmt_meme = select(MemeSocialSignal).where(
            MemeSocialSignal.is_high_value.is_(True)
        ).order_by(desc(MemeSocialSignal.hype_score)).limit(3)
        res_meme = await session.execute(stmt_meme)
        top_memes = res_meme.scalars().all()

        for m in top_memes:
            try:
                sym = m.token_symbol if m.token_symbol.startswith("$") else f"${m.token_symbol}"
                plan = await self.generate_investment_plan(
                    symbol=sym,
                    asset_class="MEME_COIN",
                    contract_address=m.contract_address,
                    session=session,
                )
                opportunities.append(plan)
            except Exception as exc:
                logger.warning("failed_generating_meme_opp", symbol=m.token_symbol, error=str(exc))

        # 2. Top 2 Mainstream Opportunities (BTC/USDT and SOL/USDT)
        for sym in ["BTC/USDT", "SOL/USDT"]:
            try:
                plan = await self.generate_investment_plan(
                    symbol=sym,
                    asset_class="MAINSTREAM_ALTCOIN",
                    session=session,
                )
                opportunities.append(plan)
            except Exception as exc:
                logger.warning("failed_generating_mainstream_opp", symbol=sym, error=str(exc))

        return opportunities
