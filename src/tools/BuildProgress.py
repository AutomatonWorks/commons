"""BuildProgress: turns PyInstaller's INFO log into numbered build steps with a progress bar.

Every other INFO line is dropped; warnings and errors still reach the terminal.
"""

from __future__ import annotations

import logging

from automaton_commons.tools.BuildConsole import CYAN, BuildTimer, Colored

BAR_WIDTH = 20
PREPARE_STEP = "Preparing the sources"
# (step, start of the PyInstaller INFO message that begins it), in build order
PYINSTALLER_STEPS = (
    ("Analyzing the standard library", "Initializing module dependency graph"),
    ("Following the game's imports", "Caching module dependency graph"),
    ("Running module hooks", "Processing module hooks (post-graph stage)"),
    ("Collecting DLLs", "Looking for dynamic libraries"),
    ("Packing Python modules", "Building PYZ ("),
    ("Packing the archive", "Building PKG ("),
    ("Writing the exe", "Building EXE from"),
)


def ProgressLine(number: int, total: int, step: str, elapsed: str) -> str:
    filled = (BAR_WIDTH * (number - 1)) // total
    bar = ("#" * filled) + ("-" * (BAR_WIDTH - filled))
    return f"{Colored(f'[{bar}]', CYAN)} {number}/{total} {step} ({elapsed})"


class BuildProgress(logging.Filter):
    """A filter for PyInstaller's root handlers; it prints each step when its first INFO line arrives."""

    def __init__(self, timer: BuildTimer) -> None:
        super().__init__()
        self.timer = timer
        self.steps = [PREPARE_STEP, *(step for step, _marker in PYINSTALLER_STEPS)]
        self.markers = dict(PYINSTALLER_STEPS)
        self.done = 0

    def Next(self, step: str) -> None:
        self.done = self.steps.index(step) + 1
        print(ProgressLine(self.done, len(self.steps), step, self.timer.Elapsed()), flush=True)

    def _Advance(self, message: str) -> None:
        if self.done >= len(self.steps):
            return
        step = self.steps[self.done]
        marker = self.markers.get(step)
        if (marker is not None) and message.startswith(marker):
            self.Next(step)

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno >= logging.WARNING:
            return True
        self._Advance(record.getMessage())
        return False

    def Attach(self) -> None:
        for handler in logging.getLogger().handlers:
            handler.addFilter(self)
