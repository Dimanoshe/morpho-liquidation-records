"""Pool price vs Chainlink oracle for the xStocks behind Morpho markets on X Layer (chain 196).

Writes x-layer-readings.csv and x-layer-daily.csv. It only reads the chain: one Multicall3 `eth_call` per
block, so every value in a row comes from the same block. Needs an archive RPC. Python 3.10+, no dependencies.

    XLAYER_RPC_URL=https://... python export_xlayer_gaps.py 2026-11-20T00:00Z 2026-12-26T23:45Z [output folder]

Both ends are included. Set XLAYER_RPC_WORKERS (default 3) to change how many calls run at once.
"""

import csv
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

MULTICALL3 = "0xcA11bde05977b3631167028862bE2a173976CA11"
MARKET_CLOCK = "0x160Dc415902971a7a9B5ade7f43005b36FE5B09b"
REGIMES = ("UNKNOWN", "CLOSED", "OVERNIGHT", "EXTENDED", "MARKET")  # MarketClock.Regime, 0 to 4

# X Layer makes one block per second. The script checks this for every block it reads.
ANCHOR_BLOCK, ANCHOR_UNIX = 78_439_089, 1_797_208_125  # 2026-12-14T00:28:45Z
STEP_S = 900  # 15 minutes
FROZEN_READINGS = 8  # 2 hours

# asset: token, deepest direct stablecoin pool, Chainlink feed the Morpho oracle reads, LLTV of the market (%)
ASSETS = {
    "wSPYx": (
        "0xE7E553Cd128F0011777323A0b44a7b96EA1CB540",
        "0x07c40850d14064d20eb0afdef9574675392f2c11",
        "0xFf1Ad069D1500970e5f0e5375b011C24EA819950",
        86,
    ),
    "wQQQx": (
        "0x4C1AE29c159838fC1b224636E28E086EB69101f7",
        "0x2bd90724ffc80ba22ec7af8cfd2b4b51ff395b04",
        "0x70149e006a03dF3739B8C37E4d80145Dea4c09F6",
        86,
    ),
    "wNVDAx": (
        "0xa8ddb5Cd96b5222AFe198316E9A57CAA642850D5",
        "0x2a2b11730c2b6d99a58034a869dd810d7300a7b2",
        "0x761FE3B4C1043862bB0c53F5fAAe19F159F6b303",
        77,
    ),
    "wSPCXx": (
        "0x8e2eeD8b8B5E13Ea7BF38e50d7821d2C57309072",
        "0x535aabfaf9a6fbc1a04317b98885706dc6bf1650",
        "0x54494E6Fb9eF83C18df10326cDb5b046E3D54Bd0",
        62.5,
    ),
    "wTSLAx": (
        "0xc3FdBe3A68EE5dE461D30415a8165cf9Aefe1171",
        "0x6a58944eed3d2074e137eb4e94b302fe4af247a6",
        "0xf35fE36ad2A24e8197A048135b3d1787b5665AB9",
        77,
    ),
}

# NYSE full holidays and 13:00 closes inside the dates this calendar covers
NEW_YORK = ZoneInfo("America/New_York")
CALENDAR = (date(2026, 11, 1), date(2027, 1, 31))
HOLIDAYS = {date(2026, 11, 26), date(2026, 12, 25), date(2027, 1, 1), date(2027, 1, 18)}
EARLY_CLOSES = {date(2026, 11, 27), date(2026, 12, 24)}

# function selectors
GET_TIMESTAMP, SLOT0, LATEST_ROUND, REGIME = "0f28c97d", "3850c7bd", "feaf968c", "1b05a660"
TOKEN0, TOKEN1, DECIMALS, DESCRIPTION = "0dfe1681", "d21220a7", "313ce567", "7284e416"


def sigma_star_pct(lltv_pct: float) -> float:
    """Morpho's liquidation budget 1 - 1/LIF, with LIF = min(1.15, 1 / (0.3 * LLTV + 0.7))."""
    lif = min(1.15, 1 / (0.3 * lltv_pct / 100 + 0.7))
    return round((1 - 1 / lif) * 100, 2)


def eth_call(url: str, to: str, data: str, block: str) -> bytes:
    body = {"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": [{"to": to, "data": data}, block]}
    request = urllib.request.Request(
        url, json.dumps(body).encode(), {"Content-Type": "application/json", "User-Agent": "export-xlayer-gaps"}
    )
    problem: object = None
    for attempt in range(20):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                answer = json.load(response)
            if "result" in answer:
                return bytes.fromhex(answer["result"][2:])
            problem = answer
        except (OSError, ValueError) as error:
            problem = error
        time.sleep(min(1 + attempt, 15))
    raise SystemExit(f"RPC failed at block {block}: {problem}")


def word(data: bytes, index: int) -> int:
    return int.from_bytes(data[32 * index : 32 * index + 32], "big")


def multicall(url: str, calls: list[tuple[str, str]], block: str) -> list[bytes]:
    """Multicall3.aggregate3, no failures allowed. `calls` are (contract, calldata without 0x)."""
    tails = []
    for contract, data in calls:
        padded = data + "0" * (-len(data) % 64)
        tails.append(f"{int(contract, 16):064x}{0:064x}{0x60:064x}{len(data) // 2:064x}{padded}")
    offset, heads = 32 * len(calls), ""
    for tail in tails:
        heads += f"{offset:064x}"
        offset += len(tail) // 2
    raw = eth_call(url, MULTICALL3, f"0x82ad56cb{32:064x}{len(calls):064x}{heads}{''.join(tails)}", block)
    items = raw[64:]  # skip the offset and the length
    results = []
    for i in range(len(calls)):
        item = items[word(items, i) :]
        value = item[word(item, 1) :]
        results.append(value[32 : 32 + word(value, 0)])
    return results


def pool_layout(url: str) -> dict[str, tuple[bool, int, int, str]]:
    """Per asset: is it token0, token decimals minus quote decimals, feed decimals, feed description."""
    layout = {}
    for asset, (token, pool, feed, _) in ASSETS.items():
        calls = [(pool, TOKEN0), (pool, TOKEN1), (token, DECIMALS), (feed, DECIMALS), (feed, DESCRIPTION)]
        first, second, token_dec, feed_dec, text = multicall(url, calls, "latest")
        pair = [f"0x{side[-20:].hex()}" for side in (first, second)]
        is_token0 = pair[0] == token.lower()
        if not is_token0 and pair[1] != token.lower():
            raise SystemExit(f"{asset} is not in pool {pool}")
        (quote_dec,) = multicall(url, [(pair[1] if is_token0 else pair[0], DECIMALS)], "latest")
        name = text[64 : 64 + word(text, 1)].decode()
        layout[asset] = (is_token0, word(token_dec, 0) - word(quote_dec, 0), word(feed_dec, 0), name)
    return layout


def nyse_open(unix: int) -> bool:
    local = datetime.fromtimestamp(unix, NEW_YORK)
    if local.weekday() > 4 or local.date() in HOLIDAYS:
        return False
    close = 13 * 60 if local.date() in EARLY_CLOSES else 16 * 60
    return 9 * 60 + 30 <= local.hour * 60 + local.minute < close


def read_block(url: str, layout: dict, unix: int) -> list[dict]:
    block = ANCHOR_BLOCK + unix - ANCHOR_UNIX
    calls = [(MULTICALL3, GET_TIMESTAMP)]
    for token, pool, feed, _ in ASSETS.values():
        calls += [(pool, SLOT0), (feed, LATEST_ROUND), (MARKET_CLOCK, REGIME + f"{int(token, 16):064x}")]
    stamp, *values = multicall(url, calls, hex(block))
    if word(stamp, 0) != unix:
        raise SystemExit(f"block {block} is at {word(stamp, 0)}, expected {unix}")
    rows = []
    for i, (asset, (_, _, feed, lltv)) in enumerate(ASSETS.items()):
        slot0, round_data, regime = values[3 * i : 3 * i + 3]
        is_token0, decimals, feed_decimals, name = layout[asset]
        ratio = (word(slot0, 0) / 2**96) ** 2  # sqrtPriceX96
        price = (ratio if is_token0 else 1 / ratio) * 10**decimals
        oracle, updated = word(round_data, 1) / 10**feed_decimals, word(round_data, 3)
        rows.append(
            {
                "chain": "x-layer",
                "asset": asset,
                "reading_utc": datetime.fromtimestamp(unix, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "token_price_usd": round(price, 8),
                "oracle_usd": round(oracle, 8),
                "oracle_feed": f"{name} {feed}",
                "gap_pct": round((price / oracle - 1) * 100, 4),
                "oracle_age_s": unix - updated,
                "oracle_frozen": False,  # set in mark_frozen
                "market_open": nyse_open(unix),
                "block": block,
                "marketclock_regime": REGIMES[word(regime, 0)],
                "lltv_pct": lltv,
                "sigma_star_pct": sigma_star_pct(lltv),
                "updated": updated,
            }
        )
    return rows


def mark_frozen(rows: list[dict]) -> None:
    """Closed-market readings inside a run of 8 or more readings with the same feed update."""
    start = 0
    for end in range(1, len(rows) + 1):
        if end == len(rows) or rows[end]["updated"] != rows[start]["updated"]:
            for row in rows[start:end]:
                row["oracle_frozen"] = end - start >= FROZEN_READINGS and not row["market_open"]
            start = end


def quantile(values: list[float], share: float) -> float:
    """Linear interpolation between the two nearest readings."""
    position = (len(values) - 1) * share
    low = int(position)
    high = min(low + 1, len(values) - 1)
    return round(values[low] + (values[high] - values[low]) * (position - low), 4)


def daily(rows: list[dict]) -> list[dict]:
    days: dict[tuple, list[dict]] = {}
    for row in rows:
        days.setdefault((row["asset"], row["reading_utc"][:10]), []).append(row)
    out = []
    for (asset, day), group in days.items():
        gaps = sorted(row["gap_pct"] for row in group)
        out.append(
            {
                "chain": group[0]["chain"],
                "asset": asset,
                "oracle_feed": group[0]["oracle_feed"],
                "day_utc": day,
                "readings": len(group),
                "gap_min_pct": gaps[0],
                "gap_p05_pct": quantile(gaps, 0.05),
                "gap_median_pct": quantile(gaps, 0.5),
                "gap_p95_pct": quantile(gaps, 0.95),
                "gap_max_pct": gaps[-1],
                "readings_below_100bps": sum(gap < -1 for gap in gaps),
                "readings_above_100bps": sum(gap > 1 for gap in gaps),
                "readings_market_closed": sum(not row["market_open"] for row in group),
                "oracle_age_max_s": max(row["oracle_age_s"] for row in group),
                "readings_oracle_frozen": sum(row["oracle_frozen"] for row in group),
            }
        )
    return out


def write(path: Path, rows: list[dict]) -> None:
    columns = [name for name in rows[0] if name != "updated"]
    with path.open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            cells = (row[name] for name in columns)
            writer.writerow(str(cell).lower() if isinstance(cell, bool) else cell for cell in cells)
    print(path, len(rows), "rows")


def main() -> None:
    url = os.environ.get("XLAYER_RPC_URL")
    if not url or len(sys.argv) not in (3, 4):
        raise SystemExit(__doc__)
    start, end = (
        datetime.strptime(text, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc) for text in sys.argv[1:3]
    )
    if start.date() < CALENDAR[0] or end.date() > CALENDAR[1] or end < start:
        raise SystemExit(f"dates must run forward and stay inside the NYSE calendar {CALENDAR[0]} to {CALENDAR[1]}")
    folder = Path(sys.argv[3]) if len(sys.argv) == 4 else Path(__file__).resolve().parent
    count = (end - start) // timedelta(seconds=STEP_S) + 1
    times = [int(start.timestamp()) + STEP_S * i for i in range(count)]
    layout = pool_layout(url)
    with ThreadPoolExecutor(int(os.environ.get("XLAYER_RPC_WORKERS", "3"))) as pool:
        blocks = list(pool.map(lambda unix: read_block(url, layout, unix), times))
    rows = []
    for i in range(len(ASSETS)):
        series = [block[i] for block in blocks]
        mark_frozen(series)
        rows += series
    write(folder / "x-layer-readings.csv", rows)
    write(folder / "x-layer-daily.csv", daily(rows))


if __name__ == "__main__":
    main()
