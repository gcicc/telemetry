"""Per-source JSON cache with age gating — adapted from ``02-Maintain/hangar/hangar/cache.py``.

Prices are refetched on every run (one batched request), so only the slow sources live
here. Two properties carried over from HANGAR:

1. **A failed fetch never blanks a panel.** On failure the previous good payload is served
   and the failure recorded, so the page shows stale data with a marker, not an empty panel.
2. **Staleness is visible.** Every envelope carries ``fetched_at``; the page shows its age.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

MAX_AGE: dict[str, timedelta] = {
    # Analyst actions, Form 4s, short interest (bi-monthly) and option volume do not move
    # minute to minute, and the Form 4 pass makes a few hundred SEC requests. Once a day.
    "sentiment": timedelta(hours=20),
}

# After a failed refresh, wait this long before trying again; serve the old payload meanwhile.
# Without it a rate-limited source is re-hit on every 15-minute run, which prolongs the limit.
RETRY_AFTER = timedelta(hours=2)


def _path(name: str) -> Path:
    return DATA_DIR / f"{name}.json"


def _now() -> datetime:
    return datetime.now(UTC)


def load(name: str) -> dict | None:
    path = _path(name)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        print(f"  [WARN] cache unreadable for {name}: {exc}")
        return None


def save(name: str, data: Any) -> dict:
    path = _path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    envelope = {"fetched_at": _now().isoformat(), "data": data}
    path.write_text(json.dumps(envelope, indent=1, sort_keys=True, default=str), encoding="utf-8")
    return envelope


def age(name: str) -> timedelta | None:
    envelope = load(name)
    if not envelope or not envelope.get("fetched_at"):
        return None
    try:
        return _now() - datetime.fromisoformat(envelope["fetched_at"])
    except ValueError:
        return None


def refresh(name: str, fetch_fn: Callable[[], Any], force: bool = False) -> tuple[Any, str | None]:
    """(data, fetched_at). Fetches only when the cached copy has expired; on failure,
    serves the previous payload."""
    a = age(name)
    if not force and a is not None and a < MAX_AGE[name]:
        print(f"  [SKIP] {name}: cached {int(a.total_seconds() // 60)}m ago, still fresh")
        envelope = load(name)
        return envelope["data"], envelope["fetched_at"]
    envelope = load(name)
    failed_at = (envelope or {}).get("failed_at")
    if not force and failed_at and _now() - datetime.fromisoformat(failed_at) < RETRY_AFTER:
        print(f"  [WAIT] {name}: last refresh failed at {failed_at}; backing off")
        return envelope["data"], envelope["fetched_at"]
    try:
        data = fetch_fn()
    except Exception as exc:  # noqa: BLE001 - any upstream failure must fall back
        print(f"  [FAIL] {name}: {type(exc).__name__}")
        if envelope:
            envelope["failed_at"] = _now().isoformat()
            _path(name).write_text(
                json.dumps(envelope, indent=1, sort_keys=True, default=str), encoding="utf-8"
            )
            return envelope["data"], envelope["fetched_at"]
        return None, None
    envelope = save(name, data)
    print(f"  [OK]   {name}: refreshed")
    return data, envelope["fetched_at"]
