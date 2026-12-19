"""Trading bot entry point.

  python main.py binance            # spot trading (mode from config: paper/testnet/live)
  python main.py pocket             # Pocket Option CALL/PUT signals
  python main.py backtest           # backtest on Binance history (or --synthetic)
  python main.py scan               # one-shot analysis of every symbol
  add --scalp to any command to use scalping mode (see config.yaml → scalping)
"""
from __future__ import annotations

import argparse
import logging
import signal as sigmod
import sys
import time

import yaml

from bot.backtest import backtest_binary, backtest_spot
from bot.data import CCXTFeed, YFinanceFeed, public_binance, synthetic
from bot.indicators import add_all
from bot.modes import apply_mode
from bot.notifier import Notifier
from bot.risk import RiskManager
from bot.strategies import Ensemble, higher_tf_bias

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bot")
RUNNING = True


def _stop(*_):
    global RUNNING
    RUNNING = False
    log.info("stopping after this cycle…")


sigmod.signal(sigmod.SIGINT, _stop)
sigmod.signal(sigmod.SIGTERM, _stop)


def analyse(feed, symbol, cfg, tf, htf):
    df = add_all(feed.ohlcv(symbol, tf, 500), cfg.get("indicators"))
    df = df.iloc[:-1]  # drop the still-forming candle
    bias = 0
    if htf:
        bias = higher_tf_bias(add_all(feed.ohlcv(symbol, htf, 300), cfg.get("indicators")).iloc[:-1])
    return Ensemble(cfg["strategy"]).evaluate(df, -1, bias), df


def sleep(seconds):
    end = time.time() + seconds
    while RUNNING and time.time() < end:
        time.sleep(1)


# ------------------------------------------------------------------ Binance
def run_binance(cfg):
    from bot.exchanges.binance import BinanceTrader
    b = cfg["binance"]
    trader = BinanceTrader(b["mode"], b.get("fee", 0.001), b.get("paper_balance", 1000), b.get("data_host"))
    feed, rm, note = CCXTFeed(trader.ex), RiskManager(**cfg["risk"]), Notifier(cfg.get("notify", {}))
    rules, tf_sec = cfg["scalp_rules"], trader.ex.parse_timeframe(b["timeframe"])
    note.send(f"Binance bot started — {b['mode']} / {cfg['mode']} mode, {b['timeframe']}, symbols={b['symbols']}")
    while RUNNING:
        prices = {}
        for sym in b["symbols"]:
            try:
                sig, df = analyse(feed, sym, cfg, b["timeframe"], b.get("higher_timeframe"))
                last = df.iloc[-1]
                ticker = trader.ex.fetch_ticker(sym)
                price = float(ticker["last"])
                prices[sym] = price
                pos = trader.positions.get(sym)
                if pos:
                    pos.stop = rules.breakeven_stop("BUY", pos.entry, pos.stop, price, pos.stop_dist)
                    pos.stop = rm.trail("BUY", pos.stop, price, last.atr)
                    bars_open = int((time.time() - pos.opened) // tf_sec)
                    why = ("stop" if price <= pos.stop else "target" if price >= pos.target
                           else "sell signal" if sig.side == "SELL"
                           else "time exit" if rules.time_exit(bars_open) else None)
                    if why:
                        pnl = trader.close(sym, price, why)
                        rm.record(pnl)
                        note.send(f"CLOSED {sym} ({why}) PnL {pnl:+.2f}")
                    continue
                if sig.side != "BUY":
                    log.info("%s %s score=%+.2f conf=%s%% regime=%s", sym, sig.side,
                             sig.score, sig.confidence, sig.regime)
                    continue
                eq = trader.equity(prices=prices)
                ok, why = rm.can_trade(eq, len(trader.positions))
                if not ok:
                    log.info("%s BUY skipped: %s", sym, why)
                    continue
                stop, target = rm.levels("BUY", price, sig.atr)
                ok, why = rules.check_entry(price, target, sig.atr, trader.fee,
                                            ticker.get("bid"), ticker.get("ask"))
                if not ok:
                    log.info("%s BUY skipped (scalp): %s", sym, why)
                    continue
                qty = rm.position_size(eq, price, stop)
                if trader.open_long(sym, qty, price, stop, target):
                    note.send(f"BUY {sym} @ {price:.4f}\nSL {stop:.4f} TP {target:.4f}\n"
                              f"conf {sig.confidence}% ({sig.regime})\n" + "; ".join(sig.reasons[:4]))
            except Exception as e:
                log.exception("%s: %s", sym, e)
        log.info("equity ≈ %.2f", trader.equity(prices=prices))
        sleep(b.get("poll_seconds", 60))


# ------------------------------------------------------------- Pocket Option
def run_pocket(cfg):
    from bot.exchanges.pocket import PocketSignals
    p, rules = cfg["pocket"], cfg["scalp_rules"]
    feeds = {"binance": CCXTFeed(public_binance(cfg["binance"].get("data_host"))), "yahoo": YFinanceFeed()}
    eng = PocketSignals(p.get("payout", 0.85), p.get("expiry_candles", 3))
    rm, note = RiskManager(**cfg["risk"]), Notifier(cfg.get("notify", {}))
    note.send(f"Pocket signal engine started ({cfg['mode']} mode, {p['timeframe']}) — assets={[a['symbol'] for a in p['assets']]} "
              f"(break-even win rate {100 * eng.breakeven_winrate:.1f}%)")
    while RUNNING:
        for a in p["assets"]:
            feed, name = feeds[a.get("source", "binance")], a.get("label", a["symbol"])
            try:
                sig, df = analyse(feed, a["symbol"], cfg, p["timeframe"], p.get("higher_timeframe"))
                for s in eng.grade(name, float(df.iloc[-1].close)):
                    rm.record(s.stake * eng.payout if s.result == "WIN" else -s.stake)
                    note.send(f"{s.result}: {s.asset} {s.direction} | stats {eng.stats()}")
                if sig.side == "HOLD" or eng.has_open(name):
                    continue
                if not rules.in_session():
                    log.info("%s signal skipped: outside scalping session hours", name)
                    continue
                ok, why = rm.can_trade(p.get("balance", 100), len(eng.open))
                if not ok:
                    log.info("%s signal skipped: %s", name, why)
                    continue
                stake = rm.binary_stake(p.get("balance", 100), sig.confidence)
                s = eng.emit(name, sig.side, sig.price, p["timeframe"], stake, sig.confidence)
                note.send(eng.format(s) + "\n" + "; ".join(sig.reasons[:4]))
            except Exception as e:
                log.exception("%s: %s", name, e)
        sleep(p.get("poll_seconds", 30))
    log.info("final stats: %s", eng.stats())


# ---------------------------------------------------------------- utilities
def run_backtest(cfg, args):
    if args.synthetic:
        df = synthetic(3000)
    else:
        ex = public_binance(cfg["binance"].get("data_host"))
        since = ex.milliseconds() - args.days * 86_400_000
        df = CCXTFeed(ex).history(args.symbol, args.timeframe, since, max_bars=20_000)
    print(f"mode: {cfg['mode']}  bars: {len(df)}  {df.index[0]} → {df.index[-1]}")
    print("SPOT  :", backtest_spot(df, cfg, fee=cfg["binance"].get("fee", 0.001)))
    print("BINARY:", backtest_binary(df, cfg, cfg["pocket"].get("payout", 0.85),
                                     cfg["pocket"].get("expiry_candles", 3)))


def run_scan(cfg):
    b = cfg["binance"]
    feed = CCXTFeed(public_binance(b.get("data_host")))
    print(f"mode: {cfg['mode']}  timeframe: {b['timeframe']}")
    for sym in b["symbols"]:
        sig, _ = analyse(feed, sym, cfg, b["timeframe"], b.get("higher_timeframe"))
        print(f"{sym:10s} {sig.side:4s} score={sig.score:+.2f} conf={sig.confidence:5.1f}% "
              f"regime={sig.regime:5s} | {'; '.join(sig.reasons[:5])}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["binance", "pocket", "backtest", "scan"])
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--symbol", default="BTC/USDT")
    ap.add_argument("--timeframe", default=None, help="default: from config / mode")
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--synthetic", action="store_true", help="offline data for backtest")
    ap.add_argument("--scalp", action="store_true", help="scalping mode (overrides config)")
    args = ap.parse_args()
    with open(args.config) as f:
        cfg = apply_mode(yaml.safe_load(f), True if args.scalp else None)
    args.timeframe = args.timeframe or cfg["binance"]["timeframe"]
    if args.command == "binance" and cfg["binance"]["mode"] == "live":
        log.warning("LIVE MODE — real money. Ctrl+C within 10s to abort.")
        sleep(10)
        if not RUNNING:
            sys.exit(0)
    {"binance": lambda: run_binance(cfg), "pocket": lambda: run_pocket(cfg),
     "backtest": lambda: run_backtest(cfg, args), "scan": lambda: run_scan(cfg)}[args.command]()


if __name__ == "__main__":
    main()
