"""Minimal local stand-in for the Binance Spot REST API (signatures, filters, orders, OCO)."""
import hashlib
import hmac
import json
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeBinance:
    def __init__(self, key="k" * 64, secret="s" * 64, withdrawals=False, trading=True, price=50000.0, usdt=100.0):
        self.key, self.secret, self.withdrawals, self.trading = key, secret, withdrawals, trading
        self.price, self.bal = price, {"USDT": [usdt, 0.0], "BTC": [0.0, 0.0]}
        self.orders, self.lists, self.next_id, self.calls = [], [], 1, []
        self.trades, self.list_status = [], {}
        self.delay = 0.0
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _go(self):
                u = urllib.parse.urlsplit(self.path)
                code, body = fake.handle(self.command, u.path, u.query, self.headers.get("X-MBX-APIKEY"))
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            do_GET = do_POST = do_DELETE = _go

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def stop(self):
        self.srv.shutdown()

    def handle(self, method, path, query, key):
        q = dict(urllib.parse.parse_qsl(query))
        self.calls.append((method, path, q))
        if self.delay:
            time.sleep(self.delay)                # simulated network latency
        if path == "/api/v3/ping":
            return 200, {}
        if path == "/api/v3/time":
            return 200, {"serverTime": int(time.time() * 1000)}
        if path == "/api/v3/exchangeInfo":
            return 200, {"symbols": [{"symbol": "BTCUSDT", "status": "TRADING", "baseAsset": "BTC", "quoteAsset": "USDT",
                                      "ocoAllowed": True, "filters": [
                                          {"filterType": "PRICE_FILTER", "tickSize": "0.01000000"},
                                          {"filterType": "LOT_SIZE", "minQty": "0.00001000", "stepSize": "0.00001000"},
                                          {"filterType": "NOTIONAL", "minNotional": "5.00000000"}]}]}
        if path == "/api/v3/ticker/price":
            return 200, {"symbol": "BTCUSDT", "price": f"{self.price:.2f}"}
        # ---- signed endpoints
        if key != self.key:
            return 401, {"code": -2015, "msg": "Invalid API-key, IP, or permissions for action."}
        sig = q.pop("signature", "")
        raw = query.rsplit("&signature=", 1)[0]
        if not hmac.compare_digest(sig, hmac.new(self.secret.encode(), raw.encode(), hashlib.sha256).hexdigest()):
            return 400, {"code": -1022, "msg": "Signature for this request is not valid."}
        if abs(int(q["timestamp"]) - time.time() * 1000) > 5000:
            return 400, {"code": -1021, "msg": "Timestamp outside recvWindow."}
        if path == "/sapi/v1/account/apiRestrictions":
            return 200, {"enableWithdrawals": self.withdrawals, "enableSpotAndMarginTrading": self.trading, "enableReading": True}
        if path == "/api/v3/account":
            return 200, {"canTrade": True, "balances": [{"asset": a, "free": f"{v[0]:.8f}", "locked": f"{v[1]:.8f}"}
                                                        for a, v in self.bal.items()]}
        if path == "/api/v3/order" and method == "POST":
            if q["side"] == "BUY":
                usdt = float(q["quoteOrderQty"])
                if usdt > self.bal["USDT"][0]:
                    return 400, {"code": -2010, "msg": "Account has insufficient balance for requested action."}
                qty = round(usdt / self.price, 5)
                fee = round(qty * 0.001, 8)
                self.bal["USDT"][0] -= qty * self.price
                self.bal["BTC"][0] += qty - fee
                return 200, self._order("BUY", qty, qty * self.price, fills=[{"commission": f"{fee:.8f}", "commissionAsset": "BTC"}])
            qty = float(q["quantity"])
            if qty > self.bal["BTC"][0] + 1e-12:
                return 400, {"code": -2010, "msg": "Account has insufficient balance for requested action."}
            self.bal["BTC"][0] -= qty
            self.bal["USDT"][0] += qty * self.price
            self.trades.append({"isBuyer": False, "quoteQty": f"{qty * self.price:.8f}", "commission": "0", "commissionAsset": "USDT",
                                "time": int(time.time() * 1000)})
            return 200, self._order("SELL", qty, qty * self.price)
        if path == "/api/v3/orderList/oco":
            qty = float(q["quantity"])
            if not float(q["belowStopPrice"]) < self.price < float(q["abovePrice"]):
                return 400, {"code": -1013, "msg": "The relationship of the prices for the orders is not correct."}
            if qty > self.bal["BTC"][0] + 1e-12:
                return 400, {"code": -2010, "msg": "Account has insufficient balance for requested action."}
            self.bal["BTC"] = [self.bal["BTC"][0] - qty, self.bal["BTC"][1] + qty]
            self.lists.append(q)
            lid = len(self.lists)
            self.list_status[lid] = "EXECUTING"
            for t in ("LIMIT_MAKER", "STOP_LOSS_LIMIT"):
                self.orders.append({"symbol": "BTCUSDT", "orderId": self._id(), "type": t, "side": "SELL",
                                    "origQty": q["quantity"], "orderListId": lid})
            return 200, {"orderListId": lid}
        if path == "/api/v3/orderList" and method == "GET":
            return 200, {"orderListId": int(q["orderListId"]), "listOrderStatus": self.list_status.get(int(q["orderListId"]), "ALL_DONE")}
        if path == "/api/v3/orderList" and method == "DELETE":
            lid = int(q["orderListId"])
            if self.list_status.get(lid) != "EXECUTING":
                return 400, {"code": -2011, "msg": "Unknown order sent."}
            self._release(lid)
            return 200, {"orderListId": lid, "listOrderStatus": "ALL_DONE"}
        if path == "/api/v3/myTrades":
            return 200, [t for t in self.trades if t["time"] >= int(q.get("startTime", 0))]
        if path == "/api/v3/openOrders" and method == "GET":
            return 200, list(self.orders)
        if path == "/api/v3/openOrders" and method == "DELETE":
            out, self.orders = self.orders, []
            self.bal["BTC"] = [self.bal["BTC"][0] + self.bal["BTC"][1], 0.0]
            for lid in self.list_status:
                self.list_status[lid] = "ALL_DONE"
            return 200, out
        return 404, {"code": -1, "msg": "unknown"}

    def _release(self, lid):
        qty = float(self.lists[lid - 1]["quantity"])
        self.orders = [o for o in self.orders if o.get("orderListId") != lid]
        self.bal["BTC"] = [self.bal["BTC"][0] + qty, self.bal["BTC"][1] - qty]
        self.list_status[lid] = "ALL_DONE"

    def move_price(self, price):
        """Market moves: fill any OCO whose target or stop is crossed."""
        self.price = price
        for lid, st in list(self.list_status.items()):
            if st != "EXECUTING":
                continue
            q = self.lists[lid - 1]
            px = float(q["abovePrice"]) if price >= float(q["abovePrice"]) else \
                float(q["belowPrice"]) if price <= float(q["belowStopPrice"]) else None
            if px is None:
                continue
            qty = float(q["quantity"])
            self.orders = [o for o in self.orders if o.get("orderListId") != lid]
            self.bal["BTC"][1] -= qty
            self.bal["USDT"][0] += qty * px
            self.trades.append({"isBuyer": False, "quoteQty": f"{qty * px:.8f}", "commission": "0", "commissionAsset": "USDT",
                                "time": int(time.time() * 1000)})
            self.list_status[lid] = "ALL_DONE"

    def _id(self):
        self.next_id += 1
        return self.next_id

    def _order(self, side, qty, quote, fills=()):
        return {"orderId": self._id(), "side": side, "executedQty": f"{qty:.8f}",
                "cummulativeQuoteQty": f"{quote:.8f}", "fills": list(fills)}
