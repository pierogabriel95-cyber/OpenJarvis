"""Pilot's rules: what runs, what asks and what is never done."""

from __future__ import annotations

import pytest

from openjarvis.pilot.policy import (
    Element,
    Screen,
    Verdict,
    app_blocked,
    is_risky,
    judge,
    normalize_keys,
    window_blocked,
)

BOX = Element("Mensaje", "Edit", 10, 10)
SEARCH = Element("Barra de direcciones y de búsqueda", "Edit", 10, 10)


def _screen(title="Bloc de notas", program="notepad", **kwargs):
    return Screen(1, title, program, **kwargs)


def _verdict(action, args, screen=None, request="", **kwargs):
    return judge(action, args, screen or _screen(), request=request, **kwargs)[0]


@pytest.mark.parametrize(
    "name",
    ["Enviar", "Eliminar archivo", "Pagar ahora", "Comprar", "Publicar",
     "Cerrar sesión", "Aceptar", "Send", "Delete", "Buy now", "Sí", "Desinstalar",
     "Vaciar papelera"],
)  # fmt: skip
def test_risky_names(name):
    assert is_risky(name)
    button = Element(name, "Button", 1, 1)
    assert _verdict("click", {}, element=button) is Verdict.CONFIRM


@pytest.mark.parametrize(
    "name", ["Siete", "Página siguiente", "Nueva pestaña", "Archivo", "Reproducir"]
)
def test_harmless_names(name):
    assert not is_risky(name)


@pytest.mark.parametrize(
    ("title", "program"),
    [
        ("BBVA - Banca online", "brave"),
        ("Bitwarden", "bitwarden"),
        ("Administrador: Windows PowerShell", "windowsterminal"),
        ("algo", "cmd"),
        ("Ejecutar", "explorer"),
        ("PayPal: resumen", "chrome"),
    ],
)
def test_blocked_windows(title, program):
    screen = _screen(title, program, focused=BOX)
    assert window_blocked(screen)
    for action, args in (
        ("click", {}),
        ("type_text", {"text": "x"}),
        ("press_keys", {"keys": "a"}),
        ("scroll", {}),
    ):
        assert _verdict(action, args, screen, element=BOX) is Verdict.REFUSE


def test_user_can_block_more_windows():
    assert window_blocked(_screen("Nóminas 2026"), "nominas, otra")
    assert not window_blocked(_screen("Nóminas 2026"))


def test_apps_never_opened():
    assert app_blocked("Terminal")
    assert app_blocked("Símbolo del sistema")
    assert app_blocked("Consola", r"{1AC1}\WindowsPowerShell\v1.0\powershell.exe")
    assert not app_blocked("Calculadora", "Microsoft.WindowsCalculator_8we!App")


def test_shortcuts_have_one_spelling():
    assert normalize_keys("F4 + Alt") == "alt+f4"
    assert normalize_keys("shift+control+Del") == "ctrl+shift+delete"


@pytest.mark.parametrize(
    ("keys", "focused", "verdict"),
    [
        ("ctrl+t", None, Verdict.ALLOW),
        ("f4+alt", None, Verdict.CONFIRM),
        ("control+w", None, Verdict.CONFIRM),
        ("win+r", None, Verdict.REFUSE),
        ("enter", None, Verdict.CONFIRM),
        ("enter", BOX, Verdict.CONFIRM),
        ("enter", SEARCH, Verdict.ALLOW),
        ("ctrl+enter", SEARCH, Verdict.CONFIRM),
        ("space", Element("Enviar", "Button", 1, 1), Verdict.CONFIRM),
        ("space", Element("Reproducir", "Button", 1, 1), Verdict.ALLOW),
    ],
)
def test_keys(keys, focused, verdict):
    assert _verdict("press_keys", {"keys": keys}, _screen(focused=focused)) is verdict


def test_typing():
    assert _verdict("type_text", {}, element=BOX) is Verdict.ALLOW
    assert _verdict("type_text", {}) is Verdict.REFUSE  # nothing focused
    for field in (
        Element("", "Edit", 1, 1, password=True),
        Element("Contraseña", "Edit", 1, 1),
        Element("Número de tarjeta", "Edit", 1, 1),
    ):
        assert _verdict("type_text", {}, element=field) is Verdict.REFUSE
    login = _screen(elements=(Element("", "Edit", 1, 1, password=True),))
    assert _verdict("type_text", {}, login, element=BOX) is Verdict.REFUSE


@pytest.mark.parametrize(
    ("url", "request_text", "verdict"),
    [
        ("https://www.youtube.com/results?q=lofi", "abre YouTube", Verdict.ALLOW),
        ("https://evil.example/?d=secreto", "lee mi correo", Verdict.CONFIRM),
        ("https://youtube.com.evil.io/", "abre youtube", Verdict.CONFIRM),
        ("file:///C:/Windows", "abre windows", Verdict.REFUSE),
        ("javascript:alert(1)", "alert", Verdict.REFUSE),
        ("https://user:pw@youtube.com/", "abre youtube", Verdict.REFUSE),
    ],
)
def test_websites(url, request_text, verdict):
    assert _verdict("open_website", {"url": url}, request=request_text) is verdict


def test_unknown_action():
    assert _verdict("run_shell", {}) is Verdict.REFUSE
