"""``jarvis pilot``: let the assistant use the mouse and keyboard."""

from __future__ import annotations

from typing import Any

import click


def run_pilot(request: str, config: Any, client: Any, *, report: Any = None) -> str:
    """Carry out *request* on this desktop. ``RuntimeError`` if it cannot start."""
    if not config.pilot.enabled:
        raise RuntimeError(
            "Pilot está apagado. Actívalo con enabled = true en [pilot] de config.toml"
        )
    from openjarvis.pilot.session import PilotSession
    from openjarvis.pilot.windows import WindowsDesktop

    desktop = WindowsDesktop()
    try:
        return PilotSession(
            lambda messages, tools: client.chat(messages, tools=tools, temperature=0.1),
            desktop,
            desktop.ask,
            max_rounds=config.pilot.max_rounds,
            blocked_windows=config.pilot.blocked_windows,
            report=report,
        ).run(request)
    finally:
        desktop.close()


@click.command("pilot")
@click.argument("request", nargs=-1, required=True)
@click.option("--url", default="", help="Server address (default: this machine).")
@click.option("--model", default="", help="Model that decides each step.")
def pilot(request: tuple[str, ...], url: str, model: str) -> None:
    """Do something on this Windows PC, e.g. "abre la calculadora y suma 2 y 3".

    Press Esc twice or move the mouse to stop it. It asks before it sends, buys,
    deletes or closes, and it never touches banks, passwords or terminals. The
    names shown in the window in front are sent to the model.
    """
    from openjarvis.cli._server_client import ServerClient
    from openjarvis.core.config import load_config

    config = load_config()
    client = ServerClient.from_config(config, url, model)
    try:
        click.echo(
            run_pilot(
                " ".join(request),
                config,
                client,
                report=lambda line: click.echo(f"  {line}"),
            )
        )
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc
