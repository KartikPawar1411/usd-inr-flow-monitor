# USD/INR and FPI flows — research note (27 November 2026)

*Generated 27-Nov-2026 21:45 IST from NSE currency-derivatives bhavcopies, CCIL and NSDL.
Measured results; associations are not causal claims.*

**Coverage.** USD/INR (NSE underlying) for 259 sessions (03-Nov-2025 →
27-Nov-2026); NSDL daily FPI flows for 18 reporting dates
(02-Nov → 27-Nov-2026); NSDL monthly flows for 10 months of 2026.

## Spot and forwards

![spot](../reports/charts/usdinr.png)

* USD/INR 92.9035; YTD the rupee has depreciated
  (+3.26% in USD/INR from 89.9690).
  Over the NSDL window (02-Nov → 27-Nov) USD/INR moved
  -2.01%.
* Realised vol: 21d 4.86%, 63d 4.67% p.a.
* Forward premium of the traded futures: 32 days 5.64% p.a. (45.9 paise); 61 days 6.19% p.a. (96.2 paise); 89 days 5.83% p.a. (132.2 paise)
  — 21 untraded contracts excluded.
* CIP check: the USD rate at which covered interest parity would hold exactly, given each
  INR rate in the store (tenor mismatches shown). USD money-market rates are not in this
  dataset; if prevailing USD rates are above these values, the forward premium is wider than
  CIP implies — typically attributed to onshore demand for forward dollar cover and limited
  onshore arbitrage. It is a measured deviation, not a free trade.
* CCIL.MM.TREP.WAVG (5.731%, 1-day tenor) with the 32-day future (premium 5.64% p.a.): CIP-implied USD rate 0.09%.
* CCIL.YTM.TBILL.182D (6.529%, 182-day tenor) with the 89-day future (premium 5.83% p.a.): CIP-implied USD rate 0.68%.
* CCIL.YTM.TBILL.364D (6.639%, 364-day tenor) with the 89-day future (premium 5.83% p.a.): CIP-implied USD rate 0.78%.
* CCIL.YTM.TBILL.91D (5.885%, 91-day tenor) with the 89-day future (premium 5.83% p.a.): CIP-implied USD rate 0.05%.

![fwd](../reports/charts/forward_curve.png)

## FPI flows

![daily](../reports/charts/fpi_daily.png)

* Equity: +US$16,385 mn over 18 reporting dates; 18 inflow days,
  0 outflow days; daily range +US$322 mn to +US$1,724 mn.
  Debt (general + VRR + FAR): +US$857 mn.
* 2026 monthly equity net investment: Jan −₹35,962 cr, Feb +₹22,615 cr, Mar −₹117,775 cr, Apr −₹60,847 cr, May −₹32,963 cr, Jun −₹49,340 cr, Jul +₹20,200 cr, Aug +₹29,631 cr, Sep −₹35,861 cr, Oct −₹34,843 cr.

![monthly](../reports/charts/fpi_monthly.png)

## Flow–FX association

* Contemporaneous correlation between daily FPI equity flow (re-dated to trade date) and the
  USD/INR log change: -0.15 over 18 sessions.
  The HAC regression needs ≥ 30 sessions and is not reported yet.
* A negative sign would be consistent with inflows accompanying rupee appreciation, but common
  global drivers and RBI intervention mean no causal inference is drawn.

## Risks and caveats

* NSDL's public daily table covers only the current month. The flow sample is short.
* Futures premia use exchange settlement prices of traded contracts only. They are not
  interbank forward quotes (FBIL premia need registration).
* CIP-implied USD rates are derived quantities, sensitive to the INR rate chosen and to timing.

## Reference rate from expiring USDINR futures

68 expiry-date prints since 07-Nov-2025; latest
27-Nov-2026: 92.9139. On 5 dates the next session's NSDL conversion rate equals it within 0.00 paise.

## Domestic institutional investors (NSDL)

Reported 27-Nov-2026: DII equity +US$982 mn;
by investor type (all instruments): Banks −US$319 mn, Insurance +US$432 mn, Mutual funds +US$486 mn, AIFs −US$66 mn, Others +US$177 mn. Offset analysis: regression needs 30 overlapping days, have 1.

## Macro regimes (expanding-window thresholds, no look-ahead)

| Regime | Sessions | Avg RV21 % | Avg premium % p.a. | Next-5d USD/INR % (ex post) |
|---|---|---|---|---|
| INR strengthening · normal vol | 38 | 5.26 | 4.03 | +0.007 |
| INR strengthening · low vol | 34 | 3.13 | 1.51 | -0.094 |
| range · high vol | 25 | 7.85 | 4.01 | +0.436 |
| INR strengthening · high vol | 16 | 7.22 | 3.14 | -0.156 |

Descriptive; the next-5-session column uses future data by construction.

RBI intervention: not loaded (manual import of the RBI Bulletin table).
