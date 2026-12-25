"""Automatic Binance robot through the real UI + background runner, against tests/fake_binance.py."""
import os, sys, re, tempfile
os.environ["KIVY_NO_ARGS"] = "1"
MOBILE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(MOBILE, "..", "tests")); sys.path.insert(0, MOBILE); os.chdir(MOBILE)
from kivy.config import Config
Config.set("graphics", "width", "400"); Config.set("graphics", "height", "860")
from fake_binance import FakeBinance
import binance_live, engine
FB = FakeBinance(usdt=100.0, price=50000.0)
binance_live.TESTNET = FB.url
SIG = {"side": "HOLD", "bar": 1}
def analyze(sym, market, mode, settings):
    p = FB.price
    return {"symbol": sym, "side": SIG["side"], "price": p, "confidence": 80, "score": 0.6, "regime": "trend",
            "stop": p * 0.98, "target": p * 1.04, "atr": 100.0, "notes": [], "reasons": [], "bar_time": SIG["bar"]}
engine.analyze = analyze
import i18n
from kivy.clock import Clock
from kivy.core.window import Window
import main, robot_runner
robot_runner.CYCLE_SECONDS = 15
import live_bot
live_bot.engine.preset = lambda m, mode: {"poll": 1, "tf": "1m", "htf": None}   # cycle fast for the test
_due = live_bot.LiveBot.due
live_bot.LiveBot.due = lambda self, now: (self.running or bool(self.positions)) and now - self.last_cycle >= 1
OUT = tempfile.mkdtemp(prefix="autobot_") + "/"
app = main.SignalsApp()
R = []
def ok(n, c, x=""): R.append(("PASS" if c else "FAIL", n, str(x)[:140]))
def walk(w):
    yield w
    for c in w.children: yield from walk(c)
def press(text):
    for root in Window.children:
        for w in walk(root):
            if getattr(w, "text", None) == text and hasattr(w, "trigger_action"):
                w.trigger_action(0); return
    ok("control exists: " + text, False)
def close():
    for w in list(Window.children):
        if hasattr(w, "dismiss"): w.dismiss(animation=False)
def connect():
    app.ui.ids.live_key.text, app.ui.ids.live_secret.text = FB.key, FB.secret
    press(i18n.tr("Connect"))
def setsyms():
    app.settings["binance_symbols"] = "BTC/USDT, EURUSD=X"
S = [(5, close), (5.2, lambda: app.set_language("ar")), (6, lambda: (setsyms(), app.go("account"))), (6.3, connect),
     (8, lambda: ok("connected", app.live_connected)),
     (8.2, lambda: press(i18n.tr("Start auto-trading"))), (9, lambda: Window.screenshot(name=OUT + "confirm.png")),
     (9.1, lambda: press(i18n.tr("Start"))),
     (12, lambda: ok("auto robot running in background runner", app.lb_running and "يعمل" in app.lb_status, app.lb_status)),
     (12.1, lambda: SIG.update(side="BUY")),
     (15, lambda: ok("bought automatically with OCO", len(FB.lists) == 1 and "BTC/USDT" in app.lb_positions, app.lb_positions)),
     (15.1, lambda: Window.screenshot(name=OUT + "running.png")),
     (15.2, lambda: (SIG.update(side="HOLD"), FB.move_price(52500))),
     (18, lambda: ok("take profit detected, P/L recorded", not app.lb_positions and "+" in app.lb_status, app.lb_status)),
     (18.1, lambda: ok("activity log shows trades (Arabic)", "جني الربح" in app.r_log, app.r_log.split("\n")[0])),
     (18.2, lambda: SIG.update(side="BUY", bar=2)),
     (21, lambda: ok("buys again on a new candle", len(FB.lists) == 2, app.lb_positions)),
     (21.1, lambda: press(i18n.tr("Stop and sell positions"))),
     (24, lambda: ok("stop and sell", not app.lb_running and not app.lb_positions and FB.bal["BTC"][0] < 2e-5, app.lb_status)),
     (24.2, lambda: (open(OUT + "res.txt", "w").write("\n".join(" | ".join(r) for r in R)), print("results in", OUT), app.stop()))]
def safe(f, t):
    try: f()
    except Exception:
        import traceback; R.append(("FAIL", f"step {t}", traceback.format_exc()[-300:]))
Clock.schedule_once(lambda *_: [Clock.schedule_once(lambda dt, f=f, t=t: safe(f, t), t) for t, f in S], 0)
app.run()
