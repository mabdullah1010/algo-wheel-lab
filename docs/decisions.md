# Decisions

One entry per decision. IDs match `docs/spec.md`. Dated 2026-12-29 unless noted. Add a reason here before changing anything marked DECIDED.

## Changes from the draft recommendations

| ID | Draft said | Now | Why |
| --- | --- | --- | --- |
| D3, C1 | One clock, `transaction_time`, for everything | Two roles. Matching on `transaction_time`. Decisions and the arrival mid on `event_time` | `transaction_time` is the better match to trades (99.93% side agreement against 99.37% for `ts`), so it is right for fills. But a trader sees a quote only when it is published. Using `transaction_time` for decisions lets an algorithm see quotes about 6 ms early, and more than a second early around funding settlement, so the 50 ms delay would be partly cancelled |
| E1 | Lag threshold untested | 1 s lag and 30 s gap kept, plus a per-hour exclusion report | Measured: quotes lagging by more than 1 s occur in about 3 of 96 slots a day on ordinary days, and they sit exactly at 00:00, 08:00 and 16:00 UTC (funding settlement). The 10-second minimum start offset (O1) keeps most of them out of the order windows, and the report will show whether any concentration remains |
| D4, F3 | "To be confirmed" | Confirmed | Every trade row of all 270 trade files is on its lot grid. Side labels agree with the quotes 99.84 to 99.99% on 12 symbol-days |

## Data and clocks

| ID | Decision | Rejected alternative and why |
| --- | --- | --- |
| D3 | Two clocks as above | One clock: either lets fills use trade-aligned time but decisions peek, or the reverse |
| D5 | Sort rule: timestamp, then `update_id` or trade `id` | Arrival order in the file: not documented |

## Orders

| ID | Decision | Rejected alternative and why |
| --- | --- | --- |
| O1 | Offset uniform on [10 s, 5 min] | Any offset in 5 min: the first slot of a day can precede the first quote |
| O2 | One seeded stream per (symbol, day) | One global stream: breaks independent reruns and the 1-thread versus 8-thread gate |
| O3 | Independent 50/50 side | Balanced per day: adds structure the plan does not ask for |
| O4 | Base units, non-overlapping 10-min windows, New York hour, all training days pooled | Weekday and weekend split: about 13 weekend days per hour is too few |
| O5 | Round to nearest lot, minimum one | Round down: biases sizes low |
| O6 | Cross at the deadline, measure at the last fill | Hard cutoff at 15 minutes: arbitrary, and drops the hardest orders |
| O7 | Analysed set after exclusions, no replacement | Replacement: breaks the seed structure |
| Size | Keep 1, 3, 10%. Label 10% "outside calibration". Report headline results with and without it | Cap at the measured range: would change the study design for a limitation that labelling handles. Revisit if the 10% bucket dominates the conclusions |

## Cost

| ID | Decision | Rejected alternative and why |
| --- | --- | --- |
| C2 | Plain mid | Micro price: needs extra assumptions |
| C3 | Fees as a separate bps term | Fees inside fill prices: contaminates the before-fee result |
| C4 | Track own consumption of displayed size | Ignore it: lets an algorithm take the same liquidity several times |
| C5 | Literal plan rule for the main result, calibrated extra cost as sensitivity | Calibrated cost in the main result: invents numbers before they are calibrated |
| C6 | Maker if filled while resting | Classify by price at fill: a resting order the market moves into is still a maker fill |
| C7 | 128-bit integer sums, double only for output | long double or decimal throughout: slower, harder to compare with Python |

## Fees

| Preset | Maker | Taker | Status |
| --- | --- | --- | --- |
| Zero | 0 bps | 0 bps | Main result |
| Base | 2 bps | 5 bps | Partly confirmed. Binance's fee FAQ uses 0.02% maker and 0.05% taker as its example for Regular users, and a third-party guide gives the same. The early-2024 schedule itself could not be retrieved (the Internet Archive was offline, and its nearest snapshot is from 2025). Treat as an assumption, state it as such, and report results under all three presets |
| Rebate | -0.25 bps | 5 bps | The consulting study found a market maker needs a rebate of about 0.10 to 0.55 bps to break even. The midpoint is used |

## Fills

| ID | Decision | Rejected alternative and why |
| --- | --- | --- |
| F1 | Trades before quotes inside a millisecond | Quotes first: cannot tell a trade-driven size drop from a cancellation |
| F2, F10 | Meet the quote at `t + delay` | Quote at `t`: ignores the delay |
| F3 | Only initiator-side prints reduce the queue | All prints at the price: counts the wrong side |
| F4 | Fill limited to the traded quantity | Whole order on any print: far too fast for large orders |
| F5 | Alpha applied to the drop left after trades | Alpha on the whole drop: counts trades twice |
| F6 | Freeze, then `min(frozen, displayed)` | Reset to full size: more pessimistic than the plan |
| F7 | Queue empty, wait for a print | Fill at once: not credible |
| F8 | Fill at own limit, limited by ask size | Fill at the ask: a resting order is paid its limit |
| F9 | Delay applies to cancels | Instant cancels: gives order-replacing algorithms an edge |
| F11 | Sum same-timestamp, same-side, same-price prints | Per print: same result for one price, so no practical difference |

## Algorithms

| ID | Decision | Rejected alternative and why |
| --- | --- | --- |
| A1 | 1 s decision grid | Every quote: slower and makes algorithms harder to compare |
| A2 | Own symbol, visible events only | All symbols: an extension for later |
| A3 | 60 crossing slices, 10 s apart | Passive TWAP: Passive already covers it |
| A4 | Intra-window volume curve by minute of hour. Measure the gap to TWAP | Whole-day curve rescaled: nearly flat over 10 minutes |
| A5 | Straight-line schedule, repost at new best price, cross when more than one slice behind. Never-repost variant tested | Never repost as the main rule: strands the order far from the market |

## Exclusions

| ID | Decision | Rejected alternative and why |
| --- | --- | --- |
| E1 | 30 s gap, 1 s lag, on whole days 3 Jan, 28 Feb, 8 Mar. 9 Jan and 15 Mar handled by the order rule only | 10 s gap: ordinary days reach 6 s. Excluding 9 Jan and 15 Mar whole: discards good data, and 15 Mar is in the test split. This is decided now, before the test split is opened |
| E2 | Per order, plus the whole days | Drop all three symbols' orders in a slot: discards more for no gain |

## Milestone 0 findings (2026-12-29)

| Topic | Finding | Decision |
| --- | --- | --- |
| Late-2023 quotes | Binance's archive lists contiguous `bookTicker` files for all three symbols from 2023-05-16 to 2024-03-30 (320 days), and 2023 `trades` files from 2023-05. One day (LINK, 2023-12-20) was downloaded: checksum matches, same columns as 2024 (the `trades` CSV has no `ts` column), 2.3M quotes and 641k trades. The consulting write-up calls Jan to Mar 2024 the longest complete stretch, so completeness inside each day still has to be checked | The late-2023 holdout is 1 to 31 Dec 2023, all three symbols. Estimated size: about 8 GB of zips and about 13 GB as Parquet (Parquet is about 1.6 times the zip size). Free disk is 40 GB, so download and convert one day at a time and delete the CSV. Download in milestone 6 to 8, not now. Run the full quality checks on it first. If they fail, use the fallback in the plan |
| Data terms | Binance Vision Dataset Terms v1.1 (21 Dec 2026): CC BY-NC-SA 4.0, derived works carry attribution and the same licence, no redistribution, hosting or resale of datasets or derivative feeds, allowed uses include academic research, non-monetised educational projects and personal backtesting, and the name "Binance" may not imply endorsement | The repository holds no market data. The public site ships aggregated results only. The "Trace an order" page ships pre-rendered images, not the underlying quote or trade series. An interactive series is added only after checking Binance's FAQ or asking data.licensing@binance.com. Everything derived is attributed and labelled CC BY-NC-SA 4.0. See `DATA_NOTICE.txt` |
| Coinbase terms | Coinbase's general Market Data Terms (last updated 6 Feb 2023) cover redistribution and display, and their permissions were not readable in the search results | Read the full page before milestone 10. Until then the live demo shows only derived statistics and nothing is stored or shared |
| Funding-time quote lag | Quotes lagging by more than 500 ms occur only about 2 to 7.5 s after 00:00, 08:00 and 16:00 UTC (funding settlement), on all three symbols, with a worst case near 2 s | The 10 s minimum start offset (O1) clears it. E1 stays as a safety net. The margin on ETH is about 2.5 s, so if the first quality report shows lag beyond 10 s, raise the minimum offset |
| Disk | `parquet_all` is 52.2 GB: trades 5.5, 1.5 and 1.1 GB, quotes 32.3, 5.8 and 6.0 GB for ETH, LINK and MATIC | ETH quotes are 62% of the total, so develop on LINK or MATIC first |
| Python | The system default is 3.14. Python 3.12 is installed and inside the supported range of every tool in the plan | The project uses 3.12 in `.venv` (created with `uv`). `pyproject.toml` requires `>=3.11,<3.13` |
| Toolchain | CMake 3.28, GCC 13.3, GoogleTest through vcpkg manifest mode with a pinned baseline, clang-format 23 and ruff 0.17 | Pinned in `versions.toml`, `vcpkg.json`, `requirements-dev.txt` and `.github/workflows/ci.yml` |
| Pipeline tool versions | Latest on PyPI today: PySpark 4.3.0, Airflow 3.4.1, Spark provider 6.4.0, LightGBM 4.7.0. All meet the plan's minimums (Airflow 2.11, PySpark 4.0, Python 3.11) | Recorded in `versions.toml` as planned, not installed. Install and test them in milestone 6 |
| Sanitizers | The planted heap overflow and planted signed overflow are both caught by the ASan and UBSan build (local run). The clean sanitizer build passes | CI job `planted-bug-must-fail` repeats this. It has not run yet, because nothing is pushed |
| Stats purity | A test fails if `cpp/stats` includes I/O, threading, Arrow, GoogleTest or network headers, or its CMake file calls `find_package` or `FetchContent` | Checked locally: passes on the clean tree, fails on each planted violation |

## Milestone 1 decisions (2026-12-29)

| ID | Decision | Rejected alternative and why |
| --- | --- | --- |
| M1-a | Converted data in `data/{trades,quotes}/<SYMBOL>/<date>.parquet`, gitignored. `parquet_all/` stays untouched | Overwriting `parquet_all`: loses the source for cross-checks |
| M1-b | Convert Jan to Mar from `parquet_all`. Compare row counts with the raw zips for the gate | Reconverting from zips: slower, and `parquet_all` is already checked |
| M1-c | The all-symbols week is 15 to 21 Jan 2024 | A week with news days or the 3 Jan outage |
| M1-d | Add `arrow` (with `parquet` and `zstd`) through vcpkg for the C++ reader | Hand-written Parquet reader: not worth it |
| M1-e | Checksum: FNV-1a 64-bit over the little-endian bytes of each integer column in a fixed column order, row by row | A library hash: another dependency on both sides |
| M1-f | zstd compression, level 3 | Snappy: larger files, no speed need |
| M1-g | The December 2023 holdout is sealed like the test split: counts, quality reports and hashes only until the milestone 8 tag | Open access: it would no longer be unseen data |
| Fixed point | Scale is an integer number of units per 1.0 (ETH price 100, quantity 1000), values must lie within 1e-6 of a unit, and converting back is an integer division, so it reproduces the source floats exactly | Multiplying by a float tick: 247226 * 0.01 is not 2472.26 in floating point |

## Card 1.3: quality report rules (2026-12-29)

| Finding | Severity | Note |
| --- | --- | --- |
| Unreadable file, wrong schema, empty file, row count differs from the stated raw count | reject | As accepted |
| Crossed book, and locked book (bid equal to ask) | reject | Locked added: the plan says the best bid must be *below* the best ask |
| Rows not in (time, id) order | reject | Added: the converter guarantees order, so a violation means a corrupt or foreign file |
| Smallest spread is not 1 tick | reject | Added: the integer files cannot be off-grid, so this is the check that the symbol table's tick size matches the data |
| Trade id jumps, duplicate ids, zero or negative price or quantity | warn | As accepted. Almost every trade file has some id jumps (14 on a quiet day, 3,711 on 3 Jan), so most trade reports read "warn" and the codes carry the information |
| Quote gaps over 30 s on either clock, quotes more than 1 s late, duplicates, repeated update ids, zero sizes, rows outside the day, negative lag | warn | As accepted |
| Quotes more than 1 s late within -5 s to +15 s of 00:00, 08:00 or 16:00 UTC | not a warning | Funding-time lag is routine (every day, all symbols). It is described in `metrics.funding_lag` instead, so a clean day reads "ok" |

Findings from running it on real days (LINKUSDT): a clean day reads "ok" for quotes. On 3 Jan the longest quote gap is 823.6 s on the transaction clock against 698.1 s on the event clock. On 28 Feb it is 2,571.8 s (43 minutes) against 562.4 s, because the quotes after the outage carry old transaction times. So the gap check has to use both clocks, which E1 already says.

## Card 1.4: reason codes (2026-12-29)

A day is accepted only if nothing rejects it. Each rejection has a stage, a file kind, a code and a message.

| Stage | Code | Meaning |
| --- | --- | --- |
| convert | SOURCE_MISSING, SOURCE_UNREADABLE | File absent, or truncated or not Parquet |
| convert | SOURCE_SCHEMA | Missing column, wrong type, or timestamps not in milliseconds |
| convert | NULL_VALUE, OFF_GRID_VALUE | A null, or a price or quantity off the tick or lot grid (also negative or not finite) |
| convert | SOURCE_NOT_SORTED | Rows out of (time, id) order, with the first row named |
| verify | ROUND_TRIP_MISMATCH | The converted file differs from its source |
| quality | ROW_COUNT_MISMATCH, CROSSED_OR_LOCKED_BOOK, TICK_MISMATCH, NOT_SORTED, EMPTY_FILE | Quality report rejections (card 1.3) |

Observation: a file whose rows are all from another day is accepted with a ROWS_OUTSIDE_DAY warning, because the accepted rule only warns. That may be too lenient. Revisit in card 1.7 or 1.8 if it matters.

## Still open for milestone 0

- Run CI once the repository is pushed, and confirm the `planted-bug-must-fail` job is green and the other jobs pass.
- Confirm the early-2024 Binance fee schedule from an official dated source, if one can be found. Until then Base is an assumption.
