"""Custom Kivy widgets drawn directly on the GPU canvas: candlestick chart with
indicators and signal markers, a countdown ring and an equity sparkline."""
from kivy.core.text import Label as CoreLabel
from kivy.graphics import Color, Line, Rectangle, RoundedRectangle, Triangle
from kivy.metrics import dp, sp
from kivy.properties import ListProperty, NumericProperty, ObjectProperty, StringProperty
from kivy.uix.widget import Widget

import theme

PAL = dict(theme.DARK)          # replaced by the app when the theme changes
EMA_F = (0.98, 0.66, 0.18, 1)


def set_palette(pal):
    PAL.clear()
    PAL.update(pal)


def _text(txt, size=10, color=None, bold=False):
    lbl = CoreLabel(text=txt, font_size=sp(size), color=color or PAL["muted"], bold=bold)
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
    theme_rev = NumericProperty(0)

    def __init__(self, **kw):
        super().__init__(**kw)
        self.bind(pos=self.redraw, size=self.redraw, bars=self.redraw, markers=self.redraw,
                  entry=self.redraw, sub=self.redraw, message=self.redraw, visible=self.redraw,
                  theme_rev=self.redraw)

    def redraw(self, *_):
        self.canvas.clear()
        x0, y0, w, h = self.x, self.y, self.width, self.height
        UP, DOWN, GRID = PAL["green"], PAL["red"], PAL["grid"]
        EMA_S = PAL["accent"]
        with self.canvas:
            Color(*PAL["surface"])
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(14)])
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
                Color(*PAL["amber"])
                Line(points=[x0, Y(self.entry), x0 + pw, Y(self.entry)], width=1, dash_length=6, dash_offset=4)
            # last price tag
            last = c[-1]
            Color(*(UP if c[-1] >= o[-1] else DOWN))
            Rectangle(pos=(x0 + pw, Y(last) - dp(9)), size=(axis, dp(18)))
            tex = _text(fmt_price(last), 9, PAL["on_accent"], True)
            Color(1, 1, 1, 1)
            Rectangle(texture=tex, size=tex.size, pos=(x0 + pw + dp(4), Y(last) - tex.height / 2))
            # sub panel
            Color(*GRID)
            Line(points=[x0, y0 + sub_h, x0 + pw, y0 + sub_h], width=1)
            if self.sub == "rsi":
                vals = self.ind["rsi"][s:]
                sy = lambda v: y0 + v / 100 * sub_h  # noqa: E731
                for lvl in (30, 70):
                    Color(*PAL["faint"])
                    Line(points=[x0, sy(lvl), x0 + pw, sy(lvl)], width=1, dash_length=4, dash_offset=4)
                Color(*PAL["accent"])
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
    theme_rev = NumericProperty(0)

    def __init__(self, **kw):
        super().__init__(**kw)
        self.bind(pos=self.redraw, size=self.redraw, progress=self.redraw, color=self.redraw,
                  theme_rev=self.redraw)

    def redraw(self, *_):
        self.canvas.clear()
        r = min(self.width, self.height) / 2 - self.thickness
        cx, cy = self.center
        with self.canvas:
            Color(*PAL["track"])
            Line(circle=(cx, cy, r), width=self.thickness)
            if self.progress > 0:
                Color(*self.color)
                Line(circle=(cx, cy, r, 0, 360 * min(self.progress, 1)), width=self.thickness, cap="round")


class Sparkline(Widget):
    values = ListProperty([])
    theme_rev = NumericProperty(0)

    def __init__(self, **kw):
        super().__init__(**kw)
        self.bind(pos=self.redraw, size=self.redraw, values=self.redraw, theme_rev=self.redraw)

    def redraw(self, *_):
        self.canvas.clear()
        v = [0.0] + list(self.values)
        with self.canvas:
            Color(*PAL["surface2"])
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(12)])
            if len(v) < 2:
                return
            lo, hi = min(v), max(v)
            rng = (hi - lo) or 1
            X = lambda i: self.x + dp(6) + i / (len(v) - 1) * (self.width - dp(12))  # noqa: E731
            Y = lambda y: self.y + dp(6) + (y - lo) / rng * (self.height - dp(12))  # noqa: E731
            Color(*PAL["faint"])
            Line(points=[self.x, Y(0), self.right, Y(0)], width=1, dash_length=4, dash_offset=4)
            Color(*(PAL["green"] if v[-1] >= 0 else PAL["red"]))
            Line(points=[p for i, y in enumerate(v) for p in (X(i), Y(y))], width=dp(1.4))


_GRADIENT = None


def brand_gradient():
    """Diagonal deep-navy → royal-blue texture taken from the logo colours."""
    global _GRADIENT
    if _GRADIENT is None:
        from kivy.graphics.texture import Texture
        n = 64
        a, b = (0x06, 0x1E, 0x4C), (0x1B, 0x72, 0xC8)
        buf = bytearray()
        for y in range(n):
            for x in range(n):
                t = (x + (n - 1 - y)) / (2 * (n - 1))
                t = t * t * (3 - 2 * t)                       # smoothstep
                buf += bytes(int(a[k] + (b[k] - a[k]) * t) for k in range(3))
        tex = Texture.create(size=(n, n), colorfmt="rgb")
        tex.blit_buffer(bytes(buf), colorfmt="rgb", bufferfmt="ubyte")
        tex.mag_filter = tex.min_filter = "linear"
        _GRADIENT = tex
    return _GRADIENT
