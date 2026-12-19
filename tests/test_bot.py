import sys
import pathlib
import time

import numpy as np
import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from bot.backtest import backtest_binary, backtest_spot  # noqa: E402
from bot.data import synthetic  # noqa: E402
from bot.exchanges.pocket import PocketSignals  # noqa: E402
from bot.indicators import add_all, rsi  # noqa: E402
from bot.risk import RiskManager  # noqa: E402
from bot.strategies import Ensemble  # noqa: E402

CFG = yaml.safe_load(open(pathlib.Path(__file__).resolve().parents[1] / "config.yaml"))


def test_indicators_have_no_nan_after_warmup():
    d = add_all(synthetic(600), CFG["indicators"])
    tail = d.iloc[260:]
    assert not tail.isna().any().any(), tail.columns[tail.isna().any()].tolist()
    assert tail["rsi"].between(0, 100).all()
    assert set(tail["st_dir"].unique()) <= {1.0, -1.0}


def test_rsi_extremes():
    df = synthetic(300)
    df["close"] = np.linspace(100, 200, 300)
    assert rsi(df).iloc[-1] > 95


def test_ensemble_returns_valid_signal():
    d = add_all(synthetic(600), CFG["indicators"])
    sig = Ensemble(CFG["strategy"]).evaluate(d)
    assert sig.side in ("BUY", "SELL", "HOLD")
    assert -1 <= sig.score <= 1 and 0 <= sig.confidence <= 100


def test_risk_sizing_and_guards():
    rm = RiskManager(risk_per_trade=0.01, max_consecutive_losses=2)
    stop, tp = rm.levels("BUY", 100, 2)
    assert stop == 97 and tp == 106
    assert abs(rm.position_size(1000, 100, stop) - 10 / 3) < 1e-9
    assert rm.can_trade(1000, 0)[0]
    rm.record(-5); rm.record(-5)
    assert not rm.can_trade(1000, 0)[0]


def test_pocket_grading():
    eng = PocketSignals(payout=0.8, expiry_candles=1)
    s = eng.emit("X", "BUY", 1.0, "1m", 1.0, 70)
    s.created = time.time() - 61
    done = eng.grade("X", 1.1)
    assert done and done[0].result == "WIN"
    assert eng.stats()["sim_pnl"] == 0.8


def test_backtests_run():
    df = synthetic(2000)
    assert "trades" in backtest_spot(df, CFG)
    assert "trades" in backtest_binary(df, CFG)


# ---------------- scalping mode ----------------
import datetime as dt  # noqa: E402

from bot.modes import ScalpRules, apply_mode  # noqa: E402


def test_apply_mode_merges_overrides():
    std, sc = apply_mode(CFG, False), apply_mode(CFG, True)
    assert std["mode"] == "standard" and not std["scalp_rules"].enabled
    assert sc["mode"] == "scalp" and sc["scalp_rules"].enabled
    assert sc["binance"]["timeframe"] == "1m" and sc["indicators"]["ema_fast"] == 5
    assert sc["strategy"]["weights"]["ichimoku"] == 0.0
    assert sc["strategy"]["weights"]["macd"] == CFG["strategy"]["weights"]["macd"]  # kept
    assert sc["binance"]["symbols"] == CFG["binance"]["symbols"]                    # kept
    assert CFG["binance"]["timeframe"] == "15m"                                     # not mutated


def test_scalp_entry_filters():
    r = ScalpRules(enabled=True, session_start_utc=7, session_end_utc=21)
    utc = dt.timezone.utc
    assert r.in_session(dt.datetime(2026, 1, 1, 10, tzinfo=utc))
    assert not r.in_session(dt.datetime(2026, 1, 1, 3, tzinfo=utc))
    assert r.spread_ok(100.0, 100.01, atr=1.0) and not r.spread_ok(100.0, 100.5, atr=1.0)
    assert r.fee_ok(100, 101, fee=0.001) and not r.fee_ok(100, 100.3, fee=0.001)
    assert ScalpRules(enabled=False).check_entry(100, 100.01, 1, 0.001, when=dt.datetime(2026, 1, 1, 3, tzinfo=utc))[0]


def test_breakeven_and_time_exit():
    r = ScalpRules(enabled=True, breakeven_r=0.5, breakeven_lock_pct=0.0, max_bars_in_trade=10)
    assert r.breakeven_stop("BUY", 100, 98, 100.5, stop_dist=2) == 98     # not yet
    assert r.breakeven_stop("BUY", 100, 98, 101.0, stop_dist=2) == 100    # moved
    assert r.breakeven_stop("BUY", 100, 100.5, 101.0, stop_dist=2) == 100.5  # never loosens
    assert r.time_exit(10) and not r.time_exit(9)
    assert not ScalpRules(enabled=False).time_exit(99)


def test_scalp_backtest_runs():
    res = backtest_spot(synthetic(2000), apply_mode(CFG, True))
    assert "trades" in res
