"""Regression tests for smaller hardening measures."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from unittest.mock import MagicMock

import jinja2
import pytest
import yaml

from donna.integrations.token_store import write_token
from donna.integrations.twilio_sms import TwilioSMS
from donna.skills._render import _JINJA

_DOCKER_DIR = Path(__file__).resolve().parents[2] / "docker"


def test_skill_templates_cannot_reach_python_internals():
    template = _JINJA.from_string("{{ x.__class__.__mro__ }}")
    with pytest.raises(jinja2.exceptions.SecurityError):
        template.render(x="a")


@pytest.mark.parametrize("token,signature", [("", "sig"), ("tok", "")])
def test_sms_signature_fails_closed(monkeypatch, token, signature):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", token)
    sms = TwilioSMS(MagicMock())
    assert sms.verify_signature("https://d.example/sms", {}, signature) is False


def test_token_is_replaced(tmp_path):
    path = tmp_path / "token.json"
    path.write_text("a much longer previous token")
    write_token(path, "new")
    assert path.read_text() == "new"


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_token_is_owner_only_even_if_it_already_existed(tmp_path):
    path = tmp_path / "token.json"
    path.write_text("old")
    path.chmod(0o644)
    write_token(path, "new")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize(
    "compose,service",
    [
        ("donna-ui.yml", "donna-ui"),
        ("donna-app.yml", "donna-api"),
        ("donna-app.yml", "donna-browser"),
        ("donna-monitoring.yml", "donna-loki"),
        ("donna-ollama.yml", "donna-ollama"),
    ],
)
def test_services_without_their_own_login_stay_on_loopback(compose, service):
    services = yaml.safe_load((_DOCKER_DIR / compose).read_text(encoding="utf-8"))["services"]
    for port in services[service]["ports"]:
        assert port.startswith("127.0.0.1:")
