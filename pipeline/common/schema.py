"""Output schemas for the integer data store (card 1.2, milestone 1 cards).

Prices are in ticks and quantities in lots (spec D4). Times are epoch milliseconds (UTC), kept as
plain integers so Python, Spark and C++ all read them the same way. Both quote clocks are kept
(spec D3): `txn_ms` is transaction_time, `event_ms` is event_time.
"""

import pyarrow as pa

ROW_GROUP_ROWS = 1_048_576
ZSTD_LEVEL = 3

QUOTE_SCHEMA = pa.schema(
    [
        pa.field("update_id", pa.int64(), nullable=False),
        pa.field("bid_ticks", pa.int64(), nullable=False),
        pa.field("bid_lots", pa.int64(), nullable=False),
        pa.field("ask_ticks", pa.int64(), nullable=False),
        pa.field("ask_lots", pa.int64(), nullable=False),
        pa.field("txn_ms", pa.int64(), nullable=False),
        pa.field("event_ms", pa.int64(), nullable=False),
    ]
)

TRADE_SCHEMA = pa.schema(
    [
        pa.field("id", pa.int64(), nullable=False),
        pa.field("price_ticks", pa.int64(), nullable=False),
        pa.field("qty_lots", pa.int64(), nullable=False),
        pa.field("time_ms", pa.int64(), nullable=False),
        pa.field("buyer_is_maker", pa.bool_(), nullable=False),
    ]
)
