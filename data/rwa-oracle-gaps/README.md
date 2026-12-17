# RWA oracle vs market gaps

Signed gap between where tokenised stocks and gold trade on-chain and the oracle price a lender reads. `gap = token price / oracle − 1` (%). Negative means the tokens trade below the oracle. Same sign and daily summary style as `data/oracle-vs-pool/`. Own format, so `tools/validate_records.py` skips this folder.

## Files

| File | Coverage |
|---|---|
| `arbitrum-readings.csv` | Every 15 minutes from 17 Nov 2026: NVDA, TSLA, SPY, AAPL (from 28 Nov), gold, against Chainlink feeds on Arbitrum One |
| `arbitrum-daily.csv` | One row per asset per UTC day |
| `solana-readings.csv` | Every 15 minutes from 4 Dec 2026: NVDAx, SPYx, TSLAx, QQQx, against Kamino Scope "Checked" prices on Solana |
| `solana-daily.csv` | One row per asset per UTC day, plus `readings_oracle_frozen` |
| `base-readings.csv` | Every 15 minutes from 11 Dec 2026 14:30 UTC to 15 Dec 2026 08:00 UTC: Coinbase `B20` `NVDAc`, `AAPLc`, `MSFTc`, `GOOGLc` Uniswap v3 `USDC` pools against Base Chainlink NAV feeds |
| `base-daily.csv` | One row per Base `B20` asset per UTC day, plus `readings_oracle_frozen` |
| `nyse-closure-gaps.csv` | 55 NYSE/Nasdaq weekend & holiday close-to-reopen equity gaps (12 Dec 2025 – 11 Dec 2026) across 14 RWA/tech tickers |
| `nyse-closure-summary.csv` | Per-ticker close-to-reopen distribution summary and counts beyond `100 bps` and `420 bps` (86% LLTV reference `σ* = 4.2%`) |

## Columns

Readings: `chain`, `asset`, `reading_utc`, `token_price_usd`, `oracle_usd`, `oracle_feed` (feed name; Arbitrum and Base include the proxy address), `gap_pct`, `oracle_age_s` (seconds since the oracle's last update), `market_open`; Solana and Base add `oracle_frozen`.

Daily: `readings`, `gap_min_pct`, `gap_p05_pct`, `gap_median_pct`, `gap_p95_pct`, `gap_max_pct`, `readings_below_100bps`, `readings_above_100bps` (gap beyond −1% / +1%), `readings_market_closed`, `oracle_age_max_s`; Solana and Base add `readings_oracle_frozen`. Counts are readings, not minutes (one reading = 15 minutes).

NYSE closure gaps: `asset`, `close_date`, `reopen_date`, `closed_days`, `close_usd`, `reopen_open_usd`, `gap_pct`, `log_gap_pct`. Summary adds `closures`, `gap_std_pct`, `log_gap_std_pct`, `closures_beyond_100bps`, and `closures_beyond_420bps`.

## Method and caveats

- **Arbitrum token price:** volume-weighted median across every issuer's token for the asset, from CoinMarketCap's RWA quotes. Perpetuals, zero-volume rows, stale prices and unit mismatches are excluded; gold tokens priced per gram are converted to troy ounces. Token volume is CMC's rolling 24-hour figure.
- **Solana token price:** CoinGecko on-chain data, every Solana pool holding the xStock with at least $50k liquidity, liquidity-weighted.
- **Base `B20` token & Chainlink NAV series (`base-readings.csv`, `base-daily.csv`):** Sampled on a fixed Base Mainnet (`8453`) archive block grid from block `69,045,126` (`2026-12-11T14:30:00Z`) to `70,656,126` (`2026-12-15T08:00:00Z`) in `4,500`-block (`15`-minute, `0.20s` block cadence) increments, cross-verified at 25 evenly spaced checkpoints across two independent Base archive RPC endpoints (`base-rpc.publicnode.com` and `base.gateway.tenderly.co`) with zero byte-level discrepancies. Pool spot prices are decoded from Uniswap v3 `slot0().sqrtPriceX96` adjusted for `6`-decimal `USDC` (`token0`) vs `8`-decimal `B20` (`token1`) in the deepest active pool per ticker (`NVDAc` `0.30%` `0x6066...d33b`, `AAPLc` `0.30%` `0x97f3...1931`, `MSFTc` `1.00%` `0xd73c...c607`, `GOOGLc` `1.00%` `0x1f52...73c8`) against the corresponding Coinbase Chainlink NAV proxy (`latestRoundData()`). `GOOGLc`'s Chainlink NAV feed already reflects the `B20` dividend-reinvestment multiplier (~`1.00085x`). `oracle_frozen` marks closed-market readings where `oracle_usd` remained unchanged for 8+ consecutive readings (`>= 2h`), and `market_open` uses regular NYSE hours in EST (`14:30`–`21:00 UTC`). Produced by `scripts/export_morpho_base_rwa_gaps.py` in `wuhuplus-svg/uniswap-session-pricing`.
- **1-year NYSE/Nasdaq close-to-reopen baselines (`nyse-closure-gaps.csv`, `nyse-closure-summary.csv`):** Regular-session close to next trading-day open across 55 weekend and holiday closures (`2025-12-12` to `2026-12-11`, `closed_days >= 2`) for 14 RWA/AI-compute equities (`AAPL`, `AMD`, `AVGO`, `COIN`, `CRWV`, `GOOGL`, `HIMS`, `INTC`, `MSFT`, `MSTR`, `NBIS`, `NVDA`, `SMCI`, `TSLA`). Daily regular-session `open` and `close` prices are sourced from the Yahoo Finance Chart API (`https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=1y&interval=1d`, `indicators.quote[0].open` and `indicators.quote[0].close` — split-adjusted, not adjusted for cash dividends, matching raw session-to-session price gaps), fetched by `calibration/gap_calibrator.py` (`fetch_yahoo_ohlcv`) and exported via `scripts/export_morpho_base_rwa_gaps.py` in `wuhuplus-svg/uniswap-session-pricing`.
- **Kamino's timestamp stays fresh even when its value does not move.** `oracle_frozen` marks readings where Kamino's value was unchanged for 8+ readings while tokens moved more than 0.5%. Read `oracle_age_s` for Solana with that in mind.
- `market_open` uses an NYSE calendar with holidays and early closes (gold has its own schedule).
- This is a price gap, not an exit price: tokenised-stock markets are thin, and volume or liquidity weighting is not depth. QQQ is Solana-only because there is no Chainlink QQQ feed on Arbitrum.
- Produced by `scripts/export-oracle-gaps.mjs` in the RWA Watch (Arbitrum) and RWA Watch Solana projects.

Contributed by @mat (FintechCheck) and @Darkjacob (`wuhuplus-svg`, Base `B20` & NYSE closure baselines). CC BY 4.0, like the rest of `data/`.
