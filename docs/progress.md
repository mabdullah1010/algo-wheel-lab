# Progress

## Session 2026-12-29: milestone 0

### Done
- Read the plan and profiled all 540 Parquet files (see docs/decisions.md, "Milestone 0 findings").
- Compared the plan with the consulting write-up and revised the plan (fees, order sizes, clocks, clustering, calibration gate).
- Wrote docs/spec.md v1 (31 items decided) and docs/decisions.md.
- Scaffolding: CMake 3.28 with presets (dev, release, asan, asan-planted-bug), GoogleTest via vcpkg manifest with a pinned baseline, pytest, clang-format, ruff, `versions.toml`, CI workflow, `AGENTS.md`, `DATA_NOTICE.txt`.
- Measured disk size: 52.2 GB for 540 files.
- Checked that late-2023 files exist (2023-05-16 to 2024-03-30, contiguous listing) and downloaded one day to check schema and checksum.
- Read Binance Vision terms and wrote the publishing rules into DATA_NOTICE.txt.
- Local gate checks:
  - `ctest --preset asan`: 3 of 3 pass.
  - `ctest --preset asan-planted-bug`: fails with an AddressSanitizer heap-buffer-overflow and a UBSan signed-overflow report, as intended.
  - `cpp/stats` purity test fails on a planted `#include <thread>` and a planted `find_package`.
  - A copy of the tree without data, venv or build outputs builds and passes under the sanitizers.
  - `pytest`: 7 passed. `clang-format` and `ruff`: clean.

### Downloaded
- Late-2023 holdout: all 186 files for 1 to 31 Dec 2023 (bookTicker and trades, ETH, LINK, MATIC) are in `raw_late2023/` as zips, 7.4 GB, every SHA-256 checksum verified against Binance's `.CHECKSUM` file. Not unzipped, not converted, not looked at beyond one day's schema. The folder is ignored by git.

### Gate
- Milestone 0 gate passed: CI green on GitHub (format, python, cpp release and asan, planted-bug-must-fail), confirmed by the user.

### Not done
- Early-2024 Binance fee schedule not confirmed from an official dated source.
- Coinbase market data terms not read in full.
- Late-2023 files: downloaded and checksum-verified, but completeness inside each day is untested. Run the milestone 1 quality checks on them before use.

### Open questions
- Whether to commit and push so CI can run. Nothing has been committed.
- `Final_writeup.pdf` (consulting write-up) is now in the repository root and is not covered by `.gitignore`.
- `.md` files, including AGENTS.md and docs/, are ignored by `.gitignore`, so they will not reach GitHub. Add exceptions if they should.

### Milestone 1 planning (2026-12-29)
- Read the consulting code and logs. Wrote `docs/milestone1_cards.md` (8 cards, 7 decisions for the user). No code written yet.

### Card 1.1 done (2026-12-29)
- `pipeline/common/fixedpoint.py` and `symbols.py`, 25 tests, written test-first. Three planted bugs (float tick multiply, loose tolerance, truncation) each fail a test. On 2024-02-14, all three symbols' trade and quote prices and quantities (220M values) convert and round-trip exactly. Full suite 32 passed, ruff clean.
- Needs user review: the hand-worked examples in `tests/python/test_fixedpoint.py`.

### Card 1.2 done (2026-12-29)
- Converter, verifier and 27 tests (written first). LINKUSDT 2024-02-14: quotes 3,895,175 rows and trades 879,296 rows, source metadata equals converted equals round-trip verified. Output is 3 times smaller (zstd), 2.7 s, 444 MB peak memory. Five planted bugs each fail a test. Full suite 59 passed, ruff clean.
- Needs user review: hand-worked values in `tests/python/test_convert_day.py` (LINK scales 1000 and 100, epoch 1707868800 for 2024-02-14).
- Limit: the converter requires a sorted source and stops at the first row that goes backwards. Raw December zips need a sort path (card 1.8).

### Card 1.3 done (2026-12-29)
- `pipeline/quality/{counts,metrics,report}.py` and 24 tests (written first). On LINKUSDT 2024-02-14 every count and metric that the consulting integrity log also reports agrees (row counts, ID jumps 14, lag 6, 18, 1480 ms, max gap 2.846 s, one-tick share 0.998096, half spread 0.248924 bps, median mid 20.1475). Eight planted bugs each fail a test. Full suite 83 passed, ruff clean.
- Real reports: 14 Feb quotes "ok"; 3 Jan and 28 Feb quotes "warn" with QUOTE_GAPS and STALE_QUOTES; trades "warn" for ID jumps.
- Memory: about 740 MB peak for a LINK day. ETH days have 5 to 13 times as many quote rows, so measure the biggest ETH day in card 1.7 before the week run.

### Card 1.4 done (2026-12-29)
- `pipeline/ingest.py` plus 17 corruption tests (written first): 11 kinds of damage, each rejected with exactly one reason, a distinct code and a readable message. A clean day is accepted, a failed file leaves no output, a rerun after fixing the source is accepted. Six planted bugs each fail a test. Full suite 100 passed, ruff clean.
- Real day: LINKUSDT 2024-02-14 accepted with the stated row counts. A copy truncated to 30 MB is rejected as SOURCE_UNREADABLE. A wrong stated count is rejected as ROW_COUNT_MISMATCH.
- Gate item 3 (a corrupted file is rejected with a clear reason) is met. Items 1 (row counts vs the raw zips) and 2 (C++ and Python checksum) remain.
- Cards 1.3 and 1.4 are not committed yet.

### Next: milestone 1 (data layer)
Start with LINKUSDT, one symbol-day. Re-encode to integer ticks and lots, keep both quote clocks, write the quality report, then read the file from C++ through Arrow. Add `arrow` to vcpkg.json with a line in docs/decisions.md first.
