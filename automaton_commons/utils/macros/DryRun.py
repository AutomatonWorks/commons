"""Dry run: the automaton walks every macro's real path and stops short of anything irreversible.

An irreversible action (claiming, deploying a team, dismantling, accepting a commission, writing a lock) asks
DryRun.Skip() first. While a dry run is on, Skip() checks that the button it would press is on screen, logs what
it skipped and returns True, and the caller goes on as if nothing was pressed. Off, it returns False and costs
nothing. The end-to-end test turns it on; nothing else does.
"""

from __future__ import annotations

from collections.abc import Callable

from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel

VERIFY_MS = 3000


class DryRunEnd(BaseException):
    """Ends a macro where a dry run cannot go on (a fight that costs battery, a run that uses a weekly attempt).
    A BaseException, so the macros' `except Exception` catch-alls let it through to whoever started the macro."""


class DryRun:
    active = False
    # what each Skip() skipped since the last Clear(): {"what", "button", "coords", "seen"}
    skipped: list[dict] = []
    # called with each skipped record, so the e2e can capture the screen it happened on
    onSkip: Callable[[dict], None] | None = None

    @classmethod
    def Skip(cls, what: str, button=None, verifyMs: int = VERIFY_MS) -> bool:
        """True when `what` must not happen because a dry run is on. button is the PixelDef or [x, y] it would
        press; a def with a colour must be on screen (waited for, raises if it does not show)."""
        if not cls.active:
            return False
        record = {"what": what, "button": getattr(button, "name", ""), "coords": None, "seen": None}
        if isinstance(button, (list, tuple)):
            record["coords"] = list(button)
        elif button is not None:
            obj = button.Get()
            record["coords"] = list(obj.GetCoords()) if obj else None
            if getattr(obj, "color", ""):
                record["seen"] = bool(button.Wait(verifyMs))
                if not record["seen"]:
                    raise RuntimeError(f"Dry run: {button.name} is not on screen, so '{what}' could not happen")
        cls.skipped.append(record)
        Logger.Log(f"DRY RUN: skipped {what} ({record['button'] or 'no button'} at {record['coords']})", LogLevel.INFO)
        if cls.onSkip is not None:
            cls.onSkip(record)
        return True

    @classmethod
    def End(cls, what: str, button=None) -> None:
        """Like Skip(), for an action the macro cannot go on without: a dry run ends the macro here."""
        if cls.Skip(what, button):
            raise DryRunEnd(what)

    @classmethod
    def Clear(cls) -> list[dict]:
        """The records since the last Clear(), and starts a new list."""
        records, cls.skipped = cls.skipped, []
        return records
