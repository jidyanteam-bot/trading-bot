"""Pocket Option rules + one-tap sync through the real UI, with a controlled signal (no broker involved)."""
import os, sys, tempfile
os.environ["KIVY_NO_ARGS"] = "1"
MOBILE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, MOBILE); os.chdir(MOBILE)
from kivy.config import Config
Config.set("graphics", "width", "400"); Config.set("graphics", "height", "860")
import time, webbrowser
import lab
SIG = {"side": "HOLD"}
def analyze(sym, method, mode, expiry, settings, models=None, tf="1m", keep=False):
    now = time.time()
    return {"symbol": sym, "side": SIG["side"], "price": 1.0850, "confidence": 72, "score": 0.5, "reasons": [],
            "bar_close": int(now // 60) * 60, "closes": [(int(now // 60) * 60, 1.0850)]}
lab.analyze = analyze
OPENED = []
webbrowser.open = lambda url, *a, **k: OPENED.append(url)
from kivy.core.clipboard import Clipboard
CLIP = []
Clipboard.copy = lambda text: CLIP.append(text)
import i18n
from kivy.clock import Clock
from kivy.core.window import Window
import main
NOTES = []
main.SignalsApp._notify = lambda self, title, msg: NOTES.append((title, msg))
OUT = tempfile.mkdtemp(prefix="pocket_check_") + "/"
app = main.SignalsApp()
R = []
def ok(n, c, x=""): R.append(("PASS" if c else "FAIL", n, str(x)[:150]))
def walk(w):
    yield w
    for c in w.children: yield from walk(c)
def find(text):
    for root in Window.children:
        for w in walk(root):
            if getattr(w, "text", None) == text and hasattr(w, "trigger_action"):
                return w
def press(text):
    w = find(text)
    if w is None: ok("control exists: " + text, False); return
    w.trigger_action(0)
def close():
    for w in list(Window.children):
        if hasattr(w, "dismiss"): w.dismiss(animation=False)
def setup():
    app.settings.update(pocket_assets="EURUSD=X, BTC/USDT", pocket_payouts="EURUSD=X:92, BTC/USDT:83")
    app.set_robot_asset("EURUSD=X")
    app.go("robot")
def field_set(label, value):
    for root in Window.children:
        for w in walk(root):
            if getattr(w, "label", None) == label:
                w.value = value; return True
def below_min():
    app.r_stake_mode, app.r_amount = "fixed", "0.5"
    app.robot_start()
    ok("$1 minimum refused (Arabic)", "1$" in app.r_test and not app.r_running, app.r_test)
    app.r_amount = "2"
S = [(5, close), (5.2, lambda: app.set_language("ar")), (6, setup),
     (6.5, lambda: ok("payout row shows the asset's Pocket payout", app.r_payout_text == "92%", app.r_payout_text)),
     (6.6, lambda: (app.set_robot_asset("AUTO"), ok("auto: payout range", app.r_payout_text == "83–92%", app.r_payout_text),
                    app.set_robot_asset("EURUSD=X"))),
     (6.8, lambda: (press(i18n.tr("3 min")), ok("Pocket expiry 3 min", app.r_expiry == 3))),
     (7, below_min),
     (7.2, lambda: (SIG.update(side="BUY"), app.robot_start())),
     (12, lambda: ok("robot opened a trade with locked payout", app.robot.open is not None and app.robot.open.payout == 0.92,
                     app.r_trade_text)),
     (12.1, lambda: ok("one-tap sync notification", any("EUR/USD · BUY ▲ (Higher) · 3 min · $2.00" in m for _, m in NOTES), NOTES[-1:] )),
     (12.2, lambda: ok("copy button visible", app.r_has_open and find(i18n.tr("Copy & open Pocket Option")).opacity == 1)),
     (12.3, lambda: Window.screenshot(name=OUT + "robot.png")),
     (12.4, lambda: press(i18n.tr("Copy & open Pocket Option"))),
     (12.6, lambda: ok("copies the trade and opens Pocket Option", CLIP and CLIP[-1] == "EUR/USD · BUY ▲ (Higher) · 3 min · $2.00"
                       and OPENED and "pocketoption.com" in OPENED[-1], (CLIP[-1:], OPENED[-1:]))),
     (12.8, lambda: (SIG.update(side="HOLD"), app.robot_stop())),
     (13, lambda: (app.go("history"), press(i18n.tr("Reset demo balance")))),
     (13.4, lambda: (field_set(i18n.tr("DEMO BALANCE ($)"), "500"), Window.screenshot(name=OUT + "reset.png"))),
     (13.5, lambda: press(i18n.tr("Reset"))),
     (16, lambda: ok("demo reset to the chosen balance", app.robot.balance == 500 and app.settings["demo_balance"] == "500",
                     app.robot.balance)),
     (16.2, lambda: app.open_settings_popup()),
     (16.6, lambda: ok("settings has per-asset payouts and the sync switch",
                       any(getattr(w, "label", None) == i18n.tr("POCKET PAYOUT PER ASSET (e.g. EURUSD=X:92, BTC/USDT:85)")
                           and "92" in w.value for r in Window.children for w in walk(r))
                       and any(getattr(w, "group", None) == "set_pocket_sync" for r in Window.children for w in walk(r)))),
     (16.7, lambda: Window.screenshot(name=OUT + "settings.png")),
     (16.8, lambda: (open(OUT + "res.txt", "w").write("\n".join(" | ".join(r) for r in R)), print("results in", OUT), app.stop()))]
def safe(f, t):
    try: f()
    except Exception:
        import traceback; R.append(("FAIL", f"step {t}", traceback.format_exc()[-400:]))
Clock.schedule_once(lambda *_: [Clock.schedule_once(lambda dt, f=f, t=t: safe(f, t), t) for t, f in S], 0)
app.run()
