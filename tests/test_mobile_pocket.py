import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "mobile"))

import pocket  # noqa: E402
import robot_runner as rr  # noqa: E402
from robot import DemoRobot, RobotConfig  # noqa: E402


def sig(side="BUY", price=100.0, bar=1000.0, closes=()):
    return {"side": side, "confidence": 70, "price": price, "bar_close": bar, "closes": list(closes)}


def test_names_and_text():
    assert pocket.name("EURUSD=X") == "EUR/USD" and pocket.name("BTC/USDT") == "Bitcoin"
    assert pocket.signal_text("EURUSD=X", "CALL", 1, 2) == "EUR/USD · BUY ▲ (Higher) · 1 min · $2.00"
    assert "SELL ▼ (Lower)" in pocket.signal_text("ETH/USDT", "PUT", 5, 3.5)


def test_parse_payouts():
    assert pocket.parse_payouts("eurusd=x:92, BTC/USDT: 85%, bad, X:500") == {"EURUSD=X": 0.92, "BTC/USDT": 0.85}


def test_payout_locked_per_asset():
    r = DemoRobot(100)
    r.start(RobotConfig(asset="EURUSD=X", amount=10, payout=0.8, payouts={"EURUSD=X": 0.92}))
    r.step({"EURUSD=X": sig()}, now=1000)
    assert r.open.payout == 0.92
    r.cfg.payouts = {"EURUSD=X": 0.5}                    # payout changes after entry: trade keeps 92%
    ev = r.step({"EURUSD=X": sig(closes=[(1060, 101.0)])}, now=1061)
    assert ev[0].startswith("WIN") and r.history[-1].pnl == 9.2


def test_minimum_stake():
    r = DemoRobot(100)
    r.start(RobotConfig(asset="EURUSD=X", stake_mode="percent", amount=0.5))   # 0.5% = $0.50 → $1 minimum
    assert r.stake() == 1.0
    r2 = DemoRobot(0.8)
    r2.start(RobotConfig(asset="EURUSD=X", amount=2))
    assert r2.step({"EURUSD=X": sig()}, now=1000) == ["Robot stopped: balance empty"]


def test_runner_sends_sync_notification(tmp_path, monkeypatch):
    notes = []
    run = rr.Runner(str(tmp_path), notify=lambda t, m, **kw: notes.append((t, m, kw)))
    run.robot.start(RobotConfig(asset="EURUSD=X", amount=2, expiry_min=1))
    monkeypatch.setattr(rr.lab, "analyze", lambda *a, **k: sig())
    run.cycle()
    t, m, kw = notes[-1]
    assert t == "Copy to Pocket Option" and kw["pocket"] == "EUR/USD · BUY ▲ (Higher) · 1 min · $2.00"
    assert 20 <= kw["valid"] <= 60
    run.settings["pocket_sync"] = False                   # off → ordinary trade notification
    run.robot.open = None
    run.robot._last_bar = {}
    run.cycle()
    assert notes[-1][0] == "Demo robot" and "pocket" not in notes[-1][2]


def test_halal_list():
    assert pocket.is_halal("EURUSD=X") and pocket.is_halal("gc=f") and pocket.is_halal("BTC/USDT")
    assert not pocket.is_halal("^GSPC") and not pocket.is_halal("DOGE/USDT") and not pocket.is_halal("AAPL")
    assert len(pocket.HALAL) == len(pocket.HALAL_SET)                      # no duplicates
    assert all(pocket.is_halal(x.strip()) for x in pocket.HALAL_DEFAULT.split(","))
    assert pocket.name("BZ=F") == "Brent Oil" and pocket.name("SI=F") == "Silver" and pocket.name("GBPJPY=X") == "GBP/JPY"
