# USD/INR & FPI Flow Monitor — Data dictionary

## Inputs

| Series / field | Description | Unit | Frequency | Source |
|---|---|---|---|---|
| `NSE.CD.USDINR.UNDERLYING` | `UndrlygPric` of USDINR futures | INR per USD | daily, NSE CD sessions | NSE CD UDiFF bhavcopy |
| `nse_cd` panel: `SttlmPric`, `TtlTradgVol`, `OpnIntrst`, expiry | USDINR futures (`CDF`) | INR per USD, contracts, units | daily | same |
| `CCIL.FX.USDINR.{RATE,HIGH,LOW}` | CCIL interbank spot | INR per USD | daily snapshot | ccilindia.com/spot-rates-inr-usd- |
| `CCIL.FX.USDINR.VOLATILITY` | as published; **unit not stated by CCIL** | unspecified | daily | same |
| `NSDL.FPI.USDINR_CONVERSION` | NSDL's INR→USD conversion rate | INR per USD | daily | NSDL daily trends |
| `NSDL.FPI.<CATEGORY>.<ROUTE>.{NET_INR,NET_USD,GROSS_BUY_INR,GROSS_SELL_INR}` | FPI investment; categories EQUITY, DEBT_GENERAL, DEBT_VRR, DEBT_FAR, HYBRID, MF, AIF, TOTAL; routes EXCHANGE, PRIMARY, SUBTOTAL, … | ₹ crore / US$ mn | daily (reporting date = trades to T−1) | NSDL Latest.aspx / Monthly.aspx |
| `NSDL.FPI.MONTHLY.<COL>.NET_INR` | monthly net investment; status `provisional` for the current month | ₹ crore | monthly | NSDL Yearwise.aspx?RptType=6 |
| `CCIL.YTM.TBILL.*`, `CCIL.MM.TREP.WAVG` | INR rates for CIP | % | daily | CCIL |

## Derived outputs

| Dataset | Column | Unit | Definition |
|---|---|---|---|
| `spot` | `nse_underlying`, `ccil_spot`, `nsdl_conversion` | INR per USD | side-by-side, not blended |
| | `ret_pct` | % | 100 × ln(Sₜ/Sₜ₋₁) of NSE underlying |
| | `rv21_pct`, `rv63_pct` | % p.a. | realised vol, observed annualisation |
| `fwd_curve` | `days` | calendar days | expiry − trade date |
| | `premium_pct_pa` | % p.a. | (F/S − 1)·365/d·100 |
| | `premium_paise` | paise | (F − S)·100 |
| | `n_excluded_untraded` | count | contracts dropped (theoretical settlement) |
| `fwd_history` | `premium_pct_pa` | % p.a. | most-traded monthly future, ≥ 5 days |
| `cip` | `cip_implied_usd_rate_pct` | % ACT/360 | USD rate consistent with F, S, r_INR |
| `fpi_daily` | `<category>_usd_mn`, `<category>_inr_cr` | US$ mn, ₹ crore | by reporting date |
| `flows_by_trade_date` | `equity_usd_mn` | US$ mn | re-dated to previous NSE CD session |
| `association` | `beta_pct_per_usd_bn`, `t_stat_hac`, `p_value_hac`, `r_squared`, `n_obs`, `lag`, `correlation`, `status` | | OLS with Newey-West errors, or reason not estimated |
| `xcorr` | `lag`, `corr`, `n` | | corr(ΔFX(t), flow(t − lag)) |

## DII, reference-rate, intervention and regime outputs

| Dataset / series | Column | Unit | Definition |
|---|---|---|---|
| `NSDL.DII.<TYPE>.<INSTR>.<ROUTE>.{NET_INR,NET_USD}` | value | ₹ cr, US$ mn | NSDL DII daily report |
| `dii_daily` | dii_equity_usd_mn, `<type> (all instruments)` | US$ mn | by reporting date |
| `flow_offset` | n_obs, fpi_outflow_days, median_offset_ratio, correlation, beta, t_stat_hac, r_squared, status | | FPI vs DII equity, trade-date aligned |
| `reference_rates` | date, reference_rate, contract | INR per USD | settlement of USDINR futures on their expiry date |
| `reference_check` | nsdl_date, nsdl_conversion, diff_paise | paise | vs NSDL conversion of the next session |
| `RBI.FXI.{PURCHASE,SALE,NET,NET_FORWARD_OUTSTANDING}_USD_MN` | value | US$ mn | monthly, manual import |
| `regimes` | trend_20d_pct, rv21_pct, premium_pct, trend, vol, carry, regime, fwd_5d_change_pct | %, label | daily; fwd_5d is ex post |
| `regime_summary` | sessions, avg_rv21_pct, avg_premium_pct, next5d_mean_pct | | by regime |
| `regime_transitions` | from × to | probability | trend regime, next session |
