"""Card 1.3: the per-file quality report.

Every fixture is small enough to check by hand. The expected counts are worked out in the
comments next to each fixture. Do not change an expected value to make a test pass.

Fixtures use LINKUSDT on 2024-02-14. DAY0 is that day's start in epoch milliseconds, and the
offsets below are milliseconds after midnight UTC. Row layout, quotes:
(update_id, bid_ticks, bid_lots, ask_ticks, ask_lots, txn_offset, event_offset).
Row layout, trades: (id, price_ticks, qty_lots, time_offset, buyer_is_maker).
"""

import hashlib
import json
import os
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from pipeline.common.schema import QUOTE_SCHEMA, TRADE_SCHEMA
from pipeline.convert.convert_day import convert_day
from pipeline.quality.report import build_report, main

DAY0 = 1707868800000
DAY = "2024-02-14"
HOUR = 3_600_000


def write_quotes(path, rows, day0=DAY0):
    cols = list(zip(*rows, strict=True))
    arrays = [pa.array(c, pa.int64()) for c in cols[:5]]
    arrays += [pa.array([day0 + x for x in cols[5]], pa.int64())]
    arrays += [pa.array([day0 + x for x in cols[6]], pa.int64())]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_arrays(arrays, schema=QUOTE_SCHEMA), path)


def write_trades(path, rows, day0=DAY0):
    cols = list(zip(*rows, strict=True))
    arrays = [
        pa.array(cols[0], pa.int64()),
        pa.array(cols[1], pa.int64()),
        pa.array(cols[2], pa.int64()),
        pa.array([day0 + x for x in cols[3]], pa.int64()),
        pa.array(cols[4], pa.bool_()),
    ]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_arrays(arrays, schema=TRADE_SCHEMA), path)


def codes(report, key):
    return {item["code"] for item in report[key]}


# Seven quotes, each fault planted once.
DIRTY_QUOTES = [
    (1, 15781, 100, 15782, 100, 1_000, 1_006),
    (2, 15781, 90, 15782, 100, 1_500, 1_506),
    (2, 15781, 90, 15782, 100, 2_000, 2_006),  # same as the row before, so a duplicate row
    (3, 15782, 100, 15782, 100, 2_500, 2_506),  # bid equals ask: locked
    (4, 15783, 100, 15782, 100, 3_000, 3_006),  # bid above ask: crossed
    (5, 15780, 0, 15782, 100, 3_500, 3_506),  # zero bid size
    (6, 15781, 100, 15782, 100, 40_000, 41_500),  # 36.5 s after the row before, 1.5 s lag
]


# Five quotes one second apart, with a 6 ms lag, one tick wide: nothing to report.
CLEAN_QUOTES = [(i, 15781, 100, 15782, 100, 1_000 * i, 1_000 * i + 6) for i in range(1, 6)]


@pytest.fixture
def clean_quotes(tmp_path):
    path = tmp_path / "quotes.parquet"
    write_quotes(path, CLEAN_QUOTES)
    return path


# ---- a clean file ------------------------------------------------------------------------------
def test_clean_quote_file_is_ok(clean_quotes):
    report = build_report("quotes", clean_quotes, "LINKUSDT", DAY)
    assert report["status"] == "ok"
    assert report["rejections"] == [] and report["warnings"] == []
    assert report["rows"] == 5
    assert (report["kind"], report["symbol"], report["date"]) == ("quotes", "LINKUSDT", DAY)


def test_report_does_not_touch_the_data(clean_quotes):
    before = hashlib.sha256(clean_quotes.read_bytes()).hexdigest()
    build_report("quotes", clean_quotes, "LINKUSDT", DAY)
    assert hashlib.sha256(clean_quotes.read_bytes()).hexdigest() == before


# ---- counts on the dirty quote file, worked by hand --------------------------------------------
@pytest.fixture
def dirty(tmp_path):
    path = tmp_path / "quotes.parquet"
    write_quotes(path, DIRTY_QUOTES)
    return build_report("quotes", path, "LINKUSDT", DAY)


def test_dirty_quote_counts(dirty):
    c = dirty["counts"]
    assert c["quotes_raw"] == 7
    assert c["quotes_out_of_order"] == 0
    assert c["quotes_outside_day"] == 0
    assert c["quotes_duplicate_rows"] == 1  # row 2 repeats row 1 exactly
    assert c["quotes_crossed"] == 1  # row 4
    assert c["quotes_locked"] == 1  # row 3
    assert c["quotes_zero_size"] == 1  # row 5
    assert c["update_id_repeated"] == 1  # sorted ids 1,2,2,3,4,5,6: one equal neighbour pair


def test_dirty_quote_severity(dirty):
    assert dirty["status"] == "reject"
    assert codes(dirty, "rejections") == {"CROSSED_OR_LOCKED_BOOK"}
    assert codes(dirty, "warnings") == {
        "DUPLICATE_QUOTE_ROWS",
        "UPDATE_ID_REPEATED",
        "ZERO_SIZE_QUOTES",
        "QUOTE_GAPS",
        "STALE_QUOTES",
    }


def test_dirty_quote_metrics(dirty):
    m = dirty["metrics"]
    # Transaction gaps are 0.5 s five times, then 40_000 - 3_500 ms = 36.5 s.
    assert m["max_gap_s"] == pytest.approx(36.5)
    assert m["n_gaps_over_30s"] == 1
    assert m["gaps_over_30s"] == [
        {"start_ms": DAY0 + 3_500, "end_ms": DAY0 + 40_000, "seconds": 36.5}
    ]
    # Event gaps: the last is 41_500 - 3_506 ms = 37.994 s.
    assert m["max_gap_event_s"] == pytest.approx(37.994)
    assert m["n_gaps_event_over_30s"] == 1
    # Lag is 6 ms six times and 1_500 ms once.
    assert (m["lag_ms_median"], m["lag_ms_max"], m["lag_negative"]) == (6.0, 1500, 0)
    assert m["lag_gt_1s_total"] == 1
    assert m["lag_gt_1s_by_hour"][0] == 1 and sum(m["lag_gt_1s_by_hour"]) == 1
    # First quote at 1.0 s, last quote 40_000 ms into the day.
    assert m["coverage_start_s"] == pytest.approx(1.0)
    assert m["coverage_end_s"] == pytest.approx(86_400 - 40.0)


# ---- the reject rules --------------------------------------------------------------------------
def test_wrong_row_count_is_rejected_with_both_numbers(clean_quotes):
    report = build_report("quotes", clean_quotes, "LINKUSDT", DAY, expected_rows=4)
    assert report["status"] == "reject"
    assert codes(report, "rejections") == {"ROW_COUNT_MISMATCH"}
    message = report["rejections"][0]["message"]
    assert "5" in message and "4" in message


def test_right_row_count_is_accepted(clean_quotes):
    assert build_report("quotes", clean_quotes, "LINKUSDT", DAY, expected_rows=5)["status"] == "ok"


def test_unreadable_file_is_rejected(tmp_path):
    path = tmp_path / "quotes.parquet"
    path.write_bytes(b"this is not a parquet file")
    report = build_report("quotes", path, "LINKUSDT", DAY)
    assert report["status"] == "reject"
    assert codes(report, "rejections") == {"UNREADABLE"}


def test_truncated_file_is_rejected(tmp_path, clean_quotes):
    data = clean_quotes.read_bytes()
    path = tmp_path / "cut.parquet"
    path.write_bytes(data[: len(data) // 2])
    assert codes(build_report("quotes", path, "LINKUSDT", DAY), "rejections") == {"UNREADABLE"}


def test_missing_file_is_rejected(tmp_path):
    report = build_report("quotes", tmp_path / "nope.parquet", "LINKUSDT", DAY)
    assert codes(report, "rejections") == {"UNREADABLE"}


def test_wrong_schema_is_rejected_and_names_the_column(tmp_path):
    path = tmp_path / "quotes.parquet"
    pq.write_table(pa.table({"update_id": [1], "bid_ticks": [1.5]}), path)
    report = build_report("quotes", path, "LINKUSDT", DAY)
    assert codes(report, "rejections") == {"WRONG_SCHEMA"}
    assert "bid_ticks" in report["rejections"][0]["message"]


def test_empty_file_is_rejected(tmp_path):
    path = tmp_path / "quotes.parquet"
    pq.write_table(QUOTE_SCHEMA.empty_table(), path)
    assert codes(build_report("quotes", path, "LINKUSDT", DAY), "rejections") == {"EMPTY_FILE"}


def test_unsorted_file_is_rejected(tmp_path):
    path = tmp_path / "quotes.parquet"
    write_quotes(
        path,
        [(1, 15781, 100, 15782, 100, 2_000, 2_006), (2, 15781, 100, 15782, 100, 1_000, 1_006)],
    )
    report = build_report("quotes", path, "LINKUSDT", DAY)
    assert codes(report, "rejections") == {"NOT_SORTED"}
    assert report["counts"]["quotes_out_of_order"] == 1


def test_wrong_tick_size_is_rejected(tmp_path):
    # Every spread is 2 ticks, so the tick table for this symbol cannot be right.
    path = tmp_path / "quotes.parquet"
    write_quotes(path, [(i, 15781, 100, 15783, 100, 1_000 * i, 1_000 * i + 6) for i in range(1, 4)])
    report = build_report("quotes", path, "LINKUSDT", DAY)
    assert codes(report, "rejections") == {"TICK_MISMATCH"}
    assert "tick" in report["rejections"][0]["message"]


def test_unknown_symbol_is_rejected_as_a_usage_error(clean_quotes):
    with pytest.raises(ValueError, match="BTCUSDT"):
        build_report("quotes", clean_quotes, "BTCUSDT", DAY)


# ---- warnings that are not rejections ----------------------------------------------------------
def test_rows_outside_the_day_are_a_warning(tmp_path):
    path = tmp_path / "quotes.parquet"
    rows = [(1, 15781, 100, 15782, 100, -500, -494)] + CLEAN_QUOTES[:2]
    rows = [(i + 1, *r[1:]) for i, r in enumerate(rows)]
    write_quotes(path, rows)
    report = build_report("quotes", path, "LINKUSDT", DAY)
    assert report["status"] == "warn"
    assert codes(report, "warnings") == {"ROWS_OUTSIDE_DAY"}
    assert report["counts"]["quotes_outside_day"] == 1


# ---- time-weighted spread, worked by hand ------------------------------------------------------
def test_time_weighted_spread_metrics(tmp_path):
    # Quote A at 0 s: bid 15781, ask 15782 (1 tick).
    # Quote B at 10 s: bid 15781, ask 15783 (2 ticks).
    # A lasts 10 s. B lasts to midnight, capped at 60 s. Weights 10 and 60: one-tick share 10/70.
    # Half spread in bps: 0.5 * (10 * 1e4/15781.5 + 60 * 2e4/15782) / 70 = 0.588375...
    path = tmp_path / "quotes.parquet"
    write_quotes(
        path,
        [(1, 15781, 100, 15782, 100, 0, 6), (2, 15781, 100, 15783, 100, 10_000, 10_006)],
    )
    m = build_report("quotes", path, "LINKUSDT", DAY)["metrics"]
    assert m["one_tick_share"] == pytest.approx(10 / 70)
    assert m["tw_half_spread_bps"] == pytest.approx(0.588375168938683)
    assert m["min_spread_ticks"] == 1
    # Mids are 15.7815 and 15.782 in price units, so the median is their average.
    assert m["median_mid"] == pytest.approx(15.78175)


# ---- hours and funding-time lag ----------------------------------------------------------------
def test_lag_by_hour_and_funding_window(tmp_path):
    h8 = 8 * HOUR
    path = tmp_path / "quotes.parquet"
    write_quotes(
        path,
        [
            (1, 15781, 100, 15782, 100, h8 + 3_000, h8 + 4_200),  # lag 1200 ms
            (2, 15781, 100, 15782, 100, h8 + 4_000, h8 + 4_006),  # lag 6 ms
            (3, 15781, 100, 15782, 100, h8 + 5_000, h8 + 5_700),  # lag 700 ms
        ],
    )
    m = build_report("quotes", path, "LINKUSDT", DAY)["metrics"]
    assert m["quotes_by_hour"][8] == 3 and sum(m["quotes_by_hour"]) == 3
    assert m["lag_gt_1s_by_hour"][8] == 1  # only the 1200 ms row exceeds 1 s
    window = m["funding_lag"]["08:00"]
    assert window["n_lag_gt_500ms"] == 2  # 1200 and 700
    assert window["first_offset_s"] == pytest.approx(4.2)
    assert window["last_offset_s"] == pytest.approx(5.7)
    assert window["max_lag_ms"] == 1200
    assert m["funding_lag"]["00:00"]["n_lag_gt_500ms"] == 0
    assert m["funding_lag"]["00:00"]["first_offset_s"] is None
    assert m["funding_lag"]["16:00"]["n_lag_gt_500ms"] == 0


# ---- trades, worked by hand --------------------------------------------------------------------
def test_trade_counts_and_severity(tmp_path):
    # Ids 100, 101, 101, 104, 105. Neighbour steps are 1, 0, 3, 1, so one jump (a step above 1)
    # missing 2 ids. Id 101 appears twice. The row with quantity 0 is a bad value.
    path = tmp_path / "trades.parquet"
    write_trades(
        path,
        [
            (100, 15781, 10, 1_000, True),
            (101, 15781, 10, 1_500, True),
            (101, 15782, 10, 2_000, False),
            (104, 15782, 0, 2_500, False),
            (105, 15782, 10, 3_000, False),
        ],
    )
    report = build_report("trades", path, "LINKUSDT", DAY)
    c, m = report["counts"], report["metrics"]
    assert c["trades_raw"] == 5
    assert (c["trades_out_of_order"], c["trades_outside_day"]) == (0, 0)
    assert c["trade_duplicate_ids"] == 1
    assert c["trades_bad_price_or_qty"] == 1
    assert (c["trade_id_jumps"], c["trades_missing"], c["trades_missing_max_jump"]) == (1, 2, 2)
    assert m["buyer_is_maker_share"] == pytest.approx(2 / 5)
    assert m["first_trade_s"] == pytest.approx(1.0)
    assert m["max_gap_s"] == pytest.approx(0.5)
    assert report["status"] == "warn"
    assert codes(report, "warnings") == {
        "TRADE_ID_JUMPS",
        "DUPLICATE_TRADE_IDS",
        "BAD_TRADE_VALUES",
    }


def test_trades_with_wrong_schema_are_rejected(tmp_path, clean_quotes):
    assert codes(build_report("trades", clean_quotes, "LINKUSDT", DAY), "rejections") == {
        "WRONG_SCHEMA"
    }


# ---- json and the command line -----------------------------------------------------------------
def test_report_is_plain_json(clean_quotes):
    report = build_report("quotes", clean_quotes, "LINKUSDT", DAY)
    assert json.loads(json.dumps(report, allow_nan=False)) == report  # no NaN, numpy or bytes


def make_data_tree(root):
    write_quotes(root / "quotes" / "LINKUSDT" / f"{DAY}.parquet", CLEAN_QUOTES)
    write_trades(
        root / "trades" / "LINKUSDT" / f"{DAY}.parquet",
        [(100 + i, 15781, 10, 1_000 * i, bool(i % 2)) for i in range(1, 6)],
    )


def test_cli_writes_one_json_per_file_and_returns_zero(tmp_path, capsys):
    make_data_tree(tmp_path / "data")
    code = main(["--symbol", "LINKUSDT", "--date", DAY, "--data", str(tmp_path / "data")])
    assert code == 0
    for kind in ("quotes", "trades"):
        path = tmp_path / "data" / "reports" / kind / "LINKUSDT" / f"{DAY}.json"
        assert json.loads(path.read_text())["status"] == "ok"
    assert "quotes LINKUSDT" in capsys.readouterr().out


def test_cli_returns_one_when_a_file_is_rejected(tmp_path, capsys):
    make_data_tree(tmp_path / "data")
    code = main(
        ["--symbol", "LINKUSDT", "--date", DAY, "--data", str(tmp_path / "data"),
         "--expected-quotes", "99"]
    )  # fmt: skip
    out = capsys.readouterr().out
    assert code == 1
    assert "reject" in out and "ROW_COUNT_MISMATCH" in out


# ---- the real file, against the consulting project's log for the same day ----------------------
REAL = Path(os.environ.get("AWL_PARQUET_DIR", Path(__file__).resolve().parents[2] / "parquet_all"))


@pytest.mark.skipif(not (REAL / "bookTicker" / "LINKUSDT").is_dir(), reason="parquet_all absent")
def test_real_link_day_matches_the_consulting_integrity_log(tmp_path):
    """Expected values are copied from the consulting project's integrity log for LINKUSDT
    2024-02-14 (derived/logs/integrity/LINKUSDT_2024-02-14.csv), computed independently."""
    convert_day("LINKUSDT", DAY, REAL, tmp_path)
    q = build_report("quotes", tmp_path / "quotes" / "LINKUSDT" / f"{DAY}.parquet", "LINKUSDT", DAY)
    t = build_report("trades", tmp_path / "trades" / "LINKUSDT" / f"{DAY}.parquet", "LINKUSDT", DAY)

    assert q["status"] in ("ok", "warn") and t["status"] in ("ok", "warn")
    qc, tc = q["counts"], t["counts"]
    assert qc["quotes_raw"] == 3_895_175
    for name in (
        "quotes_out_of_order",
        "quotes_outside_day",
        "quotes_duplicate_rows",
        "quotes_crossed",
        "quotes_locked",
        "quotes_zero_size",
        "update_id_repeated",
    ):
        assert qc[name] == 0, name  # fmt: skip
    assert tc["trades_raw"] == 879_296
    assert tc["trade_id_jumps"] == 14 and tc["trades_missing"] == 14
    assert tc["trades_missing_max_jump"] == 1
    for name in (
        "trades_out_of_order",
        "trades_outside_day",
        "trade_duplicate_ids",
        "trades_bad_price_or_qty",
    ):
        assert tc[name] == 0, name  # fmt: skip

    m = q["metrics"]
    assert (m["lag_ms_median"], m["lag_ms_p99"], m["lag_ms_max"]) == (6.0, 18.0, 1480)
    assert m["lag_negative"] == 0
    assert m["coverage_start_s"] == pytest.approx(0.016)
    assert m["coverage_end_s"] == pytest.approx(0.146)
    assert m["max_gap_s"] == pytest.approx(2.846)
    assert m["gap_p999_s"] == pytest.approx(0.675, abs=5e-4)
    assert m["n_gaps_over_30s"] == 0
    assert m["min_spread_ticks"] == 1
    assert m["one_tick_share"] == pytest.approx(0.998096, abs=2e-6)
    assert m["tw_half_spread_bps"] == pytest.approx(0.248924, abs=2e-6)
    assert m["median_mid"] == pytest.approx(20.1475, rel=1e-5)
