//+------------------------------------------------------------------+
//| TradingBotEA.mq5                                                  |
//| MetaTrader 5 port of the trading-bot ensemble strategy:           |
//|  - 8 strategies voting (EMA, MACD, Supertrend, Ichimoku,          |
//|    VWAP/OBV flow, RSI, Bollinger, Stochastic)                     |
//|  - ADX regime detection (trend / range) with weight boosting      |
//|  - Higher-timeframe confirmation + EMA200 trend filter            |
//|  - ATR stop/target, trailing stop, % risk position sizing         |
//|  - Daily loss limit, loss-streak pause, max open positions        |
//| All indicators are computed in code (same formulas as the Python |
//| bot) so results do not depend on broker indicator variants.       |
//+------------------------------------------------------------------+
#property copyright "trading-bot"
#property link      "https://github.com/jidyanteam-bot/trading-bot"
#property version   "1.10"
#property description "Ensemble strategy EA with regime detection, HTF filter and ATR risk management."

#include <Trade/Trade.mqh>

//==================================================================== inputs
input group "=== General ==="
input ENUM_TIMEFRAMES InpTF              = PERIOD_M15; // Working timeframe
input bool            InpUseHTF          = true;       // Confirm with higher timeframe
input ENUM_TIMEFRAMES InpHTF             = PERIOD_H1;  // Higher timeframe
input bool            InpTradeEnabled    = true;       // Trade (false = signals/alerts only)
input bool            InpAllowShort      = true;       // Allow SELL positions
input bool            InpCloseOnOpposite = true;       // Close position on opposite signal
input ulong           InpMagic           = 20261219;   // Magic number
input int             InpMaxSpreadPts    = 30;         // Max spread in points (0 = off)
input bool            InpAlerts          = true;       // Alert popup on signals
input bool            InpPush            = false;      // Push notification to MT5 mobile

input group "=== Indicators ==="
input int    InpEmaFast   = 9;     // EMA fast
input int    InpEmaSlow   = 21;    // EMA slow
input int    InpEmaTrend  = 200;   // EMA trend filter
input int    InpRsiPeriod = 14;    // RSI period
input int    InpMacdFast  = 12;    // MACD fast
input int    InpMacdSlow  = 26;    // MACD slow
input int    InpMacdSig   = 9;     // MACD signal
input int    InpBBPeriod  = 20;    // Bollinger period
input double InpBBDev     = 2.0;   // Bollinger deviation
input int    InpStochK    = 14;    // Stochastic %K
input int    InpAtrPeriod = 14;    // ATR period (stops) and ADX period
input int    InpStPeriod  = 10;    // Supertrend ATR period
input double InpStMult    = 3.0;   // Supertrend multiplier

input group "=== Strategy ==="
input double InpThreshold     = 0.35; // Min ensemble score to signal (0..1)
input double InpMinConfidence = 60;   // Min confidence %
input double InpAdxTrend      = 22;   // ADX above this = trending market
input bool   InpTrendFilter   = true; // Block trades against EMA200 in trends
input double W_EmaCross       = 1.0;  // Weight: EMA cross
input double W_Macd           = 1.0;  // Weight: MACD
input double W_Supertrend     = 1.2;  // Weight: Supertrend
input double W_Ichimoku       = 0.8;  // Weight: Ichimoku
input double W_VolumeFlow     = 0.8;  // Weight: VWAP/OBV flow
input double W_Rsi            = 1.0;  // Weight: RSI reversion
input double W_Bollinger      = 1.0;  // Weight: Bollinger bounce
input double W_Stochastic     = 0.8;  // Weight: Stochastic

input group "=== Risk ==="
input double InpRiskPct         = 1.0; // Risk per trade, % of equity
input double InpAtrSlMult       = 1.5; // Stop loss = ATR x
input double InpRR              = 2.0; // Take profit = stop distance x
input double InpTrailAtrMult    = 1.0; // Trailing stop ATR x (0 = off)
input double InpMaxDailyLossPct = 5.0; // Halt for the day after this % loss
input int    InpMaxConsecLosses = 3;   // Pause after N losses in a row
input int    InpMaxPositions    = 3;   // Max open positions (all symbols, this magic)
input double InpCommissionPerLot = 0;  // Round-turn commission per lot, account currency (ECN)

input group "=== Scalping mode ==="
input bool            InpScalpMode         = false;      // Enable scalping mode
input ENUM_TIMEFRAMES InpScalpTF           = PERIOD_M1;  // Scalp: working timeframe
input ENUM_TIMEFRAMES InpScalpHTF          = PERIOD_M15; // Scalp: higher timeframe
input int             InpScalpEmaFast      = 5;          // Scalp: EMA fast
input int             InpScalpEmaSlow      = 13;         // Scalp: EMA slow
input int             InpScalpStPeriod     = 7;          // Scalp: Supertrend period
input double          InpScalpStMult       = 2.0;        // Scalp: Supertrend multiplier
input double          InpScalpAtrSlMult    = 1.0;        // Scalp: stop loss = ATR x
input double          InpScalpRR           = 1.5;        // Scalp: take profit = stop distance x
input double          InpScalpTrailAtr     = 0.7;        // Scalp: trailing stop ATR x (0 = off)
input int             InpScalpMaxSpreadPts = 15;         // Scalp: max spread in points
input double          InpMaxSpreadAtrPct   = 15;         // Scalp: max spread as % of ATR (0 = off)
input bool            InpSessionFilter     = true;       // Scalp: trade only inside session hours
input int             InpSessionStart      = 8;          // Scalp: session start hour (server time)
input int             InpSessionEnd        = 20;         // Scalp: session end hour (server time)
input double          InpBreakevenR        = 0.6;        // Scalp: move SL to entry at this x SL distance (0 = off)
input int             InpBreakevenLockPts  = 2;          // Scalp: points locked beyond entry
input int             InpMaxBarsInTrade    = 15;         // Scalp: close trade after N bars (0 = off)

//==================================================================== types
#define BARS     400
#define HTF_BARS 300
#define NSTRAT   8

struct Row
  {
   double close, emaFast, emaSlow, emaTrend, rsi, hist;
   double bbUpper, bbLower, atr, stochK, stochD, adx, stDir;
   double vwap, obv, obvEma, volume, volMa;
   double tenkan, kijun, spanA, spanB;
  };

struct Signal
  {
   int    side;        // 1 buy, -1 sell, 0 hold
   double score;
   double confidence;
   double atr;
   double close;
   bool   trend;       // regime
   string reasons;
  };

//==================================================================== globals
CTrade   trade;
// effective parameters (standard inputs, or scalping inputs when InpScalpMode)
ENUM_TIMEFRAMES g_tf, g_htf;
int      g_emaFastP, g_emaSlowP, g_stPeriodP, g_maxSpreadP;
double   g_stMultP, g_atrSlMultP, g_rrP, g_trailP;
double   g_lastAtr   = 0;
datetime g_lastBar   = 0;
int      g_day       = -1;
double   g_dayEquity = 0;
int      g_streak    = 0;
double   g_weights[NSTRAT];
bool     g_isTrend[NSTRAT] = {true, true, true, true, true, false, false, false};

MqlRates g_r[];
double   g_close[], g_emaF[], g_emaS[], g_emaT[], g_rsi[], g_hist[], g_atr[];
double   g_stDir[], g_adx[], g_obv[], g_obvEma[], g_rawK[];

//==================================================================== math helpers
void EMA(const double &src[], int n, int p, double &out[])
  {
   ArrayResize(out, n);
   double k = 2.0 / (p + 1.0);
   out[0] = src[0];
   for(int i = 1; i < n; i++)
      out[i] = out[i - 1] + k * (src[i] - out[i - 1]);
  }

void RMA(const double &src[], int n, int p, double &out[])   // Wilder smoothing
  {
   ArrayResize(out, n);
   double a = 1.0 / p;
   out[0] = src[0];
   for(int i = 1; i < n; i++)
      out[i] = out[i - 1] + a * (src[i] - out[i - 1]);
  }

void TrueRange(const MqlRates &r[], int n, double &tr[])
  {
   ArrayResize(tr, n);
   for(int i = 0; i < n; i++)
     {
      tr[i] = r[i].high - r[i].low;
      if(i > 0)
         tr[i] = MathMax(tr[i], MathMax(MathAbs(r[i].high - r[i - 1].close),
                                        MathAbs(r[i].low - r[i - 1].close)));
     }
  }

void SupertrendDir(const MqlRates &r[], const double &atr[], int n, double mult, double &dir[])
  {
   ArrayResize(dir, n);
   double fuPrev = 0, flPrev = 0;
   for(int i = 0; i < n; i++)
     {
      double hl2 = (r[i].high + r[i].low) / 2.0;
      double up  = hl2 + mult * atr[i];
      double lo  = hl2 - mult * atr[i];
      if(i == 0)
        {
         fuPrev = up;
         flPrev = lo;
         dir[0] = 1;
         continue;
        }
      double fu = (up < fuPrev || r[i - 1].close > fuPrev) ? up : fuPrev;
      double fl = (lo > flPrev || r[i - 1].close < flPrev) ? lo : flPrev;
      if(dir[i - 1] > 0)
         dir[i] = (r[i].close < fl) ? -1 : 1;
      else
         dir[i] = (r[i].close > fu) ? 1 : -1;
      fuPrev = fu;
      flPrev = fl;
     }
  }

double Mid(int i, int w)   // (highest high + lowest low) / 2 over w bars ending at i
  {
   double hh = g_r[i].high, ll = g_r[i].low;
   for(int j = i - w + 1; j < i; j++)
     {
      hh = MathMax(hh, g_r[j].high);
      ll = MathMin(ll, g_r[j].low);
     }
   return (hh + ll) / 2.0;
  }

double StochK(int i) { return (g_rawK[i] + g_rawK[i - 1] + g_rawK[i - 2]) / 3.0; }
double StochD(int i) { return (StochK(i) + StochK(i - 1) + StochK(i - 2)) / 3.0; }

//==================================================================== indicators
bool Compute()
  {
   ArraySetAsSeries(g_r, false);
   int n = CopyRates(_Symbol, g_tf, 1, BARS, g_r);   // closed bars only, oldest first
   if(n < BARS)
      return false;

   double vol[], up[], dn[], pdm[], mdm[], tr[], trSt[], atrSt[];
   double upR[], dnR[], pdmR[], mdmR[], trR[], dx[], macdF[], macdS[], line[], sig[];
   ArrayResize(g_close, n); ArrayResize(vol, n); ArrayResize(up, n); ArrayResize(dn, n);
   ArrayResize(pdm, n); ArrayResize(mdm, n); ArrayResize(g_obv, n); ArrayResize(g_rawK, n);
   ArrayResize(line, n); ArrayResize(dx, n); ArrayResize(g_rsi, n); ArrayResize(g_hist, n);

   for(int i = 0; i < n; i++)
     {
      g_close[i] = g_r[i].close;
      vol[i]     = (double)g_r[i].tick_volume;
      double d   = (i > 0) ? g_close[i] - g_close[i - 1] : 0;
      up[i] = MathMax(d, 0);
      dn[i] = MathMax(-d, 0);
      double hu = (i > 0) ? g_r[i].high - g_r[i - 1].high : 0;
      double ld = (i > 0) ? g_r[i - 1].low - g_r[i].low : 0;
      pdm[i] = (hu > ld && hu > 0) ? hu : 0;
      mdm[i] = (ld > hu && ld > 0) ? ld : 0;
      double s = (d > 0) ? 1 : (d < 0 ? -1 : 0);
      g_obv[i] = (i > 0 ? g_obv[i - 1] : 0) + s * vol[i];
      g_rawK[i] = 50;
      if(i >= InpStochK - 1)
        {
         double hh = g_r[i].high, ll = g_r[i].low;
         for(int j = i - InpStochK + 1; j < i; j++)
           {
            hh = MathMax(hh, g_r[j].high);
            ll = MathMin(ll, g_r[j].low);
           }
         if(hh > ll)
            g_rawK[i] = 100.0 * (g_close[i] - ll) / (hh - ll);
        }
     }

   EMA(g_close, n, g_emaFastP, g_emaF);
   EMA(g_close, n, g_emaSlowP, g_emaS);
   EMA(g_close, n, InpEmaTrend, g_emaT);
   EMA(g_obv, n, 20, g_obvEma);

   // RSI (Wilder)
   RMA(up, n, InpRsiPeriod, upR);
   RMA(dn, n, InpRsiPeriod, dnR);
   for(int i = 0; i < n; i++)
      g_rsi[i] = (dnR[i] == 0) ? (upR[i] > 0 ? 100 : 50) : 100 - 100 / (1 + upR[i] / dnR[i]);

   // MACD histogram (EMA signal line)
   EMA(g_close, n, InpMacdFast, macdF);
   EMA(g_close, n, InpMacdSlow, macdS);
   for(int i = 0; i < n; i++)
      line[i] = macdF[i] - macdS[i];
   EMA(line, n, InpMacdSig, sig);
   for(int i = 0; i < n; i++)
      g_hist[i] = line[i] - sig[i];

   // ATR, ADX (Wilder), Supertrend
   TrueRange(g_r, n, tr);
   RMA(tr, n, InpAtrPeriod, g_atr);
   RMA(tr, n, InpAtrPeriod, trR);
   RMA(pdm, n, InpAtrPeriod, pdmR);
   RMA(mdm, n, InpAtrPeriod, mdmR);
   for(int i = 0; i < n; i++)
     {
      double pdi = trR[i] > 0 ? 100 * pdmR[i] / trR[i] : 0;
      double mdi = trR[i] > 0 ? 100 * mdmR[i] / trR[i] : 0;
      dx[i] = (pdi + mdi) > 0 ? 100 * MathAbs(pdi - mdi) / (pdi + mdi) : 0;
     }
   RMA(dx, n, InpAtrPeriod, g_adx);
   RMA(tr, n, g_stPeriodP, atrSt);
   SupertrendDir(g_r, atrSt, n, g_stMultP, g_stDir);
   return true;
  }

void BuildRow(int i, Row &row)
  {
   row.close    = g_close[i];
   row.emaFast  = g_emaF[i];
   row.emaSlow  = g_emaS[i];
   row.emaTrend = g_emaT[i];
   row.rsi      = g_rsi[i];
   row.hist     = g_hist[i];
   row.atr      = g_atr[i];
   row.adx      = g_adx[i];
   row.stDir    = g_stDir[i];
   row.obv      = g_obv[i];
   row.obvEma   = g_obvEma[i];
   row.volume   = (double)g_r[i].tick_volume;
   row.stochK   = StochK(i);
   row.stochD   = StochD(i);

   // Bollinger (population std)
   double sum = 0, sq = 0;
   for(int j = i - InpBBPeriod + 1; j <= i; j++)
      sum += g_close[j];
   double mid = sum / InpBBPeriod;
   for(int j = i - InpBBPeriod + 1; j <= i; j++)
      sq += MathPow(g_close[j] - mid, 2);
   double sd = MathSqrt(sq / InpBBPeriod);
   row.bbUpper = mid + InpBBDev * sd;
   row.bbLower = mid - InpBBDev * sd;

   // rolling VWAP(50) and volume MA(20)
   double pv = 0, vv = 0, vm = 0;
   for(int j = i - 49; j <= i; j++)
     {
      double v = (double)g_r[j].tick_volume;
      pv += v * (g_r[j].high + g_r[j].low + g_r[j].close) / 3.0;
      vv += v;
      if(j > i - 20)
         vm += v;
     }
   row.vwap  = vv > 0 ? pv / vv : row.close;
   row.volMa = vm / 20.0;

   // Ichimoku 9/26/52, cloud shifted 26
   row.tenkan = Mid(i, 9);
   row.kijun  = Mid(i, 26);
   row.spanA  = (Mid(i - 26, 9) + Mid(i - 26, 26)) / 2.0;
   row.spanB  = Mid(i - 26, 52);
  }

//==================================================================== strategies
double S_EmaCross(const Row &r, const Row &p, string &why)
  {
   if(p.emaFast <= p.emaSlow && r.emaFast > r.emaSlow) { why = "EMA golden cross"; return 1.0; }
   if(p.emaFast >= p.emaSlow && r.emaFast < r.emaSlow) { why = "EMA death cross";  return -1.0; }
   if(r.emaFast > r.emaSlow) { why = "EMA fast>slow"; return 0.4; }
   why = "EMA fast<slow";
   return -0.4;
  }

double S_Macd(const Row &r, const Row &p, string &why)
  {
   if(p.hist <= 0 && r.hist > 0) { why = "MACD bullish cross"; return 1.0; }
   if(p.hist >= 0 && r.hist < 0) { why = "MACD bearish cross"; return -1.0; }
   bool rising = r.hist > p.hist;
   if(r.hist > 0) { why = "MACD positive"; return rising ? 0.5 : 0.1; }
   why = "MACD negative";
   return rising ? -0.1 : -0.5;
  }

double S_Supertrend(const Row &r, const Row &p, string &why)
  {
   if(p.stDir != r.stDir) { why = r.stDir > 0 ? "Supertrend flip up" : "Supertrend flip down"; return r.stDir; }
   why = r.stDir > 0 ? "Supertrend up" : "Supertrend down";
   return 0.5 * r.stDir;
  }

double S_Ichimoku(const Row &r, const Row &p, string &why)
  {
   double top = MathMax(r.spanA, r.spanB), bot = MathMin(r.spanA, r.spanB);
   if(r.close > top && r.tenkan > r.kijun) { why = "Above Ichimoku cloud"; return 0.7; }
   if(r.close < bot && r.tenkan < r.kijun) { why = "Below Ichimoku cloud"; return -0.7; }
   return 0;
  }

double S_VolumeFlow(const Row &r, const Row &p, string &why)
  {
   bool spike = r.volMa > 0 && r.volume > 1.5 * r.volMa;
   if(r.close > r.vwap && r.obv > r.obvEma) { why = "Price>VWAP & OBV rising";  return spike ? 0.8 : 0.4; }
   if(r.close < r.vwap && r.obv < r.obvEma) { why = "Price<VWAP & OBV falling"; return spike ? -0.8 : -0.4; }
   return 0;
  }

double S_Rsi(const Row &r, const Row &p, string &why)
  {
   if(p.rsi < 30 && r.rsi >= 30) { why = StringFormat("RSI leaves oversold (%.0f)", r.rsi);   return 1.0; }
   if(p.rsi > 70 && r.rsi <= 70) { why = StringFormat("RSI leaves overbought (%.0f)", r.rsi); return -1.0; }
   if(r.rsi < 25) { why = StringFormat("RSI oversold (%.0f)", r.rsi);   return 0.6; }
   if(r.rsi > 75) { why = StringFormat("RSI overbought (%.0f)", r.rsi); return -0.6; }
   return 0;
  }

double S_Bollinger(const Row &r, const Row &p, string &why)
  {
   if(p.close < p.bbLower && r.close > r.bbLower) { why = "Bounce off lower Bollinger";   return 1.0; }
   if(p.close > p.bbUpper && r.close < r.bbUpper) { why = "Rejection at upper Bollinger"; return -1.0; }
   return 0;
  }

double S_Stochastic(const Row &r, const Row &p, string &why)
  {
   if(p.stochK <= p.stochD && r.stochK > r.stochD && r.stochK < 25) { why = "Stochastic bullish cross"; return 1.0; }
   if(p.stochK >= p.stochD && r.stochK < r.stochD && r.stochK > 75) { why = "Stochastic bearish cross"; return -1.0; }
   return 0;
  }

double RunStrategy(int k, const Row &r, const Row &p, string &why)
  {
   switch(k)
     {
      case 0: return S_EmaCross(r, p, why);
      case 1: return S_Macd(r, p, why);
      case 2: return S_Supertrend(r, p, why);
      case 3: return S_Ichimoku(r, p, why);
      case 4: return S_VolumeFlow(r, p, why);
      case 5: return S_Rsi(r, p, why);
      case 6: return S_Bollinger(r, p, why);
      case 7: return S_Stochastic(r, p, why);
     }
   return 0;
  }

//==================================================================== ensemble
int HtfBias()
  {
   MqlRates h[];
   ArraySetAsSeries(h, false);
   int n = CopyRates(_Symbol, g_htf, 1, HTF_BARS, h);
   if(n < 100)
      return 0;
   double c[], ef[], es[], tr[], at[], dir[];
   ArrayResize(c, n);
   for(int i = 0; i < n; i++)
      c[i] = h[i].close;
   EMA(c, n, g_emaFastP, ef);
   EMA(c, n, g_emaSlowP, es);
   TrueRange(h, n, tr);
   RMA(tr, n, g_stPeriodP, at);
   SupertrendDir(h, at, n, g_stMultP, dir);
   int k = n - 1;
   if(ef[k] > es[k] && dir[k] > 0) return 1;
   if(ef[k] < es[k] && dir[k] < 0) return -1;
   return 0;
  }

bool Evaluate(Signal &s)
  {
   if(!Compute())
      return false;
   int last = ArraySize(g_close) - 1;
   Row r, p;
   BuildRow(last, r);
   BuildRow(last - 1, p);

   s.trend   = r.adx >= InpAdxTrend;
   s.reasons = "";
   double total = 0, wsum = 0;
   double votes[NSTRAT];
   for(int k = 0; k < NSTRAT; k++)
     {
      double w = g_weights[k];
      if(s.trend == g_isTrend[k])
         w *= 1.5;                    // regime boost
      string why = "";
      votes[k] = RunStrategy(k, r, p, why);
      if(votes[k] != 0 && why != "")
         s.reasons += (s.reasons == "" ? "" : "; ") + why;
      total += w * votes[k];
      wsum  += w;
     }
   s.score = wsum > 0 ? total / wsum : 0;

   int nz = 0, agree = 0;
   for(int k = 0; k < NSTRAT; k++)
      if(votes[k] != 0)
        {
         nz++;
         if((votes[k] > 0) == (s.score > 0))
            agree++;
        }
   double agreeRatio = nz > 0 ? (double)agree / nz : 0;
   s.confidence = NormalizeDouble(100 * (0.5 * MathMin(MathAbs(s.score) / InpThreshold, 1) + 0.5 * agreeRatio), 1);
   s.atr   = r.atr;
   s.close = r.close;
   s.side  = s.score >= InpThreshold ? 1 : (s.score <= -InpThreshold ? -1 : 0);

   // filters
   if(s.side != 0 && InpTrendFilter && s.trend)
      if((s.side > 0 && r.close < r.emaTrend) || (s.side < 0 && r.close > r.emaTrend))
        { s.side = 0; s.reasons += "; Blocked: against EMA200"; }
   if(s.side != 0 && InpUseHTF)
     {
      int bias = HtfBias();
      if(bias != 0 && bias != s.side)
        { s.side = 0; s.reasons += "; Blocked: higher timeframe disagrees"; }
     }
   if(s.side != 0 && s.confidence < InpMinConfidence)
     { s.side = 0; s.reasons += StringFormat("; Blocked: confidence %.1f%%", s.confidence); }
   return true;
  }

//==================================================================== risk & trading
void RollDay()
  {
   MqlDateTime dt;
   TimeToStruct(TimeCurrent(), dt);
   if(dt.day_of_year != g_day)
     {
      g_day       = dt.day_of_year;
      g_dayEquity = AccountInfoDouble(ACCOUNT_EQUITY);
      g_streak    = 0;
     }
  }

int CountPositions(bool thisSymbolOnly)
  {
   int c = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      if(PositionGetTicket(i) == 0) continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      if(thisSymbolOnly && PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      c++;
     }
   return c;
  }

bool InSession()
  {
   MqlDateTime dt;
   TimeToStruct(TimeCurrent(), dt);
   if(InpSessionStart <= InpSessionEnd)
      return dt.hour >= InpSessionStart && dt.hour < InpSessionEnd;
   return dt.hour >= InpSessionStart || dt.hour < InpSessionEnd;   // overnight session
  }

bool CanTrade(string &why, double atr)
  {
   if(CountPositions(false) >= InpMaxPositions) { why = "max open positions"; return false; }
   if(g_dayEquity > 0 && AccountInfoDouble(ACCOUNT_EQUITY) <= g_dayEquity * (1 - InpMaxDailyLossPct / 100))
     { why = "daily loss limit hit"; return false; }
   if(g_streak >= InpMaxConsecLosses) { why = StringFormat("%d losses in a row", g_streak); return false; }
   if(g_maxSpreadP > 0 && SymbolInfoInteger(_Symbol, SYMBOL_SPREAD) > g_maxSpreadP)
     { why = "spread too wide"; return false; }
   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) || !MQLInfoInteger(MQL_TRADE_ALLOWED))
     { why = "algo trading disabled in terminal"; return false; }
   if(InpScalpMode)
     {
      if(InpSessionFilter && !InSession())
        { why = "outside session hours"; return false; }
      double spread = (double)SymbolInfoInteger(_Symbol, SYMBOL_SPREAD) * _Point;
      if(InpMaxSpreadAtrPct > 0 && atr > 0 && spread > atr * InpMaxSpreadAtrPct / 100.0)
        { why = StringFormat("spread is %.0f%% of ATR", 100.0 * spread / atr); return false; }
     }
   return true;
  }

double LotsForRisk(double slDist)
  {
   double riskMoney = AccountInfoDouble(ACCOUNT_EQUITY) * InpRiskPct / 100.0;
   double tickSize  = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   double tickValue = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE_LOSS);
   if(tickValue <= 0)
      tickValue = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE);
   if(tickSize <= 0 || tickValue <= 0 || slDist <= 0)
      return 0;
   double lossPerLot = slDist / tickSize * tickValue + InpCommissionPerLot;
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double vmin = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double vmax = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   double lots = MathFloor(riskMoney / lossPerLot / step) * step;
   if(lots < vmin)
      return 0;                       // never exceed the risk budget
   return NormalizeDouble(MathMin(lots, vmax), 8);
  }

void Notify(string msg)
  {
   Print(msg);
   if(InpAlerts) Alert(msg);
   if(InpPush)   SendNotification(msg);
  }

void Trail(ulong ticket, int dir, double sl, double tp, double atr);   // defined below

void ManagePosition(const Signal &s)
  {
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC) != InpMagic || PositionGetString(POSITION_SYMBOL) != _Symbol)
         continue;
      long   type = PositionGetInteger(POSITION_TYPE);
      double sl   = PositionGetDouble(POSITION_SL);
      double tp   = PositionGetDouble(POSITION_TP);
      int    dir  = (type == POSITION_TYPE_BUY) ? 1 : -1;

      if(InpCloseOnOpposite && s.side == -dir)
        {
         if(trade.PositionClose(ticket))
            Notify(StringFormat("%s: closed on opposite signal", _Symbol));
         continue;
        }
      if(!InpScalpMode)              // scalping mode trails on every tick instead
         Trail(ticket, dir, sl, tp, s.atr);
     }
  }

double MinStopDist()
  {
   return (double)(SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) + 1) * _Point;
  }

void Trail(ulong ticket, int dir, double sl, double tp, double atr)
  {
   if(g_trailP <= 0 || atr <= 0)
      return;
   double d = MathMax(g_trailP * atr, MinStopDist());
   if(dir > 0)
     {
      double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
      double nsl = NormalizeDouble(bid - d, _Digits);
      if(nsl > sl + _Point)
         trade.PositionModify(ticket, nsl, tp);
     }
   else
     {
      double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
      double nsl = NormalizeDouble(ask + d, _Digits);
      if(sl == 0 || nsl < sl - _Point)
         trade.PositionModify(ticket, nsl, tp);
     }
  }

// Scalping: runs on every tick — time exit, breakeven, trailing stop.
void ManageTick()
  {
   if(g_lastAtr <= 0)
      return;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if((ulong)PositionGetInteger(POSITION_MAGIC) != InpMagic || PositionGetString(POSITION_SYMBOL) != _Symbol)
         continue;
      int    dir   = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY) ? 1 : -1;
      double open  = PositionGetDouble(POSITION_PRICE_OPEN);
      double sl    = PositionGetDouble(POSITION_SL);
      double tp    = PositionGetDouble(POSITION_TP);
      double price = dir > 0 ? SymbolInfoDouble(_Symbol, SYMBOL_BID) : SymbolInfoDouble(_Symbol, SYMBOL_ASK);

      // 1) time exit: a scalp that has not worked within N bars is closed
      datetime opened = (datetime)PositionGetInteger(POSITION_TIME);
      if(InpMaxBarsInTrade > 0 && TimeCurrent() - opened >= (long)InpMaxBarsInTrade * PeriodSeconds(g_tf))
        {
         if(trade.PositionClose(ticket))
            Notify(StringFormat("%s: closed after %d bars (time exit)", _Symbol, InpMaxBarsInTrade));
         continue;
        }

      // 2) breakeven: once in profit by BreakevenR x stop distance, lock entry + a few points
      if(InpBreakevenR > 0)
        {
         double trigger = InpBreakevenR * g_atrSlMultP * g_lastAtr;
         double be      = NormalizeDouble(open + dir * InpBreakevenLockPts * _Point, _Digits);
         bool   needed  = dir > 0 ? (sl < be) : (sl == 0 || sl > be);
         bool   room    = dir * (price - be) >= MinStopDist();
         if(needed && room && dir * (price - open) >= trigger && trade.PositionModify(ticket, be, tp))
           {
            sl = be;
            Print(_Symbol, ": stop moved to breakeven");
           }
        }

      // 3) trailing stop
      Trail(ticket, dir, sl, tp, g_lastAtr);
     }
  }

void TryOpen(const Signal &s)
  {
   if(s.side == 0 || (s.side < 0 && !InpAllowShort))
      return;
   string side = s.side > 0 ? "BUY" : "SELL";
   Notify(StringFormat("%s %s signal | score %+.2f | conf %.1f%% | %s | %s",
                       _Symbol, side, s.score, s.confidence, s.trend ? "trend" : "range", s.reasons));
   if(!InpTradeEnabled)
      return;
   string why;
   if(!CanTrade(why, s.atr))
     {
      Print(_Symbol, " ", side, " skipped: ", why);
      return;
     }
   double slDist  = g_atrSlMultP * s.atr;
   double minDist = (double)SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) * _Point;
   slDist = MathMax(slDist, minDist + 2 * _Point);
   double lots = LotsForRisk(slDist);
   if(lots <= 0)
     {
      Print(_Symbol, ": position size below broker minimum for the risk budget — skipped");
      return;
     }
   bool ok;
   if(s.side > 0)
     {
      double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
      ok = trade.Buy(lots, _Symbol, 0,
                     NormalizeDouble(ask - slDist, _Digits),
                     NormalizeDouble(ask + g_rrP * slDist, _Digits), "ensemble");
     }
   else
     {
      double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
      ok = trade.Sell(lots, _Symbol, 0,
                      NormalizeDouble(bid + slDist, _Digits),
                      NormalizeDouble(bid - g_rrP * slDist, _Digits), "ensemble");
     }
   if(!ok)
      Print(_Symbol, " order failed: ", trade.ResultRetcode(), " ", trade.ResultRetcodeDescription());
  }

void ShowPanel(const Signal &s)
  {
   string side = s.side > 0 ? "BUY" : (s.side < 0 ? "SELL" : "HOLD");
   Comment(StringFormat("TradingBotEA  |  %s %s  |  %s\n"
                        "Signal: %s   Score: %+.2f   Confidence: %.1f%%\n"
                        "Regime: %s   ATR: %s\n"
                        "Day P/L: %.2f   Loss streak: %d / %d\n"
                        "Trading: %s\n%s",
                        _Symbol, EnumToString(g_tf),
                        InpScalpMode ? (InpSessionFilter && !InSession() ? "SCALP (outside session)" : "SCALP") : "STANDARD",
                        side, s.score, s.confidence,
                        s.trend ? "TREND" : "RANGE", DoubleToString(s.atr, _Digits),
                        AccountInfoDouble(ACCOUNT_EQUITY) - g_dayEquity, g_streak, InpMaxConsecLosses,
                        InpTradeEnabled ? "ON" : "SIGNALS ONLY", s.reasons));
  }

//==================================================================== events
void ApplyMode()
  {
   g_tf = InpTF;              g_htf = InpHTF;
   g_emaFastP = InpEmaFast;   g_emaSlowP = InpEmaSlow;
   g_stPeriodP = InpStPeriod; g_stMultP = InpStMult;
   g_atrSlMultP = InpAtrSlMult; g_rrP = InpRR;
   g_trailP = InpTrailAtrMult;  g_maxSpreadP = InpMaxSpreadPts;
   if(!InpScalpMode)
      return;
   g_tf = InpScalpTF;              g_htf = InpScalpHTF;
   g_emaFastP = InpScalpEmaFast;   g_emaSlowP = InpScalpEmaSlow;
   g_stPeriodP = InpScalpStPeriod; g_stMultP = InpScalpStMult;
   g_atrSlMultP = InpScalpAtrSlMult; g_rrP = InpScalpRR;
   g_trailP = InpScalpTrailAtr;      g_maxSpreadP = InpScalpMaxSpreadPts;
  }

int OnInit()
  {
   if(InpThreshold <= 0 || InpRiskPct <= 0 || InpRiskPct > 10)
     {
      Print("Invalid inputs: threshold must be > 0 and risk between 0 and 10%");
      return INIT_PARAMETERS_INCORRECT;
     }
   g_weights[0] = W_EmaCross;   g_weights[1] = W_Macd;
   g_weights[2] = W_Supertrend; g_weights[3] = W_Ichimoku;
   g_weights[4] = W_VolumeFlow; g_weights[5] = W_Rsi;
   g_weights[6] = W_Bollinger;  g_weights[7] = W_Stochastic;
   ApplyMode();
   if(InpScalpMode)
     {
      g_weights[3] = 0;               // Ichimoku is too slow for scalping
      if(PeriodSeconds(g_tf) > PeriodSeconds(PERIOD_M5))
         Print("Warning: scalping mode is meant for M1-M5; current scalp timeframe is ", EnumToString(g_tf));
      if(InpCommissionPerLot == 0)
         Print("Note: set InpCommissionPerLot if your account charges commission (ECN) — sizing ignores it otherwise");
     }
   trade.SetExpertMagicNumber(InpMagic);
   trade.SetTypeFillingBySymbol(_Symbol);
   trade.SetDeviationInPoints(20);
   RollDay();
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   Comment("");
  }

void OnTick()
  {
   RollDay();
   if(InpScalpMode)
      ManageTick();
   datetime t = iTime(_Symbol, g_tf, 0);
   if(t == 0 || t == g_lastBar)
      return;                         // act once per closed bar
   Signal s;
   if(!Evaluate(s))
      return;                         // history not loaded yet; retry next tick
   g_lastBar = t;
   g_lastAtr = s.atr;
   ManagePosition(s);
   if(CountPositions(true) == 0)
      TryOpen(s);
   ShowPanel(s);
  }

void OnTradeTransaction(const MqlTradeTransaction &trans, const MqlTradeRequest &req, const MqlTradeResult &res)
  {
   if(trans.type != TRADE_TRANSACTION_DEAL_ADD || !HistoryDealSelect(trans.deal))
      return;
   if((ulong)HistoryDealGetInteger(trans.deal, DEAL_MAGIC) != InpMagic)
      return;
   if(HistoryDealGetString(trans.deal, DEAL_SYMBOL) != _Symbol)
      return;
   long entry = HistoryDealGetInteger(trans.deal, DEAL_ENTRY);
   if(entry != DEAL_ENTRY_OUT && entry != DEAL_ENTRY_OUT_BY)
      return;
   double pnl = HistoryDealGetDouble(trans.deal, DEAL_PROFIT)
              + HistoryDealGetDouble(trans.deal, DEAL_SWAP)
              + HistoryDealGetDouble(trans.deal, DEAL_COMMISSION);
   g_streak = pnl < 0 ? g_streak + 1 : 0;
   Notify(StringFormat("%s position closed  P/L %.2f  (loss streak %d)", _Symbol, pnl, g_streak));
  }
//+------------------------------------------------------------------+
