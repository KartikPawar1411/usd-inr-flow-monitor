from __future__ import annotations

import math
from datetime import date, datetime

import numpy as np
import pandas as pd
import pytest

from usdinr_flows.analytics import fx as FX
from usdinr_flows.analytics.timeseries import parkinson_vol, rolling_vol, trading_days_per_year
from usdinr_flows.calendars import IST, TradingCalendar, option_time_to_expiry, year_fraction_act365
from usdinr_flows.errors import InsufficientDataError
from usdinr_flows.validation import check_duplicates, check_outlier_changes, check_range

CAL = TradingCalendar.from_dates(
    "t", [date(2026, 3, d) for d in (2, 3, 5, 6, 9)], [date(2026, 3, 4)]
)


# ----------------------------------------------------------------------------- calendar
def test_calendar_navigation() -> None:
    assert CAL.previous(date(2026, 3, 5)) == date(2026, 3, 3)  # skips the 4th (holiday)
    assert CAL.next(date(2026, 3, 6)) == date(2026, 3, 9)  # skips the weekend
    assert date(2026, 3, 4) not in CAL
    assert CAL.trading_days_between(date(2026, 3, 2), date(2026, 3, 9)) == 4


def test_calendar_gaps_and_unexpected() -> None:
    assert CAL.missing_from([date(2026, 3, 2), date(2026, 3, 6)]) == [
        date(2026, 3, 3),
        date(2026, 3, 5),
    ]
    assert CAL.unexpected_in([date(2026, 3, 4)]) == [date(2026, 3, 4)]


def test_time_to_expiry_act365() -> None:
    assert option_time_to_expiry(date(2026, 3, 2), date(2026, 3, 9)) == pytest.approx(7 / 365)


def test_year_fraction_rejects_naive() -> None:
    with pytest.raises(ValueError):
        year_fraction_act365(datetime(2026, 1, 1), datetime(2026, 2, 1, tzinfo=IST))


# ----------------------------------------------------------------------------- validation
def test_duplicates_exact_vs_conflicting() -> None:
    df = pd.DataFrame({"k": [1, 1, 2, 2], "v": [5, 5, 6, 7]})
    issues = {i.check: i for i in check_duplicates(df, ["k"])}
    assert issues["duplicates_exact"].severity == "info"
    assert issues["duplicates_conflicting"].severity == "error"


def test_outliers_flagged_not_removed() -> None:
    s = pd.Series(np.r_[np.linspace(100, 101, 60), 140, np.linspace(140, 141, 10)])
    issues = check_outlier_changes(s, 6.0, "x")
    assert issues and issues[0].n_affected >= 1
    assert len(s) == 71


def test_range_check() -> None:
    assert check_range(pd.DataFrame({"y": [5.0, 25.0]}), "y", -1, 20)[0].n_affected == 1


# ----------------------------------------------------------------------------- rates
# ----------------------------------------------------------------------------- time series
def test_annualisation_uses_observed_days() -> None:
    idx = pd.bdate_range("2025-01-01", "2025-12-31")
    assert trading_days_per_year(idx) == pytest.approx(261, abs=2)


def test_rolling_and_parkinson_vol_on_constant_series() -> None:
    idx = pd.bdate_range("2025-01-01", periods=60)
    r = pd.Series(0.0, index=idx)
    assert rolling_vol(r, 21, 252).dropna().eq(0).all()
    h, low = pd.Series(101.0, index=idx), pd.Series(99.0, index=idx)
    pv = parkinson_vol(h, low, 21, 252).dropna()
    assert pv.iloc[-1] == pytest.approx(
        math.sqrt(math.log(101 / 99) ** 2 / (4 * math.log(2)) * 252) * 100
    )


# ----------------------------------------------------------------------------- fx
def test_futures_curve_premium_and_untraded_excluded() -> None:
    td = date(2026, 3, 2)
    panel = pd.DataFrame(
        {
            "trade_date": [td] * 2,
            "symbol": ["USDINR"] * 2,
            "instrument_type": ["CDF"] * 2,
            "expiry_date": [date(2026, 4, 1), date(2026, 3, 6)],
            "settlement_price": [85.0 * (1 + 0.02 * 30 / 365), 85.5],
            "underlying_price": [85.0] * 2,
            "volume_contracts": [100, 0],
            "oi_units": [1, 1],
        }
    )
    c = FX.futures_curve(panel, td)
    assert len(c) == 1 and int(c["n_excluded_untraded"].iloc[0]) == 1
    assert c["premium_pct_pa"].iloc[0] == pytest.approx(2.0)


def test_cip_round_trip() -> None:
    S, d, ri, ru = 85.0, 90, 6.0, 4.0
    F = S * (1 + ri / 100 * d / 365) / (1 + ru / 100 * d / 360)
    assert FX.cip_implied_usd_rate(F, S, d, ri) == pytest.approx(ru)


def test_flow_alignment_uses_previous_session() -> None:
    flows = pd.Series([10.0, 20.0], index=pd.to_datetime(["2026-03-05", "2026-03-06"]))
    out = FX.align_flows_to_trade_date(flows, CAL)
    assert list(out.index.date) == [date(2026, 3, 3), date(2026, 3, 5)]  # 5th → 3rd (4th holiday)


def test_regression_requires_sample() -> None:
    idx = pd.bdate_range("2026-01-01", periods=10)
    with pytest.raises(InsufficientDataError):
        FX.flow_fx_regression(pd.Series(0.1, index=idx), pd.Series(100.0, index=idx))


def test_regression_recovers_beta() -> None:
    rng = np.random.default_rng(3)
    idx = pd.bdate_range("2025-01-01", periods=300)
    x = pd.Series(rng.normal(0, 500, 300), index=idx)
    y = -0.05 * x / 1000 + pd.Series(rng.normal(0, 0.01, 300), index=idx)
    out = FX.flow_fx_regression(y, x)
    assert out["beta_pct_per_usd_bn"] == pytest.approx(-0.05, abs=0.005)
    assert out["n_obs"] == 300
