"""The mobile engine (pure Python) must give the same results as the main bot."""
import math
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mobile"))

import engine  # noqa: E402
from bot.data import synthetic  # noqa: E402
from bot.indicators import add_all  # noqa: E402
from bot.strategies import Ensemble  # noqa: E402

COLS = ["ema_fast", "ema_slow", "ema_trend", "rsi", "macd_hist", "bb_upper", "bb_lower", "atr",
        "stoch_k", "stoch_d", "adx", "st_dir", "vwap", "ichi_span_a", "ichi_span_b", "obv_ema", "vol_ma"]


def _bars(df):
    return {k: df[k].tolist() for k in ("open", "high", "low", "close", "volume")}


def test_indicators_match_pandas():
    for mode in ("standard", "scalp"):
        cfg = engine.INDICATORS[mode]
        df = synthetic(600, seed=3)
        ref, mine = add_all(df, cfg), engine.compute(_bars(df), cfg)
        for col in COLS:
            for i in range(260, 600):
                a, b = ref[col].iloc[i], mine[col][i]
                assert math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9), (mode, col, i, a, b)


def test_signals_match_pandas():
    for mode in ("standard", "scalp"):
        pr = engine.preset("binance", mode)
        for seed in (1, 2, 5):
            df = synthetic(700, seed=seed)
            ref, mine = add_all(df, pr["ind"]), engine.compute(_bars(df), pr["ind"])
            ens = Ensemble(pr["strategy"])
            for i in range(260, 700):
                a, b = ens.evaluate(ref, i), engine.evaluate(mine, pr["strategy"], i)
                assert (a.side, a.score, a.confidence) == (b["side"], b["score"], b["confidence"]), (mode, seed, i)


def test_symbol_routing():
    assert not engine.is_yahoo("BTC/USDT") and not engine.is_yahoo("ETHUSDT")
    assert engine.is_yahoo("EURUSD=X") and engine.is_yahoo("^GSPC") and engine.is_yahoo("GC=F")
    assert engine.binance_symbol("BTC/USDT") == "BTCUSDT"


def test_pocket_tracker():
    t = engine.PocketTracker()
    s = t.emit({"symbol": "X", "direction": "PUT", "price": 10.0, "stake": 2.0, "expiry_min": 1}, 0.8)
    assert t.has_open("X") and not t.grade("X", 9.0)          # not expired yet
    assert t.grade("X", 9.0, now=s["due"] + 1)[0]["result"] == "WIN"
    st = t.stats(0.8)
    assert st["winrate"] == 100.0 and st["pnl"] == 1.6
    assert engine.PocketTracker.from_dict(t.to_dict()).stats(0.8) == st
