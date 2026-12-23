"""Custom Kivy widgets drawn directly on the GPU canvas: candlestick chart with
indicators and signal markers, a countdown ring and an equity sparkline."""
from kivy.core.text import Label as CoreLabel
from kivy.graphics import Color, Line, Rectangle, Triangle
from kivy.metrics import dp, sp
from kivy.properties import ListProperty, NumericProperty, ObjectProperty, StringProperty
from kivy.uix.widget import Widget

UP, DOWN = (0.13, 0.70, 0.42, 1), (0.90, 0.27, 0.30, 1)
GRID, TEXT = (1, 1, 1, 0.06), (0.62, 0.65, 0.72, 1)
EMA_F, EMA_S = (0.98, 0.70, 0.20, 1), (0.35, 0.60, 1.0, 1)


def _text(txt, size=10, color=TEXT, bold=False):
    lbl = CoreLabel(text=txt, font_size=sp(size), color=color, bold=bold)
    lbl.refresh()
    return lbl.texture


def fmt_price(v):
    a = abs(v)
    return f"{v:,.2f}" if a >= 100 else f"{v:.4f}" if a >= 1 else f"{v:.6f}"


class CandleChart(Widget):
    bars = ObjectProperty(None, allownone=True)     # engine bars dict
    ind = ObjectProperty(None, allownone=True)      # engine.compute output
    markers = ListProperty([])                      # [(index, "BUY"/"SELL")]
    entry = NumericProperty(0)                      # open trade price (0 = none)
    sub = StringProperty("macd")                    # macd | rsi
    visible = NumericProperty(80)
    message = StringProperty("Loading chart…")

    def __init__(self, **kw):
        super().__init__(**kw)
        self.bind(pos=self.redraw, size=self.redraw, bars=self.redraw, markers=self.redraw,
                  entry=self.redraw, sub=self.redraw, message=self.redraw, visible=self.redraw)

    def redraw(self, *_):
        self.canvas.clear()
        x0, y0, w, h = self.x, self.y, self.width, self.height
        with self.canvas:
            Color(0.09, 0.10, 0.14, 1)
            Rectangle(pos=self.pos, size=self.size)
        if not self.bars or not self.ind or w < 50 or h < 50:
            tex = _text(self.message, 13)
            with self.canvas:
                Color(1, 1, 1, 1)
                Rectangle(texture=tex, size=tex.size, pos=(x0 + (w - tex.width) / 2, y0 + (h - tex.height) / 2))
            return
        o, hi_, lo_, c = self.bars["open"], self.bars["high"], self.bars["low"], self.bars["close"]
        ef, es = self.ind["ema_fast"], self.ind["ema_slow"]
        n = len(c)
        k = int(min(self.visible, n))
        s = n - k
        axis = dp(64)
        pw = w - axis
        sub_h = h * 0.22
        py0, ph = y0 + sub_h + dp(8), h - sub_h - dp(8)
        lo = min(min(lo_[s:]), min(ef[s:]), min(es[s:]))
        hi = max(max(hi_[s:]), max(ef[s:]), max(es[s:]))
        if self.entry:
            lo, hi = min(lo, self.entry), max(hi, self.entry)
        pad = (hi - lo) * 0.08 or hi * 0.001 or 1
        lo, hi = lo - pad, hi + pad

        def Y(v):
            return py0 + (v - lo) / (hi - lo) * ph

        cw = pw / k
        X = lambda j: x0 + j * cw + cw / 2  # noqa: E731
        with self.canvas:
            # grid + price axis
            for g in range(5):
                v = lo + (hi - lo) * (g + 0.5) / 5
                Color(*GRID)
                Line(points=[x0, Y(v), x0 + pw, Y(v)], width=1)
                tex = _text(fmt_price(v), 9)
                Color(1, 1, 1, 1)
                Rectangle(texture=tex, size=tex.size, pos=(x0 + pw + dp(4), Y(v) - tex.height / 2))
            # candles
            for j in range(k):
                i = s + j
                Color(*(UP if c[i] >= o[i] else DOWN))
                Line(points=[X(j), Y(lo_[i]), X(j), Y(hi_[i])], width=1)
                top, bot = Y(max(o[i], c[i])), Y(min(o[i], c[i]))
                Rectangle(pos=(X(j) - cw * 0.36, bot), size=(max(cw * 0.72, 1), max(top - bot, 1)))
            # EMAs
            for arr, col in ((ef, EMA_F), (es, EMA_S)):
                Color(*col)
                Line(points=[p for j in range(k) for p in (X(j), Y(arr[s + j]))], width=dp(1.1))
            # signal markers
            m = dp(6)
            for i, side in self.markers:
                if i < s:
                    continue
                xj = X(i - s)
                if side == "BUY":
                    yb = Y(lo_[i]) - dp(4)
                    Color(*UP)
                    Triangle(points=[xj - m, yb - 1.6 * m, xj + m, yb - 1.6 * m, xj, yb])
                else:
                    yt = Y(hi_[i]) + dp(4)
                    Color(*DOWN)
                    Triangle(points=[xj - m, yt + 1.6 * m, xj + m, yt + 1.6 * m, xj, yt])
            # open trade entry
            if self.entry:
                Color(0.98, 0.85, 0.30, 1)
                Line(points=[x0, Y(self.entry), x0 + pw, Y(self.entry)], width=1, dash_length=6, dash_offset=4)
            # last price tag
            last = c[-1]
            Color(*(UP if c[-1] >= o[-1] else DOWN))
            Rectangle(pos=(x0 + pw, Y(last) - dp(9)), size=(axis, dp(18)))
            tex = _text(fmt_price(last), 9, (1, 1, 1, 1), True)
            Color(1, 1, 1, 1)
            Rectangle(texture=tex, size=tex.size, pos=(x0 + pw + dp(4), Y(last) - tex.height / 2))
            # sub panel
            Color(*GRID)
            Line(points=[x0, y0 + sub_h, x0 + pw, y0 + sub_h], width=1)
            if self.sub == "rsi":
                vals = self.ind["rsi"][s:]
                sy = lambda v: y0 + v / 100 * sub_h  # noqa: E731
                for lvl in (30, 70):
                    Color(1, 1, 1, 0.15)
                    Line(points=[x0, sy(lvl), x0 + pw, sy(lvl)], width=1, dash_length=4, dash_offset=4)
                Color(0.75, 0.55, 1.0, 1)
                Line(points=[p for j, v in enumerate(vals) for p in (X(j), sy(v))], width=dp(1.1))
                label = f"RSI 14  {vals[-1]:.1f}"
            else:
                vals = self.ind["macd_hist"][s:]
                mx = max(abs(v) for v in vals) or 1
                mid = y0 + sub_h / 2
                for j, v in enumerate(vals):
                    Color(*(UP if v >= 0 else DOWN))
                    hgt = v / mx * (sub_h / 2 - dp(2))
                    Rectangle(pos=(X(j) - cw * 0.3, min(mid, mid + hgt)), size=(max(cw * 0.6, 1), max(abs(hgt), 1)))
                label = "MACD 12 26 9 (histogram)"
            tex = _text(label, 9)
            Color(1, 1, 1, 1)
            Rectangle(texture=tex, size=tex.size, pos=(x0 + dp(4), y0 + sub_h - tex.height - dp(2)))


class Ring(Widget):
    """Circular progress (0..1)."""
    progress = NumericProperty(0)
    color = ListProperty([0.20, 0.47, 0.96, 1])
    thickness = NumericProperty(dp(7))

    def __init__(self, **kw):
        super().__init__(**kw)
        self.bind(pos=self.redraw, size=self.redraw, progress=self.redraw, color=self.redraw)

    def redraw(self, *_):
        self.canvas.clear()
        r = min(self.width, self.height) / 2 - self.thickness
        cx, cy = self.center
        with self.canvas:
            Color(1, 1, 1, 0.08)
            Line(circle=(cx, cy, r), width=self.thickness)
            if self.progress > 0:
                Color(*self.color)
                Line(circle=(cx, cy, r, 0, 360 * min(self.progress, 1)), width=self.thickness, cap="round")


class Sparkline(Widget):
    values = ListProperty([])

    def __init__(self, **kw):
        super().__init__(**kw)
        self.bind(pos=self.redraw, size=self.redraw, values=self.redraw)

    def redraw(self, *_):
        self.canvas.clear()
        v = [0.0] + list(self.values)
        with self.canvas:
            Color(0.09, 0.10, 0.14, 1)
            Rectangle(pos=self.pos, size=self.size)
            if len(v) < 2:
                return
            lo, hi = min(v), max(v)
            rng = (hi - lo) or 1
            X = lambda i: self.x + dp(6) + i / (len(v) - 1) * (self.width - dp(12))  # noqa: E731
            Y = lambda y: self.y + dp(6) + (y - lo) / rng * (self.height - dp(12))  # noqa: E731
            Color(1, 1, 1, 0.15)
            Line(points=[self.x, Y(0), self.right, Y(0)], width=1, dash_length=4, dash_offset=4)
            Color(*(UP if v[-1] >= 0 else DOWN))
            Line(points=[p for i, y in enumerate(v) for p in (X(i), Y(y))], width=dp(1.4))
