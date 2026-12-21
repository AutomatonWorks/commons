"""The stretches of a run the manager must never cut: a combat, a whole Hollow Zero run. A game killed inside one
comes back asking to resume it.

    with Uninterruptible("Hollow Zero run 3"):
        ...

The status reply names the open stretch ("busy", the outermost one when they nest). Past its run time limit the
manager sends "hold": the open stretch runs to its end, the next one blocks before it starts, and the manager closes
the app there, on a screen the game reopens cleanly. A stretch that repeats (a farming loop) asks IsHeld and stops
after the fight it is in. A nested stretch never blocks: its outer one is still running.
A new run releases the hold.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel

_condition = threading.Condition()
_open: list[str] = []
_held = False


@contextmanager
def Uninterruptible(label: str) -> Iterator[None]:
    with _condition:
        if _held and (not _open):
            Logger.Log(f"Held by the manager before '{label}': waiting to be closed", LogLevel.INFO)
            _condition.wait_for(lambda: not _held)
        _open.append(label)
    try:
        yield
    finally:
        with _condition:
            _open.pop()


def Busy() -> str | None:
    """The open stretch, None between stretches."""
    with _condition:
        return _open[0] if _open else None


def IsHeld() -> bool:
    """The manager wants the run over: a stretch that repeats (a farming loop) stops after the fight it is in."""
    with _condition:
        return _held


def Hold() -> str | None:
    """No new stretch starts from now on; the one still open, None when the app can be closed right away."""
    global _held
    with _condition:
        _held = True
        busy = _open[0] if _open else None
    Logger.Log(f"Manager hold: {('finishing ' + busy) if busy else 'nothing open'}", LogLevel.INFO)
    return busy


def Release() -> None:
    global _held
    with _condition:
        _held = False
        _condition.notify_all()
