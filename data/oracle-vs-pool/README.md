# Pool price vs market oracle

Signed gap between what an on-chain pool pays for a Morpho market's collateral and what the market's own oracle says the collateral is worth. It is a different format from the episode records, so `tools/validate_records.py` skips this folder.

`gap = pool price / oracle − 1`. Negative means the pool pays less than the oracle: that eats into the liquidator's budget σ\* = 1 − 1/LIF.

## Files

| File | Rows | Coverage |
|---|---|---|
| `base-daily.csv` | one per pool per UTC day | cbBTC pools from 13–14 Sep 2024, cbETH pools from 27 May 2024, all to 9 Dec 2026 |
| `base-minutes-2026-12-02_06.csv` | one per pool per minute with at least one swap | 2 to 6 Dec 2026 |

Markets and pools (Base):

| Market | LLTV | σ\* | Oracle read by the market | Pools |
|---|---|---|---|---|
| cbBTC/USDC `0x9103c3b4…1836` | 86% | 4.2% | Chainlink BTC/USD | Uniswap v3 cbBTC/USDC 0.05% `0xfbb6…43ef`, Uniswap v3 cbBTC/WETH 0.05% `0x7aea…abd1` |
| cbETH/USDC `0x0ca10126…bf0d` | 77% | 6.9% | Chainlink CBETH/USD | Aerodrome Slipstream cbETH/WETH (tick spacing 1) `0x47ca…7348`, Uniswap v3 cbETH/WETH 0.01% `0xa9da…2a46` |

## Columns

Common to both files: `chain`, `market_id`, `collateral_symbol`, `loan_symbol`, `pool_address`, `pool`, `pool_quote` (the asset the pool pays in), `oracle_feed` (feed and address), `sigma_star_pct`.

`base-daily.csv`:

| Column | Meaning |
|---|---|
| `day_utc` | UTC day |
| `minutes_with_swaps` | minutes with at least one swap in the pool |
| `gap_min_pct`, `gap_p05_pct`, `gap_median_pct`, `gap_p95_pct`, `gap_max_pct` | distribution of the per-minute gap, using the last swap of each minute (%) |
| `gap_low_min_pct` | worst single swap of the day against the oracle (%). It can be a dust swap at an extreme price, so read it next to `gap_min_pct` |
| `minutes_below_100bps`, `minutes_above_100bps` | minutes with the gap beyond −1% / +1% |
| `minutes_below_half_sigma`, `minutes_below_sigma` | minutes with the gap below −σ\*/2 / −σ\* |
| `oracle_age_max_s` | largest age of the oracle answer at the end of a minute with a swap (seconds) |

`base-minutes-2026-12-02_06.csv`:

| Column | Meaning |
|---|---|
| `minute_utc` | start of the minute |
| `swaps` | swaps in the pool that minute |
| `pool_price_usd` | last swap price that minute, in USD (WETH pools: converted at Chainlink ETH/USD) |
| `oracle_usd` | the market oracle's last answer at or before the end of the minute |
| `gap_pct`, `gap_low_pct` | gap at the last swap and at the worst swap that minute (%) |
| `oracle_age_s` | age of the market oracle's answer at the end of the minute (s) |
| `eth_usd_age_s` | age of the ETH/USD answer used for the conversion (s); blank for USDC pools |

## Method and caveats

- Prices come from the `Swap` events of each pool (`sqrtPriceX96` after the swap), aggregated per minute. Oracle answers come from the feeds' `AnswerUpdated` events on Base.
- **Pools quoted in WETH are converted at the ETH/USD feed. That is not an exit price into USDC.** A liquidator who borrowed USDC must end in USDC. On 4 Dec 2026 between 22:40 and 23:30 UTC, the receipts of 523 liquidating transactions show cbBTC → WETH costing ~0.5% and WETH → USDC ~3% (worst trades near 7%). The two routes therefore cost the same, and the WETH pools here look better than the route a liquidator actually had. All cbETH pools are WETH-quoted, so the cbETH rows carry this caveat throughout.
- Two pools per collateral and no aggregators, so this does not show the best execution available across venues.
- Minutes without a swap have no row. A quiet pool is not a pool at the oracle price.
