"""Chime: the app's own sounds, played without waiting for them to end.

  Attention()   someone has to step in
"""

from __future__ import annotations

import sys
from pathlib import Path

from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel

if sys.platform == "win32":
    import winsound

SOUNDS = Path(__file__).parent / "sounds"


class Chime:
    # "New Notification 08" by Universfield, from Pixabay
    ATTENTION = SOUNDS / "attention.wav"

    @classmethod
    def Attention(cls) -> None:
        cls._Play(cls.ATTENTION)

    @staticmethod
    def _Play(sound: Path) -> None:
        if sys.platform != "win32":
            return
        try:
            winsound.PlaySound(str(sound), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except RuntimeError as error:
            # no output device: the notice is still on screen
            Logger.Log(f"Could not play {sound.name}: {error}", LogLevel.DEBUG)
