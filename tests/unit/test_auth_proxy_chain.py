"""Admin access through the reverse-proxy chain, using the real auth dependency."""

from __future__ import annotations

import ipaddress
from dataclasses import replace

import httpx
import pytest

from donna.api.auth import admin_router

_DOCKER_NET = [ipaddress.ip_network("172.18.0.0/16")]
_CADDY = "172.18.0.5"
_UI_NGINX = "172.18.0.6"
_GATEWAY = "172.18.0.1"


@pytest.fixture
def proxied_app(auth_test_app):
    app, _conn, _gmail, _immich = auth_test_app
    cfg = replace(
        app.state.auth_config, trusted_proxies=_DOCKER_NET, internal_cidrs=_DOCKER_NET
    )
    app.state.auth_config = cfg
    app.state.auth_context.auth_config = cfg
    router = admin_router()

    @router.get("/probe")
    async def probe() -> dict[str, bool]:
        return {"admin": True}

    app.include_router(router, prefix="/admin")
    return app


async def _probe(app, *, peer: str, headers: dict[str, str]) -> int:
    transport = httpx.ASGITransport(app=app, client=(peer, 40000))
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        return (await client.get("/admin/probe", headers=headers)).status_code


@pytest.mark.parametrize(
    "headers",
    [
        # Visitor -> Caddy -> UI nginx -> API: nginx appends Caddy's address.
        {"x-forwarded-for": f"203.0.113.9, {_CADDY}"},
        {"x-forwarded-for": f"203.0.113.9, {_CADDY}", "x-forwarded-host": "d.example"},
        # Visitor -> tunnel container -> Caddy: only internal hops are recorded.
        {"x-forwarded-for": _CADDY, "x-forwarded-host": "d.example"},
        # Visitor forges an internal address in front of their own.
        {"x-forwarded-for": f"{_CADDY}, 203.0.113.9, {_CADDY}"},
    ],
)
async def test_public_visitor_is_not_admin(proxied_app, headers):
    assert await _probe(proxied_app, peer=_UI_NGINX, headers=headers) in (401, 403)


async def test_operator_on_the_host_keeps_console_access(proxied_app):
    """localhost:8400 (or an SSH tunnel to it) arrives from the Docker gateway."""
    status = await _probe(
        proxied_app, peer=_UI_NGINX, headers={"x-forwarded-for": _GATEWAY}
    )
    assert status == 200


async def test_direct_internal_call_still_allowed(proxied_app):
    assert await _probe(proxied_app, peer=_UI_NGINX, headers={}) == 200
