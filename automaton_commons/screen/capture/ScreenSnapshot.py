"""Capture the configured application even when another window has focus."""

import threading

from automaton_commons.screen.window.GameFocus import GameWindow
from yorha.vision.Capture import ScreenSnapshot as WindowSnapshot


class ScreenSnapshot(WindowSnapshot):
    _local = threading.local()

    @staticmethod
    def Window():
        return GameWindow() or WindowSnapshot.Window()
