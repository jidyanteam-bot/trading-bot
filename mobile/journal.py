"""Journal of the user's own (manual) trades and their comparison with the demo robot.
Pocket Option has no API, so manual trades are recorded by the user: either the result of a robot trade
they copied, or a trade of their own. No Kivy imports here."""
from __future__ import annotations

import time
import uuid

RESULTS = ("WIN", "LOSS", "DRAW")


def entry(asset, direction, stake, payout, result, robot_ref=None, when=None) -> dict:
    """robot_ref = 'asset|opened' of the robot trade this copies (None for a trade of your own)."""
    if result not in RESULTS:
        raise ValueError(result)
    stake, payout = round(float(stake), 2), float(payout)
    pnl = round(stake * payout, 2) if result == "WIN" else -stake if result == "LOSS" else 0.0
    return {"id": uuid.uuid4().hex[:10], "time": when or time.time(), "asset": asset, "direction": direction,
            "stake": stake, "payout": payout, "result": result, "pnl": pnl, "robot_ref": robot_ref}


def ref(trade) -> str:
    """Key of a robot trade (robot.Trade or its dict)."""
    get = trade.get if isinstance(trade, dict) else lambda k: getattr(trade, k)
    return f"{get('asset')}|{int(get('opened'))}"


def summary(rows) -> dict:
    """rows: dicts or Trades with result, pnl, stake, payout."""
    def g(r, k, d=0.0):
        return (r.get(k, d) if isinstance(r, dict) else getattr(r, k, d)) or d
    graded = [r for r in rows if g(r, "result", "") in ("WIN", "LOSS")]
    wins = sum(g(r, "result", "") == "WIN" for r in graded)
    staked = sum(g(r, "stake") for r in rows if g(r, "result", "") in RESULTS)
    pnl = round(sum(g(r, "pnl") for r in rows if g(r, "result", "") in RESULTS), 2)
    pays = [g(r, "payout") for r in graded if g(r, "payout")]
    avg_pay = sum(pays) / len(pays) if pays else 0.85
    return {"trades": len(graded), "wins": wins,
            "winrate": round(100 * wins / len(graded), 1) if graded else 0.0,
            "pnl": pnl, "roi": round(100 * pnl / staked, 1) if staked else 0.0,
            "breakeven": round(100 / (1 + avg_pay), 1)}


def compare(robot_history, manual) -> dict:
    """Robot vs you, plus the trades you copied from the robot, matched one to one."""
    robot_by_ref = {ref(t): t for t in robot_history}
    pairs = [(robot_by_ref[m["robot_ref"]], m) for m in manual if m.get("robot_ref") in robot_by_ref]
    same = sum(1 for t, m in pairs if t.result == m["result"])
    copied_robot = summary([t for t, _ in pairs])
    copied_me = summary([m for _, m in pairs])
    return {"robot": summary(robot_history), "me": summary(manual), "own": summary([m for m in manual if not m.get("robot_ref")]),
            "copied": len(pairs), "same": same, "same_pct": round(100 * same / len(pairs), 1) if pairs else 0.0,
            "copied_robot": copied_robot, "copied_me": copied_me,
            "roi_gap": round(copied_me["roi"] - copied_robot["roi"], 1) if pairs else 0.0}
