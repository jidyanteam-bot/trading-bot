"""Demo trading robot: places virtual fixed-expiry (CALL/PUT) trades on a
virtual balance, using live market candles. It never touches a real broker.
Pure logic (no Kivy) so it can be unit-tested."""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field


@dataclass
class RobotConfig:
    asset: str = "AUTO"                 # symbol, or AUTO = strongest signal in the watchlist
    watchlist: list = field(default_factory=lambda: ["BTC/USDT", "ETH/USDT", "SOL/USDT", "EURUSD=X"])
    method: str = "ensemble"
    mode: str = "standard"              # standard | scalp (indicator presets)
    expiry_min: int = 1                 # 1, 3, 5, 15 or 30 (Pocket Option expiries)
    stake_mode: str = "fixed"           # fixed | percent  (no martingale, ever)
    amount: float = 2.0                 # $ per trade (fixed) or % of balance (percent)
    payout: float = 0.85                # default payout
    payouts: dict = field(default_factory=dict)   # per-asset payout, as shown on Pocket Option
    min_stake: float = 1.0              # Pocket Option's minimum trade
    take_profit: float = 20.0           # stop the session at +$X (0 = off)
    stop_loss: float = 20.0             # stop the session at -$X (0 = off)
    max_trades: int = 50                # 0 = unlimited
    min_confidence: float = 0.0         # extra filter on top of the method


@dataclass
class Trade:
    asset: str
    direction: str                      # CALL / PUT
    entry: float
    stake: float
    opened: float                       # close time of the entry candle (unix s)
    due: float                          # opened + expiry
    method: str
    confidence: float
    result: str | None = None           # WIN / LOSS / DRAW
    exit: float | None = None
    pnl: float = 0.0
    payout: float = 0.0                 # locked when the trade opens, as on Pocket Option


class DemoRobot:
    def __init__(self, balance: float = 1000.0):
        self.balance = balance
        self.cfg = RobotConfig()
        self.running = False
        self.session_start_balance = balance
        self.session_trades = 0
        self.open: Trade | None = None
        self.history: list[Trade] = []
        self.stop_reason = ""
        self._last_bar: dict[str, float] = {}

    # ---------------------------------------------------------------- session
    def equity(self) -> float:
        """Balance including the stake reserved in an open trade."""
        return round(self.balance + (self.open.stake if self.open else 0.0), 2)

    @property
    def session_pnl(self) -> float:
        return round(self.equity() - self.session_start_balance, 2)

    def start(self, cfg: RobotConfig) -> None:
        self.cfg, self.running, self.stop_reason = cfg, True, ""
        self.session_start_balance, self.session_trades = self.equity(), 0

    def stop(self, reason: str = "stopped by you") -> None:
        self.running, self.stop_reason = False, reason

    def reset(self, balance: float = 1000.0) -> None:
        self.__init__(balance)

    def stake(self) -> float:
        amt = self.cfg.amount if self.cfg.stake_mode == "fixed" else self.balance * self.cfg.amount / 100
        amt = max(amt, self.cfg.min_stake)               # the platform refuses smaller trades
        return round(amt, 2) if amt <= self.balance else 0.0

    def payout_for(self, asset: str) -> float:
        return self.cfg.payouts.get(asset.upper(), self.cfg.payout)

    def _limits(self) -> str | None:
        c = self.cfg
        if c.take_profit and self.session_pnl >= c.take_profit:
            return f"profit target reached (+${self.session_pnl:.2f})"
        if c.stop_loss and self.session_pnl <= -c.stop_loss:
            return f"loss limit reached (${self.session_pnl:.2f})"
        if c.max_trades and self.session_trades >= c.max_trades:
            return f"{c.max_trades} trades done"
        if self.stake() <= 0:
            return "balance empty"
        return None

    # ---------------------------------------------------------------- main step
    def step(self, sigs: dict, now: float | None = None) -> list[str]:
        """sigs: asset -> signal dict with side, confidence, price and `closes`
        [(candle_close_time, close), ...]. Returns human-readable events."""
        now = now or time.time()
        events = []
        if self.open:
            ev = self._grade(sigs.get(self.open.asset), now)
            if ev:
                events.append(ev)
        if self.running and not self.open:
            why = self._limits()
            if why:
                self.stop(why)
                events.append(f"Robot stopped: {why}")
            else:
                ev = self._maybe_open(sigs)
                if ev:
                    events.append(ev)
        return events

    def _grade(self, sig: dict | None, now: float) -> str | None:
        t = self.open
        if now < t.due or not sig:
            return None
        # price at expiry = close of the candle that closes at (or just after) the due time
        exit_ = next((c for ct, c in sig.get("closes", []) if ct >= t.due - 1), None)
        if exit_ is None:
            if now > t.due + 3300:       # app was closed too long: expiry candle no longer in data
                t.result, t.exit, t.pnl = "VOID", None, 0.0
                self.balance = round(self.balance + t.stake, 2)       # refund
                self.history.append(t)
                del self.history[:-500]          # the service runs for weeks: keep it bounded
                self.open = None
                return f"VOID {t.asset}: expiry candle unavailable (app was closed) — stake refunded"
            return None                  # that candle has not closed yet
        t.exit = exit_
        if exit_ == t.entry:
            t.result, t.pnl = "DRAW", 0.0
        else:
            won = (exit_ > t.entry) == (t.direction == "CALL")
            t.result = "WIN" if won else "LOSS"
            t.pnl = round(t.stake * (t.payout or self.cfg.payout) if won else -t.stake, 2)
        self.balance = round(self.balance + t.stake + t.pnl, 2)   # stake was reserved at entry
        self.history.append(t)
        del self.history[:-500]          # the service runs for weeks: keep it bounded
        self.open = None
        return f"{t.result} {t.asset} {t.direction} {t.pnl:+.2f}  (entry {t.entry:g} to {exit_:g})"

    def pick(self, sigs: dict) -> tuple[str, dict] | None:
        c = self.cfg
        cands = [c.asset] if c.asset != "AUTO" else list(c.watchlist)
        best = None
        for a in cands:
            s = sigs.get(a)
            if not s or "error" in s or s.get("side", "HOLD") == "HOLD" or s.get("blocked"):
                continue
            if s.get("confidence", 0) < c.min_confidence:
                continue
            if self._last_bar.get(a) == s.get("bar_close"):
                continue                 # already traded this candle
            if best is None or s["confidence"] > best[1]["confidence"]:
                best = (a, s)
        return best

    def _maybe_open(self, sigs: dict) -> str | None:
        got = self.pick(sigs)
        if not got:
            return None
        asset, s = got
        stake = self.stake()
        opened = s["bar_close"]
        self.open = Trade(asset, "CALL" if s["side"] == "BUY" else "PUT", s["price"], stake,
                          opened, opened + self.cfg.expiry_min * 60, self.cfg.method, s["confidence"],
                          payout=self.payout_for(asset))
        self.balance = round(self.balance - stake, 2)
        self.session_trades += 1
        self._last_bar[asset] = opened
        return f"Opened {self.open.direction} {asset} ${stake:.2f} @ {s['price']:g} for {self.cfg.expiry_min} min"

    # ---------------------------------------------------------------- stats & persistence
    def stats(self) -> dict:
        g = [t for t in self.history if t.result in ("WIN", "LOSS")]
        wins = sum(t.result == "WIN" for t in g)
        return {"trades": len(g), "wins": wins, "winrate": round(100 * wins / len(g), 1) if g else 0.0,
                "pnl": round(sum(t.pnl for t in self.history), 2),
                "breakeven": round(100 / (1 + (sum(t.payout or self.cfg.payout for t in g) / len(g) if g
                                                else self.cfg.payout)), 1)}

    def equity_curve(self) -> list:
        out, run = [], 0.0
        for t in self.history:
            run += t.pnl
            out.append(round(run, 2))
        return out

    def to_dict(self) -> dict:
        return {"balance": self.balance, "cfg": asdict(self.cfg), "running": self.running,
                "session_start_balance": self.session_start_balance, "session_trades": self.session_trades,
                "open": asdict(self.open) if self.open else None, "stop_reason": self.stop_reason,
                "history": [asdict(t) for t in self.history[-500:]], "last_bar": self._last_bar}

    @classmethod
    def from_dict(cls, d: dict) -> "DemoRobot":
        r = cls(d.get("balance", 1000.0))
        known = RobotConfig.__dataclass_fields__
        r.cfg = RobotConfig(**{k: v for k, v in d.get("cfg", {}).items() if k in known})
        r.running = d.get("running", False)
        r.session_start_balance = d.get("session_start_balance", r.balance)
        r.session_trades = d.get("session_trades", 0)
        r.open = Trade(**d["open"]) if d.get("open") else None
        r.stop_reason = d.get("stop_reason", "")
        r.history = [Trade(**t) for t in d.get("history", [])]
        r._last_bar = d.get("last_bar", {})
        return r
