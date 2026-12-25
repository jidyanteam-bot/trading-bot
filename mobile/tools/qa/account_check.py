"""Accounts tab end to end (Arabic): Binance speed and correctness against a mock with 0.3 s latency per request,
and the Pocket Option link (validation, link, open, match robot, balance from recorded trades, unlink)."""
import os, sys, tempfile, time, traceback
os.environ["KIVY_NO_ARGS"] = "1"
MOBILE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(MOBILE, "..", "tests")); sys.path.insert(0, MOBILE); os.chdir(MOBILE)
from kivy.config import Config
Config.set("graphics", "width", "400"); Config.set("graphics", "height", "860")
from fake_binance import FakeBinance
import binance_live
FB = FakeBinance(usdt=500.0, price=50000.0)
FB.delay = 0.3
binance_live.TESTNET = FB.url
import webbrowser
OPENED = []
webbrowser.open = lambda url, *a, **k: OPENED.append(url)
from kivy.base import ExceptionHandler, ExceptionManager
ERRORS = []
class Catch(ExceptionHandler):
    def handle_exception(self, e):
        ERRORS.append(traceback.format_exc()[-600:])
        return ExceptionManager.PASS
ExceptionManager.add_handler(Catch())
from kivy.clock import Clock
from kivy.core.window import Window
import i18n, main
from robot import Trade

OUT = tempfile.mkdtemp(prefix="account_check_") + "/"
app = main.SignalsApp()
R = []
T = i18n.tr


def ok(n, c, x=""):
    R.append(("PASS" if c else "FAIL", n, str(x)[:180]))


def walk(w):
    yield w
    for c in list(w.children):
        yield from walk(c)


def shown(w):
    while w is not None:
        if getattr(w, "opacity", 1) == 0 or getattr(w, "disabled", False) or getattr(w, "height", 1) <= 0:
            return False
        w = w.parent if w.parent is not w else None
    return True


def find(text, root=None):
    roots = [root] if root else list(Window.children)
    for r in roots:
        for w in walk(r):
            if getattr(w, "text", None) == text and hasattr(w, "trigger_action") and shown(w):
                return w


def press(text, root=None):
    w = find(text, root)
    if w is None:
        ok("button exists: " + text, False)
        return False
    w.trigger_action(0)
    return True


def popup():
    return next((w for w in Window.children if hasattr(w, "dismiss")), None)


def wait_until(cond, limit=15):
    t0 = time.time()
    while not cond() and time.time() - t0 < limit:
        yield 0.05
    return time.time() - t0


def driver():
    yield 5
    for w in list(Window.children):
        if hasattr(w, "dismiss"):
            w.dismiss(animation=False)
    app.set_language("ar")
    yield 1
    app.go("account")
    yield 0.6
    ok("accounts tab opens on Binance", app.acct_tab == "binance" and find(T("Connect")) is not None)
    # ---------------- Binance: connect speed
    ids = app.ui.ids
    ids.live_key.text, ids.live_secret.text = FB.key, FB.secret
    n0, t0 = len(FB.calls), time.time()
    press(T("Connect"))
    yield 0.05
    ok("connect button shows progress", find(T("Connecting…")) is not None or app.live_busy)
    yield from wait_until(lambda: app.live_connected)
    took = time.time() - t0
    ok(f"connected in {took:.2f}s with 0.3s latency per request (≤ 1.2s)", app.live_connected and took <= 1.2, took)
    ok(f"connect uses {len(FB.calls) - n0} requests in parallel, balances and orders already shown",
       "USDT" in app.live_balances and app.live_orders != "", app.live_orders)
    yield 0.5
    Window.screenshot(name=OUT + "binance.png")
    t0 = time.time()
    press(T("Refresh"))
    yield 0.05
    ok("refresh button shows progress", find(T("Refreshing…")) is not None)
    yield from wait_until(lambda: not app.live_refreshing)
    took = time.time() - t0
    ok(f"refresh in {took:.2f}s (≤ 0.8s)", took <= 0.8, took)
    n0 = len(FB.calls)
    for _ in range(10):
        app.live_refresh()
    yield from wait_until(lambda: not app.live_refreshing)
    ok("10 rapid refresh taps → one refresh", len(FB.calls) - n0 <= 2, len(FB.calls) - n0)
    # buttons of the hidden tab cannot be pressed
    app.acct_tab = "pocket"
    yield 0.4
    ok("Binance buttons hidden on the Pocket tab", find(T("Refresh")) is None and find(T("Save and link")) is not None)
    # ---------------- Pocket Option link: validation
    for bal, amt, host, expect in [("abc", "2", "pocketoption.com", "رصيدك"), ("100", "0.5", "pocketoption.com", "1$"),
                                   ("10", "20", "pocketoption.com", "أكبر من رصيدك"), ("100", "2", "not a host", "عنوان")]:
        app.po_balance, app.po_amount, app.po_host = bal, amt, host
        press(T("Save and link"))
        yield 0.2
        ok(f"pocket refuses balance={bal!r} amount={amt!r} host={host!r}", not app.po_linked and expect in app.po_msg, app.po_msg)
    app.po_balance, app.po_amount, app.po_host = "250,50", "5", "https://pocketoption.com/en/cabinet/"
    press(T("Save and link"))
    yield 0.4
    ok("pocket links (decimal comma, pasted URL cleaned)", app.po_linked and app.po_host == "pocketoption.com"
       and "250.50" in app.po_status and app.r_amount == "5", app.po_status)
    ok("account tab marker shows link", "•" in find("Pocket Option •").text if find("Pocket Option •") else False)
    Window.screenshot(name=OUT + "pocket.png")
    press(T("Open Pocket Option"))
    ok("opens the demo trading page", OPENED and OPENED[-1].endswith("/en/cabinet/demo-quick-high-low/"), OPENED[-1:])
    app.po_type = "real"
    press(T("Save changes"))
    yield 0.2
    press(T("Open Pocket Option"))
    ok("real account opens the real trading page", OPENED[-1] == "https://pocketoption.com/en/cabinet/quick-high-low/", OPENED[-1])
    app.po_type = "demo"
    press(T("Save changes"))
    yield 0.2
    # match robot
    press(T("Match demo robot"))
    yield 0.4
    p = popup()
    ok("match robot asks first", p is not None)
    press(T("Reset"), p)
    yield 1.5
    ok("demo robot balance = linked balance", abs(app.robot.balance - 250.5) < 0.01, app.robot.balance)
    # recorded trade updates the linked balance, undo restores it
    t = Trade("EURUSD=X", "CALL", 1.08, 5.0, time.time() - 300, time.time() - 240, "ensemble", 70,
              result="WIN", pnl=4.6, payout=0.92)
    app.robot.history.append(t)
    app._manual_form(t)
    yield 0.4
    press(T("Save"), popup())
    yield 0.4
    ok("recorded WIN adds to the linked balance", "255.10" in app.po_status, app.po_status)
    app.go("history")
    yield 0.3
    press(T("Delete last"))
    yield 0.3
    ok("delete last restores the balance", "250.50" in app.po_status, app.po_status)
    app.go("account")
    yield 0.4
    press(T("Unlink Pocket Option"))
    yield 0.4
    ok("unlink asks first", popup() is not None and app.po_linked)
    press(T("Unlink"), popup())
    yield 0.4
    ok("unlinked, URL back to default", not app.po_linked and "pocket_url" not in app.settings, app.po_msg)
    app.acct_tab = "binance"
    yield 0.4
    ok("Binance still connected after Pocket changes", app.live_connected and find(T("Refresh")) is not None)
    ok("no exception", not ERRORS, ERRORS[:2])
    with open(OUT + "res.txt", "w") as f:
        f.write("\n".join(" | ".join(r) for r in R))
    print("results in", OUT)
    app.stop()


gen = driver()


def step(dt):
    try:
        Clock.schedule_once(step, next(gen))
    except StopIteration:
        pass
    except Exception:
        R.append(("FAIL", "driver", traceback.format_exc()[-800:]))
        with open(OUT + "res.txt", "w") as f:
            f.write("\n".join(" | ".join(r) for r in R))
        print("results in", OUT)
        app.stop()


Clock.schedule_once(step, 0)
app.run()
