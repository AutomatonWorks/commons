from __future__ import annotations

from automaton_commons.screen.capture.LibScreen import GetGameClientSize
from yorha.vision.Geometry import UltrawideProfile


class ResolutionProfiles:
    @staticmethod
    def GetUltrawideProfile():
        return UltrawideProfile(GetGameClientSize()[1])
