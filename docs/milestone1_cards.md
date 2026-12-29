# Milestone 1: data layer. Task cards (draft for review)

Goal: one clean, trusted symbol-day, then one week for all three symbols.

Gate (from the plan):
1. Row counts match the raw files.
2. C++ and Python compute the same checksum for a day.
3. A corrupted test file is rejected with a clear reason.

Status: ACCEPTED on 2026-12-29 (all seven decisions M1-a to M1-g taken as recommended). Cards are built one at a time. Done so far: 1.1 (awaiting the user's review of its worked examples), 1.2, 1.3 and 1.4. Per the plan's loop, correct this plan before any code is written. Items marked **YOU** are yours to write or decide, because the plan reserves them for you.

## What the consulting code gives us (read on 2026-12-29)

Source: `Statistical Consulting/project/binance-mm/src/`. Reuse the logic, not the files.

| Piece | Where | Use in milestone 1 |
| --- | --- | --- |
| Integrity checks per coin-day (out of order, outside the day, duplicate IDs, bad price or quantity, ID jumps, crossed, locked, zero size, repeated `update_id`, publish lag, coverage, gaps over 60 s) | `step0_build.py`, `process_day` | The list of checks for card 1.3 |
| Reading one Parquet row group at a time into preallocated arrays | `step0_build.py`, `load_quotes` | Memory-safe reading of 2.4 GB-class ETH days |
| CSV with or without a header, millisecond or microsecond stamps | `step0_build.py`, `_read_zip`, `_to_ms` | Converting the December 2023 zips (those CSVs have a header, and the trades file has no `ts`) |
| Per-day logs for all 270 coin-days: raw row counts, ID jumps, lag, gaps, tick, one-tick share | `derived/logs/integrity/*.csv` | An independent check on our row counts and quality numbers for Jan to Mar |
| Trade-quote alignment per day: correct-side rate on the transaction clock 99.6% on average, on the event clock 98.7%, best clock offset 0 ms on every day | `derived/logs/alignment/*.csv` | Confirms decision D3 on all 270 days, not just my 12 |

Two things to carry into the checks:
- The consulting logs report up to 18.7 million quotes out of order per day on `transaction_time` (raw file order). The current `parquet_all` files are sorted and show none. So the December zips, which are raw order, need an explicit sort, and the quality report must count the out-of-order rows before sorting.
- Trade-ID gaps run at about 100 to 250 jumps a day on average, up to about 8,000 on a stormy day. The check should log them, not fail on them.

## Decisions (all accepted as recommended)

| # | Question | Decision |
| --- | --- | --- |
| M1-a | Where does the converted data live? | `data/` in the repo folder (already gitignored), laid out `data/{trades,quotes}/<SYMBOL>/<date>.parquet`. Keep `parquet_all/` untouched as the source |
| M1-b | Convert Jan to Mar from `parquet_all`, or from the raw zips in the consulting folder? | From `parquet_all` for the conversion, and compare row counts with the raw zips for the gate. The zips are the "raw files" the gate refers to |
| M1-c | Which week for the all-symbols run? | 15 to 21 Jan 2024. It is in the training split, avoids the 3 Jan outage and the 9 to 11 Jan news days, and includes a weekend |
| M1-d | Arrow in C++ (vcpkg `arrow` with `parquet` and `zstd`) | Yes. It is the plan's choice. Add a line to `docs/decisions.md`. Expect a long first build |
| M1-e | Checksum definition | FNV-1a, 64-bit, over the little-endian bytes of each integer column in a fixed column order, then row by row within the file. Simple enough to write in both languages with no library |
| M1-f | Output compression | zstd, level 3 |
| M1-g | Does the December 2023 holdout get the same sealing as the test split? | Yes. Row counts, quality reports and hashes only, until the milestone 8 tag exists. Added to `AGENTS.md` |

## Output schema (proposed)

Integers only. Prices in ticks, quantities in lots (spec D4). Tick and lot sizes come from one table per symbol.

`quotes`: `update_id` int64, `bid_ticks` int64, `bid_lots` int64, `ask_ticks` int64, `ask_lots` int64, `txn_ms` int64, `event_ms` int64.

`trades`: `id` int64, `price_ticks` int64, `qty_lots` int64, `time_ms` int64, `buyer_is_maker` bool.

Dropped from the source: `quote_qty` (it equals price times quantity), and `ts` (a duplicate of `event_ms` or `time_ms`).

Row order: quotes by (`txn_ms`, `update_id`), trades by (`time_ms`, `id`), as spec D5 says. The rows are not filtered or repaired. Bad rows are counted in the report and kept.

## Cards

Each card is one agent session. Tests first, then code. Each ends with the exact commands and output.

**1.1 Fixed-point conversion. DONE 2026-12-29.** Files: `pipeline/common/fixedpoint.py`, `pipeline/common/symbols.py`, `tests/python/test_fixedpoint.py` (25 tests).
- Inputs: float price or quantity, tick or lot size. Output: int64.
- Must reject a value that is not on the grid, with the value and the grid in the message.
- Must pass: tests for exact values, values like 0.1 + 0.2 that are off by float error but on the grid, a value off the grid, negative, zero and huge values.
- Must not: round silently. The tolerance is 1e-6 of a tick or lot.
- **YOU:** review the worked examples in the test before it is trusted.

**1.2 Convert one LINKUSDT day (2024-02-14). DONE 2026-12-29.** Files: `pipeline/common/schema.py`, `pipeline/convert/convert_day.py`, `pipeline/convert/verify.py`, `tests/python/test_convert_day.py` (27 tests). Run: `python -m pipeline.convert.convert_day --symbol LINKUSDT --date 2024-02-14`. The source must already be sorted (spec D5). The December raw zips are not, so card 1.8 adds a sort path.
- Reads `parquet_all`, writes the schema above to `data/`.
- Must pass: row count in equals row count out, for trades and quotes. Round-trip: converting the integers back to floats reproduces the source columns exactly.
- Evidence: counts printed next to the source Parquet metadata.

**1.3 Quality report. DONE 2026-12-29.** Files: `pipeline/quality/{counts,metrics,report}.py`, `tests/python/test_quality_report.py` (24 tests). Run: `python -m pipeline.quality.report --symbol LINKUSDT --date 2024-02-14 --data data` (writes `data/reports/<kind>/<symbol>/<date>.json`, exits 1 on a rejection). Severity is the `RULES` table in `report.py`.
- One JSON report per file: counts and the checks in the table above, plus the spec checks (tick grid, crossed or locked, timestamp order, gaps over 30 s, quote lag over 1 s with the share by hour, funding-time lag).
- Reports are descriptive. They never change the data.
- Must pass: on the card 1.2 day, the numbers equal the consulting `integrity` log for that day, where both measure the same thing.
- **YOU:** decide, for each check, whether a failure rejects the file or only warns. I propose: reject on wrong row count, crossed book, off-grid price, unreadable file or wrong schema. Warn on ID jumps, gaps and lag.

**1.4 Corrupted-file tests. DONE 2026-12-29.** Files: `pipeline/ingest.py` (convert, verify, quality report, one verdict), small edits to `convert_day.py` and `fixedpoint.py` (reason codes, clean error for unreadable sources), `tests/python/test_ingest_corruption.py` (17 tests). Run: `python -m pipeline.ingest --symbol LINKUSDT --date 2024-02-14 --src parquet_all --out data`. Gate item 3 is met.
- Build bad files inside the test's temporary folder, not in `tests/fixtures/`: truncated file, wrong schema, a crossed quote, an off-grid price, rows out of order, a row-count mismatch against a stated count.
- Must pass: each is rejected with a distinct, readable reason, and a clean file is accepted.

**1.5 Checksum, Python and C++.**
- Define the checksum in `docs/spec.md` first (see M1-e).
- Python implementation, then a C++ reader through Arrow with the same output.
- Must pass: both give the same 64-bit value for the card 1.2 day (trades and quotes), and for a tiny file with a hand-computed value.
- **YOU:** work out the tiny file's expected checksum by hand, before the code exists.
- Needs M1-d. Keep the C++ outside `cpp/stats`.

**1.6 Look at the data.**
- Plots for the card 1.2 day: spread in ticks by hour, quote rate by hour, trade volume by hour (New York hour on the axis, spec decision).
- I look at them and write down anything strange. This is for understanding, not a gate.

**1.7 One week, three symbols.**
- Converts 15 to 21 Jan for ETH, LINK and MATIC with reports. Run LINK and MATIC first.
- Must pass: all 126 files convert, every row count matches, the reports match the consulting logs.

**1.8 The December 2023 zips.**
- Reuses the converter on the raw zips (header, raw order, sort needed).
- Only counts, quality reports and hashes are produced. Nothing is plotted or summarised beyond that.
- Not part of the gate. It answers the milestone 0 question of whether those files are complete.

## Order and size

1.1 to 1.4 first (Python only, no new dependency), then 1.5 (needs Arrow), then 1.6 and 1.7, and 1.8 last. Each card is under 300 lines of change.
