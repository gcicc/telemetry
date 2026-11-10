# TELEMETRY — project rules

Large project. `SPEC.md` holds the goal and done criteria (D1–D12). ADRs are in `decisions/`;
they are never edited, only superseded.

## Architecture

`run.py` → `telemetry/universe.py` (data/universe.csv) → `telemetry/market.py` (one batched
Yahoo download, session clock) → `telemetry/technicals.py` (iscore scoring, weekly closes,
levels, overlays) + `telemetry/sentiment.py` (analysts, Form 4, short interest, put/call; daily
via `telemetry/cache.py`) + `telemetry/strip.py` (market tiles, regime) +
`telemetry/diversify.py` (correlation with the secret proxy basket) → `telemetry/rules.py`
(teaching cards) → `telemetry/render.py` → `docs/index.html` (shell), `docs/live.json` (every
run), `docs/history.json` (when a daily bar completes).

## Rules

- **Nothing committed may reveal Greg's distribution.** No held flag, quantity, value, weight
  or cost basis in any file; `universe.csv` has a closed schema; `PORTFOLIO_WEIGHTS` lives only
  in the GitHub secret and in memory. `tests/test_telemetry.py` enforces this — never weaken it.
- **Scoring is iscore's.** Never reimplement an indicator, in Python or JS.
- **The rule decides A; sentiment never does** (Greg, 2026-11-10). Sentiment is evidence only.
- No LLM calls in the pipeline. No headline tone scoring.
- A signal that does not apply is `{"status": "na", "reason": ...}`, never a neutral zero.
- Dependencies: jinja2, requests, yfinance, pandas, ta, plus iscore. Ask Greg before adding one.
- **QC gate:** every build slice is reviewed by the `code-reviewer` agent before it is
  committed. Fix or record each finding.
- Before committing: `python -m pytest -q` and `python -m ruff check telemetry tests run.py scripts`.
  Open the page over HTTP (`python -m http.server -d docs`) before saying a change is done.
- The refresh bot commits `docs/` and `data/`. `git pull --rebase` before editing. Generated
  files conflict? Re-run `python run.py --no-sentiment` and take the new output; never hand-merge.

## Local run

Use gfinance2's venv (it has iscore installed editable). For insiders, set `SEC_CONTACT`; for
the diversifier lens, `PORTFOLIO_WEIGHTS="$(python scripts/write_weights_secret.py)"`.
`scripts/proxies.local.json` is gitignored and private.
