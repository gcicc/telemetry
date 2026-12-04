"""Daily price bars from Yahoo, plus the US session clock.

One batched download per run covers the whole universe, the market strip and any proxy
tickers the diversifier basket needs. During the session Yahoo includes today's bar as it
forms; that bar is *provisional* and everything computed from it is labelled so.

Yahoo quotes are delayed up to ~15 minutes. The page says so next to the quote time.
"""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

ET = ZoneInfo("America/New_York")
OHLCV = ["Open", "High", "Low", "Close", "Volume"]
COLUMNS = [*OHLCV, "Adj Close"]  # Adj Close feeds the diversifier lens only
SESSION_OPEN = time(9, 30)
SESSION_CLOSE = time(16, 0)
# Yahoo lags ~15 min, so a bar is not treated as the official close until this long after.
FINAL_AFTER = time(16, 20)


def now_et() -> datetime:
    return datetime.now(ET)


def session_open(at: datetime | None = None) -> bool:
    """True on a weekday between 09:30 and 16:00 ET. Exchange holidays are not modelled:
    on a holiday Yahoo returns no bar for today, so nothing is marked provisional anyway."""
    at = at or now_et()
    return at.weekday() < 5 and SESSION_OPEN <= at.time() < SESSION_CLOSE


def fetch_bars(symbols: list[str], period: str = "2y") -> dict[str, pd.DataFrame]:
    """Daily OHLCV per symbol. Symbols Yahoo returns nothing for are simply absent.

    ``auto_adjust=False`` keeps raw OHLC (split-adjusted, not dividend-adjusted), which
    is what ``iscore`` was calibrated on and what a chart reader expects to see.
    """
    raw = yf.download(
        symbols,
        period=period,
        interval="1d",
        auto_adjust=False,
        group_by="column",
        progress=False,
        threads=True,
    )
    if raw is None or raw.empty:
        return {}

    out: dict[str, pd.DataFrame] = {}
    if raw.columns.nlevels == 2:
        for symbol in symbols:
            try:
                frame = raw.loc[:, pd.IndexSlice[COLUMNS, symbol]].copy()
            except KeyError:
                continue
            # Newer pandas drops the scalar-selected ticker level itself; older keeps it.
            if frame.columns.nlevels == 2:
                frame.columns = frame.columns.droplevel(1)
            frame = _clean(frame)
            if not frame.empty:
                out[symbol] = frame
    elif len(symbols) == 1:
        frame = _clean(raw[COLUMNS].copy())
        if not frame.empty:
            out[symbols[0]] = frame
    return out


def _clean(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.dropna(subset=["Close"])
    frame.index = pd.to_datetime(frame.index).tz_localize(None)
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    # Mutual funds report no volume; keep the column so every frame has one shape.
    frame["Volume"] = frame["Volume"].fillna(0)
    return frame


def split_partial(frame: pd.DataFrame, at: datetime | None = None) -> tuple[pd.DataFrame, bool]:
    """Return (completed bars, whether the last bar is today's still-forming bar).

    The bar stays provisional from the open until FINAL_AFTER, not just until 16:00: Yahoo's
    delay means a bar read at 16:05 is not yet the official close.
    """
    at = at or now_et()
    if frame.empty:
        return frame, False
    last_day = frame.index[-1].date()
    partial = last_day == at.date() and at.weekday() < 5 and SESSION_OPEN <= at.time() < FINAL_AFTER
    return (frame.iloc[:-1] if partial else frame), partial
