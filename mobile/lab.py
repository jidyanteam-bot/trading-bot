"""Indicator choice, a small learned model, and in-app backtesting.

Pure Python like engine.py. Everything here is measured on the asset's own
recent candles; nothing is promised in advance.
"""
from __future__ import annotations

import math
import time

import engine

# ------------------------------------------------------------------ methods
METHODS = [
    # key, title, description
    ("ensemble", "Ensemble (8 strategies)",
     "All strategies vote, weighted by market regime, with EMA200 and higher-timeframe filters."),
    ("ai", "AI model",
     "Logistic regression trained on this asset's recent candles. Its accuracy on unseen candles is shown before you use it."),
    ("supertrend", "Supertrend", "Signals when the ATR trend line flips direction."),
    ("ema_cross", "EMA cross", "Fast EMA crossing the slow EMA."),
    ("macd", "MACD", "MACD line crossing its signal line."),
    ("rsi_reversion", "RSI", "RSI leaving oversold / overbought zones."),
    ("bollinger", "Bollinger Bands", "Price re-entering the bands after closing outside."),
    ("stochastic", "Stochastic", "%K/%D cross inside the extreme zones."),
]
METHOD_TITLES = {k: t for k, t, _ in METHODS}
SINGLE_MIN = 0.6     # a single indicator fires on its strong events only


def signal_at(ind: dict, method: str, cfg: dict, i: int, model: "LogisticModel | None" = None) -> dict:
    """Signal on bar i for the chosen method (no higher-timeframe filter here)."""
    if method == "ensemble":
        return engine.evaluate(ind, cfg, i)
    r, p = engine.Row(ind, i), engine.Row(ind, i - 1)
    base = {"price": r.close, "atr": r.atr, "regime": "trend" if r.adx >= cfg.get("adx_trend", 22) else "range"}
    if method == "ai":
        if model is None or not model.ready:
            return {**base, "side": "HOLD", "score": 0.0, "confidence": 0.0, "reasons": ["Model not trained"]}
        prob = model.predict(features(ind, i))
        side = "BUY" if prob >= 0.5 + model.margin else "SELL" if prob <= 0.5 - model.margin else "HOLD"
        return {**base, "side": side, "score": round(2 * prob - 1, 3),
                "confidence": round(abs(prob - 0.5) * 200, 1), "prob_up": round(prob, 3),
                "reasons": [f"P(up)={prob:.2f}", f"validated {model.val_acc:.1f}% on {model.val_n}"]}
    score, why = engine.ALL[method](r, p)
    side = "BUY" if score >= SINGLE_MIN else "SELL" if score <= -SINGLE_MIN else "HOLD"
    return {**base, "side": side, "score": round(score, 3), "confidence": round(min(abs(score), 1) * 100, 1),
            "reasons": [why] if why else []}


# ------------------------------------------------------------------ learned model
FEATURE_NAMES = list(engine.ALL) + ["rsi", "adx", "macd_atr", "ema_gap", "trend_gap", "bb_pos",
                                    "stoch", "st_dir", "ret1", "ret3"]


def _clip(x, lim=5.0):
    return 0.0 if x != x or x in (math.inf, -math.inf) else max(-lim, min(lim, x))


def features(ind: dict, i: int) -> list:
    r, p = engine.Row(ind, i), engine.Row(ind, i - 1)
    c = ind["close"]
    atr = r.atr or 1e-12
    votes = [fn(r, p)[0] for fn in engine.ALL.values()]
    width = (r.bb_upper - r.bb_lower) or 1e-12
    return votes + [_clip((r.rsi - 50) / 50), _clip(r.adx / 50), _clip(r.macd_hist / atr),
                    _clip((r.close - r.ema_slow) / atr), _clip((r.close - r.ema_trend) / atr),
                    _clip((r.close - (r.bb_upper + r.bb_lower) / 2) / width),
                    _clip((r.stoch_k - 50) / 50) if r.stoch_k == r.stoch_k else 0.0, float(r.st_dir),
                    _clip((c[i] - c[i - 1]) / atr), _clip((c[i] - c[i - 3]) / atr)]


class LogisticModel:
    """L2-regularised logistic regression, batch gradient descent, standardised inputs.
    Trained chronologically: first 70 % of samples to fit, last 30 % to validate."""

    def __init__(self, margin: float = 0.06, l2: float = 0.01, epochs: int = 250, lr: float = 0.3):
        self.margin, self.l2, self.epochs, self.lr = margin, l2, epochs, lr
        self.w, self.b, self.mu, self.sd = [], 0.0, [], []
        self.val_acc, self.val_n, self.trained_at = 0.0, 0, 0.0
        self.split_bar = None        # first bar the hold-out model never saw
        self.holdout = None          # model fitted on the first 70 % only (for honest backtests)
        self.ready = False

    def _fit(self, X, y):
        k = len(X[0])
        self.mu = [sum(row[j] for row in X) / len(X) for j in range(k)]
        self.sd = [math.sqrt(sum((row[j] - self.mu[j]) ** 2 for row in X) / len(X)) or 1.0 for j in range(k)]
        Z = [[(row[j] - self.mu[j]) / self.sd[j] for j in range(k)] for row in X]
        w, b, n = [0.0] * k, 0.0, len(Z)
        for _ in range(self.epochs):
            gw, gb = [0.0] * k, 0.0
            for z, t in zip(Z, y):
                s = b + sum(a * x for a, x in zip(w, z))
                e = 1 / (1 + math.exp(-max(-30, min(30, s)))) - t
                gb += e
                for j in range(k):
                    gw[j] += e * z[j]
            w = [wj - self.lr * (g / n + self.l2 * wj) for wj, g in zip(w, gw)]
            b -= self.lr * gb / n
        self.w, self.b = w, b

    def predict(self, x) -> float:
        s = self.b + sum(w * (v - m) / d for w, v, m, d in zip(self.w, x, self.mu, self.sd))
        return 1 / (1 + math.exp(-max(-30, min(30, s))))

    def train(self, ind: dict, horizon: int, start: int = 260) -> "LogisticModel":
        c = ind["close"]
        X, y, idx = [], [], []
        for i in range(start, len(c) - horizon):
            if c[i + horizon] == c[i]:
                continue
            X.append(features(ind, i))
            y.append(1.0 if c[i + horizon] > c[i] else 0.0)
            idx.append(i)
        if len(X) < 120:
            self.ready = False
            return self
        cut = int(len(X) * 0.7)
        # labels of the last training samples look `horizon` bars ahead: leave a gap
        self._fit(X[:cut - horizon], y[:cut - horizon])
        hold = LogisticModel(self.margin, self.l2, self.epochs, self.lr)
        hold.w, hold.b, hold.mu, hold.sd, hold.ready = self.w, self.b, self.mu, self.sd, True
        self.holdout, self.split_bar = hold, idx[cut]
        # validation: only the samples where the model is confident enough to trade
        hits = n = 0
        for x, t in zip(X[cut:], y[cut:]):
            pr = self.predict(x)
            if abs(pr - 0.5) >= self.margin:
                n += 1
                hits += (pr > 0.5) == (t == 1.0)
        self.val_n, self.val_acc = n, (100.0 * hits / n if n else 0.0)
        self._fit(X, y)                       # final model uses all data
        self.trained_at, self.ready = time.time(), True
        return self


# ------------------------------------------------------------------ backtest
def binary_backtest(ind: dict, method: str, cfg: dict, horizon: int, payout: float,
                    start: int = 260, model: "LogisticModel | None" = None) -> dict:
    """Fixed-expiry backtest: enter at close of the signal bar, exit `horizon` bars later.
    Trades do not overlap. Results per $1 stake.
    For the AI model only the hold-out candles are tested, with the model that never
    saw them — testing on training data would report a fake, inflated win rate."""
    c = ind["close"]
    if method == "ai":
        if model is None or not model.ready or model.holdout is None:
            return {"trades": 0, "wins": 0, "winrate": 0.0, "breakeven": round(100 / (1 + payout), 1),
                    "pnl_per_1": 0.0, "curve": [], "marks": [], "note": "model not trained"}
        start, model = max(start, model.split_bar), model.holdout
    wins = losses = 0
    pnl, curve, marks = 0.0, [], []
    i = start
    while i < len(c) - horizon:
        s = signal_at(ind, method, cfg, i, model)
        if s["side"] == "HOLD":
            i += 1
            continue
        exit_ = c[i + horizon]
        if exit_ != c[i]:
            won = (exit_ > c[i]) == (s["side"] == "BUY")
            wins += won
            losses += not won
            pnl += payout if won else -1.0
            curve.append(pnl)
            marks.append((i, s["side"], won))
        i += horizon
    n = wins + losses
    return {"trades": n, "wins": wins, "winrate": round(100 * wins / n, 1) if n else 0.0,
            "breakeven": round(100 / (1 + payout), 1), "pnl_per_1": round(pnl, 2),
            "curve": curve, "marks": marks}


def history_markers(ind: dict, method: str, cfg: dict, first: int, model=None) -> list:
    """(index, side) for every bar >= first where the method fires — for the chart."""
    out = []
    for i in range(max(first, 1), len(ind["close"])):
        s = signal_at(ind, method, cfg, i, model)
        if s["side"] != "HOLD":
            out.append((i, s["side"]))
    return out


# ------------------------------------------------------------------ is the edge real?
def wilson(wins: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95 % confidence interval of a win rate, in %."""
    if n == 0:
        return 0.0, 100.0
    p = wins / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return round(100 * (mid - half), 1), round(100 * (mid + half), 1)


def verdict(wins: int, n: int, breakeven: float) -> tuple[str, str]:
    """('edge' | 'losing' | 'unproven', explanation)."""
    lo, hi = wilson(wins, n)
    if n < 30:
        return "unproven", f"only {n} trade{'' if n == 1 else 's'} — too few to judge"
    if lo > breakeven:
        return "edge", f"95% range {lo}–{hi}% is above break-even {breakeven}%"
    if hi < breakeven:
        return "losing", f"95% range {lo}–{hi}% is below break-even {breakeven}%"
    return "unproven", f"95% range {lo}–{hi}% includes break-even {breakeven}% — could be luck"


# ------------------------------------------------------------------ live analysis (robot + chart)
MODEL_TTL = 900          # retrain the AI model every 15 minutes


def analyze(symbol: str, method: str, mode: str, expiry_min: int, settings: dict,
            models: dict | None = None, tf: str = "1m", keep: bool = False) -> dict:
    pr = engine.preset("pocket", mode)
    host = settings.get("data_host") or "data-api.binance.vision"
    htf = engine.prefetch(symbol, pr["htf"], host, 300) if method == "ensemble" and pr["htf"] else None
    bars = engine.fetch(symbol, tf, host, 1000)
    if len(bars["close"]) < 300:
        raise ValueError(f"only {len(bars['close'])} candles available")
    ind = engine.compute(bars, pr["ind"])
    step = engine.TF_SECONDS[tf]
    horizon = max(1, expiry_min * 60 // step)
    model = None
    if method == "ai":
        models = models if models is not None else {}
        key = (symbol, mode, tf, horizon)
        model = models.get(key)
        if model is None or time.time() - model.trained_at > MODEL_TTL:
            model = models[key] = LogisticModel().train(ind, horizon)
    last = len(ind["close"]) - 1
    s = signal_at(ind, method, pr["strategy"], last, model)
    if method == "ensemble" and s["side"] != "HOLD" and pr["htf"]:
        bias = engine.htf_bias(engine.compute(htf.result(), pr["ind"]))
        if bias and bias != (1 if s["side"] == "BUY" else -1):
            s["side"], s["reasons"] = "HOLD", s["reasons"] + ["Blocked: higher timeframe disagrees"]
    s.update(symbol=symbol, method=method, tf=tf, horizon=horizon,
             bar_close=bars["time"][-1] + step,
             closes=[(t + step, c) for t, c in zip(bars["time"][-60:], bars["close"][-60:])])
    if mode == "scalp" and not engine.in_session(int(settings.get("session_start", 7)),
                                                  int(settings.get("session_end", 21))):
        s["blocked"], s["reasons"] = True, ["Outside scalping session"] + s["reasons"]
    recent = list(zip(bars["open"][-60:], bars["high"][-60:], bars["low"][-60:], bars["close"][-60:]))
    flat = sum(1 for o, h, l_, c in recent if h == l_) / len(recent)
    s["stale"] = time.time() - s["bar_close"] > 2 * step + 30
    if flat > 0.4:
        s["blocked"], s["reasons"] = True, [f"Data too flat ({flat:.0%} of candles have no range) — market quiet or closed"] + s["reasons"]
    elif s["stale"]:
        s["blocked"], s["reasons"] = True, ["Data delayed — last candle is old"] + s["reasons"]
    if keep:
        s.update(ind=ind, bars=bars, model=model, cfg=pr["strategy"])
    return s
