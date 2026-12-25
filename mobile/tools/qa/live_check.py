"""Real-account flow against a local mock Binance (tests/fake_binance.py): connect, buy, sell, limits, Pocket, disconnect."""
import os, sys, re, time
os.environ["KIVY_NO_ARGS"] = "1"
MOBILE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(MOBILE, "..", "tests")); sys.path.insert(0, MOBILE); os.chdir(MOBILE)
from kivy.config import Config
Config.set("graphics", "width", "400"); Config.set("graphics", "height", "860")
from fake_binance import FakeBinance
import binance_live
FB = FakeBinance(usdt=100.0, price=50000.0)
binance_live.TESTNET = FB.url
import webbrowser
OPENED = []
webbrowser.open = lambda u: OPENED.append(u)
import i18n
MISS = set(); _tr = i18n.tr
def tr(text, **kw):
    out = _tr(text, **kw)
    if i18n.LANG == "ar" and text and out == (text.format(**kw) if kw else text) and re.search("[a-z]{3}", text): MISS.add(text)
    return out
i18n.tr = tr
from kivy.clock import Clock
from kivy.core.window import Window
import main
import tempfile
OUT = tempfile.mkdtemp(prefix="live_check_") + "/"
print("results in", OUT)
app = main.SignalsApp()
R = []
def ok(n, c, x=""): R.append(("PASS" if c else "FAIL", n, str(x)[:120]))
def walk(w):
    yield w
    for c in w.children: yield from walk(c)
def find(text, attr="text"):
    for root in Window.children:
        for w in walk(root):
            if getattr(w, attr, None) == text and hasattr(w, "trigger_action"): return w
def press(text, attr="text"):
    w = find(text, attr)
    if w is None: ok("control exists: " + text, False); return
    w.trigger_action(0)
def close():
    for w in list(Window.children):
        if hasattr(w, "dismiss"): w.dismiss(animation=False)
def shot(n): Window.screenshot(name=OUT + n + ".png")
def fake_signal(side):
    price = FB.price
    app.market = "binance"
    app.results = [{"symbol": "BTC/USDT", "side": side, "price": price, "confidence": 80, "score": 0.6 if side == "BUY" else -0.6,
                    "regime": "trend", "stop": price * 0.98, "target": price * 1.04, "atr": 100.0, "notes": [], "reasons": ["EMA golden cross"]}]
    app._render()
def card():
    return app.ui.ids.cards.children[0]
def type_keys():
    app.ui.ids.live_key.text = FB.key
    app.ui.ids.live_secret.text = FB.secret
S = [
 (6, close), (6.2, lambda: app.set_language("ar")), (7.5, lambda: app.go("account")), (8.2, lambda: shot("a_account_ar")),
 (8.3, lambda: (app.ui.ids.live_key.__setattr__("text", "bad"), app.ui.ids.live_secret.__setattr__("text", FB.secret))),
 (8.4, lambda: press(i18n.tr("Connect"))),
 (10, lambda: ok("wrong key is refused with a message", not app.live_connected and app.live_msg, app.live_msg)),
 (10.1, type_keys), (10.2, lambda: press(i18n.tr("Connect"))),
 (12, lambda: ok("connect with valid key", app.live_connected and "USDT" in app.live_balances, app.live_balances.split("\n")[0])),
 (12.1, lambda: ok("keys cleared from the form and stored", app.ui.ids.live_secret.text == "" and main.secure_store.load(app.data_dir) is not None)),
 (13, lambda: shot("b_connected_ar")),
 (13.2, lambda: (app.go("signals"), fake_signal("BUY"))),
 (13.5, lambda: ok("BUY card shows Binance buy button", "BTC" in card().action, card().action)),
 (13.6, lambda: shot("c_card_buy_ar")),
 (13.8, lambda: card().ids.act.trigger_action(0)),
 (14.5, lambda: shot("d_confirm_ar")),
 (14.6, lambda: press(i18n.tr("Buy now"))),
 (16.5, lambda: ok("buy executed with stop/target OCO", len(FB.lists) == 1 and len(FB.orders) == 2, app.live_msg)),
 (16.6, lambda: shot("e_result_ar")), (16.8, close),
 (17, lambda: (fake_signal("SELL"),)),
 (17.2, lambda: ok("SELL card shows sell button", "BTC" in card().action, card().action)),
 (17.3, lambda: card().ids.act.trigger_action(0)), (18, lambda: press(i18n.tr("Sell now"))),
 (20, lambda: ok("sell cancels OCO then sells", not FB.orders and FB.bal["BTC"][0] < 1e-5, app.live_msg)), (20.1, close),
 (20.3, lambda: setattr(app, "live_max", "5")), (20.4, lambda: fake_signal("BUY")), (20.5, lambda: card().ids.act.trigger_action(0)),
 (21, lambda: press(i18n.tr("Buy now"))),
 (23, lambda: ok("order above max-per-order refused", len(FB.lists) == 1 and "5" in app.live_msg, app.live_msg)), (23.1, close),
 (23.2, lambda: setattr(app, "live_max", "25")),
 (23.4, lambda: (setattr(app, "market", "pocket"), setattr(app, "results", [{"symbol": "EURUSD=X", "side": "BUY", "direction": "CALL",
     "price": 1.1, "confidence": 70, "score": 0.5, "regime": "trend", "expiry_min": 1, "stake": 1.0, "notes": [], "reasons": []}]), app._render())),
 (23.6, lambda: card().ids.act.trigger_action(0)),
 (23.8, lambda: ok("Pocket button copies signal and opens Pocket Option", OPENED and "pocketoption" in OPENED[-1], app.status)),
 (24, lambda: app.go("account")), (24.5, lambda: press(i18n.tr("Disconnect and delete keys"))),
 (24.8, lambda: (ok("disconnect asks first", app.live_connected), press(i18n.tr("Disconnect")))),
 (25, lambda: ok("disconnect deletes keys", not app.live_connected and main.secure_store.load(app.data_dir) is None)),
 (25.2, lambda: (open(OUT + "res.txt", "w").write("\n".join(" | ".join(r) for r in R) + "\nMISS:" + repr(sorted(MISS))), app.stop())),
]
def safe(f, t):
    try: f()
    except Exception as e:
        import traceback; R.append(("FAIL", f"step {t}", traceback.format_exc()[-300:]))
Clock.schedule_once(lambda *_: [Clock.schedule_once(lambda dt, f=f, t=t: safe(f, t), t) for t, f in S], 0)
app.run()
