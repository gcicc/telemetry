"""The market strip across the top of the page, and a regime readout.

The regime is a count of four stated tests, not a model. The thresholds below are rendered
on the page verbatim so a reader can check the call.
"""

from __future__ import annotations

import pandas as pd

from .technicals import _num

STRIP = [
    ("^GSPC", "S&P 500", "index"),
    ("^IXIC", "Nasdaq", "index"),
    ("^VIX", "VIX", "vol"),
    ("^TNX", "10Y yield", "yield"),
    ("DX-Y.NYB", "Dollar (DXY)", "index"),
    ("GC=F", "Gold", "price"),
    ("CL=F", "WTI crude", "price"),
    ("BTC-USD", "Bitcoin", "price"),
]
EXTRA = ["^VIX3M", "HYG", "IEF"]  # inputs to the regime, not shown as tiles

TESTS = [
    "VIX below 20",
    "VIX below its 3-month future (VIX/VIX3M < 1.0, contango)",
    "S&P 500 above its 200-day average",
    "High-yield credit (HYG/IEF) above its 50-day average",
]


def tiles(bars: dict[str, pd.DataFrame]) -> list[dict]:
    out = []
    for symbol, label, kind in STRIP:
        frame = bars.get(symbol)
        if frame is None or len(frame) < 2:
            out.append({"symbol": symbol, "label": label, "kind": kind, "last": None})
            continue
        close = frame["Close"]
        last, prev = float(close.iloc[-1]), float(close.iloc[-2])
        tile = {
            "symbol": symbol,
            "label": label,
            "kind": kind,
            "last": _num(last, 2),
            "chg": _num(last - prev, 3),
            "chgPct": _num(last / prev - 1, 4),
            "spark": [_num(v, 2) for v in close.iloc[-30:]],
            "asOf": frame.index[-1].date().isoformat(),
        }
        if kind == "yield":  # ^TNX is quoted in percent; the change reads in basis points
            tile["chgBp"] = _num((last - prev) * 100, 1)
        out.append(tile)
    return out


def regime(bars: dict[str, pd.DataFrame]) -> dict:
    def last(symbol):
        frame = bars.get(symbol)
        return None if frame is None or frame.empty else frame["Close"]

    vix, vix3m, gspc = last("^VIX"), last("^VIX3M"), last("^GSPC")
    hyg, ief = last("HYG"), last("IEF")
    results = []
    results.append(None if vix is None else bool(vix.iloc[-1] < 20))
    results.append(None if vix is None or vix3m is None else bool(vix.iloc[-1] / vix3m.iloc[-1] < 1.0))
    results.append(
        None if gspc is None or len(gspc) < 200 else bool(gspc.iloc[-1] > gspc.rolling(200).mean().iloc[-1])
    )
    if hyg is not None and ief is not None:
        ratio = (hyg / ief).dropna()
        results.append(bool(ratio.iloc[-1] > ratio.rolling(50).mean().iloc[-1]))
    else:
        results.append(None)

    measured = [r for r in results if r is not None]
    passed = sum(measured)
    if len(measured) < 3:
        call = "UNKNOWN"
    elif passed >= 3:
        call = "RISK-ON"
    elif passed <= 1:
        call = "RISK-OFF"
    else:
        call = "MIXED"
    return {
        "call": call,
        "passed": passed,
        "measured": len(measured),
        "tests": [{"text": t, "pass": r} for t, r in zip(TESTS, results, strict=True)],
        "vix": _num(vix.iloc[-1], 2) if vix is not None else None,
        "vixTerm": _num(vix.iloc[-1] / vix3m.iloc[-1], 3) if vix is not None and vix3m is not None else None,
        "rule": "RISK-ON when ≥ 3 of 4 tests pass, RISK-OFF when ≤ 1, otherwise MIXED.",
    }
