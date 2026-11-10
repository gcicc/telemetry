"""The ticker universe, read from ``data/universe.csv``.

The universe deliberately mixes the tickers Greg holds with peers, benchmarks and
diversifier candidates, and **nothing in this repo marks which is which**. The schema below
is closed: a column outside ``COLUMNS`` raises, so a ``held`` or ``weight`` column cannot be
added by accident and published.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

UNIVERSE_CSV = Path(__file__).resolve().parent.parent / "data" / "universe.csv"

COLUMNS = ("symbol", "name", "kind", "section", "note")
KINDS = {"stock", "etf", "fund"}
SECTIONS = {
    # Asset-class groups, never "mine vs not mine". The held share of each group is audited
    # locally (scripts/write_weights_secret.py --audit) so no group reads as a personal list.
    "stocks": "Stocks",
    "usfunds": "US equity funds",
    "intl": "International & real estate",
    "bonds": "Bonds & balanced",
    "candidate": "Diversifier candidates",
}


@dataclass(frozen=True)
class Ticker:
    symbol: str
    name: str
    kind: str
    section: str
    note: str

    @property
    def is_fund(self) -> bool:
        """Mutual funds: one NAV per day, no intraday volume, no options, no insiders."""
        return self.kind == "fund"

    @property
    def is_company(self) -> bool:
        return self.kind == "stock"


def load(path: Path = UNIVERSE_CSV) -> list[Ticker]:
    """Read and validate the universe. Raises ValueError on any schema breach."""
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != COLUMNS:
            raise ValueError(f"{path.name}: columns must be exactly {COLUMNS}, got {reader.fieldnames}")
        tickers: list[Ticker] = []
        seen: set[str] = set()
        for line, row in enumerate(reader, start=2):
            symbol = row["symbol"].strip().upper()
            if not symbol:
                raise ValueError(f"{path.name}:{line}: empty symbol")
            if symbol in seen:
                raise ValueError(f"{path.name}:{line}: duplicate symbol {symbol}")
            if row["kind"] not in KINDS:
                raise ValueError(f"{path.name}:{line}: unknown kind {row['kind']!r}")
            if row["section"] not in SECTIONS:
                raise ValueError(f"{path.name}:{line}: unknown section {row['section']!r}")
            seen.add(symbol)
            tickers.append(
                Ticker(symbol, row["name"].strip(), row["kind"], row["section"], row["note"].strip())
            )
    return tickers
