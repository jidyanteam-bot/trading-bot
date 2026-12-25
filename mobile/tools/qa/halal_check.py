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


def items_of(pop):
    return [w for w in walk(pop) if hasattr(w, "subtitle") and hasattr(w, "trigger_action")]


def save_settings(halal=None, pocket_assets=None, binance=None):
    t0 = time.time()
    app.open_settings_popup()
    pop = popup()
    if halal is not None:
        next(w for w in walk(pop) if getattr(w, "group", None) == "set_halal"
             and getattr(w, "text", None) == T("On" if halal else "Off")).trigger_action(0)
    fields = [w for w in walk(pop) if hasattr(w, "value") and hasattr(w, "label")]
    for f in fields:
        if pocket_assets is not None and f.label == T("POCKET ASSETS / ROBOT WATCHLIST"):
            f.value = pocket_assets
        if binance is not None and f.label == T("BINANCE SYMBOLS"):
            f.value = binance
    next(w for w in walk(pop) if getattr(w, "text", None) == T("Save")).trigger_action(0)
    return time.time() - t0


def driver():
    import webbrowser
    opened = []
    webbrowser.open = lambda url, *a, **k: opened.append(url) or True
    yield 5
    close()
    app.set_language("ar")
    yield 1
    app.settings["pocket_assets"] = "BTC/USDT, EURUSD=X, ^GSPC, DOGE/USDT, GC=F"
    app.set_robot_asset("^GSPC")
    app.c_symbol = "DOGE/USDT"
    # 1. switch on from Settings
    app.open_settings_popup()
    yield 0.6
    pop = popup()
    seg = [w for w in walk(pop) if getattr(w, "group", None) == "set_halal"]
    note = [w for w in walk(pop) if "وضع الحلال: أصول السوق الحقيقي" in getattr(w, "text", "")]
    ok("settings: halal switch (On / Off) and its note", len(seg) == 2 and note)
    ok("note fully visible (wraps, not cut)", note and note[0].texture_size[1] <= note[0].height + 2 and
       note[0].texture_size[0] <= note[0].width + 2, (note[0].texture_size, note[0].size) if note else "")
    close()
    took = save_settings(halal=True)
    yield 1
    ok(f"switching on and saving is instant ({took:.2f}s)", took < 0.6, took)
    ok("watchlist: index and meme coin removed, halal kept", app.settings["pocket_assets"] == "BTC/USDT, EURUSD=X, GC=F",
       app.settings["pocket_assets"])
    rem = popup()
    ok("you are told what was removed", rem and "S&P 500" in " ".join(getattr(w, "text", "") for w in walk(rem))
       and T("Dogecoin") in " ".join(getattr(w, "text", "") for w in walk(rem)))
    Window.screenshot(name=OUT + "removed.png")
    if rem:
        next(w for w in walk(rem) if getattr(w, "text", None) == T("OK")).trigger_action(0)
        yield 0.3
    ok("OK closes the notice", popup() is None)
    ok("robot asset S&P 500 → Auto", app.r_asset == "AUTO", app.r_asset)
    ok("chart moved off Dogecoin to a halal asset", pocket.is_halal(app.c_symbol), app.c_symbol)
    ok("Binance list keeps halal crypto only", all(pocket.is_halal(x) for x in app.symbols("binance")), app.symbols("binance"))
    ok("saved to storage (survives a restart)", app.store.get("settings")["v"]["halal"] is True)
    # 2. typing in the Settings fields while on
    save_settings(pocket_assets="gc=f, AAPL, xauusd, EURUSD=X, gc=f", binance="DOGE/USDT, sol/usdt")
    yield 1
    ok("typed field: lower-case halal symbols fixed, duplicates and non-halal dropped",
       app.settings["pocket_assets"] == "GC=F, EURUSD=X", app.settings["pocket_assets"])
    ok("typed Binance field: DOGE dropped, SOL kept", app.settings["binance_symbols"] == "SOL/USDT", app.settings["binance_symbols"])
    ok("notice names AAPL / xauusd / DOGE", popup() and all(x in " ".join(getattr(w, "text", "") for w in walk(popup()))
                                                          for x in ("AAPL", "xauusd", T("Dogecoin"))))
    close()
    save_settings(pocket_assets="AAPL, ^NDX")
    yield 1
    ok("only non-halal typed → safe default list", app.settings["pocket_assets"] == pocket.HALAL_DEFAULT, app.settings["pocket_assets"])
    close()
    save_settings()
    yield 0.8
    ok("saving with nothing to remove: no notice", popup() is None)
    # 3. asset picker (chart)
    t0 = time.time()
    app.open_asset_picker("chart")
    yield 0.5
    pop = popup()
    ok(f"chart picker opens fast ({time.time() - t0 - 0.5:.2f}s) with the {len(pocket.HALAL)} halal assets",
       len(items_of(pop)) == len(pocket.HALAL), len(items_of(pop)))
    search = next(w for w in walk(pop) if hasattr(w, "hint_text") and hasattr(w, "insert_text"))
    found = {}
    for q in ("XAUUSD", "ذهب", "UKBrent", "EURUSD", "BTCUSD", "فضة", "S&P", "DOGE"):
        search.text = q
        yield 0.15
        found[q] = [w.title for w in items_of(pop)] or [w.title for w in walk(pop) if getattr(w, "title", "") == T("Not in the halal list")]
    ok("search by Pocket names: XAUUSD, UKBrent, EURUSD, BTCUSD", found["XAUUSD"] == [T("Gold")] and found["UKBrent"] == [T("Brent Oil")]
       and found["EURUSD"] == ["EUR/USD"] and found["BTCUSD"] == [T("Bitcoin")], found)
    ok("search in Arabic: ذهب, فضة", found["ذهب"] == [T("Gold")] and found["فضة"] == [T("Silver")], found)
    ok("S&P / DOGE → 'not in the halal list'", found["S&P"] == [T("Not in the halal list")] == found["DOGE"], found)
    search.text = "silver"
    yield 0.2
    items_of(pop)[0].trigger_action(0)
    t0 = time.time()
    while time.time() - t0 < 20 and (app._chart_busy or app.chart.bars is None):
        yield 0.3
    app.go("chart")
    yield 1
    ok(f"silver chart loads with live data ({time.time() - t0:.1f}s)", app.c_symbol == "SI=F" and app.chart.bars is not None,
       app.chart.message)
    Window.screenshot(name=OUT + "chart.png")
    # 4. robot picker + start / stop
    app.go("robot")
    app.open_asset_picker("robot")
    yield 0.5
    pop = popup()
    its = items_of(pop)
    ok("robot picker: Auto + halal assets", its and T("Auto selection") in [w.title for w in its] and len(its) == len(pocket.HALAL) + 1, len(its))
    next(w for w in its if w.title == T("Gold")).trigger_action(0)
    yield 0.4
    ok("robot asset → gold", app.r_asset == "GC=F" and popup() is None, app.r_asset)
    app.r_asset = "DOGE/USDT"
    app.robot_start()
    yield 0.3
    ok("robot refuses non-halal (if set some other way)", not app.r_running and "حلال" in app.r_test, app.r_test)
    app.set_robot_asset("AUTO")
    # 5. signals: Pocket, card button, Binance tab
    app.go("signals")
    app.set_market("pocket")
    t0 = time.time()
    while time.time() - t0 < 25 and (app.busy or not app.results):
        yield 0.3
    syms = {r.get("symbol") for r in app.results}
    ok(f"Pocket signals: halal only, live data ({time.time() - t0:.1f}s)", syms and syms <= pocket.HALAL_SET and
       not any("error" in r for r in app.results), (syms, [r.get("error") for r in app.results if "error" in r][:2]))
    yield 0.6
    cards = [w for w in walk(app.ui) if hasattr(w, "symbol") and hasattr(w, "conf")]
    ok("cards show the Pocket name and 'without OTC'", cards and all(c.title == pocket.name(c.symbol) and "OTC" in c.name
                                                                   for c in cards), [(c.title, c.name) for c in cards][:3])
    Window.screenshot(name=OUT + "signals.png")
    btn = next((w for c in cards for w in walk(c) if c.action and getattr(w, "text", "") == c.action
                and hasattr(w, "trigger_action")), None)
    if btn:
        btn.trigger_action(0)
    else:                                       # no CALL/PUT right now: the same action the button runs
        app.card_action(app.results[0]["symbol"])
    yield 0.5
    from kivy.core.clipboard import Clipboard
    ok("card action copies the signal and opens Pocket Option", opened and Clipboard.paste(), (opened[:1], Clipboard.paste()[:60]))
    app.set_market("binance")
    t0 = time.time()
    yield 0.5
    while time.time() - t0 < 25 and (app.busy or not app.results):
        yield 0.3
    syms = {r.get("symbol") for r in app.results}
    ok("Binance signals: halal crypto only", syms and syms <= pocket.HALAL_SET and all("/" in x for x in syms), syms)
    app.set_market("pocket")
    # 6. English UI keeps halal mode
    app.set_language("en")
    yield 1
    app.open_asset_picker("chart")
    yield 0.4
    ok("English UI: still the halal list", len(items_of(popup())) == len(pocket.HALAL))
    close()
    app.set_language("ar")
    yield 1
    # 7. switch off
    save_settings(halal=False)
    yield 1
    app.open_asset_picker("chart")
    yield 0.4
    ok("halal off: full asset list back", not app.settings["halal"] and len(items_of(popup())) == len(main.UNIVERSE))
    close()
    app.robot_start()
    yield 0.3
    app.robot_stop() if app.r_running else None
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
