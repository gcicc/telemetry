# TELEMETRY

A market console for a universe of 56 stocks, ETFs and mutual funds. For each ticker it shows:

- its technical state, scored by the iscore engine
- measured sentiment: analysts, insiders, short sellers and option buyers
- a teaching card that reads **"Because X, Y, Z → A"**, where A is the output of a backtested
  rule

Python renders the page, and a scheduled GitHub Action refreshes it every 15 minutes during US
market hours.

```bash
python run.py                 # fetch, score, write docs/
python run.py --no-sentiment  # skip the daily sentiment pass (fast)
python -m http.server -d docs # view at http://localhost:8000
```

## What is on the page

| Panel | Source |
|---|---|
| Market strip and regime (4 stated tests) | Yahoo: S&P, Nasdaq, VIX, VIX3M, 10Y, DXY, gold, crude, BTC, HYG/IEF |
| Signal board: composite, 5 dimensions, RSI, vs 200d, 52-week position, rule, sentiment | iscore on Yahoo daily bars |
| Ticker card: Because X, Y, Z → A, if-you-hold / if-you-don't, evidence | `telemetry/rules.py` over iscore's moderate profile |
| Chart: candles, SMA 50/200, Bollinger, support/resistance, volume, RSI, MACD | iscore.ranges, `ta` |
| Diversifier lens | Correlation with a private proxy basket of the whole portfolio |
| Relative strength vs SPY, 1M–1Y | Yahoo closes (dividends excluded) |

## What it will not do

- **Reveal a holding.** The universe has no held flag, and the weights live only in a secret.
- **Let sentiment change the rule.** Sentiment is shown as evidence only.
- **Use a language model** anywhere in the pipeline.
- **Show a neutral zero where data is missing.** A missing value reads "n/a" with the reason.

## Secrets

| Secret | Use |
|---|---|
| `ISCORE_DEPLOY_KEY` | Private half of the read-only deploy key on the private `technicals` repo (ADR 0002) |
| `SEC_CONTACT` | Contact string for SEC EDGAR's required User-Agent |
| `PORTFOLIO_WEIGHTS` | Proxy-basket weights. Set it with `python scripts/write_weights_secret.py --set` |
