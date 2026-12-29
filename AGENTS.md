# Algo Wheel Lab: agent rules

Read first: docs/spec.md, docs/decisions.md, docs/progress.md.

PROCESS
1. Work on one task card at a time. Do not start the next.
2. State your plan and the files you will touch before editing.
3. If the spec is silent or contradictory, stop and ask. Do not guess.
4. End each session by updating docs/progress.md: done, not done, open questions.

NEVER
- Edit tests/fixtures/ or change an expected value to make a test pass.
- Weaken, skip or delete a failing test.
- Open, plot or summarise costs from the test split (1 to 30 March 2024)
  before the milestone 8 tag exists. The pipeline may process those files;
  only row counts, quality reports and hashes may be looked at.
- Open, plot or summarise costs from the December 2023 holdout (raw_late2023/)
  before the milestone 8 tag exists. Same rule as the test split above.
- Use float or double for prices or quantities in cpp/core or book logic.
- Add I/O, threads or dependencies to cpp/stats.
- Report a performance or accuracy number you did not just measure.
- Add a dependency without a line in docs/decisions.md.

ALWAYS
- Write a failing test first, then the code.
- Run the full test suite and sanitizers before saying a task is done.
- Paste the exact commands and their output as evidence.
- Pass random seeds explicitly. No hidden global randomness.
- Keep each change under about 300 lines. Split it if larger.

PROJECT FACTS
- Data: parquet_all/{trades,bookTicker}/<SYMBOL>/<date>.parquet, 540 files, 49 GB.
  Never commit it. See DATA_NOTICE.txt for the licence.
- Two quote clocks, two jobs (spec D3): fills use transaction_time, decisions use event_time.
- Build: export VCPKG_ROOT=$HOME/vcpkg; cmake --preset asan && cmake --build --preset asan
  && ctest --preset asan. Presets: dev, release, asan, asan-planted-bug (must FAIL).
- Python: .venv (Python 3.12). Tools are pinned in versions.toml and requirements-dev.txt.
- Format: clang-format and ruff. CI checks both.
