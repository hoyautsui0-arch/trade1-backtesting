"""Validate and convert Trade1 daily market-data files."""
from __future__ import annotations

import argparse
import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from io import StringIO
from pathlib import Path
import re

COLUMNS = ("date", "symbol", "close", "quote_currency")
SCHEMA = "trade1.daily-close.v1"


def read_csv(path: Path, columns: tuple[str, ...], *, raw: bytes | None = None) -> list[dict[str, str]]:
    with StringIO((path.read_bytes() if raw is None else raw).decode("utf-8-sig"), newline="") as file:
        reader = csv.DictReader(file)
        if tuple(reader.fieldnames or ()) != columns:
            raise ValueError(f"{path}: expected columns {','.join(columns)}")
        rows = list(reader)
    if not rows or any(None in row or any(value in (None, "") for value in row.values()) for row in rows):
        raise ValueError(f"{path}: empty file, blank value or incorrect column count")
    return rows


def parse_date(value: str) -> date:
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError(f"Expected YYYY-MM-DD: {value}")
    return parsed


def positive_number(value: str) -> Decimal:
    try:
        number = Decimal(value)
    except InvalidOperation as error:
        raise ValueError(f"Invalid decimal: {value}") from error
    if not number.is_finite() or number <= 0:
        raise ValueError(f"Expected a finite positive decimal: {value}")
    return number


def load_market_data(path: Path) -> list[dict[str, str]]:
    rows = read_csv(path, COLUMNS)
    seen = set()
    for row in rows:
        day = parse_date(row["date"])
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9._-]{0,31}", row["symbol"]):
            raise ValueError(f"Invalid symbol: {row['symbol']}")
        if not re.fullmatch(r"[A-Z]{3}", row["quote_currency"]):
            raise ValueError(f"Invalid currency: {row['quote_currency']}")
        positive_number(row["close"])
        key = (day, row["symbol"], row["quote_currency"])
        if key in seen:
            raise ValueError(f"Duplicate market observation: {key}")
        seen.add(key)
    return sorted(rows, key=lambda row: (row["date"], row["symbol"], row["quote_currency"]))


def convert_legacy(source: Path, output: Path) -> None:
    rows = read_csv(source, ("date", "btc", "eth"))
    dates = set()
    for row in rows:
        day = parse_date(row["date"])
        if day in dates:
            raise ValueError(f"Duplicate date: {day}")
        dates.add(day)
        for symbol in ("btc", "eth"):
            positive_number(row[symbol])
    with output.open("x", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(COLUMNS)
        for row in sorted(rows, key=lambda row: row["date"]):
            for symbol in ("btc", "eth"):
                writer.writerow((row["date"], symbol.upper(), row[symbol], "USD"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate")
    validate.add_argument("input", type=Path)
    convert = commands.add_parser("convert-legacy")
    convert.add_argument("input", type=Path)
    convert.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.command == "validate":
        print(f"{SCHEMA}: {len(load_market_data(args.input))} valid observations")
    else:
        convert_legacy(args.input, args.output)
