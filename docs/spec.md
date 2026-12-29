# Algo wheel lab: specification (v1)

Status: all items from draft 0 are DECIDED. Rationale and rejected alternatives are in `docs/decisions.md`, under the same IDs. If this file is silent or contradicts itself, stop and ask. Do not guess.

Scope: data and clocks, orders, cost, fills, algorithms, exclusions. Experiment designs are in the plan.

## 1. Data and clocks

- **D1.** Inputs: `parquet_all/trades/<SYMBOL>/<date>.parquet` and `parquet_all/bookTicker/<SYMBOL>/<date>.parquet`, for ETHUSDT, LINKUSDT and MATICUSDT, 2024-01-01 to 2024-03-30 (90 days).
- **D2.** Quotes are best bid and best ask with sizes. There is no depth beyond level one.
- **D3. Two clocks, two roles.**
  - *Matching clock* (exchange truth): quotes by `transaction_time`, trades by `time`. Used for fills, queue accounting and the state a delayed order meets.
  - *Visibility clock* (what a trader could have seen): quotes by `event_time` (the file's `ts`), trades by `time`. Used for every algorithm decision and for the arrival mid price.
  - The two clocks differ by about 6 ms on typical quotes and by more than a second around funding settlement (00:00, 08:00 and 16:00 UTC) and on a few bad days.
  - Trades have no separate visibility stamp, so they are visible at `time`. This is a limit and is stated in the write-up.
- **D4.** Prices are integers in ticks (ETH 0.01, LINK 0.001, MATIC 0.0001). Quantities are integers in lots (ETH 0.001, LINK 0.01, MATIC 1). Both were checked on every trade row of all 270 trade files: no quantity is off its lot grid, and the smallest quantities equal the lot sizes.
- **D5.** Order quotes by `update_id` within a symbol-day. Order trades by `id`. Rows out of order are counted in the quality report and sorted by timestamp, then by that id.
- **D6.** The first trade of a day can be up to about 4.5 seconds after midnight UTC and the first quote up to about 5.7 seconds. Orders never start before 10 seconds into a slot (O1), which clears both.

## 2. Orders

A parent order has a side, a quantity, an arrival time `t0` and a deadline `t0 + 10 min`. Algorithms split it into child orders.

- **Slots.** One order per symbol in each 15-minute slot of the UTC day (96 a day, starting at 00:00). Orders in the same symbol never overlap. Planned count: 25,920, of which 8,640 are in the test split. The analysed count is lower after exclusions (O7).
- **O1.** The start offset within a slot is uniform on [10 s, 5 min]. Quotes lag by more than 500 ms only about 2 to 7.5 s after 00:00, 08:00 and 16:00 UTC, so the minimum offset also clears the funding-time lag.
- **O2.** Randomness: one stream per (symbol, day), seeded from a master seed through a documented hash. No hidden global randomness.
- **O3.** Side: buy or sell with probability 1/2, independently for each order.
- **O4.** Size: 1%, 3% or 10% of the median 10-minute volume, chosen with equal probability, independently of side.
  - Volume is in base units, over non-overlapping 10-minute windows.
  - Grouped by symbol and New York hour, pooled over training days (1 Jan to 14 Feb), weekdays and weekends together.
  - The bucket uses the New York hour of `t0`. March orders use training-day quantities.
- **O5.** Round the quantity to the nearest whole lot, at least one lot. Report realised percentages.
- **O6.** The algorithm acts from `t0` to `t0 + 10 min`. At the deadline any unfilled resting quantity is cancelled (the cancel delay applies) and the remainder is crossed at the best opposite price, quote by quote, until complete. The cost is measured at the last fill, even if that is after the deadline. The longest sweep is recorded as a diagnostic. If a sweep cannot finish before the end of the symbol-day data, the order is excluded for all algorithms.
- **O7.** The analysed set is what remains after exclusions. Excluded orders are not replaced. Reports state the planned and the analysed counts.
- **Size labelling.** The 10% bucket is far larger than the displayed depth and is outside the range where the consulting cost-versus-size curve was measured. It is labelled "outside calibration" in every table, and headline results are reported with and without it.

## 3. Cost

`Y_ik = 10^4 * s_i * (Pbar_ik - M_i0) / M_i0`, with `s_i` = +1 for a buy and -1 for a sell. `Pbar_ik` is the average fill price of order `i` under algorithm `k`. `M_i0` is the arrival mid price.

- **C1.** `M_i0` uses the last quote with `event_time` strictly before `t0`.
- **C2.** Mid is `(best_bid + best_ask) / 2`, held as integer half-ticks.
- **C3.** `Pbar` is the quantity-weighted average over all fills, including the deadline sweep. Fees are a separate term: `Y_after_fees = Y + fee_bps`, where `fee_bps` is the quantity-weighted average of the maker and taker rates, negative for rebates. The main result uses zero fees.
- **C4.** The order's own consumption of displayed size is tracked. While a quote is unchanged, the same displayed quantity cannot be taken twice. When a new quote arrives, its displayed size is treated as fresh.
- **C5.** Main result: a crossing child fills at the best opposite price up to the displayed size, and the rest waits for the next quote. This understates the cost of orders larger than the displayed depth. Sensitivity run: add a cost to quantity above the displayed size, calibrated to the consulting cost-versus-size curve.
- **C6.** A fill is a maker fill if it happens while the order rests at its limit price. A crossing child, and any deadline sweep, are taker fills.
- **C7.** Sums of price times quantity use 128-bit integers. The ratio and the factor 10^4 are applied once at the end, in double precision, for output only. No floating-point type appears in book, queue or fill logic.
- **Fee presets.** Zero (main result), Base and Rebate. The rates are in `docs/decisions.md` and are to be confirmed in milestone 0.

## 4. Fills

All events of one symbol are merged into a stream on the matching clock.

- **F1.** Within one millisecond, trades are processed before quote updates. Quote updates in the same millisecond follow `update_id`. A quote's size drop is first attributed to trades at the same price in that millisecond, and only the rest to cancellations. A decision at time `t` still sees only events visible strictly before `t`.
- **F10.** A child decided at `t` takes effect at `t + delay`, with delay 50 ms in the main result and 0 and 200 ms as tests. A crossing child meets the last quote with `transaction_time <= t + delay`.
- **Crossing child.** It fills at the best opposite price, up to the displayed size (reduced by C4). The rest waits for the next quote.
- **Passive child.** A buy rests at the best bid, a sell at the best ask, at the quote it meets at activation. Three rules:

| Rule | A passive buy fills when | Role |
| --- | --- | --- |
| Strict | A trade prints below the order's price | Pessimistic bound |
| Queue | Trades at the order's price have used up the queue ahead, or a trade prints below it | Main result |
| Touch | A trade prints at or below the order's price | Optimistic bound |

A passive sell mirrors this: above the price for Strict, at or above for Touch, and buyer-initiated trades for the queue.

- **F2.** At activation the order joins behind the full displayed size at its price in the last quote with `transaction_time <= t + delay`. At a price with no displayed size, the queue ahead is zero.
- **F3.** Only trades initiated against the resting side reduce the queue: sell-initiated prints (`is_buyer_maker = true`) at the order's price for a buy, buy-initiated prints (`is_buyer_maker = false`) for a sell. A trade beyond the order's price clears the queue and fills the order. On 5 sampled days per symbol, 99.84 to 99.99% of trades at the quoted bid or ask carry the side label the quote implies.
- **F4.** No rule fills more than was traded. Strict and Touch fill `min(remaining, trade quantity)` at the order's price. Queue fills `min(remaining, trade quantity beyond the queue ahead)` for a print at the price, and `min(remaining, trade quantity)` for a print beyond it. Partial fills accumulate.
- **F5.** Cancellation share alpha (0.5 main, 0 and 1 tested). For each quote update at the order's price: `drop = previous size - new size`, minus trades attributed by F1. A positive remainder reduces the queue ahead by `alpha * remainder`. A rise in displayed size leaves the queue ahead unchanged. The queue ahead never exceeds the displayed size.
- **F6.** The best bid rises above a resting buy: the queue estimate is frozen. When the level is again the best bid, the queue ahead is `min(frozen value, displayed size)`. While frozen, a print beyond the order's price still fills it under all rules.
- **F7.** The best bid falls below a resting buy: set the queue ahead to zero. Queue and Touch fill on a sell-initiated print at or below the price. Strict still needs a print strictly below.
- **F8.** The best ask reaches a resting buy: it fills at its own limit price for `min(remaining, displayed ask size)`, under all three rules, and the remainder keeps resting. A missing or zero ask size skips the event. Sells mirror this.
- **F9.** Every action takes effect after the delay, including cancels. Fills between a cancel decision and its effect count.
- **F11.** For queue depletion, prints with the same timestamp, side and price reduce the queue by their sum. A run of prints across several prices cannot be resolved with best-level data. State this as a limit.

## 5. Algorithms

All implement one C++ interface. The live path calls the same code.

- **A1.** Decisions are made on a fixed 1-second grid from `t0`, and also when a fill occurs. Fills and queue updates are handled event by event. The grid spacing is a parameter, tested at 0.1 s and 5 s.
- **A2.** An algorithm sees only events visible strictly before the decision time, from its own symbol only.
- **Immediate.** One crossing child for the full quantity at `t0`, followed by the sweep rule until complete.
- **A3. TWAP.** 60 equal slices, one every 10 seconds from `t0`, each crossing. The last slice takes the lot remainder. Quantity not filled in a slice carries into the next.
- **A4. VWAP.** Slices follow a curve from training days: volume per minute of the order's 10-minute window, by symbol, New York hour and minute of the hour. Slices cross. Measure the difference from TWAP in milestone 4 and report it, even if it is negligible.
- **A5. Passive.** The schedule is a straight line from zero to the full quantity over 10 minutes. At each decision time the algorithm keeps one resting order at the best price for the part of the scheduled quantity not yet filled. If the best price moves, it cancels and reposts at the new best price and loses its queue position. If cumulative fills lag the schedule by more than one TWAP slice, it sends a crossing child for the shortfall. At the deadline the standard sweep applies (O6). A variant that never reposts is tested.
- **Learned.** Specified in milestone 7.

## 6. Exclusions

- **E1.** An order is excluded for every algorithm if, between `t0` and the end of its last fill under any algorithm, either:
  - a gap between consecutive quotes exceeds 30 seconds, measured on either clock, or
  - any quote has `event_time - transaction_time` greater than 1 second.

  Whole days 3 Jan, 28 Feb and 8 Mar are excluded for all symbols, matching the consulting project. 9 Jan and 15 Mar are not excluded as days. Their bad stretches are handled by the rule above. Thresholds are parameters, fixed before the test split is opened.
- **E2.** Exclusion is decided per order, except the whole days above, which apply to all symbols. An order is excluded for all algorithms or for none.
- **Report.** The milestone 1 quality report shows, for each symbol, the share of orders excluded by hour of day, so that any concentration at the funding times (00:00, 08:00, 16:00 UTC) is visible.

## 7. Invariants

- Filled plus remaining quantity equals the order quantity, always.
- Every analysed order completes under every algorithm.
- A decision at time `t` uses only events visible strictly before `t`.
- No floating-point type in book, queue or fill logic.
- A run's output hash is identical on 1 and on 8 threads.
- For one resting order with no replacement, a strict fill never comes earlier than a queue fill, nor a queue fill earlier than a touch fill.
