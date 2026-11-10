"""Measured sentiment: what analysts, insiders, short sellers and option buyers *did*.

No model in the loop and no headline tone score (Greg, 2026-09-02, reaffirmed 2026-11-10).
Each signal is a count or a ratio from a named source. A signal that does not apply to a
ticker is returned as ``{"status": "na", "reason": ...}`` — never as a neutral zero.

None of this feeds the composite or the recommendation. It is evidence on the card.
"""

from __future__ import annotations

import os
import time
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta

import requests
import yfinance as yf

ANALYST_DAYS = 90
INSIDER_DAYS = 182
MAX_FORM4 = 300  # a cap, not a sample: the card reports filings_read vs filings
SEC_PAUSE = 0.15  # SEC asks for <= 10 requests/second


def na(reason: str) -> dict:
    """The signal does not apply, or the source has nothing. Final, not retried."""
    return {"status": "na", "reason": reason}


def error(reason: str) -> dict:
    """The fetch failed. Distinct from ``na``: ``merge`` keeps the last good value instead."""
    return {"status": "error", "reason": reason}


class Throttled(Exception):
    """SEC answered 403/429. Stop asking; more requests only extend the block."""


# --- analysts --------------------------------------------------------------


def analyst_actions(symbol: str, kind: str, now: datetime | None = None) -> dict:
    if kind != "stock":
        return na("funds have no analyst ratings")
    now = now or datetime.now(UTC)
    try:
        table = yf.Ticker(symbol).upgrades_downgrades
    except Exception as exc:  # noqa: BLE001 - yfinance raises YFDataException for "no history"
        if "YFData" in type(exc).__name__:
            return na("no analyst actions reported")
        raise
    if table is None or table.empty:
        return na("no analyst actions reported")
    cutoff = (now - timedelta(days=ANALYST_DAYS)).replace(tzinfo=None)
    recent = table[table.index >= cutoff]
    actions = recent["Action"].str.lower()
    up, down = int((actions == "up").sum()), int((actions == "down").sum())
    # Rating changes are rare; price-target moves are where most of the signal is.
    targets = recent.get("priceTargetAction")
    targets = targets.fillna("").str.lower() if targets is not None else None
    raises = int((targets == "raises").sum()) if targets is not None else 0
    lowers = int((targets == "lowers").sum()) if targets is not None else 0
    latest = table.sort_index().iloc[-1]
    return {
        "status": "ok",
        "window_days": ANALYST_DAYS,
        "up": up,
        "down": down,
        "net": up - down,
        "target_raises": raises,
        "target_lowers": lowers,
        "count": int(len(recent)),
        "latest": {
            "date": table.sort_index().index[-1].date().isoformat(),
            "firm": str(latest.get("Firm", "")),
            "action": str(latest.get("Action", "")),
            "to": str(latest.get("ToGrade", "")),
            "target": _float(latest.get("currentPriceTarget")),
        },
    }


# --- short interest -----------------------------------------------------------


def short_interest(symbol: str, kind: str) -> dict:
    if kind == "fund":
        return na("mutual funds cannot be sold short")
    info = yf.Ticker(symbol).info or {}
    pct = _float(info.get("shortPercentOfFloat"))
    if pct is None:
        return na("not reported for this ticker" if kind == "stock" else "not reported for ETFs")
    shares, prior = _float(info.get("sharesShort")), _float(info.get("sharesShortPriorMonth"))
    change = (shares / prior - 1) if shares and prior else None
    stamp = info.get("dateShortInterest")
    return {
        "status": "ok",
        "pct_float": round(pct, 4),
        "days_to_cover": _float(info.get("shortRatio")),
        "change_vs_prior_month": None if change is None else round(change, 4),
        "as_of": datetime.fromtimestamp(stamp, UTC).date().isoformat() if stamp else None,
    }


# --- options ------------------------------------------------------------------


def put_call(symbol: str, kind: str, expiries: int = 2) -> dict:
    if kind == "fund":
        return na("mutual funds have no listed options")
    ticker = yf.Ticker(symbol)
    dates = list(ticker.options or ())[:expiries]
    if not dates:
        return na("no listed options")
    calls_v = puts_v = calls_oi = puts_oi = 0.0
    for expiry in dates:
        chain = ticker.option_chain(expiry)
        # sum() skips NaN: a contract with no reported volume adds nothing, rather than a zero
        # standing in for a number Yahoo did not give.
        calls_v += float(chain.calls["volume"].sum(skipna=True))
        puts_v += float(chain.puts["volume"].sum(skipna=True))
        calls_oi += float(chain.calls["openInterest"].sum(skipna=True))
        puts_oi += float(chain.puts["openInterest"].sum(skipna=True))
    volume_ratio = round(puts_v / calls_v, 3) if calls_v > 0 else None
    oi_ratio = round(puts_oi / calls_oi, 3) if calls_oi > 0 else None
    if volume_ratio is None and oi_ratio is None:
        return na("no option volume or open interest reported")
    return {
        "status": "ok",
        "expiries": dates,
        # Volume is a snapshot of the session so far when this ran; open interest is the
        # prior day's settled figure and is the steadier of the two.
        "volume_ratio": volume_ratio,
        "oi_ratio": oi_ratio,
        "as_of": datetime.now(UTC).isoformat(timespec="minutes"),
    }


# --- insiders (SEC Form 4) --------------------------------------------------------


class Sec:
    """Minimal EDGAR client. SEC requires a real name and email in the User-Agent."""

    def __init__(self, contact: str):
        self.session = requests.Session()
        self.session.headers.update(
            {"User-Agent": f"TELEMETRY market page {contact}", "Accept-Encoding": "gzip, deflate"}
        )
        self._ciks: dict[str, int] | None = None

    def get(self, url: str) -> requests.Response:
        time.sleep(SEC_PAUSE)
        response = self.session.get(url, timeout=30)
        if response.status_code in (403, 429):
            raise Throttled(f"SEC returned {response.status_code}")
        response.raise_for_status()
        return response

    def cik(self, symbol: str) -> int | None:
        if self._ciks is None:
            table = self.get("https://www.sec.gov/files/company_tickers.json").json()
            self._ciks = {row["ticker"].upper(): int(row["cik_str"]) for row in table.values()}
        return self._ciks.get(symbol.upper())


def insider_activity(symbol: str, kind: str, sec: Sec | None, now: datetime | None = None) -> dict:
    """Open-market purchases (code P) and sales (code S) reported on Form 4.

    Grants, option exercises, gifts and tax withholding are excluded: they are not a
    decision to buy or sell at the market price.
    """
    if kind != "stock":
        return na("funds have no corporate insiders")
    if sec is None:
        return na("SEC contact not configured")
    cik = sec.cik(symbol)
    if cik is None:
        return na("no SEC registrant for this ticker")
    now = now or datetime.now(UTC)
    cutoff = (now - timedelta(days=INSIDER_DAYS)).date().isoformat()
    recent = sec.get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json").json()
    recent = recent["filings"]["recent"]
    rows = [
        (acc, doc, filed)
        for form, acc, doc, filed in zip(
            recent["form"],
            recent["accessionNumber"],
            recent["primaryDocument"],
            recent["filingDate"],
            strict=False,
        )
        if form == "4" and filed >= cutoff
    ]
    if not rows:
        return na("no Form 4 filed in 6 months (foreign issuers file none)")

    totals = {"P": [0.0, 0], "S": [0.0, 0]}  # priced value, transactions
    unpriced = read = 0
    for acc, doc, _ in rows[:MAX_FORM4]:
        xml_name = doc.rsplit("/", 1)[-1]
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{xml_name}"
        try:
            parsed = parse_form4(sec.get(url).text, issuer_cik=cik)
        except Throttled:
            return error("SEC throttled the request")
        except (requests.RequestException, ET.ParseError):
            continue  # not counted as read
        read += 1
        for code, shares, price in parsed:
            if code in totals:
                totals[code][1] += 1
                if price is None:
                    unpriced += 1  # a blank price is unknown, not zero
                else:
                    totals[code][0] += shares * price
    if read == 0:
        return error("no Form 4 could be read")
    return {
        "status": "ok",
        "window_days": INSIDER_DAYS,
        "filings": len(rows),
        "filings_read": read,
        "buys": totals["P"][1],
        "buy_value": round(totals["P"][0]),
        "sells": totals["S"][1],
        "sell_value": round(totals["S"][0]),
        "unpriced": unpriced,
    }


def parse_form4(text: str, issuer_cik: int | None = None) -> list[tuple[str, float, float | None]]:
    """(transaction code, shares, price) for each non-derivative transaction.

    A registrant's filing index also lists Form 4s where it is the *reporting owner* of
    another company's stock. Those are dropped by checking the issuer CIK.
    """
    root = ET.fromstring(text)
    if issuer_cik is not None:
        found = (root.findtext("issuer/issuerCik") or "").strip()
        if found and int(found) != issuer_cik:
            return []
    out = []
    for tx in root.iter("nonDerivativeTransaction"):
        code = (tx.findtext("transactionCoding/transactionCode") or "").strip()
        shares = _float(tx.findtext("transactionAmounts/transactionShares/value"))
        price = _float(tx.findtext("transactionAmounts/transactionPricePerShare/value"))
        if code and shares:
            out.append((code, shares, price))
    return out


# --- all signals for one ticker ----------------------------------------------------


def collect(symbol: str, kind: str, sec: Sec | None) -> dict:
    """Every signal for one ticker. One failing source never sinks the others."""
    out = {}
    for name, fn in (
        ("analyst", lambda: analyst_actions(symbol, kind)),
        ("insider", lambda: insider_activity(symbol, kind, sec)),
        ("short", lambda: short_interest(symbol, kind)),
        ("putcall", lambda: put_call(symbol, kind)),
    ):
        try:
            out[name] = fn()
        except Throttled:
            out[name] = error("SEC throttled the request")
        except Exception as exc:  # noqa: BLE001 - a source outage must not fail the run
            out[name] = error(f"source error: {type(exc).__name__}")
    return out


MAX_ERROR_SHARE = 0.5


def merge(fresh: dict, previous: dict | None) -> dict:
    """Per ticker and per signal: a failed fetch keeps the last good value, marked stale.

    Raises when more than MAX_ERROR_SHARE of signals failed, so ``cache.refresh`` keeps the
    whole previous payload rather than saving a mostly broken one with a fresh timestamp.
    """
    previous = previous or {}
    signals = [s for per in fresh.values() for s in per.values()]
    errors = sum(1 for s in signals if s.get("status") == "error")
    if signals and errors / len(signals) > MAX_ERROR_SHARE:
        raise RuntimeError(f"{errors} of {len(signals)} sentiment signals failed")
    out = {}
    for symbol, per in fresh.items():
        merged = {}
        for name, value in per.items():
            old = (previous.get(symbol) or {}).get(name)
            if value.get("status") == "error" and old and old.get("status") in ("ok", "na"):
                merged[name] = {**old, "stale": True}
            elif value.get("status") == "error":
                merged[name] = na(f"fetch failed ({value['reason']}); retried at the next daily refresh")
            else:
                merged[name] = value
        out[symbol] = merged
    return out


def sec_client() -> Sec | None:
    contact = os.environ.get("SEC_CONTACT", "").strip()
    return Sec(contact) if contact else None


def _float(value) -> float | None:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return None if value != value else value  # NaN check
