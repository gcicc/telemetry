# 0002 — The runner reaches `technicals` with a read-only deploy key

Date: 2026-12-04 · Status: accepted (Greg) · Supersedes the access mechanism in 0001

## Context

0001 kept `iscore` in the private repo `gcicc/technicals` (unchanged) and reached it with a
fine-grained PAT in `ISCORE_TOKEN`. The secret was never set, so every scheduled refresh from
2026-11-28 to 2026-12-04 failed at dependency install. Once a token was set, it authenticated as
`gcicc` but returned 404/403 on `technicals`: the token's repository selection could not be made
to include the repo after several attempts. A PAT also expires, which would repeat the outage.

## Options

- (a) Keep the PAT and keep debugging its repository selection. Expiry remains.
- **(b) Read-only deploy key** — an ed25519 key registered on `gcicc/technicals` as read-only,
  private half in the `telemetry` secret `ISCORE_DEPLOY_KEY`; install over SSH.

## Decision

(b). Scope is one repo and read-only by construction, it does not expire, and it is managed
entirely from `gh` (`gh repo deploy-key list -R gcicc/technicals`). GitHub's ed25519 host key is
pinned in the workflow rather than fetched at run time.

## Consequences

- To rotate: generate a new key, `gh repo deploy-key add` it read-only, `gh secret set
  ISCORE_DEPLOY_KEY`, then delete the old deploy key. No local copy of the private key is kept.
- If GitHub ever rotates its ed25519 host key, the install step fails on host verification;
  update the pinned line from GitHub's published SSH key fingerprints.
- `ISCORE_TOKEN` is no longer used.
