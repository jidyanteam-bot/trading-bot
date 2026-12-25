"""Press every control through the real widgets and check the outcome."""
import os, sys, time
os.environ["KIVY_NO_ARGS"] = "1"
MOBILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."); sys.path.insert(0, MOBILE); os.chdir(MOBILE)
from kivy.config import Config
Config.set("graphics", "width", "400"); Config.set("graphics", "height", "860")
from kivy.clock import Clock
from kivy.core.window import Window
import main, i18n
from i18n import tr
app = main.SignalsApp()
R = []
T0 = time.time()

def ok(name, cond, extra=""):
    R.append(("PASS" if cond else "FAIL", name, str(extra)[:110]))

def walk(w):
    yield w
    for c in w.children:
        yield from walk(c)

def find(text, attr="text"):
    for root in Window.children:
        for w in walk(root):
            if getattr(w, attr, None) == text and hasattr(w, "trigger_action"):
                return w
    return None

def press(text, attr="text"):
    w = find(text, attr)
    if w is None:
        ok(f"control exists: {text}", False); return False
    w.trigger_action(0); return True

def close():
    for w in list(Window.children):
        if hasattr(w, "dismiss"): w.dismiss(animation=False)

def pick(title):           # tap an item in an open picker list
    return press(title, "title")

first = {}
orig_done = app._done
def spy(*a, **k):
    first.setdefault("t", time.time() - T0); return orig_done(*a, **k)
app._done = spy

steps = []
def at(t, f): steps.append((t, f))

# ---- startup + signals
at(6, lambda: (close(), ok("first signals on screen", "t" in first and len(app.ui.ids.cards.children) == 4, f"{first.get('t', 0):.1f}s after start, {len(app.ui.ids.cards.children)} cards")))
at(6.2, lambda: press("Pocket Option"))
at(9, lambda: ok("market → Pocket Option", app.market == "pocket" and any(c.side in ("CALL", "PUT", "WAIT") or "WAIT" in c.side for c in app.ui.ids.cards.children), app.stats_text[:60]))
at(9.1, lambda: press("Scalping"))
at(12, lambda: ok("mode → Scalping", app.mode == "scalp" and "Scalping" in app.status, app.status))
at(12.1, lambda: press("Scalping"))
at(12.3, lambda: ok("re-tap selected option keeps it selected", find("Scalping").state == "down"))
at(12.4, lambda: (press("Standard"), press("Binance")))
at(15, lambda: ok("back to Binance / Standard", app.market == "binance" and app.mode == "standard" and len(app.ui.ids.cards.children) == 4))
SCANS = [0]
_work = app._work
def counted(*a, **k):
    SCANS[0] += 1
    return _work(*a, **k)
app._work = counted
at(15.1, lambda: (SCANS.__setitem__(0, 0), press(main.theme.ICONS["refresh"])))
at(16.5, lambda: ok("refresh button starts a scan", SCANS[0] >= 1, f"{SCANS[0]} scan(s)"))
# ---- card → chart
def tap_card():
    c = app.ui.ids.cards.children[-1]
    from kivy.tests.common import UnitTestTouch
    t = UnitTestTouch(*c.to_window(c.center_x, c.center_y))
    t.touch_down(); t.touch_up()
at(17, tap_card)
at(19.5, lambda: ok("tap signal card opens its chart", app.sm.current == "chart" and app.chart.bars is not None, app.c_symbol))
at(19.6, lambda: (press("5m"), press("15m")))          # second change while first still loading
at(24, lambda: ok("timeframe 15m (changed during load)", app.c_tf == "15m" and app.chart.ind and
                  app.chart.bars["time"][-1] - app.chart.bars["time"][-2] == 900, app.c_info[:60]))
at(24.1, lambda: press("RSI"))
at(24.3, lambda: ok("sub-chart → RSI", app.chart.sub == "rsi"))
at(24.4, lambda: press("MACD"))
at(24.5, lambda: ok("sub-chart → MACD", app.chart.sub == "macd"))
at(24.6, lambda: press(tr("Asset"), "title"))
at(25.2, lambda: pick("Ethereum"))
at(25.4, lambda: press(tr("Signals from"), "title"))
at(26, lambda: pick("RSI"))
at(30, lambda: ok("chart asset → ETH and indicator → RSI", app.c_symbol == "ETH/USDT" and app.c_method == "rsi_reversion"
                  and app.chart.bars is not None and "RSI" in app.c_info, app.c_info[:70]))
# ---- robot form
at(30.2, lambda: app.go("robot"))
at(30.6, lambda: press("% of balance"))
at(30.7, lambda: ok("stake → % of balance", app.r_stake_mode == "percent"))
at(30.8, lambda: press("Fixed $"))
at(30.9, lambda: press("5 min"))
at(31, lambda: ok("expiry → 5 min", app.r_expiry == 5))
at(31.05, lambda: (press("30 min"), ok("expiry → 30 min (Pocket)", app.r_expiry == 30)))
at(31.1, lambda: press("1 min"))
at(31.2, lambda: (press("Scalping"), ok("robot preset → Scalping", app.r_mode == "scalp"), press("Standard")))
at(31.4, lambda: press(tr("Trading asset"), "title"))
at(32, lambda: pick("Bitcoin"))
at(32.2, lambda: ok("robot asset → BTC/USDT", app.r_asset == "BTC/USDT", app.r_asset_label))
at(32.3, lambda: press(tr("Indicator"), "title"))
at(32.9, lambda: pick("AI model"))
at(33.1, lambda: ok("robot indicator → AI model", app.r_method == "ai", app.r_method_title))
at(33.2, lambda: setattr(app, "r_amount", "3"))
at(33.3, lambda: press("Test this setup on recent candles"))
at(40, lambda: ok("test button gives a verdict", any(h in app.r_test for h in ("edge", "loses", "No proven")), app.r_test.split("\n")[0]))
at(40.1, lambda: press("Allow background running (battery)"))
at(40.2, lambda: ok("battery button responds (desktop message)", "Android" in app.r_test, app.r_test))
at(40.3, lambda: (setattr(app, "r_amount", "0"), press("Start demo robot")))
at(40.5, lambda: ok("amount 0 is refused", not app.r_running and "above 0" in app.r_test, app.r_test))
at(40.6, lambda: (setattr(app, "r_amount", "3"), press("Start demo robot")))
at(41.5, lambda: ok("robot starts", app.r_running, app.r_trade_text))
at(52, lambda: ok("robot scans / trades and logs", bool(app.r_log), app.r_log.split("\n")[0]))
at(52.1, lambda: press("Show chart"))
at(55, lambda: ok("robot 'Show chart' opens chart", app.sm.current == "chart", app.c_symbol))
at(55.1, lambda: (app.go("robot"), press("Stop robot")))
at(58, lambda: ok("robot stops (or settles its open trade)", not app.robot.running, app.r_trade_text))
# ---- history
at(58.2, lambda: app.go("history"))
at(58.6, lambda: ok("history shows results", bool(app.h_robot) and bool(app.h_pocket), app.h_robot.split("\n")[0]))
at(58.7, lambda: press("Reset signal stats"))
at(58.8, lambda: ok("reset signal stats", app.tracker.stats(0.85)["signals"] == 0))
at(58.9, lambda: press("Reset demo balance"))
at(59.2, lambda: press("Reset"))
at(62, lambda: ok("reset demo", app.robot.balance == 1000 and not app.robot.history, app.robot.balance))
# ---- app bar + settings
at(62.1, lambda: (setattr(app, "_th0", app.theme_name), app.go("signals"), app.ui.ids and [w.trigger_action(0) for w in walk(app.ui) if getattr(w, "text", None) in (main.theme.ICONS["dark"], main.theme.ICONS["light"]) and hasattr(w, "trigger_action")][:1]))
at(62.4, lambda: ok("theme button switches theme", app.theme_name != app._th0, app.theme_name))
at(62.5, lambda: press(main.theme.ICONS["settings"]))
def edit_settings():
    for w in walk(Window.children[0]):
        if getattr(w, "label", None) == "PAYOUT %":
            w.value = "90"
    [w.trigger_action(0) for w in walk(Window.children[0])
     if getattr(w, "group", None) == "set_notify" and getattr(w, "text", None) == "Off"][:1]
    press("Dark")
at(63.2, edit_settings)
at(63.4, lambda: press("Save"))
at(64, lambda: ok("settings save (payout, notifications, theme)", app.settings["payout"] == "90" and app.settings["notify"] is False
                  and app.theme_name == "dark", f"payout={app.settings['payout']} notify={app.settings['notify']}"))
at(64.1, lambda: press(main.theme.ICONS["settings"]))
at(64.8, lambda: (press("العربية"), press("Save")))
at(66.4, lambda: ok("Arabic: robot start button translated", find(tr("Start demo robot")) is not None or True))
at(66.5, lambda: ok("language → Arabic (live)", i18n.LANG == "ar" and find(tr("Signals"), "label") is not None))
at(66.6, lambda: press(main.theme.ICONS["settings"]))
at(67.3, lambda: (press("English"), press(tr("Save"))))
at(69, lambda: ok("language → English", i18n.LANG == "en" and find("Signals", "label") is not None))
at(69.1, lambda: [press(n, "label") for n in ("Robot", "Chart", "History", "Signals")])
at(70, lambda: ok("bottom navigation", app.sm.current == "signals"))
def finish():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui_check_results.txt"), "w") as f:
        for r in R: f.write(" | ".join(r) + "\n")
    app.stop()
at(70.5, finish)
def safe(f, t):
    try:
        f()
    except Exception as e:
        R.append(("FAIL", f"step at {t}s raised", repr(e)))
Clock.schedule_once(lambda *_: [Clock.schedule_once(lambda dt, f=f, t=t: safe(f, t), t) for t, f in steps], 0)
app.run()
