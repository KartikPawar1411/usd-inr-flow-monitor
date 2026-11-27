# Architecture — usd-inr-flow-monitor

```
official sources ──► ingestion ──► data/raw/<source>/<dataset>/<year>/<date>__<sha12>__<name>   (immutable)
 (NSE currency-derivatives bhavcopy, CCIL spot / money market / T-Bill yields, NSDL FPI daily & monthly)        + raw_files manifest, fetch_log (ok / not_published / error)
                 ──► validation ──► validation_log (error blocks the load; warning/info surfaced)
                 ──► normalisation ──► observations (DuckDB, provenance + vintages) and Parquet panels
                 ──► analytics (pure functions) ──► pipeline ──► data/processed/derived/*.parquet
                 ──► app.py (Streamlit, layout only) and scripts/report_outputs.py (reports/)
```

| Module | Responsibility |
|---|---|
| `usdinr_flows.data` | polite HTTP client, source parsers (pure bytes → DataFrame), loaders, ingestion, manual and local-folder import |
| `usdinr_flows.validation` | checks returning `Issue`s; never mutate data |
| `usdinr_flows.calendars` | IST timestamps, evidence-based trading calendar, ACT/365 |
| `usdinr_flows.storage` | immutable raw store, DuckDB observation store (idempotent upserts, vintages, as-of queries), Parquet panels, derived datasets, synthetic-data guard |
| `usdinr_flows.analytics` | fx (futures curve, CIP, flow alignment, HAC regression, cross-correlation), timeseries |
| `usdinr_flows.visualization` | Plotly house style, unit-explicit formatting, shared Streamlit components |
| `usdinr_flows.pipeline` | store → derived datasets: spot, fwd_curve, fwd_history, cip, fpi_daily, fpi_monthly, flows_by_trade_date, association, xcorr |

## Design decisions

1. Raw files are content-addressed and immutable; identical bytes → identical path (idempotent).
2. Observations are append-only with vintages; `observations(as_of=…)` gives point-in-time views.
3. Instrument-level data lives in per-trade-date Parquet partitions indexed in DuckDB.
4. The trading calendar is observed: weekdays where NSE returned 404 are `not_published`.
5. Parsers are pure, so download, manual import, `--import-dir` and `--reprocess` produce
   identical rows from identical bytes.
6. Schema drift fails loudly (`SchemaChangedError`, `ParseError`); other dates continue.
7. Synthetic fixtures are generated in memory, tagged `SYNTHETIC_TEST_FIXTURE` end to end and
   refused by the dashboard guard.
8. DuckDB allows one writer: ingestion/build hold the write connection, the dashboard reads.

## Storage schema (DuckDB `data/processed/market.duckdb`)

`raw_files`, `fetch_log`, `series`, `observations` (PK series_id, observation_date, source,
vintage), `panel_partitions`, `validation_log` — columns documented in docs/DATA_DICTIONARY.md.
