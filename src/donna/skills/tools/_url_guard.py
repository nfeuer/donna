"""HTTP transport that only connects to public internet addresses.

Skills fetch URLs that can originate from a model or an inbound message, so
these requests must not reach the Docker network, the LAN or the host.
The browser sidecar applies the same policy in
``docker/browser-sidecar/egress_proxy.py``; keep the two in step.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket

import httpx


class BlockedURLError(httpx.RequestError):
    """Raised when a URL does not point at a public http(s) address."""


def is_public_address(address: str) -> bool:
    """Return True if ``address`` is a globally routable unicast address."""
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = ip.ipv4_mapped or ip.sixtofour
        if embedded is not None:
            ip = embedded
        elif ip in _NAT64:
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return ip.is_global and not ip.is_multicast


_NAT64 = ipaddress.ip_network("64:ff9b::/96")


async def _resolve(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(
        host, port, type=socket.SOCK_STREAM
    )
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


class PublicOnlyTransport(httpx.AsyncHTTPTransport):
    """Resolves each host once, checks it, then connects to that address.

    httpx calls the transport again for every redirect, so redirects are
    checked too. Connecting to the checked address, rather than the name,
    stops DNS from changing between the check and the connection.
    """

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Send ``request`` if, and only if, its host is public."""
        url = request.url
        if url.scheme not in ("http", "https") or not url.host:
            raise BlockedURLError("only http(s) URLs are allowed", request=request)
        port = url.port or (443 if url.scheme == "https" else 80)
        try:
            addresses = await _resolve(url.host, port)
        except OSError as exc:
            raise httpx.ConnectError(str(exc), request=request) from exc
        if not addresses or not all(is_public_address(a) for a in addresses):
            raise BlockedURLError("URL points to a non-public address", request=request)

        last_error: httpx.ConnectError | httpx.ConnectTimeout | None = None
        for address in addresses:
            pinned = httpx.Request(
                request.method,
                url.copy_with(host=address),
                headers=request.headers,
                stream=request.stream,
                extensions={**request.extensions, "sni_hostname": url.host},
            )
            try:
                return await super().handle_async_request(pinned)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                last_error = exc
        assert last_error is not None
        raise last_error
