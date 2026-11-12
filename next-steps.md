---
name: telemetry
type: maintain
tier: 02-Maintain
category: finance
updated: 2026-11-12
note: moved from 01-Active-Projects 2026-11-12
---
# TELEMETRY — next steps

## Where this stands

Moved to `02-Maintain/` on 2026-11-12 and registered in the TELEMETRx suite (`suite.json` id
`telemetry`, group Trackers, accent `#4ade80`/`#15803d`, `live: false`). The generator now
loads the network chrome. It omits `data-built` so the shell stays byte-stable between 15-minute
runs. The masthead was checked through a local harness at 1280 px with no console errors.
`python run.py --no-sentiment` prices 93/93 tickers. 27 tests pass and ruff is clean.

Not yet published: no GitHub repo, no Pages, no cron running.

## Next task

1. Confirm SPEC Q1. Adding the page to the suite implies a market page on Pages; this note
   records that as an inference until Greg confirms it.
2. Publish: create private `gcicc/technicals` (ADR 0001) and public `gcicc/telemetry`, set
   secrets `ISCORE_TOKEN`, `SEC_CONTACT` and `PORTFOLIO_WEIGHTS`, enable Pages from `/docs` on
   `main`, run `workflow_dispatch`, and add the page to the published-pages ledger.
3. Once `https://gcicc.github.io/telemetry/` serves 200, set `live: true` in
   `03-Tools/suite-nav/suite.json`, run `python build.py`, and publish suite `docs/`.

## Blockers

- **A1 unverified:** the largest account's proxy fund still has to be checked against its statement
  returns (see `notes.local.md`). D7 isn't done until this is checked.
- Every card reads HOLD today: composites span −2.8 to +1.4 against the moderate profile's ±4.
  That's correct rule output. Whether the teaching page should show the moderate profile is
  Greg's call.
