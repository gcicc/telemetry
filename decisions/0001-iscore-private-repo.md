# 0001 — The scoring engine reaches the runner from a private repo

Date: 2026-11-10 · Status: accepted (Greg)

## Context

TELEMETRY's scheduled GitHub Action must score every ticker with `iscore`
(`02-Areas/finance/technicals`), which has no git remote. `iscore/config.py` hardcodes Greg's
per-account target allocations and `scoring.py` imports it, so publishing `iscore` publicly
would publish the distribution this site exists to keep private. `iscore` is also a live
dependency of `02-Maintain/portfolio-dashboard`.

## Options

- **(a) Private repo + read-only token** — one repo, one secret, zero code changes, one
  implementation.
- (b) Scrub targets out of `config.py`, then public — refactors a live dependency; a mistake
  leaks allocations.
- (c) Vendor a copy — no setup, but the indicator code forks and the two sites drift.

## Decision

(a). `technicals` is pushed to a private GitHub repo; the workflow installs it with
`pip install git+https://x-access-token:${ISCORE_TOKEN}@github.com/gcicc/technicals.git`
using a fine-grained, read-only, single-repo token.

## Consequences

- The runner needs `ISCORE_TOKEN`; a revoked or expired token fails the refresh loudly, and the
  page keeps its last good data (D10).
- `iscore` changes made locally reach the site only after they are pushed to that repo.
- Nothing from `iscore.config` may be rendered on the page.
