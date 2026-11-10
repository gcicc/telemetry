"""Teaching cards: "Because X, Y, Z → A".

**A** is the output of ``iscore``'s backtested decision rules under the active profile —
the same thresholds ``iscore.decisions`` applies — restated for two readers, one who holds
the ticker and one who does not (the page never knows which Greg is).

**X, Y, Z** are the dimensions that moved the composite most, each explained through its
most extreme indicator, with the number.

Measured sentiment is shown as evidence that *confirms* or *contradicts* A. It never changes
A (Greg, 2026-11-10): only the technical rule has a backtest behind it.
"""

from __future__ import annotations

from iscore.profiles import InvestorProfile

from .technicals import PROFILE

DIM_LABEL = {
    "trend": "Trend",
    "momentum": "Momentum",
    "volatility": "Volatility",
    "volume": "Volume",
    "breadth": "Market",
}

# Indicators whose value is a neutral default, not a measurement (see technicals.regime).
NEUTRAL_DEFAULTS = {"mcclellan", "pct_above_50d"}

# A dimension that moved the composite by less than this is not a reason worth teaching.
MIN_DRIVER = 0.1

DIM_INDICATORS = {
    "trend": ("adx_trend", "sma_cross", "price_vs_sma200"),
    "momentum": ("rsi", "macd_hist", "stochastic"),
    "volatility": ("bollinger_pctb", "atr_percentile", "bb_width_percentile"),
    "volume": ("obv_slope", "mfi", "up_down_vol_ratio"),
    "breadth": ("vix",),
}


def _band(value: float, low: float, high: float, low_word: str, high_word: str) -> str:
    if value < low:
        return f" — {low_word}"
    if value > high:
        return f" — {high_word}"
    return ""


def _ordinal(value: float) -> str:
    n = int(round(value))
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def explain(key: str, ind: dict, breadth_vix: float | None) -> str | None:
    """Plain-English reading of one indicator, with its number. None if not measurable."""
    g = ind.get
    try:
        if key == "adx_trend":
            adx = g("adx")
            side = "above" if g("price_above_sma50") else "below"
            strength = "strong" if adx >= 25 else "weak"
            return f"ADX {adx:.0f} ({strength} trend) with price {side} its 50-day average"
        if key == "sma_cross":
            ratio = g("sma50_sma200_ratio")
            kind = "golden-cross" if ratio >= 1 else "death-cross"
            widening = ", gap widening" if g("sma_widening") else ""
            return f"50-day average {(ratio - 1) * 100:+.1f}% vs the 200-day ({kind}{widening})"
        if key == "price_vs_sma200":
            return f"price {g('price_vs_sma200'):+.1f}% from its 200-day average"
        if key == "rsi":
            v = g("rsi")
            return f"RSI {v:.0f}" + _band(v, 30, 70, "oversold", "overbought")
        if key == "macd_hist":
            direction = "rising" if g("macd_rising") else "falling"
            return f"MACD histogram {g('macd_hist'):+.2f} and {direction}"
        if key == "stochastic":
            v = g("stochastic")
            return f"stochastic %K {v:.0f}" + _band(v, 20, 80, "oversold", "overbought")
        if key == "bollinger_pctb":
            v = g("bollinger_pctb")
            where = (
                "below the lower band" if v < 0 else "above the upper band" if v > 1 else "inside the bands"
            )
            return f"Bollinger %B {v:.2f} ({where})"
        if key == "atr_percentile":
            return f"daily range (ATR) at the {_ordinal(g('atr_percentile'))} percentile of its year"
        if key == "bb_width_percentile":
            v = g("bb_width_percentile")
            return f"band width at the {_ordinal(v)} percentile" + _band(
                v, 20, 80, "a squeeze", "volatility expanded"
            )
        if key == "obv_slope":
            v = g("obv_slope")
            return f"on-balance volume slope {v:+.2f}σ ({'accumulation' if v > 0 else 'distribution'})"
        if key == "mfi":
            v = g("mfi")
            return f"money-flow index {v:.0f}" + _band(v, 20, 80, "oversold", "overbought")
        if key == "up_down_vol_ratio":
            return f"up-day to down-day volume {g('up_down_vol_ratio'):.2f}"
        if key == "vix":
            return None if breadth_vix is None else f"VIX {breadth_vix:.1f} (market-wide)"
    except (TypeError, ValueError):
        return None  # an input was None: not measurable, not zero
    return None


def drivers(scored: dict, breadth_vix: float | None, n: int = 3) -> list[dict]:
    """The n dimensions that moved the composite most, each with its loudest indicator."""
    out = []
    dims = sorted(
        (d for d, s in scored["dims"].items() if s is not None and abs(s) >= MIN_DRIVER),
        key=lambda d: abs(scored["dims"][d]),
        reverse=True,
    )
    for dim in dims:
        candidates = [
            k for k in DIM_INDICATORS[dim] if k not in NEUTRAL_DEFAULTS and scored["sub"].get(k) is not None
        ]
        # Lead with the indicator that pushed the dimension the way it actually went, so the
        # teaching line never contradicts its own score.
        sign = 1 if scored["dims"][dim] > 0 else -1
        candidates.sort(
            key=lambda k: (
                (scored["sub"][k] - 0.5) * sign <= 0,
                -abs(scored["sub"][k] - 0.5),
            )
        )
        for key in candidates:
            text = explain(key, scored["ind"], breadth_vix)
            if text:
                sub = scored["sub"][key]
                out.append(
                    {
                        "dim": dim,
                        "label": DIM_LABEL[dim],
                        "score": scored["dims"][dim],
                        "text": text,
                        "reads": "bullish" if sub > 0.5 else "bearish" if sub < 0.5 else "neutral",
                    }
                )
                break
        if len(out) == n:
            break
    return out


def decide(composite: float, weekly: list[dict], p: InvestorProfile = PROFILE) -> dict:
    """iscore's rules (``iscore.decisions.check_trim_signals`` / ``check_exit_signals``):
    Trim and Exit need the current composite at or below the trigger *and* the last N
    completed weekly closes there too. Enter reads the current composite.

    A week with no score breaks the run: two closes either side of a gap are not consecutive.
    """
    closes = [w.get("composite") for w in weekly]

    def held_below(trigger: float, weeks: int) -> bool:
        tail = closes[-weeks:]
        return (
            composite <= trigger and len(tail) == weeks and all(c is not None and c <= trigger for c in tail)
        )

    if held_below(p.exit_trigger, p.exit_weeks):
        action = "EXIT"
    elif held_below(p.trim_trigger, p.trim_weeks):
        action = "TRIM"
    elif composite >= p.enter_trigger:
        action = "ENTER"
    else:
        action = "HOLD"
    closes = [c for c in closes if c is not None]

    watch = None
    if action == "HOLD":
        if closes and closes[-1] <= p.trim_trigger and composite <= p.trim_trigger:
            watch = (
                f"Trim watch: the last weekly close was {closes[-1]:+.1f}, at or below "
                f"{p.trim_trigger}. One more weekly close there confirms a Trim."
            )
        elif closes and closes[-1] <= p.trim_trigger:
            watch = (
                f"Trim averted for now: the last weekly close was {closes[-1]:+.1f}, but the "
                f"composite has recovered to {composite:+.1f}, above {p.trim_trigger}."
            )
        elif composite <= p.trim_trigger:
            watch = (
                f"Trim watch: the composite is {composite:+.1f} now, but the rule waits for "
                f"{p.trim_weeks} weekly closes at or below {p.trim_trigger}."
            )
        elif composite >= p.enter_trigger - 1:
            watch = f"Approaching entry: {composite:+.1f} against an Enter trigger of +{p.enter_trigger}."
    return {"action": action, "watch": watch}


GUIDANCE = {
    "ENTER": (
        "Adding is allowed by the rule.",
        "A new position is allowed by the rule, sized within the profile cap ({cap:.0%}).",
    ),
    "HOLD": (
        "Keep it — no rule has fired.",
        "No entry — wait for the composite to reach +{enter}.",
    ),
    "TRIM": (
        "The rule trims 25% of the position.",
        "No entry — the trend is failing.",
    ),
    "EXIT": (
        "The rule exits the whole position.",
        "No entry.",
    ),
}


def evidence(sentiment: dict, direction: int) -> list[dict]:
    """Each measured signal, marked as confirming or contradicting the card's direction."""
    rows = []

    def stance(sign: int) -> str:
        if sign == 0 or direction == 0:
            return "neutral"
        return "confirms" if sign == direction else "contradicts"

    a = sentiment.get("analyst", {})
    if a.get("status") == "ok":
        net = a["net"] if a["net"] else a["target_raises"] - a["target_lowers"]
        reading = (
            f"{a['up']} upgrades, {a['down']} downgrades; price targets "
            f"{a['target_raises']} raised, {a['target_lowers']} lowered ({a['window_days']} days)"
        )
        rows.append({"signal": "Analysts", "reading": reading, "stance": stance(_sign(net))})
    else:
        rows.append({"signal": "Analysts", "reading": a.get("reason", "n/a"), "stance": "na"})

    i = sentiment.get("insider", {})
    if i.get("status") == "ok":
        reading = (
            f"{i['buys']} open-market buys (${i['buy_value']:,.0f}), {i['sells']} sales "
            f"(${i['sell_value']:,.0f}) in 6 months"
        )
        if i["filings_read"] < i["filings"]:
            reading += f"; read {i['filings_read']} of {i['filings']} filings"
        if i.get("unpriced"):
            reading += f"; {i['unpriced']} without a reported price"
        # Purchases are informative; sales mostly are not (planned 10b5-1 sales, taxes).
        rows.append({"signal": "Insiders", "reading": reading, "stance": stance(1 if i["buys"] else 0)})
    else:
        rows.append({"signal": "Insiders", "reading": i.get("reason", "n/a"), "stance": "na"})

    s = sentiment.get("short", {})
    if s.get("status") == "ok":
        change = s.get("change_vs_prior_month")
        sign = 0 if change is None or abs(change) < 0.10 else (-1 if change > 0 else 1)
        reading = f"{s['pct_float']:.1%} of float short"
        if change is not None:
            reading += f", {change:+.0%} vs prior month"
        rows.append({"signal": "Short interest", "reading": reading, "stance": stance(sign)})
    else:
        rows.append({"signal": "Short interest", "reading": s.get("reason", "n/a"), "stance": "na"})

    o = sentiment.get("putcall", {})
    if o.get("status") == "ok":
        r = o.get("volume_ratio")
        basis = "volume"
        if r is None:
            r, basis = o.get("oi_ratio"), "open interest"
        if r is None:
            rows.append({"signal": "Options", "reading": "no put/call ratio reported", "stance": "na"})
        else:
            sign = -1 if r > 1.2 else 1 if r < 0.6 else 0
            rows.append(
                {
                    "signal": "Options",
                    "reading": f"put/call {basis} {r:.2f} (nearest two expiries)",
                    "stance": stance(sign),
                }
            )
    else:
        rows.append({"signal": "Options", "reading": o.get("reason", "n/a"), "stance": "na"})
    for row, key in zip(rows, ("analyst", "insider", "short", "putcall"), strict=True):
        if (sentiment.get(key) or {}).get("stale"):
            row["reading"] += " (last good value; latest fetch failed)"
    return rows


def card(
    scored: dict,
    weekly: list[dict],
    sentiment: dict,
    breadth_vix: float | None,
    provisional: bool,
    p: InvestorProfile = PROFILE,
) -> dict:
    decision = decide(scored["composite"], weekly, p)
    action = decision["action"]
    direction = {"ENTER": 1, "TRIM": -1, "EXIT": -1}.get(action)
    if direction is None:
        c = scored["composite"]
        direction = 1 if c >= 1 else -1 if c <= -1 else 0
    if_hold, if_not = GUIDANCE[action]
    return {
        "action": action,
        "composite": scored["composite"],
        "provisional": provisional,
        "because": drivers(scored, breadth_vix),
        "watch": decision["watch"],
        "ifHold": if_hold,
        "ifNot": if_not.format(cap=p.individual_max, enter=p.enter_trigger),
        "evidence": evidence(sentiment, direction),
        "rule": (
            f"{p.name.title()} profile: Enter at composite ≥ +{p.enter_trigger}; "
            f"Trim 25% after {p.trim_weeks} weekly closes ≤ {p.trim_trigger}; "
            f"Exit after {p.exit_weeks} weekly closes ≤ {p.exit_trigger}."
        ),
    }


def _sign(x: float) -> int:
    return 1 if x > 0 else -1 if x < 0 else 0
