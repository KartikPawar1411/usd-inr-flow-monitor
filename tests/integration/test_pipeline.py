"""End-to-end: synthetic fixture files -> loaders -> store -> FX pipeline (tmp_path only)."""

from __future__ import annotations

from datetime import date

import pytest
from conftest import put_fixture
from fixtures import make_fixtures as fx

from usdinr_flows import pipeline
from usdinr_flows.data import loaders
from usdinr_flows.errors import SyntheticDataError
from usdinr_flows.storage import SYNTHETIC_SOURCE, assert_real_market_store

pytestmark = pytest.mark.integration
DATES = [date(2026, 3, 2), date(2026, 3, 3)]


@pytest.fixture
def loaded(settings, store, raw):
    for d in DATES:
        m = put_fixture(raw, store, fx.cd_bhavcopy(d), "nse_cd_bhavcopy", d, "cd.zip", "zip")
        loaders.load_nse_derivatives(store, settings, m, raw.read(m.relative_path))
        m = put_fixture(raw, store, fx.nsdl_daily(d), "nsdl_fpi_daily", d, "nsdl.html", "html")
        loaders.load_nsdl_daily(store, settings, m, raw.read(m.relative_path))
        store.record_fetch(
            source=SYNTHETIC_SOURCE, dataset="nse_cd_bhavcopy", for_date=d, url=None, outcome="ok"
        )
    for ds, page in [
        ("ccil_tenor_yields", fx.ccil_tenor(DATES[1])),
        ("ccil_money_market", fx.ccil_money_market(DATES[1])),
        ("ccil_spot_usdinr", fx.ccil_spot(DATES[1])),
    ]:
        m = put_fixture(raw, store, page, ds, DATES[1], f"{ds}.html", "html")
        loaders.load_ccil_page(store, settings, m, raw.read(m.relative_path))
    return store


def test_every_row_is_tagged_synthetic(loaded) -> None:
    assert loaded.sources_present() == {SYNTHETIC_SOURCE}


def test_dashboard_guard_refuses_synthetic_store(loaded) -> None:
    with pytest.raises(SyntheticDataError):
        assert_real_market_store(loaded)


def test_fx_pipeline_builds_curve_and_flows(loaded, settings) -> None:
    out = pipeline.build(loaded, settings)
    curve = out["fwd_curve"]
    assert len(curve) == 3  # the untraded contract is excluded
    assert curve["premium_pct_pa"].sub(2.0).abs().max() < 1e-3  # fixture rounds F to 4 dp
    assert "equity_usd_mn" in out["fpi_daily"]
    assert "status" in out["association"].columns  # 2 obs: not estimated, reason recorded
    assert not out["cip"].empty
