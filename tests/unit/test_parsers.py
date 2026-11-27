"""Source parsers on synthetic files that reproduce each official layout."""

from __future__ import annotations

import io
import zipfile
from datetime import date

import pytest
from fixtures import make_fixtures as fx

from usdinr_flows.data import ccil, nsdl, nse
from usdinr_flows.errors import ParseError, SchemaChangedError

D1, D0 = date(2026, 3, 3), date(2026, 3, 2)


def test_udiff_schema_change_detected() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("x.csv", "TradDt,Foo\n2026-01-01,1\n")
    with pytest.raises(SchemaChangedError) as e:
        nse.parse_udiff_bhavcopy(buf.getvalue())
    assert "SttlmPric" in e.value.missing


def test_udiff_requires_single_csv() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("a.csv", "x")
        zf.writestr("b.csv", "y")
    with pytest.raises(ParseError):
        nse.parse_udiff_bhavcopy(buf.getvalue())


def test_ccil_tenor_yields_classification() -> None:
    df = ccil.parse_tenor_yields_page(fx.ccil_tenor(D1))
    t = df.set_index("instrument_class")
    assert t.loc["TBILL", "maturity_date"] > D1
    assert t.loc["GSEC", "coupon_pct"] == 7.0
    assert t.loc["GSEC", "maturity_date"] is None  # only the year is published
    assert t.loc["SDL", "issuer"] == "Syntheticstate"


def test_ccil_money_market_and_spot() -> None:
    mm = ccil.parse_money_market_page(fx.ccil_money_market(D1))
    assert set(mm["segment"]) == {"Call", "TREP"}
    sp = ccil.parse_spot_page(fx.ccil_spot(D1))
    assert sp["rate"].iloc[0] == 85.0


def test_ccil_missing_table_is_schema_change() -> None:
    with pytest.raises(SchemaChangedError):
        ccil.parse_spot_page(b"<html><body><table><tr><th>Other</th></tr></table></body></html>")


def test_nsdl_rowspan_layout_and_negatives() -> None:
    df = nsdl.parse_daily_trends(fx.nsdl_daily(D1))
    r = df.set_index(["category_slug", "route_slug"])
    assert r.loc[("EQUITY", "SUBTOTAL"), "net_inr_cr"] == 700.0
    assert r.loc[("DEBT_GENERAL", "EXCHANGE"), "net_inr_cr"] == -100.0
    assert r.loc[("TOTAL", "TOTAL"), "net_usd_mn"] == pytest.approx(70.59)
    assert (df["usd_inr_conversion"] == 85.0).all()
