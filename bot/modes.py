"""Standard vs scalping mode.

Scalping mode deep-merges `scalping.overrides` from config.yaml over the
normal settings (faster indicators, tighter stops, 1m timeframe…) and turns
on the extra scalping rules below.
"""
from __future__ import annotations

import copy
import datetime as dt
from dataclasses import dataclass


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def apply_mode(cfg: dict, scalp: bool | None = None) -> dict:
    """Return the effective config. `scalp=None` uses scalping.enabled."""
    sc = cfg.get("scalping", {})
    on = sc.get("enabled", False) if scalp is None else scalp
    eff = deep_merge(cfg, sc.get("overrides", {})) if on else copy.deepcopy(cfg)
    eff["mode"] = "scalp" if on else "standard"
    eff["scalp_rules"] = ScalpRules.from_cfg(sc.get("rules", {}), on)
    return eff


@dataclass
class ScalpRules:
    enabled: bool = False
    session_start_utc: int = 7          # trade only from 07:00 …
    session_end_utc: int = 21           # … to 21:00 UTC (London + New York)
    max_spread_atr_pct: float = 15.0    # skip if spread > 15% of ATR
    breakeven_r: float = 0.6            # move SL to entry at 0.6 x stop distance
    breakeven_lock_pct: float = 0.0005  # lock 0.05% beyond entry (covers fees)
    max_bars_in_trade: int = 15         # time exit (0 = off)
    min_target_fee_multiple: float = 3.0  # target must be >= 3x round-trip fees

    @classmethod
    def from_cfg(cls, d: dict, enabled: bool) -> "ScalpRules":
        known = {k: v for k, v in (d or {}).items() if k in cls.__dataclass_fields__}
        return cls(enabled=enabled, **{k: v for k, v in known.items() if k != "enabled"})

    # ---- entry filters ----
    def in_session(self, when: dt.datetime | None = None) -> bool:
        if not self.enabled:
            return True
        h = (when or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc).hour
        s, e = self.session_start_utc, self.session_end_utc
        return s <= h < e if s <= e else (h >= s or h < e)

    def spread_ok(self, bid: float | None, ask: float | None, atr: float) -> bool:
        if not self.enabled or not self.max_spread_atr_pct or not bid or not ask or atr <= 0:
            return True
        return (ask - bid) <= atr * self.max_spread_atr_pct / 100

    def fee_ok(self, entry: float, target: float, fee: float) -> bool:
        """With 0.1% per side a scalp needs a big enough move just to pay fees."""
        if not self.enabled or not self.min_target_fee_multiple:
            return True
        return abs(target - entry) >= self.min_target_fee_multiple * 2 * fee * entry

    def check_entry(self, entry, target, atr, fee, bid=None, ask=None, when=None) -> tuple[bool, str]:
        if not self.in_session(when):
            return False, "outside session hours"
        if not self.spread_ok(bid, ask, atr):
            return False, "spread too wide vs ATR"
        if not self.fee_ok(entry, target, fee):
            return False, "target too small to cover fees"
        return True, "ok"

    # ---- position management ----
    def breakeven_stop(self, side: str, entry: float, stop: float, price: float,
                       stop_dist: float) -> float:
        """Return the new stop (unchanged if breakeven is not due)."""
        if not self.enabled or not self.breakeven_r:
            return stop
        sign = 1 if side == "BUY" else -1
        be = entry * (1 + sign * self.breakeven_lock_pct)
        moved = (stop >= be) if sign > 0 else (stop <= be)
        if not moved and sign * (price - entry) >= self.breakeven_r * stop_dist:
            return be
        return stop

    def time_exit(self, bars_open: int) -> bool:
        return self.enabled and self.max_bars_in_trade > 0 and bars_open >= self.max_bars_in_trade
