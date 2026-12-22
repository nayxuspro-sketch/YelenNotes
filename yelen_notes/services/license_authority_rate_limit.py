"""Small bounded in-process rate limiter for the public lease endpoint.

This is a defensive baseline for a single-process self-hosted authority, not a substitute for
network-level controls or a shared limiter when running multiple application processes.
"""

from __future__ import annotations

import threading
import time

_LOCK = threading.Lock()
_BUCKETS: dict[str, tuple[float, int]] = {}
_MAX_TRACKED_CLIENTS = 8192


def allow_authority_request(
    client_address: str | None,
    *,
    limit: int = 20,
    window_seconds: int = 900,
    now: float | None = None,
) -> tuple[bool, int]:
    """Return whether this source may call now, plus retry delay in seconds if limited."""
    source = str(client_address or "unknown")[:128]
    safe_limit = max(1, min(1000, int(limit)))
    safe_window = max(60, min(86400, int(window_seconds)))
    current = time.monotonic() if now is None else float(now)

    with _LOCK:
        bucket = _BUCKETS.get(source)
        if bucket is not None and current - bucket[0] < safe_window:
            started, count = bucket
            if count >= safe_limit:
                return False, max(1, int(started + safe_window - current + 0.999))
            _BUCKETS[source] = (started, count + 1)
            return True, 0

        # Bound memory when clients use many source addresses. Expired entries are disposable.
        if len(_BUCKETS) >= _MAX_TRACKED_CLIENTS:
            cutoff = current - safe_window
            expired = [key for key, (started, _count) in _BUCKETS.items() if started <= cutoff]
            for key in expired:
                _BUCKETS.pop(key, None)
            if len(_BUCKETS) >= _MAX_TRACKED_CLIENTS and source not in _BUCKETS:
                return False, 60

        _BUCKETS[source] = (current, 1)
        return True, 0


def reset_authority_rate_limit_state() -> None:
    """Clear in-memory buckets; intended for isolated tests and process shutdown hooks."""
    with _LOCK:
        _BUCKETS.clear()
