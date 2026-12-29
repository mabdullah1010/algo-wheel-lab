"""Card 1.4: corrupted source files are rejected, end to end, with a distinct and readable reason.

Every bad file is built inside the test's temporary folder (never in tests/fixtures/). Each case
starts from a clean LINKUSDT 2024-02-14 source and damages one thing. The ingest runs convert,
round-trip verification and the quality report, and returns one verdict.
"""

from collections import Counter

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_convert_day import DAY0, QUOTES, TRADES, write_quotes, write_trades

from pipeline.ingest import ingest_day, main

DAY = "2024-02-14"


def qpath(root):
    return root / "bookTicker" / "LINKUSDT" / f"{DAY}.parquet"


def tpath(root):
    return root / "trades" / "LINKUSDT" / f"{DAY}.parquet"


def make_source(root):
    write_quotes(qpath(root), QUOTES)
    write_trades(tpath(root), TRADES)


def replace_column(path, name, array):
    table = pq.read_table(path)
    pq.write_table(table.set_column(table.schema.get_field_index(name), name, array), path)


# ---- the damage, one function each --------------------------------------------------------------
def truncate_quotes(root):
    data = qpath(root).read_bytes()
    qpath(root).write_bytes(data[: len(data) // 2])


def garbage_quotes(root):
    qpath(root).write_bytes(b"this is not a parquet file")


def missing_trades(root):
    tpath(root).unlink()


def drop_quote_column(root):
    pq.write_table(pq.read_table(qpath(root)).drop_columns(["best_ask_qty"]), qpath(root))


def microsecond_quote_times(root):
    column = pq.read_table(qpath(root)).column("transaction_time")
    replace_column(qpath(root), "transaction_time", column.cast(pa.timestamp("us", tz="UTC")))


def off_grid_price(root):
    write_quotes(qpath(root), [(1, 15.7815, 1.0, 15.782, 1.0, DAY0 + 16, DAY0 + 21)])


def null_trade_price(root):
    replace_column(tpath(root), "price", pa.array([15.781, None, 15.782], pa.float64()))


def unsorted_quotes(root):
    write_quotes(
        qpath(root),
        [
            (1, 15.781, 1.0, 15.782, 1.0, DAY0 + 100, DAY0 + 105),
            (2, 15.781, 1.0, 15.782, 1.0, DAY0 + 16, DAY0 + 21),
        ],
    )


def crossed_quote(root):
    rows = list(QUOTES)
    rows[1] = (3862383759148, 15.783, 118.5, 15.782, 76.49, DAY0 + 16, DAY0 + 26)  # bid above ask
    write_quotes(qpath(root), rows)


def two_tick_spreads(root):
    rows = [(i, 15.781, 1.0, 15.783, 1.0, DAY0 + 1000 * i, DAY0 + 1000 * i + 5) for i in (1, 2, 3)]
    write_quotes(qpath(root), rows)


def nothing(root):
    pass


# (name, damage, ingest arguments, (kind, stage, code, text the message must contain))
Q, T, CONVERT, QUALITY = "quotes", "trades", "convert", "quality"
CASES = [
    ("truncated quotes", truncate_quotes, {}, (Q, CONVERT, "SOURCE_UNREADABLE", DAY)),
    ("garbage quotes", garbage_quotes, {}, (Q, CONVERT, "SOURCE_UNREADABLE", DAY)),
    ("missing trades", missing_trades, {}, (T, CONVERT, "SOURCE_MISSING", "not found")),
    ("dropped column", drop_quote_column, {}, (Q, CONVERT, "SOURCE_SCHEMA", "best_ask_qty")),
    ("wrong time unit", microsecond_quote_times, {}, (Q, CONVERT, "SOURCE_SCHEMA", "millisecond")),
    ("off-grid price", off_grid_price, {}, (Q, CONVERT, "OFF_GRID_VALUE", "best_bid_price")),
    ("null price", null_trade_price, {}, (T, CONVERT, "NULL_VALUE", "price")),
    ("unsorted quotes", unsorted_quotes, {}, (Q, CONVERT, "SOURCE_NOT_SORTED", "row 1")),
    ("crossed quote", crossed_quote, {}, (Q, QUALITY, "CROSSED_OR_LOCKED_BOOK", "crossed")),
    ("wrong tick size", two_tick_spreads, {}, (Q, QUALITY, "TICK_MISMATCH", "tick")),
    (
        "row count",
        nothing,
        {"expected_quotes": 4},
        (Q, QUALITY, "ROW_COUNT_MISMATCH", "expected 4"),
    ),
]


@pytest.fixture
def roots(tmp_path):
    src, out = tmp_path / "parquet_all", tmp_path / "data"
    make_source(src)
    return src, out


def run(roots, **kwargs):
    src, out = roots
    return ingest_day("LINKUSDT", DAY, src, out, **kwargs)


def test_clean_day_is_accepted_with_nothing_to_report(roots):
    verdict = run(roots, expected_quotes=3, expected_trades=3)
    assert verdict.accepted
    assert verdict.reasons == [] and verdict.warnings == []


@pytest.mark.parametrize(("name", "damage", "kwargs", "expected"), CASES, ids=[c[0] for c in CASES])
def test_each_corruption_gives_exactly_one_distinct_readable_reason(
    roots, name, damage, kwargs, expected
):
    damage(roots[0])
    verdict = run(roots, **kwargs)
    kind, stage, code, text = expected
    assert not verdict.accepted
    assert [(r.kind, r.stage, r.code) for r in verdict.reasons] == [(kind, stage, code)]
    message = verdict.reasons[0].message
    assert text in message
    assert "Traceback" not in message and "pyarrow.lib" not in message
    assert 0 < len(message) < 400


def test_each_kind_of_problem_has_its_own_code():
    counts = Counter(case[3][2] for case in CASES)
    # Only problems of the same kind share a code: two unreadable files, two source-schema faults.
    assert {code for code, n in counts.items() if n > 1} == {"SOURCE_UNREADABLE", "SOURCE_SCHEMA"}
    assert len(counts) == 9


def test_a_failed_conversion_leaves_no_output_for_that_file(roots):
    off_grid_price(roots[0])
    run(roots)
    assert not (roots[1] / "quotes" / "LINKUSDT" / f"{DAY}.parquet").exists()
    assert (roots[1] / "trades" / "LINKUSDT" / f"{DAY}.parquet").exists()  # the clean one is kept


def test_rows_from_another_day_are_accepted_with_a_warning(roots):
    # Policy from the accepted rules: rows outside the day warn, they do not reject.
    shifted = [
        (*r[:5], r[5] + 86_400_000, r[6] + 86_400_000)
        for r in [(1, 15.781, 1.0, 15.782, 1.0, 16, 21)]
    ]
    write_quotes(qpath(roots[0]), shifted)
    verdict = run(roots)
    assert verdict.accepted
    assert [w.code for w in verdict.warnings] == ["ROWS_OUTSIDE_DAY"]


def test_rerunning_after_the_source_is_fixed_is_accepted(roots):
    garbage_quotes(roots[0])
    assert not run(roots).accepted
    write_quotes(qpath(roots[0]), QUOTES)
    assert run(roots).accepted


def test_command_line_exit_codes(roots, capsys):
    src, out = roots
    args = ["--symbol", "LINKUSDT", "--date", DAY, "--src", str(src), "--out", str(out)]
    assert main(args) == 0
    assert "accepted" in capsys.readouterr().out
    off_grid_price(src)
    assert main(args) == 1
    printed = capsys.readouterr().out
    assert "rejected" in printed and "OFF_GRID_VALUE" in printed
