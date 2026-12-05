# USD/INR Flow Monitor

USD/INR spot, futures-implied forward premia, covered-interest-parity checks and NSDL FPI flows, without look-ahead bias or causal over-claiming.

![preview](reports/charts/usdinr.png)

## Features
* USD/INR from three official sources side by side (NSE underlying, CCIL interbank, NSDL conversion rate)
* Futures-implied forward premium curve (traded contracts only) and history; CIP-implied USD rates
* NSDL FPI flows by category/route (daily) and 2026 monthly flows
* Flow–FX association with trade-date alignment (NSDL date T covers trades to T−1), Newey-West errors, cross-correlations, explicit minimum sample
* NSDL DII ingestion and FPI–DII flow-offset analysis
* Reference-rate history from expiring USDINR futures, validated against NSDL; FBIL manual import
* RBI monthly FX intervention (manual import of the Bulletin table)
* Macro regimes (trend × volatility × carry) with no look-ahead

Measured results, regenerated on every build: [docs/RESEARCH_NOTE.md](docs/RESEARCH_NOTE.md).

## Data sources

| Dataset | What | Access |
|---|---|---|
| `nse_cd_bhavcopy` | NSE currency-derivatives UDiFF bhavcopy | automated, daily archive |
| `ccil_spot_usdinr` | CCIL interbank USD/INR | automated (latest 2 dates) |
| `ccil_money_market / ccil_tenor_yields` | INR rates for CIP | automated snapshots |
| `nsdl_fpi_daily` | NSDL FPI daily trends (current month) | automated; archive pages via manual import |
| `nsdl_fpi_yearwise` | NSDL monthly FPI net investment (current year) | automated |
| `fbil_*` | FBIL reference rate / forward premia | manual only (registration + reCAPTCHA) |

Automated fetching is limited to public files and pages that need no login, captcha or
client-side decryption, throttled to one request per second per host. Everything else goes
through manual import (below). Raw and processed data are **not** in this repository. Source
terms restrict redistribution (CCIL: no commercial use without written permission). The
scripts re-download everything. See [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).

## Install

Requires Python ≥ 3.11 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync                      # creates .venv from uv.lock
```

## Run

```bash
uv run python scripts/ingest.py --all          # download official data (history window in config/settings.toml)
uv run python scripts/build_reports.py         # derived datasets, charts, research note
uv run streamlit run app.py                    # dashboard
```

Useful variants:

```bash
uv run python scripts/ingest.py --snapshots                     # only the current official pages
uv run python scripts/ingest.py --nse nse_cd_bhavcopy --start 2026-11-01
uv run python scripts/ingest.py --import-dir <folder> --nse nse_cd_bhavcopy   # official NSE files you already have
uv run python scripts/ingest.py --manual                        # files in data/raw/<source>/manual/inbox/
```

Manual import: save the official file as `data/raw/<source>/manual/inbox/<dataset>__<name>.<ext>`
(for example `ccil_spot_usdinr__2026.xlsx`, `nsdl_fpi_daily__2026-10-15.html`, `fbil_refrate__oct.csv`)
and run `--manual`. Files are copied into the immutable raw store; re-running is a no-op.

## Quality gates

```bash
uv run pytest            # unit + integration tests on synthetic fixtures (no network)
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

## Configuration

`config/settings.toml` (sources, history windows, thresholds). Environment variables override
runtime keys: see `.env.example` (`USDINR_DATA_DIR`, `USDINR_LOG_LEVEL`, `USDINR_LOG_FORMAT`,
`USDINR_HTTP_TIMEOUT_S`, `USDINR_HTTP_MIN_INTERVAL_S`, `USDINR_HTTP_MAX_RETRIES`, `USDINR_REPO_ROOT`).

## Repository layout

```
src/usdinr_flows/   config · logging · calendars · storage · validation · data (sources, loaders, ingest) ·
                analytics · visualization · pipeline
app.py          Streamlit dashboard (layout only)
scripts/        ingest.py · build_reports.py · report_outputs.py
tests/          unit · integration · fixtures (synthetic, generated in memory)
docs/           METHODOLOGY · DATA_DICTIONARY · DATA_SOURCES · ARCHITECTURE · RESEARCH_NOTE · INTERVIEW_GUIDE
reports/        generated charts, CSV tables, research note
design/         presentation layer: web deck, one-pager and dashboard concept (build_design.py)
data/           raw/ processed/ reference/   (contents git-ignored)

```

## Presentation design

`design/` adds a presentation layer in the same navy and blue palette as the dashboard.
`python design/build_design.py` regenerates it from the committed `reports/` outputs (spot, forward curve, monthly FPI flows and the research note); it fetches nothing and changes no data.

- `design/slides/project/`: a 7-slide web deck (one HTML file per slide plus a shared `deck.css`)
- `design/canvas/project/`: a one-pager (`Main.dc.html`) and a dashboard concept (`Dashboard.dc.html`)

Every figure is a measured result from official data to 2026-11-27; associations are not causal claims.

| One-pager | Deck |
|---|---|
| ![One-pager](design/preview/one_pager.png) | ![Deck slides](design/preview/deck_slides_1.png) |

## Limitations

End-of-day official data only (no intraday, no bid/ask). Snapshot sources give short histories
until daily runs accumulate or manual exports are imported. Not investment advice; model
residuals are not trade recommendations.

## Data use

Non-commercial research. Data © the respective publishers (NSE, CCIL, RBI, NSDL, FBIL).
