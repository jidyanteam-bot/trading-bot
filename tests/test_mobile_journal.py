import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "mobile"))

import journal  # noqa: E402
from robot import Trade  # noqa: E402


def rt(asset, opened, result, stake=10.0, payout=0.9):
    pnl = stake * payout if result == "WIN" else -stake if result == "LOSS" else 0.0
    return Trade(asset, "CALL", 1.0, stake, opened, opened + 60, "ensemble", 70, result=result, pnl=pnl, payout=payout)


def test_entry_pnl():
    assert journal.entry("EUR/USD", "CALL", 10, 0.92, "WIN")["pnl"] == 9.2
    assert journal.entry("EUR/USD", "PUT", 10, 0.92, "LOSS")["pnl"] == -10
    assert journal.entry("EUR/USD", "PUT", 10, 0.92, "DRAW")["pnl"] == 0
    with pytest.raises(ValueError):
        journal.entry("EUR/USD", "PUT", 10, 0.92, "MAYBE")


def test_compare_copied_and_own():
    robot = [rt("EURUSD=X", 1000, "WIN"), rt("EURUSD=X", 2000, "WIN"), rt("BTC/USDT", 3000, "LOSS"),
             Trade("EURUSD=X", "PUT", 1, 5, 4000, 4060, "ai", 60, result="VOID")]
    manual = [journal.entry("EURUSD=X", "CALL", 10, 0.9, "WIN", robot_ref=journal.ref(robot[0])),
              journal.entry("EURUSD=X", "CALL", 10, 0.8, "LOSS", robot_ref=journal.ref(robot[1])),   # late entry
              journal.entry("GBP/USD", "PUT", 5, 0.85, "WIN")]
    c = journal.compare(robot, manual)
    assert c["robot"]["trades"] == 3 and c["robot"]["wins"] == 2          # VOID not counted
    assert c["copied"] == 2 and c["same"] == 1 and c["same_pct"] == 50.0
    assert c["copied_robot"]["roi"] == 90.0 and c["copied_me"]["roi"] == -5.0 and c["roi_gap"] == -95.0
    assert c["own"]["trades"] == 1 and c["me"]["trades"] == 3
    assert c["me"]["pnl"] == round(9 - 10 + 4.25, 2)


def test_empty():
    c = journal.compare([], [])
    assert c["copied"] == 0 and c["me"]["trades"] == 0 and c["robot"]["roi"] == 0.0
