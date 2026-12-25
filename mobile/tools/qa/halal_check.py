"""Halal mode through the real UI (Arabic): switch on in Settings, filtered watchlists, asset picker, live signals
on real-market halal assets, robot guard, switch off."""
import os, sys, tempfile, time, traceback
os.environ["KIVY_NO_ARGS"] = "1"
MOBILE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, MOBILE); os.chdir(MOBILE)
from kivy.config import Config
Config.set("graphics", "width", "400"); Config.set("graphics", "height", "860")
from kivy.base import ExceptionHandler, ExceptionManager
ERRORS = []
class Catch(ExceptionHandler):
    def handle_exception(self, e):
        ERRORS.append(traceback.format_exc()[-600:])
        return ExceptionManager.PASS
ExceptionManager.add_handler(Catch())
from kivy.clock import Clock
from kivy.core.window import Window
import i18n, main, pocket

OUT = tempfile.mkdtemp(prefix="halal_") + "/"
app = main.SignalsApp()
R = []
T = i18n.tr


def ok(n, c, x=""):
    R.append(("PASS" if c else "FAIL", n, str(x)[:200]))


def walk(w):
    yield w
    for c in list(w.children):
        yield from walk(c)


def popup():
    return next((w for w in Window.children if hasattr(w, "dismiss")), None)


def close():
    for w in list(Window.children):
        if hasattr(w, "dismiss"):
            w.dismiss(animation=False)


def driver():
    yield 5
    close()
    app.set_language("ar")
    yield 1
    app.settings["pocket_assets"] = "BTC/USDT, EURUSD=X, ^GSPC, DOGE/USDT, GC=F"
    app.set_robot_asset("^GSPC")
    app.open_settings_popup()
    yield 0.6
    seg = [w for w in walk(popup()) if getattr(w, "group", None) == "set_halal" and getattr(w, "text", None) == T("On")]
    ok("settings has the halal switch and its note", bool(seg) and any(
        "وضع الحلال" in getattr(w, "text", "") for w in walk(popup())))
    seg[0].trigger_action(0)
    Window.screenshot(name=OUT + "settings.png")
    next(w for w in walk(popup()) if getattr(w, "text", None) == T("Save")).trigger_action(0)
    yield 1
    ok("halal on: index and meme coin removed from the watchlist", app.settings["halal"] and
       app.settings["pocket_assets"] == "BTC/USDT, EURUSD=X, GC=F", app.settings["pocket_assets"])
    ok("robot asset switched from S&P 500 to Auto", app.r_asset == "AUTO", app.r_asset)
    ok("Binance list keeps only halal crypto", all(pocket.is_halal(x) for x in app.symbols("binance")), app.symbols("binance"))
    app.open_asset_picker("chart")
    yield 0.6
    items = [w for w in walk(popup()) if hasattr(w, "subtitle") and hasattr(w, "trigger_action")]
    ok(f"asset picker lists the {len(pocket.HALAL)} halal assets only", len(items) == len(pocket.HALAL), len(items))
    Window.screenshot(name=OUT + "picker.png")
    search = next(w for w in walk(popup()) if hasattr(w, "hint_text") and hasattr(w, "insert_text"))
    search.text = "S&P"
    yield 0.4
    ok("searching an index explains halal mode", any(getattr(w, "title", "") == T("Not in the halal list")
                                                   for w in walk(popup())))
    search.text = "فضة" if False else "silver"
    yield 0.4
    ok("search finds silver", any(getattr(w, "title", "") == T("Silver") for w in walk(popup())))
    close()
    # live signals on real-market halal assets
    app.set_market("pocket")
    t0 = time.time()
    while time.time() - t0 < 25 and (app.busy or not app.results):
        yield 0.3
    syms = {r.get("symbol") for r in app.results}
    ok("Pocket signals come only from halal assets", syms and syms <= pocket.HALAL_SET, syms)
    ok("live data for forex, gold and crypto", {"EURUSD=X", "GC=F", "BTC/USDT"} <= syms and
       not any("error" in r for r in app.results), [r.get("error") for r in app.results if "error" in r][:2])
    yield 0.5
    Window.screenshot(name=OUT + "signals.png")
    # robot guard
    app.go("robot")
    app.r_asset = "^GSPC"
    app.robot_start()
    ok("robot refuses a non-halal asset", not app.r_running and "حلال" in app.r_test, app.r_test)
    app.set_robot_asset("AUTO")
    # switch off
    app.open_settings_popup()
    yield 0.6
    next(w for w in walk(popup()) if getattr(w, "group", None) == "set_halal" and getattr(w, "text", None) == T("Off")).trigger_action(0)
    next(w for w in walk(popup()) if getattr(w, "text", None) == T("Save")).trigger_action(0)
    yield 1
    ok("halal off: full asset list back", not app.settings["halal"] and len(main.UNIVERSE) > len(pocket.HALAL))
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
