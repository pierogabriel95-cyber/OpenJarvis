"""Spoken conversation: history, stop words, Pilot and failures."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from openjarvis.cli.pilot_cmd import run_pilot
from openjarvis.cli.voice_cmd import VoiceAssistant, speakable


class _Client:
    def __init__(self, reply="**Hola** señor"):
        self.reply = reply
        self.asked = []

    def chat(self, messages):
        self.asked.append(messages)
        if isinstance(self.reply, Exception):
            raise self.reply
        return {"content": self.reply}


def test_speakable():
    assert speakable("# Título\n- **uno**\n- [dos](https://x.y)") == "Título\nuno\ndos"
    assert speakable("```py\nx\n```hecho") == "hecho"


def test_answers_and_remembers():
    client, said = _Client(), []
    assistant = VoiceAssistant(client, said.append)
    assert assistant.handle("hola")
    assert assistant.handle("¿y tú?")
    assert said == ["Hola señor", "Hola señor"]
    assert [m["content"] for m in client.asked[1][:2]] == ["hola", "Hola señor"]
    assert client.asked[1][-1]["content"].startswith("¿y tú?\n\n(")


@pytest.mark.parametrize("text", ["Para.", "gracias", "Nada más"])
def test_stop_words(text):
    client = _Client()
    assert not VoiceAssistant(client, lambda _t: None).handle(text)
    assert client.asked == []


def test_server_down_is_said_and_not_remembered():
    client, said = _Client(OSError("down")), []
    assistant = VoiceAssistant(client, said.append)
    assert assistant.handle("hola")
    assert "servidor" in said[0]
    assert assistant._history == []


def test_pilot_by_voice():
    said, asked = [], []

    def pilot(request):
        asked.append(request)
        return "Hecho."

    VoiceAssistant(_Client(), said.append, pilot=pilot).handle(
        "Modo piloto, abre la calculadora"
    )
    assert asked == ["abre la calculadora"]
    assert said[-1] == "Hecho."


def test_pilot_is_off_by_default():
    from openjarvis.core.config import JarvisConfig

    assert JarvisConfig().pilot.enabled is False
    config = SimpleNamespace(pilot=SimpleNamespace(enabled=False))
    with pytest.raises(RuntimeError, match="apagado"):
        run_pilot("x", config, None)
