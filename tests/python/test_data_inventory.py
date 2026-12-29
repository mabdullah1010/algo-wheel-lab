"""Metadata-only check of the raw Parquet files. Skipped where the data is absent (CI)."""

import os
from pathlib import Path

import pyarrow.parquet as pq
import pytest

ROOT = Path(os.environ.get("AWL_PARQUET_DIR", Path(__file__).resolve().parents[2] / "parquet_all"))
SYMBOLS = ["ETHUSDT", "LINKUSDT", "MATICUSDT"]
KINDS = {
    "trades": ["id", "price", "qty", "quote_qty", "time", "is_buyer_maker", "ts"],
    "bookTicker": [
        "update_id",
        "best_bid_price",
        "best_bid_qty",
        "best_ask_price",
        "best_ask_qty",
        "transaction_time",
        "event_time",
        "ts",
    ],
}

pytestmark = pytest.mark.skipif(not ROOT.is_dir(), reason="parquet_all not present")


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("symbol", SYMBOLS)
def test_ninety_days_and_schema(kind, symbol):
    files = sorted((ROOT / kind / symbol).glob("*.parquet"))
    assert len(files) == 90
    assert files[0].stem == "2024-01-01"
    assert files[-1].stem == "2024-03-30"
    assert pq.ParquetFile(files[0]).schema_arrow.names == KINDS[kind]
