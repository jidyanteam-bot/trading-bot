"""The Binance connect form (Arabic): environment switch, Paste / Show buttons, key format hints, Enter key,
automatic connect when both keys are pasted, no retry loop on a wrong key, smart paste of both keys."""
import os, sys, tempfile, time, traceback
os.environ["KIVY_NO_ARGS"] = "1"
MOBILE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(MOBILE, "..", "tests")); sys.path.insert(0, MOBILE); os.chdir(MOBILE)
from kivy.config import Config
Config.set("graphics", "width", "400"); Config.set("graphics", "height", "860")
from fake_binance import FakeBinance
import binance_live
FB = FakeBinance(usdt=500.0, price=50000.0, key="A1b2" * 16, secret="Z9y8" * 16)
FB.delay = 0.3
FB_TEST = FakeBinance(usdt=1000.0, key="T" * 64, secret="t" * 64)      # Testnet knows other keys
binance_live.LIVE, binance_live.TESTNET = FB.url, FB_TEST.url
from kivy.base import ExceptionHandler, ExceptionManager
ERRORS = []
class Catch(ExceptionHandler):
    def handle_exception(self, e):
        ERRORS.append(traceback.format_exc()[-600:])
        return ExceptionManager.PASS
ExceptionManager.add_handler(Catch())
from kivy.core.clipboard import Clipboard
CLIP = {"v": ""}
Clipboard.paste = lambda: CLIP["v"]
from kivy.clock import Clock
from kivy.core.window import Window
import i18n, main

OUT = tempfile.mkdtemp(prefix="keyfields_") + "/"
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


def buttons(text):
    return [w for r in Window.children for w in walk(r)
            if getattr(w, "text", None) == text and hasattr(w, "trigger_action") and shown(w)]


def press(text, i=0):
    b = buttons(text)
    if len(b) <= i:
        ok("button exists: " + text, False)
        return
    b[i].trigger_action(0)


def paste(field_id):
    """The Paste button in the same row as that field."""
    row = app.ui.ids[field_id].parent
    b = next(w for w in row.children if getattr(w, "text", None) == T("Paste"))
    b.trigger_action(0)


def until(cond, limit=10):
    t0 = time.time()
    while not cond() and time.time() - t0 < limit:
        yield 0.05


def driver():
    yield 5
    for w in list(Window.children):
        if hasattr(w, "dismiss"):
            w.dismiss(animation=False)
    app.set_language("ar")
    yield 1
    app.go("account")
    yield 0.5
    ids = app.ui.ids
    ok("keyboard never covers the field (softinput below_target)", Window.softinput_mode == "below_target")
    ok("no autocorrect on key fields", not ids.live_key.keyboard_suggestions and not ids.live_secret.keyboard_suggestions)
    press(T("Live (real money)"))
    ok("environment switch → Live", app.live_testnet is False)
    press(T("Testnet (test money)"))
    ok("environment switch → Testnet", app.live_testnet is True)
    # Paste with an empty clipboard
    CLIP["v"] = ""
    paste("live_key")
    ok("paste with empty clipboard explains what to do", "الحافظة فارغة" in app.live_msg, app.live_msg)
    # half a key
    CLIP["v"] = FB.key[:30]
    paste("live_key")
    yield 0.1
    ok("partial key → hint with the count", "30" in app.live_key_hint and "@amber" in app.live_key_hint, app.live_key_hint)
    # key copied with spaces / line break
    CLIP["v"] = "  " + FB.key[:32] + "\n" + FB.key[32:] + " "
    paste("live_key")
    yield 0.1
    ok("key with spaces / line break → cleaned, format OK", ids.live_key.text == FB.key and "@green" in app.live_key_hint,
       app.live_key_hint)
    # Enter on key field moves to secret
    ids.live_key.dispatch("on_text_validate")
    yield 0.1
    ok("Enter on the key field moves to the secret field", ids.live_secret.focus)
    ids.live_secret.focus = False
    # wrong secret (valid format) → one automatic try, clear message, no loop
    n0 = len(FB.calls)
    CLIP["v"] = "Q" * 64
    paste("live_secret")
    yield from until(lambda: app.live_msg.startswith("[color=@red]"), 5)
    yield 2.5
    ok("wrong secret → automatic try once, clear message", not app.live_connected and "@red" in app.live_msg, app.live_msg)
    ok("no retry loop with the same wrong key", len(FB.calls) - n0 <= 3, len(FB.calls) - n0)
    Window.screenshot(name=OUT + "wrong.png")
    # Show / Hide
    press(T("Show"))
    ok("Show reveals the secret", ids.live_secret.password is False)
    press(T("Hide"))
    ok("Hide masks it again", ids.live_secret.password is True)
    # correct secret → connects by itself (no Connect press)
    CLIP["v"] = FB.secret
    t0 = time.time()
    paste("live_secret")
    yield from until(lambda: app.live_connected, 6)
    took = time.time() - t0
    ok(f"correct key pasted → connected automatically in {took:.2f}s", app.live_connected and took < 2, took)
    ok("real-account key pasted on Testnet → switched to Live automatically, clearly marked",
       app.live_testnet is False and "الحقيقي" in app.live_msg and "أموال حقيقية" in app.live_status, app.live_msg)
    ok("fields cleared and stored after connect", ids.live_key.text == "" and ids.live_secret.text == ""
       and main.secure_store.load(app.data_dir)["key"] == FB.key)
    yield 0.4
    Window.screenshot(name=OUT + "connected.png")
    # disconnect, then smart paste of both keys copied together
    app.live_disconnect()
    yield 0.3
    CLIP["v"] = f"API Key: {FB.key}\nSecret Key: {FB.secret}\n"
    paste("live_key")
    ok("both keys copied together → both fields filled", ids.live_key.text == FB.key and ids.live_secret.text == FB.secret)
    yield from until(lambda: app.live_connected, 6)
    ok("…and connected automatically", app.live_connected)
    # the Connect button still works by hand
    app.live_disconnect()
    yield 0.3
    ids.live_key.text, ids.live_secret.text = FB.key, FB.secret
    press(T("Connect"))
    yield from until(lambda: app.live_connected, 6)
    ok("Connect button works by hand", app.live_connected)
    # connection check report
    app.live_disconnect()
    yield 0.3
    ids.live_key.text, ids.live_secret.text = FB.key, "Q" * 64
    if app._auto_ev:
        app._auto_ev.cancel()
    press(T("Check connection"))
    yield from until(lambda: any("المفتاح السري لا يطابق" in getattr(w, "text", "") or "Signature" in getattr(w, "text", "")
                                 for r in Window.children for w in walk(r)), 15)
    rep = " ".join(getattr(w, "text", "") for r in Window.children for w in walk(r) if hasattr(w, "dismiss") or True)
    ok("connection check pinpoints the wrong secret", "انسخ المفتاح السري" in rep or "secret" in rep.lower(), "")
    Window.screenshot(name=OUT + "check.png")
    for w in list(Window.children):
        if hasattr(w, "dismiss"):
            w.dismiss(animation=False)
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
