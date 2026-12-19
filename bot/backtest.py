"""Backtesting for both spot (SL/TP) and binary-option (fixed expiry) styles.
Signals are computed on candle i's close and filled at candle i+1's open,
so there is no look-ahead."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .indicators import add_all
from .modes import ScalpRules
from .risk import RiskManager
from .strategies import Ensemble

WARMUP = 210


def backtest_spot(df: pd.DataFrame, cfg: dict, equity=1000.0, fee=0.001) -> dict:
    """Long-only spot backtest. Pass an effective config from modes.apply_mode
    to test scalping mode (breakeven, time exit, session and fee filters)."""
    d = add_all(df, cfg.get("indicators"))
    ens = Ensemble(cfg.get("strategy", {}))
    rm = RiskManager(**cfg.get("risk", {}))
    rules = cfg.get("scalp_rules") or ScalpRules()
    pos, trades, curve, skipped = None, [], [], 0

    def close(px, why):
        nonlocal equity, pos
        pnl = (px - pos["entry"]) * pos["qty"] - fee * pos["qty"] * (px + pos["entry"])
        equity += pnl
        trades.append({"entry": pos["entry"], "exit": px, "pnl": pnl, "why": why})
        pos = None

    for i in range(WARMUP, len(d) - 1):
        bar, nxt = d.iloc[i], d.iloc[i + 1]
        if pos:
            # conservative: if both stop and target are inside the bar, assume stop first
            if bar.low <= pos["stop"]:
                close(pos["stop"], "stop")
            elif bar.high >= pos["target"]:
                close(pos["target"], "target")
            elif rules.time_exit(i - pos["bar"]):
                close(bar.close, "time")
            else:
                pos["stop"] = rules.breakeven_stop("BUY", pos["entry"], pos["stop"], bar.close, pos["dist"])
                pos["stop"] = rm.trail("BUY", pos["stop"], bar.close, bar.atr)
        sig = ens.evaluate(d, i)
        if pos and sig.side == "SELL":
            close(nxt.open, "signal")
        elif not pos and sig.side == "BUY":
            entry = nxt.open
            stop, target = rm.levels("BUY", entry, sig.atr)
            ok, _ = rules.check_entry(entry, target, sig.atr, fee, when=d.index[i + 1].to_pydatetime())
            qty = rm.position_size(equity, entry, stop) if ok else 0
            if qty > 0:
                pos = {"entry": entry, "stop": stop, "target": target, "qty": qty,
                       "dist": entry - stop, "bar": i + 1}
            elif not ok:
                skipped += 1
        curve.append(equity)
    res = _summary(trades, curve, start=curve[0] if curve else equity)
    if trades:
        res["exits"] = pd.Series([t["why"] for t in trades]).value_counts().to_dict()
    if rules.enabled:
        res["skipped_by_scalp_filters"] = skipped
    return res


def backtest_binary(df: pd.DataFrame, cfg: dict, payout=0.85, expiry=3, stake_pct=0.01,
                    balance=1000.0) -> dict:
    d = add_all(df, cfg.get("indicators"))
    ens = Ensemble(cfg.get("strategy", {}))
    trades, curve, i = [], [], WARMUP
    while i < len(d) - expiry - 1:
        sig = ens.evaluate(d, i)
        if sig.side == "HOLD":
            i += 1
            continue
        entry, exit_ = d.iloc[i + 1].open, d.iloc[i + expiry].close
        stake = balance * stake_pct
        won = exit_ > entry if sig.side == "BUY" else exit_ < entry
        pnl = stake * payout if won else -stake
        balance += pnl
        trades.append({"pnl": pnl, "won": won})
        curve.append(balance)
        i += expiry
    res = _summary(trades, curve, start=curve[0] - trades[0]["pnl"] if trades else balance)
    res["breakeven_winrate_%"] = round(100 / (1 + payout), 1)
    return res


def _summary(trades, curve, start) -> dict:
    if not trades:
        return {"trades": 0, "note": "no signals passed the filters"}
    pnl = np.array([t["pnl"] for t in trades])
    eq = np.array(curve)
    peak = np.maximum.accumulate(eq)
    gross_loss = -pnl[pnl < 0].sum()
    out = {
        "trades": len(trades),
        "winrate_%": round(100 * (pnl > 0).mean(), 1),
        "net_pnl": round(pnl.sum(), 2),
        "return_%": round(100 * pnl.sum() / start, 2),
        "profit_factor": round(pnl[pnl > 0].sum() / gross_loss, 2) if gross_loss else float("inf"),
        "max_drawdown_%": round(100 * ((peak - eq) / peak).max(), 2),
        "avg_trade": round(pnl.mean(), 2),
    }
    return {k: (float(v) if isinstance(v, np.floating) else v) for k, v in out.items()}
