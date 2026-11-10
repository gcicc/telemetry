"""Build the PORTFOLIO_WEIGHTS secret from local, private sources. Run locally only.

    python scripts/write_weights_secret.py          # print the JSON to stdout
    python scripts/write_weights_secret.py --set    # pipe it straight into `gh secret set`
    python scripts/write_weights_secret.py --audit  # check no universe group reads as a holdings list

Inputs, none of which are in this repo:
- ``snaps.xlsx`` via portfolio-dashboard's ``snaps.read_snaps`` (bucket balances; ground truth)
- ``portfolio_all.csv`` (E*TRADE ticker market values)
- ``scripts/proxies.local.json`` (gitignored): for each snaps.xlsx account column that has no
  ticker feed, the proxy funds that stand in for it and their shares, as
  ``{"<snaps column>": {"<TICKER>": <share>, ...}, ...}``

Output weights are rounded to the nearest 5% and renormalised. Nothing is written to disk.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROXIES = HERE / "proxies.local.json"
DROPBOX = Path("C:/Users/gcicc/Dropbox")
PORTFOLIO_CSV = DROPBOX / "02-Areas/finance/gfinance2/data/consolidated/portfolio_all.csv"
ETRADE_COLUMNS = ("roth_SUM", "ira_sum", "stock_etrade_sum")
STEP = 0.05


def round_weights(raw: dict[str, float]) -> dict[str, float]:
    total = sum(raw.values())
    rounded = {k: round(v / total / STEP) * STEP for k, v in raw.items()}
    rounded = {k: v for k, v in rounded.items() if v > 0}
    norm = sum(rounded.values())
    return {k: round(v / norm, 4) for k, v in sorted(rounded.items(), key=lambda kv: -kv[1])}


def etrade_values() -> dict[str, float]:
    values: dict[str, float] = defaultdict(float)
    with PORTFOLIO_CSV.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["source"].lower() == "etrade" and row["symbol"] and row["market_value"]:
                values[row["symbol"].upper()] += float(row["market_value"])
    return dict(values)


def build() -> dict:
    sys.path.insert(0, str(DROPBOX / "02-Maintain/portfolio-dashboard"))
    from portfolio_dashboard import config, snaps  # local only

    proxies = json.loads(PROXIES.read_text(encoding="utf-8"))
    current = snaps.read_snaps(config.SNAPS_PATH).current
    total: dict[str, float] = defaultdict(float)

    for column, mix in proxies.items():
        balance = current.get(column) or 0.0
        for symbol, share in mix.items():
            total[symbol.upper()] += balance * share

    held = etrade_values()
    etrade_total = sum(current.get(c) or 0.0 for c in ETRADE_COLUMNS)
    held_total = sum(held.values()) or 1.0
    for symbol, value in held.items():
        total[symbol] += etrade_total * value / held_total

    return {"total": round_weights(total), "etrade": round_weights(held)}


AUDIT_MAX_SHARE = 0.35  # no asset-class group may be more than this share held...
AUDIT_MIN_SHARE = 0.10  # ...or less, or it reads as "never held" (candidates are exempt)


def audit() -> int:
    """Held share per universe section, printed as counts only. Exit 1 if any group is skewed.

    This is the privacy check that cannot live in the public test suite, because it needs the
    private holdings list to run. "Held" means held anywhere: brokerage tickers plus the proxy
    funds standing in for every other account.
    """
    sys.path.insert(0, str(HERE.parent))
    from telemetry import universe

    proxies = json.loads(PROXIES.read_text(encoding="utf-8"))
    held = set(etrade_values()) | {s.upper() for mix in proxies.values() for s in mix}
    by_section: dict[str, list[bool]] = defaultdict(list)
    for t in universe.load():
        by_section[t.section].append(t.symbol in held)
    worst, lowest = 0.0, 1.0
    for section, flags in by_section.items():
        share = sum(flags) / len(flags)
        if section != "candidate":
            worst, lowest = max(worst, share), min(lowest, share)
        print(f"  {section:<10} {len(flags):>3} tickers, {share:5.0%} held", file=sys.stderr)
    missing = held - {t.symbol for t in universe.load()}
    if missing:
        print(f"  {len(missing)} held ticker(s) not in the universe", file=sys.stderr)
    ok = worst <= AUDIT_MAX_SHARE and lowest >= AUDIT_MIN_SHARE
    print(
        f"audit {'PASS' if ok else 'FAIL'}: group shares {lowest:.0%}-{worst:.0%} "
        f"(allowed {AUDIT_MIN_SHARE:.0%}-{AUDIT_MAX_SHARE:.0%})",
        file=sys.stderr,
    )
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", action="store_true", help="pipe into `gh secret set`")
    parser.add_argument("--audit", action="store_true", help="check per-group held share")
    args = parser.parse_args()
    if args.audit:
        return audit()
    payload = json.dumps(build(), separators=(",", ":"))
    if args.set:
        subprocess.run(
            ["gh", "secret", "set", "PORTFOLIO_WEIGHTS", "--repo", "gcicc/telemetry"],
            input=payload,
            text=True,
            check=True,
        )
        print("PORTFOLIO_WEIGHTS updated", file=sys.stderr)
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
