"""Ingest one symbol-day: convert, verify the round trip, write the quality report (card 1.4).

    python -m pipeline.ingest --symbol LINKUSDT --date 2024-02-14 --src parquet_all --out data

Returns one verdict. A day is accepted only if nothing rejects it. Each rejection carries the
stage that found it (convert, verify or quality), the file kind, a code and a readable message.
Warnings are listed but do not reject.
"""

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

from pipeline.common.fixedpoint import OffGridError
from pipeline.common.symbols import SYMBOLS
from pipeline.convert.convert_day import ConversionError, convert_quotes, convert_trades
from pipeline.convert.verify import VerificationError, verify_round_trip
from pipeline.quality.report import build_report, write_report

SOURCE_FOLDER = {"quotes": "bookTicker", "trades": "trades"}
CONVERTERS = {"quotes": convert_quotes, "trades": convert_trades}


@dataclass(frozen=True)
class Reason:
    stage: str
    kind: str
    code: str
    message: str


@dataclass
class Verdict:
    symbol: str
    date: str
    reasons: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def accepted(self):
        return not self.reasons


def ingest_day(symbol, date, src_root, out_root, expected_quotes=None, expected_trades=None):
    """Ingest the quote and trade files of one symbol-day and return the verdict."""
    src_root, out_root = Path(src_root), Path(out_root)
    expected = {"quotes": expected_quotes, "trades": expected_trades}
    verdict = Verdict(symbol, date)
    for kind in ("quotes", "trades"):
        src = src_root / SOURCE_FOLDER[kind] / symbol / f"{date}.parquet"
        dst = out_root / kind / symbol / f"{date}.parquet"
        try:
            CONVERTERS[kind](src, dst, symbol)
        except (ConversionError, OffGridError) as err:
            verdict.reasons.append(Reason("convert", kind, err.code, str(err)))
            continue
        try:
            verify_round_trip(kind, src, dst, symbol)
        except VerificationError as err:
            verdict.reasons.append(Reason("verify", kind, "ROUND_TRIP_MISMATCH", str(err)))
            continue
        report = build_report(kind, dst, symbol, date, expected[kind])
        write_report(report, out_root / "reports")
        for item in report["rejections"]:
            verdict.reasons.append(Reason("quality", kind, item["code"], item["message"]))
        for item in report["warnings"]:
            verdict.warnings.append(Reason("quality", kind, item["code"], item["message"]))
    return verdict


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--symbol", required=True, choices=sorted(SYMBOLS))
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--src", default="parquet_all", help="root of the float Parquet files")
    parser.add_argument("--out", default="data", help="root of the integer output")
    parser.add_argument(
        "--expected-quotes", type=int, default=None, help="row count of the raw file"
    )
    parser.add_argument(
        "--expected-trades", type=int, default=None, help="row count of the raw file"
    )
    args = parser.parse_args(argv)
    verdict = ingest_day(
        args.symbol, args.date, args.src, args.out, args.expected_quotes, args.expected_trades
    )
    print(f"{args.symbol} {args.date}: {'accepted' if verdict.accepted else 'rejected'}")
    for label, items in (("reject", verdict.reasons), ("warning", verdict.warnings)):
        for r in items:
            print(f"  {label}: {r.kind} {r.stage} {r.code}: {r.message}")
    return 0 if verdict.accepted else 1


if __name__ == "__main__":
    sys.exit(main())
