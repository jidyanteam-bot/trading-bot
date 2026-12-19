"""Binance spot trader via ccxt.  Modes: paper | testnet | live."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass

import ccxt

log = logging.getLogger("bot")


@dataclass
class Position:
    symbol: str
    side: str
    qty: float
    entry: float
    stop: float
    target: float


def make_exchange(mode: str) -> ccxt.binance:
    ex = ccxt.binance({
        "apiKey": os.getenv("BINANCE_API_KEY", ""),
        "secret": os.getenv("BINANCE_API_SECRET", ""),
        "enableRateLimit": True,
        "options": {"defaultType": "spot"},
    })
    if mode == "testnet":
        ex.set_sandbox_mode(True)
    return ex


class BinanceTrader:
    """Long-only spot trading (SELL signals close longs; spot cannot short).
    Stops/targets are managed by the bot each cycle; keep it running."""

    def __init__(self, mode: str, fee: float = 0.001, paper_balance: float = 1000.0):
        assert mode in ("paper", "testnet", "live")
        self.mode = mode
        self.fee = fee
        self.ex = make_exchange(mode)
        self.ex.load_markets()
        self.paper_cash = paper_balance
        self.positions: dict[str, Position] = {}

    # ---------- account ----------
    def equity(self, quote="USDT", prices: dict | None = None) -> float:
        if self.mode == "paper":
            held = sum(p.qty * (prices or {}).get(s, p.entry) for s, p in self.positions.items())
            return self.paper_cash + held
        bal = self.ex.fetch_balance()
        return float(bal["total"].get(quote, 0.0))

    # ---------- orders ----------
    def _amount(self, symbol, qty):
        return float(self.ex.amount_to_precision(symbol, qty))

    def _min_ok(self, symbol, qty, price) -> bool:
        lim = self.ex.market(symbol)["limits"]
        min_cost = (lim.get("cost") or {}).get("min") or 0
        min_amt = (lim.get("amount") or {}).get("min") or 0
        return qty >= min_amt and qty * price >= min_cost

    def open_long(self, symbol: str, qty: float, price: float, stop: float, target: float):
        qty = self._amount(symbol, qty)
        if qty <= 0 or not self._min_ok(symbol, qty, price):
            log.warning("%s: size %.8f below exchange minimum — skipped", symbol, qty)
            return None
        if self.mode == "paper":
            cost = qty * price * (1 + self.fee)
            if cost > self.paper_cash:
                return None
            self.paper_cash -= cost
        else:
            o = self.ex.create_market_buy_order(symbol, qty)
            price = float(o.get("average") or price)
            qty = float(o.get("filled") or qty)
        self.positions[symbol] = Position(symbol, "BUY", qty, price, stop, target)
        return self.positions[symbol]

    def close(self, symbol: str, price: float, reason: str) -> float:
        pos = self.positions.pop(symbol, None)
        if not pos:
            return 0.0
        if self.mode == "paper":
            self.paper_cash += pos.qty * price * (1 - self.fee)
        else:
            base = symbol.split("/")[0]
            free = float(self.ex.fetch_balance()["free"].get(base, 0))
            o = self.ex.create_market_sell_order(symbol, self._amount(symbol, min(pos.qty, free)))
            price = float(o.get("average") or price)
        pnl = (price - pos.entry) * pos.qty - self.fee * pos.qty * (price + pos.entry)
        log.info("CLOSE %s @ %.4f (%s) pnl=%.2f", symbol, price, reason, pnl)
        return pnl
