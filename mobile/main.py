"""Trading Signals — Android app (Kivy).

Shows live BUY/SELL signals for Binance and CALL/PUT signals for Pocket Option,
in Standard or Scalping mode, using the same strategy ensemble as the bot.
It never places trades and stores no API keys.
"""
import os
import threading
import time

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.factory import Factory
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import (BooleanProperty, ListProperty, NumericProperty,
                             StringProperty)
from kivy.storage.jsonstore import JsonStore
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.popup import Popup

import engine

DEFAULTS = {
    "binance_symbols": "BTC/USDT, ETH/USDT, SOL/USDT, BNB/USDT",
    "pocket_assets": "BTC/USDT, ETH/USDT, EURUSD=X, GBPUSD=X",
    "payout": "85",
    "balance": "100",
    "risk_pct": "1",
    "fee_pct": "0.1",
    "session_start": "7",
    "session_end": "21",
    "data_host": "data-api.binance.vision",
    "notify": True,
}

GREEN, RED, GREY, AMBER = (0.13, 0.70, 0.42, 1), (0.90, 0.27, 0.30, 1), (0.30, 0.33, 0.40, 1), (0.95, 0.62, 0.15, 1)

KV = """
#:import dp kivy.metrics.dp

<Pill@ToggleButton>:
    background_normal: ''
    background_down: ''
    background_color: (0.20, 0.47, 0.96, 1) if self.state == 'down' else (0.15, 0.17, 0.22, 1)
    color: 1, 1, 1, 1
    bold: True
    font_size: '15sp'
    allow_no_selection: False

<FlatButton@Button>:
    background_normal: ''
    background_color: 0.20, 0.47, 0.96, 1
    color: 1, 1, 1, 1
    bold: True
    font_size: '15sp'

<WrapLabel@Label>:
    size_hint_y: None
    text_size: self.width, None
    height: self.texture_size[1]
    halign: 'left'
    markup: True

<SignalCard>:
    orientation: 'vertical'
    size_hint_y: None
    height: self.minimum_height
    padding: dp(14)
    spacing: dp(6)
    canvas.before:
        Color:
            rgba: 0.12, 0.14, 0.19, 1
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(14)]
    BoxLayout:
        size_hint_y: None
        height: dp(34)
        Label:
            text: root.symbol
            bold: True
            font_size: '19sp'
            text_size: self.size
            halign: 'left'
            valign: 'middle'
        Label:
            text: root.side
            bold: True
            font_size: '15sp'
            size_hint_x: None
            width: dp(110)
            canvas.before:
                Color:
                    rgba: root.side_color
                RoundedRectangle:
                    pos: self.pos
                    size: self.size
                    radius: [dp(8)]
    WrapLabel:
        text: root.line1
        font_size: '14sp'
        color: 0.85, 0.87, 0.92, 1
    BoxLayout:
        size_hint_y: None
        height: dp(8)
        canvas.before:
            Color:
                rgba: 0.22, 0.24, 0.30, 1
            RoundedRectangle:
                pos: self.pos
                size: self.size
                radius: [dp(4)]
            Color:
                rgba: root.side_color
            RoundedRectangle:
                pos: self.pos
                size: self.width * root.conf / 100.0, self.height
                radius: [dp(4)]
    WrapLabel:
        text: root.line2
        font_size: '14sp'
        color: 0.85, 0.87, 0.92, 1
    WrapLabel:
        text: root.reasons
        font_size: '12sp'
        color: 0.60, 0.63, 0.70, 1

<SettingsForm>:
    orientation: 'vertical'
    spacing: dp(6)
    padding: dp(6)

<Field@BoxLayout>:
    label: ''
    value: ''
    size_hint_y: None
    height: dp(44)
    spacing: dp(8)
    Label:
        text: root.label
        size_hint_x: 0.45
        font_size: '13sp'
        text_size: self.size
        halign: 'left'
        valign: 'middle'
    TextInput:
        id: ti
        text: root.value
        multiline: False
        padding: [dp(8), (self.height - self.line_height) / 2]
        font_size: '14sp'
        on_text: root.value = self.text

BoxLayout:
    orientation: 'vertical'
    padding: dp(12)
    spacing: dp(10)
    canvas.before:
        Color:
            rgba: 0.07, 0.08, 0.11, 1
        Rectangle:
            pos: self.pos
            size: self.size
    BoxLayout:
        size_hint_y: None
        height: dp(40)
        Label:
            text: 'Trading Signals'
            bold: True
            font_size: '22sp'
            text_size: self.size
            halign: 'left'
            valign: 'middle'
        Label:
            text: '...' if app.busy else ''
            size_hint_x: None
            width: dp(40)
            font_size: '22sp'
    BoxLayout:
        size_hint_y: None
        height: dp(42)
        spacing: dp(8)
        Pill:
            text: 'Binance'
            group: 'market'
            state: 'down' if app.market == 'binance' else 'normal'
            on_release: app.set_market('binance')
        Pill:
            text: 'Pocket Option'
            group: 'market'
            state: 'down' if app.market == 'pocket' else 'normal'
            on_release: app.set_market('pocket')
    BoxLayout:
        size_hint_y: None
        height: dp(42)
        spacing: dp(8)
        Pill:
            text: 'Standard'
            group: 'mode'
            state: 'down' if app.mode == 'standard' else 'normal'
            on_release: app.set_mode('standard')
        Pill:
            text: 'Scalping'
            group: 'mode'
            state: 'down' if app.mode == 'scalp' else 'normal'
            on_release: app.set_mode('scalp')
    WrapLabel:
        text: app.status
        font_size: '13sp'
        color: 0.60, 0.63, 0.70, 1
    ScrollView:
        do_scroll_x: False
        BoxLayout:
            id: cards
            orientation: 'vertical'
            size_hint_y: None
            height: self.minimum_height
            spacing: dp(10)
    WrapLabel:
        text: app.stats_text
        font_size: '13sp'
        color: 0.85, 0.87, 0.92, 1
    BoxLayout:
        size_hint_y: None
        height: dp(50)
        spacing: dp(8)
        FlatButton:
            text: 'Refresh'
            on_release: app.refresh()
        FlatButton:
            text: 'Settings'
            background_color: 0.15, 0.17, 0.22, 1
            on_release: app.open_settings_popup()

"""


class SignalCard(BoxLayout):
    symbol = StringProperty("")
    side = StringProperty("")
    side_color = ListProperty(GREY)
    line1 = StringProperty("")
    line2 = StringProperty("")
    reasons = StringProperty("")
    conf = NumericProperty(0)


class SettingsForm(BoxLayout):
    pass


def fmt(x):
    if x is None or x != x:
        return "-"
    return f"{x:,.2f}" if x >= 100 else f"{x:.5f}" if x < 10 else f"{x:.3f}"


class SignalsApp(App):
    market = StringProperty("binance")
    mode = StringProperty("standard")
    status = StringProperty("Loading…")
    stats_text = StringProperty("")
    busy = BooleanProperty(False)

    # ---------------------------------------------------------------- lifecycle
    def build(self):
        self.title = "Trading Signals"
        Window.clearcolor = (0.07, 0.08, 0.11, 1)
        self.store = JsonStore(os.path.join(self.user_data_dir, "state.json"))
        saved = self.store.get("settings")["v"] if self.store.exists("settings") else {}
        self.settings = {**DEFAULTS, **saved}
        ui = self.store.get("ui")["v"] if self.store.exists("ui") else {}
        self.market, self.mode = ui.get("market", "binance"), ui.get("mode", "standard")
        pk = self.store.get("pocket")["v"] if self.store.exists("pocket") else {}
        self.tracker = engine.PocketTracker.from_dict(pk)
        self.last_sides = {}
        self.results = []
        self._event = None
        root = Builder.load_string(KV)
        self._update_stats()
        Clock.schedule_once(lambda dt: self._first_run(), 0.3)
        return root

    def on_pause(self):
        return True                      # keep state when switching apps

    def on_resume(self):
        self.refresh()

    def _first_run(self):
        self._ask_notification_permission()
        if not self.store.exists("accepted"):
            self._show_disclaimer()
        self.refresh()
        self._reschedule()

    # ---------------------------------------------------------------- controls
    def set_market(self, m):
        if m != self.market:
            self.market = m
            self._save_ui()
            self.results = []
            self.root.ids.cards.clear_widgets()
            self._update_stats()
            self.status = "Loading…"
            self.refresh()
            self._reschedule()

    def set_mode(self, m):
        if m != self.mode:
            self.mode = m
            self._save_ui()
            self.status = "Loading…"
            self.refresh()
            self._reschedule()

    def _save_ui(self):
        self.store.put("ui", v={"market": self.market, "mode": self.mode})

    def _reschedule(self):
        if self._event:
            self._event.cancel()
        poll = engine.preset(self.market, self.mode)["poll"]
        self._event = Clock.schedule_interval(lambda dt: self.refresh(), poll)

    def symbols(self):
        key = "binance_symbols" if self.market == "binance" else "pocket_assets"
        return [s.strip() for s in self.settings[key].split(",") if s.strip()]

    # ---------------------------------------------------------------- refresh
    def refresh(self):
        if self.busy:
            return
        self.busy = True
        market, mode, syms, settings = self.market, self.mode, self.symbols(), dict(self.settings)
        threading.Thread(target=self._work, args=(market, mode, syms, settings), daemon=True).start()

    def _work(self, market, mode, syms, settings):
        results, new_alerts = [], []
        payout = float(settings["payout"]) / 100
        for sym in syms:
            try:
                sig = engine.analyze(sym, market, mode, settings)
                if market == "pocket":
                    for g in self.tracker.grade(sym, sig["price"]):
                        new_alerts.append((f"{g['result']}: {sym} {g['direction']}",
                                           f"entry {fmt(g['entry'])} → exit {fmt(g['exit'])}"))
                    if sig["side"] != "HOLD" and not sig.get("blocked") and not self.tracker.has_open(sym):
                        self.tracker.emit(sig, payout)
                        sig["emitted"] = True
                key = (market, mode, sym)
                active = sig["side"] != "HOLD" and not sig.get("blocked")
                if active and self.last_sides.get(key) != sig["side"]:
                    label = sig.get("direction") if market == "pocket" else sig["side"]
                    new_alerts.append((f"{label} {sym}",
                                       f"conf {sig['confidence']}% · {mode} · {sig['regime']}"))
                self.last_sides[key] = sig["side"] if active else "HOLD"
                results.append(sig)
            except Exception as e:  # network errors etc. — show on the card
                results.append({"symbol": sym, "error": str(e)[:160]})
        Clock.schedule_once(lambda dt: self._done(market, mode, results, new_alerts))

    def _done(self, market, mode, results, alerts):
        self.busy = False
        if market != self.market or mode != self.mode:
            self.refresh()              # user switched while loading: load the new view now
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
            extra = f" · session {'OPEN' if on else 'CLOSED'} ({self.settings['session_start']}-{self.settings['session_end']} UTC)"
        self.status = (f"{'Scalping' if mode == 'scalp' else 'Standard'} · {pr['tf']} (confirm {pr['htf']})"
                       f" · updated {time.strftime('%H:%M:%S')} · every {pr['poll']}s{extra}")
        if self.settings.get("notify"):
            for title, msg in alerts[:4]:
                self._notify(title, msg)

    def _render(self):
        box = self.root.ids.cards
        box.clear_widgets()
        for s in self.results:
            c = SignalCard(symbol=s["symbol"])
            if "error" in s:
                c.side, c.side_color = "ERROR", GREY
                c.line1 = s["error"]
                c.reasons = "Check the internet connection or the symbol name (Settings)."
                box.add_widget(c)
                continue
            blocked = s.get("blocked")
            label = s.get("direction", s["side"]) if self.market == "pocket" else s["side"]
            if label in ("HOLD", "WAIT"):
                label = "WAIT"
            c.side = label + (" (blocked)" if blocked and label != "WAIT" else "")
            c.side_color = AMBER if (blocked and label != "WAIT") else \
                GREEN if s["side"] == "BUY" else RED if s["side"] == "SELL" else GREY
            c.conf = s["confidence"]
            c.line1 = (f"Price [b]{fmt(s['price'])}[/b]   score {s['score']:+.2f}   "
                       f"confidence [b]{s['confidence']}%[/b]   {s['regime']}")
            if self.market == "binance":
                c.line2 = (f"Stop {fmt(s['stop'])}   Target {fmt(s['target'])}   ATR {fmt(s['atr'])}"
                           if s["side"] != "HOLD" else f"ATR {fmt(s['atr'])}")
            else:
                c.line2 = f"Expiry [b]{s['expiry_min']} min[/b]   suggested stake {s['stake']}"
                if s.get("emitted"):
                    c.line2 += "   [color=33dd77]● new signal[/color]"
                elif self.tracker.has_open(s["symbol"]):
                    c.line2 += "   (signal running)"
            why = s["notes"] + s["reasons"][:4]
            c.reasons = " · ".join(why) if why else "No strong setup"
            box.add_widget(c)

    def _update_stats(self):
        if self.market != "pocket":
            self.stats_text = "Signals only — the app never places trades. Spot can't short: SELL = exit / avoid."
            return
        st = self.tracker.stats(float(self.settings["payout"]) / 100)
        col = "33dd77" if st["winrate"] > st["breakeven"] else "ff5566"
        wr = f"[color={col}][b]{st['winrate']}%[/b][/color]" if st["signals"] else "—"
        self.stats_text = (f"Graded signals {st['signals']} · win rate {wr}"
                           f" (break-even {st['breakeven']}%) · simulated P/L {st['pnl']:+.2f}"
                           f" · running {st['pending']}")

    # ---------------------------------------------------------------- popups
    def _show_disclaimer(self):
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10))
        lbl = Factory.WrapLabel(font_size="14sp", text=(
            "[b]Risk warning[/b]\n\nNo indicator predicts the market with certainty. "
            "These are statistical signals and they can and do lose.\n\n"
            "Pocket Option: you need a win rate above the break-even (54% at 85% payout) just to "
            "avoid losing. Watch the graded win rate here before risking money.\n\n"
            "This app only shows signals. It never trades and never asks for API keys."))
        from kivy.uix.button import Button
        btn = Button(text="I understand", size_hint_y=None, height=dp(48), background_normal="",
                     background_color=(0.20, 0.47, 0.96, 1), bold=True)
        box.add_widget(lbl)
        box.add_widget(Factory.Widget())
        box.add_widget(btn)
        pop = Popup(title="Trading Signals", content=box, size_hint=(0.92, 0.7), auto_dismiss=False)
        btn.bind(on_release=lambda *_: (self.store.put("accepted", v=True), pop.dismiss()))
        pop.open()

    def open_settings_popup(self):
        from kivy.uix.button import Button
        from kivy.uix.checkbox import CheckBox
        from kivy.uix.label import Label
        from kivy.uix.scrollview import ScrollView
        fields = [("binance_symbols", "Binance symbols"), ("pocket_assets", "Pocket assets\n(forex: EURUSD=X)"),
                  ("payout", "Pocket payout %"), ("balance", "Balance (stake calc)"),
                  ("risk_pct", "Risk per trade %"), ("fee_pct", "Binance fee % per side"),
                  ("session_start", "Scalp session start (UTC h)"), ("session_end", "Scalp session end (UTC h)"),
                  ("data_host", "Binance data host")]
        form = SettingsForm(size_hint_y=None)
        form.bind(minimum_height=form.setter("height"))
        widgets = {}
        for key, label in fields:
            f = Factory.Field()
            f.label, f.value = label, str(self.settings[key])
            widgets[key] = f
            form.add_widget(f)
        row = BoxLayout(size_hint_y=None, height=dp(44))
        row.add_widget(Label(text="Notifications", size_hint_x=0.45, font_size="13sp"))
        cb = CheckBox(active=bool(self.settings.get("notify")))
        row.add_widget(cb)
        form.add_widget(row)
        sv = ScrollView()
        sv.add_widget(form)
        outer = BoxLayout(orientation="vertical", spacing=dp(8))
        outer.add_widget(sv)
        btns = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        save = Button(text="Save", background_normal="", background_color=(0.20, 0.47, 0.96, 1), bold=True)
        reset = Button(text="Reset Pocket stats", background_normal="", background_color=(0.30, 0.18, 0.20, 1))
        btns.add_widget(reset)
        btns.add_widget(save)
        outer.add_widget(btns)
        pop = Popup(title="Settings", content=outer, size_hint=(0.95, 0.9))

        def do_save(*_):
            for k, w in widgets.items():
                val = w.value.strip()
                if k not in ("binance_symbols", "pocket_assets", "data_host"):
                    try:
                        float(val)
                    except ValueError:
                        val = DEFAULTS[k]
                self.settings[k] = val or DEFAULTS[k]
            self.settings["notify"] = cb.active
            self.store.put("settings", v=self.settings)
            pop.dismiss()
            self.root.ids.cards.clear_widgets()
            self._update_stats()
            self.refresh()

        def do_reset(*_):
            self.tracker = engine.PocketTracker()
            self.store.put("pocket", v=self.tracker.to_dict())
            self._update_stats()

        save.bind(on_release=do_save)
        reset.bind(on_release=do_reset)
        pop.open()

    # ---------------------------------------------------------------- android
    def _ask_notification_permission(self):
        try:
            from android.permissions import request_permissions  # noqa
            request_permissions(["android.permission.POST_NOTIFICATIONS"])
        except Exception:
            pass

    def _notify(self, title, message):
        try:
            from plyer import notification
            notification.notify(title=title, message=message, app_name="Trading Signals", timeout=10)
        except Exception:
            pass


if __name__ == "__main__":
    SignalsApp().run()
