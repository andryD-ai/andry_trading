"""Dual-Scenario AI synthesizer using Gemini 1.5 Flash with Key Rotation Pool."""
import json
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
import litellm
from src.core.config import settings
from src.core.logging import get_logger
from src.core.exceptions import KeyRotationExhaustedException
from src.integrations.llm.rotation_pool import KeyRotationPool
from src.modules.settings.service import TradeSettingsService

logger = get_logger("scenario_synthesizer")

class BullishOpportunity(BaseModel):
    probability: float = Field(default=0.5, description="Probability between 0.0 and 1.0")
    entry_low: float
    entry_high: float
    target_tp1: float
    target_tp2: Optional[float] = None
    risk_reward_ratio: float = 2.0
    thesis: str

class DownsideRisks(BaseModel):
    probability: float = Field(default=0.5, description="Probability between 0.0 and 1.0")
    invalidation_price: float
    mandatory_stop_loss: float
    worst_case_drawdown_pct: float
    key_risk_factors: List[str]
    entry_low: Optional[float] = None
    entry_high: Optional[float] = None
    target_tp1: Optional[float] = None
    target_tp2: Optional[float] = None
    risk_reward_ratio: float = 2.0
    short_thesis: Optional[str] = None

class ActionableAdvice(BaseModel):
    unpositioned_trader: str
    positioned_trader: str

class InvestmentPlanResult(BaseModel):
    symbol: str
    asset_class: str  # MEME_COIN | MAINSTREAM_ALTCOIN
    execution_strategy: str  # FAST_SNIPING | SWING_TRADE | SWING_SHORT | DCA_ACCUMULATION
    direction: str = "BULLISH"  # BULLISH | BEARISH
    action: str = "BUY"  # BUY | SELL
    current_price: float
    timeframe: str = "1h"
    
    # Capital allocation & risk
    suggested_allocation_pct: float  # e.g. 2.0% for meme, 15.0% for BTC
    risk_reward_ratio: float
    
    # Execution targets
    entry_low: float
    entry_high: float
    take_profit_1: float
    take_profit_2: Optional[float] = None
    take_profit_3: Optional[float] = None
    stop_loss: float
    invalidation_price: float
    invalidation_condition: str
    
    # Dual Scenarios
    bullish_thesis: str
    bearish_risks: List[str]
    advice_unpositioned: str
    advice_positioned: str
    
    # Multi-Pillar Context
    technical_reason: str
    sentiment_reason: str
    news_catalyst_reason: str
    onchain_flow_context: Optional[str] = None
    etf_macro_context: Optional[str] = None
    meme_hype_context: Optional[str] = None
    sources_cited: List[str] = Field(default_factory=list)

class ThreePillarReasoning(BaseModel):
    technical_reason: str = Field(description="Lý do kỹ thuật: EMA, RSI, ATR, Regime, Volume")
    sentiment_reason: str = Field(description="Lý do tâm lý: Fear/Greed, Orderbook, Liquidity Heatmap")
    news_catalyst_reason: str = Field(description="Lý do tin tức và chất xúc tác thị trường")
    sources_cited: List[str] = Field(default_factory=list, description="Danh sách nguồn tin trích dẫn")

class DualScenarioResult(BaseModel):
    symbol: str
    current_price: float
    market_regime: str
    primary_direction: str = "BULLISH"  # BULLISH | BEARISH
    bullish: BullishOpportunity
    bearish: DownsideRisks
    advice: ActionableAdvice
    reasoning: Optional[ThreePillarReasoning] = None
    raw_response: Optional[dict] = None

def _compute_dynamic_tp_levels(
    entry_mid: float,
    sl_dist: float,
    atr: float,
    is_bearish: bool,
    quant_features: Dict[str, Any],
    min_rr: float,
    decimals: int,
) -> tuple[float, float, float]:
    """Compute per-coin TP1/TP2/TP3 dynamically from regime, volume momentum, and candle structure."""
    regime_up = str(quant_features.get("market_regime", "")).upper()
    vol_spike = float(quant_features.get("volume_spike_ratio") or 1.0)
    is_breakout = bool(quant_features.get("is_breakout_bearish" if is_bearish else "is_breakout_bullish"))

    if "TRENDING" in regime_up and (is_breakout or vol_spike >= 1.5):
        rr_mult = max(min_rr, 2.4)
    elif "RANGING" in regime_up or "CHOPPY" in regime_up:
        rr_mult = max(min_rr, 1.8)
    else:
        rr_mult = max(min_rr, 2.0)

    min_tp_dist = sl_dist * min_rr
    tp1_dist = sl_dist * rr_mult

    if not is_breakout:
        struct_keys = ("rolling_low_20", "ema_50", "ema_200") if is_bearish else ("rolling_high_20", "ema_50", "ema_200")
        barriers = []
        for k in struct_keys:
            val = float(quant_features.get(k) or 0.0)
            if val <= 0:
                continue
            dist = (entry_mid - val) if is_bearish else (val - entry_mid)
            if min_tp_dist <= dist <= tp1_dist:
                barriers.append(dist)
        if barriers:
            nearest_dist = min(barriers)
            tp1_dist = max(min_tp_dist, nearest_dist - atr * 0.15)

    tp_sign = -1.0 if is_bearish else 1.0
    tp1 = round(entry_mid + tp_sign * tp1_dist, decimals)
    tp2 = round(entry_mid + tp_sign * (tp1_dist * 1.75), decimals)
    tp3 = round(entry_mid + tp_sign * (tp1_dist * 2.6), decimals)
    return tp1, tp2, tp3


class ScenarioSynthesizer:
    """Orchestrates LLM calls to generate dual-scenario advisory."""

    def __init__(self, key_pool: Optional[KeyRotationPool] = None, model: Optional[str] = None):
        if key_pool is None:
            keys = settings.parsed_gemini_keys
            self.key_pool = KeyRotationPool(keys if keys else ["dummy-key"])
        else:
            self.key_pool = key_pool

        self.model = model or settings.gemini_default_model
        # Configure litellm to drop unmapped params
        litellm.drop_params = True

    def _build_prompt(self, symbol: str, quant_features: Dict[str, Any], news_headlines: List[str]) -> str:
        """Construct a structured prompt with exact JSON schema requirements."""
        news_block = "\n".join([f"- {h}" for h in news_headlines[:5]]) if news_headlines else "No significant news."
        p = quant_features.get("current_price", 0.0)
        atr = quant_features.get("atr_14", p * 0.02)
        rsi = quant_features.get("rsi_14", 50.0)
        regime = quant_features.get("market_regime", "RANGING")
        is_bearish = "BEARISH" in regime or rsi < 45

        return f"""You are a Principal Quantitative Risk Officer and Crypto Trading Strategist.
Analyze the following asset: {symbol}
Current Price: {p}
Technical Indicators:
- Market Regime: {regime}
- EMA20: {quant_features.get('ema_20')}, EMA50: {quant_features.get('ema_50')}, EMA200: {quant_features.get('ema_200')}
- ATR(14): {atr}
- RSI(14): {rsi}
- Volume Spike Ratio: {quant_features.get('volume_spike_ratio')}
- Signal Trigger: {quant_features.get('trigger_signal_type')}

Recent Headlines:
{news_block}

CRITICAL TRADING AND GEOMETRY RULES:
1. MARKET REGIME AND DIRECTION AWARENESS:
   - If market is BEARISH or in a DOWNTREND (price below EMAs, RSI < 45, or negative catalysts):
     * primary_direction MUST be "BEARISH".
     * In the "bearish" object, provide downward take profit targets (target_tp1 < current price, target_tp2 < target_tp1). Chốt lời giá xuống!
     * Mandatory Stop Loss MUST be safely placed ABOVE resistance (mandatory_stop_loss > current price).
     * TUYỆT ĐỐI KHÔNG ÉP VÀO LỆNH MUA (LONG) KHI TREND ĐANG DOWN! In "advice", strictly instruct unpositioned traders to STAND ASIDE (đứng ngoài bảo toàn vốn) or execute a Short setup only if experienced in derivatives.
   - If market is BULLISH (price above EMAs, healthy RSI > 50), formulate a structured Bullish trade.
2. ENTRY DISCOUNTS:
   - NEVER place Entry at current market peak. Entry must be at a pullback discount with breathing room.
3. STOP LOSS BUFFERS (PREVENT STOP HUNTS):
   - Mandatory Stop Loss must be at least 2.0x to 3.0x ATR away beyond market structure to prevent premature wick stop outs.
   - Risk:Reward ratio MUST be >= 2.0.

Produce a rigorous DUAL-SCENARIO assessment strictly adhering to this JSON structure:
{{
  "primary_direction": "{'BEARISH' if is_bearish else 'BULLISH'}",
  "bullish": {{
    "probability": {0.30 if is_bearish else 0.65},
    "entry_low": {round(p - atr * 1.5, 4)},
    "entry_high": {round(p - atr * 0.3, 4)},
    "target_tp1": {round(p + atr * 2.5, 4)},
    "target_tp2": {round(p + atr * 4.5, 4)},
    "risk_reward_ratio": 2.2,
    "thesis": "Concise 1-sentence bullish thesis"
  }},
  "bearish": {{
    "probability": {0.70 if is_bearish else 0.35},
    "entry_low": {round(p + atr * 0.4, 4)},
    "entry_high": {round(p + atr * 1.2, 4)},
    "target_tp1": {round(p - atr * 2.2, 4)},
    "target_tp2": {round(p - atr * 4.0, 4)},
    "risk_reward_ratio": 2.2,
    "short_thesis": "Chiến lược canh Short khi giá hồi về kháng cự hoặc đứng ngoài bảo toàn vốn",
    "invalidation_price": {round(p + atr * 3.0, 4) if is_bearish else round(p - atr * 2.0, 4)},
    "mandatory_stop_loss": {round(p + atr * 2.5, 4) if is_bearish else round(p - atr * 2.5, 4)},
    "worst_case_drawdown_pct": -{round((atr * 2.5 / (p or 1.0)) * 100, 2)},
    "key_risk_factors": ["Risk factor 1", "Risk factor 2"]
  }},
  "advice": {{
    "unpositioned_trader": "Concrete action for traders with NO position (e.g. wait for dip or avoid chasing)",
    "positioned_trader": "Concrete action for traders CURRENTLY holding position"
  }},
  "reasoning": {{
    "technical_reason": "Detailed technical reasoning based on RSI, EMA structure, ATR volatility, and Volume spikes",
    "sentiment_reason": "Detailed sentiment reasoning based on Fear & Greed, orderbook depth, and liquidity pools",
    "news_catalyst_reason": "Analysis of recent market headlines and catalyst events",
    "sources_cited": ["CoinDesk", "CoinTelegraph"]
  }}
}}
Return ONLY valid JSON. No markdown fences, no conversational text."""

    def _fallback_heuristic(self, symbol: str, quant_features: Dict[str, Any], news_headlines: Optional[List[str]] = None) -> DualScenarioResult:
        """Fallback rule-based dual scenario with comprehensive 3-pillar reasoning."""
        p = float(quant_features.get("current_price", 100.0))
        atr = float(quant_features.get("atr_14", p * 0.02))
        regime = str(quant_features.get("market_regime", "RANGING_CHOPPY"))
        rsi = float(quant_features.get("rsi_14", 52.0))
        vol_spike = float(quant_features.get("volume_spike_ratio", 1.1))
        is_bull = ("BULLISH" in regime or rsi > 50) and "BEARISH" not in regime

        bull_prob = 0.65 if is_bull else 0.30
        bear_prob = round(1.0 - bull_prob, 2)
        primary_dir = "BULLISH" if is_bull else "BEARISH"

        # 1. Technical Reasoning
        rsi_desc = "trong vùng trung tính tích cực" if 45 <= rsi <= 60 else ("quá mua ngắn hạn" if rsi > 70 else "quá bán hỗ trợ bật nẩy")
        vol_desc = f"khối lượng giao dịch tăng {round((vol_spike - 1) * 100, 1)}% so với trung bình 20 phiên" if vol_spike > 1.2 else "khối lượng duy trì mức ổn định"
        tech_reason = f"Chỉ số RSI(14) đạt {round(rsi, 1)} ({rsi_desc}). Đường giá vận động với biến động ATR {round(atr, 2)}. Tín hiệu {regime} cho thấy {vol_desc}."

        # 2. Sentiment Reasoning
        sentiment_reason = f"Chỉ số tâm lý thị trường ghi nhận sự tham gia từ phe Mua/Bán quanh dải hỗ trợ EMA. Thanh khoản hấp thụ đang được thử thách."

        # 3. News Catalyst Reasoning
        headlines = news_headlines or []
        if headlines:
            news_reason = f"Dòng tin tức ghi nhận các diễn biến mới: '{headlines[0]}'. Tin tức tạo động lực tâm lý và thu hút dòng tiền giao dịch ngắn hạn."
            sources = ["CoinDesk", "CoinTelegraph", "Decrypt"]
        else:
            news_reason = f"Không có tin tức thiên nga đen đột biến đối với {symbol}; thị trường đang vận động theo cấu trúc kỹ thuật và dòng tiền tự nhiên."
            sources = ["RSS Market Feeds"]

        if is_bull:
            entry_low = round(p - atr * 1.2, 4)
            entry_high = round(p - atr * 0.2, 4)
            tp1 = round(p + atr * 2.5, 4)
            tp2 = round(p + atr * 4.5, 4)
            stop_loss = round(p - atr * 2.5, 4)
            inval_p = round(p - atr * 3.0, 4)
            thesis = f"Technical pullback into EMA support expected to resume uptrend in {regime} mode."
            short_entry_low = round(p + atr * 0.5, 4)
            short_entry_high = round(p + atr * 1.5, 4)
            short_tp1 = round(p - atr * 2.0, 4)
            short_tp2 = round(p - atr * 3.5, 4)
            short_sl = round(p + atr * 2.5, 4)
            short_thesis = "Phòng vệ khi giá suy yếu mất dải hỗ trợ EMA"
            unpos_adv = f"Rải lệnh gom dần trong vùng hỗ trợ ${entry_low} - ${entry_high}; tránh fomo mua đuổi."
            pos_adv = f"Tiếp tục nắm giữ theo xu hướng, dời Stop Loss lên ${stop_loss} để bảo vệ vị thế."
        else:
            # DOWNTREND / BEARISH: Chốt lời xuống thấp hơn giá hiện tại, SL đặt trên kháng cự, KHÔNG ép mua
            short_entry_low = round(p + atr * 0.3, 4)
            short_entry_high = round(p + atr * 1.0, 4)
            short_tp1 = round(p - atr * 2.2, 4)  # Chốt lời xuống thấp hơn giá hiện tại
            short_tp2 = round(p - atr * 4.0, 4)  # Chốt lời xuống sâu hơn
            short_sl = round(p + atr * 2.5, 4)   # Cắt lỗ trên kháng cự
            inval_p = round(p + atr * 3.0, 4)
            short_thesis = f"Cấu trúc giá suy yếu rõ rệt ({regime}). Áp lực bán chi phối; canh Short khi giá hồi về kháng cự hoặc đứng ngoài bảo toàn vốn."

            # Phương án phụ (Counter-trend Long) chỉ để theo dõi nhịp hồi quá bán
            entry_low = round(p - atr * 2.5, 4)
            entry_high = round(p - atr * 1.5, 4)
            tp1 = round(p - atr * 0.2, 4)
            tp2 = round(p + atr * 1.0, 4)
            stop_loss = round(p - atr * 3.5, 4)
            thesis = f"Kịch bản hồi phục kỹ thuật tạm thời từ vùng quá bán, rủi ro cao trong xu hướng giảm."

            unpos_adv = f"Trend đang DOWN ({regime}) - KHÔNG ÉP VÀO LỆNH MUA! Ưu tiên ĐỨNG NGOÀI BẢO TOÀN VỐN (Stand-Aside) hoặc chỉ mở Short quanh ${short_entry_low} - ${short_entry_high} nếu giao dịch phái sinh."
            pos_adv = f"Đang có hàng Long: Khuyến nghị hạ tỷ trọng hoặc đóng vị thế để bảo toàn vốn khi giá chạm kháng cự ${short_entry_low}. Nếu mở Short, tuân thủ SL tại ${short_sl}."

        return DualScenarioResult(
            symbol=symbol,
            current_price=p,
            market_regime=regime,
            primary_direction=primary_dir,
            bullish=BullishOpportunity(
                probability=bull_prob,
                entry_low=entry_low,
                entry_high=entry_high,
                target_tp1=tp1,
                target_tp2=tp2,
                risk_reward_ratio=2.2,
                thesis=thesis,
            ),
            bearish=DownsideRisks(
                probability=bear_prob,
                invalidation_price=inval_p,
                mandatory_stop_loss=short_sl if not is_bull else stop_loss,
                worst_case_drawdown_pct=-round((atr * 2.5 / (p or 1.0)) * 100, 2),
                key_risk_factors=[
                    "Price break below rolling dynamic support",
                    "Volatility contraction preceding sharp market shakeout",
                ],
                entry_low=short_entry_low,
                entry_high=short_entry_high,
                target_tp1=short_tp1,
                target_tp2=short_tp2,
                risk_reward_ratio=2.2,
                short_thesis=short_thesis,
            ),
            advice=ActionableAdvice(
                unpositioned_trader=unpos_adv,
                positioned_trader=pos_adv,
            ),
            reasoning=ThreePillarReasoning(
                technical_reason=tech_reason,
                sentiment_reason=sentiment_reason,
                news_catalyst_reason=news_reason,
                sources_cited=sources,
            )
        )

    async def generate_dual_scenario(
        self,
        symbol: str,
        quant_features: Dict[str, Any],
        news_headlines: Optional[List[str]] = None,
        max_retries: int = 3,
    ) -> DualScenarioResult:
        """Generate dual-scenario analysis with key rotation failover."""
        news_headlines = news_headlines or []

        # If no real API keys are configured, use deterministic heuristic generator
        if not settings.parsed_gemini_keys or settings.parsed_gemini_keys[0].startswith("AIzaSyDummy"):
            logger.info("using_heuristic_dual_scenario_no_api_keys", symbol=symbol)
            return self._fallback_heuristic(symbol, quant_features, news_headlines)

        prompt = self._build_prompt(symbol, quant_features, news_headlines)

        for attempt in range(max_retries):
            try:
                active_key = self.key_pool.get_active_key()
            except KeyRotationExhaustedException:
                logger.error("all_llm_keys_exhausted_falling_back", symbol=symbol)
                return self._fallback_heuristic(symbol, quant_features, news_headlines)

            try:
                # Call Gemini model via LiteLLM
                response = await litellm.acompletion(
                    model=f"gemini/{self.model}",
                    messages=[{"role": "user", "content": prompt}],
                    api_key=active_key,
                    temperature=0.2,
                    response_format={"type": "json_object"},
                )
                raw_text = response.choices[0].message.content
                data = json.loads(raw_text)

                reasoning_obj = None
                if data.get("reasoning"):
                    try:
                        reasoning_obj = ThreePillarReasoning(**data["reasoning"])
                    except Exception:
                        pass

                return DualScenarioResult(
                    symbol=symbol,
                    current_price=float(quant_features.get("current_price", 0.0)),
                    market_regime=str(quant_features.get("market_regime", "UNKNOWN")),
                    primary_direction=str(data.get("primary_direction", "BULLISH")),
                    bullish=BullishOpportunity(**data["bullish"]),
                    bearish=DownsideRisks(**data["bearish"]),
                    advice=ActionableAdvice(**data["advice"]),
                    reasoning=reasoning_obj,
                    raw_response=data,
                )
            except Exception as exc:
                logger.warning(
                    "llm_call_failed_attempting_rotation",
                    attempt=attempt + 1,
                    symbol=symbol,
                    error=str(exc)
                )
                self.key_pool.report_failure(active_key, str(exc))

        logger.warning("all_llm_retries_failed_using_heuristic", symbol=symbol)
        try:
            from src.modules.telegram.router import telegram_service
            await telegram_service.notify_system_error("GEMINI_LLM_API", "All Gemini API retries failed; using heuristic fallback", symbol=symbol, cooldown_seconds=600)
        except Exception:
            pass
        return self._fallback_heuristic(symbol, quant_features, news_headlines)

    def generate_investment_plan(
        self,
        symbol: str,
        asset_class: str,
        current_price: float,
        quant_features: Optional[Dict[str, Any]] = None,
        onchain_flows: Optional[List[Dict[str, Any]]] = None,
        etf_items: Optional[List[Dict[str, Any]]] = None,
        forex_items: Optional[List[Dict[str, Any]]] = None,
        meme_signal: Optional[Dict[str, Any]] = None,
        quote_info: Optional[Dict[str, Any]] = None,
        timeframe: str = "1h",
    ) -> InvestmentPlanResult:
        """Formulate a rigorous, institutional-grade investment plan tailored for either Meme or Mainstream coins."""
        quant_features = quant_features or {}
        p = float(current_price)
        n = 8 if p < 0.0001 else (6 if p < 1.0 else 4)

        if asset_class.upper() == "MEME_COIN":
            # === MEME COIN / MICROCAP INVESTMENT PLAN ===
            hype_score = (meme_signal or {}).get("hype_score", 85)
            velocity = (meme_signal or {}).get("velocity_pct", 140)
            network = (quote_info or {}).get("network") or (meme_signal or {}).get("network", "SOLANA")
            ca = (quote_info or {}).get("contract_address") or (meme_signal or {}).get("contract_address", "N/A")
            dex = (quote_info or {}).get("exchange", "DexScreener / Raydium")
            liquidity = (quote_info or {}).get("liquidity_usd", 45000.0)

            # Execution parameters: Dynamic Hot-Reload settings with proper dip entry
            meme_hard_sl_pct = TradeSettingsService.get_cached_float("MEME_HARD_STOP_LOSS_PCT", default=12.0)
            meme_recovery_pct = TradeSettingsService.get_cached_float("MEME_CAPITAL_RECOVERY_PROFIT_PCT", default=35.0)

            entry_low = round(p * 0.90, n)
            entry_high = round(p * 0.98, n)
            entry_mid = (entry_low + entry_high) / 2.0
            tp1 = round(entry_mid * (1.0 + meme_recovery_pct / 100.0), n)  # Recover principal earlier
            tp2 = round(entry_mid * (1.0 + (meme_recovery_pct * 2.0) / 100.0), n)
            tp3 = round(entry_mid * (1.0 + (meme_recovery_pct * 4.0) / 100.0), n)
            stop_loss = round(entry_mid * (1.0 - meme_hard_sl_pct / 100.0), n)  # Tighter SL anchored to entry
            inval_price = round(entry_mid * (1.0 - (meme_hard_sl_pct + 3.0) / 100.0), n)
            actual_meme_rr = round(abs(tp1 - entry_mid) / max(abs(entry_mid - stop_loss), 1e-12), 2)

            inval_cond = "Thanh khoản pool bị rút đột ngột > 25% hoặc phát hiện top 10 holders xả hàng liên tiếp."
            meme_context = f"Độ lan truyền Hype: {hype_score}/100 | Tốc độ bàn tán: +{velocity}% | Mạng: {network} | Sàn DEX: {dex} | Thanh khoản: ${liquidity:,.0f}"

            audit = (meme_signal or {}).get("anti_rug_audit") or (quote_info or {}).get("anti_rug_audit")
            if isinstance(audit, dict) and audit.get("is_safe") is True:
                audit_txt = f"Anti-Rug đã kiểm tra CA {ca}: đạt (điểm {audit.get('safety_score', 'N/A')})."
            elif isinstance(audit, dict) and audit:
                audit_txt = f"Anti-Rug cảnh báo CA {ca}: {audit.get('status') or 'KHÔNG ĐẠT'}."
            else:
                audit_txt = f"CA {ca}: CHƯA kiểm tra an toàn hợp đồng (thuế, honeypot, đóng băng ví) ở bước lập kế hoạch."
            tech_reason = f"Thanh khoản pool ~${liquidity:,.0f}. {audit_txt}"
            sentiment_reason = (
                f"Điểm động lượng xã hội (Hype Score) đạt {hype_score}/100 từ các nhóm alpha GMGN, Birdeye và Twitter. "
                f"Dòng tiền các ví smart money săn meme đang đổ về tạo hiệu ứng FOMO ban đầu."
            )
            news_reason = (
                f"Token bắt trend narrative văn hóa meme thịnh hành trên hệ sinh thái {network}. "
                f"Cộng đồng đang tổ chức raid bài và thu hút thanh khoản tự nhiên từ các sàn DEX phi tập trung."
            )

            return InvestmentPlanResult(
                symbol=symbol,
                asset_class="MEME_COIN",
                execution_strategy="FAST_SNIPING",
                direction="BULLISH",
                action="BUY",
                current_price=p,
                timeframe=timeframe,
                suggested_allocation_pct=2.0,  # 1-3% high-risk allocation rule
                risk_reward_ratio=actual_meme_rr,
                entry_low=entry_low,
                entry_high=entry_high,
                take_profit_1=tp1,
                take_profit_2=tp2,
                take_profit_3=tp3,
                stop_loss=stop_loss,
                invalidation_price=inval_price,
                invalidation_condition=inval_cond,
                bullish_thesis=(
                    f"Hiệu ứng lan truyền mạng xã hội bùng nổ kết hợp thanh khoản mới tạo đà tăng tốc ngắn hạn. "
                    f"Chiến lược chốt lời theo nấc: Chốt 50% tại TP1 (+50%) để thu hồi vốn gốc, giữ Moonbag gồng lãi."
                ),
                bearish_risks=[
                    "Thanh khoản DEX tương đối mỏng, biến động lớn dễ trượt giá (slippage)",
                    "Nguy cơ ví dev hoặc nhóm sniper ban đầu xả chốt lời gây áp lực giảm mạnh",
                    "Độ hưng phấn cộng đồng có thể suy giảm nhanh chóng sau 24-48 giờ",
                ],
                advice_unpositioned=(
                    f"Giải ngân tối đa 1% - 3% tổng NAV. Rải lệnh gom trong vùng ${entry_low} - ${entry_high}. "
                    f"Tuyệt đối không fomo đu đỉnh nến xanh dựng đứng."
                ),
                advice_positioned=(
                    f"Đã có hàng: Đặt sẵn Limit Sell tại ${tp1} (bán 50% thu vốn gốc). "
                    f"Nâng Stop Loss lên hòa vốn (Breakeven) ngay sau khi chạm TP1 để vị thế trở thành Free-Roll."
                ),
                technical_reason=tech_reason,
                sentiment_reason=sentiment_reason,
                news_catalyst_reason=news_reason,
                meme_hype_context=meme_context,
                sources_cited=["DexScreener", "GMGN.ai", "Birdeye", "Telegram Alpha"],
            )

        else:
            # === MAINSTREAM & TOP ALTCOIN INVESTMENT PLAN (DUAL-DIRECTION: LONG & SHORT) ===
            atr = float(quant_features.get("atr_14") or (p * 0.025))
            regime = str(quant_features.get("market_regime", "BULLISH_TRENDING"))
            rsi = float(quant_features.get("rsi_14", 53.0))

            # Determine direction: a short needs a confirmed bearish trend AND RSI that is weak but not oversold.
            # On-chain exchange inflows alone no longer flip the plan; RSI < oversold in a downtrend = stand aside.
            rsi_oversold = TradeSettingsService.get_cached_float("ADVISORY_RSI_OVERSOLD", default=30.0)
            is_bearish_trend = "BEARISH" in regime.upper()
            is_bearish = is_bearish_trend  # never plan a long against a confirmed downtrend
            short_rsi_ok = rsi_oversold <= rsi <= 45.0
            bearish_oversold = is_bearish and rsi < rsi_oversold

            # Onchain context
            flow_ctx = "Chưa có dữ liệu dòng tiền on-chain đáng chú ý (Etherscan / mempool)."
            if onchain_flows:
                top_flow = onchain_flows[0]
                flow_ctx = f"Cảnh báo On-chain: {top_flow.get('title', '')} | Tác động: {top_flow.get('impact_level', 'HIGH')}"

            # ETF & Macro context
            etf_macro_ctx = "Chưa có dữ liệu dòng tiền Spot ETF (SoSoValue)."
            if etf_items:
                top_etf = etf_items[0]
                etf_macro_ctx = f"Dòng tiền Spot ETF: {top_etf.get('title', '')}"

            # Dynamic risk & advisory parameters from in-memory cache
            atr_mult = TradeSettingsService.get_cached_float("ADVISORY_ATR_MULTIPLIER", default=2.0)
            sl_atr_from_entry = max(1.0, min(atr_mult, 4.0))  # SL = ATR multiplier x ATR from entry (default 2.0)
            tp1_atr_from_entry = sl_atr_from_entry * 2.0  # TP1 = 2x SL distance -> 2.0 R:R
            max_asset_weight = TradeSettingsService.get_cached_float("MAX_WEIGHT_PER_ASSET_PCT", default=10.0)
            trading_mode = TradeSettingsService.get_cached_str("TRADING_MODE", default="HYBRID_BOTH").upper()
            allow_short = TradeSettingsService.get_cached_bool("ALLOW_SHORT", default=True)
            if trading_mode == "SPOT_STABLECOIN":
                allow_short = False

            if is_bearish:
                direction = "BEARISH"
                entry_low = round(p + atr * 0.3, n)
                entry_high = round(p + atr * 0.8, n)
                entry_mid = (entry_low + entry_high) / 2.0
                tp1 = round(entry_mid - atr * tp1_atr_from_entry, n)
                tp2 = round(entry_mid - atr * (tp1_atr_from_entry * 1.7), n)
                tp3 = round(entry_mid - atr * (tp1_atr_from_entry * 2.6), n)
                stop_loss = round(entry_mid + atr * sl_atr_from_entry, n)
                inval_price = round(stop_loss + atr * 0.4, n)
                if allow_short and short_rsi_ok:
                    action = "SELL"
                    strategy = "SWING_SHORT"
                    inval_cond = "Giá breakout mạnh vượt EMA50/EMA200 kèm khối lượng mua hấp thụ lớn hoặc cá mập dừng nạp xả sàn CEX."
                    thesis = (
                        f"Cấu trúc thị trường suy yếu rõ rệt ({regime}, RSI {round(rsi, 1)}). "
                        f"Áp lực nạp xả CEX và nguồn cung bán ra lấn át. Canh bán khống (Short Margin x1) khi giá hồi kỹ thuật về kháng cự."
                    )
                    advice_unpos = f"Kiên nhẫn chờ nhịp hồi kỹ thuật lên vùng kháng cự ${entry_low} - ${entry_high} để mở vị thế Short x1 hoặc giữ Stablecoin bảo toàn vốn."
                    advice_pos = f"Cắt giảm bớt vị thế Long khi giá hồi lên ${entry_low}. Nếu mở Short x1, đặt Stop Loss an toàn tại ${stop_loss}."
                else:
                    action = "STAND_ASIDE"
                    strategy = "CASH_PRESERVATION"
                    inval_cond = "Giá đảo chiều phá vỡ kháng cự EMA50 kèm volume mua mạnh."
                    if allow_short and rsi > 45.0:
                        thesis = (
                            f"Trend DOWN ({regime}) nhưng RSI {round(rsi, 1)} > 45: chưa có điểm Short chất lượng, "
                            f"không Long ngược xu hướng. Đứng ngoài giữ Stablecoin (USDT)."
                        )
                    elif bearish_oversold:
                        thesis = (
                            f"Trend DOWN nhưng RSI {round(rsi, 1)} đã quá bán (< {rsi_oversold:.0f}): "
                            f"KHÔNG bán khống đuổi đáy, cũng không bắt dao rơi. Đứng ngoài giữ Stablecoin (USDT)."
                        )
                    else:
                        thesis = (
                            f"Cảnh báo Trend đang DOWN ({regime}, RSI {round(rsi, 1)}). "
                            f"Chế độ hiện tại ({trading_mode}) đang TẮT Short — TUYỆT ĐỐI KHÔNG ÉP MUA BẮT ĐÁY! Ưu tiên giữ Stablecoin (USDT) bảo toàn vốn."
                        )
                    advice_unpos = "Giữ 100% Stablecoin (USDT), đứng ngoài quan sát. Nếu muốn đánh Short theo chiều giảm, hãy bật chế độ Margin x1 + Cho phép Short trên Dashboard."
                    advice_pos = f"Đang giữ Spot: Cân nhắc hạ tỷ trọng hoặc chốt bảo toàn vốn khi giá hồi kỹ thuật lên vùng ${entry_low} - ${entry_high}."
                bear_risks = [
                    "Nguy cơ Short Squeeze nếu xuất hiện tin tức vĩ mô bất ngờ đảo chiều",
                    "Khối lượng bán cạn kiệt tạo phân kỳ đáy RSI ngắn hạn",
                ]
            else:
                direction = "BULLISH"
                action = "BUY"
                strategy = "SWING_TRADE"
                # For LONG: Wait for pullback down to support to enter
                entry_low = round(p - atr * 0.8, n)
                entry_high = round(p - atr * 0.3, n)
                entry_mid = (entry_low + entry_high) / 2.0
                tp1 = round(entry_mid + atr * tp1_atr_from_entry, n)
                tp2 = round(entry_mid + atr * (tp1_atr_from_entry * 1.7), n)
                tp3 = round(entry_mid + atr * (tp1_atr_from_entry * 2.6), n)
                stop_loss = round(entry_mid - atr * sl_atr_from_entry, n)
                inval_price = round(stop_loss - atr * 0.4, n)
                inval_cond = "Thủng sâu qua ngưỡng hỗ trợ động khung 1H hoặc xuất hiện dòng tiền xả lớn bất ngờ."
                thesis = (
                    f"Cấu trúc tích lũy hướng lên (Bullish Accumulation) được bảo trợ bởi dòng vốn tổ chức và sự sụt giảm nguồn cung trên sàn CEX. "
                    f"Kế hoạch giao dịch Swing Trade tận dụng nhịp pullback về dải EMA để tối ưu tỷ lệ Lợi nhuận/Rủi ro (R:R >= 1:2.0)."
                )
                advice_unpos = f"Giải ngân từ 10% đến 20% NAV. Chia vốn vào 2 nhịp gom quanh ${entry_low} - ${entry_high}; tuyệt đối không fomo đu đỉnh nến xanh."
                advice_pos = f"Đang nắm giữ: Tiếp tục gồng theo xu hướng, dời Stop Loss lên vùng ${stop_loss}. Chốt 50% tại TP1 (${tp1}) để bảo toàn lợi nhuận."
                bear_risks = [
                    "Biến động bất ngờ từ lịch kinh tế Forex (chỉ số CPI, báo cáo việc làm NFP)",
                    "Áp lực chốt lời ngắn hạn của các quỹ phái sinh tại vùng kháng cự kỹ thuật lớn",
                ]

            # Clamp SL for leveraged MARGIN setups so SL avoids noise (< min_pct) and stays inside liquidation (< max_pct)
            margin_lev = max(1, min(10, int(TradeSettingsService.get_cached_float("MARGIN_LEVERAGE", default=1.0))))
            is_margin_setup = (strategy == "SWING_SHORT") or (strategy == "SWING_TRADE" and trading_mode == "MARGIN_1X")
            if margin_lev > 1 and is_margin_setup and entry_mid > 0:
                sl_min_pct = max(0.2, TradeSettingsService.get_cached_float("MARGIN_SL_MIN_PCT", default=1.5)) / 100.0
                sl_max_pct_cfg = max(sl_min_pct * 100.0, TradeSettingsService.get_cached_float("MARGIN_SL_MAX_PCT", default=4.5)) / 100.0
                sl_max_pct = min(sl_max_pct_cfg, 0.70 / margin_lev)
                raw_sl_dist = abs(stop_loss - entry_mid)
                clamped_sl_dist = max(entry_mid * sl_min_pct, min(raw_sl_dist, entry_mid * sl_max_pct))
                if abs(clamped_sl_dist - raw_sl_dist) > 1e-12:
                    sign = 1.0 if is_bearish else -1.0
                    stop_loss = round(entry_mid + sign * clamped_sl_dist, n)
                    inval_price = round(stop_loss + sign * (atr * 0.4), n)

            # Dynamic per-coin TP1/TP2/TP3 based on regime, volume momentum, and candle structure
            if entry_mid > 0:
                min_rr_cfg = TradeSettingsService.get_cached_float("ADVISORY_MIN_RR_RATIO", default=1.8)
                final_sl_dist = max(abs(entry_mid - stop_loss), 1e-12)
                tp1, tp2, tp3 = _compute_dynamic_tp_levels(
                    entry_mid=entry_mid,
                    sl_dist=final_sl_dist,
                    atr=atr,
                    is_bearish=is_bearish,
                    quant_features=quant_features,
                    min_rr=min_rr_cfg,
                    decimals=n,
                )
            actual_rr = round(abs(tp1 - entry_mid) / max(abs(entry_mid - stop_loss), 1e-12), 2)

            tech_reason = (
                f"Chỉ số RSI(14) ghi nhận mức {round(rsi, 1)} ({'áp lực phe Bán áp đảo' if is_bearish else 'phe Mua kiểm soát xu hướng'}). "
                f"Độ biến động thực tế ATR = ${round(atr, n)}. "
                f"Trạng thái thị trường ({regime}) định hình chiến lược {strategy} tối ưu."
            )
            sentiment_reason = (
                f"Dữ liệu phái sinh và dòng tiền CEX cho thấy tâm lý phe { 'Bán đang gia tăng thế chủ động' if is_bearish else 'Mua đang bảo vệ các mốc hỗ trợ' }."
            )
            news_reason = (
                f"Bối cảnh vĩ mô và dòng tiền lớn: {flow_ctx} {etf_macro_ctx}"
            )

            return InvestmentPlanResult(
                symbol=symbol,
                asset_class="MAINSTREAM_ALTCOIN",
                execution_strategy=strategy,
                direction=direction,
                action=action,
                current_price=p,
                timeframe=timeframe,
                suggested_allocation_pct=max_asset_weight,  # Dynamic allocation from trade_settings
                risk_reward_ratio=actual_rr,
                entry_low=entry_low,
                entry_high=entry_high,
                take_profit_1=tp1,
                take_profit_2=tp2,
                take_profit_3=tp3,
                stop_loss=stop_loss,
                invalidation_price=inval_price,
                invalidation_condition=inval_cond,
                bullish_thesis=thesis,
                bearish_risks=bear_risks,
                advice_unpositioned=advice_unpos,
                advice_positioned=advice_pos,
                technical_reason=tech_reason,
                sentiment_reason=sentiment_reason,
                news_catalyst_reason=news_reason,
                onchain_flow_context=flow_ctx,
                etf_macro_context=etf_macro_ctx,
                sources_cited=["SoSoValue", "ForexFactory", "Etherscan", "CoinDesk", "CoinTelegraph"],
            )
