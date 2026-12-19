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
