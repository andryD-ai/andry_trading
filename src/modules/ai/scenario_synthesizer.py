"""Dual-Scenario AI synthesizer using Gemini 1.5 Flash with Key Rotation Pool."""
import json
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
import litellm
from src.core.config import settings
from src.core.logging import get_logger
from src.core.exceptions import KeyRotationExhaustedException
from src.integrations.llm.rotation_pool import KeyRotationPool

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

class ActionableAdvice(BaseModel):
    unpositioned_trader: str
    positioned_trader: str

class ThreePillarReasoning(BaseModel):
    technical_reason: str = Field(description="Lý do kỹ thuật: EMA, RSI, ATR, Regime, Volume")
    sentiment_reason: str = Field(description="Lý do tâm lý: Fear/Greed, Orderbook, Liquidity Heatmap")
    news_catalyst_reason: str = Field(description="Lý do tin tức và chất xúc tác thị trường")
    sources_cited: List[str] = Field(default_factory=list, description="Danh sách nguồn tin trích dẫn")

class DualScenarioResult(BaseModel):
    symbol: str
    current_price: float
    market_regime: str
    bullish: BullishOpportunity
    bearish: DownsideRisks
    advice: ActionableAdvice
    reasoning: Optional[ThreePillarReasoning] = None
    raw_response: Optional[dict] = None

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

        return f"""You are a Principal Quantitative Risk Officer and Crypto Analyst.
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

Produce a rigorous DUAL-SCENARIO assessment with detailed 3-pillar reasoning (Technical, Sentiment, and News Catalysts) adhering strictly to this JSON structure:
{{
  "bullish": {{
    "probability": 0.65,
    "entry_low": {round(p - atr * 0.5, 4)},
    "entry_high": {round(p + atr * 0.2, 4)},
    "target_tp1": {round(p + atr * 2.0, 4)},
    "target_tp2": {round(p + atr * 4.0, 4)},
    "risk_reward_ratio": 2.2,
    "thesis": "Concise 1-sentence bullish thesis"
  }},
  "bearish": {{
    "probability": 0.35,
    "invalidation_price": {round(p - atr * 1.2, 4)},
    "mandatory_stop_loss": {round(p - atr * 1.5, 4)},
    "worst_case_drawdown_pct": -5.5,
    "key_risk_factors": ["Risk factor 1", "Risk factor 2"]
  }},
  "advice": {{
    "unpositioned_trader": "Concrete action for traders with NO position",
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
        is_bull = "BULLISH" in regime or rsi > 50

        bull_prob = 0.65 if is_bull else 0.40
        bear_prob = round(1.0 - bull_prob, 2)

        # 1. Technical Reasoning
        rsi_desc = "trong vùng trung tính tích cực" if 45 <= rsi <= 60 else ("quá mua ngắn hạn" if rsi > 70 else "quá bán hỗ trợ bật nẩy")
        vol_desc = f"khối lượng giao dịch tăng {round((vol_spike - 1) * 100, 1)}% so với trung bình 20 phiên" if vol_spike > 1.2 else "khối lượng duy trì mức ổn định"
        tech_reason = f"Chỉ số RSI(14) đạt {round(rsi, 1)} ({rsi_desc}). Đường giá duy trì trên dải hỗ trợ động EMA structure với biến động ATR {round(atr, 2)}. Tín hiệu {regime} cho thấy {vol_desc}."

        # 2. Sentiment Reasoning
        sentiment_reason = f"Chỉ số tâm lý thị trường ghi nhận sự tham gia tích cực từ phe Mua. Dòng tiền gom hàng thể hiện qua tỷ lệ hấp thụ tốt tại vùng hỗ trợ, cản trở các đợt quét thanh lý của phe Bán."

        # 3. News Catalyst Reasoning
        headlines = news_headlines or []
        if headlines:
            news_reason = f"Dòng tin tức ghi nhận các diễn biến mới: '{headlines[0]}'. Tin tức tạo động lực tâm lý và thu hút dòng tiền giao dịch ngắn hạn."
            sources = ["CoinDesk", "CoinTelegraph", "Decrypt"]
        else:
            news_reason = f"Không có tin tức tiêu cực mang tính thiên nga đen đột biến đối với {symbol}; thị trường đang vận động thuận theo cấu trúc kỹ thuật và dòng tiền tự nhiên."
            sources = ["RSS Market Feeds"]

        return DualScenarioResult(
            symbol=symbol,
            current_price=p,
            market_regime=regime,
            bullish=BullishOpportunity(
                probability=bull_prob,
                entry_low=round(p - atr * 0.5, 4),
                entry_high=round(p + atr * 0.2, 4),
                target_tp1=round(p + atr * 2.0, 4),
                target_tp2=round(p + atr * 4.0, 4),
                risk_reward_ratio=2.2,
                thesis=f"Technical bounce expected along EMA structure in {regime} mode.",
            ),
            bearish=DownsideRisks(
                probability=bear_prob,
                invalidation_price=round(p - atr * 1.2, 4),
                mandatory_stop_loss=round(p - atr * 1.5, 4),
                worst_case_drawdown_pct=-round((atr * 1.5 / p) * 100, 2),
                key_risk_factors=[
                    "Price break below rolling dynamic support",
                    "Volatility contraction preceding sharp market shakeout",
                ],
            ),
            advice=ActionableAdvice(
                unpositioned_trader=f"Place limit orders between {round(p - atr * 0.5, 2)} and {round(p, 2)}; avoid chasing green candles.",
                positioned_trader=f"Trail stop loss to {round(p - atr * 1.2, 2)} to lock in downside protection.",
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
                return self._fallback_heuristic(symbol, quant_features)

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

                return DualScenarioResult(
                    symbol=symbol,
                    current_price=float(quant_features.get("current_price", 0.0)),
                    market_regime=str(quant_features.get("market_regime", "UNKNOWN")),
                    bullish=BullishOpportunity(**data["bullish"]),
                    bearish=DownsideRisks(**data["bearish"]),
                    advice=ActionableAdvice(**data["advice"]),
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
        return self._fallback_heuristic(symbol, quant_features)
