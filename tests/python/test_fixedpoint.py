"""Card 1.1: conversion between floats and integer ticks or lots.

The worked examples below are hand-computed. They are the expected answers: do not change
one to make a test pass. Each is a decimal string from the Binance files, so the float is the
nearest double to that decimal.
"""

import numpy as np
import pytest

from pipeline.common.fixedpoint import OffGridError, to_floats, to_ints
from pipeline.common.symbols import SYMBOLS


def ints(values, scale, what="price"):
    return to_ints(np.array(values, dtype=np.float64), scale, what)


# ---- exact values, worked by hand: value * scale ----------------------------------------------
def test_eth_price_in_ticks():
    # 2472.26 with tick 0.01 (scale 100) is 247226 ticks.
    assert ints([2472.26, 2457.02], 100).tolist() == [247226, 245702]


def test_matic_price_in_ticks():
    # 0.7871 with tick 0.0001 (scale 10000) is 7871 ticks.
    assert ints([0.7871, 0.787], 10_000).tolist() == [7871, 7870]


def test_link_price_in_ticks():
    # 15.781 with tick 0.001 (scale 1000) is 15781 ticks.
    assert ints([15.781], 1_000).tolist() == [15781]


def test_quantities_in_lots():
    # ETH 0.034 with lot 0.001 is 34 lots. MATIC lot is 1, so 90.0 is 90 lots.
    assert ints([0.034, 450.726], 1_000, "qty").tolist() == [34, 450726]
    assert ints([90.0, 348337.0], 1, "qty").tolist() == [90, 348337]


def test_float_error_is_not_an_error():
    # 0.1 + 0.2 is 0.30000000000000004 in floating point, which is 3 units of 0.1.
    assert ints([0.1 + 0.2], 10).tolist() == [3]


def test_zero_is_allowed_and_output_is_int64():
    out = ints([0.0, 1.0], 100)
    assert out.tolist() == [0, 100]
    assert out.dtype == np.int64


def test_empty_input():
    out = ints([], 100)
    assert out.shape == (0,)
    assert out.dtype == np.int64


# ---- rejections: every one says what was wrong ------------------------------------------------
def test_off_grid_value_is_rejected_with_value_and_position():
    # 2472.265 is half a tick on a 0.01 grid.
    with pytest.raises(OffGridError) as err:
        ints([2472.26, 2472.265], 100, "price")
    message = str(err.value)
    assert "price" in message
    assert "2472.265" in message
    assert "index 1" in message
    assert "1/100" in message


def test_off_grid_message_counts_all_bad_values():
    with pytest.raises(OffGridError, match="3 value"):
        ints([0.005, 0.01, 0.015, 0.025], 100)


def test_value_just_past_tolerance_is_rejected():
    # 1e-5 of a unit off: beyond the 1e-6 tolerance.
    with pytest.raises(OffGridError):
        ints([1.0 + 1e-5 / 100], 100)


@pytest.mark.parametrize("bad", [-0.01, -1e9])
def test_negative_is_rejected(bad):
    with pytest.raises(OffGridError, match="negative"):
        ints([bad], 100)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_is_rejected(bad):
    with pytest.raises(OffGridError, match="not finite"):
        ints([1.0, bad], 100)


def test_too_large_to_be_exact_is_rejected():
    # Above 2**53 units a double no longer holds every integer, so the answer would be a guess.
    with pytest.raises(OffGridError, match="too large"):
        ints([1e300], 100)
    with pytest.raises(OffGridError, match="too large"):
        ints([float(2**53 + 2)], 1)


def test_largest_exact_value_is_accepted():
    assert ints([float(2**53)], 1).tolist() == [2**53]


def test_bad_scale_is_rejected():
    for scale in (0, -100, 2.5):
        with pytest.raises(ValueError, match="scale"):
            ints([1.0], scale)


# ---- converting back reproduces the source float exactly --------------------------------------
@pytest.mark.parametrize(
    ("text", "scale"),
    [("2472.26", 100), ("0.7871", 10_000), ("15.781", 1_000), ("0.001", 1_000), ("4091.65", 100)],
)
def test_round_trip_from_decimal_text(text, scale):
    source = np.array([float(text)])
    assert to_floats(to_ints(source, scale, "price"), scale).tolist() == source.tolist()


def test_round_trip_is_exact_over_many_values():
    rng = np.random.default_rng(0)  # seed passed explicitly
    units = rng.integers(0, 10_000_000, size=100_000)
    source = np.array([float(f"{u / 100:.2f}") for u in units[:2000]])  # nearest doubles
    assert np.array_equal(to_floats(to_ints(source, 100, "price"), 100), source)
    assert np.array_equal(to_ints(to_floats(units, 100), 100, "price"), units)


# ---- the symbol table --------------------------------------------------------------------------
def test_symbol_scales():
    # Ticks: ETH 0.01, LINK 0.001, MATIC 0.0001. Lots: ETH 0.001, LINK 0.01, MATIC 1.
    assert (SYMBOLS["ETHUSDT"].price_scale, SYMBOLS["ETHUSDT"].qty_scale) == (100, 1_000)
    assert (SYMBOLS["LINKUSDT"].price_scale, SYMBOLS["LINKUSDT"].qty_scale) == (1_000, 100)
    assert (SYMBOLS["MATICUSDT"].price_scale, SYMBOLS["MATICUSDT"].qty_scale) == (10_000, 1)
    assert set(SYMBOLS) == {"ETHUSDT", "LINKUSDT", "MATICUSDT"}
