"""GameInput: yorha's input functions, each waiting for the game to be in front first (see GameFocus).

Macros import these instead of yorha's, so no key, click or cursor move lands in a window the user is
working in. Off the macro thread (hotkeys, key hints) they behave exactly like yorha's.
"""

from __future__ import annotations

import yorha
from automaton_commons.screen.window.GameFocus import KeepGameInFront


def Send(keys: str) -> None:
    KeepGameInFront()
    yorha.Send(keys)


def SendInput(keys: str) -> None:
    KeepGameInFront()
    yorha.SendInput(keys)


def SendText(text: str) -> None:
    KeepGameInFront()
    yorha.SendText(text)


def MouseMove(x: float, y: float, speed: int | None = None, relative: str = "") -> None:
    KeepGameInFront()
    yorha.MouseMove(x, y, speed, relative)


def MouseEventMove(dx: int, dy: int) -> None:
    KeepGameInFront()
    yorha.MouseEventMove(dx, dy)


def MouseClick(button: str = "left", x: float | None = None, y: float | None = None, count: int = 1,
               speed: int | None = None, downOrUp: str = "", relative: str = "") -> None:
    KeepGameInFront()
    yorha.MouseClick(button, x, y, count, speed, downOrUp, relative)
