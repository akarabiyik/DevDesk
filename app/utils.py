from __future__ import annotations

from datetime import datetime, timezone


def utc_now_iso() -> str:
    """ISO 8601 UTC zaman damgası, örnek: 2026-03-14T09:30:00Z."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
