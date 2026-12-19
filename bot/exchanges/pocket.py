"""Pocket Option signal engine.

Pocket Option offers no official trading API. Third-party libraries that
drive it through a reverse-engineered websocket break its terms of service
and can get the account blocked, so this module does NOT place trades.
It produces CALL/PUT signals with an expiry and a suggested stake, sends
them to console/Telegram, and then grades each signal after expiry so you
can see the real win rate before risking money.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

TF_SECONDS = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600}


@dataclass
class BinarySignal:
    asset: str
    direction: str        # CALL / PUT
    entry: float
    expiry_s: int
    stake: float
    confidence: float
    created: float = field(default_factory=time.time)
    result: str | None = None   # WIN / LOSS / DRAW

    @property
    def due(self) -> float:
        return self.created + self.expiry_s


class PocketSignals:
    def __init__(self, payout: float = 0.85, expiry_candles: int = 3):
        self.payout = payout
        self.expiry_candles = expiry_candles
        self.open: list[BinarySignal] = []
        self.closed: list[BinarySignal] = []

    @property
    def breakeven_winrate(self) -> float:
        """Win rate needed just to break even: 1 / (1 + payout)."""
        return 1 / (1 + self.payout)

    def emit(self, asset, side, price, timeframe, stake, confidence) -> BinarySignal:
        sig = BinarySignal(asset, "CALL" if side == "BUY" else "PUT", price,
                           TF_SECONDS[timeframe] * self.expiry_candles, stake, confidence)
        self.open.append(sig)
        return sig

    def has_open(self, asset: str) -> bool:
        return any(s.asset == asset for s in self.open)

    def grade(self, asset: str, price: float) -> list[BinarySignal]:
        now, done = time.time(), []
        for s in [s for s in self.open if s.asset == asset and now >= s.due]:
            if price == s.entry:
                s.result = "DRAW"
            else:
                won = price > s.entry if s.direction == "CALL" else price < s.entry
                s.result = "WIN" if won else "LOSS"
            self.open.remove(s)
            self.closed.append(s)
            done.append(s)
        return done

    def stats(self) -> dict:
        graded = [s for s in self.closed if s.result != "DRAW"]
        wins = sum(s.result == "WIN" for s in graded)
        pnl = sum(s.stake * self.payout if s.result == "WIN" else -s.stake
                  for s in graded)
        return {"signals": len(graded), "wins": wins,
                "winrate": round(100 * wins / len(graded), 1) if graded else 0.0,
                "breakeven": round(100 * self.breakeven_winrate, 1),
                "sim_pnl": round(pnl, 2)}

    @staticmethod
    def format(sig: BinarySignal) -> str:
        arrow = "🟢 CALL ⬆️" if sig.direction == "CALL" else "🔴 PUT ⬇️"
        return (f"{arrow}  {sig.asset}\n"
                f"Entry: {sig.entry:.5f}\n"
                f"Expiry: {sig.expiry_s // 60} min\n"
                f"Stake: {sig.stake}\n"
                f"Confidence: {sig.confidence}%")
