"""The parts of the Windows driver that do not need Windows."""

from __future__ import annotations

import sys

import pytest

from openjarvis.pilot.windows import WindowsDesktop, key_codes, pick_app

APPS = [
    {"Name": "Calculadora", "AppID": "calc"},
    {"Name": "Word", "AppID": "word"},
    {"Name": "WordPad", "AppID": "pad"},
    {"Name": "Configuración", "AppID": "settings"},
]


def test_key_codes():
    assert key_codes("Ctrl + T") == [0x11, ord("T")]
    assert key_codes("esc") == [0x1B]
    with pytest.raises(ValueError):
        key_codes("ctrl+ñ")


def test_pick_app():
    assert pick_app("word", APPS)["AppID"] == "word"
    assert pick_app("configuracion", APPS)["AppID"] == "settings"
    assert pick_app("calcu", APPS)["AppID"] == "calc"
    assert pick_app("nada", APPS) is None
    assert pick_app("", APPS) is None


@pytest.mark.skipif(sys.platform == "win32", reason="it does start on Windows")
def test_refuses_other_systems():
    with pytest.raises(RuntimeError):
        WindowsDesktop()
