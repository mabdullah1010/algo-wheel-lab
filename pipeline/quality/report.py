"""Per-file quality report (card 1.3). Descriptive: it never changes the data.

    python -m pipeline.quality.report --symbol LINKUSDT --date 2024-02-14 --data data

Writes data/reports/<kind>/<symbol>/<date>.json for the quotes and the trades file and exits 1 if
either is rejected. Which findings reject a file and which only warn is decided in RULES below
(docs/decisions.md, card 1.3).
"""

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from pipeline.common.schema import QUOTE_SCHEMA, TRADE_SCHEMA
from pipeline.common.symbols import SYMBOLS
from pipeline.quality.counts import quote_counts, trade_counts
from pipeline.quality.metrics import quote_metrics, trade_metrics

REPORT_VERSION = 1
DAY_MS = 86_400_000
SCHEMAS = {"quotes": QUOTE_SCHEMA, "trades": TRADE_SCHEMA}

# Severity of each finding. "reject" means the file must not be used.
RULES = {
    "UNREADABLE": "reject",
    "WRONG_SCHEMA": "reject",
    "EMPTY_FILE": "reject",
    "ROW_COUNT_MISMATCH": "reject",
    "NOT_SORTED": "reject",
    "CROSSED_OR_LOCKED_BOOK": "reject",
    "TICK_MISMATCH": "reject",
    "ROWS_OUTSIDE_DAY": "warn",
    "DUPLICATE_QUOTE_ROWS": "warn",
    "UPDATE_ID_REPEATED": "warn",
    "ZERO_SIZE_QUOTES": "warn",
    "QUOTE_GAPS": "warn",
    "STALE_QUOTES": "warn",
    "NEGATIVE_LAG": "warn",
    "TRADE_ID_JUMPS": "warn",
    "DUPLICATE_TRADE_IDS": "warn",
    "BAD_TRADE_VALUES": "warn",
}


def _day_bounds(date):
    start = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=UTC)
    ms = int(start.timestamp()) * 1000
    return ms, ms + DAY_MS


def _schema_problem(schema, expected):
    got = {f.name: f.type for f in schema}
    want = {f.name: f.type for f in expected}
    parts = []
    parts += [f"missing column {n}" for n in want if n not in got]
    parts += [f"unexpected column {n}" for n in got if n not in want]
    parts += [
        f"column {n} is {got[n]}, expected {want[n]}"
        for n in want
        if n in got and got[n] != want[n]
    ]
    return "; ".join(parts)


def _finish(report, findings):
    for code, message in findings:
        key = "rejections" if RULES[code] == "reject" else "warnings"
        report[key].append({"code": code, "message": message})
    report["status"] = "reject" if report["rejections"] else "warn" if report["warnings"] else "ok"
    return report


def _quote_findings(counts, metrics):
    c, m, f = counts, metrics, []
    if c["quotes_crossed"] + c["quotes_locked"]:
        text = f"{c['quotes_crossed']} crossed and {c['quotes_locked']} locked quotes"
        f.append(("CROSSED_OR_LOCKED_BOOK", text + " (best bid must be below best ask)"))
    if c["quotes_duplicate_rows"]:
        f.append(
            ("DUPLICATE_QUOTE_ROWS", f"{c['quotes_duplicate_rows']} rows repeat the row before")
        )
    if c["update_id_repeated"]:
        f.append(("UPDATE_ID_REPEATED", f"{c['update_id_repeated']} repeated update ids"))
    if c["quotes_zero_size"]:
        f.append(("ZERO_SIZE_QUOTES", f"{c['quotes_zero_size']} quotes with a zero size or price"))
    if not m:
        return f
    if m["min_spread_ticks"] is not None and m["min_spread_ticks"] != 1:
        f.append(("TICK_MISMATCH", f"smallest spread is {m['min_spread_ticks']} ticks, expected 1: "
                  "the tick size in the symbol table does not match the data"))  # fmt: skip
    if m["n_gaps_over_30s"] or m["n_gaps_event_over_30s"]:
        text = f"{m['n_gaps_over_30s']} gaps over 30 s on the transaction clock"
        text += f" (longest {m['max_gap_s']} s), {m['n_gaps_event_over_30s']} on the event clock"
        f.append(("QUOTE_GAPS", text))
    if m["lag_gt_1s_outside_funding"]:
        f.append(("STALE_QUOTES", f"{m['lag_gt_1s_outside_funding']} quotes published more than "
                  "1 s after their transaction time, outside the funding-time window"))  # fmt: skip
    if m["lag_negative"]:
        f.append(
            ("NEGATIVE_LAG", f"{m['lag_negative']} quotes published before their transaction time")
        )
    return f


def _trade_findings(counts):
    c, f = counts, []
    if c["trade_id_jumps"]:
        f.append(("TRADE_ID_JUMPS", f"{c['trade_id_jumps']} id jumps, {c['trades_missing']} ids "
                  f"missing, largest jump {c['trades_missing_max_jump']}"))  # fmt: skip
    if c["trade_duplicate_ids"]:
        f.append(("DUPLICATE_TRADE_IDS", f"{c['trade_duplicate_ids']} repeated trade ids"))
    if c["trades_bad_price_or_qty"]:
        f.append(("BAD_TRADE_VALUES", f"{c['trades_bad_price_or_qty']} trades with a price or "
                  "quantity of zero or less"))  # fmt: skip
    return f


def build_report(kind, path, symbol, date, expected_rows=None):
    """Return the report for one converted file as a plain dict (valid JSON)."""
    if kind not in SCHEMAS:
        raise ValueError(f"kind must be 'quotes' or 'trades', got {kind!r}")
    if symbol not in SYMBOLS:
        raise ValueError(f"unknown symbol {symbol!r}; known: {', '.join(SYMBOLS)}")
    day_start, day_end = _day_bounds(date)
    report = {
        "report_version": REPORT_VERSION, "kind": kind, "symbol": symbol, "date": date,
        "file": str(path), "rows": None, "status": None,
        "rejections": [], "warnings": [], "counts": {}, "metrics": {},
    }  # fmt: skip

    try:
        pf = pq.ParquetFile(path)
        problem = _schema_problem(pf.schema_arrow, SCHEMAS[kind])
        if problem:
            return _finish(
                report, [("WRONG_SCHEMA", f"columns differ from the {kind} schema: {problem}")]
            )
        report["rows"] = pf.metadata.num_rows
        if report["rows"] == 0:
            return _finish(report, [("EMPTY_FILE", "the file has no rows")])
        table = pf.read()
    except (OSError, pa.ArrowException) as err:
        return _finish(report, [("UNREADABLE", f"{type(err).__name__}: {err}")])

    data = {name: table.column(name).to_numpy() for name in table.column_names}
    findings = []
    if expected_rows is not None and expected_rows != report["rows"]:
        findings.append(
            ("ROW_COUNT_MISMATCH", f"file has {report['rows']} rows, expected {expected_rows}")
        )
    if kind == "quotes":
        counts = quote_counts(data, day_start, day_end)
        ordered = counts["quotes_out_of_order"] == 0
        metrics = (
            quote_metrics(data, day_start, day_end, SYMBOLS[symbol].price_scale) if ordered else {}
        )
        late = [("ROWS_OUTSIDE_DAY", f"{counts['quotes_outside_day']} quotes outside {date}")]
        findings += _quote_findings(counts, metrics)
        out_of_order, outside = counts["quotes_out_of_order"], counts["quotes_outside_day"]
    else:
        counts = trade_counts(data, day_start, day_end)
        ordered = counts["trades_out_of_order"] == 0
        metrics = trade_metrics(data, day_start, day_end) if ordered else {}
        late = [("ROWS_OUTSIDE_DAY", f"{counts['trades_outside_day']} trades outside {date}")]
        findings += _trade_findings(counts)
        out_of_order, outside = counts["trades_out_of_order"], counts["trades_outside_day"]
    if out_of_order:
        findings.append(("NOT_SORTED", f"{out_of_order} rows go backwards in (time, id) order"))
    if outside:
        findings += late
    report["counts"], report["metrics"] = counts, metrics
    return _finish(report, findings)


def write_report(report, out_root):
    path = Path(out_root) / report["kind"] / report["symbol"] / f"{report['date']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    tmp.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    os.replace(tmp, path)
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--symbol", required=True, choices=sorted(SYMBOLS))
    parser.add_argument("--date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--data", default="data", help="root of the converted integer files")
    parser.add_argument("--out", default=None, help="report folder (default: <data>/reports)")
    parser.add_argument(
        "--expected-quotes", type=int, default=None, help="row count of the raw file"
    )
    parser.add_argument(
        "--expected-trades", type=int, default=None, help="row count of the raw file"
    )
    args = parser.parse_args(argv)
    data = Path(args.data)
    out = Path(args.out) if args.out else data / "reports"
    expected = {"quotes": args.expected_quotes, "trades": args.expected_trades}
    rejected = False
    for kind in ("quotes", "trades"):
        path = data / kind / args.symbol / f"{args.date}.parquet"
        report = build_report(kind, path, args.symbol, args.date, expected[kind])
        write_report(report, out)
        findings = [f["code"] for f in report["rejections"] + report["warnings"]]
        detail = ": " + ", ".join(findings) if findings else ""
        print(
            f"{kind} {args.symbol} {args.date}: {report['status']} ({report['rows']} rows){detail}"
        )
        rejected |= report["status"] == "reject"
    return 1 if rejected else 0


if __name__ == "__main__":
    sys.exit(main())
