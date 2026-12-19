# بوت تداول — Binance + Pocket Option

## ⚠️ اقرأ هذا أولاً
- **لا يوجد مؤشر أو بوت يتنبأ بالسوق بشكل مضمون.** هذا البوت يجمع عدة إشارات ويطبّق إدارة مخاطر صارمة، لكنه قد يخسر.
- **Pocket Option** منصة خيارات ثنائية. ليس لها API رسمي، والمكتبات غير الرسمية تخالف شروطها وقد تُغلق حسابك. لذلك البوت **يولّد إشارات CALL/PUT** (على الشاشة أو تيليجرام) مع مدة الصفقة والمبلغ المقترح، وأنت تنفّذ الصفقة يدوياً. يقيّم البوت كل إشارة بعد انتهاء مدتها ويحسب نسبة الفوز الفعلية.
- مع عائد 85% تحتاج نسبة فوز **أعلى من 54.1%** لكي لا تخسر. راقب إحصائيات البوت قبل المخاطرة بأموال حقيقية.
- **Binance**: يتداول البوت آلياً (شراء فقط في السوق الفوري Spot). ابدأ بوضع `paper` ثم `testnet`، ولا تنتقل إلى `live` إلا بعد نتائج جيدة على بيانات حقيقية.

## المميزات
| الفئة | المحتوى |
|---|---|
| المؤشرات | EMA 9/21/200، RSI، MACD، Bollinger Bands، ATR، Stochastic، ADX/DMI، Supertrend، VWAP، Ichimoku، OBV، Heikin-Ashi |
| الاستراتيجيات | 8 استراتيجيات تصوّت معاً: تقاطع المتوسطات، MACD، Supertrend، Ichimoku، تدفق الحجم، ارتداد RSI، ارتداد Bollinger، Stochastic |
| الذكاء في القرار | كشف حالة السوق (اتجاهي أو عرضي) عبر ADX، ورفع وزن الاستراتيجيات المناسبة لكل حالة تلقائياً |
| الفلاتر | تأكيد من إطار زمني أعلى، فلتر اتجاه EMA200، حد أدنى لنسبة الثقة |
| إدارة المخاطر | 1% مخاطرة لكل صفقة، وقف خسارة بـ ATR، هدف بنسبة 1:2، وقف متحرك، إيقاف عند خسارة يومية 5%، استراحة بعد 3 خسائر متتالية، **بدون مضاعفة (Martingale)** |
| الاختبار | اختبار تاريخي (Backtest) لأسلوب Spot ولأسلوب الخيارات الثنائية، بدون النظر إلى بيانات مستقبلية |
| التنبيهات | تيليجرام |

## التثبيت
```bash
cd trading-bot
python -m venv .venv && source .venv/bin/activate   # على ويندوز: .venv\Scripts\activate
pip install -r requirements.txt
```

## الاستخدام
```bash
# 1) تحليل لحظي لكل العملات
python main.py scan

# 2) اختبار الاستراتيجية على 90 يوماً من بيانات Binance الحقيقية
python main.py backtest --symbol BTC/USDT --timeframe 15m --days 90

# 3) بوت Binance (الوضع يُحدد في config.yaml)
python main.py binance

# 4) إشارات Pocket Option
python main.py pocket
```

## المفاتيح (لا تضعها في الملفات)
```bash
export BINANCE_API_KEY="..."
export BINANCE_API_SECRET="..."
export TELEGRAM_BOT_TOKEN="..."     # اختياري
export TELEGRAM_CHAT_ID="..."       # اختياري
```
- مفاتيح testnet تحصل عليها من testnet.binance.vision.
- عند إنشاء مفتاح Binance حقيقي: فعّل **التداول فقط**، **وعطّل السحب**، وقيّد المفتاح بعنوان IP الخاص بك.

## خطوات الانتقال الآمنة
1. `backtest` على عدة عملات وأطر زمنية، وابحث عن Profit Factor أكبر من 1.3 مع تراجع (Drawdown) مقبول.
2. `paper` لمدة أسبوع على الأقل.
3. `testnet`.
4. `live` بمبلغ صغير جداً.

## هيكل المشروع
```
main.py                  نقطة التشغيل (binance / pocket / backtest / scan)
config.yaml              كل الإعدادات
bot/indicators.py        المؤشرات الفنية
bot/strategies.py        الاستراتيجيات ونظام التصويت والفلاتر
bot/risk.py              إدارة المخاطر وحجم الصفقة
bot/backtest.py          الاختبار التاريخي
bot/data.py              مصادر البيانات (Binance عبر ccxt، والفوركس عبر Yahoo)
bot/exchanges/binance.py التنفيذ على Binance
bot/exchanges/pocket.py  محرك إشارات Pocket Option وتقييمها
tests/                   اختبارات (pytest)
```

## ملاحظات تقنية
- وقف الخسارة والهدف يديرهما البوت في كل دورة، لذلك **يجب أن يبقى البوت يعمل** وأنت في صفقة (يُفضّل تشغيله على VPS).
- Binance محجوبة في بعض الدول. إذا ظهر خطأ `NetworkError` فالسبب غالباً الشبكة أو الموقع الجغرافي.
- عدّل `weights` و `threshold` في `config.yaml` ثم أعد الاختبار التاريخي. لا تحسّن الإعدادات على فترة واحدة فقط، لأن ذلك يؤدي إلى الإفراط في المواءمة (Overfitting).
