"""TRADE FALCONS — Android app (Kivy).

Screens: Signals · Robot (virtual demo auto-trading) · Chart · History.
The app never places real trades and stores no API keys.
"""
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.factory import Factory
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.animation import Animation
from kivy.properties import (BooleanProperty, DictProperty, ListProperty, NumericProperty,
                             StringProperty)
from kivy.storage.jsonstore import JsonStore
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout

import binance_live
import engine
import i18n
import secure_store
import journal
import lab
import pocket
import theme
import widgets  # registers CandleChart, Ring, Sparkline for KV
import robot_runner
from robot import RobotConfig
from i18n import tr, trades

i18n.install()

IS_ANDROID = "ANDROID_ARGUMENT" in os.environ
SERVICE_CLASS = "org.jidyan.tradingsignals.ServiceRobot"

DEFAULTS = {
    "binance_symbols": "BTC/USDT, ETH/USDT, SOL/USDT, BNB/USDT",
    "pocket_assets": "BTC/USDT, ETH/USDT, SOL/USDT, EURUSD=X, GBPUSD=X",
    "payout": "85",
    "balance": "100",
    "risk_pct": "1",
    "fee_pct": "0.1",
    "session_start": "7",
    "session_end": "21",
    "data_host": "data-api.binance.vision",
    "pocket_payouts": "",
    "demo_balance": "1000",
    "notify": True,
    "pocket_sync": True,
    "halal": False,
}
UNIVERSE = [  # symbol, label, group
    ("BTC/USDT", "Bitcoin", "Crypto"), ("ETH/USDT", "Ethereum", "Crypto"), ("SOL/USDT", "Solana", "Crypto"),
    ("BNB/USDT", "BNB", "Crypto"), ("XRP/USDT", "XRP", "Crypto"), ("DOGE/USDT", "Dogecoin", "Crypto"),
    ("ADA/USDT", "Cardano", "Crypto"), ("LTC/USDT", "Litecoin", "Crypto"),
    ("EURUSD=X", "EUR/USD", "Forex"), ("GBPUSD=X", "GBP/USD", "Forex"), ("USDJPY=X", "USD/JPY", "Forex"),
    ("AUDUSD=X", "AUD/USD", "Forex"), ("USDCAD=X", "USD/CAD", "Forex"), ("EURJPY=X", "EUR/JPY", "Forex"),
    ("GC=F", "Gold futures", "Commodity"), ("CL=F", "Crude oil futures", "Commodity"),
    ("^GSPC", "S&P 500", "Index"), ("^NDX", "Nasdaq 100", "Index"),
]
UNIVERSE += [h for h in pocket.HALAL if h[0] not in {u[0] for u in UNIVERSE}]   # all real-market halal assets
LABELS = {s: l for s, l, _ in UNIVERSE}
SCREENS = ["signals", "robot", "chart", "history", "account"]
POCKET_URL = pocket.URL
HALAL_NOTE = ("Halal mode: only real-market assets (no OTC) — currency pairs, gold, silver and other commodities, "
              "and major crypto. Indices, company stocks and meme coins are hidden. On Pocket Option pick the asset "
              "WITHOUT 'OTC': OTC prices are made by the broker, while the app's signals use real market prices. "
              "This filters assets only: many scholars consider fixed-time (binary) trades impermissible, so ask a "
              "scholar you trust.")
R_TEST = "See how this indicator would have done on the last ~12 hours of 1-minute candles."
APP_NAME = "TRADE FALCONS"
APP_VERSION = "1.10.1"
WELCOME_KEY = "welcome_v3"     # bump to show the welcome screen again after an update          # keep in step with buildozer.spec


def app_version():
    try:
        from jnius import autoclass
        act = autoclass("org.kivy.android.PythonActivity").mActivity
        return act.getPackageManager().getPackageInfo(act.getPackageName(), 0).versionName
    except Exception:
        return APP_VERSION
HERE = os.path.dirname(os.path.abspath(__file__))
KV_FILE = os.path.join(HERE, "falcons.kv")
theme.register_fonts()


class SignalCard(BoxLayout):
    symbol = StringProperty("")
    title = StringProperty("")              # shown name ('' = symbol); Pocket: the platform's asset name
    name = StringProperty("")
    side = StringProperty("")
    kind = StringProperty("wait")          # buy | sell | wait | warn | error
    price = StringProperty("")
    conf = NumericProperty(0)
    conf_text = StringProperty("0")
    line1 = StringProperty("")
    reasons = StringProperty("")
    fg = ListProperty([1, 1, 1, 1])
    soft = ListProperty([1, 1, 1, 0.1])
    action = StringProperty("")             # trade / open-broker button text ('' = hidden)

    def on_touch_up(self, touch):
        act = self.ids.get("act")
        if act is not None and self.action and act.collide_point(*touch.pos):
            return super().on_touch_up(touch)        # the button handles it
        if self.collide_point(*touch.pos) and abs(touch.oy - touch.y) < dp(10):
            App.get_running_app().open_chart(self.symbol)
            return True
        return super().on_touch_up(touch)


def fmt(x):
    if x is None or x != x:
        return "-"
    return f"{x:,.2f}" if x >= 100 else f"{x:.5f}" if x < 10 else f"{x:.3f}"


_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")


def read_clipboard() -> str:
    """Clipboard text that works on Android too (Kivy's provider may hand back a Java CharSequence)."""
    if IS_ANDROID:
        try:
            from jnius import autoclass, cast
            act = autoclass("org.kivy.android.PythonActivity").mActivity
            Context = autoclass("android.content.Context")
            cm = cast("android.content.ClipboardManager", act.getSystemService(Context.CLIPBOARD_SERVICE))
            clip = cm.getPrimaryClip()
            if clip is None or clip.getItemCount() == 0:
                return ""
            item = clip.getItemAt(0)
            t = item.getText()
            if t is None:
                t = item.coerceToText(act)
            return "" if t is None else (t if isinstance(t, str) else t.toString())
        except Exception:  # noqa: BLE001
            pass
    try:
        from kivy.core.clipboard import Clipboard
        t = Clipboard.paste()
        return t if isinstance(t, str) else (t.toString() if hasattr(t, "toString") else str(t or ""))
    except Exception:  # noqa: BLE001
        return ""


def _fix_android_clipboard():
    """Long-press → Paste inside any text field uses the same reader."""
    if IS_ANDROID:
        try:
            from kivy.core.clipboard import Clipboard
            Clipboard.paste = read_clipboard
        except Exception:  # noqa: BLE001
            pass


def parse_num(text):
    """'10', '10.5', '10,5', '1,000', '١٠٫٥', '$ 25' → float; None when it is not a number."""
    t = str(text or "").translate(_DIGITS).replace("$", "").replace("%", "").replace(" ", "").replace("\u00a0", "")
    if "," in t and "." in t:
        t = t.replace(",", "")
    elif t.count(",") == 1 and len(t.split(",")[1]) != 3:
        t = t.replace(",", ".")                                    # decimal comma
    else:
        t = t.replace(",", "")
    try:
        v = float(t)
    except ValueError:
        return None
    return v if v == v and abs(v) != float("inf") else None


def make(cls, **props):
    """Instantiate a KV dynamic class, then set its KV-declared properties."""
    w = getattr(Factory, cls)()
    for k, v in props.items():
        setattr(w, k, v)
    return w


def label_of(sym):
    return tr(LABELS.get(sym, sym))


def mtitle(key):
    return tr(lab.METHOD_TITLES.get(key, key))


class SignalsApp(App):
    # signals
    market = StringProperty("binance")
    mode = StringProperty("standard")
    status = StringProperty("")
    stats_text = StringProperty("")
    busy = BooleanProperty(False)
    pulse = NumericProperty(0)
    # theme
    t = DictProperty(theme.DARK)
    theme_name = StringProperty("dark")
    theme_rev = NumericProperty(0)
    # robot
    r_running = BooleanProperty(False)
    r_balance = StringProperty("1,000.00")
    r_session = StringProperty("")
    r_amount = StringProperty("2")
    r_stake_mode = StringProperty("fixed")
    r_expiry = NumericProperty(1)
    r_mode = StringProperty("standard")
    r_asset = StringProperty("AUTO")
    r_asset_label = StringProperty("")
    r_method = StringProperty("ensemble")
    r_method_title = StringProperty(lab.METHOD_TITLES["ensemble"])
    r_tp = StringProperty("20")
    r_sl = StringProperty("20")
    r_max = StringProperty("50")
    r_test = StringProperty("")
    r_progress = NumericProperty(0)
    r_ring_text = StringProperty("")
    r_ring_kind = StringProperty("accent")
    r_trade_text = StringProperty("")
    r_stake_text = StringProperty("")
    r_payout_text = StringProperty("")
    r_has_open = BooleanProperty(False)
    r_count_text = StringProperty("")
    r_log = StringProperty("")
    # chart
    c_symbol = StringProperty("BTC/USDT")
    c_symbol_label = StringProperty("Bitcoin")
    c_method = StringProperty("ensemble")
    c_method_title = StringProperty(lab.METHOD_TITLES["ensemble"])
    c_tf = StringProperty("1m")
    c_info = StringProperty("")
    c_now = StringProperty("")
    # history
    h_robot = StringProperty("")
    h_pocket = StringProperty("")
    h_trades = StringProperty("")
    h_compare = StringProperty("")
    h_curve = ListProperty([])
    # real Binance account
    live = None
    live_connected = BooleanProperty(False)
    live_testnet = BooleanProperty(True)
    live_busy = BooleanProperty(False)
    live_status = StringProperty("")
    live_balances = StringProperty("")
    live_orders = StringProperty("")
    live_has_orders = BooleanProperty(False)
    live_msg = StringProperty("")
    live_amount = StringProperty("10")
    live_refreshing = BooleanProperty(False)
    live_show_secret = BooleanProperty(False)
    live_key_hint = StringProperty("")
    live_secret_hint = StringProperty("")
    _auto_ev = None
    _failed_pair = None
    acct_tab = StringProperty("binance")
    po_linked = BooleanProperty(False)
    po_type = StringProperty("demo")
    po_balance = StringProperty("1000")
    po_amount = StringProperty("2")
    po_host = StringProperty(pocket.HOST)
    po_status = StringProperty("")
    po_msg = StringProperty("")
    _live_cancelling = False
    lb_running = BooleanProperty(False)
    lb_status = StringProperty("")
    lb_positions = StringProperty("")
    lb_mode = StringProperty("standard")
    lb_max_pos = StringProperty("2")
    lb_daily_loss = StringProperty("10")
    lb_trades_day = StringProperty("10")
    live_max = StringProperty("25")

    # ================================================================ lifecycle
    def build(self):
        Window.softinput_mode = "below_target"      # the keyboard never hides the field being typed in
        _fix_android_clipboard()
        self.title = APP_NAME
        self.icon = os.path.join(HERE, "icon.png")
        self.store = JsonStore(os.path.join(self.user_data_dir, "state.json"))
        get = lambda k, d: self.store.get(k)["v"] if self.store.exists(k) else d  # noqa: E731
        self.settings = {**DEFAULTS, **get("settings", {})}
        ui = get("ui", {})
        self.market, self.mode = ui.get("market", "binance"), ui.get("mode", "standard")
        self.apply_theme(self.settings.get("theme", "system"), save=False)
        self._apply_lang(self.settings.get("lang") or i18n.system_lang())
        self.tracker = engine.PocketTracker.from_dict(get("pocket", {}))
        self.manual = list(get("manual", []))
        self._po_load(get("pocket_account", {}))
        self.data_dir = self.user_data_dir
        state_path = os.path.join(self.data_dir, robot_runner.STATE_FILE)
        if not os.path.exists(state_path) and self.store.exists("robot"):       # migrate 1.1.0 state
            robot_runner.write_state(self.data_dir, {"robot": get("robot", {}), "log": []})
        self.state = robot_runner.read_state(self.data_dir)
        self.robot = robot_runner.robot_from_state(self.state)
        self._state_mtime = 0.0
        self._thread = None
        self._load_robot_form()
        self.models, self.last_sides, self.results = {}, {}, []
        self._event = None
        self._chart_busy = self._chart_again = self._again = False
        self.ui = Builder.load_file(KV_FILE)
        self.sm = self.ui.ids.sm
        self.chart = self.ui.ids.chart
        root = FloatLayout()
        root.add_widget(self.ui)
        i18n.save_lang(self.data_dir)
        self._splash = Factory.Splash()
        root.add_widget(self._splash)
        self._t0 = time.time()
        Clock.schedule_once(lambda dt: self.hide_splash(), 6)          # never longer than this
        self._update_stats()
        self._robot_ui()
        Clock.schedule_once(lambda dt: self._first_run(), 0.3)
        self.live = None
        live = get("live", {})
        self.live_amount, self.live_max = live.get("amount", "10"), live.get("max", "25")
        self.bind(live_amount=self._save_live, live_max=self._save_live)
        lbs = get("live_bot", {})
        self.lb_mode = lbs.get("mode", "standard")
        self.lb_max_pos, self.lb_daily_loss = lbs.get("max_pos", "2"), lbs.get("daily_loss", "10")
        self.lb_trades_day = lbs.get("trades_day", "10")
        self._live_bot_ui()
        Clock.schedule_once(lambda dt: self._live_restore(), 1.0)
        Clock.schedule_interval(lambda dt: self._tick(), 1)
        Clock.schedule_interval(lambda dt: self.load_chart() if self.sm.current == "chart" else None, 20)
        return root

    def on_pause(self):
        return True                      # the robot keeps running in its own service

    def on_resume(self):
        self.refresh()
        self._poll_state(force=True)

    def hide_splash(self):
        """Fade the launch screen away once the first data is on screen (min 0.5 s, so it never flickers)."""
        sp = self._splash
        if sp is None or getattr(sp, "_leaving", False):
            return
        wait = 0.5 - (time.time() - self._t0)
        if wait > 0:
            Clock.schedule_once(lambda dt: self.hide_splash(), wait)
            return
        sp._leaving = True

        def gone(*_):
            if sp.parent:
                sp.parent.remove_widget(sp)
            self._splash = None
            if not self.store.exists(WELCOME_KEY):
                self._show_disclaimer()
        Animation(zoom=1.08, d=0.4, t="out_quad").start(sp)
        anim = Animation(opacity=0, d=0.4, t="in_quad")
        anim.bind(on_complete=gone)
        anim.start(sp)

    def _first_run(self):
        self._ask_notification_permission()
        self.refresh()
        self._reschedule()
        self._poll_state(force=True)

    # ================================================================ theme
    def apply_theme(self, pref, save=True):
        name = pref if pref in ("dark", "light") else ("dark" if theme.system_is_dark() else "light")
        self.settings["theme"] = pref
        self.theme_name = name
        self.t = theme.PALETTES[name]
        widgets.set_palette(self.t)
        Window.clearcolor = self.t["bg"]
        theme.style_system_bars(self.t, name == "dark")
        self.theme_rev += 1
        if save:
            self.store.put("settings", v=self.settings)

    def _apply_lang(self, code):
        i18n.set_lang(code)
        theme.ICONS["chevron"] = "\ue5cb" if i18n.RTL else "\ue5cc"
        self.status = tr("Loading…")
        self.r_test = tr(R_TEST)
        self.c_method_title, self.c_symbol_label = mtitle(self.c_method), label_of(self.c_symbol)

    def set_language(self, code):
        """Switch language live: rebuild the UI from the KV file with the new strings and mirroring."""
        if code == i18n.LANG:
            return
        self.settings["lang"] = code
        self.store.put("settings", v=self.settings)
        self._apply_lang(code)
        i18n.save_lang(self.data_dir)
        screen = self.sm.current
        root = self.ui.parent
        root.remove_widget(self.ui)
        Builder.unload_file(KV_FILE)
        self.ui = Builder.load_file(KV_FILE)
        self.sm, self.chart = self.ui.ids.sm, self.ui.ids.chart
        root.add_widget(self.ui, index=len(root.children))
        self.set_robot_asset(self.r_asset)
        self.set_robot_method(self.r_method)
        self.c_method_title, self.c_symbol_label = mtitle(self.c_method), label_of(self.c_symbol)
        self.sm.transition.duration = 0
        self.go(screen)
        self.sm.transition.duration = 0.25
        self._render()
        self._update_stats()
        self._poll_state(force=True)
        self._history_ui()
        self.refresh()

    def toggle_theme(self):
        self.apply_theme("light" if self.theme_name == "dark" else "dark")

    def th(self, text, *_):
        """Resolve [color=@token] markup against the current palette (KV re-evaluates on theme change)."""
        return theme.themed(text, self.t)

    def on_busy(self, _, busy):
        Animation.cancel_all(self, "pulse")
        if busy:
            self.pulse = 0
            anim = Animation(pulse=1, d=0.9, t="in_out_quad") + Animation(pulse=0, d=0.9, t="in_out_quad")
            anim.repeat = True
            anim.start(self)

    def go(self, name):
        from kivy.uix.behaviors import ToggleButtonBehavior
        for w in ToggleButtonBehavior.get_widgets("nav"):
            w.state = "down" if getattr(w, "screen", "") == name else "normal"
        self.sm.transition.direction = ("right" if i18n.RTL else "left") if SCREENS.index(name) > SCREENS.index(self.sm.current) else ("left" if i18n.RTL else "right")
        self.sm.current = name
        if name == "chart":
            self.load_chart()
        elif name == "history":
            self._history_ui()
        elif name == "account" and self.live:
            self.live_refresh()

    # ================================================================ SIGNALS
    def set_market(self, m):
        if m != self.market:
            self.market = m
            self._save_ui()
            self.results = []
            self.ui.ids.cards.clear_widgets()
            self._update_stats()
            self.status = tr("Loading…")
            self.refresh()
            self._reschedule()

    def set_mode(self, m):
        if m != self.mode:
            self.mode = m
            self._save_ui()
            self.status = tr("Loading…")
            self.refresh()
            self._reschedule()

    def _save_ui(self):
        self.store.put("ui", v={"market": self.market, "mode": self.mode})

    def _reschedule(self):
        if self._event:
            self._event.cancel()
        self._event = Clock.schedule_interval(lambda dt: self.refresh(), engine.preset(self.market, self.mode)["poll"])

    def symbols(self, market=None):
        key = "binance_symbols" if (market or self.market) == "binance" else "pocket_assets"
        syms = [s.strip() for s in self.settings[key].split(",") if s.strip()]
        if self.settings.get("halal"):                      # halal mode: only the real-market halal list
            syms = [s for s in syms if pocket.is_halal(s)] or [
                s.strip() for s in (pocket.HALAL_DEFAULT_BINANCE if key == "binance_symbols" else pocket.HALAL_DEFAULT).split(",")]
        return syms

    def refresh(self):
        if self.busy:
            self._again = True               # run once more with the newest settings when this scan ends
            return
        self.busy, self._again = True, False
        args = (self.market, self.mode, self.symbols(), dict(self.settings))
        threading.Thread(target=self._work, args=args, daemon=True).start()

    def _work(self, market, mode, syms, settings):
        results, alerts = [], []
        payout = float(settings["payout"]) / 100

        def one(sym):
            try:
                return engine.analyze(sym, market, mode, settings)
            except Exception as e:
                return e
        with ThreadPoolExecutor(max_workers=max(1, min(6, len(syms)))) as ex:     # all symbols at once
            fetched = list(ex.map(one, syms))
        for sym, sig in zip(syms, fetched):
            try:
                if isinstance(sig, Exception):
                    raise sig
                if market == "pocket":
                    for g in self.tracker.grade(sym, sig["price"]):
                        alerts.append((f"{tr(g['result'])}: {sym} {tr(g['direction'])}",
                                       tr("entry {a} to exit {b}", a=fmt(g['entry']), b=fmt(g['exit']))))
                    if sig["side"] != "HOLD" and not sig.get("blocked") and not self.tracker.has_open(sym):
                        self.tracker.emit(sig, payout)
                        sig["emitted"] = True
                key = (market, mode, sym)
                active = sig["side"] != "HOLD" and not sig.get("blocked")
                if active and self.last_sides.get(key) != sig["side"]:
                    label = sig.get("direction") if market == "pocket" else sig["side"]
                    alerts.append((f"{tr(label)} {sym}", tr("conf {conf}% · {mode} · {regime}", conf=sig['confidence'],
                                                            mode=tr(mode), regime=tr(sig['regime']))))
                self.last_sides[key] = sig["side"] if active else "HOLD"
                results.append(sig)
            except Exception as e:
                results.append({"symbol": sym, "error": str(e)[:160]})
        Clock.schedule_once(lambda dt: self._done(market, mode, results, alerts))

    def _done(self, market, mode, results, alerts):
        self.busy = False
        self.hide_splash()
        if market != self.market or mode != self.mode or getattr(self, "_again", False):
            self.refresh()
            return
        self.results = results
        self._render()
        if market == "pocket":
            self.store.put("pocket", v=self.tracker.to_dict())
        self._update_stats()
        pr = engine.preset(market, mode)
        extra = ""
        if mode == "scalp":
            on = engine.in_session(int(self.settings["session_start"]), int(self.settings["session_end"]))
            extra = tr(" · session {state} ({start}-{end} UTC)", state=tr('OPEN' if on else 'CLOSED'),
                       start=self.settings['session_start'], end=self.settings['session_end'])
        self.status = tr("{mode} · {tf} (confirm {htf}) · updated {time} · every {poll}s{extra}",
                         mode=tr('Scalping' if mode == 'scalp' else 'Standard'), tf=pr['tf'], htf=pr['htf'],
                         time=time.strftime('%H:%M:%S'), poll=pr['poll'], extra=extra)
        if self.settings.get("notify"):
            for title, msg in alerts[:4]:
                self._notify(title, msg)

    def _render(self):
        box = self.ui.ids.cards
        box.clear_widgets()
        for s in self.results:
            c = SignalCard(symbol=s["symbol"], name=label_of(s["symbol"]) if label_of(s["symbol"]) != s["symbol"] else "")
            if self.market == "pocket":          # as named on Pocket Option; the app's prices are the real market
                c.title = pocket.name(s["symbol"])
                c.name = tr("Real market · pick it without OTC")
            if "error" in s:
                c.side, c.kind, c.price, c.line1 = tr("ERROR"), "error", "—", s["error"]
                c.reasons = tr("Check the internet connection or the symbol name (Settings).")
                box.add_widget(c)
                continue
            blocked = s.get("blocked")
            label = s.get("direction", s["side"]) if self.market == "pocket" else s["side"]
            label = "WAIT" if label in ("HOLD", "WAIT") else label
            c.side = tr(label) + (tr(" · BLOCKED") if blocked and label != "WAIT" else "")
            c.kind = "warn" if (blocked and label != "WAIT") else \
                "buy" if s["side"] == "BUY" else "sell" if s["side"] == "SELL" else "wait"
            c.price = fmt(s["price"])
            c.conf, c.conf_text = s["confidence"], f"{s['confidence']:g}"
            meta = tr("[color=@muted]score[/color] {score}   [color=@muted]regime[/color] {regime}",
                      score=f"{s['score']:+.2f}", regime=tr(s['regime']))
            if self.market == "binance":
                extra = (tr("[color=@muted]stop[/color] {stop}   [color=@muted]target[/color] {target}",
                            stop=fmt(s['stop']), target=fmt(s['target']))
                         if s["side"] != "HOLD" else f"[color=@muted]ATR[/color] {fmt(s['atr'])}")
            else:
                extra = tr("[color=@muted]expiry[/color] [b]{n} min[/b]   [color=@muted]stake[/color] {stake}",
                           n=s['expiry_min'], stake=s['stake'])
                if s.get("emitted"):
                    extra += tr("   [color=@green]• new signal[/color]")
                elif self.tracker.has_open(s["symbol"]):
                    extra += tr("   [color=@muted](running)[/color]")
            c.line1 = meta + "\n" + extra
            c.action = self._card_action_text(s, blocked)
            why = [tr(w) for w in s["notes"] + s["reasons"][:4]]
            c.reasons = " · ".join(why) if why else tr("No strong setup")
            box.add_widget(c)

    def _update_stats(self):
        if self.market != "pocket":
            self.stats_text = tr("Signals only. Spot can't short: SELL = exit / avoid. Tap a card for its chart.")
            return
        st = self.tracker.stats(float(self.settings["payout"]) / 100)
        col = "@green" if st["winrate"] > st["breakeven"] else "@red"
        wr = f"[color={col}][b]{st['winrate']}%[/b][/color]" if st["signals"] else "—"
        self.stats_text = tr("Graded signals {n} · win rate {wr} (break-even {be}%) · simulated P/L {pnl} · running {pending}",
                             n=st['signals'], wr=wr, be=st['breakeven'], pnl=f"{st['pnl']:+.2f}", pending=st['pending'])

    # ================================================================ ROBOT
    def _load_robot_form(self):
        c = self.robot.cfg
        self.r_amount, self.r_stake_mode, self.r_expiry = f"{c.amount:g}", c.stake_mode, c.expiry_min
        self.r_mode, self.r_tp, self.r_sl, self.r_max = c.mode, f"{c.take_profit:g}", f"{c.stop_loss:g}", str(c.max_trades)
        self.set_robot_asset(c.asset)
        self.set_robot_method(c.method)

    def _robot_payout_text(self):
        pays = pocket.parse_payouts(self.settings.get("pocket_payouts", ""))
        base = float(self.settings.get("payout", 85)) / 100
        t = self.robot.open if self.robot else None
        if t:
            v = t.payout or base
            self.r_payout_text = f"{v * 100:g}%"
        elif self.r_asset != "AUTO":
            self.r_payout_text = f"{pocket.payout_for(self.r_asset, pays, base) * 100:g}%"
        else:
            vals = {pocket.payout_for(a, pays, base) for a in self.symbols("pocket")}
            lo, hi = min(vals) * 100, max(vals) * 100
            self.r_payout_text = f"{lo:g}%" if lo == hi else f"{lo:g}–{hi:g}%"

    def robot_open_pocket(self):
        """One tap: copy the robot's open trade and open Pocket Option to place it by hand."""
        t = self.robot.open
        if t:
            self.open_pocket({"symbol": t.asset, "direction": t.direction, "expiry_min": self.robot.cfg.expiry_min,
                              "stake": t.stake})

    def set_robot_asset(self, sym):
        self.r_asset = sym
        self.r_asset_label = tr("Auto — strongest signal") if sym == "AUTO" else f"{label_of(sym)}  ({sym})"
        if getattr(self, "robot", None) is not None:
            self._robot_payout_text()

    def set_robot_method(self, key):
        self.r_method, self.r_method_title = key, mtitle(key)

    def _num(self, s, default):
        v = parse_num(s)
        return default if v is None else max(0.0, v)

    def _form_config(self) -> RobotConfig:
        return RobotConfig(asset=self.r_asset, watchlist=self.symbols("pocket"), method=self.r_method,
                           mode=self.r_mode, expiry_min=int(self.r_expiry), stake_mode=self.r_stake_mode,
                           amount=self._num(self.r_amount, 2.0),
                           payout=float(self.settings["payout"]) / 100,
                           payouts=pocket.parse_payouts(self.settings.get("pocket_payouts", "")),
                           min_stake=pocket.MIN_STAKE,
                           take_profit=self._num(self.r_tp, 20), stop_loss=self._num(self.r_sl, 20),
                           max_trades=int(self._num(self.r_max, 50)))

    def robot_start(self):
        cfg = self._form_config()
        if cfg.amount <= 0:
            self.r_test = tr("[color=@red]Enter an amount above 0.[/color]")
            return
        if self.settings.get("halal") and cfg.asset != "AUTO" and not pocket.is_halal(cfg.asset):
            self.r_test = "[color=@red]" + tr("This asset is not in the halal list (Settings, halal mode).") + "[/color]"
            return
        if cfg.stake_mode == "fixed" and cfg.amount < pocket.MIN_STAKE:
            self.r_test = tr("[color=@red]Pocket Option's minimum trade is $1.[/color]")
            return
        robot_runner.push_command(self.data_dir, "start", cfg=asdict(cfg), settings=dict(self.settings))
        self._start_pending = time.time() + 20
        self.r_running, self.r_trade_text = True, tr("Starting the background robot…")
        self._ensure_runner()
        if IS_ANDROID and not self.store.exists("battery_asked"):
            self.store.put("battery_asked", v=True)
            Clock.schedule_once(lambda dt: self.request_battery_exemption(), 1.5)

    def robot_stop(self):
        self._start_pending = 0
        robot_runner.push_command(self.data_dir, "stop")
        self.r_trade_text = tr("Stopping…")
        self._ensure_runner()

    def robot_reset_ask(self):
        body = tr("Start a new demo account. Use the same balance as your Pocket Option demo or real account, "
                  "so the robot's results match what you would see there.")

        def ok(pop, value):
            bal = self._num(value, 1000) or 1000
            self.settings["demo_balance"] = f"{bal:g}"
            self.store.put("settings", v=self.settings)
            pop.dismiss()
            self.robot_reset(bal)
        self._confirm(tr("Reset demo balance"), body, tr("Reset"), ok, amount=self.settings.get("demo_balance", "1000"),
                      label=tr("DEMO BALANCE ($)"))

    def robot_reset(self, balance=None):
        balance = float(balance or self._num(self.settings.get("demo_balance", "1000"), 1000) or 1000)
        if robot_runner.is_active(robot_runner.read_state(self.data_dir)):
            robot_runner.push_command(self.data_dir, "reset", balance=balance)
            self._ensure_runner()
        else:                            # no executor running: safe to write directly
            from robot import DemoRobot
            robot_runner.write_state(self.data_dir, {"robot": DemoRobot(balance).to_dict(), "log": [],
                                                     "settings": dict(self.settings), "live": self.state.get("live")})
        self._poll_state(force=True)
        self._history_ui()

    def robot_show_chart(self):
        t = self.robot.open
        sym = t.asset if t else (self.r_asset if self.r_asset != "AUTO" else self.symbols("pocket")[0])
        self.c_method, self.c_method_title = self.r_method, mtitle(self.r_method)
        self.open_chart(sym)

    # ---------------------------------------------------------------- executor (service / thread)
    def _ensure_runner(self):
        if IS_ANDROID:
            try:
                from jnius import autoclass
                svc = autoclass(SERVICE_CLASS)
                act = autoclass("org.kivy.android.PythonActivity").mActivity
                svc.start(act, "", APP_NAME, tr("Demo robot running in the background"), "")
            except Exception as e:
                self.r_log = tr("Could not start the background service: {err}\n", err=str(e)[:120]) + self.r_log
        elif not (self._thread and self._thread.is_alive()):
            def notify(title, msg, pocket=None, **_):
                Clock.schedule_once(lambda dt: self._notify(title, (pocket + "\n" + tr("Open the Robot tab and tap "
                                                                    "Copy & open Pocket Option.")) if pocket else msg))
            runner = robot_runner.Runner(self.data_dir, notify=notify)
            self._thread = threading.Thread(target=runner.loop, kwargs={"exit_when_idle": True}, daemon=True)
            self._thread.start()

    def _poll_state(self, force=False):
        """Pick up what the background robot wrote; restart it if it died."""
        path = os.path.join(self.data_dir, robot_runner.STATE_FILE)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            mtime = 0.0
        if force or mtime != self._state_mtime:
            self._state_mtime = mtime
            self.state = robot_runner.read_state(self.data_dir)
            self.robot = robot_runner.robot_from_state(self.state)
            self.r_log = "\n".join(tr(x) for x in self.state.get("log", [])[:12])
            self._robot_ui()
            self._live_bot_ui()
            if self.sm.current == "history":
                self._history_ui()
        now = time.time()
        stale = now - self.state.get("heartbeat", 0) > 45
        cmd_dir = os.path.join(self.data_dir, robot_runner.CMD_DIR)
        try:
            pending = any(now - os.path.getmtime(os.path.join(cmd_dir, n)) > 4 for n in os.listdir(cmd_dir))
        except OSError:
            pending = False
        if pending or (stale and robot_runner.is_active(self.state)):
            if int(now) % 10 == 0 or force:       # don't hammer
                self._ensure_runner()

    def request_battery_exemption(self):
        if not IS_ANDROID:
            self.r_test = tr("Background running settings exist only on Android.")
            return
        try:
            from jnius import autoclass, cast
            act = autoclass("org.kivy.android.PythonActivity").mActivity
            Context = autoclass("android.content.Context")
            Intent = autoclass("android.content.Intent")
            Settings = autoclass("android.provider.Settings")
            Uri = autoclass("android.net.Uri")
            pkg = act.getPackageName()
            pm = cast("android.os.PowerManager", act.getSystemService(Context.POWER_SERVICE))
            if pm.isIgnoringBatteryOptimizations(pkg):
                self.r_test = tr("[color=@green]Background running is already allowed.[/color]")
                return
            act.startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + pkg)))
        except Exception as e:
            self.r_test = tr("Open Settings > Apps > TRADE FALCONS > Battery > Unrestricted. ({err})", err=str(e)[:60])

    def _robot_ui(self):
        r = self.robot
        if r.running or r.open is not None:
            self._start_pending = 0
        # a pressed Start counts as running until the background robot picks the command up
        self.r_running = r.running or r.open is not None or time.time() < getattr(self, "_start_pending", 0)
        self.r_balance = f"{r.equity():,.2f}"
        pnl = r.session_pnl
        if r.running or r.session_trades:
            arrow = "▲" if pnl > 0 else "▼" if pnl < 0 else "•"
            self.r_session = tr("{arrow}  Session [b]{pnl}[/b]   ·   {trades}", arrow=arrow, pnl=f"{pnl:+.2f}",
                                trades=trades(r.session_trades))
        else:
            self.r_session = tr("Start the robot to trade on live prices")
        c = r.cfg
        self.r_stake_text = (f"${c.amount:g}" if c.stake_mode == "fixed" else tr("{amount}% of balance", amount=f"{c.amount:g}")) + \
            tr(" · {n} min", n=c.expiry_min)
        self.r_count_text = f"{r.session_trades}" + (f" / {c.max_trades}" if c.max_trades else "")
        self.r_has_open = bool(r.open)
        self._robot_payout_text()
        if r.open:
            t = r.open
            col = "@green" if t.direction == "CALL" else "@red"
            self.r_trade_text = (f"[b][color={col}]{tr(t.direction)}[/color] {label_of(t.asset)}[/b]  "
                                 f"${t.stake:.2f} @ {t.entry:g}")
        elif not r.running and r.stop_reason:
            self.r_trade_text = tr("Stopped: {reason}", reason=tr(r.stop_reason))
        elif r.running:
            self.r_trade_text = tr("Scanning {assets} for a signal…", assets=(
                label_of(c.asset) if c.asset != "AUTO" else ("، " if i18n.RTL else ", ").join(label_of(a) for a in c.watchlist)))
        if not self.r_log and r.stop_reason:
            self.r_log = tr("Last session: {reason}", reason=tr(r.stop_reason))
        self._ring()

    def _tick(self):
        self._poll_state()
        self._ring()

    def _ring(self):
        t = self.robot.open
        if t:
            left = max(0, t.due - time.time())
            total = max(1, t.due - t.opened)
            self.r_progress = 1 - left / total
            self.r_ring_kind = "green" if t.direction == "CALL" else "red"
            self.r_ring_text = (f"[size=34sp][b]{int(left // 60):02d}:{int(left % 60):02d}[/b][/size]\n"
                                f"[color=@muted]{tr('settling…' if left == 0 else 'to expiry')}[/color]")
        elif self.robot.running:
            self.r_progress = (time.time() % 15) / 15
            self.r_ring_kind = "accent"
            self.r_ring_text = tr("[size=18sp][b]Scanning[/b][/size]\n[color=@muted]next check ≤ 15 s[/color]")
        else:
            self.r_progress, self.r_ring_text = 0, ""

    def robot_test(self):
        cfg = self._form_config()
        assets = cfg.watchlist if cfg.asset == "AUTO" else [cfg.asset]
        self.r_test = tr("Testing {method} on {n}…", method=mtitle(cfg.method),
                         n=tr("1 asset") if len(assets) == 1 else tr("{n} assets", n=len(assets)))
        settings = dict(self.settings)

        def test_one(a):
            try:
                s = lab.analyze(a, cfg.method, cfg.mode, cfg.expiry_min, settings, self.models, keep=True)
                return lab.binary_backtest(s["ind"], cfg.method, s["cfg"], s["horizon"], cfg.payout, model=s.get("model"))
            except Exception as e:
                return e

        def work():
            lines, W, N = [], 0, 0
            with ThreadPoolExecutor(max_workers=max(1, min(6, len(assets)))) as ex:
                results = list(ex.map(test_one, assets))
            for a, res in zip(assets, results):
                try:
                    if isinstance(res, Exception):
                        raise res
                    W, N = W + res["wins"], N + res["trades"]
                    extra = tr(" (unseen candles only)") if cfg.method == "ai" else ""
                    lines.append(tr("{asset}: {trades}, {wr}% won{extra}", asset=label_of(a), trades=trades(res['trades']),
                                    wr=res['winrate'], extra=extra))
                except Exception as e:
                    lines.append(tr("{asset}: error {err}", asset=label_of(a), err=str(e)[:60]))
            be = round(100 / (1 + cfg.payout), 1)
            kind, why = lab.verdict(W, N, be)
            col = {"edge": "@green", "losing": "@red"}.get(kind, "@amber")
            head = tr({"edge": "Statistical edge found", "losing": "This setup loses",
                       "unproven": "No proven edge"}[kind])
            wr = round(100 * W / N, 1) if N else 0
            txt = (f"[b][color={col}]{head}[/color][/b]\n" + tr("Total {trades} · {wr}% won · break-even {be}%",
                                                                 trades=trades(N), wr=wr, be=be) +
                   f"\n{tr(why)}\n[color=@muted]" + "\n".join(lines) +
                   "\n" + tr("Past results don't guarantee future ones.") + "[/color]")
            Clock.schedule_once(lambda dt: setattr(self, "r_test", txt))
        threading.Thread(target=work, daemon=True).start()

    # ================================================================ CHART
    def open_chart(self, symbol):
        self.c_symbol, self.c_symbol_label = symbol, label_of(symbol)
        self.go("chart")

    def set_chart_tf(self, tf):
        self.c_tf = tf
        self.load_chart()

    def _chart_key(self):
        return self.c_symbol, self.c_method, self.c_tf, self.r_mode, int(self.r_expiry)

    def load_chart(self):
        if self._chart_busy:
            self._chart_again = True         # reload with the new choice as soon as this one ends
            return
        self._chart_busy, self._chart_again = True, False
        key = self._chart_key()
        sym, method, tf, settings = self.c_symbol, self.c_method, self.c_tf, dict(self.settings)
        self.chart.message = tr("Loading {asset} {tf}…", asset=label_of(sym), tf=tf)
        expiry = int(self.r_expiry) if method == "ai" else 3

        def work():
            try:
                s = lab.analyze(sym, method, self.r_mode, expiry, settings, self.models, tf=tf, keep=True)
                first = len(s["ind"]["close"]) - 80
                marks = lab.history_markers(s["ind"], method, s["cfg"], first, s.get("model"))
                res = lab.binary_backtest(s["ind"], method, s["cfg"], s["horizon"],
                                          float(settings["payout"]) / 100, model=s.get("model"))
                Clock.schedule_once(lambda dt: self._chart_done(key, s, marks, res))
            except Exception as e:
                msg = str(e)[:100]
                Clock.schedule_once(lambda dt: self._chart_error(key, msg))
        threading.Thread(target=work, daemon=True).start()

    def _chart_error(self, key, msg):
        self._chart_busy = False
        if key != self._chart_key() or self._chart_again:
            self.load_chart()
            return
        self.chart.bars = None
        self.chart.message = tr("Could not load chart: {err}", err=msg)

    def _chart_done(self, key, s, marks, res):
        self._chart_busy = False
        if key != self._chart_key() or self._chart_again:
            self.load_chart()
            return
        sym = key[0]
        self.chart.ind, self.chart.markers = s["ind"], marks
        t = self.robot.open
        self.chart.entry = t.entry if (t and t.asset == sym) else 0
        self.chart.bars = s["bars"]
        col = "@green" if s["side"] == "BUY" else "@red" if s["side"] == "SELL" else "@muted"
        side = tr({"BUY": "BUY / CALL", "SELL": "SELL / PUT"}.get(s["side"], "WAIT"))
        kind, why = lab.verdict(res["wins"], res["trades"], res["breakeven"])
        self.c_now = tr("[b][color={col}]{side}[/color][/b]   [color=@muted]confidence[/color] [b]{conf}%[/b]\n"
                        "[size=12sp][color=@muted]{why}[/color][/size]", col=col, side=side, conf=s['confidence'],
                        why=' · '.join(tr(x) for x in s['reasons'][:3]))
        self.c_info = tr("Arrows mark past {method} signals. On these candles ({h}-candle expiry): {trades}, {wr}% won "
                         "vs {be}% break-even — {why}. Amber dashed line = open robot trade.",
                         method=mtitle(s['method']), h=s['horizon'], trades=trades(res['trades']), wr=res['winrate'],
                         be=res['breakeven'], why=tr(why))

    # ================================================================ HISTORY
    def _history_ui(self):
        r = self.robot
        st = r.stats()
        if st["trades"]:
            kind, why = lab.verdict(st["wins"], st["trades"], st["breakeven"])
            col = "@green" if st["pnl"] >= 0 else "@red"
            self.h_robot = tr("{trades} · {wr}% won (break-even {be}%)\nTotal P/L [b][color={col}]{pnl}[/color][/b] · "
                              "balance ${bal}\n[color=@muted]{why}[/color]", trades=trades(st['trades']), wr=st['winrate'],
                              be=st['breakeven'], col=col, pnl=f"{st['pnl']:+.2f}", bal=f"{r.balance:,.2f}", why=tr(why))
        else:
            self.h_robot = tr("No demo trades yet. Start the robot from the Robot tab.")
        self.h_curve = r.equity_curve()
        pk = self.tracker.stats(float(self.settings["payout"]) / 100)
        self.h_pocket = (tr("{n} graded signals · {wr}% won (break-even {be}%) · simulated P/L {pnl}", n=pk['signals'],
                            wr=pk['winrate'], be=pk['breakeven'], pnl=f"{pk['pnl']:+.2f}") if pk["signals"] else
                         tr("No graded Pocket signals yet (Signals tab, Pocket Option)."))
        rows = []
        for t in reversed(r.history[-40:]):
            col = {"WIN": "@green", "LOSS": "@red"}.get(t.result, "@muted")
            rows.append(f"{time.strftime('%d/%m %H:%M', time.localtime(t.opened))}  {tr(t.direction):4} "
                        f"{label_of(t.asset):10}  [color={col}]{tr(t.result)} {t.pnl:+.2f}[/color]  "
                        f"{mtitle(t.method)}")
        self.h_trades = "\n".join(rows) or "—"
        self._compare_ui()

    # ---------------------------------------------------------------- robot vs my manual trades
    def _compare_ui(self):
        c = journal.compare(self.robot.history, self.manual)
        rb, me = c["robot"], c["me"]
        if not self.manual:
            self.h_compare = tr("Record the trades you place yourself on Pocket Option (copied from the robot or your own) "
                                "to compare them with the robot.")
            return

        def pc(v):
            return f"[color={'@green' if v >= 0 else '@red'}]{v:+.1f}%[/color]"

        def money(v):
            return f"[color={'@green' if v >= 0 else '@red'}]{v:+.2f}[/color]"
        lines = [
            tr("[b]Robot[/b]: {trades} · {wr}% won · P/L {pnl} · return {roi}", trades=trades(rb["trades"]),
               wr=rb["winrate"], pnl=money(rb["pnl"]), roi=pc(rb["roi"])),
            tr("[b]You[/b]: {trades} · {wr}% won · P/L {pnl} · return {roi}", trades=trades(me["trades"]),
               wr=me["winrate"], pnl=money(me["pnl"]), roi=pc(me["roi"])),
        ]
        if c["copied"]:
            lines.append(tr("Copied robot trades: {n} · same result {same} of {n} ({pct}%)", n=c["copied"], same=c["same"],
                            pct=c["same_pct"]))
            lines.append(tr("On those trades: robot {r} · you {m} per $ staked", r=pc(c["copied_robot"]["roi"]),
                            m=pc(c["copied_me"]["roi"])))
            if c["roi_gap"] < 0:
                lines.append("[color=@muted]" + tr("Your copies did {gap} points worse: usually a late entry or a different "
                                                   "price or payout. Longer expiries reduce this.", gap=f"{abs(c['roi_gap']):.1f}")
                             + "[/color]")
        if c["own"]["trades"]:
            o = c["own"]
            lines.append(tr("Your own trades: {trades} · {wr}% won · return {roi}", trades=trades(o["trades"]),
                            wr=o["winrate"], roi=pc(o["roi"])))
        n = min(rb["trades"], me["trades"])
        if n < 30:
            lines.append("[color=@muted]" + tr("Too few trades to tell who is better (fewer than 30 each).") + "[/color]")
        else:
            better = tr("The robot") if rb["roi"] > me["roi"] else tr("You")
            lines.append("[b]" + tr("{who} did better so far, by {gap} points of return.", who=better,
                                    gap=f"{abs(rb['roi'] - me['roi']):.1f}") + "[/b]")
        self.h_compare = "\n".join(lines)

    def _save_manual(self):
        self.manual = self.manual[-500:]
        self.store.put("manual", v=self.manual)
        self._compare_ui()

    def manual_undo(self):
        if self.manual:
            m = self.manual.pop()
            if m.get("po"):
                self._po_apply_trade(-m["pnl"])
            self._save_manual()

    def manual_record(self):
        """Pick what to record: a recent robot trade you copied, or a trade of your own."""
        sv, lst = self._list()
        pop = self._popup("Record my trade", sv)
        done = {m.get("robot_ref") for m in self.manual}
        own = make("ListItem", title=tr("A trade of my own"), subtitle=tr("Not copied from the robot"))
        own.bind(on_release=lambda *_: (pop.dismiss(), self._manual_form(None)))
        lst.add_widget(own)
        recent = [t for t in reversed(self.robot.history[-30:]) if t.result in journal.RESULTS]
        for t in recent[:12]:
            key = journal.ref(t)
            sub = (tr("Robot: {res} {pnl}", res=tr(t.result), pnl=f"{t.pnl:+.2f}") + " · " +
                   time.strftime("%d/%m %H:%M", time.localtime(t.opened)) +
                   (" · " + tr("recorded") if key in done else ""))
            it = make("ListItem", title=f"{tr(t.direction)} {label_of(t.asset)}  ${t.stake:.2f}", subtitle=sub)
            it.bind(on_release=lambda _i, t_=t: (pop.dismiss(), self._manual_form(t_)))
            lst.add_widget(it)
        pop.open()

    def _manual_form(self, t):
        """t = robot Trade you copied, or None for your own trade."""
        box = BoxLayout(orientation="vertical", spacing=dp(12), padding=(0, dp(10), 0, 0))
        choice = {"result": "WIN", "dir": t.direction if t else "CALL"}

        def segment(title, options, key):
            box.add_widget(Factory.Overline(text=tr(title)))
            seg = Factory.Segmented()
            for value, label in options:
                b = Factory.Seg(text=tr(label), group=f"man_{key}", state="down" if choice[key] == value else "normal")
                b.bind(on_release=lambda _b, v=value: choice.__setitem__(key, v))
                seg.add_widget(b)
            box.add_widget(seg)
        asset = None
        if t:
            box.add_widget(Factory.Txt(text=self.th(tr("Your result for the robot's {dir} {asset} at {time}", dir=tr(t.direction),
                                                       asset=label_of(t.asset),
                                                       time=time.strftime("%H:%M", time.localtime(t.opened))), self.t),
                                       font_size="13.5sp"))
        else:
            asset = make("Field", label=tr("ASSET"), value=label_of(self.symbols("pocket")[0]) if self.symbols("pocket") else "")
            box.add_widget(asset)
            segment("DIRECTION", [("CALL", "CALL"), ("PUT", "PUT")], "dir")
        segment("RESULT", [("WIN", "WIN"), ("LOSS", "LOSS"), ("DRAW", "DRAW")], "result")
        row = BoxLayout(size_hint_y=None, height=dp(76), spacing=dp(10))
        base = float(self.settings.get("payout", 85))
        stake = make("Field", label=tr("AMOUNT ($)"), value=f"{t.stake:g}" if t else self.r_amount)
        pay = make("Field", label=tr("PAYOUT %"), value=f"{(t.payout * 100 if t and t.payout else base):g}")
        row.add_widget(stake)
        row.add_widget(pay)
        box.add_widget(row)
        box.add_widget(Factory.Widget())
        btns = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(10))
        cancel, save = Factory.SecondaryButton(text=tr("Cancel")), Factory.PrimaryButton(text=tr("Save"))
        btns.add_widget(cancel)
        btns.add_widget(save)
        box.add_widget(btns)
        pop = self._popup("Record my trade", box, size=(0.94, 0.74))
        cancel.bind(on_release=lambda *_: pop.dismiss())

        def ok(*_):
            amount = self._num(stake.value, 0)
            payout = min(100.0, self._num(pay.value, base)) / 100
            if amount <= 0:
                stake.value = ""
                return
            name = t.asset if t else (asset.value.strip() or "?")
            self.manual.append(journal.entry(name, choice["dir"], amount, payout, choice["result"],
                                             robot_ref=journal.ref(t) if t else None))
            self.manual[-1]["po"] = self.po_linked          # counted in the linked balance
            self._po_apply_trade(self.manual[-1]["pnl"])
            self._save_manual()
            pop.dismiss()
            self.status = tr("Trade recorded")
        save.bind(on_release=ok)
        pop.open()

    def reset_pocket_stats(self):
        self.tracker = engine.PocketTracker()
        self.store.put("pocket", v=self.tracker.to_dict())
        self._update_stats()
        self._history_ui()

    # ================================================================ pickers
    def _popup(self, title, content, size=(0.94, 0.88), dismissable=True):
        pop = Factory.ThemedPopup(title=tr(title), content=content, size_hint=size, auto_dismiss=dismissable)
        return pop

    def _list(self):
        from kivy.uix.scrollview import ScrollView
        lst = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8), padding=(0, dp(8)))
        lst.bind(minimum_height=lst.setter("height"))
        sv = ScrollView(do_scroll_x=False, bar_width=dp(3))
        sv.add_widget(lst)
        return sv, lst

    def open_asset_picker(self, target):
        outer = BoxLayout(orientation="vertical", spacing=dp(10), padding=(0, dp(10), 0, 0))
        search = Factory.Input(hint_text=tr("Search or type a symbol (AVAX/USDT, NZDUSD=X)"))
        outer.add_widget(search)
        sv, lst = self._list()
        outer.add_widget(sv)
        pop = self._popup("Trading asset", outer)

        def choose(sym):
            pop.dismiss()
            if target == "robot":
                self.set_robot_asset(sym)
            else:
                self.c_symbol, self.c_symbol_label = sym, label_of(sym)
                self.load_chart()

        def fill(*_):
            q = search.text.strip().lower()
            lst.clear_widgets()
            current = self.r_asset if target == "robot" else self.c_symbol
            if target == "robot" and not q:
                it = make('ListItem', title=tr("Auto selection"), selected=current == "AUTO",
                          subtitle=tr("Trades the asset with the strongest signal in your watchlist "
                                      "(Settings, Pocket assets)."))
                it.bind(on_release=lambda *_: choose("AUTO"))
                lst.add_widget(it)
            pool = pocket.HALAL if self.settings.get("halal") else UNIVERSE
            items = [u for u in pool if pocket.matches(q, u[0], u[1], tr(u[1]))]
            if self.settings.get("halal") and q and not items:
                lst.add_widget(make("ListItem", title=tr("Not in the halal list"),
                                    subtitle=tr("Halal mode is on (Settings): only real-market currencies, metals, "
                                                "commodities and major crypto.")))
                return
            if q and not items:
                items = [(search.text.strip().upper(), "Custom symbol", "Custom")]
            for sym, name, group in items:
                it = make('ListItem', title=tr(name), subtitle=f"{sym}  ·  {tr(group)}", selected=sym == current)
                it.bind(on_release=lambda _i, s_=sym: choose(s_))
                lst.add_widget(it)
        search.bind(text=fill)
        fill()
        pop.open()

    def open_method_picker(self, target="robot"):
        sv, lst = self._list()
        pop = self._popup("Indicator", sv)
        current = self.r_method if target == "robot" else self.c_method
        for key, title, desc in lab.METHODS:
            it = make('ListItem', title=tr(title), subtitle=tr(desc), selected=key == current)

            def pick(_i, k=key):
                pop.dismiss()
                if target == "robot":
                    self.set_robot_method(k)
                else:
                    self.c_method, self.c_method_title = k, mtitle(k)
                    self.load_chart()
            it.bind(on_release=pick)
            lst.add_widget(it)
        pop.open()

    def _show_disclaimer(self):
        from kivy.uix.image import Image
        box = BoxLayout(orientation="vertical", padding=(0, dp(12), 0, 0), spacing=dp(14))
        box.add_widget(Image(source=os.path.join(HERE, "assets", "eagle.jpg"), fit_mode="cover",
                             size_hint_y=None, height=dp(150)))
        head = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4))
        head.bind(minimum_height=head.setter("height"))
        head.add_widget(Factory.Txt(text=tr("Welcome to TRADE [b]FALCONS[/b]"), font_size="19sp"))
        head.add_widget(Factory.Txt(text=self.th(tr("[color=@muted]Made By[/color]  [b]Eng. Samer Awad[/b]")),
                                    font_size="12.5sp"))
        box.add_widget(head)
        box.add_widget(Factory.Txt(font_size="13.5sp", text=self.th(tr(
            "No indicator — and no AI — predicts the market with certainty. These are statistical signals "
            "and they can and do lose.\n\n"
            "[color=@muted]At 85% payout you must win more than 54% of trades just to break even. The app "
            "measures every indicator on real candles and tells you when an edge is not proven.\n\n"
            "The demo robot uses virtual money only. Real orders happen only on Binance, only after you connect "
            "your own API key, and only when you confirm each one.[/color]"))))
        box.add_widget(Factory.Widget())
        btn = Factory.PrimaryButton(text=tr("I understand"))
        box.add_widget(btn)
        pop = self._popup("Risk warning", box, size=(0.92, 0.86), dismissable=False)
        btn.bind(on_release=lambda *_: (self.store.put("accepted", v=True), self.store.put(WELCOME_KEY, v=True),
                                        pop.dismiss()))
        pop.open()

    def open_settings_popup(self):
        from kivy.uix.scrollview import ScrollView
        fields = [("binance_symbols", "BINANCE SYMBOLS"), ("pocket_assets", "POCKET ASSETS / ROBOT WATCHLIST"),
                  ("payout", "PAYOUT %"), ("balance", "BALANCE FOR STAKE CALC"),
                  ("risk_pct", "RISK PER TRADE %"), ("fee_pct", "BINANCE FEE % PER SIDE"),
                  ("session_start", "SCALP SESSION START (UTC HOUR)"), ("session_end", "SCALP SESSION END (UTC HOUR)"),
                  ("pocket_payouts", "POCKET PAYOUT PER ASSET (e.g. EURUSD=X:92, BTC/USDT:85)"),
                  ("data_host", "BINANCE DATA HOST")]
        form = BoxLayout(orientation="vertical", spacing=dp(14), padding=(dp(2), dp(12)), size_hint_y=None)
        form.bind(minimum_height=form.setter("height"))
        choice = {"theme": self.settings.get("theme", "system"), "notify": bool(self.settings.get("notify")),
                  "pocket_sync": bool(self.settings.get("pocket_sync", True)),
                  "halal": bool(self.settings.get("halal", False)),
                  "lang": i18n.LANG}

        def segment(title, options, key):
            form.add_widget(Factory.Overline(text=tr(title)))
            seg = Factory.Segmented()
            for value, label in options:
                b = Factory.Seg(text=tr(label), group=f"set_{key}", state="down" if choice[key] == value else "normal")
                b.bind(on_release=lambda _b, v=value: choice.__setitem__(key, v))
                seg.add_widget(b)
            form.add_widget(seg)
        segment("LANGUAGE", [("en", "English"), ("ar", "العربية")], "lang")
        segment("APPEARANCE", [("system", "System"), ("dark", "Dark"), ("light", "Light")], "theme")
        segment("NOTIFICATIONS", [(True, "On"), (False, "Off")], "notify")
        segment("POCKET OPTION ONE-TAP SYNC", [(True, "On"), (False, "Off")], "pocket_sync")
        segment("HALAL MODE", [(True, "On"), (False, "Off")], "halal")
        form.add_widget(Factory.Muted(text=tr(HALAL_NOTE), font_size="11.5sp"))
        inputs = {}
        for key, label in fields:
            f = make('Field', label=tr(label), value=str(self.settings[key]))
            if key in ("binance_symbols", "pocket_assets", "pocket_payouts"):   # long lists: wrap on two lines
                for w in f.children:
                    if hasattr(w, "multiline"):
                        w.multiline, w.height = True, dp(74)
                        w.padding = [dp(14), dp(12)]
            inputs[key] = f
            form.add_widget(f)
        form.add_widget(Factory.Overline(text=tr("ABOUT")))
        form.add_widget(make("AboutCard", version=app_version()))
        sv = ScrollView(do_scroll_x=False, bar_width=dp(3))
        sv.add_widget(form)
        outer = BoxLayout(orientation="vertical", spacing=dp(10))
        outer.add_widget(sv)
        save = Factory.PrimaryButton(text=tr("Save"))
        outer.add_widget(save)
        pop = self._popup("Settings", outer, size=(0.95, 0.92))

        def do_save(*_):
            for k, w in inputs.items():
                val = w.value.strip()
                if k not in ("binance_symbols", "pocket_assets", "data_host", "pocket_payouts"):
                    try:
                        float(val)
                    except ValueError:
                        val = DEFAULTS[k]
                self.settings[k] = val if (val or k == "pocket_payouts") else DEFAULTS[k]
            self.settings["notify"] = choice["notify"]
            self.settings["pocket_sync"] = choice["pocket_sync"]
            removed = []
            if choice["halal"]:      # every save in halal mode: keep the halal assets, drop (and name) the rest
                for key, default in (("pocket_assets", pocket.HALAL_DEFAULT), ("binance_symbols", pocket.HALAL_DEFAULT_BINANCE)):
                    items = [x.strip() for x in self.settings[key].split(",") if x.strip()]
                    kept = list(dict.fromkeys(x.upper() for x in items if pocket.is_halal(x)))   # gc=f → GC=F
                    removed += [x for x in items if not pocket.is_halal(x)]
                    self.settings[key] = ", ".join(kept) if kept else default
                if self.r_asset != "AUTO" and not pocket.is_halal(self.r_asset):
                    self.set_robot_asset("AUTO")
                if not pocket.is_halal(self.c_symbol):
                    self.c_symbol = self.symbols("pocket")[0]
            self.settings["halal"] = choice["halal"]
            self.apply_theme(choice["theme"], save=False)
            self.store.put("settings", v=self.settings)
            if robot_runner.is_active(self.state):
                robot_runner.push_command(self.data_dir, "settings", settings=dict(self.settings))
            pop.dismiss()
            if choice["lang"] != i18n.LANG:
                self.set_language(choice["lang"])
                return
            self.ui.ids.cards.clear_widgets()
            self._update_stats()
            self.refresh()
            if self.sm.current == "chart":
                self.load_chart()
            if removed:
                self._halal_removed(removed)

        save.bind(on_release=do_save)
        pop.open()

        def show_starts(*_):                     # long values: show their beginning, not their end
            for f in inputs.values():
                for w in f.children:
                    if hasattr(w, "scroll_x"):
                        w.cursor, w.scroll_x = (0, 0), 0
                        w._trigger_update_graphics()
        Clock.schedule_once(show_starts, 0.35)

    # ================================================================ REAL ACCOUNT (Binance)
    def _save_live(self, *_):
        self.store.put("live", v={"amount": self.live_amount, "max": self.live_max})

    def _bg(self, work, done):
        """Run work() in a thread, then done(result_or_exception) on the UI thread."""
        def run():
            try:
                res = work()
            except Exception as e:  # noqa: BLE001
                res = e
            Clock.schedule_once(lambda dt: done(res))
        threading.Thread(target=run, daemon=True).start()

    def _live_restore(self):
        creds = secure_store.load(self.data_dir)
        if creds:
            self.live_testnet = bool(creds.get("testnet", True))
            self._live_open(creds["key"], creds["secret"], save=False)

    @staticmethod
    def _key_check(v):
        """Binance 'System generated' (HMAC) keys are 64 letters and digits."""
        v = "".join(str(v or "").split())
        if not v:
            return None, ""
        if "BEGIN" in v or "-----" in v:
            return False, tr("This looks like an Ed25519/RSA key. Create a System generated (HMAC) key instead.")
        if not v.isascii() or not v.isalnum():
            return False, tr("Only letters and digits are expected: check that you copied the whole key.")
        if len(v) != 64:
            return False, tr("{n} characters; Binance keys have 64. Check that you copied the whole key.", n=len(v))
        return True, tr("64 characters, format OK")

    def on_live_testnet(self, *_):
        self._failed_pair = None              # the same key may work on the other environment
        if getattr(self, "ui", None) is not None:
            self.live_fields_changed()

    def live_fields_changed(self):
        ui = getattr(self, "ui", None)
        ids = ui.ids if ui is not None else {}
        if "live_key" not in ids:
            return
        k_ok, k_msg = self._key_check(ids.live_key.text)
        s_ok, s_msg = self._key_check(ids.live_secret.text)
        self.live_key_hint = "" if k_ok is None else f"[color={'@green' if k_ok else '@amber'}]{k_msg}[/color]"
        self.live_secret_hint = "" if s_ok is None else f"[color={'@green' if s_ok else '@amber'}]{s_msg}[/color]"
        if self._auto_ev:
            self._auto_ev.cancel()
            self._auto_ev = None
        pair = ("".join(ids.live_key.text.split()), "".join(ids.live_secret.text.split()))
        if k_ok and s_ok and not self.live_connected and pair != self._failed_pair:
            # both keys pasted and well-formed: connect by itself, no button needed
            self._auto_ev = Clock.schedule_once(lambda dt: self.live_connect(*pair), 0.6)

    def live_paste(self, target):
        text = read_clipboard()
        ids = self.ui.ids
        if not text.strip():
            self.live_msg = "[color=@amber]" + tr("The clipboard is empty: copy the key in Binance first.") + "[/color]"
            return
        import re as _re
        tokens = _re.findall(r"[A-Za-z0-9]{64}", text)
        if len(tokens) >= 2:                     # key and secret copied together: fill both
            ids.live_key.text, ids.live_secret.text = tokens[0], tokens[1]
        else:
            w = ids.live_key if target == "key" else ids.live_secret
            w.text = tokens[0] if tokens else "".join(text.split())
        self.live_msg = ""

    def live_diagnose(self):
        ids = self.ui.ids
        key, secret = ids.live_key.text, ids.live_secret.text
        if self.live is not None and not key:
            key, secret = self.live.key, self.live.secret
        box = BoxLayout(orientation="vertical", spacing=dp(10), padding=(0, dp(10), 0, 0))
        txt = Factory.Txt(text=tr("Checking…"), font_size="13.5sp", line_height=1.4)
        box.add_widget(txt)
        box.add_widget(Factory.Widget())
        b = Factory.PrimaryButton(text=tr("OK"))
        box.add_widget(b)
        pop = self._popup("Connection check", box, size=(0.94, 0.8))
        b.bind(on_release=lambda *_: pop.dismiss())
        pop.open()

        def done(res):
            if isinstance(res, Exception):
                txt.text = self.th("[color=@red]" + str(res)[:200] + "[/color]", self.t)
                return
            lines = []
            for step, good, detail in res:
                mark = "[color=@green][b]" + tr("Passed") + "[/b][/color]" if good else "[color=@red][b]" + tr("Failed") + "[/b][/color]"
                lines.append(f"{mark}  [b]{tr(step)}[/b]" + (f"\n[color=@muted]{tr(detail)}[/color]" if detail else ""))
            advice = self._diagnose_advice(res)
            txt.text = self.th("\n".join(lines) + ("\n\n[b]" + advice + "[/b]" if advice else ""), self.t)
        self._bg(lambda: binance_live.diagnose(key, secret), done)

    @staticmethod
    def _diagnose_advice(res):
        d = {step: (good, detail) for step, good, detail in res}
        if not d.get("Internet", (True,))[0]:
            return tr("No internet: check Wi-Fi or mobile data.")
        if not d.get("Binance (real)", (True,))[0] and not d.get("Binance Testnet", (True,))[0]:
            return tr("Binance cannot be reached from your network or country. Try another network or a VPN allowed in your country.")
        if not d.get("Key format", (True,))[0]:
            return tr("Copy the API key and the secret key again, completely.")
        kt, kl = d.get("Key on Testnet", (False, "")), d.get("Key on real Binance", (False, ""))
        if kt[0] or kl[0]:
            return tr("The key works: close this and tap Connect.")
        if "Signature" in kl[1] + kt[1]:
            return tr("The secret key does not match the API key: copy the secret again.")
        return tr("Binance refused this key on both Testnet and real: check that the key is active, that "
                  "'Enable Spot & Margin Trading' is on, and that its IP restriction allows your phone.")

    def live_connect(self, key, secret):
        if self.live_busy or self.live_connected:
            return
        if self._auto_ev:
            self._auto_ev.cancel()
            self._auto_ev = None
        self._live_open(key, secret, save=True)

    def _live_open(self, key, secret, save):
        client = binance_live.Client(key, secret, testnet=self.live_testnet)
        self.live_busy, self.live_msg = True, ""

        def done(res):
            self.live_busy = False
            if isinstance(res, Exception):
                offline = isinstance(res, binance_live.BinanceError) and res.code in (-1, 451)
                if not save and offline:          # saved key, no internet: stay connected, retry on Refresh
                    self.live, self.live_connected = client, True
                    env = tr("TESTNET · test money") if self.live_testnet else tr("LIVE · real money")
                    self.live_status = f"{tr('Offline')} · {env}"
                    self.live_msg = "[color=@amber]" + tr(binance_live.explain(res)) + "[/color]\n" + \
                        tr("Tap Refresh when you are back online.")
                    return
                self.live_msg = "[color=@red]" + tr(binance_live.explain(res)) + "[/color]"
                if save:                          # don't retry the same wrong pair automatically
                    self._failed_pair = (client.key, client.secret)
                if not save:                      # saved key rejected: keep it, show why
                    self.live_msg = "[color=@red]" + tr("Saved key could not connect: {err}",
                                                        err=tr(binance_live.explain(res))) + "[/color]"
                return
            warn = ""
            if save:
                try:
                    secure_store.save(self.data_dir, {"key": client.key, "secret": client.secret,
                                                      "testnet": self.live_testnet})
                except Exception as e:  # noqa: BLE001 — still connect for this session
                    warn = "[color=@amber]" + tr("Connected, but the key could not be saved securely on this phone "
                                                 "({err}). You will paste it again next time.", err=str(e)[:60]) + "[/color]"
                for i in ("live_key", "live_secret"):
                    w = self.ui.ids.get(i)
                    if w is not None:
                        w.text = ""
            self.live, self.live_connected = client, True
            self.live_msg = warn
            self._failed_pair = None
            self.live_key_hint = self.live_secret_hint = ""
            self.live_show_secret = False
            self._live_show(res)
            self._live_orders_show(res.get("orders", []))
            self._render()
        def work():
            try:
                return client.connect()
            except binance_live.BinanceError as e:
                if not save or e.code not in (-2014, -2015):
                    raise
                # a real-account key pasted while Testnet is selected (or the reverse): try the other one
                other = binance_live.Client(client.key, client.secret, testnet=not client.testnet)
                try:
                    res = other.connect()
                except binance_live.BinanceError as e2:
                    raise (e2 if e2.code == -1022 else e)     # key known there, secret wrong: say so
                nonlocal_client[0] = other
                res["switched"] = True
                return res
        nonlocal_client = [client]

        def done_wrap(res):
            nonlocal client
            client = nonlocal_client[0]
            if not isinstance(res, Exception) and res.get("switched"):
                self.live_testnet = client.testnet
            done(res)
            if not isinstance(res, Exception) and res.get("switched"):
                self.live_msg = "[color=@amber]" + (tr("This key belongs to Binance Testnet: connected to Testnet.")
                                                    if client.testnet else
                                                    tr("This key belongs to your real Binance account: connected to "
                                                       "Live (real money). Every order still needs your confirmation.")) + "[/color]"
        self._bg(work, done_wrap)

    def _live_show(self, perm):
        env = tr("TESTNET · test money") if self.live_testnet else tr("LIVE · real money")
        col = "@amber" if self.live_testnet else "@red"
        chk = tr("withdrawals disabled") if perm.get("checked") else tr("trading enabled")
        self.live_status = f"{tr('Connected')} · [color={col}]{env}[/color]"
        rows = [f"[b]{b['asset']}[/b]  {b['free']:,.8g}" + (f"  [color=@muted]({tr('locked')} {b['locked']:,.8g})[/color]"
                                                            if b["locked"] else "") for b in perm.get("balances", [])[:12]]
        self.live_balances = (("\n".join(rows) or tr("No balances")) + f"\n[color=@green]{chk}[/color]")

    def live_refresh(self):
        c = self.live
        if not c or self.live_refreshing:
            return
        self.live_refreshing = True

        def work():
            return c.snapshot()

        def done(res):
            self.live_refreshing = False
            if c is not self.live:               # disconnected meanwhile
                return
            if isinstance(res, Exception):
                self.live_msg = "[color=@red]" + tr(binance_live.explain(res)) + "[/color]"
                return
            self.live_msg = "" if self.live_msg.startswith("[color=@amber]") else self.live_msg
            self._live_show({"balances": res["balances"], "checked": not c.testnet})
            self._live_orders_show(res["orders"])
        self._bg(work, done)

    def _live_orders_show(self, orders):
        self.live_has_orders = bool(orders)
        self.live_orders = "\n".join(
                f"{o['symbol']}  {tr(o['side'])}  {o['type'].replace('_', ' ').lower()}  {float(o.get('origQty', 0)):g}"
                + (f" @ {float(o['price']):g}" if float(o.get("price", 0) or 0) else "")
                + (f"  [color=@muted]{tr('stop')} {float(o['stopPrice']):g}[/color]" if float(o.get("stopPrice", 0) or 0) else "")
                for o in orders[:20]) or tr("No open orders")

    def live_cancel_orders(self):
        c = self.live
        if not c or self._live_cancelling:
            return
        self._live_cancelling = True

        def work():
            syms = sorted({o["symbol"] for o in c.open_orders()})
            for sym in syms:
                c.cancel_all(sym)
            return len(syms)

        def done(res):
            self._live_cancelling = False
            self.live_msg = ("[color=@red]" + tr(binance_live.explain(res)) + "[/color]" if isinstance(res, Exception)
                             else tr("Open orders cancelled"))
            self.live_refresh()
        self._bg(work, done)

    def live_disconnect_ask(self):
        body = tr("The API keys will be deleted from this phone. Your Binance account, coins and open orders "
                  "are not touched.")
        if self.lb_running:
            body += "\n\n" + tr("The automatic robot will be stopped.")

        def ok(pop, _):
            pop.dismiss()
            self.live_disconnect()
        self._confirm(tr("Disconnect Binance?"), body, tr("Disconnect"), ok)

    def live_disconnect(self):
        if self.lb_running:
            self.live_bot_stop(False)
        secure_store.clear(self.data_dir)
        self.live, self.live_connected = None, False
        self.live_balances = self.live_orders = self.live_status = ""
        self.live_msg = tr("Disconnected. The keys were deleted from this phone.")
        self._render()

    # ---------------------------------------------------------------- Pocket Option account (no API: saved details)
    def _po_load(self, d):
        self.po_linked = bool(d.get("linked"))
        self.po_type = d.get("type", "demo")
        self.po_balance = f"{float(d.get('balance', 1000)):g}"
        self.po_amount = f"{float(d.get('amount', 2)):g}"
        self.po_host = d.get("host", pocket.HOST)
        self._po_status()

    def _po_status(self):
        if not self.po_linked:
            self.po_status = tr("Enter your Pocket Option account details to link them with the robot and your statistics.")
            return
        kind = tr("Demo account") if self.po_type == "demo" else "[color=@red]" + tr("Real account") + "[/color]"
        bal = self._num(self.po_balance, 0)
        self.po_status = (f"[color=@green][b]{tr('Linked')}[/b][/color] · {kind} · {self.po_host}\n" +
                          tr("Balance [b]${bal}[/b] · {amount} per trade", bal=f"{bal:,.2f}",
                             amount=f"${self._num(self.po_amount, 0):g}"))

    def _po_values(self):
        bal, amount, host = parse_num(self.po_balance), parse_num(self.po_amount), pocket.clean_host(self.po_host)
        if bal is None or bal < 0:
            return tr("Enter your balance in dollars (0 or more).")
        if amount is None or amount < pocket.MIN_STAKE:
            return tr("[color=@red]Pocket Option's minimum trade is $1.[/color]")
        if amount > bal > 0:
            return tr("The amount per trade is above your balance.")
        if not host:
            return tr("Enter the platform address, for example pocketoption.com")
        return {"linked": True, "type": self.po_type, "balance": round(bal, 2), "amount": round(amount, 2), "host": host}

    def po_link(self):
        v = self._po_values()
        if isinstance(v, str):
            self.po_msg = v if v.startswith("[color") else "[color=@red]" + v + "[/color]"
            return
        first = not self.po_linked
        self.store.put("pocket_account", v=v)
        self.settings["pocket_url"] = pocket.cabinet_url(v["host"], v["type"])
        self.store.put("settings", v=self.settings)
        if robot_runner.is_active(self.state):
            robot_runner.push_command(self.data_dir, "settings", settings=dict(self.settings))
        self._po_load(v)
        self.r_amount = f"{v['amount']:g}"
        self.po_msg = "[color=@green]" + (tr("Linked. The demo robot now uses ${amount} per trade.", amount=f"{v['amount']:g}")
                                          if first else tr("Saved.")) + "[/color]"
        self._render()

    def po_unlink(self):
        def ok(pop, _):
            pop.dismiss()
            self.store.delete("pocket_account") if self.store.exists("pocket_account") else None
            self.settings.pop("pocket_url", None)
            self.store.put("settings", v=self.settings)
            self._po_load({})
            self.po_msg = tr("Unlinked. Nothing was changed on Pocket Option.")
        self._confirm(tr("Unlink Pocket Option?"), tr("Your saved Pocket Option details are removed from this phone. "
                                                      "Your recorded trades stay in History."), tr("Unlink"), ok)

    def po_open(self):
        import webbrowser
        webbrowser.open(self.settings.get("pocket_url") or POCKET_URL)

    def po_sync_robot(self):
        """Start a fresh demo robot account with the linked balance and amount, so its results compare 1:1."""
        v = self._po_values()
        if isinstance(v, str):
            self.po_msg = v if v.startswith("[color") else "[color=@red]" + v + "[/color]"
            return
        if self.robot.running or self.robot.open:
            self.po_msg = "[color=@red]" + tr("Stop the demo robot first (Robot tab).") + "[/color]"
            return

        def ok(pop, _):
            pop.dismiss()
            self.r_amount, self.r_stake_mode = f"{v['amount']:g}", "fixed"
            self.settings["demo_balance"] = f"{v['balance']:g}"
            self.store.put("settings", v=self.settings)
            self.robot_reset(v["balance"] or 1000)
            self.po_msg = "[color=@green]" + tr("Demo robot reset to ${bal} with ${amount} per trade.",
                                                bal=f"{v['balance']:,.2f}", amount=f"{v['amount']:g}") + "[/color]"
        self._confirm(tr("Match demo robot"), tr("The demo robot starts again with ${bal} and ${amount} per trade, like your "
                                                 "Pocket Option account. Its past trades are cleared.",
                                                 bal=f"{v['balance']:,.2f}", amount=f"{v['amount']:g}"), tr("Reset"), ok)

    def _po_apply_trade(self, pnl):
        """A trade recorded in History changes the linked balance, like it did on the platform."""
        if not self.po_linked:
            return
        d = self.store.get("pocket_account")["v"]
        d["balance"] = round(max(0.0, float(d.get("balance", 0)) + pnl), 2)
        self.store.put("pocket_account", v=d)
        self._po_load(d)

    # ---------------------------------------------------------------- automatic Binance robot
    def _live_bot_ui(self):
        lb = self.state.get("live") or {}
        cfg = lb.get("cfg") or {}
        pending = time.time() < getattr(self, "_lb_pending", 0)
        self.lb_running = bool(lb.get("running")) or pending
        if lb.get("running"):
            self._lb_pending = 0
        env = tr("Testnet") if lb.get("testnet", True) else tr("LIVE")
        pnl = float(lb.get("day_pnl", 0) or 0)
        col = "@green" if pnl >= 0 else "@red"
        if self.lb_running:
            self.lb_status = ("[color=@green][b]" + tr("Running") + f"[/b][/color] · {env} · " +
                              tr("{amount} USDT per trade", amount=f"{float(cfg.get('amount', 0) or 0):g}") + "\n" +
                              tr("Today: [color={col}]{pnl} USDT[/color] · {n} trades", col=col, pnl=f"{pnl:+.2f}",
                                 n=lb.get("day_trades", 0)))
        else:
            why = lb.get("stop_reason")
            self.lb_status = (tr("Stopped: {reason}", reason=tr(why)) if why else
                              tr("Buys automatically on fresh BUY signals and sells on SELL signals, on your connected account."))
        pos = lb.get("positions") or {}
        self.lb_positions = "\n".join(
            f"[b]{sym}[/b]  {p['qty']:g} @ {p['entry']:g}  [color=@muted]{p['spent']:.2f} USDT"
            + ("" if p.get("list_id") is not None else "  · " + tr("no stop loss")) + "[/color]"
            for sym, p in pos.items())

    def _lb_config(self):
        syms = [x for x in self.symbols("binance") if not engine.is_yahoo(x)]
        return {"symbols": syms, "mode": self.lb_mode, "amount": self._num(self.live_amount, 10),
                "max_order": self._num(self.live_max, 25), "max_positions": int(self._num(self.lb_max_pos, 2)) or 1,
                "daily_loss": self._num(self.lb_daily_loss, 10), "max_trades_day": int(self._num(self.lb_trades_day, 10)) or 1}

    def live_bot_confirm(self):
        if not self.live:
            return
        cfg = self._lb_config()
        err = None
        if not cfg["symbols"]:
            err = tr("Add Binance USDT symbols in Settings first.")
        elif cfg["amount"] <= 0 or cfg["max_order"] <= 0:
            err = tr("Enter an order size and a maximum per order above 0.")
        elif cfg["amount"] > cfg["max_order"]:
            err = tr("The order size is above your maximum per order.")
        elif cfg["daily_loss"] <= 0:
            err = tr("Enter a daily loss limit above 0.")
        if err:
            self.live_msg = "[color=@red]" + err + "[/color]"
            return
        body = (self._env_line() + "\n\n" + tr(
            "The robot will place REAL orders automatically, without asking each time:\n"
            "• coins: {syms}\n• {amount} USDT per trade (max {max}), up to {pos} positions\n"
            "• stops for the day after a {loss} USDT loss or {trades} trades\n"
            "• every buy gets a stop loss and take profit on Binance",
            syms=", ".join(cfg["symbols"]), amount=f"{min(cfg['amount'], cfg['max_order']):g}", max=f"{cfg['max_order']:g}",
            pos=cfg["max_positions"], loss=f"{cfg['daily_loss']:g}", trades=cfg["max_trades_day"]) +
            "\n[color=@muted]" + tr("Signals have no guaranteed edge; you can lose money.") + "[/color]")

        def ok(pop, _):
            pop.dismiss()
            self.store.put("live_bot", v={"mode": self.lb_mode, "max_pos": self.lb_max_pos,
                                          "daily_loss": self.lb_daily_loss, "trades_day": self.lb_trades_day})
            robot_runner.push_command(self.data_dir, "live_start", cfg=cfg, settings=dict(self.settings))
            self._lb_pending = time.time() + 20
            self.lb_running = True
            self.lb_status = tr("Starting the background robot…")
            self._ensure_runner()
            if IS_ANDROID and not self.store.exists("battery_asked"):
                self.store.put("battery_asked", v=True)
                Clock.schedule_once(lambda dt: self.request_battery_exemption(), 1.5)
        self._confirm(tr("Start automatic trading?"), body, tr("Start"), ok)

    def live_bot_stop(self, close):
        self._lb_pending = 0
        robot_runner.push_command(self.data_dir, "live_stop", close=bool(close))
        self.lb_status = tr("Stopping…")
        self._ensure_runner()

    # ---------------------------------------------------------------- signal card buttons
    def _card_action_text(self, s, blocked):
        if blocked or s["side"] == "HOLD":
            return ""
        if self.market == "pocket":
            return tr("Open in Pocket Option ({dir})", dir=tr(s.get("direction", "")))
        if not self.live or engine.is_yahoo(s["symbol"]):
            return ""
        coin = engine.binance_symbol(s["symbol"]).replace("USDT", "")
        return tr("Buy {coin} on Binance", coin=coin) if s["side"] == "BUY" else tr("Sell my {coin}", coin=coin)

    def _result(self, sym):
        return next((r for r in self.results if r.get("symbol") == sym and "error" not in r), None)

    def card_action(self, sym):
        s = self._result(sym)
        if not s:
            return
        if self.market == "pocket":
            self.open_pocket(s)
        elif self.live and s["side"] == "BUY":
            self._confirm_buy(s)
        elif self.live and s["side"] == "SELL":
            self._confirm_sell(s)

    def open_pocket(self, s):
        """Copy the signal and open Pocket Option, where the user places the trade themselves."""
        text = pocket.signal_text(s["symbol"], s.get("direction", "CALL"), s.get("expiry_min", 1), s.get("stake", 1))
        try:
            from kivy.core.clipboard import Clipboard
            Clipboard.copy(text)
        except Exception:  # noqa: BLE001
            pass
        import webbrowser
        webbrowser.open(self.settings.get("pocket_url") or POCKET_URL)
        self.status = tr("Signal copied: {sig}", sig=text)

    def _env_line(self):
        return (f"[color=@amber][b]{tr('TESTNET · test money')}[/b][/color]" if self.live.testnet
                else f"[color=@red][b]{tr('LIVE · real money')}[/b][/color]")

    def _halal_removed(self, removed):
        box = BoxLayout(orientation="vertical", spacing=dp(12), padding=(0, dp(12), 0, 0))
        box.add_widget(Factory.Txt(text=self.th(tr(
            "Halal mode removed these from your watchlists: {items}. Pick from the asset list "
            "(currencies, metals, energy, major crypto).",
            items=("، " if i18n.RTL else ", ").join(dict.fromkeys(
                label_of(x) if x in LABELS else x.lstrip("^") for x in removed)))), font_size="14sp"))
        box.add_widget(Factory.Widget())
        btn = Factory.PrimaryButton(text=tr("OK"), size_hint_y=None, height=dp(52))
        box.add_widget(btn)
        pop = self._popup(tr("HALAL MODE"), box, size=(0.9, 0.42))
        btn.bind(on_release=lambda *_: pop.dismiss())
        pop.open()

    def _confirm(self, title, body, button, on_ok, amount=None, label=None):
        box = BoxLayout(orientation="vertical", spacing=dp(12), padding=(0, dp(12), 0, 0))
        box.add_widget(Factory.Txt(text=self.th(body), font_size="14sp"))
        field = None
        if amount is not None:
            field = make("Field", label=label or tr("AMOUNT (USDT)"), value=amount)
            box.add_widget(field)
        box.add_widget(Factory.Widget())
        row = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(10))
        cancel = Factory.SecondaryButton(text=tr("Cancel"))
        ok = Factory.PrimaryButton(text=button)
        row.add_widget(cancel)
        row.add_widget(ok)
        box.add_widget(row)
        pop = self._popup(title, box, size=(0.92, 0.66))
        cancel.bind(on_release=lambda *_: pop.dismiss())

        def go(*_):
            if ok.disabled:
                return
            ok.disabled, ok.text = True, tr("Sending…")
            on_ok(pop, field.value if field else None)
        ok.bind(on_release=go)
        pop.open()

    def _confirm_buy(self, s):
        body = (self._env_line() + "\n\n" +
                tr("Market BUY {sym} at about {price}.\nAutomatic take profit {target} and stop loss {stop} (OCO).",
                   sym=s["symbol"], price=fmt(s["price"]), target=fmt(s["target"]), stop=fmt(s["stop"])) +
                "\n[color=@muted]" + tr("Max per order: {max} USDT", max=self.live_max) + "[/color]")

        def ok(pop, amount):
            c = self.live
            usdt, mx = self._num(amount, 0), self._num(self.live_max, 0)
            self._bg(lambda: c.buy_protected(s["symbol"], usdt, s["stop"], s["target"], mx),
                     lambda res: self._order_done(pop, res, "buy"))
        self._confirm(tr("Confirm real order"), body, tr("Buy now"), ok, amount=self.live_amount)

    def _confirm_sell(self, s):
        coin = engine.binance_symbol(s["symbol"]).replace("USDT", "")
        body = (self._env_line() + "\n\n" +
                tr("Market SELL all your free {coin}. Open stop / target orders for {sym} are cancelled first.",
                   coin=coin, sym=s["symbol"]))
        self._confirm(tr("Confirm real order"), body, tr("Sell now"),
                      lambda pop, _: self._bg(lambda: self.live.sell_all(s["symbol"]),
                                              lambda res: self._order_done(pop, res, "sell")))

    def _order_done(self, pop, res, kind):
        pop.dismiss()
        if isinstance(res, Exception):
            msg = "[color=@red]" + tr("Order not placed: {err}", err=tr(binance_live.explain(res))) + "[/color]"
        elif kind == "buy":
            msg = "[color=@green]" + tr("Bought {qty} at {avg} for {spent} USDT.", qty=f"{res['qty']:g}",
                                        avg=fmt(res["avg"]), spent=f"{res['spent']:.2f}") + "[/color]"
            msg += "\n" + (tr("Stop loss and take profit are active.") if res["protected"]
                           else "[color=@amber]" + tr(res.get("warning", "")) + "[/color]")
        else:
            msg = "[color=@green]" + tr("Sold {qty} for {got} USDT.", qty=f"{res['qty']:g}",
                                        got=f"{res['received']:.2f}") + "[/color]"
        self.live_msg = msg
        box = BoxLayout(orientation="vertical", spacing=dp(12), padding=(0, dp(12), 0, 0))
        box.add_widget(Factory.Txt(text=self.th(msg), font_size="14sp"))
        box.add_widget(Factory.Widget())
        b = Factory.PrimaryButton(text=tr("OK"))
        box.add_widget(b)
        p2 = self._popup(tr("Order result"), box, size=(0.9, 0.45))
        b.bind(on_release=lambda *_: p2.dismiss())
        p2.open()
        self.live_refresh()

    # ================================================================ android
    def _ask_notification_permission(self):
        try:
            from android.permissions import request_permissions  # noqa
            request_permissions(["android.permission.POST_NOTIFICATIONS"])
        except Exception:
            pass

    def _notify(self, title, message):
        try:
            from plyer import notification
            notification.notify(title=tr(title), message=tr(message), app_name=APP_NAME, timeout=10)
        except Exception:
            pass


if __name__ == "__main__":
    SignalsApp().run()
