---
name: telemetry
type: project
category: finance
updated: 2026-11-10
---
# TELEMETRY — next steps

## Where this stands

Built locally 2026-11-10, not yet published. `python run.py` prices 56/56 tickers, scores them
with iscore, writes teaching cards, measured sentiment, the market strip and regime, the
diversifier lens (against the whole portfolio via the private weights secret) and relative
strength. 20 tests pass, ruff clean. Checked in Chrome at 1280 and 390 px with no
horizontal overflow and no console errors.

## Next task

1. Greg answers SPEC Q1: is this page "finance" under the publishing protocol (stay local) or a
   market page (Pages)?
2. If Pages: create private `gcicc/technicals` (ADR 0001) and public `gcicc/telemetry`, set
   secrets `ISCORE_TOKEN`, `SEC_CONTACT`, `PORTFOLIO_WEIGHTS`, enable Pages from `/docs` on
   `main`, run `workflow_dispatch`, add to the published-pages ledger.

## Blockers

- **A1 unverified:** the largest account's proxy fund still has to be checked against its statement
  returns (see `notes.local.md`). D7 isn't done until this is checked.
- Every card reads HOLD today: composites span −2.8 to +1.4 against the moderate profile's ±4.
  That's correct rule output. Whether the teaching page should show the moderate profile is
  Greg's call.
