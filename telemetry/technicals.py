"""Indicators, scores, levels and chart series — all from ``iscore``.

Nothing here reimplements an indicator. ``iscore`` computes and scores; this module only
reshapes. The chart overlays use the same ``ta`` library ``iscore`` scores from, so the
chart and the score cannot tell different stories (the portfolio-dashboard rule).
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from iscore.indicators import compute_breadth_indicators, compute_ticker_indicators
from iscore.profiles import get_profile
from iscore.ranges import compute_ranges
from iscore.scoring import score_composite
from ta.momentum import RSIIndicator
from ta.trend import MACD, SMAIndicator
from ta.volatility import BollingerBands

DIMENSIONS = ("trend", "momentum", "volatility", "volume", "breadth")
MIN_BARS = 50
WEEKS_OF_HISTORY = 4  # enough for the moderate profile's 3-week exit rule, plus one
CHART_BARS = 252
RS_WINDOWS = {"m1": 21, "m3": 63, "m6": 126, "y1": 252}

PROFILE = get_profile(None)


def _num(value, places: int = 4):
    """A JSON-safe float: NaN and inf become None, never a fake zero."""
    if value is None:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(value) or math.isinf(value) else round(value, places)


def regime(gspc: pd.DataFrame | None, vix: pd.DataFrame | None) -> dict:
    """Breadth inputs for the composite.

    McClellan and % above 50d need all ~500 S&P constituents. They are left at iscore's
    neutral defaults and the page says so: a neutral breadth score is honest here, an
    invented one would not be.
    """
    if gspc is None or vix is None or gspc.empty or vix.empty:
        return {"vix": float("nan"), "mcclellan": 0.0, "pct_above_50d": 50.0}
    return compute_breadth_indicators(gspc, vix, sp500_data=None)


def score(frame: pd.DataFrame, breadth: dict) -> dict | None:
    """Composite, dimension scores, indicator readings and sub-scores for one frame."""
    if frame is None or len(frame) < MIN_BARS:
        return None
    indicators = compute_ticker_indicators(frame)
    scored = score_composite({**indicators, **breadth})
    return {
        "composite": _num(scored["composite_5d"], 2),
        "dims": {d: _num(scored["dimension_scores"][d], 3) for d in DIMENSIONS},
        "sub": {k: _num(v, 3) for k, v in scored["sub_scores"].items()},
        "ind": {k: _num(v, 4) for k, v in indicators.items()},
    }


def weekly_composites(
    frame: pd.DataFrame,
    gspc: pd.DataFrame | None,
    vix: pd.DataFrame | None,
    today=None,
) -> list[dict]:
    """Composite at each of the last few completed weekly closes (last bar of each week).

    The decision rules are stated in weekly closes, so this is what Trim and Exit read.
    Each historical score uses the VIX as it stood that day, not today's.
    """
    if frame is None or len(frame) < MIN_BARS:
        return []
    last_day = frame.index[-1].date()
    periods = frame.index.to_period("W-FRI")
    week_ends = [
        stamp
        for stamp, period in zip(frame.groupby(periods).tail(1).index, sorted(set(periods)), strict=True)
        # A week counts only once it is over: its Friday has passed, or the frame
        # (completed bars only) already holds that Friday's close.
        if period.end_time.date() < last_day
        or period.end_time.date() == stamp.date()
        or (today is not None and period.end_time.date() < today)
    ]
    out = []
    for stamp in week_ends[-WEEKS_OF_HISTORY:]:
        past = frame.loc[:stamp]
        breadth = regime(
            gspc.loc[:stamp] if gspc is not None else None,
            vix.loc[:stamp] if vix is not None else None,
        )
        scored = score(past, breadth)
        if scored:
            out.append({"date": stamp.date().isoformat(), "composite": scored["composite"]})
    return out


def overlays(frame: pd.DataFrame) -> dict:
    """The lines the drill-down draws, aligned to the last CHART_BARS bars."""
    close = frame["Close"]
    bands = BollingerBands(close=close, window=20, window_dev=2)
    macd = MACD(close=close, window_fast=12, window_slow=26, window_sign=9)
    line, signal = macd.macd(), macd.macd_signal()
    series = {
        "sma50": SMAIndicator(close=close, window=50).sma_indicator(),
        "sma200": SMAIndicator(close=close, window=200).sma_indicator(),
        "bbU": bands.bollinger_hband(),
        "bbL": bands.bollinger_lband(),
        "rsi": RSIIndicator(close=close, window=14).rsi(),
        "macd": line,
        "macdSig": signal,
        "macdHist": line - signal,
    }
    return {k: [_num(v, 3) for v in s.iloc[-CHART_BARS:]] for k, s in series.items()}


def pack_bars(frame: pd.DataFrame) -> list[list]:
    """[date, open, high, low, close, volume] for the last CHART_BARS bars."""
    rows = []
    for stamp, row in frame.iloc[-CHART_BARS:].iterrows():
        rows.append(
            [
                stamp.date().isoformat(),
                _num(row["Open"], 2),
                _num(row["High"], 2),
                _num(row["Low"], 2),
                _num(row["Close"], 2),
                int(row["Volume"]) if pd.notna(row["Volume"]) else 0,
            ]
        )
    return rows


def levels(frame: pd.DataFrame) -> dict:
    """Support/resistance, 52-week position, ATR envelope, volume profile (iscore.ranges)."""
    ranges = compute_ranges(frame)
    return _jsonable(ranges)


def returns(frame: pd.DataFrame) -> dict:
    """Trailing price returns over RS_WINDOWS, from closes (no dividends — stated on page)."""
    close = frame["Close"]
    out = {}
    for key, n in RS_WINDOWS.items():
        out[key] = _num(close.iloc[-1] / close.iloc[-1 - n] - 1, 4) if len(close) > n else None
    return out


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]
    if isinstance(value, bool | np.bool_):
        return bool(value)
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return _num(value, 4)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    try:
        return _num(float(value), 4)
    except (TypeError, ValueError):
        return str(value)
