"""Turn parsed source tables into canonical observations / panel partitions.

Each ``load_*`` function takes the raw bytes plus their :class:`RawFileMeta`, parses,
validates, and writes to the :class:`MarketStore`. They are shared by the downloader, the
manual importer and ``reprocess`` (re-parsing stored raw files), so every path produces the
same rows from the same bytes.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

from usdinr_flows.calendars import IST, now_ist
from usdinr_flows.config import Settings
from usdinr_flows.data import ccil, nsdl, nse
from usdinr_flows.errors import ValidationFailedError
from usdinr_flows.logging import get_logger
from usdinr_flows.storage import (
    OBSERVATION_COLUMNS,
    SYNTHETIC_SOURCE,
    MarketStore,
    RawFileMeta,
    SeriesDef,
    Status,
    Unit,
)
from usdinr_flows.validation import (
    Issue,
    ValidationReport,
    validate_derivatives_panel,
    validate_index_close,
    validate_yields,
)

log = get_logger(__name__)

METHODOLOGY_VERSION = "1"


def source_label(meta: RawFileMeta, default: str) -> str:
    """Source label stamped on rows. Synthetic fixtures keep their marker end to end, so they
    can never be mistaken for (or mixed silently with) real market data."""
    return SYNTHETIC_SOURCE if meta.source == SYNTHETIC_SOURCE else default


def _slug(text: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", text.upper()).strip("_")


def _obs_frame(records: list[dict[str, Any]], meta: RawFileMeta, source: str,
               published_at: datetime | None) -> pd.DataFrame:
    if not records:
        return pd.DataFrame(columns=list(OBSERVATION_COLUMNS))
    df = pd.DataFrame(records)
    df["source"] = source
    df["source_file"] = meta.file_id
    df["published_at"] = published_at
    df["retrieved_at"] = meta.retrieved_at
    if "status" not in df.columns:
        df["status"] = Status.CONFIRMED.value
    df["status"] = df["status"].fillna(Status.CONFIRMED.value)
    df["methodology_version"] = METHODOLOGY_VERSION
    if "attributes" not in df.columns:
        df["attributes"] = [{} for _ in range(len(df))]
    if "currency" not in df.columns:
        df["currency"] = None
    df = df[np.isfinite(pd.to_numeric(df["value"], errors="coerce"))]
    return df[list(OBSERVATION_COLUMNS)]


def _finish(store: MarketStore, dataset: str, meta: RawFileMeta, report: ValidationReport,
            frame: pd.DataFrame | None, series: list[SeriesDef]) -> dict[str, Any]:
    store.record_validation(dataset, [i.as_dict() for i in report.issues], meta.file_id)
    if report.blocking:
        store.set_parse_status(meta.file_id, "rejected", report.summary())
        raise ValidationFailedError(report.summary())
    result: dict[str, Any] = {"dataset": dataset, "file": meta.relative_path}
    if series:
        store.register_series(series)
    if frame is not None:
        res = store.upsert_observations(frame)
        result.update(inserted=res.inserted, revised=res.revised, unchanged=res.unchanged)
    store.set_parse_status(meta.file_id, "parsed", report.summary())
    return result


# =============================================================================== NSE
def load_nse_derivatives(store: MarketStore, settings: Settings, meta: RawFileMeta,
                         data: bytes) -> dict[str, Any]:
    """UDiFF F&O or CD bhavcopy → panel partition (+ USDINR underlying observation for CD)."""
    raw = nse.parse_udiff_bhavcopy(data, meta.original_name)
    if meta.dataset == "nse_fo_bhavcopy":
        panel = nse.normalize_derivatives(raw, {"IDO", "IDF"})
        panel_name = "nse_fo_index"
    else:
        panel = nse.normalize_derivatives(raw)
        panel_name = "nse_cd"
    trade_date = meta.for_date or panel["trade_date"].iloc[0]
    report = validate_derivatives_panel(panel, trade_date)
    panel = panel.drop_duplicates(
        ["symbol", "instrument_type", "expiry_date", "strike", "option_type"], keep="last")
    panel["source"] = source_label(meta, "NSE")
    panel["source_file"] = meta.file_id
    panel["retrieved_at"] = meta.retrieved_at
    panel["published_at"] = nse.parse_last_modified(meta.last_modified)
    store.record_validation(meta.dataset, [i.as_dict() for i in report.issues], meta.file_id)
    if report.blocking:
        store.set_parse_status(meta.file_id, "rejected", report.summary())
        raise ValidationFailedError(report.summary())
    written = store.write_panel(panel_name, trade_date, panel, meta.file_id)
    result: dict[str, Any] = {"dataset": meta.dataset, "rows": len(panel), "written": written}
    if panel_name == "nse_cd":
        fx = panel[(panel["symbol"] == "USDINR") & (panel["instrument_type"] == "CDF")]
        und = fx["underlying_price"].dropna().unique()
        if len(und) == 1:
            frame = _obs_frame([{
                "series_id": "NSE.CD.USDINR.UNDERLYING", "observation_date": trade_date,
                "value": float(und[0]), "unit": Unit.INR_PER_USD.value, "currency": "INR",
                "attributes": {"field": "UndrlygPric of USDINR futures"},
            }], meta, source_label(meta, "NSE"), nse.parse_last_modified(meta.last_modified))
            store.register_series([SeriesDef(
                series_id="NSE.CD.USDINR.UNDERLYING",
                description="USD/INR underlying price reported in NSE currency-derivatives "
                            "bhavcopy (exchange-reported spot reference)",
                unit=Unit.INR_PER_USD, currency="INR", source="NSE", dataset="nse_cd_bhavcopy",
                category="fx_spot")])
            r = store.upsert_observations(frame)
            result["usdinr_obs"] = str(r)
    store.set_parse_status(meta.file_id, "parsed", report.summary())
    return result


# =============================================================================== CCIL
def _ccil_frame_zcyc(df: pd.DataFrame) -> tuple[list[dict[str, Any]], list[SeriesDef]]:
    recs, series = [], []
    for col, unit in [("beta0", Unit.PCT), ("beta1", Unit.PCT), ("beta2", Unit.PCT),
                      ("beta3", Unit.PCT), ("tau1", Unit.YEARS), ("tau2", Unit.YEARS)]:
        sid = f"CCIL.ZCYC.{col.upper()}"
        series.append(SeriesDef(series_id=sid,
                                description=f"CCIL NSS zero-coupon curve parameter {col}",
                                unit=unit, source="CCIL", dataset="ccil_zcyc",
                                category="curve_parameter"))
        for r in df.itertuples(index=False):
            recs.append({"series_id": sid, "observation_date": r.date, "value": getattr(r, col),
                         "unit": unit.value})
    return recs, series


def _ccil_frame_tenor(df: pd.DataFrame) -> tuple[list[dict[str, Any]], list[SeriesDef]]:
    recs, series = [], []
    for r in df.itertuples(index=False):
        sid = f"CCIL.YTM.{r.instrument_class}.{_slug(r.tenor_bucket)}"
        mat = r.maturity_date.isoformat() if isinstance(r.maturity_date, date) else None
        recs.append({"series_id": sid, "observation_date": r.date, "value": r.ytm_pct,
                     "unit": Unit.PCT.value, "currency": "INR",
                     "attributes": {"security": r.security, "tenor_bucket": r.tenor_bucket,
                                    "coupon_pct": r.coupon_pct, "maturity_date": mat,
                                    "maturity_year": r.maturity_year, "issuer": r.issuer}})
        series.append(SeriesDef(
            series_id=sid, description=f"CCIL tenor-wise indicative YTM — {r.instrument_class} "
                                       f"{r.tenor_bucket} (security changes as benchmarks roll)",
            unit=Unit.PCT, currency="INR", source="CCIL", dataset="ccil_tenor_yields",
            category=f"yield_{r.instrument_class.lower()}"))
    return recs, series


def _ccil_frame_mm(df: pd.DataFrame) -> tuple[list[dict[str, Any]], list[SeriesDef]]:
    recs, series = [], []
    fields = [("wavg_pct", "WAVG", Unit.PCT), ("open_pct", "OPEN", Unit.PCT),
              ("high_pct", "HIGH", Unit.PCT), ("low_pct", "LOW", Unit.PCT),
              ("last_pct", "LAST", Unit.PCT), ("volume_inr_cr", "VOLUME", Unit.INR_CR)]
    for seg in df["segment"].unique():
        for col, fname, unit in fields:
            sid = f"CCIL.MM.{_slug(seg)}.{fname}"
            series.append(SeriesDef(series_id=sid,
                                    description=f"CCIL money market {seg} — {fname}",
                                    unit=unit, currency="INR", source="CCIL",
                                    dataset="ccil_money_market", category="money_market"))
    for r in df.itertuples(index=False):
        for col, fname, unit in fields:
            recs.append({"series_id": f"CCIL.MM.{_slug(r.segment)}.{fname}",
                         "observation_date": r.date, "value": getattr(r, col),
                         "unit": unit.value, "currency": "INR"})
    return recs, series


def _ccil_frame_spot(df: pd.DataFrame) -> tuple[list[dict[str, Any]], list[SeriesDef]]:
    recs, series = [], []
    fields = [("rate", "RATE", Unit.INR_PER_USD), ("high", "HIGH", Unit.INR_PER_USD),
              ("low", "LOW", Unit.INR_PER_USD), ("volatility", "VOLATILITY", Unit.UNSPECIFIED)]
    for col, fname, unit in fields:
        series.append(SeriesDef(series_id=f"CCIL.FX.USDINR.{fname}",
                                description=f"CCIL interbank USD/INR spot — {fname}"
                                + (" (unit not stated by CCIL)" if unit == Unit.UNSPECIFIED
                                   else ""),
                                unit=unit, currency="INR", source="CCIL",
                                dataset="ccil_spot_usdinr", category="fx_spot"))
        for r in df.itertuples(index=False):
            recs.append({"series_id": f"CCIL.FX.USDINR.{fname}", "observation_date": r.date,
                         "value": getattr(r, col), "unit": unit.value, "currency": "INR"})
    return recs, series


CCIL_PAGE_PARSERS: dict[str, Callable[[bytes], pd.DataFrame]] = {
    "ccil_zcyc": ccil.parse_zcyc_page,
    "ccil_tenor_yields": ccil.parse_tenor_yields_page,
    "ccil_money_market": ccil.parse_money_market_page,
    "ccil_spot_usdinr": ccil.parse_spot_page,
}
CCIL_TABLE_NORMALIZERS: dict[str, Callable[[pd.DataFrame], pd.DataFrame]] = {
    "ccil_zcyc": ccil.normalize_zcyc,
    "ccil_tenor_yields": ccil.normalize_tenor_yields,
    "ccil_money_market": ccil.normalize_money_market,
    "ccil_spot_usdinr": ccil.normalize_spot,
}
_CCIL_BUILDERS = {
    "ccil_zcyc": _ccil_frame_zcyc,
    "ccil_tenor_yields": _ccil_frame_tenor,
    "ccil_money_market": _ccil_frame_mm,
    "ccil_spot_usdinr": _ccil_frame_spot,
}


def load_ccil_table(store: MarketStore, settings: Settings, meta: RawFileMeta,
                    df: pd.DataFrame) -> dict[str, Any]:
    v = settings.validation
    if meta.dataset == "ccil_tenor_yields":
        report = validate_yields(df, "ytm_pct", v.yield_min_pct, v.yield_max_pct, meta.dataset)
    elif meta.dataset == "ccil_money_market":
        report = validate_yields(df, "wavg_pct", v.yield_min_pct, v.yield_max_pct, meta.dataset)
    elif meta.dataset == "ccil_spot_usdinr":
        report = ValidationReport(meta.dataset)
        from usdinr_flows.validation import check_range
        report.extend(check_range(df, "rate", v.usdinr_min, v.usdinr_max, "error"))
    else:
        report = ValidationReport(meta.dataset)
        from usdinr_flows.validation import check_nulls
        report.extend(check_nulls(df, ["beta0", "beta1", "beta2", "beta3", "tau1", "tau2"],
                                  "error"))
    recs, series = _CCIL_BUILDERS[meta.dataset](df)
    frame = _obs_frame(recs, meta, source_label(meta, "CCIL"), None)
    return _finish(store, meta.dataset, meta, report, frame, series)


def load_ccil_page(store: MarketStore, settings: Settings, meta: RawFileMeta,
                   data: bytes) -> dict[str, Any]:
    return load_ccil_table(store, settings, meta, CCIL_PAGE_PARSERS[meta.dataset](data))


# =============================================================================== NSDL
def load_nsdl_daily(store: MarketStore, settings: Settings, meta: RawFileMeta,
                    data: bytes) -> dict[str, Any]:
    df = nsdl.parse_daily_trends(data)
    report = ValidationReport(meta.dataset)
    from usdinr_flows.validation import check_not_future, check_range
    report.extend(check_not_future(df["reporting_date"]))
    report.extend(check_range(df, "usd_inr_conversion", settings.validation.usdinr_min,
                              settings.validation.usdinr_max, "error", "conversion rate"))
    # internal consistency: gross purchases - gross sales = net (± rounding)
    diff = (df["gross_purchase_inr_cr"] - df["gross_sales_inr_cr"] - df["net_inr_cr"]).abs()
    n_bad = int((diff > 0.02).sum())
    if n_bad:
        report.extend([Issue("net_not_equal_gross_difference", "warning", n_bad,
                             "net investment differs from gross purchases - gross sales")])
    recs: list[dict[str, Any]] = []
    series: dict[str, SeriesDef] = {}
    fields = [("net_inr_cr", "NET_INR", Unit.INR_CR, "INR"),
              ("net_usd_mn", "NET_USD", Unit.USD_MN, "USD"),
              ("gross_purchase_inr_cr", "GROSS_BUY_INR", Unit.INR_CR, "INR"),
              ("gross_sales_inr_cr", "GROSS_SELL_INR", Unit.INR_CR, "INR")]
    for r in df.itertuples(index=False):
        for col, fname, unit, ccy in fields:
            sid = f"NSDL.FPI.{r.category_slug}.{r.route_slug}.{fname}"
            recs.append({"series_id": sid, "observation_date": r.reporting_date,
                         "value": getattr(r, col), "unit": unit.value, "currency": ccy,
                         "attributes": {"category": r.category, "route": r.route,
                                        "timing": "reporting date T covers trades up to T-1"}})
            series.setdefault(sid, SeriesDef(
                series_id=sid, description=f"NSDL FPI {r.category} / {r.route} — {fname}",
                unit=unit, currency=ccy, source="NSDL", dataset="nsdl_fpi_daily",
                category="fpi_flow"))
    conv = df.groupby("reporting_date")["usd_inr_conversion"].first()
    for d, val in conv.items():
        recs.append({"series_id": "NSDL.FPI.USDINR_CONVERSION", "observation_date": d,
                     "value": val, "unit": Unit.INR_PER_USD.value, "currency": "INR",
                     "attributes": {"note": "rate NSDL uses to convert INR flows to USD"}})
    series["NSDL.FPI.USDINR_CONVERSION"] = SeriesDef(
        series_id="NSDL.FPI.USDINR_CONVERSION",
        description="USD/INR conversion rate used by NSDL for the reporting date",
        unit=Unit.INR_PER_USD, currency="INR", source="NSDL", dataset="nsdl_fpi_daily",
        category="fx_spot")
    frame = _obs_frame(recs, meta, source_label(meta, "NSDL"), None)
    return _finish(store, meta.dataset, meta, report, frame, list(series.values()))


def load_nsdl_yearwise(store: MarketStore, settings: Settings, meta: RawFileMeta,
                       data: bytes) -> dict[str, Any]:
    year, df = nsdl.parse_yearwise_monthly(data)
    report = ValidationReport(meta.dataset)
    today = now_ist().date()
    cols = ["equity", "debt_general", "debt_vrr", "debt_far", "hybrid", "mf_equity", "mf_debt",
            "mf_hybrid", "mf_solution", "mf_other", "aif", "total"]
    parts = df[cols[:-1]].sum(axis=1)
    n_bad = int(((parts - df["total"]).abs() > 2.0).sum())
    if n_bad:
        report.extend([Issue("components_not_summing_to_total", "warning", n_bad,
                             "monthly components differ from the reported total by > ₹2 cr")])
    recs, series = [], []
    for c in cols:
        sid = f"NSDL.FPI.MONTHLY.{c.upper()}.NET_INR"
        series.append(SeriesDef(series_id=sid,
                                description=f"NSDL monthly FPI net investment — {c} (calendar "
                                            "year report)",
                                unit=Unit.INR_CR, currency="INR", frequency="monthly",
                                source="NSDL", dataset="nsdl_fpi_yearwise",
                                category="fpi_flow_monthly"))
    for r in df.itertuples(index=False):
        month_end = r.month_end.date()
        partial = month_end >= today
        for c in cols:
            recs.append({"series_id": f"NSDL.FPI.MONTHLY.{c.upper()}.NET_INR",
                         "observation_date": month_end, "value": getattr(r, c),
                         "unit": Unit.INR_CR.value, "currency": "INR",
                         "status": Status.PROVISIONAL.value if partial
                         else Status.CONFIRMED.value,
                         "attributes": {"year": year, "month": int(r.month),
                                        "partial_month": partial}})
    frame = _obs_frame(recs, meta, source_label(meta, "NSDL"), None)
    return _finish(store, meta.dataset, meta, report, frame, series)





# =============================================================================== DII / intervention
def load_nsdl_dii(
    store: MarketStore, settings: Settings, meta: RawFileMeta, data: bytes
) -> dict[str, Any]:
    df = nsdl.parse_dii_daily(data)
    report = ValidationReport(meta.dataset)
    diff = (df["gross_purchase_inr_cr"] - df["gross_sales_inr_cr"] - df["net_inr_cr"]).abs()
    n_bad = int((diff > 0.05).sum())
    if n_bad:
        report.extend([Issue("net_not_equal_gross_difference", "warning", n_bad,
                             "DII net differs from gross purchases - gross sales")])
    recs: list[dict[str, Any]] = []
    series: dict[str, SeriesDef] = {}
    for r in df.itertuples(index=False):
        for col, fname, unit, ccy in (("net_inr_cr", "NET_INR", Unit.INR_CR, "INR"),
                                      ("net_usd_mn", "NET_USD", Unit.USD_MN, "USD")):
            sid = f"NSDL.DII.{r.type_slug}.{r.instr_slug}.{r.route_slug}.{fname}"
            recs.append({"series_id": sid, "observation_date": r.reporting_date,
                         "value": getattr(r, col), "unit": unit.value, "currency": ccy,
                         "attributes": {"dii_type": r.dii_type, "instrument": r.instrument,
                                        "route": r.route,
                                        "timing": "reporting date T covers trades up to T-1"}})
            series.setdefault(sid, SeriesDef(
                series_id=sid, description=f"NSDL DII {r.dii_type} / {r.instrument} / "
                f"{r.route} — {fname}", unit=unit, currency=ccy, source="NSDL",
                dataset="nsdl_dii_daily", category="dii_flow"))
    frame = _obs_frame(recs, meta, source_label(meta, "NSDL"), None)
    return _finish(store, meta.dataset, meta, report, frame, list(series.values()))


_FXI_ALIASES = {
    "month": ["month", "Month", "Month/Year", "period", "Period", "date", "Date"],
    "purchase_usd_mn": ["purchase_usd_mn", "Purchase (+)", "Purchase", "Gross Purchase"],
    "sale_usd_mn": ["sale_usd_mn", "Sale (-)", "Sale (–)", "Sale", "Gross Sale"],
    "net_usd_mn": ["net_usd_mn", "Net (+/-)", "Net (+/–)", "Net Purchase/Sale", "Net"],
    "net_forward_outstanding_usd_mn": ["net_forward_outstanding_usd_mn",
                                       "Outstanding Net Forward Sales (-)/Purchase (+)",
                                       "Outstanding Net Forward"],
}


def load_rbi_fx_intervention(
    store: MarketStore, settings: Settings, meta: RawFileMeta, table: pd.DataFrame
) -> dict[str, Any]:
    """Monthly RBI FX operations (US$ mn) from an official table the user imported.

    Canonical columns (or the RBI Bulletin labels in ``_FXI_ALIASES``): month, purchase_usd_mn,
    sale_usd_mn, net_usd_mn and optionally net_forward_outstanding_usd_mn. Sales may be given
    as positive or negative numbers; the net column is authoritative and is checked against
    purchase − |sale| when both are present.
    """
    from usdinr_flows.errors import SchemaChangedError

    cols = {str(c).strip(): c for c in table.columns}
    pick = {}
    for key, aliases in _FXI_ALIASES.items():
        pick[key] = next((cols[a] for a in aliases if a in cols), None)
    if pick["month"] is None or pick["net_usd_mn"] is None:
        raise SchemaChangedError("rbi_fx_intervention", {"month", "net_usd_mn"}, set(cols))
    df = pd.DataFrame({"month_end": pd.to_datetime(table[pick["month"]].astype(str),
                                                   errors="coerce") + pd.offsets.MonthEnd(0)})
    for key in ("purchase_usd_mn", "sale_usd_mn", "net_usd_mn", "net_forward_outstanding_usd_mn"):
        if pick[key] is not None:
            df[key] = pd.to_numeric(table[pick[key]].astype(str).str.replace(",", ""),
                                    errors="coerce")
    report = ValidationReport(meta.dataset)
    if df["month_end"].isna().any():
        report.extend([Issue("unparseable_month", "error", int(df["month_end"].isna().sum()),
                             "month column could not be parsed")])
    if {"purchase_usd_mn", "sale_usd_mn"} <= set(df.columns):
        implied = df["purchase_usd_mn"] - df["sale_usd_mn"].abs()
        n_bad = int(((implied - df["net_usd_mn"]).abs() > 1.0).sum())
        if n_bad:
            report.extend([Issue("net_inconsistent", "warning", n_bad,
                                 "net differs from purchase − |sale| by > US$1 mn")])
    recs, series = [], []
    for key in ("purchase_usd_mn", "sale_usd_mn", "net_usd_mn", "net_forward_outstanding_usd_mn"):
        if key not in df.columns:
            continue
        sid = f"RBI.FXI.{key.upper()}"
        series.append(SeriesDef(series_id=sid, description=f"RBI FX operations — {key}",
                                unit=Unit.USD_MN, currency="USD", frequency="monthly",
                                source="RBI", dataset="rbi_fx_intervention",
                                category="fx_intervention"))
        for r in df.dropna(subset=["month_end"]).itertuples(index=False):
            recs.append({"series_id": sid, "observation_date": r.month_end.date(),
                         "value": getattr(r, key), "unit": Unit.USD_MN.value, "currency": "USD",
                         "attributes": {"manual_file": meta.original_name}})
    frame = _obs_frame(recs, meta, source_label(meta, "RBI"), None)
    return _finish(store, meta.dataset, meta, report, frame, series)
