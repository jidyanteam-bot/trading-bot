"""Technical indicators, vectorised with pandas/numpy (no TA-Lib needed).

Every function takes a DataFrame with columns: open, high, low, close, volume
and returns a Series (or DataFrame) aligned to the same index.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def rma(s: pd.Series, n: int) -> pd.Series:
    """Wilder's smoothing (used by RSI, ATR, ADX)."""
    return s.ewm(alpha=1 / n, adjust=False).mean()


def rsi(df: pd.DataFrame, n: int = 14) -> pd.Series:
    d = df["close"].diff()
    up = rma(d.clip(lower=0), n)
    down = rma(-d.clip(upper=0), n)
    out = 100 - 100 / (1 + up / down.replace(0, np.nan))
    out = out.mask((down == 0) & (up > 0), 100.0)
    return out.fillna(50)


def macd(df: pd.DataFrame, fast=12, slow=26, signal=9) -> pd.DataFrame:
    line = ema(df["close"], fast) - ema(df["close"], slow)
    sig = ema(line, signal)
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def bollinger(df: pd.DataFrame, n=20, k=2.0) -> pd.DataFrame:
    mid = df["close"].rolling(n).mean()
    sd = df["close"].rolling(n).std(ddof=0)
    upper, lower = mid + k * sd, mid - k * sd
    pct_b = (df["close"] - lower) / (upper - lower)
    width = (upper - lower) / mid
    return pd.DataFrame({"mid": mid, "upper": upper, "lower": lower,
                         "pct_b": pct_b, "width": width})


def true_range(df: pd.DataFrame) -> pd.Series:
    pc = df["close"].shift()
    return pd.concat([df["high"] - df["low"],
                      (df["high"] - pc).abs(),
                      (df["low"] - pc).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n=14) -> pd.Series:
    return rma(true_range(df), n)


def stochastic(df: pd.DataFrame, k=14, d=3, smooth=3) -> pd.DataFrame:
    ll = df["low"].rolling(k).min()
    hh = df["high"].rolling(k).max()
    raw = 100 * (df["close"] - ll) / (hh - ll).replace(0, np.nan)
    k_line = raw.rolling(smooth).mean()
    return pd.DataFrame({"k": k_line, "d": k_line.rolling(d).mean()})


def adx(df: pd.DataFrame, n=14) -> pd.DataFrame:
    up = df["high"].diff()
    down = -df["low"].diff()
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)
    tr = rma(true_range(df), n)
    plus_di = 100 * rma(pd.Series(plus_dm, index=df.index), n) / tr
    minus_di = 100 * rma(pd.Series(minus_dm, index=df.index), n) / tr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return pd.DataFrame({"adx": rma(dx.fillna(0), n),
                         "plus_di": plus_di, "minus_di": minus_di})


def supertrend(df: pd.DataFrame, n=10, mult=3.0) -> pd.DataFrame:
    """Returns line and direction (+1 bullish / -1 bearish)."""
    a = atr(df, n)
    hl2 = (df["high"] + df["low"]) / 2
    upper = (hl2 + mult * a).to_numpy()
    lower = (hl2 - mult * a).to_numpy()
    close = df["close"].to_numpy()
    fu, fl = upper.copy(), lower.copy()
    direction = np.ones(len(df))
    line = np.full(len(df), np.nan)
    for i in range(1, len(df)):
        fu[i] = upper[i] if (upper[i] < fu[i - 1] or close[i - 1] > fu[i - 1]) else fu[i - 1]
        fl[i] = lower[i] if (lower[i] > fl[i - 1] or close[i - 1] < fl[i - 1]) else fl[i - 1]
        if direction[i - 1] == 1:
            direction[i] = -1 if close[i] < fl[i] else 1
        else:
            direction[i] = 1 if close[i] > fu[i] else -1
        line[i] = fl[i] if direction[i] == 1 else fu[i]
    return pd.DataFrame({"line": line, "dir": direction}, index=df.index)


def vwap(df: pd.DataFrame, n=50) -> pd.Series:
    """Rolling VWAP (session-free, suitable for 24/7 crypto)."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    pv = (tp * df["volume"]).rolling(n).sum()
    return pv / df["volume"].rolling(n).sum().replace(0, np.nan)


def ichimoku(df: pd.DataFrame, t=9, k=26, s=52) -> pd.DataFrame:
    mid = lambda w: (df["high"].rolling(w).max() + df["low"].rolling(w).min()) / 2
    tenkan, kijun = mid(t), mid(k)
    span_a = ((tenkan + kijun) / 2).shift(k)
    span_b = mid(s).shift(k)
    return pd.DataFrame({"tenkan": tenkan, "kijun": kijun,
                         "span_a": span_a, "span_b": span_b})


def heikin_ashi(df: pd.DataFrame) -> pd.DataFrame:
    ha_close = (df["open"] + df["high"] + df["low"] + df["close"]) / 4
    ha_open = ha_close.copy()
    ha_open.iloc[0] = (df["open"].iloc[0] + df["close"].iloc[0]) / 2
    for i in range(1, len(df)):
        ha_open.iloc[i] = (ha_open.iloc[i - 1] + ha_close.iloc[i - 1]) / 2
    return pd.DataFrame({"open": ha_open, "close": ha_close})


def obv(df: pd.DataFrame) -> pd.Series:
    return (np.sign(df["close"].diff().fillna(0)) * df["volume"]).cumsum()


def add_all(df: pd.DataFrame, cfg: dict | None = None) -> pd.DataFrame:
    """Attach every indicator column used by the strategies."""
    cfg = cfg or {}
    out = df.copy()
    out["ema_fast"] = ema(out["close"], cfg.get("ema_fast", 9))
    out["ema_slow"] = ema(out["close"], cfg.get("ema_slow", 21))
    out["ema_trend"] = ema(out["close"], cfg.get("ema_trend", 200))
    out["rsi"] = rsi(out, cfg.get("rsi_period", 14))
    out = out.join(macd(out).add_prefix("macd_").rename(columns={"macd_macd": "macd"}))
    out = out.join(bollinger(out).add_prefix("bb_"))
    out["atr"] = atr(out, cfg.get("atr_period", 14))
    out = out.join(stochastic(out).add_prefix("stoch_"))
    out = out.join(adx(out))
    out = out.join(supertrend(out, cfg.get("st_period", 10), cfg.get("st_mult", 3.0)).add_prefix("st_"))
    out["vwap"] = vwap(out)
    out = out.join(ichimoku(out).add_prefix("ichi_"))
    out["obv"] = obv(out)
    out["obv_ema"] = ema(out["obv"], 20)
    out["vol_ma"] = out["volume"].rolling(20).mean()
    return out
