"""NSDL FPI investment reports (daily trends and calendar-year monthly totals).

``Latest.aspx`` and ``Monthly.aspx`` share one table layout; ``Monthly.aspx`` repeats the
block for every reporting date of the current month. Cells use rowspans, so rows have 8, 6
or 5 cells; the parser tracks the current reporting date and category.

Timing (from NSDL's own note): data for reporting date T is compiled from custodian reports
of trades conducted *on and up to the previous trading day*. Analytics therefore treat a
reporting-date-T value as information about trade date T-1 that becomes known on T.

Negative values are printed in parentheses, e.g. ``(122.43)``.
"""

from __future__ import annotations

import re
from datetime import date, datetime

import numpy as np
import pandas as pd

from usdinr_flows.data.ccil import html_tables
from usdinr_flows.errors import ParseError, SchemaChangedError

DAILY_HEADER_PREFIX = ["Reporting Date", "Debt/Debt-VRR/Equity/Hybrid", "Investment Route"]
_DATE_RE = re.compile(r"^\d{2}-[A-Za-z]{3}-\d{4}$")
_CONV_RE = re.compile(r"(\d+(?:\.\d+)?)")

CATEGORY_SLUGS = {
    "Equity": "EQUITY",
    "Debt-General Limit": "DEBT_GENERAL",
    "Debt-VRR": "DEBT_VRR",
    "Debt-FAR": "DEBT_FAR",
    "Hybrid": "HYBRID",
    "Mutual Funds": "MF",
    "AIFs": "AIF",
    "Total": "TOTAL",
}
ROUTE_SLUGS = {
    "Stock Exchange": "EXCHANGE",
    "Primary market & others": "PRIMARY",
    "Sub-total": "SUBTOTAL",
    "Equity schemes": "EQUITY_SCHEMES",
    "Debt schemes": "DEBT_SCHEMES",
    "Hybrid schemes": "HYBRID_SCHEMES",
    "Solution oriented schemes": "SOLUTION_SCHEMES",
    "Other schemes": "OTHER_SCHEMES",
    "Total": "TOTAL",
}


def _num(text: str) -> float:
    t = text.replace(",", "").strip()
    if t in {"", "-"}:
        return float("nan")
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    try:
        v = float(t)
    except ValueError as exc:
        raise ParseError(f"non-numeric cell {text!r}") from exc
    return -v if neg else v


def parse_daily_trends(data: bytes) -> pd.DataFrame:
    """Parse Latest.aspx / Monthly.aspx into one row per (reporting_date, category, route).

    Columns: reporting_date, category, route, gross_purchase_inr_cr, gross_sales_inr_cr,
    net_inr_cr, net_usd_mn, usd_inr_conversion (repeated on every row of a date).
    """
    tables = [t for t in html_tables(data)
              if any(r[:3] == DAILY_HEADER_PREFIX for r in t)]
    if not tables:
        raise SchemaChangedError("nsdl_daily", set(DAILY_HEADER_PREFIX), set())
    records: list[dict[str, object]] = []
    for rows in tables:
        cur_date: date | None = None
        cur_cat: str | None = None
        conv: float = float("nan")
        for r in rows:
            if r[:3] == DAILY_HEADER_PREFIX or len(r) < 5:
                continue
            if len(r) == 8 and _DATE_RE.match(r[0]):
                cur_date = datetime.strptime(r[0], "%d-%b-%Y").date()
                cur_cat, route, vals = r[1], r[2], r[3:7]
                m = _CONV_RE.search(r[7].replace(",", ""))
                conv = float(m.group(1)) if m else float("nan")
            elif len(r) == 6:
                cur_cat, route, vals = r[0], r[1], r[2:6]
            elif len(r) == 5 and r[0] == "Total":
                cur_cat, route, vals = "Total", "Total", r[1:5]
            elif len(r) == 5:
                route, vals = r[0], r[1:5]
            else:
                continue
            if cur_date is None or cur_cat is None:
                raise ParseError(f"row before any reporting date: {r}")
            gp, gs, net, net_usd = (_num(v) for v in vals)
            records.append({
                "reporting_date": cur_date, "category": cur_cat, "route": route,
                "gross_purchase_inr_cr": gp, "gross_sales_inr_cr": gs, "net_inr_cr": net,
                "net_usd_mn": net_usd, "usd_inr_conversion": conv,
            })
    if not records:
        raise ParseError("no FPI rows parsed")
    df = pd.DataFrame(records)
    df["category_slug"] = df["category"].map(CATEGORY_SLUGS).fillna(
        df["category"].str.upper().str.replace(r"[^A-Z0-9]+", "_", regex=True))
    df["route_slug"] = df["route"].map(ROUTE_SLUGS).fillna(
        df["route"].str.upper().str.replace(r"[^A-Z0-9]+", "_", regex=True))
    return df.drop_duplicates(["reporting_date", "category", "route"], keep="last")


_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"]


def parse_yearwise_monthly(data: bytes) -> tuple[int, pd.DataFrame]:
    """Parse Yearwise.aspx?RptType=6 (calendar year, INR crore) → (year, monthly frame).

    The page has two header rows; the second lists sub-columns. Columns are mapped by
    position under the documented header order and verified against the header text.
    """
    for rows in html_tables(data):
        title = " ".join(rows[0])
        m = re.search(r"Calendar Year - (\d{4})", title)
        if not m:
            continue
        year = int(m.group(1))
        sub = next((r for r in rows if r and r[0] == "Equity" and "Debt-VRR" in r), None)
        expected = ["Equity", "Debt-General Limit", "Debt-VRR", "Debt-FAR", "Hybrid", "Equity",
                    "Debt", "Hybrid", "Solution Oriented", "Other", "AIF"]
        if sub != expected:
            raise SchemaChangedError("nsdl_yearwise", set(expected), set(sub or []))
        names = ["equity", "debt_general", "debt_vrr", "debt_far", "hybrid", "mf_equity",
                 "mf_debt", "mf_hybrid", "mf_solution", "mf_other", "aif", "total"]
        recs = []
        for r in rows:
            if r and r[0] in _MONTHS and len(r) == 13:
                vals = [_num(v) for v in r[1:]]
                recs.append({"year": year, "month": _MONTHS.index(r[0]) + 1,
                             **dict(zip(names, vals, strict=True))})
        df = pd.DataFrame(recs)
        if df.empty:
            raise ParseError("yearwise table has no month rows")
        df["month_end"] = pd.to_datetime(
            dict(year=df["year"], month=df["month"], day=1)) + pd.offsets.MonthEnd(0)
        return year, df.replace({np.inf: np.nan})
    raise SchemaChangedError("nsdl_yearwise", {"Calendar Year - YYYY"}, set())


DII_HEADER_PREFIX = ["Type of DII", "Instrument Type", "Investment Route"]
_DII_DATE = re.compile(r"(\d{2}-[A-Za-z]{3}-\d{4})")


def parse_dii_daily(data: bytes) -> pd.DataFrame:
    """NSDL Domestic Institutional Investor daily report (``DIIGenerateReport.aspx?Rep=L``).

    Rows carry 7, 6 or 5 cells because of row-spans (type → instrument → route). Per-type
    subtotal rows read ``<Type>-Total`` in the route column and are kept with
    ``instrument='ALL'``; the final ``Total`` block and ``Grand-Total`` row are kept as type
    ``TOTAL``. NSDL notes that MF and AIF units appear both as investors and as instruments;
    the Total/Grand-Total rows exclude MF/AIF/Bullion instruments to avoid double counting.
    """
    from lxml import html as _h

    tree = _h.fromstring(data.decode("utf-8", errors="replace"))
    m = _DII_DATE.search(" ".join(tree.text_content().split()))
    if not m:
        raise ParseError("DII report date not found")
    rep_date = datetime.strptime(m.group(1), "%d-%b-%Y").date()
    tables = [t for t in html_tables(data) if any(r[:3] == DII_HEADER_PREFIX for r in t)]
    if not tables:
        raise SchemaChangedError("nsdl_dii", set(DII_HEADER_PREFIX), set())
    recs: list[dict[str, object]] = []
    seen: set[tuple[str, ...]] = set()
    cur_type: str | None = None
    cur_instr: str | None = None
    for rows in tables:
        for r in rows:
            if r[:3] == DII_HEADER_PREFIX or len(r) < 5 or tuple(r) in seen:
                continue
            seen.add(tuple(r))
            if len(r) == 7 and not r[0] and r[2].endswith("-Total"):
                typ, instr, route, vals = r[2][: -len("-Total")], "ALL", "TOTAL", r[3:7]
            elif len(r) == 7:
                cur_type, cur_instr = r[0], r[1]
                typ, instr, route, vals = r[0], r[1], r[2], r[3:7]
            elif len(r) == 6 and r[0] == "Grand-Total":
                typ, instr, route, vals = "Total", "ALL", "GRAND_TOTAL", r[2:6]
            elif len(r) == 6:
                cur_instr = r[0]
                typ, instr, route, vals = cur_type, r[0], r[1], r[2:6]
            else:
                typ, instr, route, vals = cur_type, cur_instr, r[0], r[1:5]
            if typ is None or instr is None:
                raise ParseError(f"DII row before any type: {r}")
            gp, gs, net, net_usd = (_num(v) for v in vals)
            recs.append({"reporting_date": rep_date, "dii_type": typ, "instrument": instr,
                         "route": route, "gross_purchase_inr_cr": gp, "gross_sales_inr_cr": gs,
                         "net_inr_cr": net, "net_usd_mn": net_usd})
    if not recs:
        raise ParseError("no DII rows parsed")
    df = pd.DataFrame(recs).drop_duplicates(["dii_type", "instrument", "route"], keep="last")
    for col, new in (("dii_type", "type_slug"), ("instrument", "instr_slug"),
                     ("route", "route_slug")):
        df[new] = df[col].str.upper().str.replace(r"[^A-Z0-9]+", "_", regex=True).str.strip("_")
    return df
