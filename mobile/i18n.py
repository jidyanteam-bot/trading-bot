"""Translations (English / Arabic) and right-to-left text rendering for Kivy.

* ``tr(text, **fmt)`` translates an English UI string (exact match first, then the
  regex patterns used for dynamic messages from the engine and the robot).
* ``install()`` patches Kivy so Arabic renders correctly everywhere:
  letters are joined (arabic_reshaper), lines are reordered right-to-left with
  embedded Latin/number runs kept left-to-right, paragraphs are wrapped by us
  before reordering, Arabic text uses an Arabic font, and in Arabic mode
  horizontal layouts and text alignment are mirrored.
Strings stay *logical* everywhere else (notifications, files): Android shapes those itself.
"""
import os
import re

LANG = "en"
RTL = False
HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, "assets", "fonts")
LANG_FILE = "lang.txt"

_AR = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")


def has_arabic(s) -> bool:
    return bool(s) and _AR.search(s) is not None


def set_lang(code: str) -> None:
    global LANG, RTL
    LANG = "ar" if code == "ar" else "en"
    RTL = LANG == "ar"


def system_lang() -> str:
    try:
        from jnius import autoclass
        return "ar" if autoclass("java.util.Locale").getDefault().getLanguage() == "ar" else "en"
    except Exception:
        import locale
        return "ar" if (locale.getlocale()[0] or "").startswith("ar") else "en"


def save_lang(data_dir: str) -> None:
    try:
        with open(os.path.join(data_dir, LANG_FILE), "w") as f:
            f.write(LANG)
    except OSError:
        pass


_sync = [None, 0.0]


def sync(data_dir: str) -> None:
    """Follow the language the app saved (used by the background service)."""
    p = os.path.join(data_dir, LANG_FILE)
    try:
        m = os.path.getmtime(p)
        if _sync[0] != p or _sync[1] != m:
            _sync[:] = [p, m]
            with open(p) as f:
                set_lang(f.read().strip())
    except OSError:
        pass


# ====================================================================== translation
def tr(text, **fmt):
    out = text
    if LANG == "ar" and text:
        out = AR.get(text)
        if out is None:
            out = _pattern(text)
    return out.format(**fmt) if fmt else out


def trades(n: int) -> str:
    """'1 trade' / 'N trades' with Arabic number agreement."""
    if LANG != "ar":
        return f"{n} trade" if n == 1 else f"{n} trades"
    if n == 1:
        return "صفقة واحدة"
    if n == 2:
        return "صفقتان"
    return f"{n} صفقات" if 3 <= n % 100 <= 10 else f"{n} صفقة"


_STAMP = re.compile(r"^(\d\d:\d\d(?::\d\d)?\s+)(.+)$", re.S)


def _pattern(text):
    m = _STAMP.match(text)
    if m:                                    # log line: keep the time stamp
        return m.group(1) + tr(m.group(2))
    for rx, tpl in PATTERNS:
        m = rx.fullmatch(text)
        if m:
            return tpl.format("", *(tr(g) if g else "" for g in m.groups()))
    return text


AR = {
    # ---- navigation / app bar
    "Signals": "الإشارات", "Robot": "الروبوت", "Chart": "الرسم", "History": "السجل",
    "Settings": "الإعدادات", "Save": "حفظ", "Loading…": "جارٍ التحميل…",
    # ---- signals screen
    "Signals from": "مصدر الإشارات", "Standard": "عادي", "Scalping": "سكالبينج",
    "BUY": "شراء", "SELL": "بيع", "CALL": "صعود", "PUT": "هبوط", "WAIT": "انتظار", "HOLD": "انتظار",
    "ERROR": "خطأ", " · BLOCKED": " · محظورة", "WIN": "ربح", "LOSS": "خسارة", "DRAW": "تعادل", "VOID": "ملغاة",
    "BUY / CALL": "شراء / صعود", "SELL / PUT": "بيع / هبوط",
    "trend": "اتجاه", "range": "تذبذب", "scalp": "سكالبينج", "standard": "عادي",
    "OPEN": "مفتوحة", "CLOSED": "مغلقة",
    "{mode} · {tf} (confirm {htf}) · updated {time} · every {poll}s{extra}":
        "{mode} · {tf} (تأكيد {htf}) · تحديث {time} · كل {poll} ث{extra}",
    " · session {state} ({start}-{end} UTC)": " · الجلسة {state} ({start}-{end} UTC)",
    "entry {a} to exit {b}": "دخول {a} وخروج {b}",
    "conf {conf}% · {mode} · {regime}": "الثقة {conf}% · {mode} · {regime}",
    "Check the internet connection or the symbol name (Settings).":
        "تحقق من الاتصال بالإنترنت أو من اسم الرمز (الإعدادات).",
    "[color=@muted]score[/color] {score}   [color=@muted]regime[/color] {regime}":
        "[color=@muted]التقييم[/color] {score}   [color=@muted]السوق[/color] {regime}",
    "[color=@muted]stop[/color] {stop}   [color=@muted]target[/color] {target}":
        "[color=@muted]الوقف[/color] {stop}   [color=@muted]الهدف[/color] {target}",
    "[color=@muted]expiry[/color] [b]{n} min[/b]   [color=@muted]stake[/color] {stake}":
        "[color=@muted]المدة[/color] [b]{n} د[/b]   [color=@muted]المبلغ[/color] {stake}",
    "   [color=@green]• new signal[/color]": "   [color=@green]• إشارة جديدة[/color]",
    "   [color=@muted](running)[/color]": "   [color=@muted](جارية)[/color]",
    "No strong setup": "لا يوجد إعداد قوي",
    "[color=@muted]confidence[/color]  [b]%s%%[/b]": "[color=@muted]الثقة[/color]  [b]%s%%[/b]",
    "Signals only. Spot can't short: SELL = exit / avoid. Tap a card for its chart.":
        "إشارات فقط. السوق الفوري لا يتيح البيع على المكشوف: بيع = خروج / تجنّب. اضغط على البطاقة لعرض الرسم.",
    "Graded signals {n} · win rate {wr} (break-even {be}%) · simulated P/L {pnl} · running {pending}":
        "إشارات مُقيّمة {n} · نسبة الفوز {wr} (التعادل {be}%) · ربح/خسارة افتراضي {pnl} · جارية {pending}",
    # ---- assets
    "Bitcoin": "بيتكوين", "Ethereum": "إيثريوم", "Solana": "سولانا", "Dogecoin": "دوجكوين",
    "Cardano": "كاردانو", "Litecoin": "لايتكوين", "Gold futures": "عقود الذهب",
    "Crude oil futures": "عقود النفط الخام", "Nasdaq 100": "ناسداك 100",
    "Crypto": "عملات رقمية", "Forex": "فوركس", "Commodity": "سلع", "Index": "مؤشرات",
    "Custom": "مخصص", "Custom symbol": "رمز مخصص",
    "Trading asset": "أصل التداول", "Auto selection": "اختيار تلقائي",
    "Auto — strongest signal": "تلقائي — أقوى إشارة",
    "Trades the asset with the strongest signal in your watchlist (Settings, Pocket assets).":
        "يتداول الأصل صاحب أقوى إشارة في قائمة المراقبة (الإعدادات، أصول Pocket).",
    "Search or type a symbol (AVAX/USDT, NZDUSD=X)": "ابحث أو اكتب رمزاً (AVAX/USDT, NZDUSD=X)",
    # ---- indicators
    "Indicator": "المؤشر", "Asset": "الأصل",
    "Ensemble (8 strategies)": "مجمّع (8 استراتيجيات)",
    "All strategies vote, weighted by market regime, with EMA200 and higher-timeframe filters.":
        "تصوّت كل الاستراتيجيات بأوزان حسب حالة السوق، مع فلتر EMA200 والإطار الزمني الأعلى.",
    "AI model": "نموذج الذكاء الاصطناعي",
    "Logistic regression trained on this asset's recent candles. Its accuracy on unseen candles is shown before you use it.":
        "انحدار لوجستي يتدرّب على أحدث شموع هذا الأصل، وتُعرض دقته على شموع لم يرها قبل أن تستخدمه.",
    "Signals when the ATR trend line flips direction.": "يعطي إشارة عندما ينعكس اتجاه خط ATR.",
    "EMA cross": "تقاطع EMA", "Fast EMA crossing the slow EMA.": "تقاطع EMA السريع مع EMA البطيء.",
    "MACD line crossing its signal line.": "تقاطع خط MACD مع خط الإشارة.",
    "RSI leaving oversold / overbought zones.": "خروج RSI من مناطق التشبع البيعي / الشرائي.",
    "Bollinger Bands": "بولينجر باندز",
    "Price re-entering the bands after closing outside.": "عودة السعر إلى داخل النطاق بعد الإغلاق خارجه.",
    "Stochastic": "ستوكاستيك", "%K/%D cross inside the extreme zones.": "تقاطع %K/%D داخل المناطق المتطرفة.",
    "INDICATOR PRESETS": "مؤشرات جاهزة",
    # ---- robot screen
    "Demo robot": "الروبوت التجريبي", "VIRTUAL DEMO BALANCE": "الرصيد التجريبي الافتراضي",
    "Trade": "الصفقة", "EXPIRY TIME": "مدة الصفقة", "1 min": "1 دقيقة", "5 min": "5 دقائق",
    "15 min": "15 دقيقة", "Fixed $": "مبلغ ثابت $", "% of balance": "% من الرصيد",
    "AMOUNT PER TRADE ($)": "المبلغ لكل صفقة ($)", "AMOUNT (% OF BALANCE)": "المبلغ (% من الرصيد)",
    "Risk management": "إدارة المخاطر", "TAKE PROFIT  +$": "جني الربح  +$", "STOP LOSS  -$": "وقف الخسارة  -$",
    "MAX TRADES (0 = NO LIMIT)": "أقصى عدد للصفقات (0 = بلا حد)",
    "The stake never increases after a loss (no martingale).": "لا يزيد المبلغ أبداً بعد الخسارة (بدون مضاعفة).",
    "Test before you start": "اختبر قبل أن تبدأ",
    "Test this setup on recent candles": "اختبر هذا الإعداد على الشموع الأخيرة",
    "Start demo robot": "تشغيل الروبوت التجريبي", "Stop robot": "إيقاف الروبوت", "Show chart": "عرض الرسم",
    "Allow background running (battery)": "السماح بالعمل في الخلفية (البطارية)",
    "Virtual money only — the robot never trades on a real broker. Pocket Option 'OTC' assets are prices generated by the broker itself and cannot be analysed from outside, so the robot uses real market prices.":
        "أموال افتراضية فقط — لا يتداول الروبوت أبداً لدى وسيط حقيقي. أصول OTC في Pocket Option أسعار يولّدها الوسيط نفسه ولا يمكن تحليلها من الخارج، لذلك يستخدم الروبوت أسعار السوق الحقيقية.",
    "Runs in the background — you can close the app. Live status and a countdown are in the notification bar.":
        "يعمل في الخلفية — يمكنك إغلاق التطبيق. الحالة المباشرة والعد التنازلي في شريط الإشعارات.",
    "Stake / expiry": "المبلغ / المدة", "Take profit / stop loss": "جني الربح / وقف الخسارة",
    "Trades this session": "صفقات هذه الجلسة", "Activity": "النشاط", "No activity yet.": "لا يوجد نشاط بعد.",
    "See how this indicator would have done on the last ~12 hours of 1-minute candles.":
        "اعرف كيف كان سيؤدي هذا المؤشر على آخر 12 ساعة تقريباً من شموع الدقيقة.",
    "[color=@red]Enter an amount above 0.[/color]": "[color=@red]أدخل مبلغاً أكبر من 0.[/color]",
    "Starting the background robot…": "جارٍ تشغيل الروبوت في الخلفية…", "Stopping…": "جارٍ الإيقاف…",
    "Demo robot running in the background": "الروبوت التجريبي يعمل في الخلفية",
    "Could not start the background service: {err}\n": "تعذّر تشغيل خدمة الخلفية: {err}\n",
    "Background running settings exist only on Android.": "إعدادات العمل في الخلفية متاحة على Android فقط.",
    "[color=@green]Background running is already allowed.[/color]":
        "[color=@green]العمل في الخلفية مسموح بالفعل.[/color]",
    "Open Settings > Apps > TRADE FALCONS > Battery > Unrestricted. ({err})":
        "افتح الإعدادات > التطبيقات > TRADE FALCONS > البطارية > غير مقيّد. ({err})",
    "{arrow}  Session [b]{pnl}[/b]   ·   {trades}": "{arrow}  الجلسة [b]{pnl}[/b]   ·   {trades}",
    "Start the robot to trade on live prices": "شغّل الروبوت ليتداول على الأسعار الحية",
    "{amount}% of balance": "{amount}% من الرصيد", " · {n} min": " · {n} د",
    "Stopped: {reason}": "توقف: {reason}", "Scanning {assets} for a signal…": "يبحث عن إشارة في {assets}…",
    "Last session: {reason}": "الجلسة السابقة: {reason}",
    "settling…": "جارٍ التسوية…", "to expiry": "حتى الانتهاء",
    "[size=18sp][b]Scanning[/b][/size]\n[color=@muted]next check ≤ 15 s[/color]":
        "[size=18sp][b]يبحث[/b][/size]\n[color=@muted]الفحص التالي خلال 15 ث[/color]",
    "Testing {method} on {n}…": "اختبار {method} على {n}…",
    "1 asset": "أصل واحد", "{n} assets": "{n} أصول",
    "{asset}: {trades}, {wr}% won{extra}": "{asset}: {trades}، فوز {wr}%{extra}",
    " (unseen candles only)": " (على شموع لم يرها النموذج فقط)", "{asset}: error {err}": "{asset}: خطأ {err}",
    "Statistical edge found": "وُجدت أفضلية إحصائية", "This setup loses": "هذا الإعداد خاسر",
    "No proven edge": "لا توجد أفضلية مثبتة",
    "Total {trades} · {wr}% won · break-even {be}%": "الإجمالي {trades} · فوز {wr}% · التعادل {be}%",
    "Past results don't guarantee future ones.": "النتائج السابقة لا تضمن النتائج المستقبلية.",
    # ---- chart
    "Loading {asset} {tf}…": "جارٍ تحميل {asset} {tf}…", "Could not load chart: {err}": "تعذّر تحميل الرسم: {err}",
    "[b][color={col}]{side}[/color][/b]   [color=@muted]confidence[/color] [b]{conf}%[/b]\n[size=12sp][color=@muted]{why}[/color][/size]":
        "[b][color={col}]{side}[/color][/b]   [color=@muted]الثقة[/color] [b]{conf}%[/b]\n[size=12sp][color=@muted]{why}[/color][/size]",
    "Arrows mark past {method} signals. On these candles ({h}-candle expiry): {trades}, {wr}% won vs {be}% break-even — {why}. Amber dashed line = open robot trade.":
        "الأسهم تُظهر إشارات {method} السابقة. على هذه الشموع (انتهاء بعد {h} شموع): {trades}، فوز {wr}% مقابل تعادل {be}% — {why}. الخط البرتقالي المتقطع = صفقة الروبوت المفتوحة.",
    # ---- history
    "Demo robot results": "نتائج الروبوت التجريبي", "Reset demo ($1,000)": "إعادة ضبط التجريبي ($1,000)",
    "Pocket signal tracker": "متتبع إشارات Pocket", "Reset signal stats": "تصفير إحصاءات الإشارات",
    "Last trades": "آخر الصفقات",
    "{trades} · {wr}% won (break-even {be}%)\nTotal P/L [b][color={col}]{pnl}[/color][/b] · balance ${bal}\n[color=@muted]{why}[/color]":
        "{trades} · فوز {wr}% (التعادل {be}%)\nإجمالي الربح/الخسارة [b][color={col}]{pnl}[/color][/b] · الرصيد ${bal}\n[color=@muted]{why}[/color]",
    "No demo trades yet. Start the robot from the Robot tab.":
        "لا توجد صفقات تجريبية بعد. شغّل الروبوت من تبويب الروبوت.",
    "{n} graded signals · {wr}% won (break-even {be}%) · simulated P/L {pnl}":
        "{n} إشارة مُقيّمة · فوز {wr}% (التعادل {be}%) · ربح/خسارة افتراضي {pnl}",
    "No graded Pocket signals yet (Signals tab, Pocket Option).":
        "لا توجد إشارات Pocket مُقيّمة بعد (تبويب الإشارات، Pocket Option).",
    # ---- welcome / settings
    "Risk warning": "تحذير من المخاطر", "I understand": "فهمت",
    "Welcome to TRADE [b]FALCONS[/b]": "مرحباً بك في TRADE [b]FALCONS[/b]",
    "[color=@muted]Made By[/color]  [b]Eng. Samer Awad[/b]": "[color=@muted]تطوير[/color]  [b]م. سامر عوض[/b]",
    "No indicator — and no AI — predicts the market with certainty. These are statistical signals and they can and do lose.\n\n"
    "[color=@muted]At 85% payout you must win more than 54% of trades just to break even. The app measures every indicator "
    "on real candles and tells you when an edge is not proven.\n\nThe demo robot uses virtual money only. Real orders happen "
    "only on Binance, only after you connect your own API key, and only when you confirm each one.[/color]":
        "لا يوجد مؤشر — ولا ذكاء اصطناعي — يتنبأ بالسوق بيقين. هذه إشارات إحصائية، ويمكن أن تخسر وهي تخسر فعلاً.\n\n"
        "[color=@muted]عند عائد 85% يجب أن تربح أكثر من 54% من الصفقات لتتعادل فقط. يقيس التطبيق كل مؤشر على شموع حقيقية "
        "ويخبرك عندما لا تكون الأفضلية مثبتة.\n\nيستخدم الروبوت التجريبي أموالاً افتراضية فقط. الأوامر الحقيقية تتم على Binance "
        "فقط، وبعد أن تربط مفتاح API الخاص بك، وعندما تؤكد كل أمر بنفسك.[/color]",
    "APPEARANCE": "المظهر", "System": "النظام", "Dark": "داكن", "Light": "فاتح",
    "NOTIFICATIONS": "الإشعارات", "On": "تشغيل", "Off": "إيقاف", "LANGUAGE": "اللغة", "ABOUT": "حول التطبيق",
    "BINANCE SYMBOLS": "رموز Binance", "POCKET ASSETS / ROBOT WATCHLIST": "أصول Pocket / قائمة مراقبة الروبوت",
    "PAYOUT %": "نسبة العائد %", "BALANCE FOR STAKE CALC": "الرصيد لحساب المبلغ",
    "RISK PER TRADE %": "المخاطرة لكل صفقة %", "BINANCE FEE % PER SIDE": "رسوم Binance % لكل جهة",
    "SCALP SESSION START (UTC HOUR)": "بداية جلسة السكالبينج (ساعة UTC)",
    "SCALP SESSION END (UTC HOUR)": "نهاية جلسة السكالبينج (ساعة UTC)",
    "BINANCE DATA HOST": "خادم بيانات Binance",
    # ---- real account (Binance) / Pocket button
    "Account": "الحساب", "Binance account": "حساب Binance", "Connect your Binance account": "اربط حسابك في Binance",
    "1. Binance > Account > API Management > Create API (System generated).\n2. Permissions: Enable Reading and Enable Spot & Margin Trading only. Keep Enable Withdrawals OFF.\n3. Paste both keys below. Start with Testnet (free test money) to try it safely.":
        "1. في Binance: الحساب > إدارة API > إنشاء API (مُولَّد من النظام).\n2. الصلاحيات: فعّل القراءة وتداول Spot و Margin فقط، واترك السحب مُعطّلاً.\n3. الصق المفتاحين بالأسفل. ابدأ بـ Testnet (أموال تجريبية مجانية) لتجربته بأمان.",
    "Testnet (test money)": "Testnet (أموال تجريبية)", "Live (real money)": "حقيقي (أموال حقيقية)",
    "API KEY": "مفتاح API", "SECRET KEY": "المفتاح السري", "Paste your API key": "الصق مفتاح API",
    "Paste your secret key": "الصق المفتاح السري", "Connect": "ربط", "Connecting…": "جارٍ الربط…",
    "Your keys are encrypted with the Android Keystore and sent only to Binance. The app refuses keys that can withdraw funds, and every order needs your confirmation.":
        "مفاتيحك مشفّرة بمخزن مفاتيح Android ولا تُرسل إلا إلى Binance. يرفض التطبيق أي مفتاح يملك صلاحية السحب، وكل أمر يحتاج تأكيدك.",
    "Refresh": "تحديث", "Order size": "حجم الأمر", "DEFAULT ORDER (USDT)": "الأمر الافتراضي (USDT)",
    "MAX PER ORDER (USDT)": "الحد الأقصى للأمر (USDT)",
    "Each buy gets an automatic stop loss and take profit (OCO) at the signal levels.":
        "كل عملية شراء يُضاف لها تلقائياً وقف خسارة وجني ربح (OCO) عند مستويات الإشارة.",
    "Open orders": "الأوامر المفتوحة", "Cancel all open orders": "إلغاء كل الأوامر المفتوحة",
    "Disconnect and delete keys": "فصل الحساب وحذف المفاتيح", "No open orders": "لا توجد أوامر مفتوحة",
    "No balances": "لا توجد أرصدة", "Connected": "متصل", "locked": "محجوز", "stop": "وقف",
    "TESTNET · test money": "TESTNET · أموال تجريبية", "LIVE · real money": "حقيقي · أموال حقيقية",
    "withdrawals disabled": "السحب مُعطّل", "trading enabled": "التداول مُفعّل",
    "Saved key could not connect: {err}": "تعذّر الربط بالمفتاح المحفوظ: {err}",
    "Could not store the key securely: {err}": "تعذّر حفظ المفتاح بأمان: {err}",
    "Open orders cancelled": "أُلغيت الأوامر المفتوحة",
    "Disconnected. The keys were deleted from this phone.": "تم الفصل وحُذفت المفاتيح من هذا الهاتف.",
    "Open in Pocket Option ({dir})": "افتح في Pocket Option ({dir})",
    "Buy {coin} on Binance": "شراء {coin} على Binance", "Sell my {coin}": "بيع ما أملك من {coin}",
    "Signal copied: {sig}": "نُسخت الإشارة: {sig}", "AMOUNT (USDT)": "المبلغ (USDT)", "Cancel": "إلغاء",
    "Sending…": "جارٍ الإرسال…", "Confirm real order": "تأكيد أمر حقيقي", "Buy now": "اشترِ الآن", "Sell now": "بِع الآن",
    "Market BUY {sym} at about {price}.\nAutomatic take profit {target} and stop loss {stop} (OCO).":
        "شراء {sym} بسعر السوق (حوالي {price}).\nجني ربح تلقائي عند {target} ووقف خسارة عند {stop} (OCO).",
    "Max per order: {max} USDT": "الحد الأقصى للأمر: {max} USDT",
    "Market SELL all your free {coin}. Open stop / target orders for {sym} are cancelled first.":
        "بيع كل رصيدك المتاح من {coin} بسعر السوق. تُلغى أوامر الوقف / الهدف المفتوحة لـ {sym} أولاً.",
    "Order not placed: {err}": "لم يُنفَّذ الأمر: {err}", "Bought {qty} at {avg} for {spent} USDT.": "تم شراء {qty} بسعر {avg} مقابل {spent} USDT.",
    "Stop loss and take profit are active.": "وقف الخسارة وجني الربح مُفعّلان.",
    "Sold {qty} for {got} USDT.": "تم بيع {qty} مقابل {got} USDT.", "OK": "حسناً", "Order result": "نتيجة الأمر",
    "Enter both the API key and the secret key": "أدخل مفتاح API والمفتاح السري معاً",
    "This key can WITHDRAW funds. Create a key with withdrawals disabled":
        "هذا المفتاح يملك صلاحية السحب. أنشئ مفتاحاً مع تعطيل السحب",
    "Spot trading is not enabled for this key": "تداول Spot غير مُفعّل لهذا المفتاح",
    "API key format is invalid": "صيغة مفتاح API غير صحيحة",
    "Invalid API key, IP or permissions for this action": "مفتاح API أو عنوان IP أو الصلاحيات غير صالحة لهذا الإجراء",
    "Signature rejected: check the secret key": "رُفض التوقيع: تحقق من المفتاح السري",
    "Order rejected by Binance": "رفضت Binance الأمر", "Order size does not meet Binance rules": "حجم الأمر لا يطابق قواعد Binance",
    "Binance is not available from this location": "Binance غير متاحة من هذا الموقع",
    "Stop and target no longer fit the current price; wait for a fresh signal":
        "الوقف والهدف لم يعودا مناسبين للسعر الحالي؛ انتظر إشارة جديدة",
    "Bought, but the amount is too small for an automatic stop loss / take profit":
        "تم الشراء، لكن الكمية صغيرة جداً لوضع وقف خسارة / جني ربح تلقائي",
    # ---- halal mode
    'Halal mode removed these from your watchlists: {items}. Pick from the asset list (currencies, metals, energy, major crypto).': 'وضع الحلال حذف هذه من قوائم المراقبة: {items}. اختر من قائمة الأصول (العملات، المعادن، الطاقة، العملات الرقمية الكبرى).',
    'Real market · pick it without OTC': 'سوق حقيقي · اختره بدون OTC',
    'Currencies': 'العملات',
    'Metals': 'المعادن',
    'Energy': 'الطاقة',
    'Gold': 'الذهب',
    'Silver': 'الفضة',
    'Platinum': 'البلاتين',
    'Palladium': 'البلاديوم',
    'Copper': 'النحاس',
    'Brent Oil': 'نفط برنت',
    'WTI Crude Oil': 'نفط WTI الخام',
    'Natural Gas': 'الغاز الطبيعي',
    'Bitcoin Cash': 'بيتكوين كاش',
    'Ripple': 'ريبل',
    'Polkadot': 'بولكادوت',
    'Chainlink': 'تشين لينك',
    'Avalanche': 'أفالانش',
    'TRON': 'ترون',
    'Toncoin': 'تون كوين',
    'HALAL MODE': 'وضع الحلال',
    'Not in the halal list': 'ليس في قائمة الحلال',
    'Halal mode is on (Settings): only real-market currencies, metals, commodities and major crypto.': 'وضع الحلال مفعّل (الإعدادات): العملات والمعادن والسلع والعملات الرقمية الكبرى من السوق الحقيقي فقط.',
    'This asset is not in the halal list (Settings, halal mode).': 'هذا الأصل ليس في قائمة الحلال (الإعدادات، وضع الحلال).',
    "Halal mode: only real-market assets (no OTC) — currency pairs, gold, silver and other commodities, and major crypto. Indices, company stocks and meme coins are hidden. On Pocket Option pick the asset WITHOUT 'OTC': OTC prices are made by the broker, while the app's signals use real market prices. This filters assets only: many scholars consider fixed-time (binary) trades impermissible, so ask a scholar you trust.": 'وضع الحلال: أصول السوق الحقيقي فقط (بدون OTC) — أزواج العملات، والذهب والفضة والسلع الأخرى، والعملات الرقمية الكبرى. تُخفى المؤشرات وأسهم الشركات وعملات الميم. في Pocket Option اختر الأصل الذي ليس بجانبه «OTC»: أسعار OTC يصنعها الوسيط، بينما إشارات التطبيق تعتمد على أسعار السوق الحقيقية. هذا الوضع يرشّح الأصول فقط: كثير من العلماء يرون أن صفقات الوقت المحدد (الخيارات الثنائية) غير جائزة، فاستشر عالماً تثق به.',
    # ---- connection check
    'Passed': 'نجح',
    'Check connection': 'فحص الاتصال',
    'Connection check': 'فحص الاتصال',
    'Checking…': 'جارٍ الفحص…',
    'Failed': 'فشل',
    'Internet': 'الإنترنت',
    'Binance (real)': 'Binance (الحقيقي)',
    'Binance Testnet': 'Binance Testnet',
    'Phone clock': 'ساعة الهاتف',
    'Key format': 'صيغة المفتاح',
    'Key on Testnet': 'المفتاح على Testnet',
    'Key on real Binance': 'المفتاح على Binance الحقيقي',
    'No keys entered': 'لم تُدخل مفاتيح',
    '64 + 64 letters and digits': '64 + 64 حرفاً ورقماً',
    'trading enabled, withdrawals disabled': 'التداول مفعّل، السحب معطّل',
    'No internet: check Wi-Fi or mobile data.': 'لا يوجد إنترنت: تحقق من Wi-Fi أو بيانات الجوال.',
    'Binance cannot be reached from your network or country. Try another network or a VPN allowed in your country.': 'لا يمكن الوصول إلى Binance من شبكتك أو بلدك. جرّب شبكة أخرى أو VPN مسموحاً في بلدك.',
    'Copy the API key and the secret key again, completely.': 'انسخ مفتاح API والمفتاح السري مرة أخرى كاملين.',
    'The key works: close this and tap Connect.': 'المفتاح يعمل: أغلق هذه النافذة واضغط «ربط».',
    'The secret key does not match the API key: copy the secret again.': 'المفتاح السري لا يطابق مفتاح API: انسخ المفتاح السري مرة أخرى.',
    "Binance refused this key on both Testnet and real: check that the key is active, that 'Enable Spot & Margin Trading' is on, and that its IP restriction allows your phone.": 'رفضت Binance هذا المفتاح على Testnet والحقيقي: تأكد أن المفتاح فعّال، وأن «Enable Spot & Margin Trading» مفعّل، وأن تقييد IP يسمح لهاتفك.',
    'This key belongs to Binance Testnet: connected to Testnet.': 'هذا المفتاح خاص بـ Binance Testnet: تم الربط على Testnet.',
    'This key belongs to your real Binance account: connected to Live (real money). Every order still needs your confirmation.': 'هذا المفتاح خاص بحسابك الحقيقي في Binance: تم الربط على الحقيقي (أموال حقيقية). كل أمر ما زال يحتاج تأكيدك.',
    # ---- Binance key fields
    'Paste': 'لصق',
    'Show': 'إظهار',
    'Hide': 'إخفاء',
    'This looks like an Ed25519/RSA key. Create a System generated (HMAC) key instead.': 'يبدو أنه مفتاح Ed25519/RSA. أنشئ مفتاحاً من نوع «مولَّد من النظام» (HMAC) بدلاً منه.',
    'Only letters and digits are expected: check that you copied the whole key.': 'المتوقع حروف وأرقام فقط: تأكد أنك نسخت المفتاح كاملاً.',
    '{n} characters; Binance keys have 64. Check that you copied the whole key.': '{n} حرفاً؛ مفاتيح Binance من 64 حرفاً. تأكد أنك نسخت المفتاح كاملاً.',
    '64 characters, format OK': '64 حرفاً، الصيغة صحيحة',
    'The clipboard is empty: copy the key in Binance first.': 'الحافظة فارغة: انسخ المفتاح من Binance أولاً.',
    'Connected, but the key could not be saved securely on this phone ({err}). You will paste it again next time.': 'تم الربط، لكن تعذّر حفظ المفتاح بأمان على هذا الهاتف ({err}). ستلصقه مرة أخرى في المرة القادمة.',
    # ---- accounts tab: Pocket Option link
    'Refreshing…': 'جارٍ التحديث…',
    'My accounts': 'حساباتي',
    'Pocket Option account': 'حساب Pocket Option',
    'Linked Pocket Option account': 'حساب Pocket Option المربوط',
    'ACCOUNT TYPE': 'نوع الحساب',
    'Demo': 'تجريبي',
    'Real': 'حقيقي',
    'BALANCE ($)': 'الرصيد ($)',
    'PLATFORM ADDRESS': 'عنوان المنصة',
    'Save and link': 'حفظ وربط',
    'Save changes': 'حفظ التغييرات',
    'Open Pocket Option': 'فتح Pocket Option',
    'Match demo robot': 'مطابقة الروبوت التجريبي',
    'How the link works': 'كيف يعمل الربط',
    'Pocket Option has no official API, so no app can sign in, read your balance or trade there for you. The link saves your account details on this phone: the demo robot uses your balance and amount, one-tap sync opens your account type, and every trade you record in History updates the balance here. The app never asks for your Pocket Option password.': 'Pocket Option ليس لها واجهة برمجة رسمية، لذا لا يستطيع أي تطبيق تسجيل الدخول أو قراءة رصيدك أو التداول عنك هناك. الربط يحفظ بيانات حسابك على هذا الهاتف: الروبوت التجريبي يستخدم رصيدك ومبلغك، والمزامنة بنقرة واحدة تفتح نوع حسابك، وكل صفقة تسجلها في السجل تحدّث الرصيد هنا. التطبيق لا يطلب كلمة مرور Pocket Option أبداً.',
    'Unlink Pocket Option': 'إلغاء ربط Pocket Option',
    'Enter your Pocket Option account details to link them with the robot and your statistics.': 'أدخل بيانات حسابك في Pocket Option لربطها بالروبوت وبإحصائياتك.',
    'Demo account': 'حساب تجريبي',
    'Real account': 'حساب حقيقي',
    'Linked': 'مربوط',
    'Balance [b]${bal}[/b] · {amount} per trade': 'الرصيد [b]${bal}[/b] · {amount} لكل صفقة',
    'Enter your balance in dollars (0 or more).': 'أدخل رصيدك بالدولار (0 أو أكثر).',
    'The amount per trade is above your balance.': 'المبلغ لكل صفقة أكبر من رصيدك.',
    'Enter the platform address, for example pocketoption.com': 'أدخل عنوان المنصة، مثل pocketoption.com',
    'Linked. The demo robot now uses ${amount} per trade.': 'تم الربط. الروبوت التجريبي يستخدم الآن ${amount} لكل صفقة.',
    'Saved.': 'تم الحفظ.',
    'Unlinked. Nothing was changed on Pocket Option.': 'أُلغي الربط. لم يتغير شيء في Pocket Option.',
    'Unlink Pocket Option?': 'إلغاء ربط Pocket Option؟',
    'Your saved Pocket Option details are removed from this phone. Your recorded trades stay in History.': 'تُحذف بيانات Pocket Option المحفوظة من هذا الهاتف. صفقاتك المسجلة تبقى في السجل.',
    'Unlink': 'إلغاء الربط',
    'Stop the demo robot first (Robot tab).': 'أوقف الروبوت التجريبي أولاً (تبويب الروبوت).',
    'Demo robot reset to ${bal} with ${amount} per trade.': 'أُعيد ضبط الروبوت التجريبي إلى ${bal} بمبلغ ${amount} لكل صفقة.',
    'The demo robot starts again with ${bal} and ${amount} per trade, like your Pocket Option account. Its past trades are cleared.': 'يبدأ الروبوت التجريبي من جديد برصيد ${bal} و${amount} لكل صفقة، مثل حسابك في Pocket Option. تُمسح صفقاته السابقة.',
    # ---- account hardening
    'Network error during the order: it may have been placed. Tap Refresh and check your balances before trying again': 'انقطعت الشبكة أثناء الأمر: ربما نُفّذ. اضغط «تحديث» وتحقق من أرصدتك قبل المحاولة مرة أخرى',
    'Offline': 'غير متصل',
    'Tap Refresh when you are back online.': 'اضغط «تحديث» عند عودة الإنترنت.',
    'Network error: unexpected answer, check your internet connection': 'خطأ في الشبكة: رد غير متوقع، تحقق من اتصال الإنترنت',
    'The API keys will be deleted from this phone. Your Binance account, coins and open orders are not touched.': 'ستُحذف مفاتيح API من هذا الهاتف. حسابك في Binance وعملاتك وأوامرك المفتوحة لن تتأثر.',
    'The automatic robot will be stopped.': 'سيتوقف الروبوت التلقائي.',
    'Disconnect Binance?': 'فصل حساب Binance؟',
    'Disconnect': 'فصل',
    'Enter an order size and a maximum per order above 0.': 'أدخل حجم أمر وحداً أقصى للأمر أكبر من 0.',
    'The order size is above your maximum per order.': 'حجم الأمر أكبر من الحد الأقصى للأمر.',
    'Enter a daily loss limit above 0.': 'أدخل حد خسارة يومي أكبر من 0.',
    # ---- robot vs manual trades
    'Robot vs my trades': 'الروبوت مقابل صفقاتي',
    'Record my trade': 'تسجيل صفقتي',
    'Delete last': 'حذف الأخيرة',
    'Record the trades you place yourself on Pocket Option (copied from the robot or your own) to compare them with the robot.': 'سجّل الصفقات التي تنفذها بنفسك على Pocket Option (المنسوخة من الروبوت أو الخاصة بك) لمقارنتها بالروبوت.',
    '[b]Robot[/b]: {trades} · {wr}% won · P/L {pnl} · return {roi}': '[b]الروبوت[/b]: {trades} · فوز {wr}% · الربح {pnl} · العائد {roi}',
    '[b]You[/b]: {trades} · {wr}% won · P/L {pnl} · return {roi}': '[b]أنت[/b]: {trades} · فوز {wr}% · الربح {pnl} · العائد {roi}',
    'Copied robot trades: {n} · same result {same} of {n} ({pct}%)': 'صفقات منسوخة من الروبوت: {n} · نفس النتيجة بنسبة {pct}% أي {same} من {n}',
    'On those trades: robot {r} · you {m} per $ staked': 'على هذه الصفقات: الروبوت {r} · أنت {m} لكل 1$ مستثمر',
    'Your copies did {gap} points worse: usually a late entry or a different price or payout. Longer expiries reduce this.': 'نسخك أسوأ بـ {gap} نقطة: غالباً بسبب دخول متأخر أو سعر أو عائد مختلف. المدد الأطول تقلل ذلك.',
    'Your own trades: {trades} · {wr}% won · return {roi}': 'صفقاتك الخاصة: {trades} · فوز {wr}% · العائد {roi}',
    'Too few trades to tell who is better (fewer than 30 each).': 'الصفقات قليلة للحكم على الأفضل (أقل من 30 لكل طرف).',
    'The robot': 'الروبوت',
    'You': 'أنت',
    '{who} did better so far, by {gap} points of return.': '{who} أفضل حتى الآن، بفارق {gap} نقطة من العائد.',
    'A trade of my own': 'صفقة خاصة بي',
    'Not copied from the robot': 'ليست منسوخة من الروبوت',
    'Robot: {res} {pnl}': 'الروبوت: {res} {pnl}',
    'recorded': 'مسجّلة',
    "Your result for the robot's {dir} {asset} at {time}": 'نتيجتك لصفقة الروبوت {dir} {asset} الساعة {time}',
    'ASSET': 'الأصل',
    'DIRECTION': 'الاتجاه',
    'RESULT': 'النتيجة',
    'AMOUNT ($)': 'المبلغ ($)',
    'Trade recorded': 'سُجّلت الصفقة',
    # ---- Pocket Option rules + one-tap sync
    'Copy to Pocket Option': 'انسخ إلى Pocket Option',
    'Tap to open Pocket Option — the trade is copied.': 'اضغط لفتح Pocket Option — الصفقة منسوخة.',
    'Tap to open Pocket Option.': 'اضغط لفتح Pocket Option.',
    'Open app': 'فتح التطبيق',
    "[color=@red]Pocket Option's minimum trade is $1.[/color]": '[color=@red]أقل مبلغ للصفقة في Pocket Option هو 1$.[/color]',
    "Start a new demo account. Use the same balance as your Pocket Option demo or real account, so the robot's results match what you would see there.": 'ابدأ حساباً تجريبياً جديداً. استخدم نفس رصيد حسابك في Pocket Option (تجريبي أو حقيقي) لتطابق نتائج الروبوت ما ستراه هناك.',
    'Reset demo balance': 'إعادة ضبط الرصيد التجريبي',
    'Reset': 'إعادة ضبط',
    'DEMO BALANCE ($)': 'الرصيد التجريبي ($)',
    'POCKET PAYOUT PER ASSET (e.g. EURUSD=X:92, BTC/USDT:85)': 'عائد Pocket لكل أصل (مثال EURUSD=X:92, BTC/USDT:85)',
    'POCKET OPTION ONE-TAP SYNC': 'مزامنة Pocket Option بنقرة واحدة',
    '3 min': '3 دقائق',
    '30 min': '30 دقيقة',
    'Open the Robot tab and tap Copy & open Pocket Option.': 'افتح تبويب الروبوت واضغط «نسخ وفتح Pocket Option».',
    'Copy & open Pocket Option': 'نسخ وفتح Pocket Option',
    'Payout': 'العائد',
    # ---- automatic Binance robot
    "Binance auto robot": "روبوت Binance التلقائي", "MAX POSITIONS": "أقصى صفقات مفتوحة",
    "DAILY LOSS LIMIT": "حد الخسارة اليومي", "TRADES / DAY": "صفقات / يوم",
    "Trades the coins in Settings > Binance symbols with the order size below. Each buy is protected by a stop loss and take profit on Binance.":
        "يتداول العملات المحددة في الإعدادات > رموز Binance بحجم الأمر أدناه. كل شراء محمي بوقف خسارة وجني ربح على Binance.",
    "Start auto-trading": "بدء التداول التلقائي", "Stop": "إيقاف", "Stop and sell positions": "إيقاف وبيع الصفقات",
    "Testnet": "Testnet", "LIVE": "حقيقي", "Running": "يعمل", "{amount} USDT per trade": "{amount} USDT لكل صفقة",
    "Today: [color={col}]{pnl} USDT[/color] · {n} trades": "اليوم: [color={col}]{pnl} USDT[/color] · الصفقات {n}",
    "Buys automatically on fresh BUY signals and sells on SELL signals, on your connected account.":
        "يشتري تلقائياً عند إشارات الشراء الجديدة ويبيع عند إشارات البيع، على حسابك المربوط.",
    "no stop loss": "بدون وقف خسارة", "take profit": "جني الربح", "stop loss": "وقف الخسارة",
    "sell signal": "إشارة بيع", "closed by you": "أغلقتها أنت", "Add Binance USDT symbols in Settings first.": "أضف رموز Binance بعملة USDT في الإعدادات أولاً.",
    "The robot will place REAL orders automatically, without asking each time:\n"
    "• coins: {syms}\n• {amount} USDT per trade (max {max}), up to {pos} positions\n"
    "• stops for the day after a {loss} USDT loss or {trades} trades\n"
    "• every buy gets a stop loss and take profit on Binance":
        "سيضع الروبوت أوامر حقيقية تلقائياً دون أن يسألك كل مرة:\n"
        "• العملات: {syms}\n• {amount} USDT لكل صفقة (الحد {max})، حتى {pos} صفقات مفتوحة\n"
        "• يتوقف لبقية اليوم بعد خسارة {loss} USDT أو {trades} صفقات\n"
        "• كل شراء يُحمى بوقف خسارة وجني ربح على Binance",
    "Signals have no guaranteed edge; you can lose money.": "الإشارات بلا أفضلية مضمونة؛ قد تخسر أموالاً.",
    "Start automatic trading?": "بدء التداول التلقائي؟", "Start": "بدء",
    "Binance robot": "روبوت Binance", "Binance robot running ({env})": "روبوت Binance يعمل ({env})",
    "Positions {n} · today {pnl} USDT · trades {t}": "الصفقات {n} · اليوم {pnl} USDT · العمليات {t}",
    "daily loss limit reached": "بلغ حد الخسارة اليومي", "daily trade limit reached": "بلغ حد الصفقات اليومي",
    "Binance robot stopped by you": "أوقفتَ روبوت Binance",
    "Binance robot stopped by you — open positions keep their stop loss / take profit":
        "أوقفتَ روبوت Binance — الصفقات المفتوحة تحتفظ بوقف الخسارة / جني الربح",
    "Binance robot stopped: daily trade limit reached": "توقف روبوت Binance: بلغ حد الصفقات اليومي",
    "Connect your Binance account first": "اربط حساب Binance أولاً",
    # ---- engine / robot messages (exact)
    "Above Ichimoku cloud": "فوق سحابة إيشيموكو", "Below Ichimoku cloud": "تحت سحابة إيشيموكو",
    "Bounce off lower Bollinger": "ارتداد من حد بولينجر السفلي",
    "Rejection at upper Bollinger": "رفض عند حد بولينجر العلوي",
    "EMA golden cross": "التقاطع الذهبي لـ EMA", "EMA death cross": "تقاطع الموت لـ EMA",
    "EMA fast>slow": "EMA السريع فوق البطيء", "EMA fast<slow": "EMA السريع تحت البطيء",
    "MACD bullish cross": "تقاطع MACD صاعد", "MACD bearish cross": "تقاطع MACD هابط",
    "MACD positive": "MACD موجب", "MACD negative": "MACD سالب",
    "Price>VWAP & OBV rising": "السعر فوق VWAP و OBV صاعد", "Price<VWAP & OBV falling": "السعر تحت VWAP و OBV هابط",
    "Stochastic bullish cross (oversold)": "تقاطع ستوكاستيك صاعد (تشبع بيعي)",
    "Stochastic bearish cross (overbought)": "تقاطع ستوكاستيك هابط (تشبع شرائي)",
    "Supertrend flip up": "انعكاس Supertrend للأعلى", "Supertrend flip down": "انعكاس Supertrend للأسفل",
    "Supertrend up": "Supertrend صاعد", "Supertrend down": "Supertrend هابط",
    "Blocked: against EMA200 trend": "محظورة: عكس اتجاه EMA200",
    "Blocked: higher timeframe disagrees": "محظورة: الإطار الزمني الأعلى يخالفها",
    "Outside scalping session": "خارج جلسة السكالبينج",
    "Target too small to cover fees": "الهدف أصغر من أن يغطي الرسوم",
    "Spread too wide vs ATR": "الفارق واسع مقارنةً بـ ATR",
    "Data delayed — last candle is old": "البيانات متأخرة — آخر شمعة قديمة",
    "Model not trained": "النموذج غير مُدرَّب",
    "Robot stopped by you": "أوقفتَ الروبوت",
    "Robot stopped by you — the open trade will still be settled": "أوقفتَ الروبوت — ستُسوّى الصفقة المفتوحة",
    "stopped by you": "أوقفته أنت", "auto asset": "أصل تلقائي",
    "Demo robot scanning for a signal": "الروبوت التجريبي يبحث عن إشارة",
    "Demo robot stopping": "الروبوت التجريبي يتوقف",
}

_P = [
    (r"RSI leaves oversold \((\d+)\)", "خروج RSI من التشبع البيعي ({1})"),
    (r"RSI leaves overbought \((\d+)\)", "خروج RSI من التشبع الشرائي ({1})"),
    (r"RSI oversold \((\d+)\)", "RSI في تشبع بيعي ({1})"),
    (r"RSI overbought \((\d+)\)", "RSI في تشبع شرائي ({1})"),
    (r"Blocked: confidence ([\d.]+)%", "محظورة: الثقة {1}%"),
    (r"Data too flat \((\d+%) of candles have no range\) — market quiet or closed",
     "البيانات راكدة ({1} من الشموع بلا حركة) — السوق هادئ أو مغلق"),
    (r"P\(up\)=(.+)", "احتمال الصعود={1}"),
    (r"Amount (\S+) is above your limit of (\S+) per order", "المبلغ {1} أعلى من حدك {2} لكل أمر"),
    (r"Binance minimum for (\S+) is (\S+) (\S+)", "الحد الأدنى في Binance لـ {1} هو {2} {3}"),
    (r"Not enough (\S+) for this order", "رصيد {1} لا يكفي لهذا الأمر"),
    (r"No (\S+) balance large enough to sell", "لا يوجد رصيد كافٍ من {1} للبيع"),
    (r"(\S+) is not trading now", "{1} غير متاح للتداول الآن"),
    (r"Network error: (.+)", "خطأ في الشبكة: {1}"),
    (r"(\d+) ms", "{1} م.ث"),
    (r"([+-]\d+\.\d) s \(corrected automatically\)", "{1} ث (يُصحَّح تلقائياً)"),
    (r"([+-]\d+\.\d) s", "{1} ث"),
    (r"API key (\d+) and secret (\d+) characters; both must be 64 letters and digits", "مفتاح API {1} والسري {2} حرفاً؛ يجب أن يكون كل منهما 64 حرفاً ورقماً"),
    (r"Binance robot started — Testnet, (\S+) USDT per trade, (\d+) coins", "بدأ روبوت Binance — Testnet، {1} USDT لكل صفقة، {2} عملات"),
    (r"Binance robot started — LIVE, (\S+) USDT per trade, (\d+) coins", "بدأ روبوت Binance — حقيقي، {1} USDT لكل صفقة، {2} عملات"),
    (r"Binance robot stopped: daily loss limit reached \((\S+) USDT\)", "توقف روبوت Binance: بلغ حد الخسارة اليومي ({1} USDT)"),
    (r"Binance robot stopped: (.+)", "توقف روبوت Binance: {1}"),
    (r"Binance error: (.+)", "خطأ Binance: {1}"),
    (r"Bought (\S+) (\S+) @ (\S+) for (\S+) USDT( — .+)?", "شراء {1} {2} @ {3} مقابل {4} USDT{5}"),
    (r"Closed (\S+) \((take profit|stop loss|sell signal|closed by you)\) (\S+) USDT", "إغلاق {1} ({2}) {3} USDT"),
    (r"Skipped (\S+): (.+)", "تخطّي {1}: {2}"),
    (r"Could not close (\S+): (.+)", "تعذّر إغلاق {1}: {2}"),
    (r"Bought, but the stop loss / take profit was not placed: (.+)", "تم الشراء، لكن لم يُوضع وقف الخسارة / جني الربح: {1}"),
    (r"only (\d+) trades? — too few to judge", "{1} فقط — عدد قليل للحكم"),
    (r"95% range ([\d.]+)–([\d.]+)% is above break-even ([\d.]+)%", "نطاق الثقة 95%: {1}–{2}% أعلى من التعادل {3}%"),
    (r"95% range ([\d.]+)–([\d.]+)% is below break-even ([\d.]+)%", "نطاق الثقة 95%: {1}–{2}% أقل من التعادل {3}%"),
    (r"95% range ([\d.]+)–([\d.]+)% includes break-even ([\d.]+)% — could be luck",
     "نطاق الثقة 95%: {1}–{2}% يشمل التعادل {3}% — قد يكون حظاً"),
    (r"Robot started — (.+), (\d+) min, (.+)", "بدأ الروبوت — {1}، {2} د، {3}"),
    (r"Robot stopped: (.+)", "توقف الروبوت: {1}"),
    (r"Robot error: (.+)", "خطأ في الروبوت: {1}"),
    (r"Data error — (.+)", "خطأ في البيانات — {1}"),
    (r"profit target reached \((.+)\)", "بلغ هدف الربح ({1})"),
    (r"loss limit reached \((.+)\)", "بلغ حد الخسارة ({1})"),
    (r"(\d+) trades done", "اكتملت {1} صفقة"),
    (r"VOID (\S+): expiry candle unavailable \(app was closed\) — stake refunded",
     "ملغاة {1}: شمعة الانتهاء غير متاحة (كان التطبيق مغلقاً) — أُعيد المبلغ"),
    (r"(WIN|LOSS|DRAW) (\S+) (CALL|PUT) (\S+)  \(entry (\S+) to (\S+)\)", "{1} {2} {3} {4}  (دخول {5} وخروج {6})"),
    (r"Opened (CALL|PUT) (\S+) (\$\S+) @ (\S+) for (\d+) min", "فتح {1} {2} {3} @ {4} لمدة {5} د"),
    (r"(WIN|LOSS|DRAW|VOID): (\S+) (CALL|PUT)", "{1}: {2} {3}"),
    (r"Balance (\$\S+) · session (\S+) · (\d+) trades", "الرصيد {1} · الجلسة {2} · الصفقات {3}"),
    (r"(CALL|PUT) (.+) · (\S+) (\$\S+)", "{1} {2} · {3} {4}"),
]
PATTERNS = [(re.compile(a, re.S), b) for a, b in _P]


# ====================================================================== shaping + bidi
_reshaper = None
_LIG = {(0xFEDF, 0xFE8E): 0xFEFB, (0xFEE0, 0xFE8E): 0xFEFC, (0xFEDF, 0xFE82): 0xFEF5, (0xFEE0, 0xFE82): 0xFEF6,
        (0xFEDF, 0xFE84): 0xFEF7, (0xFEE0, 0xFE84): 0xFEF8, (0xFEDF, 0xFE88): 0xFEF9, (0xFEE0, 0xFE88): 0xFEFA}
_MIRROR = {"(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{", "<": ">", ">": "<", "«": "»", "»": "«"}
_ATTACH = set("$%+-.,:/#'")


def _reshape(chars):
    """Joined Arabic letter forms, same length as the input (lam-alef pairs → ligature + None)."""
    global _reshaper
    if _reshaper is None:
        from arabic_reshaper import ArabicReshaper
        _reshaper = ArabicReshaper(configuration={"support_ligatures": False, "delete_harakat": False,
                                                  "delete_tatweel": False, "shift_harakat_position": False})
    s = "".join(chars)
    out = _reshaper.reshape(s)
    if len(out) != len(s):              # should not happen; fall back to unjoined letters
        return list(chars)
    out = list(out)
    for i in range(len(out) - 1):
        if out[i] is None:
            continue
        lig = _LIG.get((ord(out[i]), ord(out[i + 1])))
        if lig:
            out[i], out[i + 1] = chr(lig), None
    return out


def _klass(ch):
    if ch is None:
        return "N"
    if _AR.match(ch) or ch in "،؛؟":
        return "R"
    return "L" if ch.isalnum() else "N"


def _visual_order(chars):
    """Indices of one line in display order (base direction right-to-left)."""
    n = len(chars)
    k = [_klass(c) for c in chars]
    for _ in range(3):                  # $12.5%, +4.25, 1,000 … stick to their numbers
        changed = False
        for i, c in enumerate(chars):
            prev_l, next_l = bool(i) and k[i - 1] == "L", i + 1 < n and k[i + 1] == "L"
            # . , : join only when inside a number / word (4.25, 1,000, site.com), not at a sentence end
            if k[i] == "N" and c in _ATTACH and ((prev_l and next_l) if c in ".,:" else (prev_l or next_l)):
                k[i], changed = "L", True
        if not changed:
            break
    for i in range(n):                  # neutrals between two LTR runs stay LTR
        if k[i] == "N":
            p = next((k[j] for j in range(i - 1, -1, -1) if k[j] != "N"), "R")
            q = next((k[j] for j in range(i + 1, n) if k[j] != "N"), "R")
            k[i] = "L" if p == q == "L" else "R"
    stack = []                          # a bracket pair takes the direction of its contents' run
    for i, c in enumerate(chars):
        if c is None:
            continue
        if c in "([{":
            stack.append(i)
        elif c in ")]}" and stack:
            j = stack.pop()
            if k[j] == "L" or k[i] == "L":
                inner = [k[x] for x in range(j + 1, i)]
                if inner and all(x == "L" for x in inner):
                    k[i] = k[j] = "L"
                elif "R" in inner:
                    k[i] = k[j] = "R"
    order = list(range(n))[::-1]
    out, i = [], 0
    while i < n:
        if k[order[i]] == "L":
            j = i
            while j < n and k[order[j]] == "L":
                j += 1
            out.extend(order[i:j][::-1])
            i = j
        else:
            out.append(order[i])
            i += 1
    return out, k


_TAG = re.compile(r"\[(/?)([a-z_]+)(?:=([^\]]*))?\]")


def _parse(text, markup):
    """[(char, style-tuple)] with markup tags turned into styles."""
    if not markup:
        return [(c, ()) for c in text]
    res, stack, pos = [], [], 0
    for m in _TAG.finditer(text):
        res.extend((c, tuple(stack)) for c in _unescape(text[pos:m.start()]))
        close, name, val = m.groups()
        if close:
            for j in range(len(stack) - 1, -1, -1):
                if stack[j].split("=")[0] == name:
                    del stack[j]
                    break
        else:
            stack.append(name + ("=" + val if val is not None else ""))
        pos = m.end()
    res.extend((c, tuple(stack)) for c in _unescape(text[pos:]))
    return res


def _unescape(s):
    return s.replace("&bl;", "[").replace("&br;", "]").replace("&amp;", "&")


def _escape(s):
    return s.replace("&", "&amp;").replace("[", "&bl;").replace("]", "&br;")


def _emit(items, markup):
    if not markup:
        return "".join(c for c, _ in items)
    out, i = [], 0
    while i < len(items):
        st = items[i][1]
        j = i
        while j < len(items) and items[j][1] == st:
            j += 1
        body = _escape("".join(c for c, _ in items[i:j]))
        out.append("".join(f"[{t}]" for t in st) + body + "".join(f"[/{t.split('=')[0]}]" for t in reversed(st)))
        i = j
    return "".join(out)


def visual(text, markup=False, measure=None, width=None):
    """Logical text → display text: joined letters, wrapped to `width`, each line right-to-left."""
    items = _parse(text, markup)
    lines_out, para = [], []
    for item in items + [("\n", ())]:
        if item[0] != "\n":
            para.append(item)
            continue
        chars = [c for c, _ in para]
        if not any(_AR.match(c) for c in chars):
            lines_out.append(_emit(para, markup))
            para = []
            continue
        shaped = _reshape(chars)
        para = [(shaped[i], para[i][1]) for i in range(len(para))]
        for line in _wrap(para, measure, width):
            idx, k = _visual_order([c for c, _ in line])
            row = []
            for i in idx:
                c, st = line[i]
                if c is None:
                    continue
                if k[i] == "R":
                    c = _MIRROR.get(c, c)
                row.append((c, st))
            lines_out.append(_emit(row, markup))
        para = []
    return "\n".join(lines_out)


def _wrap(para, measure, width):
    if not measure or not width:
        return [para]
    words, cur = [], []
    for it in para:                     # words keep their trailing space
        cur.append(it)
        if it[0] == " ":
            words.append(cur)
            cur = []
    if cur:
        words.append(cur)
    lines, line, w = [], [], 0.0
    for word in words:
        txt = "".join(c for c, _ in word if c)
        ww = measure(txt.rstrip(" "))[0] * (1.06 if any("b" == s for _, st in word for s in st) else 1.0)
        sw = measure(txt)[0] - measure(txt.rstrip(" "))[0] if txt.endswith(" ") else 0
        if line and w + ww > width:
            while line and line[-1][0] == " ":
                line.pop()
            lines.append(line)
            line, w = [], 0.0
        line.extend(word)
        w += ww + sw
    while line and line[-1][0] == " ":
        line.pop()
    lines.append(line)
    return lines


# ====================================================================== Kivy integration
_FLIP = {"left": "right", "right": "left"}
FONT_MAP = {"Roboto": "ArabicUI", "Montserrat": "ArabicUI", "MontserratSemi": "ArabicUISemi"}
_installed = []


def _prepare(core):
    """Pick the Arabic font / mirrored alignment for this core label (idempotent across renders)."""
    o = core.options
    ar = has_arabic(core.text)
    src = o["font_name"]
    last = getattr(core, "_i18n_font", None)
    if last and src == last[1]:
        src = last[0]
    font = FONT_MAP.get(src, "ArabicUI") if ar and src != "Icons" else src
    if font != o["font_name"]:
        o["font_name"] = font
        core.resolve_font_name()
    core._i18n_font = (src, font)
    h = o["halign"]
    lh = getattr(core, "_i18n_h", None)
    if lh and h == lh[1]:
        h = lh[0]
    nh = _FLIP.get(h, h) if RTL else h
    o["halign"] = nh
    core._i18n_h = (h, nh)
    sf = o.get("shorten_from", "center")             # cut Arabic at its (visual) left end
    ls = getattr(core, "_i18n_s", None)
    if ls and sf == ls[1]:
        sf = ls[0]
    ns = _FLIP.get(sf, sf) if ar else sf
    o["shorten_from"] = ns
    core._i18n_s = (sf, ns)
    return ar


def _patched(orig, markup):
    def render(self, real=False):
        if real:
            return orig(self, real)
        if not _prepare(self):
            return orig(self, real)
        logical = self._text
        uw = self.text_size[0]
        o = self.options
        width = None
        if uw is not None and not o.get("shorten"):
            width = max(1, uw - o["padding"][0] - o["padding"][2] - 4)
        try:
            self._text = visual(logical, markup, self.get_extents, width)
        except Exception:
            return orig(self, real)
        try:
            return orig(self, real)
        finally:
            self._text = logical
    return render


def _mirror(orig):
    def do_layout(self, *a):
        orig(self, *a)
        if RTL and not getattr(self, "ltr", False):
            horizontal = getattr(self, "orientation", "") in ("horizontal", "lr-tb") or \
                (getattr(self, "cols", None) or 0) > 1
            if horizontal:
                for c in self.children:
                    c.x = self.x + self.right - c.right
    return do_layout


def install():
    if _installed:
        return
    _installed.append(True)
    from kivy.core.text import Label as CoreLabel, LabelBase
    from kivy.core.text.markup import MarkupLabel
    from kivy.uix.boxlayout import BoxLayout
    from kivy.uix.gridlayout import GridLayout
    reg, med, bold = (os.path.join(FONTS, f"ArabicUI-{w}.ttf") for w in ("Regular", "Medium", "Bold"))
    if os.path.exists(reg):
        LabelBase.register("ArabicUI", fn_regular=reg, fn_bold=bold)
        LabelBase.register("ArabicUISemi", fn_regular=med, fn_bold=bold)
    CoreLabel.render = _patched(CoreLabel.render, False)
    MarkupLabel.render = _patched(MarkupLabel.render, True)
    BoxLayout.do_layout = _mirror(BoxLayout.do_layout)
    GridLayout.do_layout = _mirror(GridLayout.do_layout)
