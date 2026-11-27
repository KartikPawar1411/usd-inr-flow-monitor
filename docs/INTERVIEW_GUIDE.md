# USD/INR & FPI Flow Monitor — Interview guide

## 60-second explanation

"This monitor combines the USD/INR spot and forward curve from NSE's currency-derivatives
bhavcopy with FPI flow data from NSDL. I convert each traded futures contract into an
annualised forward premium. I exclude untraded contracts, because NSE publishes
theoretical settlements for them and their stale closes would distort the curve. Then I
back out the CIP-implied USD rate using CCIL T-Bill and TREPS rates. On flows, NSDL's
reporting date T covers trades up to T−1, so before testing any flow–FX association I re-date
flows to the trade date using an exchange calendar built from which days NSE actually
published files. That way no information from after the FX move leaks in. The output is
framed as association, not causality, because global risk drives both flows and the rupee,
and the RBI intervenes."

## Concepts it tests

* Covered interest parity; forward points vs annualised premium; why INR trades at a premium
* Onshore vs offshore (NDF) markets; RBI intervention in spot and forwards; FX reserves
* FPI routes (equity, debt general limit, VRR, FAR) and what drives each
* Look-ahead bias and publication lags; HAC standard errors for autocorrelated residuals
* Correlation vs causation; omitted-variable bias; simultaneity

## Derivations to know

* CIP: investing 1 USD in INR and hedging forward must equal investing in USD:
  S(1 + r_INR d/365) = F(1 + r_USD d/360) ⇒ F/S − 1 ≈ (r_INR − r_USD)·d/365.
* Annualised premium = (F/S − 1)·365/d. Forward points = F − S (quoted in paise).
* Newey-West variance: Σ̂ = Γ₀ + Σ_{l=1}^{L} (1 − l/(L+1))(Γ_l + Γ_lᵀ). It corrects OLS standard errors for
  serial correlation and heteroskedasticity.

## Likely questions

1. *Why does INR trade at a forward premium?* INR interest rates exceed USD rates. Under
   CIP the forward is above spot by roughly the differential, adjusted for basis.
2. *Why is the CIP-implied USD rate not equal to SOFR?* Cross-currency basis, capital
   controls, the RBI's forward book, and counterparty and credit effects. Onshore arbitrage is
   restricted.
3. *How do you avoid look-ahead bias with NSDL data?* Re-date flows to the trade date they
   describe, and only regress FX changes on flows known at or before the FX observation.
4. *What would make you trust a flow → FX relationship?* Out-of-sample stability, control for
   DXY and EM FX moves, event studies around index-inclusion flows, and an intervention proxy
   such as weekly reserves changes adjusted for valuation.

## Harder follow-ups

* *Equity outflows were heavy but the rupee barely moved. Why?* RBI selling dollars (reserves
  fall), offsetting debt or FDI inflows, or importers' hedging demand easing.
* *Why use futures instead of interbank forwards?* Public and free. Interbank forward premia
  are an FBIL benchmark behind registration. Exchange futures are a close but smaller and
  differently timed market, so I compare them only on the same file's spot.
* *What's wrong with daily regressions here?* Small sample (one month of public daily data),
  fat-tailed flows (block deals), and overlapping information. I report HAC errors and refuse
  to estimate below 30 observations.

## Limitations and improvements

* Add NSDL archive pages via manual import for multi-year daily flows. Add FBIL forward premia
  and MIFOR. Add RBI weekly reserves. Model the forward premium against the INR-USD rate
  differential with an explicit basis term. Add USDINR option implied vols from the CD
  bhavcopy (CDO contracts are already in the stored panel).

## New modules — likely questions

* *How did you get a reference-rate history without FBIL access?* Exchange futures settle on the
  reference rate at expiry; I extracted those prints and validated them against NSDL's
  conversion rate — identical to the paise on every overlapping date.
* *Do DIIs offset FPI selling?* The framework is built (offset ratio, HAC regression), but the
  public DII table shows one day at a time; I report the sample size and withhold the regression
  below 30 sessions instead of over-reading one day.
* *How do you avoid look-ahead in regime classification?* Thresholds are expanding-window
  terciles shifted by one session; a unit test changes only future data and checks past labels
  are identical.
