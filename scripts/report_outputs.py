"""Layer 6: export charts (PNG), tables (CSV) and one-page research notes from derived data.

Every number in a research note is inserted from computed results. Interpretive sentences are
selected by explicit, documented rules (e.g. "TREPS below repo" ⇒ "consistent with surplus
liquidity"), never written free-hand around numbers.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from usdinr_flows.calendars import now_ist
from usdinr_flows.config import Settings
from usdinr_flows.storage import MarketStore
from usdinr_flows.visualization import charts

TEMPLATE = "plotly_white"


def _png(fig: go.Figure, path: Path, w: int = 1000, h: int = 420) -> str:
    fig.update_layout(template=TEMPLATE)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.write_image(path, width=w, height=h, scale=1.5)
    return path.name


def _f(x: Any, dp: int = 2, signed: bool = False) -> str:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "n/a"
    if not np.isfinite(v):
        return "n/a"
    return f"{v:+.{dp}f}" if signed else f"{v:.{dp}f}"


def _money(x: Any, sym: str, unit: str) -> str:
    """Signed, comma-grouped money: −₹35,962 cr / +US$16,385 mn."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "n/a"
    if not np.isfinite(v):
        return "n/a"
    sign = "−" if v < 0 else "+"
    return f"{sign}{sym}{abs(v):,.0f} {unit}"


def _write_note(settings: Settings, text: str) -> None:
    """reports/RESEARCH_NOTE.md (image links relative to reports/) and docs/RESEARCH_NOTE.md."""
    (settings.repo_root / "reports" / "RESEARCH_NOTE.md").write_text(text, encoding="utf-8")
    docs = text.replace("](charts/", "](../reports/charts/")
    (settings.repo_root / "docs" / "RESEARCH_NOTE.md").write_text(docs, encoding="utf-8")


# =============================================================================== fx
def fx(settings: Settings, store: MarketStore, d: dict[str, pd.DataFrame]) -> None:
    area = settings.repo_root / "reports"
    ch = area / "charts"
    spot, flows, monthly = d["spot"], d["fpi_daily"], d["fpi_monthly"]
    curve, fh, cip, assoc = d.get("fwd_curve"), d.get("fwd_history"), d.get("cip"), d["association"]
    s = spot["nse_underlying"].dropna()
    _png(
        charts.lines(
            spot,
            "USD/INR",
            "INR per USD",
            [c for c in ("nse_underlying", "ccil_spot", "nsdl_conversion") if c in spot],
            {
                "nse_underlying": "NSE underlying",
                "ccil_spot": "CCIL",
                "nsdl_conversion": "NSDL conversion",
            },
            hover_fmt=".4f",
        ),
        ch / "usdinr.png",
    )
    if curve is not None and not curve.empty:
        fig = go.Figure(
            go.Scatter(x=curve["days"], y=curve["premium_pct_pa"], mode="lines+markers")
        )
        charts.base_layout(
            fig,
            f"USDINR futures forward premium {pd.Timestamp(curve['trade_date'].iloc[0]):%d-%b-%Y}",
            "% p.a.",
            "days to expiry",
            legend=False,
        )
        _png(fig, ch / "forward_curve.png", h=340)
    if fh is not None and not fh.empty:
        _png(
            charts.lines(
                fh,
                "Most-traded USDINR future: annualised premium",
                "% p.a.",
                ["premium_pct_pa"],
                {"premium_pct_pa": "premium"},
            ),
            ch / "premium_history.png",
            h=320,
        )
    if not flows.empty:
        fig = go.Figure()
        for c, nme in (
            ("equity_usd_mn", "Equity"),
            ("debt_general_usd_mn", "Debt general"),
            ("debt_vrr_usd_mn", "Debt VRR"),
            ("debt_far_usd_mn", "Debt FAR"),
        ):
            if c in flows:
                fig.add_trace(go.Bar(x=flows.index, y=flows[c], name=nme))
        charts.base_layout(fig, "FPI net investment by NSDL reporting date", "US$ mn")
        fig.update_layout(barmode="relative")
        _png(fig, ch / "fpi_daily.png")
    if not monthly.empty:
        m = monthly.copy()
        m.index = pd.to_datetime(m.index).strftime("%b")
        fig = go.Figure()
        for c in ("equity", "debt_general", "debt_vrr", "debt_far"):
            if c in m:
                fig.add_trace(go.Bar(x=m.index, y=m[c], name=c))
        charts.base_layout(fig, "Monthly FPI net investment, 2026 (NSDL)", "₹ crore")
        fig.update_layout(barmode="relative")
        _png(fig, ch / "fpi_monthly.png", h=340)
        monthly.to_csv(area / "fpi_monthly.csv")
    spot.to_csv(area / "usdinr_spot.csv")
    if curve is not None:
        curve.to_csv(area / "forward_curve.csv", index=False)

    ytd = s[s.index >= pd.Timestamp(s.index[-1].year, 1, 1)]
    eq = flows["equity_usd_mn"].dropna() if "equity_usd_mn" in flows else pd.Series(dtype=float)
    debt = (
        flows[
            [c for c in ("debt_general_usd_mn", "debt_vrr_usd_mn", "debt_far_usd_mn") if c in flows]
        ]
        .sum(axis=1, min_count=1)
        .dropna()
    )
    sp_window = s[s.index >= eq.index.min()] if len(eq) else s
    m_eq = monthly["equity"] if "equity" in monthly else pd.Series(dtype=float)
    corr0 = assoc.loc[assoc["lag"] == 0, "correlation"]
    nobs0 = assoc.loc[assoc["lag"] == 0, "n_obs"]
    cip_line = ""
    if cip is not None and not cip.empty:
        cip_line = "\n".join(
            f"* {r.inr_rate_series} ({_f(r.inr_rate_pct, 3)}%, {r.inr_rate_tenor_days}-day tenor) with the "
            f"{r.future_days:.0f}-day future (premium {_f(r.premium_pct_pa)}% p.a.): CIP-implied USD rate "
            f"{_f(r.cip_implied_usd_rate_pct)}%."
            for r in cip.itertuples()
        )
    direction = "depreciated" if ytd.iloc[-1] > ytd.iloc[0] else "appreciated"
    text = f"""# USD/INR and FPI flows — research note ({s.index[-1]:%d %B %Y})

*Generated {now_ist():%d-%b-%Y %H:%M IST} from NSE currency-derivatives bhavcopies, CCIL and NSDL.
Measured results; associations are not causal claims.*

**Coverage.** USD/INR (NSE underlying) for {len(s)} sessions ({s.index[0]:%d-%b-%Y} →
{s.index[-1]:%d-%b-%Y}); NSDL daily FPI flows for {len(eq)} reporting dates
({eq.index.min():%d-%b} → {eq.index.max():%d-%b-%Y}); NSDL monthly flows for {len(monthly)} months of 2026.

## Spot and forwards

![spot](charts/usdinr.png)

* USD/INR {_f(s.iloc[-1], 4)}; YTD the rupee has {direction}
  ({_f((ytd.iloc[-1] / ytd.iloc[0] - 1) * 100, 2, True)}% in USD/INR from {_f(ytd.iloc[0], 4)}).
  Over the NSDL window ({sp_window.index[0]:%d-%b} → {sp_window.index[-1]:%d-%b}) USD/INR moved
  {_f((sp_window.iloc[-1] / sp_window.iloc[0] - 1) * 100, 2, True)}%.
* Realised vol: 21d {_f(spot["rv21_pct"].dropna().iloc[-1])}%, 63d {_f(spot["rv63_pct"].dropna().iloc[-1])}% p.a.
* Forward premium of the traded futures: {"; ".join(f"{r.days:.0f} days {_f(r.premium_pct_pa)}% p.a. ({_f(r.premium_paise, 1)} paise)" for r in curve.itertuples()) if curve is not None else "n/a"}
  — {int(curve["n_excluded_untraded"].iloc[0]) if curve is not None and not curve.empty else 0} untraded contracts excluded.
* CIP check: the USD rate at which covered interest parity would hold exactly, given each
  INR rate in the store (tenor mismatches shown). USD money-market rates are not in this
  dataset; if prevailing USD rates are above these values, the forward premium is wider than
  CIP implies — typically attributed to onshore demand for forward dollar cover and limited
  onshore arbitrage. It is a measured deviation, not a free trade.
{cip_line}

![fwd](charts/forward_curve.png)

## FPI flows

![daily](charts/fpi_daily.png)

* Equity: {_money(eq.sum(), "US$", "mn")} over {len(eq)} reporting dates; {int((eq > 0).sum())} inflow days,
  {int((eq < 0).sum())} outflow days; daily range {_money(eq.min(), "US$", "mn")} to {_money(eq.max(), "US$", "mn")}.
  Debt (general + VRR + FAR): {_money(debt.sum(), "US$", "mn")}.
* 2026 monthly equity net investment: {", ".join(f"{pd.Timestamp(i):%b} {_money(v, '₹', 'cr')}" for i, v in m_eq.items())}.

![monthly](charts/fpi_monthly.png)

## Flow–FX association

* Contemporaneous correlation between daily FPI equity flow (re-dated to trade date) and the
  USD/INR log change: {_f(corr0.iloc[0] if len(corr0) else None)} over {int(nobs0.iloc[0]) if len(nobs0) else 0} sessions.
  {"The HAC regression needs ≥ 30 sessions and is not reported yet." if "status" in assoc and assoc["status"].notna().any() else ""}
* A negative sign would be consistent with inflows accompanying rupee appreciation, but common
  global drivers and RBI intervention mean no causal inference is drawn.

## Risks and caveats

* NSDL's public daily table covers only the current month. The flow sample is short.
* Futures premia use exchange settlement prices of traded contracts only. They are not
  interbank forward quotes (FBIL premia need registration).
* CIP-implied USD rates are derived quantities, sensitive to the INR rate chosen and to timing.
"""
    text += extra_section(d)
    _write_note(settings, text)


def extra_section(d: dict[str, pd.DataFrame]) -> str:
    """Reference rates, DII, intervention and regime sections (all figures computed)."""
    out = []
    ref = d.get("reference_rates")
    chk = d.get("reference_check")
    if ref is not None and not ref.empty:
        last = ref.iloc[-1]
        check = (
            f" On {len(chk)} dates the next session's NSDL conversion rate equals it within "
            f"{chk['diff_paise'].abs().max():.2f} paise."
            if chk is not None and len(chk)
            else ""
        )
        out.append(f"""
## Reference rate from expiring USDINR futures

{len(ref)} expiry-date prints since {pd.Timestamp(ref["date"].iloc[0]):%d-%b-%Y}; latest
{pd.Timestamp(last["date"]):%d-%b-%Y}: {_f(last["reference_rate"], 4)}.{check}
""")
    dii = d.get("dii_daily")
    off = d.get("flow_offset")
    if dii is not None and not dii.empty:
        lr = dii.iloc[-1]
        types = ", ".join(
            f"{c.replace(' (all instruments)', '')} {_money(v, 'US$', 'mn')}"
            for c, v in lr.items()
            if c.endswith("(all instruments)")
        )
        st = (
            f" Offset analysis: {off['status'].iloc[0]}."
            if off is not None and "status" in off and pd.notna(off["status"].iloc[0])
            else ""
        )
        out.append(f"""
## Domestic institutional investors (NSDL)

Reported {pd.Timestamp(dii.index[-1]):%d-%b-%Y}: DII equity {_money(lr.get("dii_equity_usd_mn"), "US$", "mn")};
by investor type (all instruments): {types}.{st}
""")
    rs = d.get("regime_summary")
    if rs is not None and not rs.empty:
        top = rs.head(4)
        rows = "\n".join(
            f"| {r.regime} | {int(r.sessions)} | {_f(r.avg_rv21_pct)} | "
            f"{_f(r.avg_premium_pct)} | {_f(r.next5d_mean_pct, 3, True)} |"
            for r in top.itertuples()
        )
        out.append(f"""
## Macro regimes (expanding-window thresholds, no look-ahead)

| Regime | Sessions | Avg RV21 % | Avg premium % p.a. | Next-5d USD/INR % (ex post) |
|---|---|---|---|---|
{rows}

Descriptive; the next-5-session column uses future data by construction.
""")
    if d.get("rbi_intervention") is None:
        out.append("\nRBI intervention: not loaded (manual import of the RBI Bulletin table).\n")
    return "".join(out)


def write_all(settings: Settings, store: MarketStore, result: dict[str, pd.DataFrame]) -> None:
    fx(settings, store, result)
