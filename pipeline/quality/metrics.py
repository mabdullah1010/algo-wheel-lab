"""Gaps, lag, spread and coverage metrics for the quality report (card 1.3b).

Output values are plain Python numbers (None where undefined), so the report is valid JSON.
Spread metrics use only valid quotes inside the day (ask above bid, positive prices and sizes),
the same set the consulting project used, so the two can be compared.
"""

import numpy as np

HOUR_MS = 3_600_000
GAP_THRESHOLD_S = 30.0  # spec E1
LAG_THRESHOLD_MS = 1_000  # spec E1
DURATION_CAP_S = 60.0  # a quote counts for at most this long in time-weighted averages
FUNDING_HOURS = (0, 8, 16)  # UTC
FUNDING_REPORT_WINDOW_MS = (-5_000, 120_000)  # where funding-time lag is described
FUNDING_QUIET_WINDOW_MS = (-5_000, 15_000)  # lag here is expected and is not a warning
FUNDING_LAG_MS = 500


def _f(x):
    x = float(x)
    return x if np.isfinite(x) else None


def _gaps(times_ms):
    if len(times_ms) < 2:
        return np.array([], dtype=np.float64)
    return np.diff(times_ms) / 1000.0


def quote_metrics(q, day_start_ms, day_end_ms, price_scale):
    txn, event = q["txn_ms"], q["event_ms"]
    lag = event - txn
    out = {
        "lag_ms_median": _f(np.median(lag)),
        "lag_ms_p99": _f(np.quantile(lag, 0.99)),
        "lag_ms_max": int(lag.max()),
        "lag_negative": int((lag < 0).sum()),
    }

    # Lag by hour (publication clock) and around funding time.
    hours = (event - day_start_ms) // HOUR_MS
    in_day = (hours >= 0) & (hours < 24)
    stale = lag > LAG_THRESHOLD_MS
    out["quotes_by_hour"] = np.bincount(hours[in_day], minlength=24).tolist()
    out["lag_gt_1s_total"] = int(stale.sum())
    out["lag_gt_1s_by_hour"] = np.bincount(hours[in_day & stale], minlength=24).tolist()
    funding, quiet = {}, np.zeros(len(event), dtype=bool)
    for h in FUNDING_HOURS:
        settle = day_start_ms + h * HOUR_MS
        lo, hi = FUNDING_REPORT_WINDOW_MS
        window = (event >= settle + lo) & (event < settle + hi) & (lag > FUNDING_LAG_MS)
        offsets = (event[window] - settle) / 1000.0
        funding[f"{h:02d}:00"] = {
            "n_lag_gt_500ms": int(window.sum()),
            "first_offset_s": _f(offsets.min()) if offsets.size else None,
            "last_offset_s": _f(offsets.max()) if offsets.size else None,
            "max_lag_ms": int(lag[window].max()) if offsets.size else None,
        }
        lo, hi = FUNDING_QUIET_WINDOW_MS
        quiet |= (event >= settle + lo) & (event < settle + hi)
    out["funding_lag"] = funding
    out["lag_gt_1s_outside_funding"] = int((stale & ~quiet).sum())

    # Gaps on both clocks, and coverage at the edges of the day.
    gaps = _gaps(txn)
    big = np.flatnonzero(gaps > GAP_THRESHOLD_S)
    largest = big[np.argsort(-gaps[big], kind="stable")[:20]]
    out["max_gap_s"] = _f(gaps.max()) if gaps.size else None
    out["gap_p999_s"] = _f(np.quantile(gaps, 0.999)) if gaps.size else None
    out["n_gaps_over_30s"] = int(len(big))
    out["gaps_over_30s"] = [
        {"start_ms": int(txn[i]), "end_ms": int(txn[i + 1]), "seconds": float(gaps[i])}
        for i in sorted(largest)
    ]
    event_gaps = _gaps(np.sort(event))
    out["max_gap_event_s"] = _f(event_gaps.max()) if event_gaps.size else None
    out["n_gaps_event_over_30s"] = int((event_gaps > GAP_THRESHOLD_S).sum())
    out["coverage_start_s"] = (int(txn[0]) - day_start_ms) / 1000.0
    out["coverage_end_s"] = (day_end_ms - int(txn[-1])) / 1000.0

    # Spread, over valid quotes inside the day.
    bid, ask = q["bid_ticks"], q["ask_ticks"]
    valid = (txn >= day_start_ms) & (txn < day_end_ms) & (ask > bid) & (bid > 0)
    valid &= (q["bid_lots"] > 0) & (q["ask_lots"] > 0)
    if not valid.any():
        out.update(min_spread_ticks=None, one_tick_share=None, tw_half_spread_bps=None)
        out["median_mid"] = None
        return out
    b, a, t = bid[valid], ask[valid], txn[valid]
    spread = a - b
    out["min_spread_ticks"] = int(spread.min())
    duration = np.minimum(np.diff(np.append(t, day_end_ms)) / 1000.0, DURATION_CAP_S)
    out["one_tick_share"] = _f(duration[spread == 1].sum() / duration.sum())
    spread_bps = 1e4 * 2.0 * spread / (a + b)  # spread over mid; the price scale cancels
    out["tw_half_spread_bps"] = _f(0.5 * (spread_bps * duration).sum() / duration.sum())
    out["median_mid"] = _f(np.median((a + b) / 2.0) / price_scale)
    return out


def trade_metrics(t, day_start_ms, day_end_ms):
    time = t["time_ms"]
    gaps = _gaps(time)
    return {
        "first_trade_s": (int(time[0]) - day_start_ms) / 1000.0,
        "last_trade_to_end_s": (day_end_ms - int(time[-1])) / 1000.0,
        "max_gap_s": _f(gaps.max()) if gaps.size else None,
        "buyer_is_maker_share": _f(t["buyer_is_maker"].mean()),
    }
