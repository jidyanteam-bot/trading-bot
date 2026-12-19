"""Backtesting for both spot (SL/TP) and binary-option (fixed expiry) styles.
Signals are computed on candle i's close and filled at candle i+1's open,
so there is no look-ahead."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .indicators import add_all
from .risk import RiskManager
from .strategies import Ensemble

WARMUP = 210


def backtest_spot(df: pd.DataFrame, cfg: dict, equity=1000.0, fee=0.001) -> dict:
    d = add_all(df, cfg.get("indicators"))
    ens = Ensemble(cfg.get("strategy", {}))
    rm = RiskManager(**cfg.get("risk", {}))
    pos, trades, curve = None, [], []
    for i in range(WARMUP, len(d) - 1):
        bar, nxt = d.iloc[i], d.iloc[i + 1]
        if pos:
            # conservative: if both stop and target are inside the bar, assume stop first
            exit_px = None
            if bar.low <= pos["stop"]:
                exit_px, why = pos["stop"], "stop"
            elif bar.high >= pos["target"]:
                exit_px, why = pos["target"], "target"
            if exit_px is None:
                pos["stop"] = rm.trail("BUY", pos["stop"], bar.close, bar.atr)
            else:
                pnl = (exit_px - pos["entry"]) * pos["qty"] - fee * pos["qty"] * (exit_px + pos["entry"])
                equity += pnl
                trades.append({"entry": pos["entry"], "exit": exit_px, "pnl": pnl, "why": why})
                pos = None
        sig = ens.evaluate(d, i)
        if pos and sig.side == "SELL":
            px = nxt.open
            pnl = (px - pos["entry"]) * pos["qty"] - fee * pos["qty"] * (px + pos["entry"])
            equity += pnl
            trades.append({"entry": pos["entry"], "exit": px, "pnl": pnl, "why": "signal"})
            pos = None
        elif not pos and sig.side == "BUY":
            entry = nxt.open
            stop, target = rm.levels("BUY", entry, sig.atr)
            qty = rm.position_size(equity, entry, stop)
            if qty > 0:
                pos = {"entry": entry, "stop": stop, "target": target, "qty": qty}
        curve.append(equity)
    return _summary(trades, curve, start=curve[0] if curve else equity)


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
