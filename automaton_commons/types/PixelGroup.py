"""Pixels combined into one thing that answers wait() like a PixelDef does, so it can go wherever a pixel is waited on.
Members can be PixelDefs or other groups: AnyOf(Game.IN_GAME, AllOf(Game.TEAPOT_A, Game.TEAPOT_B)).

@host wait: each subclass provides its own wait().
"""

from __future__ import annotations

from automaton_commons.utils.Logger import Logger, LogLevel
from yorha import Checkpoint, TickCount


class PixelGroup:
    def __init__(self, *members) -> None:
        self.members = list(members)

    @property
    def name(self) -> str:
        names = ", ".join(str(member.name) for member in self.members)
        return f"{type(self).__name__}({names})"

    def Wait(self, timeout=50, variation=0, log=True):
        raise NotImplementedError

    def WaitError(self, timeout, variation=0, log=True) -> bool:
        if not self.Wait(timeout, variation, log):
            raise RuntimeError(f"{self.name} not found within {timeout} ms")
        return True


# Every member must be found, each waited up to the full timeout in turn.
class AllOf(PixelGroup):
    def Wait(self, timeout=50, variation=0, log=True) -> bool:
        for member in self.members:
            if not member.Wait(timeout, variation, log):
                return False
        return True


# Any one member is enough. All members are polled until the timeout, and matched keeps the first one found.
class AnyOf(PixelGroup):
    def __init__(self, *members) -> None:
        super().__init__(*members)
        self.matched = ""

    def Wait(self, timeout=50, variation=0, log=True) -> bool:
        startTime = TickCount()
        while True:
            Checkpoint()
            for member in self.members:
                if member.Wait(1, variation, False):
                    self.matched = member
                    if log:
                        Logger.Log(f"AnyOf matched {member.name}", LogLevel.VERBOSE)
                    return True
            if (TickCount() - startTime) >= timeout:
                self.matched = ""
                return False
