"""Background robot runner: command files, state file, restart survival."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mobile"))

import robot_runner as rr  # noqa: E402
from robot import RobotConfig  # noqa: E402
from dataclasses import asdict  # noqa: E402


def fake_market(price_by_call):
    calls = {"n": 0}

    def analyze(symbol, method, mode, expiry, settings, models=None, **kw):
        calls["n"] += 1
        price, bar_close, side = price_by_call(calls["n"])
        return {"side": side, "price": price, "bar_close": bar_close, "confidence": 80,
                "closes": [(bar_close, price)]}
    return analyze


def test_commands_trade_and_survive_restart(tmp_path, monkeypatch):
    seq = {1: (100.0, 1000, "BUY"), 2: (101.0, 1060, "HOLD")}
    monkeypatch.setattr(rr.lab, "analyze", fake_market(lambda n: seq.get(n, (101.0, 1060, "HOLD"))))
    notes = []
    d = str(tmp_path)
    cfg = RobotConfig(asset="BTC/USDT", amount=10, payout=0.8, stop_loss=0, take_profit=0)
    rr.push_command(d, "start", cfg=asdict(cfg), settings={"notify": True})

    r1 = rr.Runner(d, notify=lambda t, m, **kw: notes.append(m))
    assert r1.tick(now=1000.0)                                   # start + first cycle → trade opened
    st = rr.read_state(d)
    assert rr.is_active(st) and st["robot"]["open"]["direction"] == "CALL"
    assert not list((tmp_path / rr.CMD_DIR).iterdir())           # command consumed

    # "app closed / service killed": a brand-new runner continues from the file
    r2 = rr.Runner(d, notify=lambda t, m, **kw: notes.append(m))
    assert r2.robot.open and r2.robot.balance == 990.0
    r2.cycle()                                                   # past due → graded
    r2.save()
    st = rr.read_state(d)
    assert st["robot"]["history"][-1]["result"] == "WIN" and st["robot"]["balance"] == 1008.0
    assert any("WIN" in n for n in notes) and any("WIN" in line for line in st["log"])

    rr.push_command(d, "stop")
    r2.tick(now=2000.0)
    assert not rr.is_active(rr.read_state(d))


def test_loop_exits_when_idle(tmp_path, monkeypatch):
    monkeypatch.setattr(rr.time, "sleep", lambda s: None)
    clock = {"t": 0.0}

    def fake_time():
        clock["t"] += 1.0
        return clock["t"]
    monkeypatch.setattr(rr.time, "time", fake_time)
    r = rr.Runner(str(tmp_path))
    r.loop(exit_when_idle=True)                                   # returns instead of spinning forever
    assert "heartbeat" in rr.read_state(str(tmp_path))


def test_halal_mode_filters_running_robots(tmp_path):
    r = rr.Runner(str(tmp_path))
    r.robot.start(RobotConfig(asset="^GSPC", watchlist=["^GSPC", "BTC/USDT", "DOGE/USDT"]))
    r.live.cfg.symbols = ["DOGE/USDT", "ETH/USDT"]
    r._apply({"cmd": "settings", "settings": {"halal": True}})
    assert r.robot.running and r.robot.cfg.asset == "AUTO" and r.robot.cfg.watchlist == ["BTC/USDT"]
    assert r.live.cfg.symbols == ["ETH/USDT"]
    r.live.cfg.symbols, r.live.running = ["DOGE/USDT"], True
    r._apply({"cmd": "settings", "settings": {"halal": True}})
    assert not r.live.running and "halal" in r.live.stop_reason
