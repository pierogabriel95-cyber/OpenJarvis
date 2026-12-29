"""``jarvis phone``: reach this server from your phone, through Tailscale.

The idea of pairing with a QR code comes from Open Ultron
(https://github.com/codeWithNitish01/OpenUltron, Apache-2.0).
"""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
from typing import Any
from urllib.parse import quote

import click

_WINDOWS_PATH = r"C:\Program Files\Tailscale\tailscale.exe"
_APPROVE_URL = re.compile(r"https://login\.tailscale\.com/[\w./?=&%-]+")


def _tailscale(*args: str, timeout: float = 20) -> str:
    """Output of a Tailscale command."""
    program = shutil.which("tailscale") or _WINDOWS_PATH
    try:
        done = subprocess.run(
            [program, *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise click.ClickException(
            "Tailscale is not installed: https://tailscale.com/download"
        ) from exc
    except subprocess.TimeoutExpired as exc:
        # It waits for a click on its website: what it printed says where.
        said = (exc.stdout or b"") + (exc.stderr or b"")
        raise click.ClickException(_approval(said.decode("utf-8", "replace"))) from exc
    out = done.stdout.decode("utf-8", "replace")
    if done.returncode:
        raise click.ClickException(
            _approval(out + done.stderr.decode("utf-8", "replace"))
        )
    return out


def _approval(said: str) -> str:
    link = _APPROVE_URL.search(said)
    if link:
        return f"Allow it in Tailscale and run this again: {link[0]}"
    return f"Tailscale failed: {said.strip() or 'no answer'}"


def _served() -> str | None:
    """What this machine's Tailscale address shows now (None: nothing)."""
    status = json.loads(_tailscale("serve", "status", "--json") or "{}") or {}
    for host, web in (status.get("Web") or {}).items():
        if host.endswith(":443"):
            handler = (web.get("Handlers") or {}).get("/") or {}
            return handler.get("Proxy") or "something else"
    return "something else" if "443" in (status.get("TCP") or {}) else None


def _is_ours(target: str | None, port: int) -> bool:
    return bool(
        target and re.fullmatch(rf"http://(?:127\.0\.0\.1|localhost):{port}/?", target)
    )


def _require_locked_server(port: int, key: str) -> None:
    """The server must be up, refuse requests without the key and accept it."""
    import httpx

    url = f"http://127.0.0.1:{port}/v1/models"
    try:
        without = httpx.get(url, timeout=10).status_code
        with_key = httpx.get(
            url, headers={"Authorization": f"Bearer {key}"}, timeout=10
        ).status_code
    except httpx.HTTPError as exc:
        raise click.ClickException(f"No server on port {port}: {exc}") from exc
    if without != 401 or with_key == 401:
        raise click.ClickException(
            "The running server does not use the current key. Restart it and try again."
        )


def _qr(link: str) -> str:
    try:
        import segno
    except ImportError as exc:
        raise click.ClickException(
            "The QR code needs an extra package: uv sync --extra phone"
        ) from exc
    out = io.StringIO()
    segno.make(link, error="l").terminal(out, compact=True)
    return out.getvalue()


def _port(port: int | None) -> int:
    from openjarvis.core.config import load_config

    return port or load_config().server.port


@click.group("phone")
def phone() -> None:
    """Use Jarvis from your phone, over your private Tailscale network."""


@phone.command("pair")
@click.option("--port", type=int, default=None, help="Port of the local server.")
def pair(port: int | None) -> None:
    """Show a QR code that opens Jarvis on your phone, already signed in.

    The code holds the server's key: do not share a picture of it.
    """
    from openjarvis.cli._server_client import server_api_key

    port = _port(port)
    key = server_api_key()
    if not key:
        raise click.ClickException(
            "The server has no key yet. Run `jarvis auth create-key`, restart the "
            "server and try again."
        )
    _require_locked_server(port, key)
    status: dict[str, Any] = json.loads(_tailscale("status", "--json"))
    name = str((status.get("Self") or {}).get("DNSName", "")).rstrip(".")
    if status.get("BackendState") != "Running" or not name:
        raise click.ClickException("Tailscale is not connected. Sign in and try again.")
    target = _served()
    if target is not None and not _is_ours(target, port):
        raise click.ClickException(
            f"This machine's Tailscale address is already in use by {target}."
        )
    if target is None:
        _tailscale("serve", "--bg", str(port))
        if not _is_ours(_served(), port):
            raise click.ClickException("Tailscale did not publish the server.")
    # After '#', so the key never reaches a server log.
    pairing = f"#pair={quote(key, safe='')}"
    click.echo("1. Install Tailscale on the phone, with the same account.")
    click.echo("2. Scan this with the camera (it holds your key, keep it private):\n")
    try:
        click.echo(_qr(f"https://{name}/{pairing}"))
    except UnicodeEncodeError:
        click.echo("This console cannot draw the code. Use Windows Terminal.")
    click.echo(f"Address: https://{name}/")
    click.echo("To sign in on this computer: jarvis phone link")


@phone.command("link")
@click.option("--port", type=int, default=None, help="Port of the local server.")
def link(port: int | None) -> None:
    """Open Jarvis in this computer's browser, already signed in."""
    from openjarvis.cli._server_client import server_api_key

    key = server_api_key()
    pairing = f"#pair={quote(key, safe='')}" if key else ""
    click.launch(f"http://127.0.0.1:{_port(port)}/{pairing}")


@phone.command("unpair")
@click.option("--port", type=int, default=None, help="Port of the local server.")
def unpair(port: int | None) -> None:
    """Stop publishing the server on your Tailscale network."""
    if _is_ours(_served(), _port(port)):
        _tailscale("serve", "--https=443", "off")
        click.echo("Phones can no longer reach this server.")
    else:
        click.echo("The server was not published.")
    click.echo("To also void the key they hold: jarvis auth create-key, and restart.")
