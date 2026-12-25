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

_CRYPTO = {"BTC": "Bitcoin", "ETH": "Ethereum", "SOL": "Solana", "XRP": "Ripple", "LTC": "Litecoin",
           "BNB": "BNB", "DOGE": "Dogecoin", "ADA": "Cardano", "DOT": "Polkadot", "TRX": "TRON",
           "AVAX": "Avalanche", "LINK": "Chainlink", "MATIC": "Polygon", "TON": "Toncoin"}


def name(sym: str) -> str:
    """Our data symbol → the asset name to look for on Pocket Option."""
    s = sym.upper()
    if s.endswith("=X") and len(s) == 8:                 # EURUSD=X → EUR/USD
        return f"{s[:3]}/{s[3:6]}"
    if s == "GC=F":
        return "Gold"
    if s == "SI=F":
        return "Silver"
    if s == "CL=F":
        return "Crude Oil"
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
