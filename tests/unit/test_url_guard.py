"""The URL guard must block internal targets, including via redirects."""

from __future__ import annotations

import httpx
import pytest

from donna.skills.tools import _url_guard as guard
from donna.skills.tools.web_fetch import WebFetchError, web_fetch


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1", "10.0.0.5", "172.20.0.4", "192.168.1.1", "169.254.169.254",
        "100.64.0.1", "0.0.0.0", "224.0.0.1", "::1", "fe80::1%eth0", "fd00::1",
        "::ffff:172.20.0.4", "2002:ac14:0004::1", "64:ff9b::ac14:4",
    ],
)
def test_internal_addresses_are_not_public(address):
    assert guard.is_public_address(address) is False


@pytest.mark.parametrize("address", ["93.184.216.34", "2606:4700::1111"])
def test_internet_addresses_are_public(address):
    assert guard.is_public_address(address) is True


@pytest.fixture
def fake_net(monkeypatch):
    """Map names to addresses and record the requests that would be sent."""
    names = {"public.example": ["93.184.216.34"], "donna-api": ["172.20.0.4"],
             "mixed.example": ["93.184.216.34", "10.0.0.1"]}
    sent: list[httpx.Request] = []

    async def resolve(host: str, port: int) -> list[str]:
        return names.get(host, [host])

    async def send(self, request: httpx.Request) -> httpx.Response:
        sent.append(request)
        if request.url.path == "/redirect":
            return httpx.Response(302, headers={"location": "http://donna-api:8200/admin/x"})
        return httpx.Response(200, text="ok")

    monkeypatch.setattr(guard, "_resolve", resolve)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", send)
    return sent


async def test_public_url_connects_to_the_checked_address(fake_net):
    result = await web_fetch(url="https://public.example/page")
    assert result["body"] == "ok"
    (request,) = fake_net
    assert request.url.host == "93.184.216.34"
    assert request.headers["host"] == "public.example"
    assert request.extensions["sni_hostname"] == "public.example"


@pytest.mark.parametrize(
    "url", ["http://donna-api:8200/admin/x", "http://127.0.0.1/", "http://mixed.example/"]
)
async def test_internal_url_is_never_requested(fake_net, url):
    with pytest.raises(WebFetchError, match="non-public"):
        await web_fetch(url=url)
    assert fake_net == []


async def test_redirect_to_internal_url_is_blocked(fake_net):
    with pytest.raises(WebFetchError, match="non-public"):
        await web_fetch(url="https://public.example/redirect")
    assert len(fake_net) == 1
