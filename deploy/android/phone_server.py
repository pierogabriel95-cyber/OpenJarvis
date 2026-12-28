"""Expose an Android phone's hardware to OpenJarvis as MCP tools.

Runs on the phone inside Termux and speaks MCP over Streamable HTTP, so
OpenJarvis reaches it through ``[tools.mcp]`` with no changes to the core.
Standard library only: the phone needs just ``python`` and ``termux-api``.

Environment variables:

- ``JARVIS_PHONE_TOKEN`` (required): bearer token, at least 32 characters.
- ``JARVIS_PHONE_PORT``: listening port, 8765 by default.
- ``JARVIS_PHONE_HOST``: listening address, all interfaces by default.
- ``JARVIS_PHONE_ALLOW``: comma-separated client networks. Defaults to
  loopback and the Tailscale range, so the local Wi-Fi cannot connect.
- ``JARVIS_PHONE_PHOTOS``: folder where photos are saved.
"""

from __future__ import annotations

import hmac
import ipaddress
import json
import os
import subprocess
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

PROTOCOL_VERSION = "2025-03-26"
MIN_TOKEN_LENGTH = 32
MAX_BODY_BYTES = 64 * 1024
MAX_TEXT_LENGTH = 500
DEFAULT_ALLOW = "127.0.0.0/8,100.64.0.0/10"
DEFAULT_PHOTOS = "~/storage/shared/Jarvis/fotos"

# Termux:API talks to a single Android app; overlapping calls are unreliable.
_command_lock = threading.Lock()


class ToolError(Exception):
    """A tool failed in a way the agent should be told about."""


def run(command: list[str], *, stdin: str = "", timeout: float = 30) -> str:
    """Run a Termux:API command and return its standard output."""
    try:
        with _command_lock:
            done = subprocess.run(
                command,
                input=stdin,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
    except FileNotFoundError as exc:
        raise ToolError(
            f"{command[0]} is missing: run 'pkg install termux-api'."
        ) from (exc)
    except subprocess.TimeoutExpired as exc:
        raise ToolError(
            f"{command[0]} did not answer in {timeout:.0f} s. Check that the "
            "Termux:API app is installed and has the Android permission it needs."
        ) from exc
    if done.returncode != 0:
        detail = (done.stderr or done.stdout).strip()
        raise ToolError(f"{command[0]} failed: {detail or done.returncode}")
    return done.stdout.strip()


def _text(args: dict[str, Any], name: str) -> str:
    value = args.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ToolError(f"'{name}' must be a non-empty string.")
    if len(value) > MAX_TEXT_LENGTH:
        raise ToolError(f"'{name}' is limited to {MAX_TEXT_LENGTH} characters.")
    return value


def _choice(args: dict[str, Any], name: str, choices: list[str], default: str) -> str:
    value = args.get(name, default)
    if value not in choices:
        raise ToolError(f"'{name}' must be one of: {', '.join(choices)}.")
    return value


def battery(args: dict[str, Any]) -> str:
    return run(["termux-battery-status"])


def location(args: dict[str, Any]) -> str:
    provider = _choice(args, "provider", ["network", "gps"], "network")
    return run(["termux-location", "-p", provider, "-r", "once"], timeout=60)


def speak(args: dict[str, Any]) -> str:
    # Text goes through stdin so that it can never be read as an option.
    run(
        ["termux-tts-speak", "-l", "es", "-s", "MUSIC"],
        stdin=_text(args, "text"),
        timeout=90,
    )
    return "Spoken."


def notify(args: dict[str, Any]) -> str:
    title = _text(args, "title")
    run(["termux-notification", "--title", title], stdin=_text(args, "text"))
    return "Notification shown."


def torch(args: dict[str, Any]) -> str:
    state = _choice(args, "state", ["on", "off"], "")
    run(["termux-torch", state])
    return f"Torch {state}."


def photo(args: dict[str, Any]) -> str:
    camera = _choice(args, "camera", ["back", "front"], "back")
    folder = Path(os.environ.get("JARVIS_PHONE_PHOTOS") or DEFAULT_PHOTOS)
    folder = folder.expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{datetime.now():%Y%m%d-%H%M%S-%f}-{camera}.jpg"
    camera_id = {"back": "0", "front": "1"}[camera]
    run(["termux-camera-photo", "-c", camera_id, str(target)])
    # Termux:API can exit cleanly and still leave an empty file behind.
    if not target.is_file() or target.stat().st_size == 0:
        target.unlink(missing_ok=True)
        raise ToolError("The camera saved no picture. Check the camera permission.")
    return f"Photo saved on the phone: {target}"


def _tool(
    name: str,
    description: str,
    handler: Callable[[dict[str, Any]], str],
    properties: dict[str, Any] | None = None,
    required: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "handler": handler,
        "spec": {
            "name": name,
            "description": description,
            "inputSchema": {
                "type": "object",
                "properties": properties or {},
                "required": required or [],
            },
        },
    }


_TEXT = {"type": "string", "maxLength": MAX_TEXT_LENGTH}

TOOLS = {
    tool["spec"]["name"]: tool
    for tool in [
        _tool(
            "phone_battery",
            "Battery level, temperature and charging state of the home phone.",
            battery,
        ),
        _tool(
            "phone_location",
            "Current location of the home phone. 'network' is fast; 'gps' is precise.",
            location,
            {"provider": {"type": "string", "enum": ["network", "gps"]}},
        ),
        _tool(
            "phone_speak",
            "Say a short text in Spanish through the home phone's speaker.",
            speak,
            {"text": _TEXT},
            ["text"],
        ),
        _tool(
            "phone_notify",
            "Show a notification on the home phone.",
            notify,
            {"title": _TEXT, "text": _TEXT},
            ["title", "text"],
        ),
        _tool(
            "phone_torch",
            "Turn the home phone's torch on or off.",
            torch,
            {"state": {"type": "string", "enum": ["on", "off"]}},
            ["state"],
        ),
        _tool(
            "phone_photo",
            "Take a photo with the home phone. Returns the file's path, not the image.",
            photo,
            {"camera": {"type": "string", "enum": ["back", "front"]}},
        ),
    ]
}


def handle(request: dict[str, Any]) -> dict[str, Any] | None:
    """Answer one JSON-RPC message; ``None`` means it was a notification."""
    if "id" not in request:
        return None
    reply: dict[str, Any] = {"jsonrpc": "2.0", "id": request["id"]}
    method = request.get("method")
    if method == "initialize":
        reply["result"] = {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "jarvis-phone", "version": "1.0.0"},
        }
    elif method == "ping":
        reply["result"] = {}
    elif method == "tools/list":
        reply["result"] = {"tools": [tool["spec"] for tool in TOOLS.values()]}
    elif method == "tools/call":
        params = request.get("params")
        params = params if isinstance(params, dict) else {}
        name = params.get("name")
        tool = TOOLS.get(name) if isinstance(name, str) else None
        args = params.get("arguments") or {}
        if tool is None or not isinstance(args, dict):
            reply["error"] = {"code": -32602, "message": "Unknown tool or arguments"}
            return reply
        try:
            text, failed = tool["handler"](args), False
        except (ToolError, OSError) as exc:
            text, failed = str(exc), True
        reply["result"] = {
            "content": [{"type": "text", "text": text}],
            "isError": failed,
        }
    else:
        reply["error"] = {"code": -32601, "message": "Method not found"}
    return reply


class PhoneServer(ThreadingHTTPServer):
    """HTTP server that knows its token and the networks it accepts."""

    daemon_threads = True

    def __init__(self, address: tuple[str, int], token: str, allow: str) -> None:
        if len(token) < MIN_TOKEN_LENGTH:
            raise ValueError(
                f"JARVIS_PHONE_TOKEN needs at least {MIN_TOKEN_LENGTH} characters."
            )
        self.token = token
        self.networks = [ipaddress.ip_network(n.strip()) for n in allow.split(",")]
        super().__init__(address, Handler)

    def verify_request(self, request: Any, client_address: Any) -> bool:
        client = ipaddress.ip_address(client_address[0])
        return any(client in network for network in self.networks)


class Handler(BaseHTTPRequestHandler):
    """Single ``POST /mcp`` endpoint behind a bearer token."""

    server: PhoneServer
    timeout = 30

    def _reply(self, status: int, payload: Any = None) -> None:
        body = b"" if payload is None else json.dumps(payload).encode()
        self.send_response(status)
        if body:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802 - name required by http.server
        expected = f"Bearer {self.server.token}".encode()
        given = self.headers.get("Authorization", "").encode()
        if not hmac.compare_digest(given, expected):
            return self._reply(401)
        if self.path != "/mcp":
            return self._reply(404)
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._reply(411)
        if not 0 <= length <= MAX_BODY_BYTES:
            return self._reply(413)
        try:
            request = json.loads(self.rfile.read(length))
        except ValueError:
            return self._reply(400)
        if not isinstance(request, dict):
            return self._reply(400)
        response = handle(request)
        if response is None:
            return self._reply(202)
        return self._reply(200, response)


def main() -> int:
    host = os.environ.get("JARVIS_PHONE_HOST", "0.0.0.0")
    port = int(os.environ.get("JARVIS_PHONE_PORT", "8765"))
    allow = os.environ.get("JARVIS_PHONE_ALLOW", DEFAULT_ALLOW)
    token = os.environ.get("JARVIS_PHONE_TOKEN", "")
    try:
        server = PhoneServer((host, port), token, allow)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(f"Jarvis phone server listening on {host}:{port}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
