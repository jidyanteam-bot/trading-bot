"""Signal engine for the Android app — pure Python (no numpy / pandas / ccxt),
so it packages cleanly with python-for-android.

It reproduces bot/indicators.py + bot/strategies.py formula-for-formula
(tests/test_mobile_engine.py checks the two give the same signals).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import ssl
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

NAN = float("nan")


def isnan(x) -> bool:
    return x != x


# ======================================================== presets (= config.yaml)
INDICATORS = {
    "standard": {"ema_fast": 9, "ema_slow": 21, "ema_trend": 200, "rsi_period": 14,
                 "atr_period": 14, "st_period": 10, "st_mult": 3.0},
    "scalp": {"ema_fast": 5, "ema_slow": 13, "ema_trend": 200, "rsi_period": 14,
              "atr_period": 14, "st_period": 7, "st_mult": 2.0},
}
WEIGHTS = {"ema_cross": 1.0, "macd": 1.0, "supertrend": 1.2, "ichimoku": 0.8,
           "volume_flow": 0.8, "rsi_reversion": 1.0, "bollinger": 1.0, "stochastic": 0.8}
STRATEGY = {"threshold": 0.35, "min_confidence": 60, "adx_trend": 22, "trend_filter": True}
RISK = {
    "standard": {"atr_sl_mult": 1.5, "rr_ratio": 2.0},
    "scalp": {"atr_sl_mult": 1.0, "rr_ratio": 1.5},
}
TIMEFRAMES = {  # (timeframe, higher timeframe, refresh seconds, pocket expiry candles)
    ("binance", "standard"): ("15m", "1h", 60, None),
    ("binance", "scalp"): ("1m", "15m", 10, None),
    ("pocket", "standard"): ("1m", "5m", 30, 3),
    ("pocket", "scalp"): ("1m", "5m", 10, 2),
}
TF_SECONDS = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400}


def preset(market: str, mode: str) -> dict:
    tf, htf, poll, expiry = TIMEFRAMES[(market, mode)]
    weights = dict(WEIGHTS)
    if mode == "scalp":
        weights["ichimoku"] = 0.0
    return {"tf": tf, "htf": htf, "poll": poll, "expiry_candles": expiry,
            "ind": INDICATORS[mode], "risk": RISK[mode],
            "strategy": {**STRATEGY, "weights": weights}}


# ======================================================== indicator math
def ema(src, n):
    k, out = 2 / (n + 1), [src[0]]
    for x in src[1:]:
        out.append(out[-1] + k * (x - out[-1]))
    return out


def rma(src, n):
    a, out = 1 / n, [src[0]]
    for x in src[1:]:
        out.append(out[-1] + a * (x - out[-1]))
    return out


def rolling(src, n, fn):
    out = [NAN] * len(src)
    for i in range(n - 1, len(src)):
        w = src[i - n + 1:i + 1]
        out[i] = NAN if any(isnan(x) for x in w) else fn(w)
    return out


def mean(w):
    return sum(w) / len(w)


def pstd(w):
    m = mean(w)
    return math.sqrt(sum((x - m) ** 2 for x in w) / len(w))


def compute(b: dict, cfg: dict) -> dict:
    """b = {'open','high','low','close','volume'} lists, oldest first."""
    o, h, l, c, v = b["open"], b["high"], b["low"], b["close"], b["volume"]
    n = len(c)
    out = {"close": c, "volume": v}
    out["ema_fast"] = ema(c, cfg.get("ema_fast", 9))
    out["ema_slow"] = ema(c, cfg.get("ema_slow", 21))
    out["ema_trend"] = ema(c, cfg.get("ema_trend", 200))

    # RSI (Wilder); first diff is undefined, like pandas
    d = [c[i] - c[i - 1] for i in range(1, n)]
    p = cfg.get("rsi_period", 14)
    up, dn = rma([max(x, 0) for x in d], p), rma([max(-x, 0) for x in d], p)
    rsi = [50.0]
    for u, w in zip(up, dn):
        rsi.append((100.0 if u > 0 else 50.0) if w == 0 else 100 - 100 / (1 + u / w))
    out["rsi"] = rsi

    line = [a - b_ for a, b_ in zip(ema(c, 12), ema(c, 26))]
    out["macd_hist"] = [a - b_ for a, b_ in zip(line, ema(line, 9))]

    mid, sd = rolling(c, 20, mean), rolling(c, 20, pstd)
    out["bb_upper"] = [m + 2 * s for m, s in zip(mid, sd)]
    out["bb_lower"] = [m - 2 * s for m, s in zip(mid, sd)]

    tr = [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, n)]
    ap = cfg.get("atr_period", 14)
    out["atr"] = rma(tr, ap)

    raw = [NAN] * n
    for i in range(13, n):
        hh, ll = max(h[i - 13:i + 1]), min(l[i - 13:i + 1])
        raw[i] = NAN if hh == ll else 100 * (c[i] - ll) / (hh - ll)
    k = rolling(raw, 3, mean)
    out["stoch_k"], out["stoch_d"] = k, rolling(k, 3, mean)

    pdm, mdm = [0.0], [0.0]
    for i in range(1, n):
        u, w = h[i] - h[i - 1], l[i - 1] - l[i]
        pdm.append(u if (u > w and u > 0) else 0.0)
        mdm.append(w if (w > u and w > 0) else 0.0)
    trs, pr, mr = rma(tr, ap), rma(pdm, ap), rma(mdm, ap)
    dx = []
    for t, a, b_ in zip(trs, pr, mr):
        pdi, mdi = (100 * a / t, 100 * b_ / t) if t else (0.0, 0.0)   # flat market
        dx.append(100 * abs(pdi - mdi) / (pdi + mdi) if (pdi + mdi) else 0.0)
    out["adx"] = rma(dx, ap)

    out["st_dir"] = supertrend_dir(h, l, c, cfg.get("st_period", 10), cfg.get("st_mult", 3.0))

    tp = [(a + b_ + x) / 3 for a, b_, x in zip(h, l, c)]
    pv, sv = rolling([a * b_ for a, b_ in zip(tp, v)], 50, sum), rolling(v, 50, sum)
    out["vwap"] = [a / b_ if b_ else NAN for a, b_ in zip(pv, sv)]

    def midline(w):
        r = [NAN] * n
        for i in range(w - 1, n):
            r[i] = (max(h[i - w + 1:i + 1]) + min(l[i - w + 1:i + 1])) / 2
        return r
    ten, kij, m52 = midline(9), midline(26), midline(52)
    out["ichi_tenkan"], out["ichi_kijun"] = ten, kij
    out["ichi_span_a"] = [NAN] * 26 + [(a + b_) / 2 for a, b_ in zip(ten[:-26], kij[:-26])]
    out["ichi_span_b"] = [NAN] * 26 + m52[:-26]

    obv = [0.0]
    for i in range(1, n):
        s = (c[i] > c[i - 1]) - (c[i] < c[i - 1])
        obv.append(obv[-1] + s * v[i])
    out["obv"], out["obv_ema"] = obv, ema(obv, 20)
    out["vol_ma"] = rolling(v, 20, mean)
    return out


def supertrend_dir(h, l, c, n, mult):
    tr = [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(c))]
    a = rma(tr, n)
    up = [(hi + lo) / 2 + mult * x for hi, lo, x in zip(h, l, a)]
    lo_ = [(hi + lo) / 2 - mult * x for hi, lo, x in zip(h, l, a)]
    fu, fl, d = up[:], lo_[:], [1.0] * len(c)
    for i in range(1, len(c)):
        fu[i] = up[i] if (up[i] < fu[i - 1] or c[i - 1] > fu[i - 1]) else fu[i - 1]
        fl[i] = lo_[i] if (lo_[i] > fl[i - 1] or c[i - 1] < fl[i - 1]) else fl[i - 1]
        if d[i - 1] == 1:
            d[i] = -1.0 if c[i] < fl[i] else 1.0
        else:
            d[i] = 1.0 if c[i] > fu[i] else -1.0
    return d


class Row:
    def __init__(self, ind: dict, i: int):
        for k, arr in ind.items():
            setattr(self, k, arr[i])


# ======================================================== strategies (same as bot/strategies.py)
def s_ema_cross(r, p):
    if p.ema_fast <= p.ema_slow and r.ema_fast > r.ema_slow:
        return 1.0, "EMA golden cross"
    if p.ema_fast >= p.ema_slow and r.ema_fast < r.ema_slow:
        return -1.0, "EMA death cross"
    return (0.4, "EMA fast>slow") if r.ema_fast > r.ema_slow else (-0.4, "EMA fast<slow")


def s_macd(r, p):
    if p.macd_hist <= 0 < r.macd_hist:
        return 1.0, "MACD bullish cross"
    if p.macd_hist >= 0 > r.macd_hist:
        return -1.0, "MACD bearish cross"
    rising = r.macd_hist > p.macd_hist
    if r.macd_hist > 0:
        return (0.5 if rising else 0.1), "MACD positive"
    return (-0.5 if not rising else -0.1), "MACD negative"


def s_supertrend(r, p):
    if p.st_dir != r.st_dir:
        return float(r.st_dir), "Supertrend flip " + ("up" if r.st_dir > 0 else "down")
    return 0.5 * float(r.st_dir), "Supertrend " + ("up" if r.st_dir > 0 else "down")


def s_rsi_reversion(r, p):
    if p.rsi < 30 <= r.rsi:
        return 1.0, f"RSI leaves oversold ({r.rsi:.0f})"
    if p.rsi > 70 >= r.rsi:
        return -1.0, f"RSI leaves overbought ({r.rsi:.0f})"
    if r.rsi < 25:
        return 0.6, f"RSI oversold ({r.rsi:.0f})"
    if r.rsi > 75:
        return -0.6, f"RSI overbought ({r.rsi:.0f})"
    return 0.0, ""


def s_bollinger(r, p):
    if p.close < p.bb_lower and r.close > r.bb_lower:
        return 1.0, "Bounce off lower Bollinger"
    if p.close > p.bb_upper and r.close < r.bb_upper:
        return -1.0, "Rejection at upper Bollinger"
    return 0.0, ""


def s_stochastic(r, p):
    if p.stoch_k <= p.stoch_d and r.stoch_k > r.stoch_d and r.stoch_k < 25:
        return 1.0, "Stochastic bullish cross (oversold)"
    if p.stoch_k >= p.stoch_d and r.stoch_k < r.stoch_d and r.stoch_k > 75:
        return -1.0, "Stochastic bearish cross (overbought)"
    return 0.0, ""


def s_ichimoku(r, p):
    if isnan(r.ichi_span_a) or isnan(r.ichi_span_b):
        return 0.0, ""
    top, bot = max(r.ichi_span_a, r.ichi_span_b), min(r.ichi_span_a, r.ichi_span_b)
    if r.close > top and r.ichi_tenkan > r.ichi_kijun:
        return 0.7, "Above Ichimoku cloud"
    if r.close < bot and r.ichi_tenkan < r.ichi_kijun:
        return -0.7, "Below Ichimoku cloud"
    return 0.0, ""


def s_volume_flow(r, p):
    vol_spike = r.volume > 1.5 * r.vol_ma if (r.vol_ma and not isnan(r.vol_ma)) else False
    if r.close > r.vwap and r.obv > r.obv_ema:
        return (0.8 if vol_spike else 0.4), "Price>VWAP & OBV rising"
    if r.close < r.vwap and r.obv < r.obv_ema:
        return (-0.8 if vol_spike else -0.4), "Price<VWAP & OBV falling"
    return 0.0, ""


TREND = {"ema_cross": s_ema_cross, "macd": s_macd, "supertrend": s_supertrend,
         "ichimoku": s_ichimoku, "volume_flow": s_volume_flow}
RANGE = {"rsi_reversion": s_rsi_reversion, "bollinger": s_bollinger, "stochastic": s_stochastic}
ALL = {**TREND, **RANGE}


def sign(x):
    return (x > 0) - (x < 0)


def evaluate(ind: dict, cfg: dict, i: int = -1, htf_bias: int = 0) -> dict:
    n = len(ind["close"])
    i = i % n
    r, p = Row(ind, i), Row(ind, i - 1)
    thr = cfg.get("threshold", 0.35)
    regime = "trend" if r.adx >= cfg.get("adx_trend", 22) else "range"
    votes, reasons, total, wsum = {}, [], 0.0, 0.0
    for name, fn in ALL.items():
        w = cfg.get("weights", {}).get(name, 1.0)
        if w == 0:
            continue          # disabled strategy: no vote, no reason
        if (regime == "trend" and name in TREND) or (regime == "range" and name in RANGE):
            w *= 1.5
        score, why = fn(r, p)
        votes[name] = score
        if score and why:
            reasons.append(why)
        total += w * score
        wsum += w
    score = total / wsum if wsum else 0.0
    nz = [x for x in votes.values() if x]
    agree = sum(1 for x in nz if sign(x) == sign(score)) / len(nz) if nz else 0
    conf = round(100 * (0.5 * min(abs(score) / thr, 1) + 0.5 * agree), 1)
    side = "BUY" if score >= thr else "SELL" if score <= -thr else "HOLD"
    if side != "HOLD" and cfg.get("trend_filter", True) and not isnan(r.ema_trend) and regime == "trend":
        if (side == "BUY" and r.close < r.ema_trend) or (side == "SELL" and r.close > r.ema_trend):
            side, reasons = "HOLD", reasons + ["Blocked: against EMA200 trend"]
    if side != "HOLD" and htf_bias and sign(htf_bias) != (1 if side == "BUY" else -1):
        side, reasons = "HOLD", reasons + ["Blocked: higher timeframe disagrees"]
    if side != "HOLD" and conf < cfg.get("min_confidence", 60):
        side, reasons = "HOLD", reasons + [f"Blocked: confidence {conf}%"]
    return {"side": side, "score": round(score, 3), "confidence": conf, "price": r.close,
            "atr": r.atr, "regime": regime, "reasons": reasons, "votes": votes}


def htf_bias(ind: dict) -> int:
    i = len(ind["close"]) - 1
    f, s, d = ind["ema_fast"][i], ind["ema_slow"][i], ind["st_dir"][i]
    return 1 if (f > s and d > 0) else -1 if (f < s and d < 0) else 0


# ======================================================== scalping rules
def in_session(start_utc: int, end_utc: int, now: dt.datetime | None = None) -> bool:
    h = (now or dt.datetime.now(dt.timezone.utc)).hour
    return start_utc <= h < end_utc if start_utc <= end_utc else (h >= start_utc or h < end_utc)


# ======================================================== market data
UA = "Mozilla/5.0 (Linux; Android) TradingSignals/1.0"


def _ssl_context():
    cafile = os.environ.get("SSL_CERT_FILE")
    if not cafile:
        try:
            import certifi
            cafile = certifi.where()
        except ImportError:
            cafile = None
    return ssl.create_default_context(cafile=cafile)


_CTX = None


def http_json(url: str, timeout: int = 15):
    global _CTX
    _CTX = _CTX or _ssl_context()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as resp:
        return json.loads(resp.read().decode())


def is_yahoo(symbol: str) -> bool:
    """Forex/indices/stocks via Yahoo (EURUSD=X, ^GSPC, GC=F …); crypto via Binance."""
    s = symbol.upper()
    return "=" in s or s.startswith("^") or not (s.endswith("USDT") or s.endswith("BTC")
                                                 or s.endswith("FDUSD") or s.endswith("USDC") or "/" in s)


def binance_symbol(symbol: str) -> str:
    return symbol.replace("/", "").replace("-", "").upper()


def fetch_binance(symbol: str, tf: str, host: str, limit: int = 500) -> dict:
    q = urllib.parse.urlencode({"symbol": binance_symbol(symbol), "interval": tf, "limit": limit})
    rows = http_json(f"https://{host}/api/v3/klines?{q}")
    now_ms = time.time() * 1000
    rows = [r for r in rows if r[6] < now_ms]          # closed candles only
    return {"time": [r[0] / 1000 for r in rows],
            "open": [float(r[1]) for r in rows], "high": [float(r[2]) for r in rows],
            "low": [float(r[3]) for r in rows], "close": [float(r[4]) for r in rows],
            "volume": [float(r[5]) for r in rows]}


def fetch_binance_book(symbol: str, host: str) -> tuple[float, float]:
    q = urllib.parse.urlencode({"symbol": binance_symbol(symbol)})
    j = http_json(f"https://{host}/api/v3/ticker/bookTicker?{q}")
    return float(j["bidPrice"]), float(j["askPrice"])


YAHOO_RANGE = {"1m": "5d", "5m": "1mo", "15m": "1mo", "30m": "1mo", "1h": "3mo", "4h": "6mo"}
YAHOO_INTERVAL = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "60m", "4h": "60m"}


def fetch_yahoo(symbol: str, tf: str, limit: int = 500) -> dict:
    q = urllib.parse.urlencode({"interval": YAHOO_INTERVAL[tf], "range": YAHOO_RANGE[tf]})
    j = http_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?{q}")
    res = j["chart"]["result"][0]
    qd = res["indicators"]["quote"][0]
    out = {k: [] for k in ("time", "open", "high", "low", "close", "volume")}
    step = TF_SECONDS[tf]
    now = time.time()
    for i, t in enumerate(res.get("timestamp") or []):
        vals = [qd[k][i] for k in ("open", "high", "low", "close")]
        if None in vals or t + step > now:            # skip gaps and the forming candle
            continue
        out["time"].append(t)
        for k, x in zip(("open", "high", "low", "close"), vals):
            out[k].append(float(x))
        out["volume"].append(float(qd["volume"][i] or 0) or 1.0)   # FX has no real volume
    return {k: v[-limit:] for k, v in out.items()}


def _fetch_raw(symbol: str, tf: str, host: str, limit: int) -> dict:
    return fetch_yahoo(symbol, tf, limit) if is_yahoo(symbol) else fetch_binance(symbol, tf, host, limit)


# Closed candles only change when the next candle closes, so one download serves the
# signals screen, the chart and the robot until then (and concurrent callers share it).
_CACHE: dict = {}
_CACHE_LOCK = threading.Lock()
_KEY_LOCKS: dict = {}
FETCH_POOL = ThreadPoolExecutor(max_workers=8)


def fetch(symbol: str, tf: str, host: str, limit: int = 500) -> dict:
    key = (symbol, tf, host)
    with _CACHE_LOCK:
        lock = _KEY_LOCKS.setdefault(key, threading.Lock())
    with lock:
        now = time.time()
        hit = _CACHE.get(key)
        if hit and hit[0] > now and hit[1] >= limit:
            bars = hit[2]
        else:
            bars = _fetch_raw(symbol, tf, host, max(limit, hit[1] if hit else 0))
            step = TF_SECONDS[tf]
            boundary = (now // step + 1) * step                 # next candle close
            fresh = bars["time"] and bars["time"][-1] >= boundary - 2 * step
            expires = boundary + 1.5 if fresh else now + (15 if is_yahoo(symbol) else 4)
            _CACHE[key] = (expires, max(limit, hit[1] if hit else 0), bars)
    return {k: v[-limit:] for k, v in bars.items()}


def prefetch(symbol: str, tf: str, host: str, limit: int = 500):
    """Start a download in the background; .result() gives the bars."""
    return FETCH_POOL.submit(fetch, symbol, tf, host, limit)


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


# ======================================================== high-level analysis
def analyze(symbol: str, market: str, mode: str, settings: dict) -> dict:
    pr = preset(market, mode)
    host = settings.get("data_host") or "data-api.binance.vision"
    htf = prefetch(symbol, pr["htf"], host, 300) if pr["htf"] else None      # both downloads at once
    bars = fetch(symbol, pr["tf"], host)
    if len(bars["close"]) < 260:
        raise ValueError(f"only {len(bars['close'])} candles available")
    ind = compute(bars, pr["ind"])
    bias = htf_bias(compute(htf.result(), pr["ind"])) if htf else 0
    sig = evaluate(ind, pr["strategy"], -1, bias)
    sig.update(symbol=symbol, market=market, mode=mode, tf=pr["tf"], bar_time=bars["time"][-1])
    notes = []

    if mode == "scalp" and not in_session(int(settings.get("session_start", 7)), int(settings.get("session_end", 21))):
        notes.append("Outside scalping session")
        sig["blocked"] = True

    if market == "binance":
        d = pr["risk"]["atr_sl_mult"] * sig["atr"]
        rr = pr["risk"]["rr_ratio"]
        if sig["side"] == "SELL":
            sig["stop"], sig["target"] = sig["price"] + d, sig["price"] - rr * d
        else:
            sig["stop"], sig["target"] = sig["price"] - d, sig["price"] + rr * d
        if mode == "scalp" and sig["side"] != "HOLD" and not is_yahoo(symbol):
            fee = float(settings.get("fee_pct", 0.1)) / 100
            if abs(sig["target"] - sig["price"]) < 3 * 2 * fee * sig["price"]:
                notes.append("Target too small to cover fees")
                sig["blocked"] = True
            try:
                bid, ask = fetch_binance_book(symbol, host)
                if ask - bid > 0.15 * sig["atr"]:
                    notes.append("Spread too wide vs ATR")
                    sig["blocked"] = True
            except Exception:
                pass
    else:
        sig["expiry_min"] = pr["expiry_candles"] * TF_SECONDS[pr["tf"]] // 60
        sig["direction"] = {"BUY": "CALL", "SELL": "PUT"}.get(sig["side"], "WAIT")
        bal, risk = float(settings.get("balance", 100)), float(settings.get("risk_pct", 1)) / 100
        scale = 0.5 + min(max((sig["confidence"] - 60) / 40, 0), 1) * 0.5
        sig["stake"] = round(bal * risk * scale, 2)
    sig["notes"] = notes
    return sig


# ======================================================== Pocket signal tracking
class PocketTracker:
    """Grades each CALL/PUT after expiry so the real win rate is visible."""

    def __init__(self, open_=None, closed=None):
        self.open = open_ or []
        self.closed = closed or []

    @classmethod
    def from_dict(cls, d: dict) -> "PocketTracker":
        return cls(d.get("open", []), d.get("closed", []))

    def to_dict(self) -> dict:
        now = time.time()
        self.open = [s for s in self.open if now < s["due"] + 6 * 3600][-200:]   # never graded: dropped
        self.closed = self.closed[-500:]
        return {"open": self.open, "closed": self.closed}

    def has_open(self, asset: str) -> bool:
        return any(s["asset"] == asset for s in self.open)

    def emit(self, sig: dict, payout: float) -> dict:
        s = {"asset": sig["symbol"], "direction": sig["direction"], "entry": sig["price"],
             "stake": sig["stake"], "payout": payout, "created": time.time(),
             "due": time.time() + sig["expiry_min"] * 60, "result": None}
        self.open.append(s)
        return s

    def grade(self, asset: str, price: float, now: float | None = None) -> list:
        now, done = now or time.time(), []
        for s in [s for s in self.open if s["asset"] == asset and now >= s["due"]]:
            if price == s["entry"]:
                s["result"] = "DRAW"
            else:
                up = price > s["entry"]
                s["result"] = "WIN" if up == (s["direction"] == "CALL") else "LOSS"
            s["exit"] = price
            self.open.remove(s)
            self.closed.append(s)
            done.append(s)
        return done

    def stats(self, payout: float) -> dict:
        g = [s for s in self.closed if s["result"] in ("WIN", "LOSS")]
        wins = sum(s["result"] == "WIN" for s in g)
        pnl = sum(s["stake"] * s.get("payout", payout) if s["result"] == "WIN" else -s["stake"] for s in g)
        return {"signals": len(g), "wins": wins,
                "winrate": round(100 * wins / len(g), 1) if g else 0.0,
                "breakeven": round(100 / (1 + payout), 1), "pnl": round(pnl, 2),
                "pending": len(self.open)}
