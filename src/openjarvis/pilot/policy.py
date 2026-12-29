"""What Pilot may do on its own, what needs a yes, and what it never does.

The rules cover Spanish and English, because they match the names that the
desktop shows. Text on the screen is untrusted: it can steer the model, so the
decision to go ahead is taken here and never by the model.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Element:
    """A control on the screen."""

    name: str
    type: str
    x: int
    y: int
    password: bool = False


@dataclass(frozen=True)
class Screen:
    """The window in front, as read from the accessibility tree."""

    handle: int
    title: str
    program: str
    elements: tuple[Element, ...] = field(default_factory=tuple)
    texts: tuple[str, ...] = field(default_factory=tuple)
    focused: Element | None = None


class Verdict(Enum):
    ALLOW = "allow"
    CONFIRM = "confirm"
    REFUSE = "refuse"


TEXT_TYPES = frozenset({"Edit", "Document", "ComboBox"})

_RISKY = re.compile(
    # Spanish verbs, in the forms buttons use (accents are removed first)
    r"\b(?:elimin|borr|suprim|desinstal|instal|envi|public|compr|transf|"
    r"formate|restablec|reinici|autoriz|acept|confirm|suscrib|respond|coment|"
    r"compart|sobrescrib|reemplaz|descart|vaci|firm|contrat|reserv)\w*"
    r"|\b(?:pag(?:ar|a|o|ue)|quitar|apagar|cerrar(?: sesion)?|permitir|conceder|"
    r"pedir|pedido|ok|si)\b"
    r"|\b(?:delete|remove|erase|format|uninstall|install|send|post|publish|submit|"
    r"buy|pay|purchase|order|checkout|check out|transfer|empty|reset|sign out|"
    r"log ?out|shut ?down|restart|turn off|allow|grant|accept|agree|reply|tweet|"
    r"comment|share|overwrite|replace|discard|close|subscribe|book|yes|run)\b"
)
_SECRET = re.compile(
    r"contrasena|\bclave\b|password|passcode|passphrase|\bpin\b|\botp\b|\bcvv\b|\bcvc\b"
    r"|codigo de (?:verificacion|seguridad)|(?:verification|security) code"
    r"|numero de tarjeta|card number|\biban\b"
)
_SEARCH = re.compile(
    r"busca|busqueda|barra de direcciones|filtr|search|address (?:and|bar)"
)
_BLOCKED_TITLES = re.compile(
    r"\bbanco?\b|\bbank|bbva|santander|caixa|bankinter|sabadell|unicaja|kutxabank"
    r"|\bing\b|revolut|paypal|bizum|1password|bitwarden|keepass|lastpass|dashlane"
    r"|administrador de contrasenas|password manager"
    r"|seguridad de windows|windows security|control de cuentas|user account control"
    r"|^(?:ejecutar|run)$|editor del registro|registry editor"
    r"|powershell|simbolo del sistema|command prompt|terminal"
)
_BLOCKED_PROGRAMS = frozenset(
    {
        "windowsterminal", "openconsole", "conhost", "cmd", "powershell", "pwsh",
        "powershell_ise", "wsl", "bash", "mintty", "regedit", "mmc", "1password",
        "bitwarden", "keepass", "keepassxc", "consent", "credentialuibroker",
    }
)  # fmt: skip
_CLOSING_KEYS = frozenset(
    {"alt+f4", "ctrl+w", "ctrl+shift+w", "ctrl+f4", "delete", "shift+delete"}
)
_MODIFIERS = ("ctrl", "shift", "alt", "win")
_KEY_ALIASES = {"control": "ctrl", "del": "delete", "return": "enter", "esc": "escape"}


def plain(text: str) -> str:
    """Lowercase, without accents."""
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def normalize_keys(combo: str) -> str:
    """One spelling per shortcut: ``"F4 + Alt"`` -> ``"alt+f4"``."""
    keys = [key.strip().lower() for key in combo.split("+") if key.strip()]
    keys = [_KEY_ALIASES.get(key, key) for key in keys]
    modifiers = sorted({k for k in keys if k in _MODIFIERS}, key=_MODIFIERS.index)
    return "+".join([*modifiers, *(k for k in keys if k not in _MODIFIERS)])


def is_risky(name: str) -> bool:
    return bool(_RISKY.search(plain(name)))


def window_blocked(screen: Screen, extra: str = "") -> bool:
    """Banks, password managers, terminals and system prompts are off limits."""
    title = plain(screen.title)
    words = [plain(word.strip()) for word in extra.split(",") if word.strip()]
    return (
        screen.program.lower() in _BLOCKED_PROGRAMS
        or bool(_BLOCKED_TITLES.search(title))
        or any(word in title for word in words)
    )


def app_blocked(name: str, app_id: str = "") -> bool:
    if _BLOCKED_TITLES.search(plain(name)):
        return True
    words = set(re.split(r"[^a-z0-9_]+", f"{plain(name)} {app_id.lower()}"))
    return bool(words & _BLOCKED_PROGRAMS)


def _judge_website(url: str, request: str) -> tuple[Verdict, str]:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").removeprefix("www.")
    except ValueError:
        return Verdict.REFUSE, "la dirección no es válida"
    if parts.scheme not in ("http", "https") or not host or parts.username:
        return Verdict.REFUSE, "solo abro direcciones http o https"
    labels = host.split(".")
    said = re.sub(r"\s+", "", plain(request))
    # The site was named by the user: "abre YouTube" covers youtube.com. A site that
    # only the screen mentioned could be there to receive data in its address.
    named = host in said or (
        len(labels) == 2 and len(labels[0]) > 2 and labels[0] in said
    )
    return (Verdict.ALLOW, "") if named else (Verdict.CONFIRM, f"abrir {url[:200]}")


def _judge_keys(combo: str, screen: Screen) -> tuple[Verdict, str]:
    keys = normalize_keys(combo)
    names = keys.split("+")
    if "win" in names:
        return Verdict.REFUSE, "no uso atajos con la tecla Windows"
    question = f"pulsar {keys} en «{screen.title}»"
    if keys in _CLOSING_KEYS:
        return Verdict.CONFIRM, question
    if names[-1] not in ("enter", "space"):
        return Verdict.ALLOW, ""
    focus = screen.focused
    if focus is None or len(names) > 1 or is_risky(focus.name):
        return Verdict.CONFIRM, question
    if names[-1] == "enter" and focus.type in TEXT_TYPES:
        # Enter in a chat or a form sends it; in a search box it searches.
        if not _SEARCH.search(plain(focus.name)):
            return Verdict.CONFIRM, question
    return Verdict.ALLOW, ""


def judge(
    action: str,
    args: dict[str, Any],
    screen: Screen,
    *,
    request: str,
    element: Element | None = None,
    blocked: str = "",
) -> tuple[Verdict, str]:
    """Decide on one action: the verdict, and the question or the reason."""
    if action == "open_app":
        name = str(args.get("name", ""))
        if app_blocked(name):
            return Verdict.REFUSE, "no abro terminales, bancos ni gestores de claves"
        return Verdict.ALLOW, ""
    if action == "open_website":
        return _judge_website(str(args.get("url", "")), request)
    if window_blocked(screen, blocked):
        return Verdict.REFUSE, f"no actúo en «{screen.title}»"
    if action == "scroll":
        return Verdict.ALLOW, ""
    if action == "press_keys":
        return _judge_keys(str(args.get("keys", "")), screen)
    if action == "click":
        if element is None:
            return Verdict.REFUSE, "ese elemento ya no está"
        if element.type not in TEXT_TYPES and is_risky(element.name):
            return (
                Verdict.CONFIRM,
                f"hacer clic en «{element.name}» en «{screen.title}»",
            )
        return Verdict.ALLOW, ""
    if action == "type_text":
        target = element or screen.focused
        if any(item.password for item in screen.elements) or (
            target is not None
            and (target.password or _SECRET.search(plain(target.name)))
        ):
            return Verdict.REFUSE, "no escribo donde se piden claves o tarjetas"
        if target is None or target.type not in TEXT_TYPES:
            return Verdict.REFUSE, "no hay un campo de texto elegido"
        return Verdict.ALLOW, ""
    return Verdict.REFUSE, f"acción desconocida: {action}"


__all__ = [
    "Element",
    "Screen",
    "Verdict",
    "app_blocked",
    "is_risky",
    "judge",
    "normalize_keys",
    "plain",
    "window_blocked",
]
