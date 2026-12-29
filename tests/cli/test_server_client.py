"""The client of the local server: key, model and tool calls."""

from __future__ import annotations

import json

import httpx

from openjarvis.cli._server_client import ServerClient, server_api_key


def _client(seen, **kwargs):
    def answer(request):
        seen.append(request)
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "m1"}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    http = httpx.Client(transport=httpx.MockTransport(answer))
    return ServerClient("http://x/", http=http, **kwargs)


def test_chat_uses_the_first_model_and_the_key():
    seen = []
    client = _client(seen, api_key="k")
    assert client.chat([{"role": "user", "content": "hola"}]) == {"content": "ok"}
    body = json.loads(seen[1].content)
    assert body["model"] == "m1" and "tools" not in body
    assert seen[1].headers["authorization"] == "Bearer k"


def test_tools_are_forwarded():
    seen = []
    _client(seen, model="m").chat([], tools=[{"type": "function"}])
    assert json.loads(seen[0].content)["tools"] == [{"type": "function"}]


def test_key_from_the_config_file(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENJARVIS_API_KEY", raising=False)
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    assert server_api_key() == ""
    (tmp_path / "config.toml").write_text('[server.auth]\napi_key = "abc"\n')
    assert server_api_key() == "abc"
    monkeypatch.setenv("OPENJARVIS_API_KEY", "env")
    assert server_api_key() == "env"
