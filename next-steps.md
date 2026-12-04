---
name: telemetry
type: maintain
tier: 02-Maintain
category: signals
updated: 2026-12-04
url: https://gcicc.github.io/telemetry/
audience: non-family
stage: live
note: moved from 01-Active-Projects 2026-11-12
---
# TELEMETRY — next steps

## Where this stands

Live since 2026-12-04 at https://gcicc.github.io/telemetry/ (public repo, Pages branch build
from `/docs` on `main`). It is marked `live: true` in the TELEMETRx suite, and family-nav was
rebuilt so it appears under "Greg's other sites". The refresh workflow runs every 15 minutes in
market hours and every 4 hours otherwise. It installs `iscore` from private `gcicc/technicals`
with a read-only deploy key (ADR 0002, superseding the token in ADR 0001). The first green run
was 2026-12-04, after two fixes: the missing secret, and a pandas 3.1 change in `fetch_bars`.
The page loads with no console errors and shows 93 tickers. SPEC Q1 was confirmed as a public
page (Greg, 2026-12-04).

## Next task

1. Set the optional secrets: `PORTFOLIO_WEIGHTS` (`python scripts/write_weights_secret.py --set`)
   and `SEC_CONTACT`. Until they are set, the diversifier compares against the S&P 500 and
   insiders read "n/a".
2. Consider pinning yfinance/pandas in `refresh.yml`. The runner installs the latest
   versions, which is what broke `fetch_bars` on 2026-12-04.
3. Delete the unused fine-grained PAT (formerly `ISCORE_TOKEN`) and the `ISCORE_TOKEN` secret.

## Blockers

- **A1 unverified:** the largest account's proxy fund still has to be checked against its statement
  returns (see `notes.local.md`). D7 isn't done until this is checked.
- Every card reads HOLD today: composites span −2.8 to +1.4 against the moderate profile's ±4.
  That's correct rule output. Whether the teaching page should show the moderate profile is
  Greg's call.
