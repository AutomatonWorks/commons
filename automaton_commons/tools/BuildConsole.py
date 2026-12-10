"""BuildConsole: the compiler's terminal output, quiet and colored, with the build's duration."""

from __future__ import annotations

import logging
import time

RESET = "\x1b[0m"
RED = "\x1b[31m"
GREEN = "\x1b[32m"
YELLOW = "\x1b[33m"
CYAN = "\x1b[36m"


def Colored(text: str, color: str) -> str:
    return f"{color}{text}{RESET}"


def Duration(seconds: float) -> str:
    totalSeconds = round(seconds)
    minutes, rest = divmod(totalSeconds, 60)
    if minutes > 0:
        return f"{minutes}m {rest}s"
    return f"{rest}s"


class _ColoredFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        if record.levelno >= logging.ERROR:
            return Colored(text, RED)
        if record.levelno >= logging.WARNING:
            return Colored(text, YELLOW)
        return text


def ColorLogging(logFormat: str) -> None:
    """Colors what PyInstaller logs through the root handlers: errors red, warnings yellow."""
    for handler in logging.getLogger().handlers:
        handler.setFormatter(_ColoredFormatter(logFormat))


class BuildTimer:
    def __init__(self) -> None:
        self.started = time.monotonic()

    def Elapsed(self) -> str:
        return Duration(time.monotonic() - self.started)
