"""Convert one symbol-day from the float Parquet files to the integer schema (card 1.2).

    python -m pipeline.convert.convert_day --symbol LINKUSDT --date 2024-02-14 \
        --src parquet_all --out data

Reads the source one row group at a time, so a large ETH day does not have to fit in memory.
Rows are never filtered, repaired or reordered: the source must already be in the order the spec
requires (D5), and if it is not, conversion stops with the first offending row. The output is
written to a temporary file and renamed, so a failure leaves nothing behind and never damages an
existing output.
"""

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from pipeline.common.fixedpoint import OffGridError, to_ints
from pipeline.common.schema import QUOTE_SCHEMA, ROW_GROUP_ROWS, TRADE_SCHEMA, ZSTD_LEVEL
from pipeline.common.symbols import SYMBOLS


class ConversionError(Exception):
    """The source file cannot be converted. `code` names the kind of problem (see ingest.py)."""

    def __init__(self, message, code="CONVERSION_ERROR"):
        super().__init__(message)
        self.code = code


class SourceNotSortedError(ConversionError):
    """The source is not in the order the spec requires."""

    def __init__(self, message):
        super().__init__(message, "SOURCE_NOT_SORTED")


@dataclass(frozen=True)
class ConvertResult:
    kind: str
    symbol: str
    src: Path
    dst: Path
    rows_in: int
    rows_out: int


# Source columns each kind needs, with how to read them.
QUOTE_SOURCE = [
    ("update_id", "int"),
    ("best_bid_price", "price"),
    ("best_bid_qty", "qty"),
    ("best_ask_price", "price"),
    ("best_ask_qty", "qty"),
    ("transaction_time", "ms"),
    ("event_time", "ms"),
]
TRADE_SOURCE = [
    ("id", "int"),
    ("price", "price"),
    ("qty", "qty"),
    ("time", "ms"),
    ("is_buyer_maker", "bool"),
]


def _column(table, name, src):
    col = table.column(name)
    if col.null_count:
        raise ConversionError(
            f"{src}: column {name!r} has {col.null_count} null value(s)", "NULL_VALUE"
        )
    return col.combine_chunks()


def _read(table, name, kind, spec, src, group_start):
    col = _column(table, name, src)
    if kind == "ms":
        t = col.type
        if not (pa.types.is_timestamp(t) and t.unit == "ms"):
            raise ConversionError(
                f"{src}: column {name!r} is {t}, expected a millisecond timestamp", "SOURCE_SCHEMA"
            )
        return col.cast(pa.int64()).to_numpy()
    if kind == "int":
        if col.type != pa.int64():
            raise ConversionError(
                f"{src}: column {name!r} is {col.type}, expected int64", "SOURCE_SCHEMA"
            )
        return col.to_numpy()
    if kind == "bool":
        if col.type != pa.bool_():
            raise ConversionError(
                f"{src}: column {name!r} is {col.type}, expected bool", "SOURCE_SCHEMA"
            )
        return col.to_numpy(zero_copy_only=False)
    if col.type != pa.float64():
        raise ConversionError(
            f"{src}: column {name!r} is {col.type}, expected double", "SOURCE_SCHEMA"
        )
    scale = spec.price_scale if kind == "price" else spec.qty_scale
    try:
        return to_ints(col.to_numpy(), scale, name)
    except OffGridError as err:
        raise OffGridError(f"{src} (row group starting at row {group_start}): {err}") from err


def _check_order(src, names, keys, previous, start_row):
    """Keys are (primary, secondary) int arrays. Raise at the first row that goes backwards."""
    primary, secondary = keys
    if previous is not None:
        primary = np.concatenate(([previous[0]], primary))
        secondary = np.concatenate(([previous[1]], secondary))
        first_row = start_row - 1
    else:
        first_row = start_row
    if len(primary) < 2:
        return
    back = primary[1:] < primary[:-1]
    tie_back = (primary[1:] == primary[:-1]) & (secondary[1:] < secondary[:-1])
    bad = np.flatnonzero(back | tie_back)
    if not bad.size:
        return
    i = int(bad[0])
    row = first_row + i + 1
    if back[i]:
        raise SourceNotSortedError(
            f"{src}: {names[0]} goes backwards at row {row}: {primary[i]} then {primary[i + 1]}"
        )
    raise SourceNotSortedError(
        f"{src}: {names[1]} goes backwards at row {row} within {names[0]} {primary[i]}: "
        f"{secondary[i]} then {secondary[i + 1]}"
    )


def _convert(kind, src, dst, symbol, source_cols, schema, build, order_names, order_keys):
    if symbol not in SYMBOLS:
        raise ConversionError(
            f"unknown symbol {symbol!r}; known: {', '.join(SYMBOLS)}", "UNKNOWN_SYMBOL"
        )
    spec = SYMBOLS[symbol]
    src, dst = Path(src), Path(dst)
    try:
        pf = pq.ParquetFile(src)
    except FileNotFoundError as err:
        raise ConversionError(f"{src}: file not found", "SOURCE_MISSING") from err
    except (OSError, pa.ArrowException) as err:
        raise ConversionError(
            f"{src}: cannot be read as Parquet ({type(err).__name__}: {err})", "SOURCE_UNREADABLE"
        ) from err
    present = set(pf.schema_arrow.names)
    for name, _ in source_cols:
        if name not in present:
            raise ConversionError(f"{src}: missing column {name!r}", "SOURCE_SCHEMA")

    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.tmp-{os.getpid()}")
    writer = None
    rows_in = rows_out = 0
    previous = None
    try:
        writer = pq.ParquetWriter(
            tmp, schema, compression="zstd", compression_level=ZSTD_LEVEL, use_dictionary=False
        )
        for g in range(pf.num_row_groups):
            try:
                table = pf.read_row_group(g, columns=[name for name, _ in source_cols])
            except (OSError, pa.ArrowException) as err:
                raise ConversionError(
                    f"{src}: row group {g} cannot be read ({type(err).__name__}: {err})",
                    "SOURCE_UNREADABLE",
                ) from err
            values = {
                name: _read(table, name, how, spec, src, rows_in) for name, how in source_cols
            }
            keys = order_keys(values)
            _check_order(src, order_names, keys, previous, rows_in)
            if len(keys[0]):
                previous = (keys[0][-1], keys[1][-1])
            out = pa.Table.from_arrays(build(values), schema=schema)
            writer.write_table(out, row_group_size=ROW_GROUP_ROWS)
            rows_in += table.num_rows
            rows_out += out.num_rows
        writer.close()
        writer = None
        os.replace(tmp, dst)
    except BaseException:
        if writer is not None:
            try:
                writer.close()
            except Exception:  # the original error is the one that matters
                pass
        tmp.unlink(missing_ok=True)
        raise
    return ConvertResult(kind, symbol, src, dst, rows_in, rows_out)


def convert_quotes(src, dst, symbol):
    return _convert(
        "quotes",
        src,
        dst,
        symbol,
        QUOTE_SOURCE,
        QUOTE_SCHEMA,
        lambda v: [
            v["update_id"],
            v["best_bid_price"],
            v["best_bid_qty"],
            v["best_ask_price"],
            v["best_ask_qty"],
            v["transaction_time"],
            v["event_time"],
        ],
        ("transaction_time", "update_id"),
        lambda v: (v["transaction_time"], v["update_id"]),
    )


def convert_trades(src, dst, symbol):
    return _convert(
        "trades",
        src,
        dst,
        symbol,
        TRADE_SOURCE,
        TRADE_SCHEMA,
        lambda v: [v["id"], v["price"], v["qty"], v["time"], v["is_buyer_maker"]],
        ("time", "id"),
        lambda v: (v["time"], v["id"]),
    )


def convert_day(symbol, date, src_root, out_root):
    """Convert the quote and trade files of one symbol-day: <root>/<kind>/<symbol>/<date>."""
    src_root, out_root = Path(src_root), Path(out_root)
    q = convert_quotes(
        src_root / "bookTicker" / symbol / f"{date}.parquet",
        out_root / "quotes" / symbol / f"{date}.parquet",
        symbol,
    )
    t = convert_trades(
        src_root / "trades" / symbol / f"{date}.parquet",
        out_root / "trades" / symbol / f"{date}.parquet",
        symbol,
    )
    return [q, t]


def main(argv=None):
    from pipeline.convert.verify import VerificationError, verify_round_trip

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--symbol", required=True, choices=sorted(SYMBOLS))
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--src", default="parquet_all", help="root of the float Parquet files")
    parser.add_argument("--out", default="data", help="root of the integer output")
    args = parser.parse_args(argv)
    try:
        for r in convert_day(args.symbol, args.date, args.src, args.out):
            source_rows = pq.ParquetFile(r.src).metadata.num_rows
            verify_round_trip(r.kind, r.src, r.dst, r.symbol)
            print(
                f"{r.kind} {r.symbol} {args.date}: source rows {source_rows} (metadata) "
                f"-> converted rows {r.rows_out}; round trip verified"
            )
    except (ConversionError, OffGridError, VerificationError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
