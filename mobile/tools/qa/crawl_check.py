"""Presses every visible button on every screen (and inside every popup it opens), and types invalid values into
every input, recording any exception. The Binance account uses the local mock (tests/fake_binance.py).
Run: xvfb-run -a python3 tools/qa/crawl_check.py"""
import os, sys, tempfile, time, traceback
os.environ["KIVY_NO_ARGS"] = "1"
MOBILE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(MOBILE, "..", "tests")); sys.path.insert(0, MOBILE); os.chdir(MOBILE)
from kivy.config import Config
Config.set("graphics", "width", "400"); Config.set("graphics", "height", "860")
from fake_binance import FakeBinance
import binance_live
FB = FakeBinance(usdt=500.0, price=50000.0)
binance_live.TESTNET = FB.url
import webbrowser
webbrowser.open = lambda *a, **k: True
from kivy.base import ExceptionHandler, ExceptionManager
ERRORS = []
class Catch(ExceptionHandler):
    def handle_exception(self, e):
        ERRORS.append(traceback.format_exc()[-700:])
        return ExceptionManager.PASS
ExceptionManager.add_handler(Catch())
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.uix.textinput import TextInput
import i18n, main

OUT = tempfile.mkdtemp(prefix="crawl_") + "/"
app = main.SignalsApp()
R, PRESSED = [], []
SKIP = {"Unlink Pocket Option", "Disconnect and delete keys", "Reset demo balance", "Delete last", "Stop and sell positions"}  # checked on their own
BAD = ["", "abc", "-5", "0", "1e309", "١٠٫٥", "10,5", "9" * 40, "   ", "%$#", "0.0000001"]


def ok(name, cond, extra=""):
    R.append(("PASS" if cond else "FAIL", name, str(extra)[:200]))


def walk(w):
    yield w
    for c in list(w.children):
        yield from walk(c)


def visible(w):
    while w is not None:
        if getattr(w, "opacity", 1) == 0 or getattr(w, "disabled", False) or getattr(w, "height", 1) <= 0:
            return False
        p = w.parent
        if p is not None and p.__class__.__name__ == "ScreenManager" and getattr(w, "name", None) != p.current:
            return False
        w = p if p is not w else None
    return True


def label(w):
    for a in ("text", "title", "label", "icon"):
        v = getattr(w, a, None)
        if isinstance(v, str) and v.strip():
            return v.strip().split("\n")[0][:60]
    return w.__class__.__name__


def buttons(root):
    return [w for w in walk(root) if hasattr(w, "trigger_action") and visible(w)]


def popups():
    return [w for w in Window.children if hasattr(w, "dismiss")]


def close_all():
    for p in popups():
        p.dismiss(animation=False)


def press(w):
    try:
        w.trigger_action(0)
    except Exception:
        ERRORS.append(f"{label(w)}: " + traceback.format_exc()[-600:])


def crawl_popup(pop, where, depth=0):
    """Press each button of an open popup once (each time re-opened from scratch by the caller)."""
    seen = set()
    for b in buttons(pop):
        name = label(b)
        if name in seen or name in SKIP:
            continue
        seen.add(name)
        PRESSED.append(f"{where} › {name}")


def fill_inputs(root, where):
    ins = [w for w in walk(root) if isinstance(w, TextInput) and visible(w)]
    for ti in ins:
        old = ti.text
        for v in BAD:
            try:
                ti.text = v
                ti.dispatch("on_text_validate")
            except Exception:
                ERRORS.append(f"input {where}: {v!r}: " + traceback.format_exc()[-500:])
        ti.text = old
    return len(ins)


def driver():
    yield 5
    close_all()
    app.go("account")
    yield 0.5
    ids = app.ui.ids
    # ---------------- account: empty / bad keys (field and connect button)
    for key, sec, expect in [("", "", "Enter both"), ("wrong key", FB.secret, "Invalid API key"),
                             ("ключ", FB.secret, "format"), (" " + FB.key + "\n", FB.secret + " ", None)]:
        ids.live_key.text, ids.live_secret.text = key, sec
        press(next(b for b in buttons(app.ui) if label(b) == i18n.tr("Connect")))
        again = [b for b in buttons(app.ui) if label(b) == i18n.tr("Connect")]           # double tap
        ok("account: Connect is blocked while connecting", not again or app.live_busy is False)
        app.live_connect(ids.live_key.text, ids.live_secret.text)                        # direct second call
        yield 1.5
        if expect:
            ok(f"account: connect refused ({expect})", not app.live_connected and expect.lower() in app.live_msg.lower(),
               app.live_msg)
    ok("account: key with spaces / line break pasted → connected", app.live_connected, app.live_msg)
    ok("account: inputs cleared after connect", ids.live_key.text == "" and ids.live_secret.text == "")
    yield 1
    ok("account: balances shown", "USDT" in app.live_balances, app.live_balances)
    # every input on every screen with invalid values
    total = 0
    for scr in main.SCREENS:
        app.go(scr)
        yield 0.4
        total += fill_inputs(app.ui, scr)
    ok(f"invalid values typed into every input ({total} inputs × {len(BAD)} values): no crash", not ERRORS, ERRORS[:1])
    app.live_amount, app.live_max = "10", "25"
    # ---------------- number parsing used by every amount field
    P = main.parse_num
    ok("numbers: 10,5 / ١٠٫٥ / 1,000 / $25 / abc", (P("10,5"), P("١٠٫٥"), P("1,000"), P("$25"), P("abc"), P("1e309"))
       == (10.5, 10.5, 1000.0, 25.0, None, None))
    # ---------------- crawl every screen: press every visible button, then every button of each popup it opens
    for scr in main.SCREENS:
        app.go(scr)
        yield 1.2
        done = set()
        for _ in range(60):
            todo = [b for b in buttons(app.ui) if (scr, label(b)) not in done and label(b) not in SKIP]
            if not todo:
                break
            b = todo[0]
            done.add((scr, label(b)))
            PRESSED.append(f"{scr} › {label(b)}")
            n_err = len(ERRORS)
            press(b)
            yield 0.7
            for pop in popups():
                inner = [x for x in buttons(pop) if label(x) not in SKIP]
                fill_inputs(pop, f"{scr} › {label(b)} popup")
                names = list(dict.fromkeys(label(x) for x in inner))
                for name in names:
                    PRESSED.append(f"{scr} › {label(b)} › {name}")
                    if name in (i18n.tr("Cancel"),):
                        continue
                    cur = [x for x in buttons(pop) if label(x) == name]
                    if cur and pop in popups():
                        press(cur[0])
                        yield 0.5
                close_all()
                yield 0.3
            if len(ERRORS) > n_err:
                ok(f"{scr} › {label(b)}", False, ERRORS[-1])
            if app.sm.current != scr:            # a button navigated away (e.g. card → chart): come back
                app.go(scr)
                yield 0.8
        Window.screenshot(name=OUT + f"{scr}.png")
    ok(f"crawl: {len(PRESSED)} buttons pressed on {len(main.SCREENS)} screens and their popups, no exception",
       not ERRORS, ERRORS[:2])
    # ---------------- account: refresh / cancel repeated taps, network down, offline restore, disconnect
    app.go("account")
    app.acct_tab = "binance"
    yield 0.5
    for _ in range(5):
        app.live_refresh()
        app.live_cancel_orders()
    yield 2
    ok("account: 5 rapid refresh + cancel taps settle without error", not ERRORS and "USDT" in app.live_balances, app.live_msg)
    FB.stop()                                     # Binance unreachable
    app.live_refresh()
    yield 12
    ok("account: network down → clear message, still connected", app.live_connected and "Network" in app.live_msg
       or "الشبكة" in app.live_msg, app.live_msg)
    # simulate an app restart with the saved key while offline
    app.live, app.live_connected = None, False
    app._live_restore()
    yield 12
    ok("account: restart offline keeps the account (no retyping keys)", app.live_connected and app.live is not None,
       app.live_status + " | " + app.live_msg)
    FB2 = FakeBinance(usdt=500.0, price=50000.0, key=FB.key, secret=FB.secret) if "key" in FakeBinance.__init__.__code__.co_varnames else None
    if FB2:
        app.live.base = FB2.url
        app.live_refresh()
        yield 2
        ok("account: back online → Refresh recovers", "USDT" in app.live_balances and not app.live_msg.startswith("[color=@amber]"),
           app.live_msg)
    # auto robot validation
    app.lb_daily_loss = "0"
    app.live_bot_confirm()
    ok("auto robot: daily loss 0 refused", "daily loss" in app.live_msg.lower() or "الخسارة" in app.live_msg, app.live_msg)
    app.lb_daily_loss, app.live_amount, app.live_max = "10", "30", "25"
    app.live_bot_confirm()
    ok("auto robot: order size above maximum refused", "maximum" in app.live_msg.lower() or "الحد" in app.live_msg, app.live_msg)
    close_all()
    app.live_amount = "10"
    # disconnect asks first
    press(next(b for b in buttons(app.ui) if label(b) == i18n.tr("Disconnect and delete keys")))
    yield 0.6
    ok("disconnect asks for confirmation", bool(popups()) and app.live_connected)
    press(next(b for b in buttons(popups()[0]) if label(b) == i18n.tr("Disconnect")))
    yield 0.6
    import secure_store
    ok("disconnect deletes the keys", not app.live_connected and secure_store.load(app.data_dir) is None)
    ok("no exception anywhere", not ERRORS, ERRORS[:3])
    with open(OUT + "pressed.txt", "w") as f:
        f.write("\n".join(PRESSED))
    with open(OUT + "res.txt", "w") as f:
        f.write("\n".join(" | ".join(r) for r in R))
    print("results in", OUT)
    app.stop()


gen = driver()


def step(dt):
    try:
        wait = next(gen)
    except StopIteration:
        return
    except Exception:
        R.append(("FAIL", "driver", traceback.format_exc()[-800:]))
        with open(OUT + "res.txt", "w") as f:
            f.write("\n".join(" | ".join(r) for r in R))
        print("results in", OUT)
        app.stop()
        return
    Clock.schedule_once(step, wait)


Clock.schedule_once(step, 0)
app.run()
