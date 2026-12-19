"""Market data feeds."""
from __future__ import annotations

import numpy as np
import pandas as pd

COLS = ["timestamp", "open", "high", "low", "close", "volume"]


def to_frame(rows: list[list]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=COLS)
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    return df.set_index("timestamp").astype(float)


def public_binance(data_host: str | None = None):
    """ccxt Binance client for public market data (no API key).
    `data_host` (e.g. data-api.binance.vision) swaps the public REST host."""
    import ccxt
    ex = ccxt.binance({"enableRateLimit": True,
                       "options": {"defaultType": "spot", "fetchMarkets": {"types": ["spot"]}}})
    ex.session.trust_env = True   # honour HTTPS_PROXY / REQUESTS_CA_BUNDLE
    if data_host:
        ex.urls["api"]["public"] = f"https://{data_host}/api/v3"
    return ex


class CCXTFeed:
    """OHLCV from any ccxt exchange (Binance by default). Public data needs no key."""

    def __init__(self, exchange):
        self.ex = exchange

    def ohlcv(self, symbol: str, timeframe: str, limit: int = 500) -> pd.DataFrame:
        return to_frame(self.ex.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit))

    def history(self, symbol: str, timeframe: str, since_ms: int, max_bars=5000) -> pd.DataFrame:
        rows, since = [], since_ms
        while len(rows) < max_bars:
            batch = self.ex.fetch_ohlcv(symbol, timeframe=timeframe, since=since, limit=1000)
            if not batch:
                break
            rows += batch
            since = batch[-1][0] + 1
            if len(batch) < 1000:
                break
        return to_frame(rows[:max_bars])


class YFinanceFeed:
    """Forex / OTC-like assets for Pocket Option signals (e.g. 'EURUSD=X').
    Requires `pip install yfinance`. Note: Yahoo has no real volume for FX."""

    TF = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "60m", "1d": "1d"}

    def ohlcv(self, symbol: str, timeframe: str, limit: int = 500) -> pd.DataFrame:
        import yfinance as yf
        period = "7d" if timeframe == "1m" else "59d"
        df = yf.download(symbol, period=period, interval=self.TF[timeframe],
                         progress=False, auto_adjust=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
        df["volume"] = df["volume"].replace(0, 1.0)
        return df.tail(limit).astype(float)


def synthetic(n=2000, seed=7, start=100.0) -> pd.DataFrame:
    """Regime-switching random walk, for tests and offline demos."""
    rng = np.random.default_rng(seed)
    drift = np.repeat(rng.choice([-0.0008, 0, 0.0008], size=n // 100 + 1), 100)[:n]
    ret = drift + rng.normal(0, 0.006, n)
    close = start * np.exp(np.cumsum(ret))
    open_ = np.r_[start, close[:-1]]
    spread = np.abs(rng.normal(0, 0.004, n)) * close
    high = np.maximum(open_, close) + spread
    low = np.minimum(open_, close) - spread
    vol = rng.lognormal(10, 0.4, n)
    idx = pd.date_range("2025-01-01", periods=n, freq="15min", tz="UTC")
    return pd.DataFrame({"open": open_, "high": high, "low": low,
                         "close": close, "volume": vol}, index=idx)
