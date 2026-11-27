"""USD/INR forward-curve and FPI-flow analytics.

Forward premium
---------------
From an exchange futures price F (INR per USD) for delivery in d calendar days and spot S:

    annualised premium (%) = (F / S − 1) · 365 / d · 100

Covered interest parity (CIP) links it to the two money-market rates,
F/S = (1 + r_INR · d/365) / (1 + r_USD · d/360), so the premium ≈ r_INR − r_USD. The
CIP-implied USD rate given an INR rate is reported as a *derived* quantity: deviations reflect
basis, capital-account frictions and the timing mismatch between the futures settlement and
the INR rate, not an arbitrage.

Flows and timing
----------------
NSDL reporting date T covers FPI trades up to T−1. ``align_flows_to_trade_date`` shifts flows
to the previous trading date of the supplied calendar so that a regression of the FX move on
day t uses flows *traded* on day t (contemporaneous association) or earlier (lead-lag) — never
flows reported after the FX observation.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from usdinr_flows.calendars import TradingCalendar
from usdinr_flows.errors import InsufficientDataError


def futures_curve(
    cd_panel: pd.DataFrame, trade_date: date, symbol: str = "USDINR", min_volume: int = 1
) -> pd.DataFrame:
    """Traded futures for one date: expiry, days, settlement price, spot, annualised premium.

    Untraded contracts (weekly futures are often untraded) carry NSE theoretical settlement
    prices and are excluded; ``n_excluded_untraded`` records how many.
    """
    d = cd_panel[
        (cd_panel["symbol"] == symbol)
        & (cd_panel["instrument_type"] == "CDF")
        & (pd.to_datetime(cd_panel["trade_date"]).dt.date == trade_date)
    ].copy()
    if d.empty:
        return d
    d["expiry_date"] = pd.to_datetime(d["expiry_date"]).dt.date
    d["days"] = [(e - trade_date).days for e in d["expiry_date"]]
    n_all = len(d)
    d = d[(d["volume_contracts"] >= min_volume) & (d["days"] > 0)]
    spot = d["underlying_price"]
    d["premium_pct_pa"] = (d["settlement_price"] / spot - 1) * 365 / d["days"] * 100
    d["premium_paise"] = (d["settlement_price"] - spot) * 100
    d["n_excluded_untraded"] = n_all - len(d)
    return d.sort_values("days")[
        [
            "expiry_date",
            "days",
            "settlement_price",
            "underlying_price",
            "premium_pct_pa",
            "premium_paise",
            "volume_contracts",
            "oi_units",
            "n_excluded_untraded",
        ]
    ]


def cip_implied_usd_rate(forward: float, spot: float, days: float, inr_rate_pct: float) -> float:
    """r_USD (% , ACT/360) implied by CIP from F, S and an INR simple rate (% , ACT/365)."""
    return ((1 + inr_rate_pct / 100 * days / 365) * spot / forward - 1) * 360 / days * 100


def near_month_series(
    cd_panel: pd.DataFrame, symbol: str = "USDINR", min_days: int = 5
) -> pd.DataFrame:
    """Daily constant-ish tenor series: most-traded monthly future with ≥ ``min_days`` to expiry.

    Returns trade_date, expiry, days, settlement, spot, annualised premium.
    """
    d = cd_panel[
        (cd_panel["symbol"] == symbol)
        & (cd_panel["instrument_type"] == "CDF")
        & (cd_panel["volume_contracts"] >= 1)
    ].copy()
    if d.empty:
        return d
    d["trade_date"] = pd.to_datetime(d["trade_date"])
    d["expiry_date"] = pd.to_datetime(d["expiry_date"])
    d["days"] = (d["expiry_date"] - d["trade_date"]).dt.days
    d = d[d["days"] >= min_days]
    idx = d.groupby("trade_date")["volume_contracts"].idxmax()
    out = d.loc[
        idx,
        [
            "trade_date",
            "expiry_date",
            "days",
            "settlement_price",
            "underlying_price",
            "volume_contracts",
        ],
    ].sort_values("trade_date")
    out["premium_pct_pa"] = (
        (out["settlement_price"] / out["underlying_price"] - 1) * 365 / out["days"] * 100
    )
    return out.set_index("trade_date")


def align_flows_to_trade_date(flows: pd.Series, cal: TradingCalendar) -> pd.Series:
    """Re-index NSDL reporting-date flows to the trade date they describe (previous session)."""
    mapped = {}
    for d, v in flows.items():
        dd = pd.Timestamp(d).date()
        prev = cal.previous(dd)
        if prev is not None:
            mapped[pd.Timestamp(prev)] = v
    s = pd.Series(mapped, dtype=float).sort_index()
    s.name = flows.name
    return s


def flow_fx_regression(
    fx_change_pct: pd.Series,
    flows_usd_mn: pd.Series,
    lags: int = 0,
    hac_lags: int = 3,
    min_obs: int = 30,
) -> dict[str, float]:
    """OLS of daily USD/INR % change on FPI net flows (US$ bn) with Newey-West (HAC) errors.

    ``lags`` > 0 regresses today's FX change on flows ``lags`` sessions earlier (does past
    flow *precede* the FX move?). Reported as a statistical association; it does not
    identify causality (both respond to the same global risk news, and RBI intervention
    absorbs part of any flow pressure).
    """
    import statsmodels.api as sm

    x = flows_usd_mn.shift(lags) / 1000.0
    df = pd.concat([fx_change_pct.rename("y"), x.rename("x")], axis=1, sort=True).dropna()
    if len(df) < min_obs:
        raise InsufficientDataError(f"need {min_obs} overlapping days, have {len(df)}")
    model = sm.OLS(df["y"], sm.add_constant(df["x"])).fit(
        cov_type="HAC", cov_kwds={"maxlags": hac_lags}
    )
    return {
        "beta_pct_per_usd_bn": float(model.params["x"]),
        "t_stat_hac": float(model.tvalues["x"]),
        "p_value_hac": float(model.pvalues["x"]),
        "r_squared": float(model.rsquared),
        "n_obs": int(model.nobs),
        "lag": lags,
        "correlation": float(df["y"].corr(df["x"])),
    }


def cross_correlation(a: pd.Series, b: pd.Series, max_lag: int = 5) -> pd.DataFrame:
    """corr(a_t, b_{t−lag}) for lag in [−max_lag, max_lag]. Positive lag ⇒ b leads a."""
    rows = []
    for lag in range(-max_lag, max_lag + 1):
        df = pd.concat([a, b.shift(lag)], axis=1, sort=True).dropna()
        rows.append(
            {
                "lag": lag,
                "corr": float(df.iloc[:, 0].corr(df.iloc[:, 1])) if len(df) > 5 else np.nan,
                "n": len(df),
            }
        )
    return pd.DataFrame(rows)


def rolling_flow_sums(flows: pd.Series, windows: tuple[int, ...] = (5, 20)) -> pd.DataFrame:
    out = pd.DataFrame({"daily": flows})
    for w in windows:
        out[f"sum_{w}d"] = flows.rolling(w, min_periods=w).sum()
    out["cumulative"] = flows.cumsum()
    return out
