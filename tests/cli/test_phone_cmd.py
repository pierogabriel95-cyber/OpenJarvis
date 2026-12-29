"""Pairing never publishes an open server nor takes over another app's address."""

from __future__ import annotations

import json

import httpx
import pytest
from click.testing import CliRunner

from openjarvis.cli import phone_cmd
from openjarvis.cli.phone_cmd import phone

KEY = "oj_sk_abcdefghijklmnop"


@pytest.fixture
def tailnet(monkeypatch):
    """A fake Tailscale and a fake server; the test changes what they answer."""
    state = {"proxy": None, "calls": [], "locked": True, "qr": []}
    monkeypatch.setenv("OPENJARVIS_API_KEY", KEY)

    def tailscale(*args, **_kwargs):
        state["calls"].append(args)
        if args == ("status", "--json"):
            return json.dumps(
                {"BackendState": "Running", "Self": {"DNSName": "casa.red.ts.net."}}
            )
        if args[:2] == ("serve", "status"):
            if state["proxy"] is None:
                return "{}"
            handlers = {"Handlers": {"/": {"Proxy": state["proxy"]}}}
            return json.dumps({"Web": {"casa.red.ts.net:443": handlers}})
        if args[1] == "--bg":
            state["proxy"] = f"http://127.0.0.1:{args[2]}"
        if args[-1] == "off":
            state["proxy"] = None
        return ""

    def get(url, headers=None, **_kwargs):
        ok = not state["locked"] or (headers or {}).get("Authorization")
        return httpx.Response(200 if ok else 401)

    monkeypatch.setattr(phone_cmd, "_tailscale", tailscale)
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(phone_cmd, "_qr", lambda text: state["qr"].append(text) or "QR")
    return state


def _run(*args):
    return CliRunner().invoke(phone, [*args, "--port", "8000"])


def test_pair(tailnet):
    result = _run("pair")
    assert result.exit_code == 0, result.output
    assert tailnet["qr"] == [f"https://casa.red.ts.net/#pair={KEY}"]
    assert KEY not in result.output
    assert tailnet["proxy"] == "http://127.0.0.1:8000"


def test_open_server_is_never_published(tailnet):
    tailnet["locked"] = False
    assert _run("pair").exit_code != 0
    assert tailnet["proxy"] is None


def test_no_key(tailnet, monkeypatch, tmp_path):
    monkeypatch.delenv("OPENJARVIS_API_KEY")
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    result = _run("pair")
    assert result.exit_code != 0 and "create-key" in result.output
    assert tailnet["proxy"] is None


def test_address_used_by_another_app(tailnet):
    tailnet["proxy"] = "http://127.0.0.1:9999"
    assert "already in use" in _run("pair").output
    assert "not published" in _run("unpair").output
    assert tailnet["proxy"] == "http://127.0.0.1:9999"


def test_unpair(tailnet):
    tailnet["proxy"] = "http://127.0.0.1:8000"
    assert _run("unpair").exit_code == 0
    assert tailnet["proxy"] is None


def test_approval_link_is_shown():
    text = phone_cmd._approval("visit https://login.tailscale.com/f/serve?node=n1 ok")
    assert text.endswith("https://login.tailscale.com/f/serve?node=n1")
