"""Client IP resolution from X-Forwarded-For, respecting trusted proxies only.

NEVER read request.client.host or X-Forwarded-For directly outside this
module — always call client_ip(request, trusted_proxies=...).

Proxy contract: every proxy APPENDS the address it saw to X-Forwarded-For
(Caddy and nginx's `$proxy_add_x_forwarded_for` both do). When the direct
peer is a trusted proxy we walk the header right to left, step over entries
that are themselves trusted proxies, and return the first one that is not.
With chained proxies (Caddy -> UI nginx -> API) the rightmost entry is the
previous proxy, not the client, so it must never be returned on its own.
"""

from __future__ import annotations

import ipaddress
from typing import Any

_EDGE_HEADERS = ("x-forwarded-host", "cf-connecting-ip")


def client_ip(
    request: Any,
    *,
    trusted_proxies: list[ipaddress.IPv4Network | ipaddress.IPv6Network],
) -> str:
    """Resolve the real client IP given the request.

    If request.client.host is in trusted_proxies, return the rightmost
    X-Forwarded-For entry that is not a trusted proxy. If every entry is a
    trusted proxy, return the furthest hop. Otherwise, return
    request.client.host unchanged.
    """
    raw_host: str = request.client.host if request.client else ""
    try:
        host = ipaddress.ip_address(raw_host)
    except ValueError:
        return raw_host

    if not any(host in cidr for cidr in trusted_proxies):
        return raw_host

    xff: str = request.headers.get("x-forwarded-for", "")
    if not xff:
        return raw_host

    parts: list[str] = [p.strip() for p in xff.split(",") if p.strip()]
    furthest_hop = raw_host
    for candidate in reversed(parts):
        try:
            addr = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if not any(addr in cidr for cidr in trusted_proxies):
            return candidate
        furthest_hop = candidate
    return furthest_hop


def came_through_edge(request: Any) -> bool:
    """Return True if the request passed through the public reverse proxy.

    Caddy sets X-Forwarded-Host and Cloudflare sets CF-Connecting-IP. Such a
    request must never be treated as internal, whatever its resolved address:
    a proxy in front of Caddy can hide the real client address entirely.
    """
    return any(request.headers.get(name) for name in _EDGE_HEADERS)


def is_shared_proxy_address(
    request: Any,
    ip: str,
    *,
    trusted_proxies: list[ipaddress.IPv4Network | ipaddress.IPv6Network],
) -> bool:
    """Return True if ``ip`` is a proxy standing in for a public visitor.

    Every visitor behind that proxy shares the address, so it must never be
    trusted or used to identify one of them.
    """
    if not came_through_edge(request):
        return False
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr in cidr for cidr in trusted_proxies)
