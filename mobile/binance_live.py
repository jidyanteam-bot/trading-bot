"""Real Binance Spot trading with the user's own API key (official REST API).

Safety rules enforced here, not only in the UI:
* a key that can withdraw funds is refused (checked through /sapi/v1/account/apiRestrictions);
* every order needs an explicit call from a user confirmation; nothing here trades by itself;
* an order above the user's per-order limit is refused;
* a BUY is followed by an OCO sell (take profit above, stop loss below) so the position is protected.
Testnet (testnet.binance.vision) uses free test funds and is the default.
"""
from __future__ import annotations

import hashlib
import http.client
import hmac
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

import engine

LIVE = "https://api.binance.com"
TESTNET = "https://testnet.binance.vision"


class BinanceError(Exception):
    def __init__(self, code, msg, status=0):
        super().__init__(f"{msg} ({code})")
        self.code, self.msg, self.status = code, msg, status


def _dec(x) -> Decimal:
    return Decimal(str(x))


def floor_step(qty, step) -> Decimal:
    step = _dec(step)
    if step == 0:
        return _dec(qty)
    return (_dec(qty) / step).to_integral_value(rounding=ROUND_DOWN) * step


def round_tick(price, tick) -> Decimal:
    tick = _dec(tick)
    if tick == 0:
        return _dec(price)
    return (_dec(price) / tick).to_integral_value(rounding=ROUND_HALF_UP) * tick


def fmt_dec(d: Decimal) -> str:
    s = format(d.normalize(), "f")
    return s if s not in ("-0",) else "0"


class Client:
    def __init__(self, key: str, secret: str, testnet: bool = True, base: str | None = None, timeout: int = 10):
        clean = lambda v: "".join(str(v or "").split())        # pasted keys often carry spaces / line breaks
        self.key, self.secret, self.testnet = clean(key), clean(secret), testnet
        self.base = base or (TESTNET if testnet else LIVE)
        self.timeout = timeout
        self.offset_ms = 0
        self._info: dict = {}

    # ------------------------------------------------------------------ transport
    def _sign(self, query: str) -> str:
        return hmac.new(self.secret.encode(), query.encode(), hashlib.sha256).hexdigest()

    def _req(self, method: str, path: str, params: dict | None = None, signed: bool = False, _retry=True):
        if signed and not (self.key and self.secret):
            raise BinanceError(-2, "Enter both the API key and the secret key")
        if not (self.key.isascii() and self.secret.isascii()):
            raise BinanceError(-2014, "API key format is invalid")
        params = {k: v for k, v in (params or {}).items() if v is not None}
        if signed:
            params["recvWindow"] = 5000
            params["timestamp"] = int(time.time() * 1000 + self.offset_ms)
        query = urllib.parse.urlencode(params)
        if signed:
            query += "&signature=" + self._sign(query)
        url = f"{self.base}{path}" + (f"?{query}" if query else "")
        req = urllib.request.Request(url, method=method, headers={"X-MBX-APIKEY": self.key, "User-Agent": "TradeFalcons"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=engine._CTX) as r:
                return json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            try:
                body = json.loads(e.read().decode() or "{}")
            except ValueError:
                body = {}
            code, msg = body.get("code", e.code), body.get("msg", str(e))
            if e.code == 451:
                raise BinanceError(451, "Binance is not available from this location", 451)
            if code == -1021 and _retry:                       # clock drift: resync once
                self.sync_time()
                return self._req(method, path, params={k: v for k, v in params.items()
                                                      if k not in ("timestamp", "recvWindow")},
                                 signed=signed, _retry=False)
            raise BinanceError(code, msg, e.code)
        except urllib.error.URLError as e:
            raise BinanceError(-1, f"Network error: {e.reason}")
        except ValueError:                                      # not JSON (captive portal, proxy page…)
            raise BinanceError(-1, "Network error: unexpected answer, check your internet connection")
        except (OSError, http.client.HTTPException) as e:       # timeout, reset, TLS…
            raise BinanceError(-1, f"Network error: {type(e).__name__}")

    def sync_time(self) -> None:
        t0 = time.time() * 1000
        srv = self._req("GET", "/api/v3/time")["serverTime"]
        self.offset_ms = srv - (t0 + time.time() * 1000) / 2

    # ------------------------------------------------------------------ account
    def account(self) -> dict:
        a = self._req("GET", "/api/v3/account", {"omitZeroBalances": "true"}, signed=True)
        bal = [{"asset": b["asset"], "free": float(b["free"]), "locked": float(b["locked"])}
               for b in a.get("balances", []) if float(b["free"]) + float(b["locked"]) > 0]
        bal.sort(key=lambda b: (b["asset"] != "USDT", b["asset"]))
        return {"can_trade": bool(a.get("canTrade")), "balances": bal}

    def permissions(self) -> dict:
        """{'can_trade', 'withdrawals', 'checked'} — withdrawals must be False to continue."""
        acc = self.account()
        out = {"can_trade": acc["can_trade"], "withdrawals": False, "checked": False, "balances": acc["balances"]}
        if not self.testnet:                                     # testnet has no /sapi endpoints
            r = self._req("GET", "/sapi/v1/account/apiRestrictions", signed=True)
            out["withdrawals"] = bool(r.get("enableWithdrawals"))
            out["can_trade"] = out["can_trade"] and bool(r.get("enableSpotAndMarginTrading"))
            out["checked"] = True
        return out

    def connect(self) -> dict:
        """Verify the key: time sync, signature, permissions. Raises BinanceError with a clear message."""
        if not self.key or not self.secret:
            raise BinanceError(-2, "Enter both the API key and the secret key")
        self.sync_time()
        p = self.permissions()
        if p["withdrawals"]:
            raise BinanceError(-3, "This key can WITHDRAW funds. Create a key with withdrawals disabled")
        if not p["can_trade"]:
            raise BinanceError(-4, "Spot trading is not enabled for this key")
        return p

    # ------------------------------------------------------------------ market rules
    def rules(self, symbol: str) -> dict:
        s = engine.binance_symbol(symbol)
        if s not in self._info:
            info = self._req("GET", "/api/v3/exchangeInfo", {"symbol": s})["symbols"][0]
            f = {x["filterType"]: x for x in info["filters"]}
            lot = f.get("LOT_SIZE", {})
            mlot = f.get("MARKET_LOT_SIZE", {})
            notional = f.get("NOTIONAL") or f.get("MIN_NOTIONAL") or {}
            self._info[s] = {
                "symbol": s, "base": info["baseAsset"], "quote": info["quoteAsset"],
                "status": info.get("status"), "oco": info.get("ocoAllowed", True),
                "tick": f.get("PRICE_FILTER", {}).get("tickSize", "0"),
                "step": lot.get("stepSize", "0"), "min_qty": lot.get("minQty", "0"),
                "mstep": mlot.get("stepSize") if float(mlot.get("stepSize", 0) or 0) > 0 else lot.get("stepSize", "0"),
                "min_notional": float(notional.get("minNotional", 0) or 0),
            }
        return self._info[s]

    def price(self, symbol: str) -> float:
        return float(self._req("GET", "/api/v3/ticker/price", {"symbol": engine.binance_symbol(symbol)})["price"])

    def free(self, asset: str) -> float:
        for b in self.account()["balances"]:
            if b["asset"] == asset:
                return b["free"]
        return 0.0

    # ------------------------------------------------------------------ orders
    def buy_protected(self, symbol: str, usdt: float, stop: float, target: float, max_order: float) -> dict:
        """Market BUY for `usdt`, then an OCO sell: limit at `target`, stop-limit at `stop`."""
        r = self.rules(symbol)
        if r["status"] != "TRADING":
            raise BinanceError(-5, f"{r['symbol']} is not trading now")
        if usdt > max_order + 1e-9:
            raise BinanceError(-6, f"Amount {usdt:g} is above your limit of {max_order:g} per order")
        if usdt < r["min_notional"]:
            raise BinanceError(-7, f"Binance minimum for {r['symbol']} is {r['min_notional']:g} {r['quote']}")
        if self.free(r["quote"]) < usdt:
            raise BinanceError(-8, f"Not enough {r['quote']} for this order")
        px = self.price(symbol)
        if not (stop < px < target):
            raise BinanceError(-9, "Stop and target no longer fit the current price; wait for a fresh signal")
        o = self._req("POST", "/api/v3/order", {"symbol": r["symbol"], "side": "BUY", "type": "MARKET",
                                                "quoteOrderQty": fmt_dec(round_tick(usdt, "0.01")),
                                                "newOrderRespType": "FULL"}, signed=True)
        qty = _dec(o.get("executedQty", "0"))
        for fill in o.get("fills", []):                    # fee paid in the coin itself
            if fill.get("commissionAsset") == r["base"]:
                qty -= _dec(fill.get("commission", "0"))
        net = float(qty)
        qty = floor_step(min(float(qty), self.free(r["base"])), r["step"])
        spent = float(o.get("cummulativeQuoteQty", 0) or 0)
        avg = spent / float(o["executedQty"]) if float(o.get("executedQty", 0) or 0) else px
        res = {"order_id": o.get("orderId"), "qty": float(qty), "avg": avg, "spent": spent, "protected": False,
               "list_id": None, "net": net}
        if not r["oco"] or qty < _dec(r["min_qty"]) or float(qty) * stop < r["min_notional"]:
            res["warning"] = "Bought, but the amount is too small for an automatic stop loss / take profit"
            return res
        try:
            stop_p = round_tick(stop, r["tick"])
            oco = self._req("POST", "/api/v3/orderList/oco", {
                "symbol": r["symbol"], "side": "SELL", "quantity": fmt_dec(qty),
                "aboveType": "LIMIT_MAKER", "abovePrice": fmt_dec(round_tick(target, r["tick"])),
                "belowType": "STOP_LOSS_LIMIT", "belowStopPrice": fmt_dec(stop_p),
                "belowPrice": fmt_dec(round_tick(stop * 0.997, r["tick"])), "belowTimeInForce": "GTC",
            }, signed=True)
            res["protected"], res["list_id"] = True, oco.get("orderListId")
        except BinanceError as e:
            res["warning"] = f"Bought, but the stop loss / take profit was not placed: {e.msg}"
        return res

    def sell_all(self, symbol: str) -> dict:
        """Cancel this coin's open orders (they lock the balance), then market SELL everything free."""
        r = self.rules(symbol)
        if self.open_orders(symbol):
            self.cancel_all(symbol)
        qty = floor_step(self.free(r["base"]), r["mstep"])
        if qty <= 0 or float(qty) * self.price(symbol) < r["min_notional"]:
            raise BinanceError(-10, f"No {r['base']} balance large enough to sell")
        o = self._req("POST", "/api/v3/order", {"symbol": r["symbol"], "side": "SELL", "type": "MARKET",
                                                "quantity": fmt_dec(qty), "newOrderRespType": "FULL"}, signed=True)
        return {"order_id": o.get("orderId"), "qty": float(o.get("executedQty", qty)),
                "received": float(o.get("cummulativeQuoteQty", 0) or 0)}

    def sell_qty(self, symbol: str, qty: float, list_id=None) -> dict:
        """Market SELL `qty` (the robot's own position); cancels its protective OCO first."""
        r = self.rules(symbol)
        if list_id is not None:
            try:
                self.cancel_list(symbol, list_id)
            except BinanceError as e:
                if e.code not in (-2011,):            # already filled / cancelled
                    raise
        q = floor_step(min(qty, self.free(r["base"])), r["mstep"])
        if q <= 0:
            raise BinanceError(-10, f"No {r['base']} balance large enough to sell")
        o = self._req("POST", "/api/v3/order", {"symbol": r["symbol"], "side": "SELL", "type": "MARKET",
                                                "quantity": fmt_dec(q), "newOrderRespType": "FULL"}, signed=True)
        return {"order_id": o.get("orderId"), "qty": float(o.get("executedQty", q)),
                "received": float(o.get("cummulativeQuoteQty", 0) or 0)}

    def cancel_list(self, symbol: str, list_id) -> dict:
        return self._req("DELETE", "/api/v3/orderList", {"symbol": engine.binance_symbol(symbol),
                                                         "orderListId": list_id}, signed=True)

    def list_status(self, list_id) -> str:
        """'EXECUTING' while the stop / target wait, 'ALL_DONE' once one filled (or cancelled)."""
        return self._req("GET", "/api/v3/orderList", {"orderListId": list_id}, signed=True).get("listOrderStatus", "")

    def sold_since(self, symbol: str, since_ms: int) -> float:
        """USDT received from SELL fills of this symbol since a time (minus fees paid in USDT)."""
        rows = self._req("GET", "/api/v3/myTrades", {"symbol": engine.binance_symbol(symbol),
                                                     "startTime": int(since_ms)}, signed=True)
        got = 0.0
        for t in rows:
            if not t.get("isBuyer"):
                got += float(t["quoteQty"]) - (float(t["commission"]) if t.get("commissionAsset") == "USDT" else 0.0)
        return got

    def open_orders(self, symbol: str | None = None) -> list:
        p = {"symbol": engine.binance_symbol(symbol)} if symbol else {}
        return self._req("GET", "/api/v3/openOrders", p, signed=True)

    def cancel_all(self, symbol: str) -> list:
        return self._req("DELETE", "/api/v3/openOrders", {"symbol": engine.binance_symbol(symbol)}, signed=True)


def explain(e: Exception) -> str:
    """Short user-facing reason for a failure."""
    if isinstance(e, BinanceError):
        known = {-2014: "API key format is invalid", -2015: "Invalid API key, IP or permissions for this action",
                 -1022: "Signature rejected: check the secret key", -2010: "Order rejected by Binance",
                 -1013: "Order size does not meet Binance rules", 451: "Binance is not available from this location"}
        return known.get(e.code, e.msg)
    return str(e)[:160]
