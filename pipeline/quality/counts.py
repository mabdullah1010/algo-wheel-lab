"""Counts for the quality report (card 1.3a). Pure functions on integer numpy arrays.

Counts are over every row in the file. A row can fall in more than one category (a duplicate
row that is also crossed counts in both), which keeps each number easy to explain. Names match
the consulting project's integrity log where both measure the same thing.
"""

import numpy as np


def order_violations(primary, secondary):
    """Adjacent pairs that go backwards: primary falls, or ties and secondary falls (spec D5)."""
    if len(primary) < 2:
        return 0
    back = primary[1:] < primary[:-1]
    tie_back = (primary[1:] == primary[:-1]) & (secondary[1:] < secondary[:-1])
    return int((back | tie_back).sum())


def quote_counts(q, day_start_ms, day_end_ms):
    """q maps column name to int64 array, for a quotes file."""
    uid, txn = q["update_id"], q["txn_ms"]
    bid, ask, bid_lots, ask_lots = q["bid_ticks"], q["ask_ticks"], q["bid_lots"], q["ask_lots"]
    n = len(uid)
    if n > 1:
        same = (uid[1:] == uid[:-1]) & (bid[1:] == bid[:-1]) & (ask[1:] == ask[:-1])
        same &= (bid_lots[1:] == bid_lots[:-1]) & (ask_lots[1:] == ask_lots[:-1])
        duplicates = int(same.sum())
        ordered = np.sort(uid)
        repeated = int((ordered[1:] == ordered[:-1]).sum())
    else:
        duplicates = repeated = 0
    return {
        "quotes_raw": n,
        "quotes_out_of_order": order_violations(txn, uid),
        "quotes_outside_day": int(((txn < day_start_ms) | (txn >= day_end_ms)).sum()),
        "quotes_duplicate_rows": duplicates,
        "quotes_crossed": int((ask < bid).sum()),
        "quotes_locked": int((ask == bid).sum()),
        "quotes_zero_size": int(
            ((bid_lots <= 0) | (ask_lots <= 0) | (bid <= 0) | (ask <= 0)).sum()
        ),
        "update_id_repeated": repeated,
    }


def trade_counts(t, day_start_ms, day_end_ms):
    """t maps column name to array, for a trades file."""
    ids, time = t["id"], t["time_ms"]
    steps = np.diff(ids) - 1 if len(ids) > 1 else np.array([], dtype=np.int64)
    jumps = steps[steps > 0]
    return {
        "trades_raw": len(ids),
        "trades_out_of_order": order_violations(time, ids),
        "trades_outside_day": int(((time < day_start_ms) | (time >= day_end_ms)).sum()),
        "trade_duplicate_ids": int(len(ids) - len(np.unique(ids))),
        "trades_bad_price_or_qty": int(((t["price_ticks"] <= 0) | (t["qty_lots"] <= 0)).sum()),
        "trade_id_jumps": int(len(jumps)),
        "trades_missing": int(jumps.sum()),
        "trades_missing_max_jump": int(jumps.max()) if len(jumps) else 0,
    }
