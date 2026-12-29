"""The look-act loop, against a desktop that is only data."""

from __future__ import annotations

import json
from dataclasses import replace

from openjarvis.pilot.policy import Element, Screen
from openjarvis.pilot.session import PilotSession, tool_specs

SEVEN = Element("Siete", "Button", 100, 100)
SEND = Element("Enviar", "Button", 200, 100)
SCREEN = Screen(1, "App", "app", (SEVEN, SEND))


class _Desktop:
    def __init__(self, screen=SCREEN):
        self.screen = screen
        self.done = []
        self.halt = False

    def look(self):
        return self.screen

    def focus(self, _screen):
        return True

    def act(self, action, args, _screen, element):
        self.done.append((action, element.name if element else args))
        return "ok"

    def stopped(self):
        return self.halt


def _call(name, **args):
    return {"function": {"name": name, "arguments": json.dumps(args)}}


def _run(desktop, *rounds, confirm=lambda _q: True, **kwargs):
    prompts = []
    replies = iter(rounds)

    def chat(messages, _tools):
        prompts.append(messages[-1]["content"])
        return {"tool_calls": next(replies)}

    answer = PilotSession(chat, desktop, confirm, **kwargs).run("haz algo")
    return answer, prompts


def test_acts_and_finishes():
    desktop = _Desktop()
    answer, prompts = _run(
        desktop, [_call("click", id=1)], [_call("done", summary="Listo.")]
    )
    assert answer == "Listo."
    assert desktop.done == [("click", "Siete")]
    assert "#1 Button Siete" in prompts[0]
    assert "click" in prompts[1]


def test_a_no_is_respected():
    asked = []
    desktop = _Desktop()
    _run(
        desktop,
        [_call("click", id=2)],
        [_call("done", summary="x")],
        confirm=lambda question: asked.append(question),
    )
    assert desktop.done == []
    assert "Enviar" in asked[0]


def test_nothing_happens_if_the_window_changes_during_the_question():
    desktop = _Desktop()

    def confirm(_question):
        desktop.screen = replace(SCREEN, elements=(SEVEN,))
        return True

    _run(
        desktop,
        [_call("click", id=2)],
        [_call("done", summary="x")],
        confirm=confirm,
    )
    assert desktop.done == []


def test_nothing_happens_if_another_window_came_in_front():
    desktop = _Desktop()
    looks = iter([SCREEN, replace(SCREEN, handle=2), SCREEN])
    desktop.look = lambda: next(looks)
    _run(desktop, [_call("click", id=1)], [_call("done", summary="x")])
    assert desktop.done == []


def test_protected_windows_are_neither_shown_nor_touched():
    desktop = _Desktop(replace(SCREEN, title="Banco Santander", texts=("1.234 €",)))
    _, prompts = _run(desktop, [_call("click", id=1)], [_call("done", summary="x")])
    assert "1.234" not in prompts[0] and "Siete" not in prompts[0]
    assert desktop.done == []


def test_stop_and_limits():
    desktop = _Desktop()
    desktop.halt = True
    assert _run(desktop)[0] == "He parado."
    desktop.halt = False
    answer, prompts = _run(
        desktop, [_call("click", id=1)], [_call("click", id=1)], max_rounds=2
    )
    assert len(prompts) == 2 and "Dime si sigo" in answer


def test_bad_calls_are_reported_to_the_model():
    desktop = _Desktop()
    broken = {"function": {"name": "click", "arguments": "{not json"}}
    _, prompts = _run(
        desktop,
        [_call("click", id=99)],
        [broken],
        [_call("shell", cmd="x")],
        [_call("done", summary="x")],
    )
    assert "#99" in prompts[1]
    assert desktop.done == []


def test_tool_specs_are_valid():
    specs = {t["function"]["name"]: t["function"]["parameters"] for t in tool_specs()}
    assert specs["click"]["required"] == ["id"]
    assert specs["type_text"]["required"] == ["text"]
    assert "optional" not in json.dumps(tool_specs())
