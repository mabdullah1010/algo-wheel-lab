"""Card 1.2: convert one symbol-day from the float Parquet files to the integer schema.

Expected values in the hand-worked tests are computed by hand for LINKUSDT (price scale 1000,
quantity scale 100), from rows that follow the real 2024-02-14 files. Do not change one to make a
test pass. 2024-02-14T00:00:00Z is 1707868800 seconds after 1970-01-01 (19767 days).
"""

import os
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from pipeline.common.fixedpoint import OffGridError
from pipeline.common.schema import QUOTE_SCHEMA, ROW_GROUP_ROWS, TRADE_SCHEMA
from pipeline.convert.convert_day import (
    ConversionError,
    SourceNotSortedError,
    convert_day,
    convert_quotes,
    convert_trades,
    main,
)
from pipeline.convert.verify import VerificationError, verify_round_trip

DAY0 = 1707868800000  # 2024-02-14T00:00:00Z in milliseconds


def ts(values_ms):
    return pa.array(values_ms, pa.int64()).cast(pa.timestamp("ms", tz="UTC"))


def write_quotes(path, rows, row_group_size=None):
    """rows: (update_id, bid, bid_qty, ask, ask_qty, txn_ms, event_ms), in the source's layout."""
    cols = list(zip(*rows, strict=True))
    table = pa.table(
        {
            "update_id": pa.array(cols[0], pa.int64()),
            "best_bid_price": pa.array(cols[1], pa.float64()),
            "best_bid_qty": pa.array(cols[2], pa.float64()),
            "best_ask_price": pa.array(cols[3], pa.float64()),
            "best_ask_qty": pa.array(cols[4], pa.float64()),
            "transaction_time": ts(cols[5]),
            "event_time": ts(cols[6]),
            "ts": ts(cols[6]),
        }
    )
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path, row_group_size=row_group_size)


def write_trades(path, rows, row_group_size=None):
    """rows: (id, price, qty, time_ms, buyer_is_maker)."""
    cols = list(zip(*rows, strict=True))
    price = np.array(cols[1])
    qty = np.array(cols[2])
    table = pa.table(
        {
            "id": pa.array(cols[0], pa.int64()),
            "price": pa.array(cols[1], pa.float64()),
            "qty": pa.array(cols[2], pa.float64()),
            "quote_qty": pa.array(price * qty, pa.float64()),
            "time": ts(cols[3]),
            "is_buyer_maker": pa.array(cols[4], pa.bool_()),
            "ts": ts(cols[3]),
        }
    )
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path, row_group_size=row_group_size)


QUOTES = [
    (3862383757489, 15.781, 122.18, 15.782, 76.49, DAY0 + 16, DAY0 + 21),
    (3862383759148, 15.781, 118.5, 15.782, 76.49, DAY0 + 16, DAY0 + 26),
    (3862383772330, 15.78, 118.5, 15.782, 134.06, DAY0 + 100, DAY0 + 105),
]
TRADES = [
    (890490259, 15.781, 2.34, DAY0 + 2905, True),
    (890490260, 15.781, 0.9, DAY0 + 2950, True),
    (890490261, 15.782, 5.44, DAY0 + 2950, False),
]


@pytest.fixture
def quotes_src(tmp_path):
    path = tmp_path / "src" / "q.parquet"
    write_quotes(path, QUOTES)
    return path


@pytest.fixture
def trades_src(tmp_path):
    path = tmp_path / "src" / "t.parquet"
    write_trades(path, TRADES)
    return path


# ---- output layout and values ------------------------------------------------------------------
def test_quotes_schema(tmp_path, quotes_src):
    dst = tmp_path / "out" / "q.parquet"
    convert_quotes(quotes_src, dst, "LINKUSDT")
    assert pq.read_schema(dst).equals(QUOTE_SCHEMA, check_metadata=False)
    assert pq.read_schema(dst).names == [
        "update_id",
        "bid_ticks",
        "bid_lots",
        "ask_ticks",
        "ask_lots",
        "txn_ms",
        "event_ms",
    ]


def test_trades_schema(tmp_path, trades_src):
    dst = tmp_path / "out" / "t.parquet"
    convert_trades(trades_src, dst, "LINKUSDT")
    assert pq.read_schema(dst).equals(TRADE_SCHEMA, check_metadata=False)
    assert pq.read_schema(dst).names == [
        "id",
        "price_ticks",
        "qty_lots",
        "time_ms",
        "buyer_is_maker",
    ]


def test_quote_values_worked_by_hand(tmp_path, quotes_src):
    dst = tmp_path / "q.parquet"
    convert_quotes(quotes_src, dst, "LINKUSDT")
    t = pq.read_table(dst).to_pydict()
    assert t["update_id"] == [3862383757489, 3862383759148, 3862383772330]
    assert t["bid_ticks"] == [15781, 15781, 15780]  # price * 1000
    assert t["bid_lots"] == [12218, 11850, 11850]  # qty * 100
    assert t["ask_ticks"] == [15782, 15782, 15782]
    assert t["ask_lots"] == [7649, 7649, 13406]
    assert t["txn_ms"] == [1707868800016, 1707868800016, 1707868800100]
    assert t["event_ms"] == [1707868800021, 1707868800026, 1707868800105]


def test_trade_values_worked_by_hand(tmp_path, trades_src):
    dst = tmp_path / "t.parquet"
    convert_trades(trades_src, dst, "LINKUSDT")
    t = pq.read_table(dst).to_pydict()
    assert t["id"] == [890490259, 890490260, 890490261]
    assert t["price_ticks"] == [15781, 15781, 15782]
    assert t["qty_lots"] == [234, 90, 544]
    assert t["time_ms"] == [1707868802905, 1707868802950, 1707868802950]
    assert t["buyer_is_maker"] == [True, True, False]


def test_symbol_scales_are_applied(tmp_path):
    # MATIC: price scale 10000, quantity scale 1. 0.7871 is 7871 ticks, 90.0 is 90 lots.
    src = tmp_path / "t.parquet"
    write_trades(src, [(930979967, 0.7871, 90.0, DAY0 + 2926, True)])
    dst = tmp_path / "out.parquet"
    convert_trades(src, dst, "MATICUSDT")
    t = pq.read_table(dst).to_pydict()
    assert (t["price_ticks"], t["qty_lots"]) == ([7871], [90])


def test_unknown_symbol_is_rejected(tmp_path, trades_src):
    with pytest.raises(ConversionError, match="BTCUSDT"):
        convert_trades(trades_src, tmp_path / "x.parquet", "BTCUSDT")


# ---- counts, row groups and compression --------------------------------------------------------
def test_row_counts_match(tmp_path, quotes_src, trades_src):
    rq = convert_quotes(quotes_src, tmp_path / "q.parquet", "LINKUSDT")
    rt = convert_trades(trades_src, tmp_path / "t.parquet", "LINKUSDT")
    assert (rq.rows_in, rq.rows_out) == (3, 3)
    assert (rt.rows_in, rt.rows_out) == (3, 3)
    assert pq.ParquetFile(tmp_path / "q.parquet").metadata.num_rows == 3


def test_source_row_groups_do_not_change_the_result(tmp_path):
    rows = [(i, 15.781, 1.0, 15.782, 1.0, DAY0 + i, DAY0 + i + 5) for i in range(1, 8)]
    write_quotes(tmp_path / "one.parquet", rows)
    write_quotes(tmp_path / "many.parquet", rows, row_group_size=2)
    r1 = convert_quotes(tmp_path / "one.parquet", tmp_path / "o1.parquet", "LINKUSDT")
    r2 = convert_quotes(tmp_path / "many.parquet", tmp_path / "o2.parquet", "LINKUSDT")
    assert r1.rows_out == r2.rows_out == 7
    assert pq.read_table(tmp_path / "o1.parquet").equals(pq.read_table(tmp_path / "o2.parquet"))


def test_output_is_zstd_with_bounded_row_groups(tmp_path, quotes_src):
    dst = tmp_path / "q.parquet"
    convert_quotes(quotes_src, dst, "LINKUSDT")
    meta = pq.ParquetFile(dst).metadata
    assert meta.row_group(0).column(0).compression == "ZSTD"
    assert all(meta.row_group(i).num_rows <= ROW_GROUP_ROWS for i in range(meta.num_row_groups))


# ---- round trip --------------------------------------------------------------------------------
def test_round_trip_verifies(tmp_path, quotes_src, trades_src):
    convert_quotes(quotes_src, tmp_path / "q.parquet", "LINKUSDT")
    convert_trades(trades_src, tmp_path / "t.parquet", "LINKUSDT")
    assert verify_round_trip("quotes", quotes_src, tmp_path / "q.parquet", "LINKUSDT") == 3
    assert verify_round_trip("trades", trades_src, tmp_path / "t.parquet", "LINKUSDT") == 3


def test_round_trip_detects_a_changed_value(tmp_path, quotes_src):
    dst = tmp_path / "q.parquet"
    convert_quotes(quotes_src, dst, "LINKUSDT")
    table = pq.read_table(dst)
    bad = table.set_column(1, "bid_ticks", pa.array([15781, 15782, 15780], pa.int64()))
    pq.write_table(bad, dst)
    with pytest.raises(VerificationError, match=r"bid_ticks.*row 1"):
        verify_round_trip("quotes", quotes_src, dst, "LINKUSDT")


def test_round_trip_detects_a_missing_row(tmp_path, quotes_src):
    dst = tmp_path / "q.parquet"
    convert_quotes(quotes_src, dst, "LINKUSDT")
    pq.write_table(pq.read_table(dst).slice(0, 2), dst)
    with pytest.raises(VerificationError, match="rows"):
        verify_round_trip("quotes", quotes_src, dst, "LINKUSDT")


# ---- bad sources are rejected with a reason ----------------------------------------------------
def test_off_grid_price_names_file_and_column(tmp_path):
    src = tmp_path / "src" / "q.parquet"
    write_quotes(src, [(1, 15.7815, 1.0, 15.782, 1.0, DAY0 + 1, DAY0 + 6)])
    with pytest.raises(OffGridError) as err:
        convert_quotes(src, tmp_path / "out.parquet", "LINKUSDT")
    assert "best_bid_price" in str(err.value)
    assert "q.parquet" in str(err.value)


def test_unsorted_transaction_time_is_rejected(tmp_path):
    src = tmp_path / "q.parquet"
    write_quotes(
        src,
        [
            (1, 15.781, 1.0, 15.782, 1.0, DAY0 + 100, DAY0 + 105),
            (2, 15.781, 1.0, 15.782, 1.0, DAY0 + 16, DAY0 + 21),
        ],
    )
    with pytest.raises(SourceNotSortedError, match=r"transaction_time.*row 1"):
        convert_quotes(src, tmp_path / "out.parquet", "LINKUSDT")


def test_equal_time_with_falling_update_id_is_rejected(tmp_path):
    src = tmp_path / "q.parquet"
    write_quotes(
        src,
        [
            (5, 15.781, 1.0, 15.782, 1.0, DAY0 + 16, DAY0 + 21),
            (4, 15.781, 1.0, 15.782, 1.0, DAY0 + 16, DAY0 + 26),
        ],
    )
    with pytest.raises(SourceNotSortedError, match=r"update_id.*row 1"):
        convert_quotes(src, tmp_path / "out.parquet", "LINKUSDT")


def test_unsorted_across_a_row_group_boundary_is_rejected(tmp_path):
    src = tmp_path / "q.parquet"
    times = [10, 20, 15, 30, 40]  # groups of 2: [10, 20] [15, 30] [40]; 15 follows 20 across groups
    rows = [(i, 15.781, 1.0, 15.782, 1.0, DAY0 + t, DAY0 + t + 5) for i, t in enumerate(times, 1)]
    write_quotes(src, rows, row_group_size=2)
    with pytest.raises(SourceNotSortedError, match=r"transaction_time.*row 2"):
        convert_quotes(src, tmp_path / "out.parquet", "LINKUSDT")


def test_null_value_is_rejected(tmp_path):
    src = tmp_path / "t.parquet"
    table = pa.table(
        {
            "id": pa.array([1, 2], pa.int64()),
            "price": pa.array([15.781, None], pa.float64()),
            "qty": [1.0, 1.0],
            "quote_qty": [15.781, 15.781],
            "time": ts([DAY0 + 1, DAY0 + 2]),
            "is_buyer_maker": [True, False],
            "ts": ts([DAY0 + 1, DAY0 + 2]),
        }
    )
    pq.write_table(table, src)
    with pytest.raises(ConversionError, match=r"price.*null"):
        convert_trades(src, tmp_path / "out.parquet", "LINKUSDT")


def test_unsorted_trades_are_rejected(tmp_path):
    src = tmp_path / "t.parquet"
    write_trades(src, [(2, 15.781, 1.0, DAY0 + 50, True), (1, 15.781, 1.0, DAY0 + 50, True)])
    with pytest.raises(SourceNotSortedError, match=r"id.*row 1"):
        convert_trades(src, tmp_path / "out.parquet", "LINKUSDT")


def test_wrong_time_unit_is_rejected(tmp_path):
    src = tmp_path / "t.parquet"
    table = pa.table(
        {
            "id": pa.array([1], pa.int64()),
            "price": [15.781],
            "qty": [1.0],
            "quote_qty": [15.781],
            "time": pa.array([DAY0 * 1000], pa.int64()).cast(pa.timestamp("us", tz="UTC")),
            "is_buyer_maker": [True],
            "ts": pa.array([DAY0 * 1000], pa.int64()).cast(pa.timestamp("us", tz="UTC")),
        }
    )
    pq.write_table(table, src)
    with pytest.raises(ConversionError, match="millisecond"):
        convert_trades(src, tmp_path / "out.parquet", "LINKUSDT")


def test_missing_column_is_rejected(tmp_path):
    src = tmp_path / "t.parquet"
    pq.write_table(pa.table({"id": pa.array([1], pa.int64())}), src)
    with pytest.raises(ConversionError, match="price"):
        convert_trades(src, tmp_path / "out.parquet", "LINKUSDT")


# ---- a failed conversion leaves nothing behind -------------------------------------------------
def test_failure_leaves_no_output_and_no_temp_files(tmp_path):
    src = tmp_path / "src" / "q.parquet"
    rows = [(i, 15.781, 1.0, 15.782, 1.0, DAY0 + i, DAY0 + i + 5) for i in range(1, 5)]
    rows.append((9, 15.7815, 1.0, 15.782, 1.0, DAY0 + 9, DAY0 + 14))  # off grid, in last group
    write_quotes(src, rows, row_group_size=2)
    out = tmp_path / "out"
    with pytest.raises(OffGridError):
        convert_quotes(src, out / "q.parquet", "LINKUSDT")
    assert not out.exists() or list(out.iterdir()) == []


def test_failure_does_not_damage_an_existing_output(tmp_path, quotes_src):
    dst = tmp_path / "q.parquet"
    convert_quotes(quotes_src, dst, "LINKUSDT")
    before = dst.read_bytes()
    bad = tmp_path / "bad.parquet"
    write_quotes(bad, [(1, 15.7815, 1.0, 15.782, 1.0, DAY0 + 1, DAY0 + 6)])
    with pytest.raises(OffGridError):
        convert_quotes(bad, dst, "LINKUSDT")
    assert dst.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir() if ".tmp" in p.name] == []


def test_rerun_replaces_the_output_with_identical_content(tmp_path, quotes_src):
    dst = tmp_path / "q.parquet"
    convert_quotes(quotes_src, dst, "LINKUSDT")
    first = pq.read_table(dst)
    convert_quotes(quotes_src, dst, "LINKUSDT")
    assert pq.read_table(dst).equals(first)


# ---- one symbol-day and the command line -------------------------------------------------------
def make_source_tree(root):
    write_quotes(root / "bookTicker" / "LINKUSDT" / "2024-02-14.parquet", QUOTES)
    write_trades(root / "trades" / "LINKUSDT" / "2024-02-14.parquet", TRADES)


def test_convert_day_writes_the_layout(tmp_path):
    make_source_tree(tmp_path / "parquet_all")
    results = convert_day("LINKUSDT", "2024-02-14", tmp_path / "parquet_all", tmp_path / "data")
    assert {r.kind for r in results} == {"quotes", "trades"}
    assert (tmp_path / "data" / "quotes" / "LINKUSDT" / "2024-02-14.parquet").is_file()
    assert (tmp_path / "data" / "trades" / "LINKUSDT" / "2024-02-14.parquet").is_file()


def test_cli_prints_counts_next_to_source_metadata(tmp_path, capsys):
    make_source_tree(tmp_path / "parquet_all")
    code = main(
        [
            "--symbol", "LINKUSDT",
            "--date", "2024-02-14",
            "--src", str(tmp_path / "parquet_all"),
            "--out", str(tmp_path / "data"),
        ]
    )  # fmt: skip
    out = capsys.readouterr().out
    assert code == 0
    assert "quotes LINKUSDT 2024-02-14: source rows 3 (metadata) -> converted rows 3" in out
    assert "trades LINKUSDT 2024-02-14: source rows 3 (metadata) -> converted rows 3" in out
    assert out.count("round trip verified") == 2


def test_cli_fails_with_a_message_on_a_bad_source(tmp_path, capsys):
    write_quotes(
        tmp_path / "parquet_all" / "bookTicker" / "LINKUSDT" / "2024-02-14.parquet",
        [(1, 15.7815, 1.0, 15.782, 1.0, DAY0 + 1, DAY0 + 6)],
    )
    write_trades(tmp_path / "parquet_all" / "trades" / "LINKUSDT" / "2024-02-14.parquet", TRADES)
    code = main(
        ["--symbol", "LINKUSDT", "--date", "2024-02-14",
         "--src", str(tmp_path / "parquet_all"), "--out", str(tmp_path / "data")]
    )  # fmt: skip
    assert code == 1
    assert "best_bid_price" in capsys.readouterr().err


# ---- the real file (skipped where the data is absent) ------------------------------------------
REAL = Path(os.environ.get("AWL_PARQUET_DIR", Path(__file__).resolve().parents[2] / "parquet_all"))


@pytest.mark.skipif(not (REAL / "bookTicker" / "LINKUSDT").is_dir(), reason="parquet_all absent")
def test_real_link_day_converts_with_matching_counts(tmp_path):
    results = convert_day("LINKUSDT", "2024-02-14", REAL, tmp_path)
    for r in results:
        source_rows = pq.ParquetFile(r.src).metadata.num_rows
        assert r.rows_in == r.rows_out == source_rows
        assert pq.ParquetFile(r.dst).metadata.num_rows == source_rows
