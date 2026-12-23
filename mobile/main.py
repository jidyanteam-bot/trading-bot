"""Trading Signals — Android app (Kivy).

Screens: Signals · Robot (virtual demo auto-trading) · Chart · History.
The app never places real trades and stores no API keys.
"""
import os
import threading
import time
from dataclasses import asdict

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.factory import Factory
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import BooleanProperty, ListProperty, NumericProperty, StringProperty
from kivy.storage.jsonstore import JsonStore
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.popup import Popup

import engine
import lab
import widgets  # noqa: F401  (registers CandleChart, Ring, Sparkline for KV)
import robot_runner
from robot import RobotConfig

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
    "notify": True,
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
LABELS = {s: l for s, l, _ in UNIVERSE}
GREEN, RED, GREY, AMBER, BLUE = (0.13, 0.70, 0.42, 1), (0.90, 0.27, 0.30, 1), (0.30, 0.33, 0.40, 1), \
    (0.95, 0.62, 0.15, 1), (0.20, 0.47, 0.96, 1)

KV = """
#:import dp kivy.metrics.dp
#:set BG (0.07, 0.08, 0.11, 1)
#:set CARD (0.12, 0.14, 0.19, 1)
#:set MUTED (0.60, 0.63, 0.70, 1)
#:set BLUE (0.20, 0.47, 0.96, 1)

<Pill@ToggleButton>:
    background_normal: ''
    background_down: ''
    background_color: BLUE if self.state == 'down' else (0.15, 0.17, 0.22, 1)
    color: 1, 1, 1, 1
    bold: True
    font_size: '14sp'
    allow_no_selection: False

<FlatButton@Button>:
    background_normal: ''
    background_color: BLUE
    color: 1, 1, 1, 1
    bold: True
    font_size: '15sp'
    size_hint_y: None
    height: dp(48)

<GhostButton@FlatButton>:
    background_color: 0.15, 0.17, 0.22, 1

<WrapLabel@Label>:
    size_hint_y: None
    text_size: self.width, None
    height: self.texture_size[1]
    halign: 'left'
    markup: True

<H2@WrapLabel>:
    bold: True
    font_size: '16sp'

<Card@BoxLayout>:
    orientation: 'vertical'
    size_hint_y: None
    height: self.minimum_height
    padding: dp(14)
    spacing: dp(8)
    canvas.before:
        Color:
            rgba: CARD
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(14)]

<RowButton@Button>:
    title: ''
    value: ''
    background_normal: ''
    background_color: 0.15, 0.17, 0.22, 1
    size_hint_y: None
    height: dp(56)
    text: '[color=999fb0]' + self.title + '[/color]\\n[b]' + self.value + '[/b]   ›'
    markup: True
    halign: 'left'
    valign: 'middle'
    text_size: self.width - dp(24), None
    font_size: '14sp'

<Field@BoxLayout>:
    label: ''
    value: ''
    size_hint_y: None
    height: dp(46)
    spacing: dp(8)
    Label:
        text: root.label
        size_hint_x: 0.5
        font_size: '13sp'
        text_size: self.size
        halign: 'left'
        valign: 'middle'
        color: MUTED
    TextInput:
        text: root.value
        multiline: False
        font_size: '15sp'
        padding: [dp(10), (self.height - self.line_height) / 2]
        background_color: 0.18, 0.20, 0.26, 1
        foreground_color: 1, 1, 1, 1
        cursor_color: 1, 1, 1, 1
        on_text: root.value = self.text

<DetailRow@BoxLayout>:
    k: ''
    v: ''
    size_hint_y: None
    height: dp(26)
    Label:
        text: root.k
        color: MUTED
        font_size: '13sp'
        text_size: self.size
        halign: 'left'
        valign: 'middle'
    Label:
        text: root.v
        bold: True
        font_size: '13sp'
        text_size: self.size
        halign: 'right'
        valign: 'middle'

<SignalCard>:
    orientation: 'vertical'
    size_hint_y: None
    height: self.minimum_height
    padding: dp(14)
    spacing: dp(6)
    canvas.before:
        Color:
            rgba: CARD
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(14)]
    BoxLayout:
        size_hint_y: None
        height: dp(34)
        Label:
            text: root.symbol + '   [size=12sp][color=999fb0]chart ›[/color][/size]'
            markup: True
            bold: True
            font_size: '18sp'
            text_size: self.size
            halign: 'left'
            valign: 'middle'
        Label:
            text: root.side
            bold: True
            font_size: '14sp'
            size_hint_x: None
            width: dp(112)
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
    BoxLayout:
        size_hint_y: None
        height: dp(7)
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
    WrapLabel:
        text: root.reasons
        font_size: '12sp'
        color: MUTED

<NavButton@ToggleButton>:
    group: 'nav'
    allow_no_selection: False
    background_normal: ''
    background_down: ''
    background_color: 0.09, 0.10, 0.14, 1
    color: (1, 1, 1, 1) if self.state == 'down' else (0.55, 0.58, 0.65, 1)
    bold: self.state == 'down'
    font_size: '13sp'
    canvas.after:
        Color:
            rgba: BLUE if self.state == 'down' else (0, 0, 0, 0)
        Rectangle:
            pos: self.x + self.width * 0.25, self.top - dp(3)
            size: self.width * 0.5, dp(3)

BoxLayout:
    orientation: 'vertical'
    canvas.before:
        Color:
            rgba: BG
        Rectangle:
            pos: self.pos
            size: self.size

    ScreenManager:
        id: sm

        # ============================================================ SIGNALS
        Screen:
            name: 'signals'
            BoxLayout:
                orientation: 'vertical'
                padding: dp(12)
                spacing: dp(10)
                BoxLayout:
                    size_hint_y: None
                    height: dp(40)
                    Label:
                        text: 'Signals'
                        bold: True
                        font_size: '22sp'
                        text_size: self.size
                        halign: 'left'
                        valign: 'middle'
                    Label:
                        text: '…' if app.busy else ''
                        size_hint_x: None
                        width: dp(30)
                        font_size: '22sp'
                    GhostButton:
                        text: 'Settings'
                        size_hint: None, None
                        width: dp(96)
                        height: dp(38)
                        font_size: '13sp'
                        on_release: app.open_settings_popup()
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
                    color: MUTED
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
                FlatButton:
                    text: 'Refresh'
                    on_release: app.refresh()

        # ============================================================ ROBOT
        Screen:
            name: 'robot'
            ScrollView:
                do_scroll_x: False
                BoxLayout:
                    orientation: 'vertical'
                    size_hint_y: None
                    height: self.minimum_height
                    padding: dp(12)
                    spacing: dp(12)
                    Label:
                        text: 'Demo robot'
                        bold: True
                        font_size: '22sp'
                        size_hint_y: None
                        height: dp(40)
                        text_size: self.size
                        halign: 'left'
                        valign: 'middle'
                    Card:
                        BoxLayout:
                            size_hint_y: None
                            height: dp(44)
                            WrapLabel:
                                text: '[color=999fb0]Virtual demo balance[/color]\\n[size=22sp][b]$' + app.r_balance + '[/b][/size]'
                                font_size: '13sp'
                            Label:
                                text: app.r_session
                                markup: True
                                font_size: '15sp'
                                bold: True
                                size_hint_x: None
                                width: dp(130)
                                text_size: self.size
                                halign: 'right'
                                valign: 'middle'

                    # ---------------- setup (hidden while running)
                    BoxLayout:
                        orientation: 'vertical'
                        size_hint_y: None
                        height: self.minimum_height if not app.r_running else 0
                        opacity: 0 if app.r_running else 1
                        disabled: app.r_running
                        spacing: dp(10)
                        Card:
                            H2:
                                text: 'Trade'
                            Field:
                                id: r_amount
                                label: 'Amount per trade ($)' if app.r_stake_mode == 'fixed' else 'Amount (% of balance)'
                                value: app.r_amount
                                on_value: app.r_amount = self.value
                            BoxLayout:
                                size_hint_y: None
                                height: dp(38)
                                spacing: dp(8)
                                Pill:
                                    text: 'Fixed $'
                                    group: 'stake'
                                    state: 'down' if app.r_stake_mode == 'fixed' else 'normal'
                                    on_release: app.r_stake_mode = 'fixed'
                                Pill:
                                    text: '% of balance'
                                    group: 'stake'
                                    state: 'down' if app.r_stake_mode == 'percent' else 'normal'
                                    on_release: app.r_stake_mode = 'percent'
                            WrapLabel:
                                text: 'Expiry time'
                                color: MUTED
                                font_size: '13sp'
                            BoxLayout:
                                size_hint_y: None
                                height: dp(38)
                                spacing: dp(8)
                                Pill:
                                    text: '1 min'
                                    group: 'exp'
                                    state: 'down' if app.r_expiry == 1 else 'normal'
                                    on_release: app.r_expiry = 1
                                Pill:
                                    text: '5 min'
                                    group: 'exp'
                                    state: 'down' if app.r_expiry == 5 else 'normal'
                                    on_release: app.r_expiry = 5
                                Pill:
                                    text: '15 min'
                                    group: 'exp'
                                    state: 'down' if app.r_expiry == 15 else 'normal'
                                    on_release: app.r_expiry = 15
                            BoxLayout:
                                size_hint_y: None
                                height: dp(38)
                                spacing: dp(8)
                                Pill:
                                    text: 'Standard presets'
                                    group: 'rmode'
                                    state: 'down' if app.r_mode == 'standard' else 'normal'
                                    on_release: app.r_mode = 'standard'
                                Pill:
                                    text: 'Scalping presets'
                                    group: 'rmode'
                                    state: 'down' if app.r_mode == 'scalp' else 'normal'
                                    on_release: app.r_mode = 'scalp'
                            RowButton:
                                title: 'Trading asset'
                                value: app.r_asset_label
                                on_release: app.open_asset_picker('robot')
                            RowButton:
                                title: 'Indicator'
                                value: app.r_method_title
                                on_release: app.open_method_picker()
                        Card:
                            H2:
                                text: 'Risk management'
                            Field:
                                label: 'Take profit — stop at +$'
                                value: app.r_tp
                                on_value: app.r_tp = self.value
                            Field:
                                label: 'Stop loss — stop at -$'
                                value: app.r_sl
                                on_value: app.r_sl = self.value
                            Field:
                                label: 'Max trades (0 = no limit)'
                                value: app.r_max
                                on_value: app.r_max = self.value
                            WrapLabel:
                                text: 'Stake never increases after a loss (no martingale).'
                                color: MUTED
                                font_size: '12sp'
                        Card:
                            H2:
                                text: 'Test before you start'
                            WrapLabel:
                                text: app.r_test
                                font_size: '13sp'
                            GhostButton:
                                text: 'Test this setup on recent candles'
                                on_release: app.robot_test()
                        FlatButton:
                            text: 'Start demo robot'
                            height: dp(54)
                            on_release: app.robot_start()
                        GhostButton:
                            text: 'Allow background running (battery)'
                            font_size: '13sp'
                            on_release: app.request_battery_exemption()
                        WrapLabel:
                            text: "Virtual money only — the robot never trades on a real broker. Pocket Option 'OTC' assets are prices generated by the broker itself and cannot be analysed from outside, so the robot uses real market prices."
                            color: MUTED
                            font_size: '12sp'

                    # ---------------- running panel
                    BoxLayout:
                        orientation: 'vertical'
                        size_hint_y: None
                        height: self.minimum_height if app.r_running else 0
                        opacity: 1 if app.r_running else 0
                        disabled: not app.r_running
                        spacing: dp(10)
                        Card:
                            RelativeLayout:
                                size_hint_y: None
                                height: dp(170)
                                Ring:
                                    progress: app.r_progress
                                    color: app.r_ring_color
                                    size_hint: None, None
                                    size: dp(150), dp(150)
                                    pos_hint: {'center_x': .5, 'center_y': .5}
                                Label:
                                    text: app.r_ring_text
                                    markup: True
                                    halign: 'center'
                                    font_size: '15sp'
                                    pos_hint: {'center_x': .5, 'center_y': .5}
                            WrapLabel:
                                text: app.r_trade_text
                                halign: 'center'
                                font_size: '14sp'
                            DetailRow:
                                k: 'Indicator'
                                v: app.r_method_title
                            DetailRow:
                                k: 'Asset'
                                v: app.r_asset_label
                            DetailRow:
                                k: 'Stake / expiry'
                                v: app.r_stake_text
                            DetailRow:
                                k: 'Take profit / stop loss'
                                v: '+$' + app.r_tp + ' / -$' + app.r_sl
                            DetailRow:
                                k: 'Trades this session'
                                v: app.r_count_text
                        WrapLabel:
                            text: 'Runs in the background — you can close the app. Live status and a countdown are in the notification bar.'
                            color: MUTED
                            font_size: '12sp'
                        BoxLayout:
                            size_hint_y: None
                            height: dp(50)
                            spacing: dp(8)
                            GhostButton:
                                text: 'Show chart'
                                on_release: app.robot_show_chart()
                            FlatButton:
                                text: 'Stop robot'
                                background_color: 0.85, 0.20, 0.35, 1
                                on_release: app.robot_stop()
                        Card:
                            H2:
                                text: 'Activity'
                            WrapLabel:
                                text: app.r_log
                                font_size: '12sp'
                                color: MUTED

        # ============================================================ CHART
        Screen:
            name: 'chart'
            BoxLayout:
                orientation: 'vertical'
                padding: dp(10)
                spacing: dp(8)
                BoxLayout:
                    size_hint_y: None
                    height: dp(44)
                    spacing: dp(8)
                    RowButton:
                        title: 'Asset'
                        value: app.c_symbol_label
                        height: dp(44)
                        on_release: app.open_asset_picker('chart')
                    RowButton:
                        title: 'Markers'
                        value: app.c_method_title
                        height: dp(44)
                        on_release: app.open_method_picker('chart')
                BoxLayout:
                    size_hint_y: None
                    height: dp(36)
                    spacing: dp(6)
                    Pill:
                        text: '1m'
                        group: 'ctf'
                        state: 'down' if app.c_tf == '1m' else 'normal'
                        on_release: app.set_chart_tf('1m')
                    Pill:
                        text: '5m'
                        group: 'ctf'
                        state: 'down' if app.c_tf == '5m' else 'normal'
                        on_release: app.set_chart_tf('5m')
                    Pill:
                        text: '15m'
                        group: 'ctf'
                        state: 'down' if app.c_tf == '15m' else 'normal'
                        on_release: app.set_chart_tf('15m')
                    Pill:
                        text: 'MACD'
                        group: 'csub'
                        state: 'down' if chart.sub == 'macd' else 'normal'
                        on_release: chart.sub = 'macd'
                    Pill:
                        text: 'RSI'
                        group: 'csub'
                        state: 'down' if chart.sub == 'rsi' else 'normal'
                        on_release: chart.sub = 'rsi'
                CandleChart:
                    id: chart
                WrapLabel:
                    text: app.c_info
                    font_size: '13sp'

        # ============================================================ HISTORY
        Screen:
            name: 'history'
            ScrollView:
                do_scroll_x: False
                BoxLayout:
                    orientation: 'vertical'
                    size_hint_y: None
                    height: self.minimum_height
                    padding: dp(12)
                    spacing: dp(12)
                    Label:
                        text: 'History'
                        bold: True
                        font_size: '22sp'
                        size_hint_y: None
                        height: dp(40)
                        text_size: self.size
                        halign: 'left'
                        valign: 'middle'
                    Card:
                        H2:
                            text: 'Demo robot results'
                        WrapLabel:
                            text: app.h_robot
                            font_size: '14sp'
                        Sparkline:
                            values: app.h_curve
                            size_hint_y: None
                            height: dp(110)
                    Card:
                        H2:
                            text: 'Pocket signal tracker'
                        WrapLabel:
                            text: app.h_pocket
                            font_size: '14sp'
                    Card:
                        H2:
                            text: 'Last trades'
                        WrapLabel:
                            text: app.h_trades
                            font_size: '12sp'
                    BoxLayout:
                        size_hint_y: None
                        height: dp(48)
                        spacing: dp(8)
                        GhostButton:
                            text: 'Reset demo ($1,000)'
                            on_release: app.robot_reset()
                        GhostButton:
                            text: 'Reset signal stats'
                            on_release: app.reset_pocket_stats()

    BoxLayout:
        size_hint_y: None
        height: dp(56)
        NavButton:
            text: 'Signals'
            state: 'down'
            on_release: app.go('signals')
        NavButton:
            id: nav_robot
            text: 'Robot' + (' •' if app.r_running else '')
            on_release: app.go('robot')
        NavButton:
            id: nav_chart
            text: 'Chart'
            on_release: app.go('chart')
        NavButton:
            text: 'History'
            on_release: app.go('history')
"""


class SignalCard(BoxLayout):
    symbol = StringProperty("")
    side = StringProperty("")
    side_color = ListProperty(GREY)
    line1 = StringProperty("")
    line2 = StringProperty("")
    reasons = StringProperty("")
    conf = NumericProperty(0)

    def on_touch_up(self, touch):
        if self.collide_point(*touch.pos) and abs(touch.oy - touch.y) < dp(10):
            App.get_running_app().open_chart(self.symbol)
            return True
        return super().on_touch_up(touch)


def fmt(x):
    if x is None or x != x:
        return "-"
    return f"{x:,.2f}" if x >= 100 else f"{x:.5f}" if x < 10 else f"{x:.3f}"


def label_of(sym):
    return LABELS.get(sym, sym)


class SignalsApp(App):
    # signals
    market = StringProperty("binance")
    mode = StringProperty("standard")
    status = StringProperty("Loading…")
    stats_text = StringProperty("")
    busy = BooleanProperty(False)
    # robot
    r_running = BooleanProperty(False)
    r_balance = StringProperty("1,000.00")
    r_session = StringProperty("")
    r_amount = StringProperty("2")
    r_stake_mode = StringProperty("fixed")
    r_expiry = NumericProperty(1)
    r_mode = StringProperty("standard")
    r_asset = StringProperty("AUTO")
    r_asset_label = StringProperty("Auto — strongest signal")
    r_method = StringProperty("ensemble")
    r_method_title = StringProperty(lab.METHOD_TITLES["ensemble"])
    r_tp = StringProperty("20")
    r_sl = StringProperty("20")
    r_max = StringProperty("50")
    r_test = StringProperty("See how this indicator would have done on the last ~12 hours of 1-minute candles.")
    r_progress = NumericProperty(0)
    r_ring_text = StringProperty("")
    r_ring_color = ListProperty(BLUE)
    r_trade_text = StringProperty("")
    r_stake_text = StringProperty("")
    r_count_text = StringProperty("")
    r_log = StringProperty("")
    # chart
    c_symbol = StringProperty("BTC/USDT")
    c_symbol_label = StringProperty("Bitcoin")
    c_method = StringProperty("ensemble")
    c_method_title = StringProperty(lab.METHOD_TITLES["ensemble"])
    c_tf = StringProperty("1m")
    c_info = StringProperty("")
    # history
    h_robot = StringProperty("")
    h_pocket = StringProperty("")
    h_trades = StringProperty("")
    h_curve = ListProperty([])

    # ================================================================ lifecycle
    def build(self):
        self.title = "Trading Signals"
        Window.clearcolor = (0.07, 0.08, 0.11, 1)
        self.store = JsonStore(os.path.join(self.user_data_dir, "state.json"))
        get = lambda k, d: self.store.get(k)["v"] if self.store.exists(k) else d  # noqa: E731
        self.settings = {**DEFAULTS, **get("settings", {})}
        ui = get("ui", {})
        self.market, self.mode = ui.get("market", "binance"), ui.get("mode", "standard")
        self.tracker = engine.PocketTracker.from_dict(get("pocket", {}))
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
        self._chart_busy = False
        root = Builder.load_string(KV)
        self.sm = root.ids.sm
        self.chart = root.ids.chart
        self._update_stats()
        self._robot_ui()
        Clock.schedule_once(lambda dt: self._first_run(), 0.3)
        Clock.schedule_interval(lambda dt: self._tick(), 1)
        Clock.schedule_interval(lambda dt: self.load_chart() if self.sm.current == "chart" else None, 20)
        return root

    def on_pause(self):
        return True                      # the robot keeps running in its own service

    def on_resume(self):
        self.refresh()
        self._poll_state(force=True)

    def _first_run(self):
        self._ask_notification_permission()
        if not self.store.exists("accepted"):
            self._show_disclaimer()
        self.refresh()
        self._reschedule()
        self._poll_state(force=True)

    def go(self, name):
        self.sm.current = name
        if name == "chart":
            self.load_chart()
        elif name == "history":
            self._history_ui()

    # ================================================================ SIGNALS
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
        self._event = Clock.schedule_interval(lambda dt: self.refresh(), engine.preset(self.market, self.mode)["poll"])

    def symbols(self, market=None):
        key = "binance_symbols" if (market or self.market) == "binance" else "pocket_assets"
        return [s.strip() for s in self.settings[key].split(",") if s.strip()]

    def refresh(self):
        if self.busy:
            return
        self.busy = True
        args = (self.market, self.mode, self.symbols(), dict(self.settings))
        threading.Thread(target=self._work, args=args, daemon=True).start()

    def _work(self, market, mode, syms, settings):
        results, alerts = [], []
        payout = float(settings["payout"]) / 100
        for sym in syms:
            try:
                sig = engine.analyze(sym, market, mode, settings)
                if market == "pocket":
                    for g in self.tracker.grade(sym, sig["price"]):
                        alerts.append((f"{g['result']}: {sym} {g['direction']}",
                                       f"entry {fmt(g['entry'])} to exit {fmt(g['exit'])}"))
                    if sig["side"] != "HOLD" and not sig.get("blocked") and not self.tracker.has_open(sym):
                        self.tracker.emit(sig, payout)
                        sig["emitted"] = True
                key = (market, mode, sym)
                active = sig["side"] != "HOLD" and not sig.get("blocked")
                if active and self.last_sides.get(key) != sig["side"]:
                    label = sig.get("direction") if market == "pocket" else sig["side"]
                    alerts.append((f"{label} {sym}", f"conf {sig['confidence']}% · {mode} · {sig['regime']}"))
                self.last_sides[key] = sig["side"] if active else "HOLD"
                results.append(sig)
            except Exception as e:
                results.append({"symbol": sym, "error": str(e)[:160]})
        Clock.schedule_once(lambda dt: self._done(market, mode, results, alerts))

    def _done(self, market, mode, results, alerts):
        self.busy = False
        if market != self.market or mode != self.mode:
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
                c.side, c.side_color, c.line1 = "ERROR", GREY, s["error"]
                c.reasons = "Check the internet connection or the symbol name (Settings)."
                box.add_widget(c)
                continue
            blocked = s.get("blocked")
            label = s.get("direction", s["side"]) if self.market == "pocket" else s["side"]
            label = "WAIT" if label in ("HOLD", "WAIT") else label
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
                    c.line2 += "   [color=33dd77]• new signal[/color]"
                elif self.tracker.has_open(s["symbol"]):
                    c.line2 += "   (signal running)"
            why = s["notes"] + s["reasons"][:4]
            c.reasons = " · ".join(why) if why else "No strong setup"
            box.add_widget(c)

    def _update_stats(self):
        if self.market != "pocket":
            self.stats_text = "Signals only. Spot can't short: SELL = exit / avoid. Tap a card for its chart."
            return
        st = self.tracker.stats(float(self.settings["payout"]) / 100)
        col = "33dd77" if st["winrate"] > st["breakeven"] else "ff5566"
        wr = f"[color={col}][b]{st['winrate']}%[/b][/color]" if st["signals"] else "—"
        self.stats_text = (f"Graded signals {st['signals']} · win rate {wr} (break-even {st['breakeven']}%)"
                           f" · simulated P/L {st['pnl']:+.2f} · running {st['pending']}")

    # ================================================================ ROBOT
    def _load_robot_form(self):
        c = self.robot.cfg
        self.r_amount, self.r_stake_mode, self.r_expiry = f"{c.amount:g}", c.stake_mode, c.expiry_min
        self.r_mode, self.r_tp, self.r_sl, self.r_max = c.mode, f"{c.take_profit:g}", f"{c.stop_loss:g}", str(c.max_trades)
        self.set_robot_asset(c.asset)
        self.set_robot_method(c.method)

    def set_robot_asset(self, sym):
        self.r_asset = sym
        self.r_asset_label = "Auto — strongest signal" if sym == "AUTO" else f"{label_of(sym)}  ({sym})"

    def set_robot_method(self, key):
        self.r_method, self.r_method_title = key, lab.METHOD_TITLES[key]

    def _num(self, s, default):
        try:
            return max(0.0, float(str(s).replace("$", "").replace(",", "").strip()))
        except ValueError:
            return default

    def _form_config(self) -> RobotConfig:
        return RobotConfig(asset=self.r_asset, watchlist=self.symbols("pocket"), method=self.r_method,
                           mode=self.r_mode, expiry_min=int(self.r_expiry), stake_mode=self.r_stake_mode,
                           amount=self._num(self.r_amount, 2.0),
                           payout=float(self.settings["payout"]) / 100,
                           take_profit=self._num(self.r_tp, 20), stop_loss=self._num(self.r_sl, 20),
                           max_trades=int(self._num(self.r_max, 50)))

    def robot_start(self):
        cfg = self._form_config()
        if cfg.amount <= 0:
            self.r_test = "[color=ff5566]Enter an amount above 0.[/color]"
            return
        robot_runner.push_command(self.data_dir, "start", cfg=asdict(cfg), settings=dict(self.settings))
        self.r_running, self.r_trade_text = True, "Starting the background robot…"
        self._ensure_runner()
        if IS_ANDROID and not self.store.exists("battery_asked"):
            self.store.put("battery_asked", v=True)
            Clock.schedule_once(lambda dt: self.request_battery_exemption(), 1.5)

    def robot_stop(self):
        robot_runner.push_command(self.data_dir, "stop")
        self.r_trade_text = "Stopping…"
        self._ensure_runner()

    def robot_reset(self):
        if robot_runner.is_active(robot_runner.read_state(self.data_dir)):
            robot_runner.push_command(self.data_dir, "reset", balance=1000.0)
            self._ensure_runner()
        else:                            # no executor running: safe to write directly
            robot_runner.write_state(self.data_dir, {"robot": None, "log": [], "settings": dict(self.settings)})
        self._poll_state(force=True)
        self._history_ui()

    def robot_show_chart(self):
        t = self.robot.open
        sym = t.asset if t else (self.r_asset if self.r_asset != "AUTO" else self.symbols("pocket")[0])
        self.c_method, self.c_method_title = self.r_method, lab.METHOD_TITLES[self.r_method]
        self.open_chart(sym)

    # ---------------------------------------------------------------- executor (service / thread)
    def _ensure_runner(self):
        if IS_ANDROID:
            try:
                from jnius import autoclass
                svc = autoclass(SERVICE_CLASS)
                act = autoclass("org.kivy.android.PythonActivity").mActivity
                svc.start(act, "", "Demo robot", "Running in the background", "")
            except Exception as e:
                self.r_log = f"Could not start the background service: {str(e)[:120]}\n" + self.r_log
        elif not (self._thread and self._thread.is_alive()):
            def notify(title, msg):
                Clock.schedule_once(lambda dt: self._notify(title, msg))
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
            self.r_log = "\n".join(self.state.get("log", [])[:12])
            self._robot_ui()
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
            self.r_test = "Background running settings exist only on Android."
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
                self.r_test = "[color=33dd77]Background running is already allowed.[/color]"
                return
            act.startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + pkg)))
        except Exception as e:
            self.r_test = f"Open Settings > Apps > Trading Signals > Battery > Unrestricted. ({str(e)[:60]})"

    def _robot_ui(self):
        r = self.robot
        self.r_running = r.running or r.open is not None
        self.r_balance = f"{r.equity():,.2f}"
        pnl = r.session_pnl
        if r.running or r.session_trades:
            col = "33dd77" if pnl >= 0 else "ff5566"
            self.r_session = f"[color=999fb0]session[/color]\n[color={col}]{pnl:+.2f}[/color]"
        else:
            self.r_session = ""
        c = r.cfg
        self.r_stake_text = (f"${c.amount:g}" if c.stake_mode == "fixed" else f"{c.amount:g}% of balance") + \
            f" · {c.expiry_min} min"
        self.r_count_text = f"{r.session_trades}" + (f" / {c.max_trades}" if c.max_trades else "")
        if r.open:
            t = r.open
            col = "33dd77" if t.direction == "CALL" else "ff5566"
            self.r_trade_text = (f"[b][color={col}]{t.direction}[/color] {label_of(t.asset)}[/b]  "
                                 f"${t.stake:.2f} @ {t.entry:g}")
        elif not r.running and r.stop_reason:
            self.r_trade_text = f"Stopped: {r.stop_reason}"
        elif r.running:
            self.r_trade_text = "Scanning " + (label_of(c.asset) if c.asset != "AUTO" else
                                               ", ".join(label_of(a) for a in c.watchlist)) + " for a signal…"
        if not self.r_log and r.stop_reason:
            self.r_log = "Last session: " + r.stop_reason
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
            self.r_ring_color = GREEN if t.direction == "CALL" else RED
            self.r_ring_text = (f"[size=30sp][b]{int(left // 60):02d}:{int(left % 60):02d}[/b][/size]\n"
                                f"[color=999fb0]{'settling…' if left == 0 else 'to expiry'}[/color]")
        elif self.robot.running:
            self.r_progress = (time.time() % 15) / 15
            self.r_ring_color = BLUE
            self.r_ring_text = "[b]Scanning[/b]\n[color=999fb0]next check ≤15s[/color]"
        else:
            self.r_progress, self.r_ring_text = 0, ""

    def robot_test(self):
        cfg = self._form_config()
        assets = cfg.watchlist if cfg.asset == "AUTO" else [cfg.asset]
        self.r_test = f"Testing {lab.METHOD_TITLES[cfg.method]} on {len(assets)} asset(s)…"
        settings = dict(self.settings)

        def work():
            lines, W, N = [], 0, 0
            for a in assets:
                try:
                    s = lab.analyze(a, cfg.method, cfg.mode, cfg.expiry_min, settings, self.models, keep=True)
                    res = lab.binary_backtest(s["ind"], cfg.method, s["cfg"], s["horizon"], cfg.payout,
                                              model=s.get("model"))
                    W, N = W + res["wins"], N + res["trades"]
                    extra = " (unseen candles only)" if cfg.method == "ai" else ""
                    lines.append(f"{label_of(a)}: {res['trades']} trades, {res['winrate']}% won{extra}")
                except Exception as e:
                    lines.append(f"{label_of(a)}: error {str(e)[:60]}")
            be = round(100 / (1 + cfg.payout), 1)
            kind, why = lab.verdict(W, N, be)
            col = {"edge": "33dd77", "losing": "ff5566"}.get(kind, "f5a524")
            head = {"edge": "Statistical edge found", "losing": "This setup loses",
                    "unproven": "No proven edge"}[kind]
            wr = round(100 * W / N, 1) if N else 0
            txt = (f"[b][color={col}]{head}[/color][/b]\nTotal {N} trades · {wr}% won · break-even {be}%\n"
                   f"{why}\n[color=999fb0]" + "\n".join(lines) +
                   "\nPast results don't guarantee future ones.[/color]")
            Clock.schedule_once(lambda dt: setattr(self, "r_test", txt))
        threading.Thread(target=work, daemon=True).start()

    # ================================================================ CHART
    def open_chart(self, symbol):
        self.c_symbol, self.c_symbol_label = symbol, label_of(symbol)
        self.root.ids.nav_chart.state = "down"
        for b in self.root.ids.nav_chart.get_widgets("nav"):
            if b is not self.root.ids.nav_chart:
                b.state = "normal"
        self.go("chart")

    def set_chart_tf(self, tf):
        self.c_tf = tf
        self.load_chart()

    def load_chart(self):
        if self._chart_busy:
            return
        self._chart_busy = True
        sym, method, tf, settings = self.c_symbol, self.c_method, self.c_tf, dict(self.settings)
        self.chart.message = f"Loading {label_of(sym)} {tf}…"
        expiry = int(self.r_expiry) if method == "ai" else 3

        def work():
            try:
                s = lab.analyze(sym, method, self.r_mode, expiry, settings, self.models, tf=tf, keep=True)
                first = len(s["ind"]["close"]) - 80
                marks = lab.history_markers(s["ind"], method, s["cfg"], first, s.get("model"))
                res = lab.binary_backtest(s["ind"], method, s["cfg"], s["horizon"],
                                          float(settings["payout"]) / 100, model=s.get("model"))
                Clock.schedule_once(lambda dt: self._chart_done(sym, s, marks, res))
            except Exception as e:
                msg = str(e)[:100]
                Clock.schedule_once(lambda dt: self._chart_error(msg))
        threading.Thread(target=work, daemon=True).start()

    def _chart_error(self, msg):
        self._chart_busy = False
        self.chart.bars = None
        self.chart.message = "Could not load chart: " + msg

    def _chart_done(self, sym, s, marks, res):
        self._chart_busy = False
        if sym != self.c_symbol:
            self.load_chart()
            return
        self.chart.ind, self.chart.markers = s["ind"], marks
        t = self.robot.open
        self.chart.entry = t.entry if (t and t.asset == sym) else 0
        self.chart.bars = s["bars"]
        col = "33dd77" if s["side"] == "BUY" else "ff5566" if s["side"] == "SELL" else "999fb0"
        side = {"BUY": "BUY / CALL", "SELL": "SELL / PUT"}.get(s["side"], "WAIT")
        kind, why = lab.verdict(res["wins"], res["trades"], res["breakeven"])
        self.c_info = (f"Now: [b][color={col}]{side}[/color][/b]  confidence {s['confidence']}%  ·  "
                       f"{' · '.join(s['reasons'][:3])}\n"
                       f"[color=999fb0]Arrows = past {lab.METHOD_TITLES[s['method']]} signals. "
                       f"Over the loaded candles ({s['horizon']}-candle expiry): {res['trades']} trades, "
                       f"{res['winrate']}% won vs {res['breakeven']}% break-even — {why}. "
                       f"Yellow dashed line = open robot trade.[/color]")

    # ================================================================ HISTORY
    def _history_ui(self):
        r = self.robot
        st = r.stats()
        if st["trades"]:
            kind, why = lab.verdict(st["wins"], st["trades"], st["breakeven"])
            col = "33dd77" if st["pnl"] >= 0 else "ff5566"
            self.h_robot = (f"{st['trades']} trades · {st['winrate']}% won (break-even {st['breakeven']}%)\n"
                            f"Total P/L [b][color={col}]{st['pnl']:+.2f}[/color][/b] · balance ${r.balance:,.2f}\n"
                            f"[color=999fb0]{why}[/color]")
        else:
            self.h_robot = "No demo trades yet. Start the robot from the Robot tab."
        self.h_curve = r.equity_curve()
        pk = self.tracker.stats(float(self.settings["payout"]) / 100)
        self.h_pocket = (f"{pk['signals']} graded signals · {pk['winrate']}% won (break-even {pk['breakeven']}%)"
                         f" · simulated P/L {pk['pnl']:+.2f}" if pk["signals"] else
                         "No graded Pocket signals yet (Signals tab, Pocket Option).")
        rows = []
        for t in reversed(r.history[-40:]):
            col = {"WIN": "33dd77", "LOSS": "ff5566"}.get(t.result, "999fb0")
            rows.append(f"{time.strftime('%d/%m %H:%M', time.localtime(t.opened))}  {t.direction:4} "
                        f"{label_of(t.asset):10}  [color={col}]{t.result} {t.pnl:+.2f}[/color]  "
                        f"{lab.METHOD_TITLES.get(t.method, t.method)}")
        self.h_trades = "\n".join(rows) or "—"

    def reset_pocket_stats(self):
        self.tracker = engine.PocketTracker()
        self.store.put("pocket", v=self.tracker.to_dict())
        self._update_stats()
        self._history_ui()

    # ================================================================ pickers
    def open_asset_picker(self, target):
        from kivy.uix.button import Button
        from kivy.uix.scrollview import ScrollView
        from kivy.uix.textinput import TextInput
        outer = BoxLayout(orientation="vertical", spacing=dp(8))
        search = TextInput(hint_text="Search or type a symbol (e.g. AVAX/USDT, NZDUSD=X)", multiline=False,
                           size_hint_y=None, height=dp(44), font_size="14sp")
        outer.add_widget(search)
        lst = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4))
        lst.bind(minimum_height=lst.setter("height"))
        sv = ScrollView()
        sv.add_widget(lst)
        outer.add_widget(sv)
        pop = Popup(title="Trading asset", content=outer, size_hint=(0.95, 0.9))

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
            if target == "robot" and not q:
                b = Button(text="[b]Auto selection[/b]\n[color=999fb0]trades the asset with the strongest signal "
                                "in your watchlist (Settings, Pocket assets)[/color]", markup=True,
                           size_hint_y=None, height=dp(64), background_normal="",
                           background_color=(0.20, 0.47, 0.96, 1) if self.r_asset == "AUTO" else (0.15, 0.17, 0.22, 1),
                           halign="left", valign="middle", font_size="13sp")
                b.bind(size=lambda w, *_: setattr(w, "text_size", (w.width - dp(20), None)))
                b.bind(on_release=lambda *_: choose("AUTO"))
                lst.add_widget(b)
            items = [u for u in UNIVERSE if q in u[0].lower() or q in u[1].lower()]
            if q and not items:
                items = [(search.text.strip().upper(), "custom symbol", "Custom")]
            current = self.r_asset if target == "robot" else self.c_symbol
            for sym, name, group in items:
                b = Button(text=f"[b]{name}[/b]   [color=999fb0]{sym} · {group}[/color]", markup=True,
                           size_hint_y=None, height=dp(48), background_normal="",
                           background_color=(0.20, 0.47, 0.96, 1) if sym == current else (0.15, 0.17, 0.22, 1),
                           halign="left", valign="middle", font_size="14sp")
                b.bind(size=lambda w, *_: setattr(w, "text_size", (w.width - dp(20), None)))
                b.bind(on_release=lambda _b, s=sym: choose(s))
                lst.add_widget(b)
        search.bind(text=fill)
        fill()
        pop.open()

    def open_method_picker(self, target="robot"):
        from kivy.uix.button import Button
        from kivy.uix.scrollview import ScrollView
        lst = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6))
        lst.bind(minimum_height=lst.setter("height"))
        sv = ScrollView()
        sv.add_widget(lst)
        pop = Popup(title="Indicator", content=sv, size_hint=(0.95, 0.9))
        current = self.r_method if target == "robot" else self.c_method
        for key, title, desc in lab.METHODS:
            b = Button(text=f"[b]{title}[/b]\n[color=b0b5c3]{desc}[/color]", markup=True, size_hint_y=None,
                       height=dp(78), background_normal="", halign="left", valign="middle", font_size="13sp",
                       background_color=(0.20, 0.47, 0.96, 1) if key == current else (0.15, 0.17, 0.22, 1))
            b.bind(size=lambda w, *_: setattr(w, "text_size", (w.width - dp(20), None)))

            def pick(_b, k=key):
                pop.dismiss()
                if target == "robot":
                    self.set_robot_method(k)
                else:
                    self.c_method, self.c_method_title = k, lab.METHOD_TITLES[k]
                    self.load_chart()
            b.bind(on_release=pick)
            lst.add_widget(b)
        pop.open()

    # ================================================================ popups
    def _show_disclaimer(self):
        from kivy.uix.button import Button
        box = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(10))
        box.add_widget(Factory.WrapLabel(font_size="14sp", text=(
            "[b]Risk warning[/b]\n\nNo indicator — and no 'AI' — predicts the market with certainty. "
            "These are statistical signals and they can and do lose.\n\n"
            "At 85% payout you need to win more than 54% of trades just to break even. "
            "The app measures every indicator on real candles and tells you when an edge is not proven.\n\n"
            "The demo robot uses virtual money only. The app never trades on a real account and "
            "never asks for API keys.")))
        box.add_widget(Factory.Widget())
        btn = Button(text="I understand", size_hint_y=None, height=dp(48), background_normal="",
                     background_color=BLUE, bold=True)
        box.add_widget(btn)
        pop = Popup(title="Trading Signals", content=box, size_hint=(0.92, 0.75), auto_dismiss=False)
        btn.bind(on_release=lambda *_: (self.store.put("accepted", v=True), pop.dismiss()))
        pop.open()

    def open_settings_popup(self):
        from kivy.uix.button import Button
        from kivy.uix.checkbox import CheckBox
        from kivy.uix.label import Label
        from kivy.uix.scrollview import ScrollView
        fields = [("binance_symbols", "Binance symbols"), ("pocket_assets", "Pocket assets /\nrobot watchlist"),
                  ("payout", "Payout %"), ("balance", "Balance (stake calc)"),
                  ("risk_pct", "Risk per trade %"), ("fee_pct", "Binance fee % per side"),
                  ("session_start", "Scalp session start\n(UTC hour)"), ("session_end", "Scalp session end\n(UTC hour)"),
                  ("data_host", "Binance data host")]
        form = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(6), size_hint_y=None)
        form.bind(minimum_height=form.setter("height"))
        widgets_ = {}
        for key, label in fields:
            f = Factory.Field()
            f.label, f.value = label, str(self.settings[key])
            widgets_[key] = f
            form.add_widget(f)
        row = BoxLayout(size_hint_y=None, height=dp(44))
        row.add_widget(Label(text="Notifications", size_hint_x=0.5, font_size="13sp"))
        cb = CheckBox(active=bool(self.settings.get("notify")))
        row.add_widget(cb)
        form.add_widget(row)
        sv = ScrollView()
        sv.add_widget(form)
        outer = BoxLayout(orientation="vertical", spacing=dp(8))
        outer.add_widget(sv)
        save = Button(text="Save", size_hint_y=None, height=dp(48), background_normal="",
                      background_color=BLUE, bold=True)
        outer.add_widget(save)
        pop = Popup(title="Settings", content=outer, size_hint=(0.95, 0.9))

        def do_save(*_):
            for k, w in widgets_.items():
                val = w.value.strip()
                if k not in ("binance_symbols", "pocket_assets", "data_host"):
                    try:
                        float(val)
                    except ValueError:
                        val = DEFAULTS[k]
                self.settings[k] = val or DEFAULTS[k]
            self.settings["notify"] = cb.active
            self.store.put("settings", v=self.settings)
            if robot_runner.is_active(self.state):
                robot_runner.push_command(self.data_dir, "settings", settings=dict(self.settings))
            pop.dismiss()
            self.root.ids.cards.clear_widgets()
            self._update_stats()
            self.refresh()

        save.bind(on_release=do_save)
        pop.open()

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
            notification.notify(title=title, message=message, app_name="Trading Signals", timeout=10)
        except Exception:
            pass


if __name__ == "__main__":
    SignalsApp().run()
