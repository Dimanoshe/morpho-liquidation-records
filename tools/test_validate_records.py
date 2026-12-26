"""Tests for validate_records.py: python -m unittest discover tools."""

import contextlib
import csv
import io
import tempfile
import unittest
from collections.abc import Iterator, Mapping
from pathlib import Path
from unittest import mock

import validate_records as vr

GOOD = {
    "chain": "base",
    "market_id": "0xd4a9",
    "collateral_symbol": "cbXRP",
    "loan_symbol": "USDC",
    "sell_incentive_pts": "12.6761",
    "episode_start_utc": "2026-11-08T21:48:03Z",
    "episode_end_utc": "2026-11-08T21:57:23Z",
    "gap_minutes": "15",
    "liquidation_count": "191",
    "seized_usd": "1000.00",
    "repaid_usd": "890.00",
    "bad_debt_usd": "0.00",
    "max_single_seizure_usd": "400.00",
    "sold_pools_same_tx_usd": "200.00",
    "sold_pools_later_usd": "100.00",
    "sold_offpool_same_tx_usd": "300.00",
    "offpool_price_vs_ref_pct": "88.86",
    "pledged_back_usd": "390.00",
    "peak_discount_1k_pct": "12.21",
    "depth_to_bonus_usd": "106.52",
    "depth_measured_at_utc": "2026-11-08T21:48:03Z",
    "clears": "false",
    "reference_price_source": "Coinbase XRP-USD 1-minute candles",
    "recovery_status": "not_recovered",
    "recovered_within_min": "",
    "observed_until_utc": "2026-11-09T00:58:00Z",
    "notes": "",
}
RECOVERED = {
    "recovery_status": "recovered",
    "recovered_within_min": "3",
    "observed_until_utc": "",
}


def at(moment: str) -> dict[str, str]:
    """Return the time cells of an episode that starts and ends at this moment."""
    return {
        "episode_start_utc": moment,
        "episode_end_utc": moment,
        "depth_measured_at_utc": moment,
    }


@contextlib.contextmanager
def csv_file(text: str, encoding: str = "utf-8", chain: str = "") -> Iterator[Path]:
    """Write text to market.csv in a temporary folder, data/<chain>/ if given."""
    with tempfile.TemporaryDirectory() as folder:
        data = Path(folder).resolve()
        path = data / chain / "market.csv"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding)
        with mock.patch.object(vr, "DATA", data):
            yield path


def table(*rows: Mapping[str, str]) -> str:
    """Return CSV text with the header and these rows."""
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(vr.FIELDS))
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def check(*rows: Mapping[str, str]) -> list[str]:
    """Return the problems of a file with these rows."""
    with csv_file(table(*rows)) as path:
        return list(vr.validate(path))


def problems(**changes: str) -> list[str]:
    """Return the problems of GOOD with some cells changed."""
    return check(GOOD | changes)


class CellTest(unittest.TestCase):
    def test_template_matches_fields(self) -> None:
        with vr.TEMPLATE.open(newline="", encoding="utf-8-sig") as file:
            self.assertEqual(next(csv.reader(file)), list(vr.FIELDS))

    def test_good_rows_pass(self) -> None:
        cases = {
            "not recovered": {},
            "recovered": RECOVERED,
            "fractional minutes": RECOVERED | {"recovered_within_min": "2.5"},
            "unknown": {"recovery_status": "unknown"},
            "negative peak": {"peak_discount_1k_pct": "-0.011"},
            "no off-pool": {
                "sold_offpool_same_tx_usd": "0",
                "offpool_price_vs_ref_pct": "",
            },
            "offset +00:00": {"episode_end_utc": "2026-11-08T21:57:23+00:00"},
            "buckets at slack": {"pledged_back_usd": "410.00"},
            "one transaction": at(GOOD["episode_start_utc"])
            | {"liquidation_count": "1", "max_single_seizure_usd": "1000.00"},
            "blank notes": {"notes": " "},
            "listed": {"listed": "true", "listed_as_of": "2026-12-26"},
            "not listed": {"listed": "false", "listed_as_of": "2026-12-26"},
        }
        for case, changes in cases.items():
            with self.subTest(case=case):
                self.assertEqual(problems(**changes), [])

    def test_bad_cells(self) -> None:
        cases = {
            "market_id": " ",
            "gap_minutes": "10",
            "liquidation_count": "0",
            "seized_usd": "-1",
            "repaid_usd": "1e3",
            "bad_debt_usd": "NaN",
            "peak_discount_1k_pct": "",
            "episode_start_utc": "2026-11-08T21:48:03",
            "episode_end_utc": "2026-11-8T21:57:23Z",
            "depth_measured_at_utc": "2026-11-08T21:48:03+04:00",
            "observed_until_utc": "2026-11-09T00:58:00+0000",
            "clears": "yes",
            "listed": "True",
            "listed_as_of": "20261226",
        }
        for name, value in cases.items():
            with self.subTest(name=name):
                [problem] = problems(**{name: value})
                self.assertIn(f"{name}:", problem)

    def test_impossible_time(self) -> None:
        [problem] = problems(episode_end_utc="2026-13-08T21:57:23Z")
        self.assertIn("episode_end_utc: not like", problem)

    def test_impossible_date(self) -> None:
        [problem] = problems(listed="true", listed_as_of="2026-02-29")
        self.assertIn("listed_as_of: not like", problem)


class RowTest(unittest.TestCase):
    def test_cross_field_rules(self) -> None:
        cases = {
            "before episode_start": {"episode_end_utc": "2026-11-08T21:00:00Z"},
            "too long": {
                "liquidation_count": "1",
                "max_single_seizure_usd": "1000.00",
            },
            "depth_measured_at_utc after": {
                "depth_measured_at_utc": "2026-11-08T21:49:00Z",
            },
            "buckets exceed": {"pledged_back_usd": "410.01"},
            "max_single_seizure_usd exceeds": {
                "max_single_seizure_usd": "1000.01",
                "clears": "false",
            },
            "x liquidation_count": {"liquidation_count": "2"},
            "clears disagrees": {"clears": "true"},
            "without off-pool sales": {"sold_offpool_same_tx_usd": "0"},
            "needed when recovered": RECOVERED | {"recovered_within_min": ""},
            "blank when recovered": RECOVERED
            | {"observed_until_utc": "2026-11-09T00:58:00Z"},
            "blank unless recovered": {"recovered_within_min": "3"},
            "needed when not_recovered": {"observed_until_utc": ""},
            "before episode_end": {"observed_until_utc": "2026-11-08T21:50:00Z"},
            "listed_as_of needed": {"listed": "false"},
            "listed needed": {"listed_as_of": "2026-12-26"},
        }
        for expected, changes in cases.items():
            with self.subTest(expected=expected):
                [problem] = problems(**changes)
                self.assertIn(expected, problem)


class AcrossRowsTest(unittest.TestCase):
    def test_episodes_within_gap(self) -> None:
        cases = {
            "14 min apart": GOOD | at("2026-11-08T22:11:23Z"),
            "the gap apart": GOOD | at("2026-11-08T22:12:23Z"),
            "the earlier gap": GOOD | at("2026-11-08T22:11:23Z") | {"gap_minutes": "5"},
        }
        for case, later in cases.items():
            for rows, line in (((GOOD, later), 3), ((later, GOOD), 2)):
                with self.subTest(case=case, line=line):
                    [problem] = check(*rows)
                    self.assertIn(f":{line}: within gap_minutes of line", problem)
        self.assertEqual(check(GOOD, GOOD | at("2026-11-08T22:12:24Z")), [])

    def test_one_market_per_file(self) -> None:
        other = GOOD | at("2026-11-08T23:00:00Z") | {"market_id": "0xD4A9"}
        [problem] = check(GOOD, other)
        self.assertIn(":3: market_id differs from line 2", problem)

    def test_chain_matches_folder(self) -> None:
        with csv_file(table(GOOD), chain="base") as path:
            self.assertEqual(list(vr.validate(path)), [])
        with csv_file(table(GOOD), chain="arbitrum") as path:
            [problem] = vr.validate(path)
        self.assertIn(":2: chain: 'base', but the file is in data/arbitrum/", problem)


class FileTest(unittest.TestCase):
    def test_file_problems(self) -> None:
        header = ",".join(vr.FIELDS)
        cases = {
            "header differs": ",".join(reversed(list(vr.FIELDS))) + "\n",
            "wrong number of cells": header + "\nbase,0xd4a9\n",
            "unexpected end of data": header + '\n"base\n',
        }
        for expected, text in cases.items():
            with self.subTest(expected=expected), csv_file(text) as path:
                [problem] = vr.validate(path)
                self.assertIn(expected, problem)

    def test_header_without_optional_columns(self) -> None:
        required = [name for name in vr.FIELDS if name not in vr.OPTIONAL]
        header, row = ",".join(required), ",".join(GOOD[name] for name in required)
        with csv_file(f"{header}\n{row}\n") as path:
            self.assertEqual(list(vr.validate(path)), [])
        with csv_file(f"{header}\n{row},true,2026-12-26\n") as path:
            [problem] = vr.validate(path)
        self.assertIn(":2: wrong number of cells", problem)

    def test_bad_headers(self) -> None:
        required = [name for name in vr.FIELDS if name not in vr.OPTIONAL]
        cases = {
            "empty file": [],
            "listed alone": [*required, "listed"],
            "listed_as_of alone": [*required, "listed_as_of"],
            "swapped": [*required, "listed_as_of", "listed"],
        }
        for case, header in cases.items():
            with self.subTest(case=case), csv_file(",".join(header)) as path:
                [problem] = vr.validate(path)
                self.assertIn(":1: header differs", problem)

    def test_blank_lines_pass(self) -> None:
        with csv_file(table(GOOD) + "\r\n\r\n") as path:
            self.assertEqual(list(vr.validate(path)), [])

    def test_encodings(self) -> None:
        text = ",".join(vr.FIELDS) + "\n"
        with csv_file(text, "utf-8-sig") as path:
            self.assertEqual(list(vr.validate(path)), [])
        with csv_file(text, "utf-16") as path:
            [problem] = vr.validate(path)
        self.assertIn("can't decode", problem)

    def test_missing_file(self) -> None:
        [problem] = vr.validate(Path("no/such.csv"))
        self.assertIn("No such file", problem)


class MainTest(unittest.TestCase):
    def test_exit_status(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(vr.main([str(vr.TEMPLATE)]), 0)
            self.assertEqual(vr.main(["no/such.csv"]), 1)
            with (
                csv_file("chain\n") as template,
                mock.patch.object(vr, "TEMPLATE", template),
            ):
                self.assertEqual(vr.main([]), 2)
        self.assertEqual(err.getvalue().count("\n"), 2)

    def test_checks_every_episode_folder(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder).resolve()
            for name in ("base", "rwa-oracle-gaps"):
                (data / name).mkdir()
                (data / name / "market.csv").write_text("chain\n", encoding="utf-8")
            with (
                mock.patch.object(vr, "DATA", data),
                contextlib.redirect_stderr(io.StringIO()) as err,
            ):
                self.assertEqual(vr.main([]), 1)
        self.assertIn(str(data / "base" / "market.csv"), err.getvalue())
        self.assertNotIn("rwa-oracle-gaps", err.getvalue())


if __name__ == "__main__":
    unittest.main()
