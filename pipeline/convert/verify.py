"""Check that a converted file reproduces its source exactly (card 1.2, part of the gate).

Every integer is converted back to the source's float and compared with it, bit for bit. Times,
IDs and flags are compared directly. The first difference is reported with its column and row.
"""

from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from pipeline.common.fixedpoint import to_floats
from pipeline.common.schema import ROW_GROUP_ROWS
from pipeline.common.symbols import SYMBOLS

# (source column, converted column, how to compare)
PAIRS = {
    "quotes": [
        ("update_id", "update_id", "int"),
        ("best_bid_price", "bid_ticks", "price"),
        ("best_bid_qty", "bid_lots", "qty"),
        ("best_ask_price", "ask_ticks", "price"),
        ("best_ask_qty", "ask_lots", "qty"),
        ("transaction_time", "txn_ms", "ms"),
        ("event_time", "event_ms", "ms"),
    ],
    "trades": [
        ("id", "id", "int"),
        ("price", "price_ticks", "price"),
        ("qty", "qty_lots", "qty"),
        ("time", "time_ms", "ms"),
        ("is_buyer_maker", "buyer_is_maker", "bool"),
    ],
}


class VerificationError(Exception):
    """The converted file differs from its source."""


def _read_range(pf, columns, start, stop):
    """Rows [start, stop) of the given columns, reading only the row groups that overlap."""
    meta = pf.metadata
    tables, offset = [], 0
    for g in range(meta.num_row_groups):
        n = meta.row_group(g).num_rows
        if offset + n > start and offset < stop:
            t = pf.read_row_group(g, columns=columns)
            tables.append(
                t.slice(max(start - offset, 0), min(stop, offset + n) - max(start, offset))
            )
        offset += n
    return pa.concat_tables(tables) if tables else pf.schema_arrow.empty_table().select(columns)


def _as_numpy(col, how):
    col = col.combine_chunks()
    if how == "ms":
        return col.cast(pa.int64()).to_numpy()
    if how == "bool":
        return col.to_numpy(zero_copy_only=False)
    return col.to_numpy()


def verify_round_trip(kind, src, dst, symbol):
    """Return the number of rows checked, or raise VerificationError."""
    src, dst = Path(src), Path(dst)
    spec = SYMBOLS[symbol]
    src_pf, dst_pf = pq.ParquetFile(src), pq.ParquetFile(dst)
    n_src, n_dst = src_pf.metadata.num_rows, dst_pf.metadata.num_rows
    if n_src != n_dst:
        raise VerificationError(f"{dst}: has {n_dst} rows but the source {src} has {n_src} rows")
    pairs = PAIRS[kind]
    for start in range(0, n_src, ROW_GROUP_ROWS):
        stop = min(start + ROW_GROUP_ROWS, n_src)
        a = _read_range(src_pf, [p[0] for p in pairs], start, stop)
        b = _read_range(dst_pf, [p[1] for p in pairs], start, stop)
        for source_name, out_name, how in pairs:
            expected = _as_numpy(a.column(source_name), how)
            got = _as_numpy(b.column(out_name), how if how in ("ms", "bool") else "int")
            if how in ("price", "qty"):
                scale = spec.price_scale if how == "price" else spec.qty_scale
                back = to_floats(got, scale)
            else:
                back = got
            bad = np.flatnonzero(back != expected)
            if bad.size:
                i = int(bad[0])
                raise VerificationError(
                    f"{dst}: column {out_name} differs from source column {source_name} at "
                    f"row {start + i}: source {expected[i]!r}, file has {got[i]!r} "
                    f"(converts back to {back[i]!r})"
                )
    return n_src
