# TELEMETRY — SPEC

Written 2026-11-10 from Greg's answers in the kickoff session. Assumptions are labelled
**[A]**. Greg can amend; this was not held for approval ("build it" pattern). Account-level
specifics behind the assumptions are in `notes.local.md`, which is gitignored: this repo is
public.

## Goal

A public page that gives a pulse check on a universe of tickers: technical state, measured
sentiment, relative strength. It refreshes on a schedule, so the owner can read the state of
what he holds without logging in to his brokerage. It must reveal **nothing about his portfolio
distribution**: no shares, values, weights, lots or cost basis, and no marker of which tickers
he holds.

Model: HANGAR and OVERHANG. A Python pipeline renders one page to GitHub Pages, refreshed by a
scheduled GitHub Action.

## Done criteria (testable)

- **D1 Universe.** `data/universe.csv` lists ≥ 50 tickers in asset-class groups (Stocks,
  US equity funds, International & real estate, Bonds & balanced, Diversifier candidates).
  Every holding is present. No group is more than 35% held, which keeps any group from reading
  as a personal list. This is checked locally by `scripts/write_weights_secret.py --audit`,
  because the check needs the private holdings list.
- **D2 No leak.** A blocking test fails if any committed file contains a held flag, a quantity,
  a position value, a cost basis, a portfolio weight or a reference to a private source file.
  The published lens carries no weight, coverage figure or basket member.
- **D3 Technicals.** Every ticker with ≥ 50 daily bars shows:
  - the `iscore` composite [−10, +10] and its dimension scores
  - RSI, MACD state, % from SMA50/SMA200 and 52-week position

  Under 200 bars the card is flagged as partial history. Scoring is `iscore`'s, never
  reimplemented.
- **D4 Drill-down.** Clicking a ticker shows candlesticks with SMA50/200 and Bollinger, RSI and
  MACD panes, volume, and computed support/resistance.
- **D5 Measured sentiment.** Four signals, each shown where it applies and marked "n/a" with a
  reason where it does not:
  - analyst actions (90 days)
  - insider Form 4 open-market purchases and sales (6 months)
  - short interest
  - options put/call

  A failed fetch keeps the last good value, marked stale. Sentiment is never blended into the
  composite. No model in the loop, no headline tone score.
- **D6 Market strip.** VIX, VIX/VIX3M, S&P vs 200d, 10-yr yield, HYG/IEF, DXY, gold and BTC,
  with a regime readout whose thresholds are printed on the page.
- **D7 Diversifier lens.** Candidates ranked by trailing-1Y total-return correlation with the
  *whole* portfolio, represented as a weighted proxy basket held in a GitHub secret.
  - Each candidate is measured leave-one-out.
  - Correlation is also shown against the brokerage sleeve and the S&P 500.
  - Without the secret, the S&P 500 stands in, labelled as such.
- **D8 Freshness.** Market-hours refresh every 15 min. The page shows run age and quote date,
  with an amber (> 45 min) or red (> 2 h) staleness badge. An open tab picks up new data
  without a reload.
- **D9 Look.** Crafted finish: a deliberate "mission-control telemetry" design, dark and light,
  contrast ≥ 4.5:1, `prefers-reduced-motion` honoured, no horizontal overflow at 390 px.
- **D10 Resilience.** A failed source keeps its last good payload and is marked stale. A build
  with no network renders from cache.
- **D11 QC.** Every build slice is reviewed by the `code-reviewer` agent before commit, and
  findings are fixed or recorded. Closeout is verified against this SPEC by an independent
  reviewer agent.
- **D12 Teaching cards.** Every scored ticker carries a card that reads "Because X, Y, Z → A".
  - **A** is the output of `iscore`'s backtested decision rules under the active profile.
    Moderate: Enter at composite ≥ +4. Trim when the composite is ≤ −4 now *and* at the last 2
    weekly closes. Exit when it is ≤ −6 now and at the last 3.
  - A is stated for both readers: "if you hold it" and "if you don't".
  - **X, Y, Z** are the largest dimension and indicator contributions in plain English, each
    with its number.
  - Measured sentiment appears as *confirms / contradicts* evidence and **never changes A**
    (Greg, 2026-11-10).
  - Intraday, A is marked provisional.
  - The thresholds and a "mechanical rule output, not advice" line appear on the card.

## Out of scope

- Hosting a server, or tick-by-tick streaming.
- Headline sentiment scoring, or any LLM in the pipeline.
- Sentiment-driven or discretionary recommendations: A is rule output only.
- Changes to the private portfolio dashboard.

## Constraints

- Public repo. Secrets (`PORTFOLIO_WEIGHTS`, `SEC_CONTACT`, `ISCORE_DEPLOY_KEY`) never reach `docs/`,
  `data/` or a log line.
- `iscore` is installed from a **private** repo with a read-only deploy key (ADR 0001, 0002).
- Pages served from `/docs` on `main`, branch build (PUBLISHING-PROTOCOL).
- Python 3.11, ruff. Dependencies limited to `iscore`'s set plus `jinja2` and `requests`.

## Assumptions

- **[A1]** The largest account is represented by a single balanced proxy fund. This must be
  verified against statement returns before D7 is called done (details in `notes.local.md`).
- **[A2]** Accounts with no allocation on file are proxied by an S&P 500 fund until their
  allocation is read.
- **[A3]** Weights are rounded to 5% before they go into the secret.
- **[A4]** Ticker names are public. Only amounts and the held/not-held distinction are private
  (Greg, 2026-11-10).

## Open questions

- **Q1 (blocks publishing, not building).** `PUBLISHING-PROTOCOL.md` says finance material never
  reaches Tier 2. This page carries market data only, with holdings unflagged. Does Greg treat
  it as finance (stay local or Artifact) or as a market page (Pages)?
- **Q2.** The project name `telemetry` becomes the URL at first push.
