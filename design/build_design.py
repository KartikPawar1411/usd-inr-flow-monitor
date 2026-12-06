"""Build the web slide deck and the one-pager / dashboard canvas from the committed outputs in reports/.

    python design/build_design.py        (from the repository root, after scripts/build_reports.py)

Standard library only. Every figure is read from reports/*.csv or from the generated research note;
nothing is typed in by hand.
"""
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "design"))

import corp_kit as K  # noqa: E402

REP = ROOT / "reports"
NOTE = (REP / "RESEARCH_NOTE.md").read_text(encoding="utf-8")


def rows(name):
    with open(REP / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def grab(pattern):
    m = re.search(pattern, NOTE, re.S)
    assert m, f"research note no longer matches: {pattern}"
    return m.groups()


def md_table(first_header):
    lines = NOTE[NOTE.index(f"| {first_header} |"):].splitlines()[2:]
    body = []
    for ln in lines:
        if not ln.startswith("|"):
            break
        body.append([c.strip() for c in ln.strip("|").split("|")])
    assert body, f"table '{first_header}' is empty"
    return body


spot = rows("usdinr_spot.csv")
fwd = rows("forward_curve.csv")
fpi = rows("fpi_monthly.csv")
last = spot[-1]
asof = last["observation_date"]
ytd, ytd_base = grab(r"\(([+-][\d.]+%) in USD/INR from ([\d.]+)\)")
eq_total, eq_days = grab(r"Equity: \+US\$([\d,]+) mn over (\d+) reporting dates")
debt = grab(r"Debt \(general \+ VRR \+ FAR\): \+US\$([\d,]+) mn")[0]
corr, corr_n = grab(r"USD/INR log change: (-?[\d.]+) over (\d+) sessions")
dii = grab(r"DII equity ([+−-]US\$[\d,]+ mn)")[0]
cip = [(s, r, t, d, p, u) for s, r, t, d, p, u in re.findall(
    r"\* (CCIL\.[\w.]+) \(([\d.]+%), (\d+)-day tenor\) with the (\d+)-day future \(premium ([\d.]+)% p\.a\.\): CIP-implied USD rate ([\d.]+%)", NOTE)]
assert cip, "CIP lines missing from the research note"
regimes = md_table("Regime")
MON = {f"{m:02d}": n for m, n in zip(range(1, 13), "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
mlab = lambda d: f"{MON[d[5:7]]} {d[2:4]}"  # noqa: E731
FOOT = f"NSE currency-derivatives bhavcopies, CCIL, NSDL · data to {asof} · measured results, not forecasts"

fwd_rows = [[r["expiry_date"], f"{float(r['days']):.0f}", f"{float(r['settlement_price']):.4f}", f"{float(r['premium_pct_pa']):.2f}%",
             f"{float(r['premium_paise']):.1f}", f"{int(float(r['volume_contracts'])):,}"] for r in fwd]
fpi_bars = [(mlab(r["observation_date"]), float(r["equity"]), f"{'+' if float(r['equity']) >= 0 else '−'}₹{abs(float(r['equity'])):,.0f} cr",
             "blue" if float(r["equity"]) >= 0 else "amber") for r in fpi]
cip_rows = [[s.replace("CCIL.", ""), r, f"{t} day{'s' if int(t) != 1 else ''}", f"{d}-day, {p}%", u]
            for s, r, t, d, p, u in sorted(cip, key=lambda c: int(c[2]))]  # shortest tenor first
reg_rows = [[r[0], r[1], r[2], r[3], r[4]] for r in regimes]
f32 = fwd[0]

slides = [
    {"type": "cover", "id": "cover", "eyebrow": "Market monitor · NSE, CCIL and NSDL official data",
     "title": ["USD/INR Flow Monitor", "27 November 2026"],
     "lede": f"USD/INR {float(last['nse_underlying']):.4f}, {ytd} this year; FPIs bought US${eq_total} mn of Indian equity over {eq_days} reporting dates",
     "tag": "Measured results from official data; associations are not causal claims"},
    {"type": "kpi", "id": "summary", "eyebrow": "Spot and volatility", "title": f"The rupee is {ytd.lstrip('+')} weaker against the dollar this year",
     "cards": [("USD/INR, NSE underlying", f"{float(last['nse_underlying']):.4f}", f"CCIL {float(last['ccil_spot']):.4f} · NSDL {float(last['nsdl_conversion']):.4f}"),
               ("Year to date", ytd, f"from {ytd_base}"),
               ("Realised vol, 21 days", f"{float(last['rv21_pct']):.2f}%", f"63 days {float(last['rv63_pct']):.2f}% p.a."),
               ("32-day forward premium", f"{float(f32['premium_pct_pa']):.2f}%", f"p.a. · {float(f32['premium_paise']):.1f} paise")],
     "points": ["Three official USD/INR sources sit side by side: NSE underlying, CCIL interbank and the NSDL conversion rate.",
                "Rolling statistics are trailing; anything forward-looking is labelled ex post."]},
    {"type": "table", "id": "forwards", "eyebrow": "Futures-implied forward premia", "title": f"Premia of {min(float(r['premium_pct_pa']) for r in fwd):.2f}–{max(float(r['premium_pct_pa']) for r in fwd):.2f}% p.a. on traded contracts",
     "header": ["Expiry", "Days", "Settlement", "Premium p.a.", "Paise", "Volume"], "widths": [20, 10, 18, 18, 14, 20], "hl": 0, "rows": fwd_rows,
     "points": [f"Traded contracts only; {fwd[0]['n_excluded_untraded']} untraded contracts are excluded.",
                "Exchange settlement prices, not interbank forward quotes (FBIL premia need registration)."]},
    {"type": "table", "id": "cip", "eyebrow": "Covered interest parity check", "title": "CIP-implied USD rates sit well below any USD money-market rate",
     "header": ["INR rate (CCIL)", "Rate", "Tenor", "Future used", "CIP-implied USD rate"], "widths": [28, 12, 14, 22, 24], "rows": cip_rows,
     "points": ["The USD rate at which parity would hold exactly, given each INR rate; tenor mismatches are shown.",
                "A measured deviation, consistent with onshore demand for forward cover; not a free trade."]},
    {"type": "bars", "id": "fpi", "eyebrow": "NSDL FPI equity net investment, 2026", "title": f"FPIs sold Indian equity in {sum(float(r['equity']) < 0 for r in fpi)} of {len(fpi)} months",
     "rows": fpi_bars, "kind": "tight", "note": f"₹ crore; light bars = net selling, darker bars = net buying. In the {eq_days} November reporting dates equity inflows were +US${eq_total} mn and debt +US${debt} mn."},
    {"type": "table", "id": "regimes", "eyebrow": "Macro regimes · expanding-window thresholds", "title": "Rupee regimes by trend, volatility and carry",
     "header": ["Regime", "Sessions", "Avg RV21 %", "Avg premium % p.a.", "Next-5d USD/INR % (ex post)"], "widths": [34, 12, 16, 18, 20], "rows": reg_rows,
     "points": [f"Contemporaneous correlation of daily FPI equity flow with the USD/INR log change: {corr} over {corr_n} sessions; the HAC regression needs 30.",
                "Descriptive only; the next-5-session column uses future data by construction."]},
    {"type": "points", "id": "method", "dark": True, "eyebrow": "Method and caveats", "title": "Official data, no look-ahead, no causal claims",
     "points": ["Every observation carries its source, file hash, publication and retrieval time.",
                "NSDL date T covers trades to T−1, so flows are re-dated to the trade date before any comparison.",
                "NSDL's public daily table covers only the current month, so the flow sample is short.",
                f"NSDL-reported DII equity on {asof}: {dii}; the FPI–DII offset regression needs 30 overlapping days.",
                "Raw and processed data are not redistributed; the scripts re-download everything."]},
]
K.deck(ROOT / "design" / "slides", "USD/INR Flow Monitor - 27 November 2026", slides, FOOT,
       [("Spot", "cover"), ("Forwards and CIP", "forwards"), ("Flows", "fpi"), ("Regimes and method", "regimes")])

kp = [("USD/INR", f"{float(last['nse_underlying']):.4f}", "NSE underlying"), ("YTD", ytd, f"from {ytd_base}"),
      ("RV 21d", f"{float(last['rv21_pct']):.2f}%", "annualised"), ("32d premium", f"{float(f32['premium_pct_pa']):.2f}%", "p.a., traded future"),
      ("FPI equity, Nov", f"+US${eq_total} mn", f"{eq_days} reporting dates")]
onepager = {"page_title": "USD/INR monitor one-pager", "h": 800, "board": "Market one-pager", "eyebrow": "Market monitor · NSE, CCIL, NSDL",
            "title": f"USD/INR {float(last['nse_underlying']):.4f}: rupee {ytd.lstrip('+')} weaker this year",
            "subline": f"Data to {asof} · official sources · measured, not forecast",
            "rec_title": "Reading the data", "rec_lines": [("Flows:", "associations, not causal claims"), ("Forwards:", "traded futures, not interbank quotes")],
            "kpis": kp,
            "left": [{"title": "Forward premia, traded futures", "table": (["Expiry", "Days", "Premium", "Paise"], [[r[0], r[1], r[3], r[4]] for r in fwd_rows])},
                     {"title": "CIP-implied USD rate", "table": (["INR rate", "Tenor", "USD rate"], [[r[0], r[2], r[4]] for r in cip_rows])}],
            "right": [{"title": "FPI equity net investment, 2026, ₹ cr", "bars": [(lab, x, d) for lab, x, d, _ in fpi_bars]}],
            "risks_title": "Regimes, sessions in each",
            "risks": [(r[0], r[1], f"avg RV21 {r[2]}%") for r in regimes[:4]],
            "boxes": [("Sources", "NSE currency-derivatives bhavcopies, CCIL spot and money market, NSDL FPI and DII flows"),
                      ("Caveats", "Short NSDL flow sample; CIP rates are derived and sensitive to the INR rate chosen")],
            "foot": FOOT}
months = sorted({r["observation_date"][:7] for r in spot})
me = [next(r for r in reversed(spot) if r["observation_date"][:7] == m and r["rv21_pct"]) for m in months if any(r["observation_date"][:7] == m and r["rv21_pct"] for r in spot)]
dash = {"page_title": "USD/INR monitor dashboard concept", "h": 1190, "board": "Monitor dashboard concept", "brand": "USD/INR Flow Monitor", "tag": "Official data",
        "toggles": ["Spot", "Forwards", "Flows"], "toggle_label": "View",
        "nav": ["Overview", "Spot sources", "Forward curve", "CIP", "FPI daily", "FPI monthly", "DII", "Regimes", "Data health"],
        "side_note": ("Coverage", f"{len(spot)} sessions", f"NSE underlying {spot[0]['observation_date']} to {asof}"),
        "title": "Overview", "subline": f"USD/INR spot, forward premia and NSDL flows · data to {asof}",
        "alert": ("Flow sample is short.", f"Correlation {corr} over {corr_n} sessions; the HAC regression waits for 30."),
        "kpis": [("USD/INR", f"{float(last['nse_underlying']):.4f}", "NSE underlying"), ("YTD", ytd, "USD/INR change"),
                 ("RV 21d", f"{float(last['rv21_pct']):.2f}%", "annualised"), ("RV 63d", f"{float(last['rv63_pct']):.2f}%", "annualised"),
                 ("32d premium", f"{float(f32['premium_pct_pa']):.2f}%", "p.a."), ("FPI equity", f"+{eq_total}", "US$ mn, November")],
        "chart": {"title": "21-day realised volatility, month end", "sub": "% p.a. · NSE underlying, trailing window",
                  "labels": [mlab(r["observation_date"]) for r in me], "ticks": [mlab(me[0]["observation_date"]), mlab(me[len(me) // 2]["observation_date"]), mlab(me[-1]["observation_date"])],
                  "series": [("RV 21d", [float(r["rv21_pct"]) for r in me], K.BLUE)]},
        "rows": [[{"title": "Forward premia, traded futures", "table": (["Expiry", "Days", "Premium", "Volume"], [[r[0], r[1], r[3], r[5]] for r in fwd_rows])},
                  {"title": "FPI equity net investment, ₹ cr", "bars": [(lab, x, d) for lab, x, d, _ in fpi_bars]}],
                 [{"title": "Macro regimes", "table": (["Regime", "Sessions", "Next 5d %"], [[r[0], r[1], r[4]] for r in regimes])},
                  {"title": "CIP-implied USD rate", "table": (["INR rate", "Tenor", "USD rate"], [[r[0], r[2], r[4]] for r in cip_rows])}]],
        "foot": FOOT}
K.canvas(ROOT / "design" / "canvas", "USD/INR Flow Monitor - One-Pager and Dashboard Design", onepager, dash)
print("built")
