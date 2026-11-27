"""Reference rates, institutional flow offset and macro regimes for USD/INR.

Reference rate from exchange data
---------------------------------
NSE USDINR futures settle at expiry against the reference rate (FBIL, formerly RBI) of the
expiry day, so the settlement price of a contract *on its own expiry date* is that day's
reference rate. ``reference_rates_from_futures`` extracts it for every expiry in the data and
``check_against_nsdl`` compares it with the USD conversion rate NSDL publishes on the next
reporting date (NSDL converts using the previous day's reference rate) — an independent check.

Institutional flow offset
-------------------------
Do domestic institutions absorb foreign selling? On trade dates with both series:

    offset ratio (FPI outflow days) = −DII_t / FPI_t      (1 = fully offset)
    DII_t = α + β · FPI_t + ε_t,  HAC (Newey-West) errors;  β = −1 ⇔ one-for-one offset

Association only: DIIs (mutual funds on SIP inflows, insurers) have their own flow drivers.

Macro regimes (no look-ahead)
-----------------------------
Each day is labelled on three axes using thresholds estimated from data **before** that day
(expanding window, minimum history ``min_history``): rupee trend (20-session USD/INR log
change: INR weakening / range / strengthening, by expanding terciles), FX volatility (21-day
realised vol: low / normal / high terciles) and carry (annualised near-month forward premium:
low / mid / high terciles). The next-5-session USD/INR change by regime is reported *ex post*
(it uses future data by construction and is never a signal).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from usdinr_flows.calendars import TradingCalendar
from usdinr_flows.errors import InsufficientDataError


# ----------------------------------------------------------------------------- reference rate
def reference_rates_from_futures(cd_panel: pd.DataFrame, symbol: str = "USDINR") -> pd.DataFrame:
    d = cd_panel[(cd_panel["symbol"] == symbol) & (cd_panel["instrument_type"] == "CDF")].copy()
    if d.empty:
        return pd.DataFrame()
    d["trade_date"] = pd.to_datetime(d["trade_date"]).dt.date
    d["expiry_date"] = pd.to_datetime(d["expiry_date"]).dt.date
    e = d[d["trade_date"] == d["expiry_date"]]
    out = e.groupby("trade_date").agg(
        reference_rate=("settlement_price", "first"),
        contract=("instrument_name", "first"),
        n_contracts=("settlement_price", "size"),
        n_distinct=("settlement_price", "nunique"),
    )
    return out.reset_index().rename(columns={"trade_date": "date"})


def check_against_nsdl(
    ref: pd.DataFrame, nsdl_conv: pd.Series, cal: TradingCalendar
) -> pd.DataFrame:
    """Join each reference rate with NSDL's conversion rate of the next trading session."""
    if ref.empty or nsdl_conv.empty:
        return pd.DataFrame()
    conv = {pd.Timestamp(k).date(): float(v) for k, v in nsdl_conv.dropna().items()}
    rows = []
    for r in ref.itertuples(index=False):
        nxt = cal.next(r.date)
        if nxt is not None and nxt in conv:
            rows.append(
                {
                    "date": r.date,
                    "reference_rate": r.reference_rate,
                    "nsdl_date": nxt,
                    "nsdl_conversion": conv[nxt],
                    "diff_paise": (conv[nxt] - r.reference_rate) * 100,
                }
            )
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------- flow offset
def flow_offset(
    fpi_usd_mn: pd.Series, dii_usd_mn: pd.Series, min_obs: int = 30
) -> dict[str, object]:
    df = pd.concat([fpi_usd_mn.rename("fpi"), dii_usd_mn.rename("dii")], axis=1, sort=True).dropna()
    out: dict[str, object] = {"n_obs": len(df), "joined": df}
    if df.empty:
        out["status"] = "no overlapping FPI and DII observations"
        return out
    outflow = df[df["fpi"] < 0]
    out["fpi_outflow_days"] = len(outflow)
    if len(outflow):
        out["median_offset_ratio"] = float((-outflow["dii"] / outflow["fpi"]).median())
    out["correlation"] = float(df["fpi"].corr(df["dii"])) if len(df) > 3 else float("nan")
    if len(df) < min_obs:
        out["status"] = f"regression needs {min_obs} overlapping days, have {len(df)}"
        return out
    import statsmodels.api as sm

    m = sm.OLS(df["dii"], sm.add_constant(df["fpi"])).fit(cov_type="HAC", cov_kwds={"maxlags": 3})
    out.update(
        {
            "beta": float(m.params["fpi"]),
            "t_stat_hac": float(m.tvalues["fpi"]),
            "r_squared": float(m.rsquared),
        }
    )
    return out


# ----------------------------------------------------------------------------- regimes
def _expanding_tercile(x: pd.Series, min_history: int, labels: tuple[str, str, str]) -> pd.Series:
    """Label each value against terciles of the values strictly before it."""
    lo = x.expanding(min_periods=min_history).quantile(1 / 3).shift(1)
    hi = x.expanding(min_periods=min_history).quantile(2 / 3).shift(1)
    lab = pd.Series(pd.NA, index=x.index, dtype="object")
    lab[(x <= lo)] = labels[0]
    lab[(x > lo) & (x < hi)] = labels[1]
    lab[(x >= hi)] = labels[2]
    lab[lo.isna() | x.isna()] = pd.NA
    return lab


def macro_regimes(
    spot: pd.Series, rv21_pct: pd.Series, premium_pct: pd.Series, min_history: int = 60
) -> pd.DataFrame:
    s = spot.dropna().sort_index()
    if len(s) < min_history + 20:
        raise InsufficientDataError(f"regimes need {min_history + 20} sessions, have {len(s)}")
    df = pd.DataFrame({"spot": s})
    df["trend_20d_pct"] = np.log(df["spot"] / df["spot"].shift(20)) * 100
    df["rv21_pct"] = rv21_pct.reindex(df.index)
    df["premium_pct"] = premium_pct.reindex(df.index)
    df["trend"] = _expanding_tercile(
        df["trend_20d_pct"], min_history, ("INR strengthening", "range", "INR weakening")
    )
    df["vol"] = _expanding_tercile(
        df["rv21_pct"], min_history, ("low vol", "normal vol", "high vol")
    )
    df["carry"] = _expanding_tercile(
        df["premium_pct"], min_history, ("low carry", "mid carry", "high carry")
    )
    both = df["trend"].notna() & df["vol"].notna()
    df["regime"] = pd.Series(pd.NA, index=df.index, dtype="object")
    df.loc[both, "regime"] = (
        df.loc[both, "trend"].astype(str) + " · " + df.loc[both, "vol"].astype(str)
    )
    # ex-post evaluation only: next 5 sessions' USD/INR change
    df["fwd_5d_change_pct"] = np.log(df["spot"].shift(-5) / df["spot"]) * 100
    return df


def regime_summary(reg: pd.DataFrame) -> pd.DataFrame:
    r = reg.dropna(subset=["regime"])
    if r.empty:
        return pd.DataFrame()
    g = r.groupby("regime")
    out = g.agg(
        sessions=("spot", "size"),
        avg_rv21_pct=("rv21_pct", "mean"),
        avg_premium_pct=("premium_pct", "mean"),
        next5d_mean_pct=("fwd_5d_change_pct", "mean"),
        next5d_n=("fwd_5d_change_pct", "count"),
    )
    return out.reset_index().sort_values("sessions", ascending=False)


def transition_matrix(reg: pd.DataFrame, col: str = "trend") -> pd.DataFrame:
    x = reg[col].dropna()
    if len(x) < 2:
        return pd.DataFrame()
    pairs = pd.DataFrame({"from": x.iloc[:-1].to_numpy(), "to": x.iloc[1:].to_numpy()})
    m = pd.crosstab(pairs["from"], pairs["to"], normalize="index")
    return m.round(3)
