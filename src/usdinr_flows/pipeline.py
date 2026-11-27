"""FX-flow pipeline: USD/INR spot & forwards (NSE currency derivatives), FPI flows (NSDL).

Outputs (``data/processed/derived/usdinr_flows``):

* ``spot``           daily USD/INR from NSE (underlying), CCIL interbank, NSDL conversion
* ``fwd_curve``      latest traded USDINR futures curve with annualised premium
* ``fwd_history``    near-month (most traded, ≥ 5 days) premium history
* ``cip``            CIP-implied USD rates on the latest date for INR rates in the store
* ``fpi_daily``      FPI net flows by category, by reporting date and by trade date
* ``fpi_monthly``    NSDL calendar-year monthly table (2026)
* ``association``    flow → FX regressions (HAC), or the reason they were not estimated
* ``xcorr``          cross-correlation of daily FX change and equity flows
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from usdinr_flows.analytics import fx as FX
from usdinr_flows.analytics import regimes as R
from usdinr_flows.analytics.timeseries import log_returns, rolling_vol, trading_days_per_year
from usdinr_flows.calendars import TradingCalendar
from usdinr_flows.config import Settings
from usdinr_flows.data.ingest import trading_calendar
from usdinr_flows.errors import InsufficientDataError
from usdinr_flows.logging import get_logger
from usdinr_flows.storage import MarketStore
from usdinr_flows.storage import derived as D

log = get_logger("usdinr_flows.pipeline")
PROJECT = "usdinr_flows"

SPOT_IDS = {
    "NSE.CD.USDINR.UNDERLYING": "nse_underlying",
    "CCIL.FX.USDINR.RATE": "ccil_spot",
    "NSDL.FPI.USDINR_CONVERSION": "nsdl_conversion",
}
FLOW_IDS = {
    "NSDL.FPI.EQUITY.SUBTOTAL.NET_USD": "equity_usd_mn",
    "NSDL.FPI.DEBT_GENERAL.SUBTOTAL.NET_USD": "debt_general_usd_mn",
    "NSDL.FPI.DEBT_VRR.SUBTOTAL.NET_USD": "debt_vrr_usd_mn",
    "NSDL.FPI.DEBT_FAR.SUBTOTAL.NET_USD": "debt_far_usd_mn",
    "NSDL.FPI.HYBRID.SUBTOTAL.NET_USD": "hybrid_usd_mn",
    "NSDL.FPI.TOTAL.TOTAL.NET_USD": "total_usd_mn",
    "NSDL.FPI.EQUITY.SUBTOTAL.NET_INR": "equity_inr_cr",
    "NSDL.FPI.TOTAL.TOTAL.NET_INR": "total_inr_cr",
    "NSDL.FPI.EQUITY.EXCHANGE.NET_USD": "equity_exchange_usd_mn",
    "NSDL.FPI.EQUITY.PRIMARY.NET_USD": "equity_primary_usd_mn",
}
INR_RATE_IDS = {
    "CCIL.YTM.TBILL.91D": 91,
    "CCIL.YTM.TBILL.182D": 182,
    "CCIL.YTM.TBILL.364D": 364,
    "CCIL.MM.TREP.WAVG": 1,
}


def build(store: MarketStore, settings: Settings) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    spot = store.wide(list(SPOT_IDS)).rename(columns=SPOT_IDS)
    if not spot.empty and "nse_underlying" in spot:
        s = spot["nse_underlying"].dropna()
        ann = trading_days_per_year(pd.DatetimeIndex(s.index))
        r = log_returns(s)
        spot["ret_pct"] = (r * 100).reindex(spot.index)
        spot["rv21_pct"] = rolling_vol(r, 21, ann).reindex(spot.index)
        spot["rv63_pct"] = rolling_vol(r, 63, ann).reindex(spot.index)
    out["spot"] = spot

    cd_dates = store.panel_dates("nse_cd")
    if cd_dates:
        panel = store.read_panel("nse_cd", where="symbol = 'USDINR' AND instrument_type = 'CDF'")
        last = cd_dates[-1]
        curve = FX.futures_curve(panel, last)
        curve["trade_date"] = last
        out["fwd_curve"] = curve
        out["fwd_history"] = FX.near_month_series(panel)
        rates = store.observations(list(INR_RATE_IDS))
        rows = []
        if not rates.empty and not curve.empty:
            latest = rates.sort_values("observation_date").groupby("series_id").tail(1)
            for rr in latest.itertuples(index=False):
                tenor = INR_RATE_IDS[rr.series_id]
                c = curve.iloc[(curve["days"] - tenor).abs().argsort()[:1]]
                if c.empty:
                    continue
                c0 = c.iloc[0]
                rows.append(
                    {
                        "inr_rate_series": rr.series_id,
                        "inr_rate_date": pd.Timestamp(rr.observation_date).date(),
                        "inr_rate_pct": rr.value,
                        "inr_rate_tenor_days": tenor,
                        "future_expiry": c0["expiry_date"],
                        "future_days": c0["days"],
                        "premium_pct_pa": c0["premium_pct_pa"],
                        "cip_implied_usd_rate_pct": FX.cip_implied_usd_rate(
                            c0["settlement_price"], c0["underlying_price"], c0["days"], rr.value
                        ),
                        "fx_date": last,
                    }
                )
        out["cip"] = pd.DataFrame(rows)

    flows = store.wide(list(FLOW_IDS)).rename(columns=FLOW_IDS)
    out["fpi_daily"] = flows
    monthly_ids = [
        s for s in store.series_catalog()["series_id"] if s.startswith("NSDL.FPI.MONTHLY.")
    ]
    monthly = store.wide(monthly_ids)
    monthly.columns = [c.split(".")[3].lower() for c in monthly.columns]
    out["fpi_monthly"] = monthly

    cal = trading_calendar(store, "nse_cd_bhavcopy")
    assoc_rows: list[dict[str, Any]] = []
    xc = pd.DataFrame()
    if not flows.empty and "equity_usd_mn" in flows and "ret_pct" in spot:
        eq_trade = FX.align_flows_to_trade_date(flows["equity_usd_mn"].dropna(), cal)
        fx_ret = spot["ret_pct"].dropna()
        out["flows_by_trade_date"] = pd.DataFrame({"equity_usd_mn": eq_trade})
        for lag in (0, 1):
            try:
                assoc_rows.append(FX.flow_fx_regression(fx_ret, eq_trade, lags=lag))
            except InsufficientDataError as exc:
                overlap = len(pd.concat([fx_ret, eq_trade.shift(lag)], axis=1, sort=True).dropna())
                assoc_rows.append(
                    {
                        "lag": lag,
                        "status": str(exc),
                        "n_obs": overlap,
                        "correlation": float(
                            pd.concat([fx_ret, eq_trade.shift(lag)], axis=1, sort=True)
                            .dropna()
                            .corr()
                            .iloc[0, 1]
                        )
                        if overlap > 3
                        else np.nan,
                    }
                )
        xc = FX.cross_correlation(fx_ret, eq_trade, max_lag=3)
    out["association"] = pd.DataFrame(assoc_rows)
    out["xcorr"] = xc
    out.update(extended_outputs(store, out, cal))
    for name, df in out.items():
        D.save(settings, PROJECT, name, df)
    log.info("built", **{k: len(v) for k, v in out.items()})
    return out


DII_EQUITY_ID = "NSDL.DII.TOTAL.EQUITY.EQUITY_TOTAL.NET_USD"
DII_TYPES = {
    "BANK": "Banks",
    "INSURANCE": "Insurance",
    "MFS": "Mutual funds",
    "AIFS": "AIFs",
    "OTHERS": "Others",
}


def extended_outputs(
    store: MarketStore, out: dict[str, pd.DataFrame], cal: TradingCalendar
) -> dict[str, pd.DataFrame]:
    """Reference rates, DII flows / offset, RBI intervention and macro regimes."""
    res: dict[str, pd.DataFrame] = {}
    # ---- reference rates from expiring futures, checked against NSDL conversion
    panel = store.read_panel("nse_cd", where="symbol = 'USDINR' AND instrument_type = 'CDF'")
    if not panel.empty:
        ref = R.reference_rates_from_futures(panel)
        res["reference_rates"] = ref
        conv = out["spot"].get("nsdl_conversion")
        if conv is not None:
            res["reference_check"] = R.check_against_nsdl(ref, conv, cal)
    # ---- DII flows and FPI offset (both re-dated to the trade date they describe)
    dii_ids = [DII_EQUITY_ID] + [f"NSDL.DII.{t}.ALL.TOTAL.NET_USD" for t in DII_TYPES]
    dii = store.wide(dii_ids)
    if not dii.empty:
        dii = dii.rename(
            columns={
                DII_EQUITY_ID: "dii_equity_usd_mn",
                **{
                    f"NSDL.DII.{t}.ALL.TOTAL.NET_USD": f"{n} (all instruments)"
                    for t, n in DII_TYPES.items()
                },
            }
        )
        res["dii_daily"] = dii
        flows = out.get("fpi_daily", pd.DataFrame())
        if "dii_equity_usd_mn" in dii and "equity_usd_mn" in flows:
            fpi_t = FX.align_flows_to_trade_date(flows["equity_usd_mn"].dropna(), cal)
            dii_t = FX.align_flows_to_trade_date(dii["dii_equity_usd_mn"].dropna(), cal)
            off = R.flow_offset(fpi_t, dii_t)
            res["flow_offset_joined"] = off.pop("joined")
            res["flow_offset"] = pd.DataFrame([off])
    # ---- RBI intervention (manual import only)
    fxi = store.wide(
        [
            "RBI.FXI.NET_USD_MN",
            "RBI.FXI.PURCHASE_USD_MN",
            "RBI.FXI.SALE_USD_MN",
            "RBI.FXI.NET_FORWARD_OUTSTANDING_USD_MN",
        ]
    )
    if not fxi.empty:
        res["rbi_intervention"] = fxi.rename(columns=lambda c: c.split(".")[-1].lower())
    # ---- macro regimes
    spot = out.get("spot", pd.DataFrame())
    fh = out.get("fwd_history", pd.DataFrame())
    if "nse_underlying" in spot and not fh.empty:
        try:
            reg = R.macro_regimes(
                spot["nse_underlying"], spot["rv21_pct"], fh["premium_pct_pa"].reindex(spot.index)
            )
            res["regimes"] = reg
            res["regime_summary"] = R.regime_summary(reg)
            res["regime_transitions"] = R.transition_matrix(reg).reset_index()
        except InsufficientDataError as exc:
            res["regime_status"] = pd.DataFrame({"status": [str(exc)]})
    return res
