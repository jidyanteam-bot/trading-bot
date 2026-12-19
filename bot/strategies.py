"""Strategy ensemble.

Each strategy returns a score in [-1, +1] for the latest candle
(+1 = strong buy / CALL, -1 = strong sell / PUT). The ensemble combines
them with weights, then applies regime + multi-timeframe filters.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass
class Signal:
    side: str               # "BUY", "SELL" or "HOLD"
    score: float            # weighted ensemble score in [-1, 1]
    confidence: float       # 0..100 %
    price: float
    atr: float
    regime: str             # "trend" / "range"
    reasons: list[str] = field(default_factory=list)
    votes: dict[str, float] = field(default_factory=dict)


# ---------- individual strategies (look at row i and i-1) ----------

def s_ema_cross(r, p) -> tuple[float, str]:
    if p.ema_fast <= p.ema_slow and r.ema_fast > r.ema_slow:
        return 1.0, "EMA golden cross"
    if p.ema_fast >= p.ema_slow and r.ema_fast < r.ema_slow:
        return -1.0, "EMA death cross"
    return (0.4, "EMA fast>slow") if r.ema_fast > r.ema_slow else (-0.4, "EMA fast<slow")


def s_macd(r, p) -> tuple[float, str]:
    if p.macd_hist <= 0 < r.macd_hist:
        return 1.0, "MACD bullish cross"
    if p.macd_hist >= 0 > r.macd_hist:
        return -1.0, "MACD bearish cross"
    rising = r.macd_hist > p.macd_hist
    if r.macd_hist > 0:
        return (0.5 if rising else 0.1), "MACD positive"
    return (-0.5 if not rising else -0.1), "MACD negative"


def s_supertrend(r, p) -> tuple[float, str]:
    if p.st_dir != r.st_dir:
        return float(r.st_dir), "Supertrend flip " + ("up" if r.st_dir > 0 else "down")
    return 0.5 * float(r.st_dir), "Supertrend " + ("up" if r.st_dir > 0 else "down")


def s_rsi_reversion(r, p) -> tuple[float, str]:
    if p.rsi < 30 <= r.rsi:
        return 1.0, f"RSI leaves oversold ({r.rsi:.0f})"
    if p.rsi > 70 >= r.rsi:
        return -1.0, f"RSI leaves overbought ({r.rsi:.0f})"
    if r.rsi < 25:
        return 0.6, f"RSI oversold ({r.rsi:.0f})"
    if r.rsi > 75:
        return -0.6, f"RSI overbought ({r.rsi:.0f})"
    return 0.0, ""


def s_bollinger(r, p) -> tuple[float, str]:
    if p.close < p.bb_lower and r.close > r.bb_lower:
        return 1.0, "Bounce off lower Bollinger"
    if p.close > p.bb_upper and r.close < r.bb_upper:
        return -1.0, "Rejection at upper Bollinger"
    return 0.0, ""


def s_stochastic(r, p) -> tuple[float, str]:
    if p.stoch_k <= p.stoch_d and r.stoch_k > r.stoch_d and r.stoch_k < 25:
        return 1.0, "Stochastic bullish cross (oversold)"
    if p.stoch_k >= p.stoch_d and r.stoch_k < r.stoch_d and r.stoch_k > 75:
        return -1.0, "Stochastic bearish cross (overbought)"
    return 0.0, ""


def s_ichimoku(r, p) -> tuple[float, str]:
    if np.isnan(r.ichi_span_a) or np.isnan(r.ichi_span_b):
        return 0.0, ""
    top, bot = max(r.ichi_span_a, r.ichi_span_b), min(r.ichi_span_a, r.ichi_span_b)
    if r.close > top and r.ichi_tenkan > r.ichi_kijun:
        return 0.7, "Above Ichimoku cloud"
    if r.close < bot and r.ichi_tenkan < r.ichi_kijun:
        return -0.7, "Below Ichimoku cloud"
    return 0.0, ""


def s_volume_flow(r, p) -> tuple[float, str]:
    vol_spike = r.volume > 1.5 * r.vol_ma if r.vol_ma else False
    if r.close > r.vwap and r.obv > r.obv_ema:
        return (0.8 if vol_spike else 0.4), "Price>VWAP & OBV rising"
    if r.close < r.vwap and r.obv < r.obv_ema:
        return (-0.8 if vol_spike else -0.4), "Price<VWAP & OBV falling"
    return 0.0, ""


TREND_STRATEGIES = {"ema_cross": s_ema_cross, "macd": s_macd,
                    "supertrend": s_supertrend, "ichimoku": s_ichimoku,
                    "volume_flow": s_volume_flow}
RANGE_STRATEGIES = {"rsi_reversion": s_rsi_reversion, "bollinger": s_bollinger,
                    "stochastic": s_stochastic}
ALL_STRATEGIES = {**TREND_STRATEGIES, **RANGE_STRATEGIES}


class Ensemble:
    """Regime-aware weighted voting across all strategies."""

    def __init__(self, cfg: dict):
        self.weights: dict = cfg.get("weights", {})
        self.threshold: float = cfg.get("threshold", 0.35)
        self.adx_trend: float = cfg.get("adx_trend", 22)
        self.min_confidence: float = cfg.get("min_confidence", 60)
        self.use_trend_filter: bool = cfg.get("trend_filter", True)

    def evaluate(self, df: pd.DataFrame, i: int = -1,
                 higher_tf_bias: int = 0) -> Signal:
        """df must already contain indicator columns (indicators.add_all)."""
        r, p = df.iloc[i], df.iloc[i - 1]
        regime = "trend" if r.adx >= self.adx_trend else "range"

        votes, reasons, total, wsum = {}, [], 0.0, 0.0
        for name, fn in ALL_STRATEGIES.items():
            w = self.weights.get(name, 1.0)
            if w == 0:
                continue          # disabled strategy: no vote, no reason
            # regime boosting: trend tools matter more in trends and vice versa
            if regime == "trend" and name in TREND_STRATEGIES:
                w *= 1.5
            elif regime == "range" and name in RANGE_STRATEGIES:
                w *= 1.5
            score, why = fn(r, p)
            votes[name] = score
            if score and why:
                reasons.append(why)
            total += w * score
            wsum += w
        score = total / wsum if wsum else 0.0

        # agreement = share of non-zero votes pointing the same way as score
        nz = [v for v in votes.values() if v]
        agree = sum(1 for v in nz if np.sign(v) == np.sign(score)) / len(nz) if nz else 0
        confidence = round(100 * (0.5 * min(abs(score) / self.threshold, 1) + 0.5 * agree), 1)

        side = "HOLD"
        if score >= self.threshold:
            side = "BUY"
        elif score <= -self.threshold:
            side = "SELL"

        # filters
        if side != "HOLD" and self.use_trend_filter and not np.isnan(r.ema_trend):
            if side == "BUY" and r.close < r.ema_trend and regime == "trend":
                side, reasons = "HOLD", reasons + ["Blocked: against EMA200 trend"]
            if side == "SELL" and r.close > r.ema_trend and regime == "trend":
                side, reasons = "HOLD", reasons + ["Blocked: against EMA200 trend"]
        if side != "HOLD" and higher_tf_bias and np.sign(higher_tf_bias) != (1 if side == "BUY" else -1):
            side, reasons = "HOLD", reasons + ["Blocked: higher timeframe disagrees"]
        if side != "HOLD" and confidence < self.min_confidence:
            side, reasons = "HOLD", reasons + [f"Blocked: confidence {confidence}% < {self.min_confidence}%"]

        return Signal(side, round(score, 3), confidence, float(r.close),
                      float(r.atr), regime, reasons, votes)


def higher_tf_bias(df_htf: pd.DataFrame) -> int:
    """+1 / -1 / 0 trend bias from a higher-timeframe frame with indicators."""
    r = df_htf.iloc[-1]
    up = r.ema_fast > r.ema_slow and r.st_dir > 0
    down = r.ema_fast < r.ema_slow and r.st_dir < 0
    return 1 if up else -1 if down else 0
