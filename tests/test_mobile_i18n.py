import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "mobile"))

import i18n  # noqa: E402
from i18n import tr, visual  # noqa: E402


def setup_function(_):
    i18n.set_lang("ar")


def teardown_function(_):
    i18n.set_lang("en")


def test_exact_and_format():
    assert tr("Signals") == "الإشارات"
    assert tr("Loading {asset} {tf}…", asset="BTC", tf="1m") == "جارٍ تحميل BTC 1m…"
    i18n.set_lang("en")
    assert tr("Loading {asset} {tf}…", asset="BTC", tf="1m") == "Loading BTC 1m…"


def test_patterns_translate_dynamic_messages():
    assert tr("RSI oversold (28)") == "RSI في تشبع بيعي (28)"
    assert tr("12:30:01  Robot stopped: 5 trades done") == "12:30:01  توقف الروبوت: اكتملت 5 صفقة"
    assert tr("only 4 trades — too few to judge") == "4 فقط — عدد قليل للحكم"
    assert tr("unknown text") == "unknown text"


def test_arabic_trade_counts():
    assert [i18n.trades(n) for n in (1, 2, 3, 11)] == ["صفقة واحدة", "صفقتان", "3 صفقات", "11 صفقة"]


def test_visual_keeps_latin_and_numbers_left_to_right():
    out = visual("RSI في تشبع بيعي (28)")
    assert out.startswith("(28)") or out.endswith("RSI")
    assert "RSI" in out and "(28)" in out and "$1,000.50" in visual("الرصيد $1,000.50 الآن")


def test_visual_reverses_arabic_and_joins_letters():
    out = visual("مرحبا")
    assert len(out) == 5 and out != "مرحبا"[::-1]          # presentation forms, right-to-left
    assert "\ufefb" in visual("لا")                         # lam-alef ligature


def test_visual_markup_survives():
    out = visual("[b]الثقة[/b] 80%", markup=True)
    assert out.count("[b]") == 1 and out.count("[/b]") == 1 and "80%" in out


def test_wrap_uses_measure():
    out = visual("كلمة كلمة كلمة كلمة", measure=lambda s: (len(s) * 10, 10), width=100)
    assert out.count("\n") == 1
