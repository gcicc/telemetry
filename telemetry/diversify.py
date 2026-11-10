"""Correlation of each diversifier candidate with the owner's whole portfolio.

The portfolio is represented by a basket of tradeable proxy tickers whose weights arrive in
the ``PORTFOLIO_WEIGHTS`` secret as ``{"total": {...}, "etrade": {...}}`` (the second key is
the brokerage sleeve on its own).

Privacy contract — the weights, the basket's members and whether any basket member failed to
price never leave this module. Only per-candidate correlations are returned, and each one is
computed against the basket *with that candidate removed* (leave-one-out), so a candidate
that is also held cannot reveal itself through a self-inflated correlation.

With no secret, the S&P 500 stands in and the page says so. The brokerage sleeve alone is
never presented as "the portfolio": it is a minority of the whole and reads as far more
concentrated than the whole is.
"""

from __future__ import annotations

import json
import os

import pandas as pd

from .technicals import _num

WINDOW = 252
FALLBACK = {"SPY": 1.0}


class WeightsError(ValueError):
    """Raised with a generic message: the secret's content must never reach a public log."""


def load_weights(raw: str | None = None) -> dict[str, dict[str, float]] | None:
    raw = raw if raw is not None else os.environ.get("PORTFOLIO_WEIGHTS", "")
    if not raw.strip():
        return None
    try:
        data = json.loads(raw)
        out = {}
        for basket in ("total", "etrade"):
            weights = {k.upper(): float(v) for k, v in (data.get(basket) or {}).items()}
            weights = {k: v for k, v in weights.items() if v > 0}
            if weights:
                total = sum(weights.values())
                out[basket] = {k: v / total for k, v in weights.items()}
    except (ValueError, TypeError, AttributeError):
        raise WeightsError("PORTFOLIO_WEIGHTS is malformed") from None
    return out or None


def weight_symbols(weights: dict | None) -> list[str]:
    if not weights:
        return list(FALLBACK)
    return sorted({s for basket in weights.values() for s in basket})


def _returns(bars: dict[str, pd.DataFrame], symbols) -> pd.DataFrame:
    """Total-return series where available (Adj Close), so ex-dividend drops on bond and
    managed-futures funds do not distort the ranking. Charts and scores keep raw prices."""
    closes = {}
    for s in symbols:
        if s in bars:
            frame = bars[s]
            closes[s] = frame["Adj Close"] if "Adj Close" in frame else frame["Close"]
    return pd.DataFrame(closes).sort_index().pct_change(fill_method=None).iloc[-WINDOW:]


def _basket(rets: pd.DataFrame, weights: dict[str, float], exclude: str | None = None):
    """Daily-rebalanced weighted return, with ``exclude`` left out and the rest renormalised."""
    have = {s: w for s, w in weights.items() if s in rets.columns and s != exclude}
    if not have:
        return None
    total = sum(have.values())
    frame = rets[list(have)].dropna(how="any")
    return (frame * pd.Series({s: w / total for s, w in have.items()})).sum(axis=1)


def _corr(a: pd.Series, b: pd.Series | None):
    if b is None:
        return None
    joined = pd.concat([a, b], axis=1).dropna()
    return _num(joined.iloc[:, 0].corr(joined.iloc[:, 1]), 3) if len(joined) > 60 else None


def lens(bars: dict[str, pd.DataFrame], candidates: list[str], weights: dict | None) -> dict:
    baskets = weights or {"total": FALLBACK}
    symbols = set(candidates) | {s for b in baskets.values() for s in b} | {"SPY"}
    rets = _returns(bars, symbols)
    spy = rets["SPY"] if "SPY" in rets else None

    rows = []
    for symbol in candidates:
        if symbol not in rets:
            continue
        rows.append(
            {
                "symbol": symbol,
                "total": _corr(rets[symbol], _basket(rets, baskets["total"], exclude=symbol)),
                "sleeve": _corr(rets[symbol], _basket(rets, baskets["etrade"], exclude=symbol))
                if "etrade" in baskets
                else None,
                "spy": _corr(rets[symbol], spy),
            }
        )
    rows.sort(key=lambda r: (r["total"] is None, r["total"] if r["total"] is not None else 0))
    return {
        "basis": "portfolio" if weights else "fallback",
        "basisNote": (
            "Whole portfolio via proxy funds, weights private"
            if weights
            else "Portfolio weights not configured, so the S&P 500 stands in"
        ),
        "window": WINDOW,
        "rows": rows,
    }
