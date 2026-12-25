"""In-memory sliding-window rate limits for the public /auth routes.

The API runs as a single worker, so process-local state is sufficient.
Limits come from ``config/auth.yaml::ip_gate.rate_limit_per_ip``.
"""

from __future__ import annotations

import ipaddress
import time
from collections import deque
from collections.abc import Callable

from donna.api.auth.config import RateLimit

_MAX_TRACKED_KEYS = 10_000


def client_key(ip: str) -> str:
    """Return the identity to count ``ip`` under.

    One IPv6 customer controls at least a /64, so those share a key.
    """
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None:
            return str(addr.ipv4_mapped)
        return str(ipaddress.ip_network((int(addr), 64), strict=False))
    return str(addr)


class SlidingWindowLimiter:
    """Counts hits per (route, client key) inside a moving time window."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._hits: dict[tuple[str, str], deque[float]] = {}

    def allow(self, route: str, client: str, limit: RateLimit) -> bool:
        """Record a hit and return False if it exceeds ``limit``."""
        now = self._clock()
        key = (route, client)
        hits = self._hits.pop(key, None) or deque()
        while hits and now - hits[0] >= limit.window_seconds:
            hits.popleft()
        allowed = len(hits) < limit.max
        if allowed:
            hits.append(now)
        # Re-inserting keeps the dict ordered by last use, so the entry
        # dropped at capacity is always the least recently seen client.
        self._hits[key] = hits
        if len(self._hits) > _MAX_TRACKED_KEYS:
            del self._hits[next(iter(self._hits))]
        return allowed
