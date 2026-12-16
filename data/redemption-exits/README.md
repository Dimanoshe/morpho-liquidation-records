# Redemption exits

Collateral that does not leave through a pool. It leaves by redemption, by a queue or at a date, so a liquidation
monitor sees nothing while the debt behind it closes or moves.

## PT-reUSD-10DEC2026 on Morpho, Ethereum

Two markets, USDC and USDT, both at 91.5% LLTV. The PT matured on 10 December 2026 at 00:00 UTC with 96.81M of debt
still open. There is no `Liquidate` event in either market between the first and the last block read.

`ethereum-pt-reusd-10dec2026-readings.csv` has 12 rows, six fixed blocks by two markets.

- `reading` is which of the six readings, relative to the PT maturity.
- `time_utc` and `block` are the block read.
- `market_id` and `loan_token` are the Morpho market.
- `supply_assets` and `borrow_assets` are `totalSupplyAssets` and `totalBorrowAssets` at that block, in loan token units.
- `pt_held_by_morpho` is the PT balance of the Morpho contract at that block. One figure per block, repeated on both rows.
- `oracle_price` is the price returned by the market oracle at that block, loan token per PT.

Debt open in the two markets was 119.72M seven days before maturity, 102.62M one day before, 96.81M at maturity,
46.98M twelve hours later, 33.38M at twenty four hours and 30.37M at the last block.

The write up, with who repaid and what they borrowed next, is at
https://github.com/srAgustll/defi-risk-notes/blob/main/cases/2026-12-pt-reusd-maturity-morpho.md

## Source

Morpho Blue on Ethereum, `0xBBBBBbbBBb9cC5e90e3b3Af64bdAF62C37EEFFCb`, read with `eth_call` at the block in the row.
Every figure is the same on two public nodes. USDC and USDT are added one to one. The last block is the time of
reading, not the end of the exit.

Licence CC BY 4.0, like the rest of `data/`.
