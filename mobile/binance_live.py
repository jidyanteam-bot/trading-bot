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
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

import engine

_LOCAL = threading.local()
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
        target = path + (f"?{query}" if query else "")
        headers = {"X-MBX-APIKEY": self.key, "User-Agent": "TradeFalcons", "Connection": "keep-alive"}
        try:
            status, raw = self._send(method, target, headers)
        except (OSError, http.client.HTTPException) as e:       # timeout, reset, TLS, no internet…
            reason = getattr(e, "reason", None) or type(e).__name__
            if method == "POST":                                 # it may have reached Binance: never retry blindly
                raise BinanceError(-1, "Network error during the order: it may have been placed. "
                                       "Tap Refresh and check your balances before trying again")
            raise BinanceError(-1, f"Network error: {reason}")
        try:
            body = json.loads(raw.decode() or "{}")
        except ValueError:                                      # not JSON (captive portal, proxy page…)
            if status >= 400 and status != 451:
                raise BinanceError(status, f"HTTP {status}", status)
            body = None
        if status == 451:
            raise BinanceError(451, "Binance is not available from this location", 451)
        if body is None:
            raise BinanceError(-1, "Network error: unexpected answer, check your internet connection")
        if status >= 400:
            code = body.get("code", status) if isinstance(body, dict) else status
            msg = body.get("msg", f"HTTP {status}") if isinstance(body, dict) else f"HTTP {status}"
            if code == -1021 and _retry:                       # phone clock off: resync once
                self.sync_time()
                return self._req(method, path, params={k: v for k, v in params.items()
                                                      if k not in ("timestamp", "recvWindow", "signature")},
                                 signed=signed, _retry=False)
            raise BinanceError(code, msg, status)
        return body

    def _conn(self, fresh=False):
        """One kept-alive connection per thread and host: no new TLS handshake for every request."""
        u = urllib.parse.urlsplit(self.base)
        pool = _LOCAL.__dict__.setdefault("pool", {})
        key = (u.scheme, u.netloc, self.timeout)
        c = pool.get(key)
        if c is None or fresh:
            if c is not None:
                c.close()
            if u.scheme == "https":
                engine._CTX = engine._CTX or engine._ssl_context()
                c = http.client.HTTPSConnection(u.netloc, timeout=self.timeout, context=engine._CTX)
            else:
                c = http.client.HTTPConnection(u.netloc, timeout=self.timeout)
            pool[key] = c
        return c

    def _send(self, method, target, headers):
        prefix = urllib.parse.urlsplit(self.base).path.rstrip("/")
        # an order is never sent twice: POST always gets a fresh connection and no silent retry
        attempts = (True,) if method == "POST" else (False, True)
        for i, fresh in enumerate(attempts):
            c = self._conn(fresh=fresh)
            try:
                c.request(method, prefix + target, headers=headers)
                r = c.getresponse()
                return r.status, r.read()
            except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError, http.client.CannotSendRequest):
                c.close()
                if i == len(attempts) - 1:                       # a stale kept-alive socket: retry once on a new one
                    raise
            except Exception:
                c.close()
                raise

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
        """Verify the key (signature, permissions) and load balances + open orders, all requests at once."""
        if not self.key or not self.secret:
            raise BinanceError(-2, "Enter both the API key and the secret key")
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=3) as ex:
            acc = ex.submit(self.account)
            rest = None if self.testnet else ex.submit(self._req, "GET", "/sapi/v1/account/apiRestrictions", None, True)
            orders = ex.submit(self.open_orders)
            a = acc.result()                       # an invalid key fails here first, with its own message
            r = rest.result() if rest else {}
            o = orders.result()
        p = {"can_trade": a["can_trade"], "withdrawals": bool(r.get("enableWithdrawals")), "checked": rest is not None,
             "balances": a["balances"], "orders": o}
        if rest is not None:
            p["can_trade"] = p["can_trade"] and bool(r.get("enableSpotAndMarginTrading"))
        if p["withdrawals"]:
            raise BinanceError(-3, "This key can WITHDRAW funds. Create a key with withdrawals disabled")
        if not p["can_trade"]:
            raise BinanceError(-4, "Spot trading is not enabled for this key")
        return p

    def snapshot(self) -> dict:
        """Balances and open orders in one round trip (two requests in parallel)."""
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as ex:
            acc, orders = ex.submit(self.account), ex.submit(self.open_orders)
            return {"balances": acc.result()["balances"], "orders": orders.result()}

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


def diagnose(key: str, secret: str, timeout: int = 8) -> list:
    """Step-by-step connection report: [(step, ok, detail)], every check run at once."""
    from concurrent.futures import ThreadPoolExecutor
    k, s = "".join(str(key or "").split()), "".join(str(secret or "").split())

    def ping(base):
        c = Client("", "", base=base, timeout=timeout)
        t0 = time.time()
        srv = c._req("GET", "/api/v3/time")["serverTime"]
        rtt = time.time() - t0
        return rtt, srv / 1000 - (t0 + rtt / 2)

    def key_on(testnet):
        c = Client(k, s, testnet=testnet, timeout=timeout)
        return c.connect()

    def fmt_err(e):
        return explain(e) if isinstance(e, BinanceError) else str(e)[:120]

    jobs = {"internet": lambda: Client("", "", base="https://data-api.binance.vision", timeout=timeout)._req("GET", "/api/v3/ping"),
            "live": lambda: ping(LIVE), "testnet": lambda: ping(TESTNET)}
    fmt_ok = len(k) == 64 and len(s) == 64 and k.isalnum() and s.isalnum() and k.isascii() and s.isascii()
    if fmt_ok:
        jobs["key_testnet"] = lambda: key_on(True)
        jobs["key_live"] = lambda: key_on(False)
    with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        futs = {n: ex.submit(f) for n, f in jobs.items()}
        res = {}
        for n, f in futs.items():
            try:
                res[n] = (True, f.result())
            except Exception as e:  # noqa: BLE001
                res[n] = (False, e)
    out = [("Internet", res["internet"][0], "" if res["internet"][0] else fmt_err(res["internet"][1]))]
    for name, label in (("live", "Binance (real)"), ("testnet", "Binance Testnet")):
        okk, v = res[name]
        if okk:
            rtt, drift = v
            out.append((label, True, f"{rtt * 1000:.0f} ms"))
            if name == "live":
                out.append(("Phone clock", abs(drift) < 1.0 or True,
                            f"{drift:+.1f} s" + ("" if abs(drift) < 1.0 else " (corrected automatically)")))
        else:
            out.append((label, False, fmt_err(v)))
    if not k and not s:
        out.append(("Key format", False, "No keys entered"))
    else:
        out.append(("Key format", fmt_ok, "64 + 64 letters and digits" if fmt_ok else
                    f"API key {len(k)} and secret {len(s)} characters; both must be 64 letters and digits"))
    if fmt_ok:
        for name, label in (("key_testnet", "Key on Testnet"), ("key_live", "Key on real Binance")):
            okk, v = res[name]
            out.append((label, okk, ("trading enabled" + (", withdrawals disabled" if v.get("checked") else ""))
                        if okk else fmt_err(v)))
    return out
