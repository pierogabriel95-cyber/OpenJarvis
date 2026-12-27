"""The Android phone server must work with OpenJarvis's own MCP client."""

from __future__ import annotations

import importlib.util
import json
import threading
from pathlib import Path

import httpx
import pytest

from openjarvis.mcp.client import MCPClient
from openjarvis.mcp.transport import StreamableHTTPTransport
from openjarvis.tools.mcp_adapter import MCPToolProvider

SCRIPT = Path(__file__).resolve().parents[2] / "deploy/android/phone_server.py"
TOKEN = "t" * 32

spec = importlib.util.spec_from_file_location("phone_server", SCRIPT)
phone_server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(phone_server)


@pytest.fixture
def commands(monkeypatch, tmp_path):
    """Replace Termux:API with a recorder; the fake camera writes a file."""
    calls = []

    def fake_run(command, *, stdin="", timeout=30):
        calls.append((command, stdin))
        if command[0] == "termux-camera-photo":
            Path(command[-1]).write_bytes(b"jpeg")
        if command[0] == "termux-battery-status":
            return json.dumps({"percentage": 71})
        return ""

    monkeypatch.setattr(phone_server, "run", fake_run)
    monkeypatch.setenv("JARVIS_PHONE_PHOTOS", str(tmp_path / "fotos"))
    return calls


@pytest.fixture
def start():
    servers = []

    def _start(allow=phone_server.DEFAULT_ALLOW):
        server = phone_server.PhoneServer(("127.0.0.1", 0), TOKEN, allow)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}/mcp"

    yield _start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture
def tools(start, commands):
    with MCPClient(StreamableHTTPTransport(url=start(), token=TOKEN)) as client:
        client.initialize()
        yield {t.spec.name: t for t in MCPToolProvider(client).discover()}


def test_openjarvis_discovers_and_calls_tools(tools):
    assert set(tools) == set(phone_server.TOOLS)
    result = tools["phone_battery"].execute()
    assert result.success
    assert json.loads(result.content) == {"percentage": 71}


def test_spoken_text_is_never_an_option(tools, commands):
    assert tools["phone_speak"].execute(text="-e malo").success
    command, stdin = commands[-1]
    assert stdin == "-e malo"
    assert "-e malo" not in command


def test_photo_is_saved_and_its_path_returned(tools, commands, tmp_path):
    result = tools["phone_photo"].execute(camera="front")
    assert result.success
    (saved,) = (tmp_path / "fotos").iterdir()
    assert str(saved) in result.content
    assert commands[-1][0][:3] == ["termux-camera-photo", "-c", "1"]


def test_empty_photo_is_reported_and_removed(tools, monkeypatch, tmp_path):
    def empty(command, **kwargs):
        Path(command[-1]).touch()
        return ""

    monkeypatch.setattr(phone_server, "run", empty)
    result = tools["phone_photo"].execute()
    assert not result.success
    assert list((tmp_path / "fotos").iterdir()) == []


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("phone_speak", {}),
        ("phone_speak", {"text": "a" * 501}),
        ("phone_torch", {"state": "blink"}),
        ("phone_torch", {}),
        ("phone_location", {"provider": ["gps"]}),
    ],
)
def test_bad_arguments_never_reach_the_phone(tools, commands, tool, args):
    assert not tools[tool].execute(**args).success
    assert commands == []


@pytest.mark.parametrize("header", [None, "Bearer wrong", f"Basic {TOKEN}"])
def test_requests_without_the_token_are_rejected(start, commands, header):
    headers = {"Authorization": header} if header else {}
    call = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "phone_photo"},
    }
    response = httpx.post(start(), json=call, headers=headers)
    assert response.status_code == 401
    assert commands == []


def test_clients_outside_the_allowed_networks_are_dropped(start):
    with pytest.raises(httpx.TransportError):
        httpx.post(
            start(allow="100.64.0.0/10"),
            json={},
            headers={"Authorization": f"Bearer {TOKEN}"},
        )


def test_short_token_is_refused():
    with pytest.raises(ValueError, match="at least 32"):
        phone_server.PhoneServer(("127.0.0.1", 0), "short", "127.0.0.0/8")


def test_missing_termux_api_is_explained():
    with pytest.raises(phone_server.ToolError, match="termux-api"):
        phone_server.run(["termux-command-that-does-not-exist"])
