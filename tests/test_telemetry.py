"""Tests for the pipeline's contracts. No network: every test runs on synthetic frames."""

from __future__ import annotations

import json
import re
import subprocess
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from telemetry import diversify, market, rules, sentiment, universe
from telemetry import technicals as tech

ROOT = Path(__file__).resolve().parent.parent


def frame(n: int = 400, end: str = "2026-11-09", drift: float = 0.0, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(end=end, periods=n)
    close = 100 * np.exp(np.cumsum(rng.normal(drift, 0.01, n)))
    return pd.DataFrame(
        {
            "Open": close * 0.998,
            "High": close * 1.01,
            "Low": close * 0.99,
            "Close": close,
            "Volume": rng.integers(1e6, 2e6, n).astype(float),
        },
        index=idx,
    )


# ── D2: nothing committed may reveal the distribution ────────────────────────────

FORBIDDEN_COLUMNS = re.compile(r"\b(held|holding|quantity|shares|weight|cost_basis|market_value)\b", re.I)
FORBIDDEN_PATHS = ("snaps.xlsx", "portfolio_all.csv", "etrade_lots.csv", "proxies.local.json")


def tracked_files() -> list[Path]:
    """Files git would publish; falls back to a walk when the repo is not initialised."""
    try:
        out = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        return [ROOT / p for p in out]
    except (subprocess.CalledProcessError, FileNotFoundError):
        skip = {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache"}
        return [p for p in ROOT.rglob("*") if p.is_file() and not skip & set(p.parts)]


def test_universe_schema_has_no_holding_column():
    header = (ROOT / "data" / "universe.csv").read_text(encoding="utf-8").splitlines()[0]
    assert tuple(header.split(",")) == universe.COLUMNS
    assert not FORBIDDEN_COLUMNS.search(header)


def test_universe_rejects_an_extra_column(tmp_path):
    bad = tmp_path / "u.csv"
    bad.write_text("symbol,name,kind,section,note,held\nNVDA,N,stock,equities,x,1\n")
    with pytest.raises(ValueError):
        universe.load(bad)


def test_private_sources_never_published():
    for path in tracked_files():
        assert path.name not in FORBIDDEN_PATHS, f"private file would be published: {path}"
        # Code and published data only; docs may name the private files to explain the rule.
        if path.suffix in {".py", ".csv", ".json", ".html", ".yml", ".js"}:
            if path.name in {"test_telemetry.py", "write_weights_secret.py"} or "decisions" in path.parts:
                continue  # these name the private files in order to keep them out
            text = path.read_text(encoding="utf-8", errors="ignore")
            for name in FORBIDDEN_PATHS:
                assert name not in text, f"{path} references {name}"


def test_published_json_has_no_weights_or_quantities():
    for name in ("live.json", "history.json"):
        path = ROOT / "docs" / name
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        for key in ('"weight', '"quantity"', '"shares"', '"held"', '"market_value"', '"cost'):
            assert key not in text, f"{name} contains {key}"


def test_secret_weights_never_reach_the_lens_output():
    weights = diversify.load_weights('{"total":{"AAA":0.6,"BBB":0.4},"etrade":{"AAA":1}}')
    bars = {s: frame(seed=i) for i, s in enumerate(["AAA", "BBB", "CCC", "SPY"])}
    text = json.dumps(diversify.lens(bars, ["CCC"], weights))
    # Basket members and their weights stay in memory; only candidate correlations leave.
    assert "AAA" not in text and "BBB" not in text and '"weight' not in text


# ── universe ─────────────────────────────────────────────────────────────────────


def test_universe_loads_and_meets_d1():
    tickers = universe.load()
    assert len(tickers) >= 50
    assert {t.section for t in tickers} == set(universe.SECTIONS)


# ── market session ───────────────────────────────────────────────────────────────


def test_partial_bar_split_only_during_session():
    f = frame(end="2026-11-10")
    during = datetime(2026, 11, 10, 11, 0, tzinfo=market.ET)
    after = datetime(2026, 11, 10, 17, 0, tzinfo=market.ET)
    done, partial = market.split_partial(f, during)
    assert partial and len(done) == len(f) - 1
    done, partial = market.split_partial(f, after)
    assert not partial and len(done) == len(f)


# ── technicals ───────────────────────────────────────────────────────────────────


def test_score_shape_and_bounds():
    scored = tech.score(frame(), {"vix": 18.0, "mcclellan": 0.0, "pct_above_50d": 50.0})
    assert -10 <= scored["composite"] <= 10
    assert set(scored["dims"]) == set(tech.DIMENSIONS)


def test_too_little_history_is_unscored_not_neutral():
    assert tech.score(frame(n=30), {"vix": 18.0}) is None


def test_weekly_closes_exclude_the_week_in_progress():
    f = frame(end="2026-11-10")  # Tuesday
    dates = [w["date"] for w in tech.weekly_composites(f, None, None, today=date(2026, 11, 10))]
    assert dates[-1] == "2026-11-06"  # last completed Friday
    assert all(pd.Timestamp(d).weekday() == 4 for d in dates)


# ── rules ────────────────────────────────────────────────────────────────────────


P = tech.PROFILE


def weeks(*values):
    return [{"date": f"2026-10-{i + 1:02d}", "composite": v} for i, v in enumerate(values)]


def test_enter_reads_the_current_composite():
    assert rules.decide(P.enter_trigger, weeks(0, 0))["action"] == "ENTER"
    assert rules.decide(P.enter_trigger - 0.01, weeks(0, 0))["action"] == "HOLD"


def test_trim_needs_consecutive_weekly_closes():
    t = P.trim_trigger
    assert rules.decide(t, weeks(*[t] * P.trim_weeks))["action"] == "TRIM"
    one_short = rules.decide(t, weeks(0, *[t] * (P.trim_weeks - 1)))
    assert one_short["action"] == "HOLD" and one_short["watch"]


def test_exit_outranks_trim():
    assert rules.decide(-9, weeks(*[P.exit_trigger] * P.exit_weeks))["action"] == "EXIT"


def test_sentiment_never_changes_the_action():
    scored = tech.score(frame(drift=0.002), {"vix": 15.0, "mcclellan": 0.0, "pct_above_50d": 50.0})
    w = weeks(1, 1)
    bullish = {
        "analyst": {
            "status": "ok",
            "up": 9,
            "down": 0,
            "net": 9,
            "target_raises": 9,
            "target_lowers": 0,
            "window_days": 90,
        }
    }
    bearish = {
        "analyst": {
            "status": "ok",
            "up": 0,
            "down": 9,
            "net": -9,
            "target_raises": 0,
            "target_lowers": 9,
            "window_days": 90,
        }
    }
    a = rules.card(scored, w, bullish, 15.0, False)["action"]
    b = rules.card(scored, w, bearish, 15.0, False)["action"]
    assert a == b


def test_drivers_agree_with_their_dimension():
    scored = tech.score(frame(drift=-0.003, seed=7), {"vix": 25.0, "mcclellan": 0.0, "pct_above_50d": 50.0})
    for d in rules.drivers(scored, 25.0):
        sub_sign = {"bullish": 1, "bearish": -1, "neutral": 0}[d["reads"]]
        dim_sign = 1 if d["score"] > 0 else -1
        assert sub_sign in (dim_sign, 0) or all(
            (scored["sub"][k] - 0.5) * dim_sign <= 0
            for k in rules.DIM_INDICATORS[d["dim"]]
            if scored["sub"].get(k) is not None
        )


def test_neutral_defaults_never_become_drivers():
    scored = tech.score(frame(), {"vix": 18.0, "mcclellan": 0.0, "pct_above_50d": 50.0})
    texts = " ".join(d["text"] for d in rules.drivers(scored, 18.0, n=5))
    assert "McClellan" not in texts and "50-day share" not in texts


# ── sentiment ────────────────────────────────────────────────────────────────────


def test_funds_get_reasons_not_zeros():
    for fn in (sentiment.short_interest, sentiment.put_call):
        out = fn("VWELX", "fund")
        assert out["status"] == "na" and out["reason"]
    assert sentiment.analyst_actions("VOO", "etf")["status"] == "na"
    assert sentiment.insider_activity("VOO", "etf", None)["status"] == "na"


FORM4 = """<ownershipDocument><issuer><issuerCik>0001045810</issuerCik></issuer>
<nonDerivativeTable>
<nonDerivativeTransaction><transactionCoding><transactionCode>S</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>100</value></transactionShares>
<transactionPricePerShare><value>50</value></transactionPricePerShare></transactionAmounts></nonDerivativeTransaction>
<nonDerivativeTransaction><transactionCoding><transactionCode>M</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>999</value></transactionShares></transactionAmounts></nonDerivativeTransaction>
</nonDerivativeTable></ownershipDocument>"""


def test_form4_parsing_and_issuer_filter():
    rows = sentiment.parse_form4(FORM4, issuer_cik=1045810)
    assert ("S", 100.0, 50.0) in rows and any(code == "M" for code, _, _ in rows)
    assert sentiment.parse_form4(FORM4, issuer_cik=999) == []


# ── diversifier lens ─────────────────────────────────────────────────────────────


def test_lens_falls_back_to_spy_without_secret():
    bars = {s: frame(seed=i) for i, s in enumerate(["SPY", "GLD"])}
    out = diversify.lens(bars, ["GLD"], None)
    assert out["basis"] == "fallback" and out["rows"][0]["total"] == out["rows"][0]["spy"]


def test_weights_are_normalised():
    w = diversify.load_weights('{"total":{"A":2,"B":2}}')
    assert w["total"] == {"A": 0.5, "B": 0.5}


# ── review findings (QC pass 1) ──────────────────────────────────────────────────


def test_lens_publishes_no_coverage_and_is_leave_one_out():
    bars = {s: frame(seed=i) for i, s in enumerate(["SPY", "GLD", "AAA"])}
    weights = {"total": {"GLD": 0.5, "AAA": 0.5}}
    out = diversify.lens(bars, ["GLD"], weights)
    assert "coverage" not in out
    # Leave-one-out: GLD is measured against AAA alone, not a basket that contains itself.
    rets = bars["GLD"]["Close"].pct_change().iloc[-252:]
    other = bars["AAA"]["Close"].pct_change().iloc[-252:]
    assert out["rows"][0]["total"] == round(rets.corr(other), 3)


def test_malformed_weights_do_not_echo_the_secret():
    with pytest.raises(diversify.WeightsError) as info:
        diversify.load_weights('{"total": {"NVDA": "secret-ish"}}')
    assert "secret-ish" not in str(info.value) and "NVDA" not in str(info.value)


def test_trim_needs_the_current_composite_too():
    t = P.trim_trigger
    recovered = rules.decide(2.0, weeks(*[t - 0.5] * P.trim_weeks))
    assert recovered["action"] == "HOLD"


def test_a_missing_week_breaks_the_run():
    t = P.trim_trigger
    gap = [
        {"date": "2026-10-02", "composite": t - 1},
        {"date": "2026-10-09", "composite": None},
        {"date": "2026-10-16", "composite": t - 1},
    ]
    assert rules.decide(t - 1, gap)["action"] != "TRIM" or P.trim_weeks == 1


def test_bar_stays_provisional_until_twenty_past_four():
    f = frame(end="2026-11-10")
    assert market.split_partial(f, datetime(2026, 11, 10, 16, 5, tzinfo=market.ET))[1]
    assert not market.split_partial(f, datetime(2026, 11, 10, 16, 25, tzinfo=market.ET))[1]


def test_sentiment_merge_keeps_last_good_and_refuses_a_broken_batch():
    old = {"NVDA": {"analyst": {"status": "ok", "net": 3}}}
    fresh = {
        "NVDA": {
            "analyst": sentiment.error("source error: X"),
            "short": {"status": "ok"},
            "putcall": {"status": "ok"},
        }
    }
    merged = sentiment.merge(fresh, old)
    assert merged["NVDA"]["analyst"]["net"] == 3 and merged["NVDA"]["analyst"]["stale"]
    broken = {"NVDA": {k: sentiment.error("x") for k in ("analyst", "short", "putcall")}}
    with pytest.raises(RuntimeError):
        sentiment.merge(broken, old)


def test_jsonable_keeps_numpy_bools_boolean():
    assert tech._jsonable({"x": np.bool_(True)}) == {"x": True}
