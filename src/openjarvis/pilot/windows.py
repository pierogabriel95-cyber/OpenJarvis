"""Pilot's Windows driver: UI Automation to see, real input events to act.

Adapted from Open Ultron (https://github.com/codeWithNitish01/OpenUltron,
Copyright 2026 Nitish, Apache-2.0). It must run in the user's interactive
session: a service (session 0) has no desktop to drive.
"""

from __future__ import annotations

import ctypes
import json
import math
import re
import subprocess
import sys
import threading
import time
from typing import Any

from openjarvis.pilot.policy import Element, Screen, app_blocked, normalize_keys, plain

_CLICKABLE = frozenset(
    {
        "Button", "Hyperlink", "MenuItem", "TabItem", "ListItem", "CheckBox",
        "RadioButton", "TreeItem", "SplitButton", "Edit", "ComboBox", "Document",
    }
)  # fmt: skip
_MAX_ELEMENTS = 120
_MAX_TEXTS = 20
_MOUSE_STOP_PX = 40
_KEY_CODES = {
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "enter": 0x0D, "escape": 0x1B,
    "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "up": 0x26,
    "down": 0x28, "left": 0x25, "right": 0x27, "pageup": 0x21, "pagedown": 0x22,
    "home": 0x24, "end": 0x23,
    **{f"f{n}": 0x6F + n for n in range(1, 13)},
}  # fmt: skip


def key_codes(combo: str) -> list[int]:
    """Virtual key codes of a shortcut; ``ValueError`` for an unknown key."""
    codes = []
    for key in normalize_keys(combo).split("+"):
        if key in _KEY_CODES:
            codes.append(_KEY_CODES[key])
        elif len(key) == 1 and key.isascii() and key.isalnum():
            codes.append(ord(key.upper()))
        else:
            raise ValueError(f"tecla desconocida: {key!r}")
    return codes


def pick_app(name: str, apps: list[dict[str, str]]) -> dict[str, str] | None:
    """The installed app called *name*: exact, then the closest that contains it."""
    want = plain(name).strip()
    if not want:
        return None
    named = [(plain(app["Name"]), app) for app in apps]
    exact = [app for label, app in named if label == want]
    if exact:
        return exact[0]
    partial = [(len(label), i) for i, (label, _) in enumerate(named) if want in label]
    return named[min(partial)[1]][1] if partial else None


class WindowsDesktop:
    """Reads and drives the window in front."""

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("Pilot solo funciona en Windows")
        try:
            import uiautomation
        except ImportError as exc:
            raise RuntimeError(
                "Falta uiautomation. Instala el extra: uv sync --extra pilot"
            ) from exc
        self._auto = uiautomation
        self._user32 = ctypes.windll.user32
        self._kernel32 = ctypes.windll.kernel32
        self._stop = threading.Event()
        self._closed = threading.Event()
        self._cursor: tuple[int, int] | None = None
        self._own_escape_until = 0.0
        self._com = uiautomation.UIAutomationInitializerInThread()
        self._com.__enter__()
        threading.Thread(target=self._watch_escape, daemon=True).start()

    def close(self) -> None:
        self._closed.set()
        self._com.__exit__(None, None, None)

    # -- stopping ------------------------------------------------------------

    def _watch_escape(self) -> None:
        """Esc pressed twice within a second stops the run."""
        presses: list[float] = []
        was_down = False
        self._user32.GetAsyncKeyState(0x1B)  # forget earlier presses
        while not self._closed.is_set():
            down = bool(self._user32.GetAsyncKeyState(0x1B) & 0x8000)
            now = time.monotonic()
            if down and not was_down and now > self._own_escape_until:
                presses = [at for at in presses if now - at < 1.0] + [now]
                if len(presses) >= 2:
                    self._stop.set()
            was_down = down
            time.sleep(0.02)

    def _mouse(self) -> tuple[int, int]:
        point = (ctypes.c_long * 2)()
        self._user32.GetCursorPos(point)
        return point[0], point[1]

    def stopped(self) -> bool:
        """Esc twice, or the user taking the mouse since the last action."""
        if self._cursor and math.dist(self._cursor, self._mouse()) > _MOUSE_STOP_PX:
            self._stop.set()
        return self._stop.is_set()

    # -- seeing --------------------------------------------------------------

    def _title(self, handle: int) -> str:
        buffer = ctypes.create_unicode_buffer(512)
        self._user32.GetWindowTextW(handle, buffer, 512)
        return buffer.value

    def _program(self, handle: int) -> str:
        import psutil

        pid = ctypes.c_ulong()
        self._user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
        try:
            return psutil.Process(pid.value).name().lower().removesuffix(".exe")
        except psutil.Error:
            return ""

    def look(self) -> Screen:
        handle = self._user32.GetForegroundWindow()
        elements, texts = self._read(handle) if handle else ([], [])
        return Screen(
            handle=handle,
            title=self._title(handle),
            program=self._program(handle),
            elements=tuple(elements[:_MAX_ELEMENTS]),
            texts=tuple(texts[:_MAX_TEXTS]),
            focused=self._focused(),
        )

    def _focused(self) -> Element | None:
        control = self._auto.GetFocusedControl()
        if control is None:
            return None
        box = control.BoundingRectangle
        return Element(
            control.Name or "",
            control.ControlTypeName.removesuffix("Control"),
            (box.left + box.right) // 2,
            (box.top + box.bottom) // 2,
            bool(getattr(control, "IsPassword", False)),
        )

    def _read(self, handle: int) -> tuple[list[Element], list[str]]:
        """Read the window's visible controls in one cached UI Automation call."""
        from uiautomation import uiautomation as api

        window = self._auto.ControlFromHandle(handle)
        if window is None:
            return [], []
        client = api._AutomationClient.instance().IUIAutomation
        cache = client.CreateCacheRequest()
        # Name, ControlType, BoundingRectangle, IsOffscreen, IsPassword
        for prop in (30005, 30003, 30001, 30022, 30019):
            cache.AddProperty(prop)
        cache.TreeScope = 7  # the window and everything in it
        cache.TreeFilter = client.CreateAndCondition(
            client.RawViewCondition, client.CreatePropertyCondition(30022, False)
        )
        frame = window.BoundingRectangle
        elements: list[Element] = []
        texts: list[str] = []
        stack = [window.Element.BuildUpdatedCache(cache)]
        while stack and len(elements) < _MAX_ELEMENTS * 3:
            node = stack.pop()
            kind = api.ControlTypeNames.get(node.CachedControlType, "")
            kind = kind.removesuffix("Control")
            name = (node.CachedName or "").strip()
            box = node.CachedBoundingRectangle
            x, y = (box.left + box.right) // 2, (box.top + box.bottom) // 2
            visible = (
                box.right > box.left
                and frame.left <= x <= frame.right
                and frame.top <= y <= frame.bottom
            )
            password = kind == "Edit" and bool(node.CachedIsPassword)
            if visible and kind in _CLICKABLE and (name or password):
                elements.append(Element(name, kind, x, y, password))
            elif visible and kind == "Text" and name and name not in texts:
                texts.append(name[:120])
            children = node.GetCachedChildren()
            if children:
                stack += [
                    children.GetElement(i) for i in range(children.Length - 1, -1, -1)
                ]
        # A password field past the limit must still be known to the policy.
        elements.sort(key=lambda item: not item.password)
        return elements, texts

    def focus(self, screen: Screen) -> bool:
        """Bring the window back to the front."""
        user32, handle = self._user32, screen.handle
        if not user32.IsWindow(handle):
            return False
        front = user32.GetForegroundWindow()
        if front == handle:
            return True
        # Windows only lets the program in front give the focus away, so join its
        # input for a moment.
        me = self._kernel32.GetCurrentThreadId()
        other = user32.GetWindowThreadProcessId(front, None)
        joined = other != me and user32.AttachThreadInput(me, other, True)
        try:
            user32.BringWindowToTop(handle)
            user32.SetForegroundWindow(handle)
        finally:
            if joined:
                user32.AttachThreadInput(me, other, False)
        time.sleep(0.2)
        return user32.GetForegroundWindow() == handle

    # -- acting --------------------------------------------------------------

    def act(
        self,
        action: str,
        args: dict[str, Any],
        screen: Screen,
        element: Element | None,
    ) -> str:
        try:
            result = getattr(self, f"_do_{action}")(args, screen, element)
        except ValueError as exc:
            return f"NO hecho: {exc}"
        time.sleep(0.4)  # let the window react before it is read again
        self._cursor = self._mouse()
        return result

    def _click_at(self, x: int, y: int, times: int = 1) -> None:
        self._user32.SetCursorPos(x, y)
        self._cursor = (x, y)
        time.sleep(0.05)
        for _ in range(times):
            self._user32.mouse_event(0x0002, 0, 0, 0, 0)
            self._user32.mouse_event(0x0004, 0, 0, 0, 0)
            time.sleep(0.05)

    def _press(self, combo: str) -> None:
        codes = key_codes(combo)
        if 0x1B in codes:
            self._own_escape_until = time.monotonic() + 0.5
        for code in codes:
            self._user32.keybd_event(code, 0, 0, 0)
        for code in reversed(codes):
            self._user32.keybd_event(code, 0, 2, 0)

    def _do_click(self, args: dict, _screen: Screen, element: Element) -> str:
        self._click_at(element.x, element.y, 2 if args.get("double") else 1)
        return f"clic en «{element.name}»"

    def _do_press_keys(self, args: dict, _screen: Screen, _element: Any) -> str:
        self._press(str(args["keys"]))
        return f"pulsado {args['keys']}"

    def _do_scroll(self, args: dict, _screen: Screen, _element: Any) -> str:
        self._press("pageup" if args.get("direction") == "up" else "pagedown")
        return "desplazado"

    def _do_type_text(
        self, args: dict, _screen: Screen, element: Element | None
    ) -> str:
        if element is not None:
            self._click_at(element.x, element.y)
            time.sleep(0.1)
        focused = self._focused()
        if focused is None or focused.password:
            raise ValueError("el campo elegido no admite que escriba")
        if not self._type(str(args.get("text", ""))[:2000]):
            return "parado a mitad del texto"
        return "escrito"

    def _type(self, text: str) -> bool:
        """Type Unicode text. A line break is Shift+Enter, which never sends."""
        from ctypes import wintypes

        class KeyboardInput(ctypes.Structure):
            _fields_ = [
                ("wVk", wintypes.WORD),
                ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
            ]

        class Payload(ctypes.Union):
            _fields_ = [("ki", KeyboardInput), ("pad", ctypes.c_byte * 32)]

        class Input(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("payload", Payload)]

        for char in text.replace("\r\n", "\n"):
            if self.stopped():
                return False
            if char == "\n":
                self._press("shift+enter")
                continue
            if not char.isprintable():
                continue
            units = char.encode("utf-16-le")
            for unit in (units[i : i + 2] for i in range(0, len(units), 2)):
                code = int.from_bytes(unit, "little")
                for flags in (0x0004, 0x0006):  # KEYEVENTF_UNICODE, then key up
                    event = Input(1, Payload(ki=KeyboardInput(0, code, flags, 0, None)))
                    self._user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(Input))
            time.sleep(0.02)  # Notepad on Windows 11 loses faster keys
        return True

    def _wait_for_other_window(self, before: int) -> None:
        for _ in range(40):
            time.sleep(0.15)
            if self._user32.GetForegroundWindow() not in (0, before):
                time.sleep(0.6)
                return

    def _do_open_app(self, args: dict, _screen: Screen, _element: Any) -> str:
        listing = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
                "ConvertTo-Json -Compress @(Get-StartApps)",
            ],
            capture_output=True,
            timeout=30,
            check=True,
            creationflags=0x08000000,  # CREATE_NO_WINDOW
        ).stdout.decode("utf-8", "replace")
        app = pick_app(str(args.get("name", "")), json.loads(listing or "[]"))
        if app is None:
            raise ValueError(f"no encuentro la app «{args.get('name')}»")
        if app_blocked(app["Name"], app["AppID"]):
            raise ValueError(f"no abro «{app['Name']}»")
        before = self._user32.GetForegroundWindow()
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app['AppID']}"])
        self._wait_for_other_window(before)
        return f"abierta la app «{app['Name']}»"

    def _do_open_website(self, args: dict, _screen: Screen, _element: Any) -> str:
        import webbrowser

        url = str(args["url"])
        if not re.match(r"https?://", url, re.I):
            raise ValueError("dirección no válida")
        before = self._user32.GetForegroundWindow()
        webbrowser.open(url)
        self._wait_for_other_window(before)
        return f"abierta {url[:200]}"

    def ask(self, question: str) -> bool:
        """A Yes/No box on top of everything, with No as the default."""
        self._user32.MessageBoxW.restype = ctypes.c_int
        answer = self._user32.MessageBoxW(
            None,
            f"Jarvis quiere {question}.\n\n¿Lo permites?",
            "Jarvis: confirmar acción",
            0x4 | 0x30 | 0x100 | 0x40000 | 0x10000,
        )
        self._cursor = self._mouse()  # the user moved it to answer
        return answer == 6


__all__ = ["WindowsDesktop", "key_codes", "pick_app"]
