"""Robot vs my manual trades: record a copied robot trade and an own trade through the real UI (Arabic)."""
import os, sys, tempfile, time
os.environ["KIVY_NO_ARGS"] = "1"
MOBILE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, MOBILE); os.chdir(MOBILE)
from kivy.config import Config
Config.set("graphics", "width", "400"); Config.set("graphics", "height", "860")
import i18n
from kivy.clock import Clock
from kivy.core.window import Window
import main, robot_runner
from robot import DemoRobot, Trade
OUT = tempfile.mkdtemp(prefix="journal_check_") + "/"
app = main.SignalsApp()
R = []
def ok(n, c, x=""): R.append(("PASS" if c else "FAIL", n, str(x)[:160]))
def walk(w):
    yield w
    for c in w.children: yield from walk(c)
def find(val, attr="text"):
    for root in Window.children:
        for w in walk(root):
            if getattr(w, attr, None) == val and hasattr(w, "trigger_action"):
                return w
def press(val, attr="text"):
    w = find(val, attr)
    if w is None: ok(f"control exists: {val}", False); return
    w.trigger_action(0)
def press_prefix(prefix):
    for root in Window.children:
        for w in walk(root):
            if str(getattr(w, "title", "")).startswith(prefix) and hasattr(w, "trigger_action"):
                w.trigger_action(0); return
    ok("list item " + prefix, False)
def field(label, value):
    for root in Window.children:
        for w in walk(root):
            if getattr(w, "label", None) == label:
                w.value = value; return
    ok("field " + label, False)
def close():
    for w in list(Window.children):
        if hasattr(w, "dismiss"): w.dismiss(animation=False)
def seed():
    r = DemoRobot(1000)
    now = time.time() - 3600
    for i, res in enumerate(["WIN", "LOSS", "WIN"]):
        t = Trade("EURUSD=X", "CALL", 1.08, 2.0, now + i * 300, now + i * 300 + 60, "ensemble", 70,
                  result=res, pnl=1.84 if res == "WIN" else -2.0, payout=0.92)
        r.history.append(t)
    r.balance = 1001.68
    robot_runner.write_state(app.data_dir, {"robot": r.to_dict(), "log": [], "settings": dict(app.settings)})
    app._poll_state(force=True)
    app.manual = []
    app.go("history")
    app._history_ui()
S = [(5, close), (5.2, lambda: app.set_language("ar")), (6, seed),
     (6.3, lambda: ok("empty state explains what to do", app.h_compare.startswith("سجّل"), app.h_compare)),
     (6.5, lambda: press(i18n.tr("Record my trade"))),
     (7, lambda: Window.screenshot(name=OUT + "pick.png")),
     (7.1, lambda: press_prefix(i18n.tr("CALL"))),            # newest robot trade (WIN)
     (7.6, lambda: (press(i18n.tr("LOSS")), field(i18n.tr("PAYOUT %"), "85"))),   # I entered late and lost
     (7.8, lambda: Window.screenshot(name=OUT + "form.png")),
     (7.9, lambda: press(i18n.tr("Save"))),
     (8.3, lambda: ok("copied trade recorded and linked", len(app.manual) == 1 and app.manual[0]["robot_ref"]
                     and app.manual[0]["result"] == "LOSS" and app.manual[0]["payout"] == 0.85, app.manual)),
     (8.4, lambda: ok("comparison shows copied result match", "نفس النتيجة بنسبة 0.0% أي 0 من 1" in app.h_compare, app.h_compare)),
     (8.5, lambda: press(i18n.tr("Record my trade"))),
     (9, lambda: press(i18n.tr("A trade of my own"), "title")),
     (9.5, lambda: (field(i18n.tr("ASSET"), "GBP/USD"), press(i18n.tr("PUT")), press(i18n.tr("WIN")), field(i18n.tr("AMOUNT ($)"), "5"))),
     (9.7, lambda: press(i18n.tr("Save"))),
     (10.2, lambda: ok("own trade recorded", len(app.manual) == 2 and app.manual[1]["robot_ref"] is None
                      and app.manual[1]["direction"] == "PUT" and app.manual[1]["pnl"] == 4.25, app.manual[-1])),
     (10.3, lambda: ok("own trades line + small-sample note", "صفقاتك الخاصة" in app.h_compare and "قليلة" in app.h_compare)),
     (10.4, lambda: Window.screenshot(name=OUT + "history.png")),
     (10.5, lambda: press(i18n.tr("Delete last"))),
     (10.8, lambda: ok("delete last", len(app.manual) == 1, len(app.manual))),
     (10.9, lambda: ok("journal saved", len(app.store.get("manual")["v"]) == 1)),
     (11, lambda: (open(OUT + "res.txt", "w").write("\n".join(" | ".join(r) for r in R)), print("results in", OUT), app.stop()))]
def safe(f, t):
    try: f()
    except Exception:
        import traceback; R.append(("FAIL", f"step {t}", traceback.format_exc()[-400:]))
Clock.schedule_once(lambda *_: [Clock.schedule_once(lambda dt, f=f, t=t: safe(f, t), t) for t, f in S], 0)
app.run()
