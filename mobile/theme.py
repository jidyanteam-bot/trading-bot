"""TRADE FALCONS visual identity: brand palettes (dark / light), fonts, icons.

Brand colours come from the logo: royal blue #186DBD, deep blue #08306B and
near-black navy #000829.
"""
import os
import re

from kivy.core.text import LabelBase
from kivy.utils import get_color_from_hex as _c

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, "assets", "fonts")


def _pal(**hexes):
    d = {k: _c(v) for k, v in hexes.items()}
    d["hex"] = {k: v.lstrip("#")[:6] for k, v in hexes.items()}
    return d


DARK = _pal(
    bg="#060E1E", surface="#0D1A31", surface2="#14243F", border="#1E3256", nav="#091428",
    text="#E9EFF9", muted="#8D9DB8", faint="#55678A", input="#0A1529",
    accent="#2F80ED", accent_soft="#2F80ED26", on_accent="#FFFFFF", brand="#186DBD", brand_deep="#08306B",
    green="#22C55E", green_soft="#22C55E24", red="#F0475B", red_soft="#F0475B24",
    amber="#F5A524", amber_soft="#F5A52424", grid="#FFFFFF10", track="#FFFFFF14", shadow="#00000066",
)
LIGHT = _pal(
    bg="#F1F4FA", surface="#FFFFFF", surface2="#E9EEF7", border="#D9E1EE", nav="#FFFFFF",
    text="#0B1B36", muted="#5B6C89", faint="#8E9CB4", input="#F6F8FC",
    accent="#186DBD", accent_soft="#186DBD1F", on_accent="#FFFFFF", brand="#186DBD", brand_deep="#08306B",
    green="#15A04A", green_soft="#15A04A1C", red="#D92D3F", red_soft="#D92D3F1A",
    amber="#C77C02", amber_soft="#C77C021C", grid="#0B1B360F", track="#0B1B3614", shadow="#0B1B3622",
)
PALETTES = {"dark": DARK, "light": LIGHT}

# Material Icons code points (font: assets/fonts/MaterialIcons-Regular.ttf, Apache 2.0)
ICONS = {
    "signals": "\ue4fc", "robot": "\uf06c", "chart": "\uead4", "history": "\ue889", "settings": "\ue8b8",
    "dark": "\ue51c", "light": "\ue518", "auto": "\ue1ab", "refresh": "\ue5d5", "play": "\ue037",
    "stop": "\ue047", "search": "\ue8b6", "chevron": "\ue5cc", "up": "\ue8e5", "down": "\ue8e3",
    "timer": "\ue425", "wallet": "\ue850", "insights": "\uf092", "battery": "\uefde", "tune": "\ue429",
    "check": "\ue86c", "warning": "\ue002", "close": "\ue5cd", "ai": "\uea4a", "bolt": "\uea0b",
    "bell": "\ue7f7", "schedule": "\ue8b5",
}

_TOKEN = re.compile(r"@(muted|green|red|amber|accent|text|faint)\b")


def register_fonts() -> None:
    """Montserrat (SIL OFL) replaces Kivy's default font everywhere, incl. [b] markup."""
    reg = os.path.join(FONTS, "Montserrat-Regular.ttf")
    if not os.path.exists(reg):
        return
    bold = os.path.join(FONTS, "Montserrat-Bold.ttf")
    LabelBase.register("Roboto", fn_regular=reg, fn_bold=bold)        # default font name in Kivy
    LabelBase.register("Montserrat", fn_regular=reg, fn_bold=bold)
    LabelBase.register("MontserratSemi", fn_regular=os.path.join(FONTS, "Montserrat-SemiBold.ttf"), fn_bold=bold)
    LabelBase.register("Icons", fn_regular=os.path.join(FONTS, "MaterialIcons-Regular.ttf"))


def themed(text: str, pal: dict) -> str:
    """Replace colour tokens like [color=@muted] with the palette's hex value."""
    return _TOKEN.sub(lambda m: pal["hex"][m.group(1)], text or "")


def system_is_dark() -> bool:
    try:
        from jnius import autoclass
        act = autoclass("org.kivy.android.PythonActivity").mActivity
        cfg = autoclass("android.content.res.Configuration")
        mode = act.getResources().getConfiguration().uiMode & cfg.UI_MODE_NIGHT_MASK
        return mode == cfg.UI_MODE_NIGHT_YES
    except Exception:
        return True                                     # desktop / unknown → dark


def style_system_bars(pal: dict, dark: bool) -> None:
    """Colour Android's status and navigation bars to match the theme."""
    try:
        from android.runnable import run_on_ui_thread
        from jnius import autoclass
    except Exception:
        return
    Color = autoclass("android.graphics.Color")
    View = autoclass("android.view.View")
    act = autoclass("org.kivy.android.PythonActivity").mActivity

    @run_on_ui_thread
    def apply():
        w = act.getWindow()
        w.setStatusBarColor(Color.parseColor("#" + pal["hex"]["bg"]))
        w.setNavigationBarColor(Color.parseColor("#" + pal["hex"]["nav"]))
        flags = 0 if dark else (View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR)
        w.getDecorView().setSystemUiVisibility(flags)
    try:
        apply()
    except Exception:
        pass
