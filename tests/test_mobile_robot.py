

def test_history_bounded_for_long_runs():
    from robot import DemoRobot, RobotConfig
    r = DemoRobot(10_000_000)
    r.start(RobotConfig(asset="X", amount=1, max_trades=0, take_profit=0, stop_loss=0))
    for i in range(700):
        t0 = 1000 + i * 120
        r.step({"X": {"side": "BUY", "confidence": 60, "price": 1.0, "bar_close": t0, "closes": []}}, now=t0)
        r.step({"X": {"side": "HOLD", "confidence": 0, "price": 1.0, "bar_close": t0,
                      "closes": [(t0 + 60, 1.1)]}}, now=t0 + 61)
    assert len(r.history) == 500 and r.history[-1].result == "WIN"
