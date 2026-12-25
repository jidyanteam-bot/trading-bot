"""Pocket Option trading rules used by the demo robot, and the one-tap sync text.
Pocket Option has no official API, so the app never logs in or trades there: the robot trades a
virtual balance under the same rules, and each trade can be copied to the platform by hand.
No Kivy imports here."""
from __future__ import annotations

import re

URL = "https://pocketoption.com/en/cabinet/"
HOST = "pocketoption.com"
MIN_STAKE = 1.0                    # Pocket Option's smallest trade amount ($)
EXPIRIES = (1, 3, 5, 15, 30)       # minutes, as offered on the platform

_CRYPTO = {"BTC": "Bitcoin", "ETH": "Ethereum", "SOL": "Solana", "XRP": "Ripple", "LTC": "Litecoin", "BCH": "Bitcoin Cash",
           "BNB": "BNB", "DOGE": "Dogecoin", "ADA": "Cardano", "DOT": "Polkadot", "TRX": "TRON",
           "AVAX": "Avalanche", "LINK": "Chainlink", "MATIC": "Polygon", "TON": "Toncoin"}


# Real-market assets (not OTC) for halal mode: currency pairs, precious metals, commodities and major crypto.
# Indices and company stocks are left out (they include banks, alcohol, gambling…); meme coins are left out too.
HALAL = [
    ("EURUSD=X", "EUR/USD", "Currencies"), ("GBPUSD=X", "GBP/USD", "Currencies"), ("USDJPY=X", "USD/JPY", "Currencies"),
    ("AUDUSD=X", "AUD/USD", "Currencies"), ("USDCAD=X", "USD/CAD", "Currencies"), ("USDCHF=X", "USD/CHF", "Currencies"),
    ("NZDUSD=X", "NZD/USD", "Currencies"), ("EURGBP=X", "EUR/GBP", "Currencies"), ("EURJPY=X", "EUR/JPY", "Currencies"),
    ("GBPJPY=X", "GBP/JPY", "Currencies"), ("AUDJPY=X", "AUD/JPY", "Currencies"), ("EURCHF=X", "EUR/CHF", "Currencies"),
    ("EURAUD=X", "EUR/AUD", "Currencies"), ("EURCAD=X", "EUR/CAD", "Currencies"), ("GBPAUD=X", "GBP/AUD", "Currencies"),
    ("GBPCAD=X", "GBP/CAD", "Currencies"), ("GBPCHF=X", "GBP/CHF", "Currencies"), ("AUDCAD=X", "AUD/CAD", "Currencies"),
    ("AUDCHF=X", "AUD/CHF", "Currencies"), ("CADJPY=X", "CAD/JPY", "Currencies"), ("CHFJPY=X", "CHF/JPY", "Currencies"),
    ("NZDJPY=X", "NZD/JPY", "Currencies"), ("CADCHF=X", "CAD/CHF", "Currencies"),
    ("GC=F", "Gold", "Metals"), ("SI=F", "Silver", "Metals"), ("PL=F", "Platinum", "Metals"), ("PA=F", "Palladium", "Metals"),
    ("HG=F", "Copper", "Metals"),
    ("BZ=F", "Brent Oil", "Energy"), ("CL=F", "WTI Crude Oil", "Energy"), ("NG=F", "Natural Gas", "Energy"),
    ("BTC/USDT", "Bitcoin", "Crypto"), ("ETH/USDT", "Ethereum", "Crypto"), ("LTC/USDT", "Litecoin", "Crypto"),
    ("XRP/USDT", "Ripple", "Crypto"), ("BCH/USDT", "Bitcoin Cash", "Crypto"), ("SOL/USDT", "Solana", "Crypto"),
    ("ADA/USDT", "Cardano", "Crypto"), ("DOT/USDT", "Polkadot", "Crypto"), ("LINK/USDT", "Chainlink", "Crypto"),
    ("AVAX/USDT", "Avalanche", "Crypto"), ("TRX/USDT", "TRON", "Crypto"), ("TON/USDT", "Toncoin", "Crypto"),
    ("BNB/USDT", "BNB", "Crypto"),
]
HALAL_SET = {h[0] for h in HALAL}
HALAL_DEFAULT = "EURUSD=X, GBPUSD=X, USDJPY=X, GC=F, BTC/USDT, ETH/USDT"
HALAL_DEFAULT_BINANCE = "BTC/USDT, ETH/USDT, SOL/USDT, BNB/USDT"
_COMMODITY = {h[0]: h[1] for h in HALAL if h[2] in ("Metals", "Energy")}


_ALIASES = {"GC=F": "xauusd gold", "SI=F": "xagusd silver", "PL=F": "xptusd platinum", "PA=F": "xpdusd palladium",
            "HG=F": "copper", "BZ=F": "ukbrent brent", "CL=F": "usoil wti crude", "NG=F": "natgas xngusd"}


def _compact(t: str) -> str:
    return "".join(c for c in t.lower() if c.isalnum())


def matches(q: str, sym: str, label: str, shown: str = "") -> bool:
    """Find an asset by symbol, name (English or shown language) or Pocket Option's name (XAUUSD, UKBrent, BTCUSD)."""
    q = q.strip().lower()
    if not q:
        return True
    names = [sym, label, shown] + _ALIASES.get(sym, "").split()
    if q in " ".join(names).lower():
        return True
    qn = _compact(q)
    forms = [_compact(n) for n in names] + [_compact(sym.split("=")[0]), _compact(sym).replace("usdt", "usd")]
    return bool(qn) and any(f.startswith(qn) or qn in f and len(qn) >= 4 for f in forms)


def is_halal(sym: str) -> bool:
    return sym.strip().upper() in HALAL_SET


def name(sym: str) -> str:
    """Our data symbol → the asset name to look for on Pocket Option."""
    s = sym.upper()
    if s.endswith("=X") and len(s) == 8:                 # EURUSD=X → EUR/USD
        return f"{s[:3]}/{s[3:6]}"
    if s in _COMMODITY:
        return _COMMODITY[s]
    base = re.split(r"[/\-]", s)[0].replace("USDT", "")
    return _CRYPTO.get(base, base)


def parse_payouts(text: str) -> dict:
    """'EURUSD=X:92, BTC/USDT:85' → {'EURUSD=X': 0.92, 'BTC/USDT': 0.85} (bad entries ignored)."""
    out = {}
    for part in re.split(r"[,\n;]+", text or ""):
        if ":" not in part:
            continue
        sym, val = part.rsplit(":", 1)
        try:
            v = float(val.strip().rstrip("%"))
        except ValueError:
            continue
        if sym.strip() and 1 <= v <= 100:
            out[sym.strip().upper()] = round(v / 100, 4)
    return out


def payout_for(sym: str, payouts: dict, default: float) -> float:
    return payouts.get(sym.upper(), default)


def signal_text(sym: str, direction: str, expiry_min, stake) -> str:
    """What gets copied for a manual trade on Pocket Option."""
    word = "BUY ▲ (Higher)" if direction in ("CALL", "BUY") else "SELL ▼ (Lower)"
    try:
        amount = f"${float(stake):.2f}"
    except (TypeError, ValueError):
        amount = f"{stake}"
    return f"{name(sym)} · {word} · {expiry_min} min · {amount}"


def clean_host(text: str) -> str | None:
    """'https://pocketoption.com/en/cabinet' → 'pocketoption.com'; None if it is not a web address."""
    h = re.sub(r"^[a-z]+://", "", (text or "").strip().lower()).split("/")[0].split("?")[0]
    return h if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", h) else None


def cabinet_url(host: str | None = None, account: str = "demo") -> str:
    """The trading screen of the user's account type (demo or real)."""
    page = "demo-quick-high-low/" if account == "demo" else "quick-high-low/"
    return f"https://{host or HOST}/en/cabinet/{page}"
