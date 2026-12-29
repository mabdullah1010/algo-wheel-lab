"""Conversion between floats and integer ticks or lots (card 1.1, spec D4 and C7).

A scale is an integer number of units per 1.0. To integers: multiply by the scale, round, and
require the result to be within TOLERANCE of a whole unit. To floats: divide by the scale. An
integer division is correctly rounded, so it returns the nearest double to the decimal value,
which is what the source files hold. (Multiplying by a float tick would not: 247226 * 0.01 is
2472.2599999999998.)
"""

import numpy as np

# How close to a whole unit a value must be, in units. A tick or lot is 1.0 in these units.
TOLERANCE = 1e-6
# Doubles hold every integer up to 2**53. Beyond that the rounding would be a guess.
MAX_EXACT = 2**53


class OffGridError(ValueError):
    """A value cannot be represented exactly as a whole number of ticks or lots."""

    code = "OFF_GRID_VALUE"


def _check_scale(scale):
    if isinstance(scale, bool) or not isinstance(scale, int | np.integer) or scale <= 0:
        raise ValueError(f"scale must be a positive integer, got {scale!r}")
    return int(scale)


def _fail(what, mask, values, reason):
    n = int(mask.sum())
    first = int(np.flatnonzero(mask)[0])
    value = float(values[first])
    raise OffGridError(f"{what}: {n} value(s) {reason}; first is {value!r} at index {first}")


def to_ints(values, scale, what):
    """Return values as int64 whole units, or raise OffGridError saying what was wrong."""
    scale = _check_scale(scale)
    arr = np.asarray(values, dtype=np.float64)

    bad = ~np.isfinite(arr)
    if bad.any():
        _fail(what, bad, arr, "are not finite")
    bad = arr < 0
    if bad.any():
        _fail(what, bad, arr, "are negative")
    scaled = arr * scale
    bad = scaled > MAX_EXACT
    if bad.any():
        _fail(what, bad, arr, "are too large to convert exactly")
    rounded = np.rint(scaled)
    bad = np.abs(scaled - rounded) > TOLERANCE
    if bad.any():
        _fail(what, bad, arr, f"are not on the 1/{scale} grid")
    return rounded.astype(np.int64)


def to_floats(units, scale):
    """Return whole units as float64 by integer division. Exact for |units| <= 2**53."""
    scale = _check_scale(scale)
    arr = np.asarray(units, dtype=np.int64)
    if arr.size and np.abs(arr).max() > MAX_EXACT:
        raise ValueError("integer too large to convert to float exactly")
    return arr / scale
