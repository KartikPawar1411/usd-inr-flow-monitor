"""USD/INR & FPI Flow Monitor — Streamlit terminal. Layout only.

Run:  uv run streamlit run app.py
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from usdinr_flows.visualization import app_support as A
from usdinr_flows.visualization import charts, ui
from usdinr_flows.visualization import formatting as fmt

HERE = Path(__file__).parent
P = "usdinr_flows"

ui.page_setup(
    "USD/INR & FPI Flow Monitor",
    "NSE currency-derivatives bhavcopy (spot reference, futures curve) · CCIL interbank "
    "spot · NSDL FPI daily and monthly investment reports",
)
ui.freshness_banner(
    A.freshness_rows(
        (
            ("NSE USDINR", "NSE.CD.USDINR"),
            ("CCIL spot", "CCIL.FX.USDINR"),
            ("NSDL FPI daily", "NSDL.FPI.TOTAL"),
            ("NSDL monthly", "NSDL.FPI.MONTHLY"),
        )
    )
)

d = A.require(P, ["spot", "fpi_daily", "fpi_monthly", "association"])
spot, flows, monthly, assoc = d["spot"], d["fpi_daily"], d["fpi_monthly"], d["association"]
curve = A.derived(P, "fwd_curve")
fwd_hist = A.derived(P, "fwd_history")
cip = A.derived(P, "cip")
xcorr = A.derived(P, "xcorr")

s = spot["nse_underlying"].dropna()
last, prev = s.iloc[-1], s.iloc[-2]
chg20 = (s.iloc[-1] / s.iloc[-21] - 1) * 100 if len(s) > 21 else np.nan
ytd = s[s.index >= pd.Timestamp(s.index[-1].year, 1, 1)]
eq = flows["equity_usd_mn"].dropna() if "equity_usd_mn" in flows else pd.Series(dtype=float)
mtd = eq[eq.index >= pd.Timestamp(eq.index[-1].year, eq.index[-1].month, 1)] if len(eq) else eq
debt_cols = [c for c in ("debt_general_usd_mn", "debt_vrr_usd_mn", "debt_far_usd_mn") if c in flows]
debt = flows[debt_cols].sum(axis=1, min_count=1).dropna() if debt_cols else pd.Series(dtype=float)
debt_mtd = debt[debt.index >= mtd.index[0]] if len(mtd) else debt
m1 = (
    curve.iloc[(curve["days"] - 30).abs().argsort()[:1]].iloc[0]
    if curve is not None and not curve.empty
    else None
)

ui.kpi_strip(
    [
        ui.KPI(
            "USD/INR (NSE underlying)",
            fmt.fx(last),
            f"{(last / prev - 1) * 100:+.2f}% d/d",
            1 if last > prev else -1,
            "INR per USD; up = rupee weaker",
        ),
        ui.KPI("20-session change", fmt.signed_pct(chg20), "+ = INR depreciation"),
        ui.KPI("YTD change", fmt.signed_pct((ytd.iloc[-1] / ytd.iloc[0] - 1) * 100)),
        ui.KPI("Realised vol 21d", fmt.vol(spot["rv21_pct"].dropna().iloc[-1])),
        ui.KPI(
            "~1M fwd premium",
            fmt.pct(m1["premium_pct_pa"]) + " p.a." if m1 is not None else "—",
            f"{m1['days']:.0f}d future" if m1 is not None else "",
        ),
        ui.KPI(
            "FPI equity, latest",
            fmt.usd_mn(eq.iloc[-1], signed=True) if len(eq) else "—",
            f"reported {eq.index[-1]:%d-%b}" if len(eq) else "",
            1 if len(eq) and eq.iloc[-1] > 0 else -1,
        ),
        ui.KPI(
            "FPI equity MTD",
            fmt.usd_mn(mtd.sum(), signed=True),
            f"{len(mtd)} reports",
            1 if mtd.sum() > 0 else -1,
        ),
        ui.KPI(
            "FPI debt MTD (all routes)",
            fmt.usd_mn(debt_mtd.sum(), signed=True),
            "",
            1 if debt_mtd.sum() > 0 else -1,
        ),
    ]
)

tabs = st.tabs(
    [
        "Spot & forwards",
        "FPI flows",
        "Flow–FX association",
        "Methodology",
        "Data quality",
        "DII & flow offset",
        "Reference rates & RBI",
        "Macro regimes",
    ]
)

with tabs[0]:
    a, b = st.columns([1.5, 1])
    with a:
        cols = {
            "nse_underlying": "NSE underlying",
            "ccil_spot": "CCIL interbank",
            "nsdl_conversion": "NSDL conversion rate",
        }
        fig = charts.lines(
            spot,
            "USD/INR",
            "INR per USD",
            [c for c in cols if c in spot],
            cols,
            height=340,
            hover_fmt=".4f",
        )
        for tr in fig.data[1:]:
            tr.update(mode="lines+markers", marker={"size": 4})
        ui.chart(fig, "spot")
        ui.chart(
            charts.lines(
                spot,
                "Realised volatility",
                "Vol (% p.a.)",
                ["rv21_pct", "rv63_pct"],
                {"rv21_pct": "21d", "rv63_pct": "63d"},
                height=240,
            ),
            "rv",
        )
    with b:
        if curve is not None and not curve.empty:
            fig = go.Figure(
                go.Scatter(
                    x=curve["days"],
                    y=curve["premium_pct_pa"],
                    mode="lines+markers",
                    text=[f"{pd.Timestamp(e):%d-%b-%Y}" for e in curve["expiry_date"]],
                    customdata=np.column_stack(
                        [
                            curve["settlement_price"],
                            curve["premium_paise"],
                            curve["volume_contracts"],
                        ]
                    ),
                    hovertemplate="%{text}: %{y:.2f}% p.a.<br>F=%{customdata[0]:.4f}"
                    "<br>%{customdata[1]:.1f} paise<br>vol %{customdata[2]:,.0f}"
                    "<extra></extra>",
                )
            )
            charts.base_layout(
                fig,
                f"Futures-implied forward premium — "
                f"{pd.Timestamp(curve['trade_date'].iloc[0]):%d-%b-%Y}",
                "Annualised premium (% p.a.)",
                "Days to expiry",
                300,
                False,
            )
            ui.chart(fig, "fwd")
            ui.note(
                f"Traded contracts only; {int(curve['n_excluded_untraded'].iloc[0])} untraded "
                "contracts excluded because their settlement prices are exchange-theoretical."
            )
        if cip is not None and not cip.empty:
            st.markdown("**CIP-implied USD rate** (derived, not a market quote)")
            st.dataframe(
                cip[
                    [
                        "inr_rate_series",
                        "inr_rate_pct",
                        "future_days",
                        "premium_pct_pa",
                        "cip_implied_usd_rate_pct",
                    ]
                ].round(3),
                hide_index=True,
                width="stretch",
            )
            ui.note(
                "r_USD implied from F/S = (1 + r_INR·d/365)/(1 + r_USD·d/360). Differences "
                "versus actual USD money-market rates reflect cross-currency basis, onshore "
                "capital-account frictions and the timing of the INR rate vs futures close."
            )
    if fwd_hist is not None and not fwd_hist.empty:
        ui.chart(
            charts.lines(
                fwd_hist,
                "Most-traded USDINR future: annualised premium",
                "Premium (% p.a.)",
                ["premium_pct_pa"],
                {"premium_pct_pa": "premium"},
                height=240,
            ),
            "fwdhist",
        )

with tabs[1]:
    if not flows.empty:
        cats = {
            "equity_usd_mn": "Equity",
            "debt_general_usd_mn": "Debt (general)",
            "debt_vrr_usd_mn": "Debt (VRR)",
            "debt_far_usd_mn": "Debt (FAR)",
            "hybrid_usd_mn": "Hybrid",
        }
        fig = go.Figure()
        for c, n in cats.items():
            if c in flows:
                fig.add_trace(go.Bar(x=flows.index, y=flows[c], name=n))
        charts.base_layout(fig, "FPI net investment by reporting date", "US$ million", None, 340)
        fig.update_layout(barmode="relative")
        ui.chart(fig, "flows")
        ui.note(
            "NSDL reporting date T covers trades up to T−1. Figures are NSDL's USD conversions "
            "at its stated rate. MF/AIF categories omitted from the chart (small)."
        )
        cum = flows[[c for c in cats if c in flows]].cumsum()
        ui.chart(
            charts.lines(
                cum, "Cumulative over the loaded window", "US$ million", names=cats, height=260
            ),
            "cum",
        )
    if not monthly.empty:
        m = monthly.copy()
        m.index = pd.to_datetime(m.index).strftime("%b-%Y")
        show = [
            c
            for c in ["equity", "debt_general", "debt_vrr", "debt_far", "hybrid", "total"]
            if c in m
        ]
        fig = go.Figure()
        for c in show[:-1]:
            fig.add_trace(go.Bar(x=m.index, y=m[c], name=c))
        if "total" in m:
            fig.add_trace(
                go.Scatter(
                    x=m.index,
                    y=m["total"],
                    name="total",
                    mode="lines+markers",
                    line={"color": "#5E6878"},
                )
            )
        charts.base_layout(
            fig, "Monthly FPI net investment (NSDL calendar-year report)", "₹ crore", None, 320
        )
        fig.update_layout(barmode="relative")
        ui.chart(fig, "monthly")
        st.dataframe(m[show].round(0), width="stretch")
        ui.download_csv(m[show], "Export monthly flows (CSV)", "fpi_monthly.csv")

with tabs[2]:
    st.markdown(
        "Does FPI equity flow line up with USD/INR moves? Flows are re-dated to the "
        "trade date they describe (reporting date − 1 session); FX change is the "
        "same-session log change of the NSE underlying."
    )
    st.dataframe(assoc, hide_index=True, width="stretch")
    if "status" in assoc and assoc["status"].notna().any():
        st.warning(
            "Regression not estimated: "
            + "; ".join(assoc["status"].dropna().unique())
            + ". NSDL's public daily table covers only the current month; history "
            "accumulates with daily runs or via saved NSDL archive pages in "
            "data/raw/nsdl/manual/inbox/."
        )
    tbd = A.derived(P, "flows_by_trade_date")
    if tbd is not None and not tbd.empty:
        j = pd.concat([spot["ret_pct"], tbd["equity_usd_mn"]], axis=1, sort=True).dropna()
        if len(j) > 3:
            fig = go.Figure(
                go.Scatter(
                    x=j["equity_usd_mn"],
                    y=j["ret_pct"],
                    mode="markers",
                    text=[f"{t:%d-%b}" for t in j.index],
                    hovertemplate="%{text}: flow %{x:,.0f} mn, FX %{y:+.2f}%<extra></extra>",
                )
            )
            charts.base_layout(
                fig,
                f"Daily FPI equity flow vs USD/INR change ({len(j)} sessions)",
                "USD/INR change (%)",
                "FPI equity net (US$ mn, trade date)",
                320,
                False,
            )
            fig.update_layout(hovermode="closest")
            ui.chart(fig, "scatter")
    if xcorr is not None and not xcorr.empty:
        ui.chart(
            charts.bars(
                xcorr["lag"],
                xcorr["corr"],
                "Cross-correlation corr(ΔFX_t, flow_{t−lag})",
                "Correlation",
                hover_fmt=".2f",
                height=240,
                x_title="Lag (sessions)",
            ),
            "xcorr",
        )
    ui.note(
        "Association only. A negative correlation (inflows with INR appreciation) is "
        "consistent with flow pressure but also with common drivers (global risk appetite, "
        "dollar moves) and RBI intervention absorbing flows. No causal claim is made."
    )

with tabs[3]:
    ui.markdown_file(HERE / "docs" / "METHODOLOGY.md")
with tabs[4]:
    f, v, fr, raw = A.dq_tables(
        ("nse_cd_bhavcopy", "ccil_spot_usdinr", "nsdl_fpi_daily", "nsdl_fpi_yearwise"),
        (
            "NSE.CD.",
            "CCIL.FX.",
            "NSDL.FPI.TOTAL",
            "NSDL.FPI.EQUITY",
            "NSDL.FPI.USDINR",
            "NSDL.FPI.MONTHLY.TOTAL",
        ),
    )
    ui.data_quality_section(f, v, fr, raw)


# ------------------------------------------------------------------------------ DII
with tabs[5]:
    dii = A.derived(P, "dii_daily")
    off = A.derived(P, "flow_offset")
    joined = A.derived(P, "flow_offset_joined")
    if dii is None or dii.empty:
        st.info(
            "No DII data yet. `scripts/ingest.py --snapshots` stores NSDL's daily DII "
            "report; older days can be imported from saved NSDL pages "
            "(data/raw/nsdl/manual/inbox/nsdl_dii_daily__<date>.html)."
        )
    else:
        last = dii.iloc[-1]
        cols = [c for c in dii.columns if c.endswith("(all instruments)")]
        ui.chart(
            charts.bars(
                [c.replace(" (all instruments)", "") for c in cols],
                last[cols].to_numpy(),
                f"DII net investment by type, reported {pd.Timestamp(dii.index[-1]):%d-%b-%Y}",
                "US$ mn",
                hover_fmt=",.0f",
                height=280,
            ),
            "dii_types",
        )
        st.dataframe(dii.round(1), width="stretch")
    if off is not None and not off.empty:
        o = off.iloc[0]
        st.markdown(
            f"**FPI vs DII equity flows** (trade-date aligned): {int(o['n_obs'])} "
            "overlapping sessions."
        )
        if pd.notna(o.get("status")):
            st.warning(str(o["status"]) + ". DII history accumulates with each daily run.")
        st.dataframe(off.drop(columns=[c for c in ("status",) if c in off]).T, width="stretch")
        if joined is not None and len(joined) > 3:
            fig = go.Figure(go.Scatter(x=joined["fpi"], y=joined["dii"], mode="markers"))
            charts.base_layout(
                fig, "Daily DII vs FPI equity flow", "DII (US$ mn)", "FPI (US$ mn)", 320, False
            )
            ui.chart(fig, "offset")
    ui.note(
        "Offset ratio = −DII/FPI on FPI outflow days (1 = fully absorbed). Association "
        "only: domestic flows have their own drivers (SIP inflows, insurance premia)."
    )

# ------------------------------------------------------------------------------ reference / RBI
with tabs[6]:
    ref = A.derived(P, "reference_rates")
    chk = A.derived(P, "reference_check")
    fxi = A.derived(P, "rbi_intervention")
    if ref is not None and not ref.empty:
        r2 = ref.set_index(pd.to_datetime(ref["date"]))
        ui.chart(
            charts.lines(
                r2,
                "USD/INR reference rate on NSE futures expiry dates",
                "INR per USD",
                ["reference_rate"],
                {"reference_rate": "reference rate"},
                height=300,
                hover_fmt=".4f",
            ),
            "ref",
        )
        ui.note(
            "NSE USDINR futures settle at expiry against the reference rate, so each "
            "contract's settlement price on its own expiry date is that day's rate."
        )
        if chk is not None and not chk.empty:
            st.markdown(
                f"**Independent check against NSDL**: on {len(chk)} dates the next "
                "session's NSDL conversion rate equals the derived reference rate "
                f"within {chk['diff_paise'].abs().max():.2f} paise."
            )
            st.dataframe(chk, hide_index=True, width="stretch")
    if fxi is None or fxi.empty:
        st.info(
            "RBI intervention data not loaded. RBI publishes monthly purchases/sales of "
            "US dollars in the RBI Bulletin (and DBIE); the table is behind a page "
            "postback, so import it from the official file as "
            "data/raw/rbi/manual/inbox/rbi_fx_intervention__<name>.csv (columns: month, "
            "purchase_usd_mn, sale_usd_mn, net_usd_mn[, net_forward_outstanding_usd_mn])."
        )
    else:
        ui.chart(
            charts.bars(
                [f"{pd.Timestamp(i):%b-%y}" for i in fxi.index],
                fxi["net_usd_mn"],
                "RBI net FX purchase (+) / sale (−)",
                "US$ mn",
                hover_fmt=",.0f",
            ),
            "fxi",
        )
        st.dataframe(fxi, width="stretch")

# ------------------------------------------------------------------------------ regimes
with tabs[7]:
    reg = A.derived(P, "regimes")
    summ = A.derived(P, "regime_summary")
    trans = A.derived(P, "regime_transitions")
    if reg is None or reg.empty:
        status = A.derived(P, "regime_status")
        st.info(status["status"].iloc[0] if status is not None else "Regimes not built.")
    else:
        r = reg.dropna(subset=["regime"])
        fig = go.Figure()
        for name, g in r.groupby("trend"):
            fig.add_trace(
                go.Scatter(
                    x=g.index, y=g["spot"], mode="markers", name=str(name), marker={"size": 5}
                )
            )
        charts.base_layout(
            fig,
            "USD/INR coloured by trend regime (thresholds from past data only)",
            "INR per USD",
            None,
            340,
        )
        ui.chart(fig, "reg")
        st.dataframe(summ.round(3), hide_index=True, width="stretch")
        if trans is not None and not trans.empty:
            st.markdown(
                "**Trend-regime transition probabilities** (row = today, column = next session)"
            )
            st.dataframe(trans, hide_index=True, width="stretch")
        ui.note(
            "Each day is classified against expanding-window terciles of data strictly "
            "before it (minimum 60 sessions), so labels never use future information. The "
            "next-5-session change by regime is an ex-post description, not a forecast."
        )
