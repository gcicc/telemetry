"""TELEMETRY entry point.

    python run.py                 # fetch prices, refresh stale sources, write docs/
    python run.py --force         # also refetch sentiment regardless of its age
    python run.py --no-sentiment  # skip the sentiment refresh, serve its cache

Secrets, all optional, read from the environment:
    PORTFOLIO_WEIGHTS  proxy-basket weights for the diversifier lens (never written out)
    SEC_CONTACT        name/email for the SEC User-Agent; without it insiders read "n/a"
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime

from telemetry import cache, diversify, market, render, rules, sentiment, strip, universe
from telemetry import technicals as tech
from telemetry.technicals import _num

MIN_COVERAGE = 0.8  # below this share of the universe priced, keep the last good page


def build(force: bool = False, with_sentiment: bool = True) -> int:
    tickers = universe.load()
    weights = diversify.load_weights()
    symbols = list(
        dict.fromkeys(
            [t.symbol for t in tickers]
            + [s for s, _, _ in strip.STRIP]
            + strip.EXTRA
            + diversify.weight_symbols(weights)
        )
    )

    # The symbol count would include basket-only proxies, so it is not printed: Actions logs
    # on a public repo are public.
    print("fetching prices")
    bars = market.fetch_bars(symbols)
    priced = sum(1 for t in tickers if t.symbol in bars)
    print(f"  priced {priced}/{len(tickers)} universe tickers")
    if priced < MIN_COVERAGE * len(tickers):
        print("  [FAIL] price coverage too low; keeping the previous page", file=sys.stderr)
        return 1

    at = market.now_et()
    gspc, vix = bars.get("^GSPC"), bars.get("^VIX")
    breadth = tech.regime(gspc, vix)
    gspc_done = market.split_partial(gspc, at)[0] if gspc is not None else None
    vix_done = market.split_partial(vix, at)[0] if vix is not None else None
    vix_now = _num(breadth.get("vix"), 2)
    breadth_missing = vix_now is None

    sec = sentiment.sec_client()
    if with_sentiment:
        previous = (cache.load("sentiment") or {}).get("data")
        signals, signals_at = cache.refresh(
            "sentiment",
            lambda: sentiment.merge(
                {t.symbol: sentiment.collect(t.symbol, t.kind, sec) for t in tickers if t.kind != "fund"},
                previous,
            ),
            force=force,
        )
    else:
        envelope = cache.load("sentiment") or {}
        signals, signals_at = envelope.get("data"), envelope.get("fetched_at")
    signals = signals or {}

    spy_returns = tech.returns(bars["SPY"]) if "SPY" in bars else {}
    records, history, missing = {}, {}, []
    for t in tickers:
        frame = bars.get(t.symbol)
        if frame is None or len(frame) < tech.MIN_BARS:
            missing.append(t.symbol)
            continue
        done, partial = market.split_partial(frame, at)
        scored = tech.score(frame, breadth)
        weekly = tech.weekly_composites(done, gspc_done, vix_done, today=at.date())
        fund_signals = {
            k: sentiment.na("mutual funds have no ratings, insiders, short sales or options")
            for k in ("analyst", "insider", "short", "putcall")
        }
        pending = {k: sentiment.na("sentiment not yet fetched") for k in fund_signals}
        sig = signals.get(t.symbol) or (fund_signals if t.is_fund else pending)
        dims = dict(scored["dims"])
        flags = []
        if t.is_fund:
            # Mutual funds report no volume; iscore scores that as neutral. Show it as absent.
            dims["volume"] = None
            flags.append("Mutual fund: one price a day and no volume, so the volume dimension is n/a.")
        if len(done) < 200:
            flags.append(
                f"Only {len(done)} daily bars: the 200-day average is not yet defined, so trend "
                "scores are partly neutral defaults."
            )
        if breadth_missing:
            flags.append("Market data (VIX) unavailable this run: the market dimension is neutral.")
        close = frame["Close"]
        last_bar = frame.iloc[-1]
        rets = tech.returns(frame)
        lv = tech.levels(done)
        records[t.symbol] = {
            "symbol": t.symbol,
            "name": t.name,
            "kind": t.kind,
            "section": t.section,
            "note": t.note,
            "asOf": frame.index[-1].date().isoformat(),
            "provisional": partial,
            "price": _num(close.iloc[-1], 2),
            "prev": _num(close.iloc[-2], 2),
            "chgPct": _num(close.iloc[-1] / close.iloc[-2] - 1, 4),
            "today": [
                frame.index[-1].date().isoformat(),
                _num(last_bar["Open"], 2),
                _num(last_bar["High"], 2),
                _num(last_bar["Low"], 2),
                _num(last_bar["Close"], 2),
                int(last_bar["Volume"]),
            ],
            "spark": [_num(v, 2) for v in close.iloc[-30:]],
            "composite": scored["composite"],
            "dims": dims,
            "flags": flags,
            "ind": {
                k: scored["ind"].get(k)
                for k in (
                    "rsi",
                    "macd_hist",
                    "macd_rising",
                    "adx",
                    "price_vs_sma200",
                    "sma50",
                    "sma200",
                    "bollinger_pctb",
                    "mfi",
                    "atr_percentile",
                )
            },
            "pctSma50": _num(close.iloc[-1] / scored["ind"]["sma50"] - 1, 4)
            if scored["ind"].get("sma50") is not None
            else None,
            "range52": (lv.get("position") or {}),
            "weekly": weekly,
            "returns": rets,
            "vsSpy": {
                k: _num(rets[k] - spy_returns[k], 4)
                if rets.get(k) is not None and spy_returns.get(k) is not None
                else None
                for k in rets
            },
            "sentiment": sig,
            "card": rules.card(scored, weekly, sig, vix_now, partial),
        }
        history[t.symbol] = {
            "bars": tech.pack_bars(done),
            "ov": tech.overlays(done),
            "levels": {k: lv.get(k) for k in ("pivots", "atr", "profile", "movingAverages")},
        }

    lens = diversify.lens(bars, [t.symbol for t in tickers if t.section == "candidate"], weights)
    for row in lens["rows"]:
        row["composite"] = records.get(row["symbol"], {}).get("composite")

    p = tech.PROFILE
    live = {
        "meta": {
            "generated": datetime.now(UTC).isoformat(timespec="seconds"),
            "sessionOpen": market.session_open(at),
            "quoteNote": "Yahoo quotes, delayed up to 15 minutes. Returns exclude dividends.",
            "sentimentAt": signals_at,
            "profile": {
                "name": p.name,
                "enter": p.enter_trigger,
                "trim": p.trim_trigger,
                "trimWeeks": p.trim_weeks,
                "exit": p.exit_trigger,
                "exitWeeks": p.exit_weeks,
            },
            "breadthNote": (
                "Market breadth uses VIX only; McClellan and % above 50-day are held at "
                "neutral because they need all 500 S&P constituents."
            ),
            "missing": missing,
            "sections": universe.SECTIONS,
        },
        "strip": strip.tiles(bars),
        "regime": strip.regime(bars),
        "tickers": records,
        "lens": lens,
    }
    hist = {
        "asOf": max((h["bars"][-1][0] for h in history.values() if h["bars"]), default=None),
        "tickers": history,
    }
    changed = render.write_all(live, hist)
    print("wrote: " + ", ".join(f"{k}{'' if v else ' (unchanged)'}" for k, v in changed.items()))
    if missing:
        print(f"  no usable history: {', '.join(missing)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--no-sentiment", action="store_true")
    args = parser.parse_args(argv)
    return build(force=args.force, with_sentiment=not args.no_sentiment)


if __name__ == "__main__":
    raise SystemExit(main())
