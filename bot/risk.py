"""Risk management: position sizing, ATR stops, daily loss / streak guards."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field


@dataclass
class RiskManager:
    risk_per_trade: float = 0.01      # 1% of equity risked per trade
    atr_sl_mult: float = 1.5          # stop = entry -/+ 1.5 ATR
    rr_ratio: float = 2.0             # take-profit = 2x the stop distance
    max_daily_loss: float = 0.05      # halt for the day after -5%
    max_consecutive_losses: int = 3   # pause after 3 losses in a row
    max_open_positions: int = 3
    trailing_atr_mult: float = 1.0    # trailing stop distance (0 = off)

    _day: dt.date = field(default_factory=lambda: dt.datetime.now(dt.timezone.utc).date())
    _day_start_equity: float | None = None
    _day_pnl: float = 0.0
    _loss_streak: int = 0

    # ---- guards ----
    def _roll_day(self, equity: float):
        today = dt.datetime.now(dt.timezone.utc).date()
        if today != self._day or self._day_start_equity is None:
            self._day, self._day_start_equity, self._day_pnl = today, equity, 0.0
            self._loss_streak = 0

    def can_trade(self, equity: float, open_positions: int) -> tuple[bool, str]:
        self._roll_day(equity)
        if open_positions >= self.max_open_positions:
            return False, "max open positions reached"
        if self._day_start_equity and self._day_pnl <= -self.max_daily_loss * self._day_start_equity:
            return False, "daily loss limit hit — trading halted until tomorrow (UTC)"
        if self._loss_streak >= self.max_consecutive_losses:
            return False, f"{self._loss_streak} losses in a row — cooling down"
        return True, "ok"

    def record(self, pnl: float):
        self._day_pnl += pnl
        self._loss_streak = self._loss_streak + 1 if pnl < 0 else 0

    # ---- sizing ----
    def levels(self, side: str, entry: float, atr: float) -> tuple[float, float]:
        d = self.atr_sl_mult * atr
        if side == "BUY":
            return entry - d, entry + self.rr_ratio * d
        return entry + d, entry - self.rr_ratio * d

    def position_size(self, equity: float, entry: float, stop: float) -> float:
        """Units so that hitting the stop loses `risk_per_trade` of equity."""
        per_unit = abs(entry - stop)
        if per_unit <= 0:
            return 0.0
        qty = (equity * self.risk_per_trade) / per_unit
        return min(qty, equity / entry)   # never exceed 1x notional (spot)

    def binary_stake(self, balance: float, confidence: float) -> float:
        """Stake for a fixed-payout option (Pocket Option). Flat %, scaled
        slightly by confidence. No martingale — doubling after losses is the
        fastest way to empty an account."""
        scale = 0.5 + min(max((confidence - 60) / 40, 0), 1) * 0.5  # 0.5..1.0
        return round(balance * self.risk_per_trade * scale, 2)

    def trail(self, side: str, stop: float, price: float, atr: float) -> float:
        if not self.trailing_atr_mult:
            return stop
        d = self.trailing_atr_mult * atr
        return max(stop, price - d) if side == "BUY" else min(stop, price + d)
