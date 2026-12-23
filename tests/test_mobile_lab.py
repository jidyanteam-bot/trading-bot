"""Robot, learned model and backtest logic of the Android app."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mobile"))

import engine  # noqa: E402
import lab  # noqa: E402
from bot.data import synthetic  # noqa: E402
from robot import DemoRobot, RobotConfig  # noqa: E402


def _ind(n=900, seed=4):
    df = synthetic(n, seed=seed)
    bars = {k: df[k].tolist() for k in ("open", "high", "low", "close", "volume")}
    return engine.compute(bars, engine.INDICATORS["standard"])


CFG = engine.preset("pocket", "standard")["strategy"]


def test_single_indicator_signals():
    ind = _ind()
    for key, _, _ in lab.METHODS:
        if key == "ai":
            continue
        s = lab.signal_at(ind, key, CFG, 500)
        assert s["side"] in ("BUY", "SELL", "HOLD") and 0 <= s["confidence"] <= 100
    marks = lab.history_markers(ind, "macd", CFG, 300)
    assert marks and all(side in ("BUY", "SELL") for _, side in marks)


def test_ai_model_trains_and_backtest_is_out_of_sample():
    ind = _ind()
    m = lab.LogisticModel().train(ind, 3)
    assert m.ready and m.split_bar > 260 and m.holdout is not None
    assert 0.0 <= m.predict(lab.features(ind, 600)) <= 1.0
    r = lab.binary_backtest(ind, "ai", CFG, 3, 0.85, model=m)
    assert all(i >= m.split_bar for i, _, _ in r["marks"])        # never tests on training bars
    assert lab.binary_backtest(ind, "ai", CFG, 3, 0.85, model=None)["trades"] == 0


def test_backtest_accounting():
    r = lab.binary_backtest(_ind(), "ensemble", CFG, 3, 0.8)
    assert r["trades"] == r["wins"] + (r["trades"] - r["wins"])
    assert abs(r["pnl_per_1"] - (r["wins"] * 0.8 - (r["trades"] - r["wins"]))) < 1e-6
    assert r["breakeven"] == 55.6


def test_verdict():
    assert lab.verdict(10, 12, 54.1)[0] == "unproven"          # too few trades
    assert lab.verdict(55, 100, 54.1)[0] == "unproven"         # within noise
    assert lab.verdict(800, 1000, 54.1)[0] == "edge"
    assert lab.verdict(300, 1000, 54.1)[0] == "losing"


def sig(side, price, bar_close, conf=80, closes=()):
    return {"side": side, "price": price, "bar_close": bar_close, "confidence": conf, "closes": list(closes)}


def test_robot_trade_lifecycle_and_limits():
    r = DemoRobot(100.0)
    r.start(RobotConfig(asset="X", expiry_min=1, amount=10, payout=0.8, take_profit=7, stop_loss=50))
    ev = r.step({"X": sig("BUY", 1.0, 1000)}, now=1000)
    assert r.open and r.balance == 90.0 and "Opened CALL" in ev[0]
    assert not r.step({"X": sig("BUY", 1.0, 1000)}, now=1030)           # not due yet
    ev = r.step({"X": sig("HOLD", 1.2, 1060, closes=[(1060, 1.2)])}, now=1061)
    assert r.history[-1].result == "WIN" and r.balance == 108.0
    assert any("profit target" in e for e in ev) and not r.running   # +8 >= 7 → stops


def test_robot_auto_selects_strongest_and_never_martingales():
    r = DemoRobot(100.0)
    r.start(RobotConfig(asset="AUTO", watchlist=["A", "B", "C"], amount=5, stop_loss=0, take_profit=0))
    r.step({"A": sig("BUY", 1, 10, conf=60), "B": sig("SELL", 2, 10, conf=90), "C": sig("HOLD", 3, 10)}, now=10)
    assert r.open.asset == "B" and r.open.direction == "PUT"
    r.step({"B": sig("HOLD", 2.5, 70, closes=[(70, 2.5)])}, now=71)      # PUT lost
    assert r.history[-1].result == "LOSS" and r.balance == 95.0
    r.step({"B": sig("SELL", 2.5, 70, conf=90), "A": sig("BUY", 1, 70, conf=60)}, now=72)
    assert r.open.stake == 5.0                                           # same stake after a loss
    assert DemoRobot.from_dict(r.to_dict()).to_dict() == r.to_dict()


def test_robot_session_pnl_counts_open_stake():
    r = DemoRobot(100.0)
    r.start(RobotConfig(asset="X", amount=10, stop_loss=0, take_profit=0))
    r.step({"X": sig("BUY", 1.0, 1000)}, now=1000)
    assert r.session_pnl == 0.0 and r.equity() == 100.0
    r.start(RobotConfig(asset="X", amount=10))          # restart while trade still open
    assert r.session_pnl == 0.0
