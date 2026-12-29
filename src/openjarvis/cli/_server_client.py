"""Small client for the local OpenJarvis server, for commands that talk to it."""

from __future__ import annotations

import os
from typing import Any

import httpx
import tomllib

from openjarvis.core.paths import get_config_path


def server_api_key() -> str:
    """The server's key, found the same way ``jarvis serve`` finds it."""
    key = os.environ.get("OPENJARVIS_API_KEY", "")
    if key:
        return key
    try:
        with open(get_config_path(), "rb") as fh:
            data = tomllib.load(fh)
    except FileNotFoundError:
        return ""
    return str(data.get("server", {}).get("auth", {}).get("api_key", ""))


class ServerClient:
    """Chat with a running ``jarvis serve``."""

    def __init__(
        self,
        url: str,
        *,
        model: str = "",
        api_key: str = "",
        http: httpx.Client | None = None,
    ) -> None:
        self._url = url.rstrip("/")
        self._model = model
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._http = http or httpx.Client(timeout=180)

    @classmethod
    def from_config(cls, config: Any, url: str = "", model: str = "") -> ServerClient:
        return cls(
            url or f"http://127.0.0.1:{config.server.port}",
            model=model or config.server.model or config.intelligence.default_model,
            api_key=server_api_key(),
        )

    def _resolve_model(self) -> str:
        if not self._model:
            reply = self._http.get(f"{self._url}/v1/models", headers=self._headers)
            reply.raise_for_status()
            models = reply.json().get("data") or []
            if not models:
                raise RuntimeError("The server has no model available")
            self._model = models[0]["id"]
        return self._model

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.7,
    ) -> dict[str, Any]:
        """Return the assistant message (``content``, and ``tool_calls`` if any).

        With *tools*, the server hands the model's tool calls back untouched
        instead of running its own agent.
        """
        body: dict[str, Any] = {
            "model": self._resolve_model(),
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            body["tools"] = tools
        reply = self._http.post(
            f"{self._url}/v1/chat/completions", json=body, headers=self._headers
        )
        reply.raise_for_status()
        return reply.json()["choices"][0]["message"]


__all__ = ["ServerClient", "server_api_key"]
