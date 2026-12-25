"""Rate limits on the public /auth routes."""

from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient

from donna.api.auth.config import RateLimit
from donna.api.auth.rate_limit import SlidingWindowLimiter, client_key
from donna.api.routes import auth_flow


def test_window_slides_and_clients_are_independent():
    now = [0.0]
    limiter = SlidingWindowLimiter(clock=lambda: now[0])
    limit = RateLimit(max=2, window_seconds=60)
    assert [limiter.allow("r", "a", limit) for _ in range(3)] == [True, True, False]
    assert limiter.allow("r", "b", limit)
    assert limiter.allow("other", "a", limit)
    now[0] = 60.0
    assert limiter.allow("r", "a", limit)


async def test_auth_routes_return_429_over_the_limit(auth_test_app):
    app, _conn, gmail, _immich = auth_test_app
    one = RateLimit(max=1, window_seconds=60)
    app.state.auth_config = replace(
        app.state.auth_config,
        ip_gate=replace(
            app.state.auth_config.ip_gate,
            rate_limit_request_access=one,
            rate_limit_verify=one,
        ),
    )
    app.include_router(auth_flow.router, prefix="/auth")
    client = TestClient(app)

    body = {"email": "nick@example.com"}
    assert client.post("/auth/request-access", json=body).status_code == 202
    blocked = client.post("/auth/request-access", json=body)
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "60"
    assert gmail.send_draft.call_count == 1

    assert client.post("/auth/verify", json={"token": "x"}).status_code == 400
    assert client.get("/auth/verify", params={"token": "x"}).status_code == 429


def test_ipv6_clients_are_counted_per_network():
    assert client_key("2001:db8:1:2::1") == client_key("2001:db8:1:2:ffff::9")
    assert client_key("2001:db8:1:2::1") != client_key("2001:db8:1:3::1")
    assert client_key("::ffff:203.0.113.9") == client_key("203.0.113.9")


async def test_one_mailbox_is_limited_across_addresses(auth_test_app):
    app, _conn, gmail, _immich = auth_test_app
    cfg = app.state.auth_config
    app.state.auth_config = replace(
        cfg,
        ip_gate=replace(
            cfg.ip_gate, rate_limit_request_access=RateLimit(max=1, window_seconds=60)
        ),
    )
    app.include_router(auth_flow.router, prefix="/auth")
    statuses = [
        TestClient(app, client=(ip, 1))
        .post("/auth/request-access", json={"email": email})
        .status_code
        for ip, email in (("203.0.113.1", "nick@example.com"), ("203.0.113.2", " Nick@example.com"))
    ]
    assert statuses == [202, 429]
    assert gmail.send_draft.call_count == 1


async def test_shared_proxy_address_is_never_trusted(auth_test_app):
    app, conn, gmail, _immich = auth_test_app
    app.include_router(auth_flow.router, prefix="/auth")
    client = TestClient(app, client=("127.0.0.1", 1), headers={"x-forwarded-host": "d.example"})
    body = {"email": "nick@example.com"}
    assert client.post("/auth/request-access", json=body).status_code == 403
    assert client.post("/auth/verify", json={"token": "x"}).status_code == 403
    assert not gmail.send_draft.called
    cursor = await conn.execute("SELECT COUNT(*) FROM trusted_ips")
    assert (await cursor.fetchone())[0] == 0
