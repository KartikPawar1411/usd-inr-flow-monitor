"""DII parsing, reference rates, intervention import, flow offset and regimes (synthetic)."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from usdinr_flows.analytics import regimes as R
from usdinr_flows.calendars import TradingCalendar
from usdinr_flows.data import loaders, nsdl
from usdinr_flows.storage import SYNTHETIC_SOURCE

MARK = "<!-- SYNTHETIC TEST FIXTURE - NOT MARKET DATA -->"


def _row(cells: list[str]) -> str:
    return "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


def dii_page() -> bytes:
    hdr = _row(
        [
            "Type of DII",
            "Instrument Type",
            "Investment Route",
            "Gross Purchases (Rs. Crore)",
            "Gross Sales (Rs. Crore)",
            "Net Investment (Rs. Crore)",
            "Net Investment US ($) million",
        ]
    )
    rows = [
        ["Bank", "Equity", "Stock Exchange", "100", "40", "60", "7"],
        ["Primary market & others", "10", "0", "10", "1"],
        ["Corporate Debt", "Stock Exchange", "5", "15", "(10)", "(1)"],
        ["", "", "Bank-Total", "115", "55", "60", "7"],
        ["Total", "Equity", "Stock Exchange", "100", "40", "60", "7"],
        ["Grand-Total", "Stock Exchange", "115", "55", "60", "7"],
    ]
    body = "".join(_row(r) for r in rows)
    return (
        f"<html><body>{MARK}<p>Daily Trends in DII Investments on 27-Nov-2026</p>"
        f"<table>{hdr}{body}</table></body></html>"
    ).encode()


def test_dii_rowspans_totals_and_negatives() -> None:
    df = nsdl.parse_dii_daily(dii_page())
    k = df.set_index(["type_slug", "instr_slug", "route_slug"])
    assert k.loc[("BANK", "EQUITY", "PRIMARY_MARKET_OTHERS"), "net_inr_cr"] == 10
    assert k.loc[("BANK", "CORPORATE_DEBT", "STOCK_EXCHANGE"), "net_inr_cr"] == -10
    assert k.loc[("BANK", "ALL", "TOTAL"), "net_usd_mn"] == 7
    assert k.loc[("TOTAL", "ALL", "GRAND_TOTAL"), "net_inr_cr"] == 60
    assert (df["reporting_date"] == date(2026, 11, 27)).all()


def test_reference_rate_from_expiring_futures_and_nsdl_check() -> None:
    panel = pd.DataFrame(
        {
            "symbol": ["USDINR"] * 3,
            "instrument_type": ["CDF"] * 3,
            "trade_date": [date(2026, 3, 27), date(2026, 3, 27), date(2026, 3, 26)],
            "expiry_date": [date(2026, 3, 27), date(2026, 4, 28), date(2026, 3, 27)],
            "settlement_price": [85.1234, 85.5, 85.2],
            "instrument_name": ["A", "B", "A"],
        }
    )
    ref = R.reference_rates_from_futures(panel)
    assert ref["date"].tolist() == [date(2026, 3, 27)]
    assert ref["reference_rate"].iloc[0] == 85.1234
    cal = TradingCalendar.from_dates("t", [date(2026, 3, 27), date(2026, 3, 30)])
    conv = pd.Series([85.1234], index=pd.to_datetime(["2026-03-30"]))
    chk = R.check_against_nsdl(ref, conv, cal)
    assert chk["diff_paise"].iloc[0] == pytest.approx(0.0)


def test_intervention_import_with_bulletin_labels(store, settings, raw) -> None:
    from conftest import put_fixture

    table = pd.DataFrame(
        {
            "Month": ["2026-01", "2026-02"],
            "Purchase (+)": [5000, 1000],
            "Sale (-)": [2000, 4000],
            "Net (+/-)": [3000, -3000],
        }
    )
    meta = put_fixture(raw, store, b"synthetic", "rbi_fx_intervention", None, "x.csv")
    res = loaders.load_rbi_fx_intervention(store, settings, meta, table)
    assert res["inserted"] == 6
    w = store.wide(["RBI.FXI.NET_USD_MN"])
    assert w["RBI.FXI.NET_USD_MN"].tolist() == [3000, -3000]
    assert store.sources_present() == {SYNTHETIC_SOURCE}


def test_intervention_flags_inconsistent_net(store, settings, raw) -> None:
    from conftest import put_fixture

    table = pd.DataFrame(
        {
            "month": ["2026-01"],
            "purchase_usd_mn": [5000],
            "sale_usd_mn": [2000],
            "net_usd_mn": [1000],
        }
    )
    meta = put_fixture(raw, store, b"synthetic2", "rbi_fx_intervention", None, "y.csv")
    loaders.load_rbi_fx_intervention(store, settings, meta, table)
    v = store.validation_summary(["rbi_fx_intervention"])
    assert "net_inconsistent" in set(v["check_name"])


def test_flow_offset_requires_sample() -> None:
    idx = pd.bdate_range("2026-01-01", periods=10)
    out = R.flow_offset(pd.Series(-100.0, index=idx), pd.Series(80.0, index=idx))
    assert "status" in out and out["median_offset_ratio"] == pytest.approx(0.8)
    rng = np.random.default_rng(0)
    idx2 = pd.bdate_range("2026-01-01", periods=120)
    f = pd.Series(rng.normal(0, 300, 120), index=idx2)
    d = -0.6 * f + pd.Series(rng.normal(0, 50, 120), index=idx2)
    full = R.flow_offset(f, d)
    assert full["beta"] == pytest.approx(-0.6, abs=0.05)


def test_regimes_do_not_look_ahead() -> None:
    idx = pd.bdate_range("2025-01-01", periods=200)
    rng = np.random.default_rng(2)
    spot = pd.Series(85 * np.exp(np.cumsum(rng.normal(0, 0.003, 200))), index=idx)
    rv = pd.Series(rng.uniform(2, 8, 200), index=idx)
    prem = pd.Series(rng.uniform(1, 5, 200), index=idx)
    a = R.macro_regimes(spot, rv, prem)
    spot2 = spot.copy()
    spot2.iloc[150:] *= 1.2  # change only the future
    rv2 = rv.copy()
    rv2.iloc[150:] += 10
    b = R.macro_regimes(spot2, rv2, prem)
    cols = ["trend", "vol", "regime"]
    pd.testing.assert_frame_equal(a[cols].iloc[:150], b[cols].iloc[:150])
    assert a["regime"].iloc[:60].isna().all()  # no labels before the minimum history


def test_transition_rows_sum_to_one() -> None:
    reg = pd.DataFrame({"trend": ["a", "a", "b", "a", "b", "b"]})
    m = R.transition_matrix(reg)
    assert np.allclose(m.sum(axis=1), 1.0)
