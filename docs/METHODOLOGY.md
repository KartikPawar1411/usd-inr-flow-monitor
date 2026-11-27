# USD/INR & FPI Flow Monitor — Methodology

## 1. What is calculated

| Output | Definition | Source |
|---|---|---|
| USD/INR spot | `UndrlygPric` of USDINR futures (exchange reference); CCIL interbank weighted rate; NSDL's conversion rate | NSE CD bhavcopy, CCIL, NSDL |
| Realised vol | 21- and 63-session close-to-close, annualised with observed sessions/year | NSE |
| Forward curve | Annualised premium of every *traded* USDINR future | NSE CD bhavcopy |
| Premium history | Most-traded monthly future (≥ 5 days to expiry) each day | NSE CD bhavcopy |
| CIP-implied USD rate | USD rate consistent with F, S and an observed INR rate | Derived |
| FPI flows | Net investment by category and route, INR crore and US$ mn | NSDL daily / monthly reports |
| Flow–FX association | OLS of daily FX change on equity flow with Newey-West errors; cross-correlations | Derived |

**Why it matters.** FPI flows are a visible part of the INR balance of payments. Desks watch
them alongside the forward premium, which reflects the INR-USD rate differential and
onshore dollar demand for hedging, and alongside RBI's management of the rupee.

## 2. Spot

Three series are shown side by side and never blended:

* **NSE underlying** — the `UndrlygPric` published with USDINR futures each day (consistent in
  timing with futures settlement prices, used for all forward calculations);
* **CCIL interbank** — weighted-average traded rate (snapshot page, two days per fetch);
* **NSDL conversion rate** — the rate NSDL uses to convert INR flows to USD for that report.
  On 27-Nov-2026 it equalled the final settlement price of the November future (92.4799), which
  is the FBIL reference rate.

## 3. Forward premium

For a futures price F with d calendar days to expiry and spot S (same file, same timing):

```
premium (% p.a.) = (F/S − 1) · 365/d · 100,     premium (paise) = (F − S) · 100
```

Only contracts with traded volume ≥ 1 are used. NSE publishes theoretical settlement prices
for untraded weekly contracts, and their closing prices can be days old (e.g. 95.89 against
spot 92.54 on 26-Nov-2026). Including them would create a spurious kinked curve. The excluded
count is shown.

### Covered interest parity

```
F/S = (1 + r_INR · d/365) / (1 + r_USD · d/360)
⇒ r_USD = [(1 + r_INR·d/365) · S/F − 1] · 360/d
```

With `r_INR` from CCIL T-Bill yields or TREPS, this gives the USD rate the INR forward market
implies. It is a **derived** quantity. Its gap to actual USD money-market rates reflects the
cross-currency basis, onshore capital-account restrictions (participants cannot freely
arbitrage), RBI forward-book operations and timing mismatches.

## 4. FPI flows — timing and alignment

NSDL's own note: data for reporting date T is compiled from custodian reports of trades **on
and up to the previous trading day**. So:

* Charts show flows on their **reporting** date (what NSDL published that day).
* For association tests, flows are moved to the **trade date** they describe: the previous
  session in the evidence-based NSE currency-segment calendar (holidays come from the fetch
  log, not assumed). An FX change on day t is then compared with flows traded on day t
  (contemporaneous) or t−1 (lagged). No flow published after the FX observation is used to
  "explain" it.
* NSDL values negative numbers in parentheses. The parser checks gross purchases − gross
  sales = net.

## 5. Association statistics

```
ΔFX_t (%, log change × 100) = α + β · Flow_{t−lag} (US$ bn) + ε_t
```

OLS with Newey-West (HAC, 3 lags) standard errors, at least 30 overlapping sessions required. The
regression and cross-correlations measure **association**:

* Flows and USD/INR both respond to global risk appetite and the dollar, so common shocks bias
  β away from any structural flow effect.
* RBI intervenes in spot and forwards, absorbing part of any flow pressure. A small β may mean
  intervention, not irrelevance.
* Reverse causality: FPIs may buy *because* the rupee is strengthening.

Nothing here is presented as causal or as a trading signal.

## 6. Data limitations (current state)

* NSDL's public daily table (`Monthly.aspx`) covers the **current month** only. The archive
  requires a form postback and is supported through manual import of saved pages. With 18
  November sessions the regression is below its 30-observation minimum, and the dashboard
  says so instead of reporting an unstable β. History grows with each daily run.
* Monthly flows come from NSDL's calendar-year report: 2026 only, with the current month
  marked provisional.
* FBIL forward premia and MIFOR need registration to download history, so the forward curve
  here is exchange-futures-based only.

## 7. How to read it

A rising annualised premium with a stable INR rate implies a falling implied USD rate, or
more onshore demand for forward dollars (importer hedging, FPI hedges unwinding). Large
equity outflows with a stable spot and falling FX reserves point to intervention. Treat
single-day flow prints with caution: block deals and index rebalancing days create outliers
that the validation layer flags but does not remove.

## 8. Reference rates from exchange data

NSE USDINR futures settle at expiry against the reference rate (FBIL), so a contract's
settlement price **on its own expiry date** is that day's reference rate — weekly and monthly
expiries give ~68 dated observations a year. Independent check: NSDL converts each reporting
date's flows at the previous day's reference rate; on every overlapping date the two agree to
the paise (dashboard table). FBIL's own history remains manual-import only; the RBI homepage
panel shows the rate without a date stamp and is therefore not ingested.

## 9. DII flows and FPI offset

NSDL's daily DII report (banks, insurers, mutual funds, AIFs, others × instrument × route) is
parsed with the same row-span logic as the FPI report and re-dated to the trade date it
describes. Offset ratio on FPI outflow days = −DII/FPI; OLS DII = α + β·FPI with Newey-West
errors once ≥ 30 overlapping sessions exist (β = −1 ⇔ one-for-one absorption). NSDL's public
page shows only the latest day, so the sample grows with each daily run; saved archive pages
can be imported. Association only.

## 10. RBI intervention

Monthly RBI purchases / sales of US dollars (and outstanding net forward position) are published
in the RBI Bulletin / DBIE behind a page postback; they are imported from the official file
(`rbi_fx_intervention__*.csv`). The importer accepts canonical columns or the Bulletin labels
and checks net = purchase − |sale|.

## 11. Macro regimes

Every session is labelled on rupee trend (20-session USD/INR log change), FX volatility (21-day
realised) and carry (near-month annualised forward premium), each against **expanding-window
terciles of data strictly before that session** (minimum 60 sessions) — no look-ahead, verified
by a unit test that changes only future data. Outputs: regime per day, sessions and averages per
regime, trend-regime transition probabilities, and the next-5-session USD/INR change per regime
(ex post, labelled; never a signal).
