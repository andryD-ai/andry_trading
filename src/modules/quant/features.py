"""Technical indicators, regime classification, and feature engineering with Polars."""
from typing import List, Dict, Any, Optional
import polars as pl
import numpy as np
from src.integrations.market.base import StandardCandle

class QuantFeatureEngine:
    """Calculates rolling indicators and breakout signals from candles."""

    @staticmethod
    def candles_to_dataframe(candles: List[StandardCandle]) -> pl.DataFrame:
        """Convert a list of StandardCandle into a Polars DataFrame sorted by timestamp."""
        if not candles:
            return pl.DataFrame({
                "timestamp": [],
                "open": [],
                "high": [],
                "low": [],
                "close": [],
                "volume": [],
            })

        data = {
            "timestamp": [c.timestamp for c in candles],
            "open": [c.open for c in candles],
            "high": [c.high for c in candles],
            "low": [c.low for c in candles],
            "close": [c.close for c in candles],
            "volume": [c.volume for c in candles],
        }
        return pl.DataFrame(data).sort("timestamp")

    @classmethod
    def compute_indicators(cls, df: pl.DataFrame) -> pl.DataFrame:
        """Compute EMA20, EMA50, EMA200, ATR14, RSI14, and Volume Spike metrics."""
        if df.height < 5:
            return df

        # Exponential Moving Averages (EMA)
        df = df.with_columns([
            df["close"].ewm_mean(span=20).alias("ema_20"),
            df["close"].ewm_mean(span=50).alias("ema_50"),
            df["close"].ewm_mean(span=200).alias("ema_200"),
        ])

        # True Range (TR) and Average True Range (ATR14)
        prev_close = df["close"].shift(1)
        tr1 = df["high"] - df["low"]
        tr2 = (df["high"] - prev_close).abs()
        tr3 = (df["low"] - prev_close).abs()

        tr = pl.max_horizontal([tr1, tr2, tr3]).fill_null(tr1)
        atr_14 = tr.ewm_mean(span=14).alias("atr_14")
        df = df.with_columns([tr.alias("true_range"), atr_14])

        # Relative Strength Index (RSI14)
        delta = df["close"] - prev_close
        gain = pl.when(delta > 0).then(delta).otherwise(0.0)
        loss = pl.when(delta < 0).then(-delta).otherwise(0.0)

        avg_gain = gain.ewm_mean(span=14)
        avg_loss = loss.ewm_mean(span=14)
        rs = avg_gain / (avg_loss + 1e-9)
        rsi = (100.0 - (100.0 / (1.0 + rs))).alias("rsi_14")
        df = df.with_columns(rsi)

        # Volume metrics: Rolling 20 average volume & volume spike ratio
        vol_mean_20 = df["volume"].rolling_mean(window_size=20, min_samples=5)
        vol_spike_ratio = (df["volume"] / (vol_mean_20 + 1e-9)).alias("volume_spike_ratio")
        df = df.with_columns([vol_mean_20.alias("volume_ma_20"), vol_spike_ratio])

        # Breakout indicators: 20-period highest high and lowest low
        rolling_high_20 = df["high"].shift(1).rolling_max(window_size=20, min_samples=5)
        rolling_low_20 = df["low"].shift(1).rolling_min(window_size=20, min_samples=5)
        df = df.with_columns([
            rolling_high_20.alias("rolling_high_20"),
            rolling_low_20.alias("rolling_low_20"),
        ])

        return df

    @classmethod
    def extract_summary_features(cls, candles: List[StandardCandle]) -> Dict[str, Any]:
        """Produce a clean dictionary of the latest technical state for AI reasoning."""
        if not candles:
            return {"error": "No candles provided"}

        df = cls.candles_to_dataframe(candles)
        df = cls.compute_indicators(df)

        last_row = df.row(df.height - 1, named=True)
        current_price = float(last_row["close"])
        ema_20 = float(last_row.get("ema_20") or current_price)
        ema_50 = float(last_row.get("ema_50") or current_price)
        ema_200 = float(last_row.get("ema_200") or current_price)
        atr = float(last_row.get("atr_14") or (current_price * 0.02))
        rsi = float(last_row.get("rsi_14") or 50.0)
        vol_spike = float(last_row.get("volume_spike_ratio") or 1.0)
        high_20 = float(last_row.get("rolling_high_20") or current_price)
        low_20 = float(last_row.get("rolling_low_20") or current_price)

        # Signal detections
        is_breakout_bullish = current_price > high_20 and vol_spike >= 1.5
        is_breakout_bearish = current_price < low_20 and vol_spike >= 1.5
        is_vol_spike = vol_spike >= 2.0

        # Regime determination
        if current_price > ema_50 and ema_20 > ema_50:
            regime = "TRENDING_BULLISH"
        elif current_price < ema_50 and ema_20 < ema_50:
            regime = "TRENDING_BEARISH"
        else:
            regime = "RANGING_CHOPPY"

        trigger_type = "STANDARD_UPDATE"
        if is_breakout_bullish:
            trigger_type = "BULLISH_BREAKOUT"
        elif is_breakout_bearish:
            trigger_type = "BEARISH_BREAKDOWN"
        elif is_vol_spike:
            trigger_type = "VOLUME_SPIKE"

        return {
            "current_price": current_price,
            "ema_20": round(ema_20, 4),
            "ema_50": round(ema_50, 4),
            "ema_200": round(ema_200, 4),
            "atr_14": round(atr, 4),
            "rsi_14": round(rsi, 2),
            "volume_spike_ratio": round(vol_spike, 2),
            "rolling_high_20": round(high_20, 4),
            "rolling_low_20": round(low_20, 4),
            "market_regime": regime,
            "trigger_signal_type": trigger_type,
            "is_breakout_bullish": is_breakout_bullish,
            "is_breakout_bearish": is_breakout_bearish,
            "is_volume_spike": is_vol_spike,
        }
