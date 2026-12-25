"""Automatic Binance Spot robot (real account or Testnet), run by robot_runner in the background service.

Rules:
* BUY signal (fresh candle, not blocked) and no position in that coin → market buy `amount` USDT,
  immediately protected by an OCO sell (take profit above, stop loss below) at the signal levels;
* SELL signal while holding → cancel that position's OCO and sell the robot's quantity;
* only positions the robot opened are ever touched — your other coins and orders are left alone;
* it stops opening trades at the daily loss limit, the daily trade limit, on an invalid key, or after
  repeated errors. Positions keep their exchange-side stop loss / take profit when it stops.
No Kivy imports here.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field

import binance_live as bl
import engine

AUTH_ERRORS = (-2014, -2015, -1022, -3, -4)
MAX_ERROR_CYCLES = 5


@dataclass
class LiveConfig:
    symbols: list = field(default_factory=lambda: ["BTC/USDT", "ETH/USDT"])
    mode: str = "standard"            # engine preset: standard (15m) | scalp (1m)
    amount: float = 10.0              # USDT per trade
    max_order: float = 25.0           # hard cap per order
    max_positions: int = 2
    daily_loss: float = 10.0          # USDT; robot stops when today's realised loss reaches it
    max_trades_day: int = 10


class LiveBot:
    def __init__(self, client_factory=None):
        self.client_factory = client_factory
        self._client = None
        self.cfg = LiveConfig()
        self.running = False
        self.testnet = True
        self.positions: dict = {}      # symbol -> {qty, entry, spent, list_id, opened}
        self.closed: list = []         # recent closed trades
        self.day = ""
        self.day_pnl = 0.0
        self.day_trades = 0
        self.last_bar: dict = {}
        self.error_cycles = 0
        self.stop_reason = ""
        self.last_cycle = 0.0

    # ------------------------------------------------------------------ persistence
    def to_dict(self) -> dict:
        return {"cfg": asdict(self.cfg), "running": self.running, "testnet": self.testnet,
                "positions": self.positions, "closed": self.closed[-50:], "day": self.day,
                "day_pnl": self.day_pnl, "day_trades": self.day_trades, "last_bar": self.last_bar,
                "stop_reason": self.stop_reason}

    @classmethod
    def from_dict(cls, d: dict | None, client_factory=None) -> "LiveBot":
        b = cls(client_factory)
        d = d or {}
        known = LiveConfig.__dataclass_fields__
        b.cfg = LiveConfig(**{k: v for k, v in (d.get("cfg") or {}).items() if k in known})
        for k in ("running", "testnet", "positions", "closed", "day", "day_pnl", "day_trades", "last_bar", "stop_reason"):
            if k in d:
                setattr(b, k, d[k])
        return b

    # ------------------------------------------------------------------ control
    def client(self):
        if self._client is None:
            self._client = self.client_factory() if self.client_factory else None
            if self._client is None:
                raise bl.BinanceError(-2, "Connect your Binance account first")
        return self._client

    def start(self, cfg: LiveConfig) -> str:
        self.cfg, self.running, self.stop_reason, self.error_cycles = cfg, True, "", 0
        self._client = None
        c = self.client()
        self.testnet = c.testnet
        c.connect()                    # re-checks the key and its permissions (no withdrawals)
        self.last_cycle = 0.0
        return (f"Binance robot started — {'Testnet' if self.testnet else 'LIVE'}, {cfg.amount:g} USDT per trade, "
                f"{len(cfg.symbols)} coins")

    def stop(self, reason: str) -> None:
        self.running, self.stop_reason = False, reason

    def active(self) -> bool:
        return self.running

    def due(self, now: float) -> bool:
        if not self.running and not self.positions:
            return False
        poll = max(15, engine.preset("binance", self.cfg.mode)["poll"])
        return now - self.last_cycle >= poll

    # ------------------------------------------------------------------ trading cycle
    def _new_day(self) -> None:
        today = time.strftime("%Y-%m-%d", time.gmtime())
        if today != self.day:
            self.day, self.day_pnl, self.day_trades = today, 0.0, 0

    def _record_close(self, sym, pos, received, how) -> str:
        exit_px = received / pos["qty"] if pos["qty"] else 0.0
        dust = max(0.0, pos.get("net", pos["qty"]) - pos["qty"]) * exit_px      # fee remainder kept in the account
        pnl = received + dust - pos["spent"]
        self.day_pnl += pnl
        self.closed.append({"symbol": sym, "entry": pos["entry"], "spent": pos["spent"], "received": received,
                            "pnl": pnl, "opened": pos["opened"], "closed": time.time(), "how": how})
        del self.closed[:-50]
        return f"Closed {sym} ({how}) {pnl:+.2f} USDT"

    def check_positions(self) -> list:
        """Detect positions whose stop loss or take profit filled on the exchange."""
        events, c = [], self.client()
        for sym, pos in list(self.positions.items()):
            if pos.get("list_id") is None:
                continue
            if c.list_status(pos["list_id"]) == "ALL_DONE":
                received = c.sold_since(sym, pos["opened"] * 1000)
                del self.positions[sym]
                exit_px = received / pos["qty"] if pos["qty"] else 0.0
                how = "take profit" if exit_px >= pos["entry"] else "stop loss"
                events.append(self._record_close(sym, pos, received, how))
        return events

    def cycle(self, settings: dict) -> list:
        self.last_cycle = time.time()
        self._new_day()
        events = []
        try:
            c = self.client()
            events += self.check_positions()
            if not self.running:
                return events
            if self.day_pnl <= -abs(self.cfg.daily_loss):
                self.stop("daily loss limit reached")
                return events + [f"Binance robot stopped: daily loss limit reached ({self.day_pnl:+.2f} USDT)"]
            syms = [s for s in self.cfg.symbols if not engine.is_yahoo(s)]

            def one(sym):
                try:
                    return engine.analyze(sym, "binance", self.cfg.mode, settings)
                except Exception as e:  # noqa: BLE001
                    return {"error": str(e)[:100]}
            with ThreadPoolExecutor(max_workers=max(1, min(6, len(syms)))) as ex:
                sigs = dict(zip(syms, ex.map(one, syms)))
            for sym in syms:
                s = sigs[sym]
                if "error" in s or s.get("blocked") or s["side"] == "HOLD":
                    continue
                pos = self.positions.get(sym)
                if pos and s["side"] == "SELL":
                    r = c.sell_qty(sym, pos["qty"], pos.get("list_id"))
                    del self.positions[sym]
                    events.append(self._record_close(sym, pos, r["received"], "sell signal"))
                elif not pos and s["side"] == "BUY" and self.last_bar.get(sym) != s["bar_time"]:
                    if len(self.positions) >= self.cfg.max_positions:
                        continue
                    if self.day_trades >= self.cfg.max_trades_day:
                        self.stop("daily trade limit reached")
                        events.append("Binance robot stopped: daily trade limit reached")
                        break
                    self.last_bar[sym] = s["bar_time"]
                    try:
                        r = c.buy_protected(sym, min(self.cfg.amount, self.cfg.max_order), s["stop"], s["target"],
                                            self.cfg.max_order)
                    except bl.BinanceError as e:
                        if e.code in AUTH_ERRORS:
                            raise
                        events.append(f"Skipped {sym}: {bl.explain(e)}")
                        continue
                    self.day_trades += 1
                    self.positions[sym] = {"qty": r["qty"], "entry": r["avg"], "spent": r["spent"],
                                           "list_id": r.get("list_id"), "opened": time.time() - 2,
                                           "net": r.get("net", r["qty"])}
                    events.append(f"Bought {sym} {r['qty']:g} @ {r['avg']:g} for {r['spent']:.2f} USDT"
                                  + ("" if r["protected"] else f" — {r.get('warning', '')}"))
            self.error_cycles = 0
        except bl.BinanceError as e:
            self.error_cycles += 1
            if e.code in AUTH_ERRORS or self.error_cycles >= MAX_ERROR_CYCLES:
                self.stop(bl.explain(e))
                events.append(f"Binance robot stopped: {bl.explain(e)}")
            else:
                events.append(f"Binance error: {bl.explain(e)}")
        return events

    def close_all(self) -> list:
        """Sell every position the robot holds (cancelling their stop / target first)."""
        events, c = [], self.client()
        for sym, pos in list(self.positions.items()):
            try:
                r = c.sell_qty(sym, pos["qty"], pos.get("list_id"))
                del self.positions[sym]
                events.append(self._record_close(sym, pos, r["received"], "closed by you"))
            except bl.BinanceError as e:
                events.append(f"Could not close {sym}: {bl.explain(e)}")
        return events
