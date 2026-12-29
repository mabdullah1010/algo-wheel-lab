"""Tick and lot sizes, as integer scales (units per 1.0). Spec D4.

A scale of 100 means a tick of 0.01. Scales are integers so converting back is an integer
division, which reproduces the source floats exactly (see fixedpoint.py).

Evidence: tick sizes were read from the smallest quote spread on sampled days, and lot sizes were
checked on every trade row of all 270 trade files (no quantity off its lot grid, and the smallest
quantity equals the lot).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class SymbolSpec:
    name: str
    price_scale: int  # ticks per 1.0 of price
    qty_scale: int  # lots per 1.0 of quantity


SYMBOLS: dict[str, SymbolSpec] = {
    "ETHUSDT": SymbolSpec("ETHUSDT", price_scale=100, qty_scale=1_000),  # tick 0.01, lot 0.001
    "LINKUSDT": SymbolSpec("LINKUSDT", price_scale=1_000, qty_scale=100),  # tick 0.001, lot 0.01
    "MATICUSDT": SymbolSpec("MATICUSDT", price_scale=10_000, qty_scale=1),  # tick 0.0001, lot 1
}
