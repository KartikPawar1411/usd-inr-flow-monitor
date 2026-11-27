"""SYNTHETIC TEST FIXTURES — never market data.

Every generator here produces bytes in the *layout* of an official source file, with values
computed from known parameters so tests can check that parsers and analytics recover them.
They are generated on the fly inside tests (nothing is written to ``data/``), and every row
loaded from them carries ``source = "SYNTHETIC_TEST_FIXTURE"``.
"""

from __future__ import annotations

import io
import zipfile
from datetime import date, timedelta

MARKER = "SYNTHETIC TEST FIXTURE - NOT MARKET DATA"

UDIFF_HEADER = (
    "TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,XpryDt,"
    "FininstrmActlXpryDt,StrkPric,OptnTp,FinInstrmNm,OpnPric,HghPric,LwPric,ClsPric,LastPric,"
    "PrvsClsgPric,UndrlygPric,SttlmPric,OpnIntrst,ChngInOpnIntrst,TtlTradgVol,TtlTrfVal,"
    "TtlNbOfTxsExctd,SsnId,NewBrdLotQty,Rmks,Rsvd1,Rsvd2,Rsvd3,Rsvd4"
)

#: Known parameters used to generate the synthetic option chain.
SPOT = 20000.0
CARRY = 0.05  # forward = spot * exp(CARRY * T)
RATE = 0.06  # discount rate used to price the fixtures
LOT = 50


def _zip(name: str, text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(name, text)
    return buf.getvalue()


def cd_bhavcopy(trade_date: date, spot: float = 85.0) -> bytes:
    td = trade_date.isoformat()
    rows = []
    for i, days in enumerate((5, 33, 61, 92)):
        exp = trade_date + timedelta(days=days)
        F = spot * (1 + 0.02 * days / 365)
        vol = 0 if i == 0 else 1000
        rows.append(
            f"{td},{td},CD,NSE,CDF,{i},,USDINR,,{exp},{exp},,,USDINRFUT,0,0,0,"
            f"{F:.4f},{F:.4f},{F:.4f},{spot:.4f},{F:.4f},1000,0,{vol},1,1,F1,1,,,,,"
        )
    return _zip(f"SYNTHETIC_CD_{trade_date:%Y%m%d}.csv", "\n".join([UDIFF_HEADER, *rows]) + "\n")


def _html_table(header: list[str], rows: list[list[str]]) -> str:
    th = "".join(f"<th>{h}</th>" for h in header)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{th}</tr>{body}</table>"


def _page(inner: str) -> bytes:
    return f"<!doctype html><html><body><!-- {MARKER} -->{inner}</body></html>".encode()


#: Synthetic NSS parameters (percent / years).
NSS = {"beta0": 7.0, "beta1": -1.5, "beta2": 2.0, "beta3": 1.0, "tau1": 5.0, "tau2": 1.5}


def ccil_tenor(d: date) -> bytes:
    ds = f"{d.isoformat()} 00:00:00.0"
    mat = (d + timedelta(days=91)).strftime("%d/%m/%Y")
    rows = [
        [ds, "91D", f"91 DTB ({mat})", "5.9000"],
        [ds, "9Y-10Y", f"7.00% GS {d.year + 10}", "7.1000"],
        [ds, "10Y", f"7.50% SYNTHETICSTATE SGS {d.year + 10}", "7.5500"],
    ]
    return _page(_html_table(["Date", "Tenor Bucket", "Security", "YTM (%)"], rows))


def ccil_money_market(d: date) -> bytes:
    ds = f"{d.isoformat()} 00:00:00.0"
    rows = [
        ["1", ds, "Call", "5.5", "5.6", "5.4", "5.5", "5.5000", "10000.00"],
        ["2", ds, "TREP", "5.4", "5.5", "5.3", "5.4", "5.4000", "500000.00"],
    ]
    return _page(
        _html_table(
            [
                "SR NO",
                "Date",
                "Type",
                "Open",
                "High",
                "Low",
                "Last Trade",
                "Wtd Avg",
                "Volume('Cr.)",
            ],
            rows,
        )
    )


def ccil_spot(d: date) -> bytes:
    ds = f"{d.isoformat()} 00:00:00.0"
    return _page(
        _html_table(
            ["Date", "Rate", "High", "Low", "Volatility"],
            [[ds, "85.0000", "85.2", "84.8", "0.1000"]],
        )
    )


def nsdl_daily(d: date) -> bytes:
    ds = d.strftime("%d-%b-%Y")
    hdr = (
        "<tr><td>Reporting Date</td><td>Debt/Debt-VRR/Equity/Hybrid</td>"
        "<td>Investment Route</td><td>Gross Purchases(Rs. Crore)</td>"
        "<td>Gross Sales (Rs. Crore)</td><td>Net Investment (Rs. Crore)</td>"
        "<td>Net Investment US($) million</td><td>Conversion (1 USD TO INR)*</td></tr>"
    )
    rows = [
        f"<tr><td>{ds}</td><td>Equity</td><td>Stock Exchange</td><td>1000.00</td><td>400.00</td>"
        "<td>600.00</td><td>70.59</td><td>Rs.85.0000</td></tr>",
        "<tr><td>Primary market &amp; others</td><td>100.00</td><td>0.00</td><td>100.00</td>"
        "<td>11.76</td></tr>",
        "<tr><td>Sub-total</td><td>1100.00</td><td>400.00</td><td>700.00</td><td>82.35</td></tr>",
        "<tr><td>Debt-General Limit</td><td>Stock Exchange</td><td>50.00</td><td>150.00</td>"
        "<td>(100.00)</td><td>(11.76)</td></tr>",
        "<tr><td>Sub-total</td><td>50.00</td><td>150.00</td><td>(100.00)</td><td>(11.76)</td></tr>",
        "<tr><td>Total</td><td>1150.00</td><td>550.00</td><td>600.00</td><td>70.59</td></tr>",
    ]
    return _page(f"<table>{hdr}{''.join(rows)}</table>")
