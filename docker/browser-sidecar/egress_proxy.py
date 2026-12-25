"""Loopback forward proxy that keeps the browser on the public internet.

Chromium sends every request through this proxy, including redirects,
subresources and WebSockets, so a page cannot reach the Docker network, the
LAN or the host. The policy mirrors ``src/donna/skills/tools/_url_guard.py``
in the main package; keep the two in step.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

import structlog

log = structlog.get_logger()

_MAX_HEAD_BYTES = 64 * 1024
_CONNECT_TIMEOUT_S = 10
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_HOP_HEADERS = (b"proxy-connection:", b"proxy-authorization:", b"connection:")


class BlockedAddressError(Exception):
    """The destination is not a public internet address."""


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


async def _open_public(
    host: str, port: int
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """Resolve once, check every address, then connect to a checked address."""
    infos = await asyncio.get_running_loop().getaddrinfo(
        host, port, type=socket.SOCK_STREAM
    )
    addresses = list(dict.fromkeys(info[4][0] for info in infos))
    if not addresses or not all(is_public_address(a) for a in addresses):
        raise BlockedAddressError(host)
    last_error: Exception = OSError("no address")
    for address in addresses:
        try:
            return await asyncio.wait_for(
                asyncio.open_connection(address, port), _CONNECT_TIMEOUT_S
            )
        except (OSError, asyncio.TimeoutError) as exc:
            last_error = exc
    raise OSError(str(last_error))


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, OSError):
        pass
    finally:
        writer.close()


async def _handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    host = ""
    try:
        head = await reader.readuntil(b"\r\n\r\n")
        request_line, *header_lines = head[:-4].split(b"\r\n")
        method, target, version = request_line.decode("latin-1").split(" ", 2)

        if method == "CONNECT":
            parts = urlsplit(f"//{target}")
            host, port = parts.hostname or "", parts.port or 443
        else:
            parts = urlsplit(target)
            if parts.scheme != "http":
                raise ValueError("unsupported scheme")
            host, port = parts.hostname or "", parts.port or 80

        up_reader, up_writer = await _open_public(host, port)
        if method == "CONNECT":
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await writer.drain()
        else:
            path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
            kept = [h for h in header_lines if not h.lower().startswith(_HOP_HEADERS)]
            lines = [f"{method} {path} {version}".encode("latin-1"), *kept]
            up_writer.write(b"\r\n".join(lines) + b"\r\nConnection: close\r\n\r\n")
            await up_writer.drain()
        await asyncio.gather(_pipe(reader, up_writer), _pipe(up_reader, writer))
    except BlockedAddressError:
        log.warning("browser_egress_blocked", host=host)
        writer.write(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
    except (ValueError, asyncio.LimitOverrunError):
        writer.write(b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n")
    except asyncio.IncompleteReadError:
        pass
    except OSError as exc:
        log.info("browser_egress_failed", host=host, error=str(exc))
        writer.write(b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n")
    finally:
        writer.close()


async def start_egress_proxy() -> tuple[asyncio.Server, str]:
    """Start the proxy on a free loopback port and return (server, URL)."""
    server = await asyncio.start_server(
        _handle, "127.0.0.1", 0, limit=_MAX_HEAD_BYTES
    )
    port = server.sockets[0].getsockname()[1]
    return server, f"http://127.0.0.1:{port}"
