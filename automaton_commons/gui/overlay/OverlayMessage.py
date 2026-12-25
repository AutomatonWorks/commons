"""OverlayMessage: the colored message line of the status strip.

  OnLog(message, level)   WARN/ERROR/FATAL logs show for 8 s; ERROR/FATAL also drop the notice card.
  attention(text)          red message that stays 10 minutes, for when a human has to step in.
  ClearAttention()        drops that message once the human is done.
  StartWaiting(text)      amber message and WAITING state until StopWaiting(), over the logs' messages.
  current()                [text, level] to show now, or "" for none. An unsupported resolution wins over the rest.

Logs come from any thread and the overlay reads on the Qt thread, so the message changes under a lock.
"""

from __future__ import annotations

import threading

from automaton_commons.gui.overlay.OverlayNotice import OverlayNotice
from automaton_commons.screen.resolution.ResolutionWatch import ResolutionWatch
from automaton_commons.utils.diagnostics.Logger import LogLevel
from yorha import TickCount


class OverlayMessage:
    TTL_MS = 8000
    ATTENTION_TTL_MS = 600000
    MAX_CHARS = 90

    _text = ""
    _level = ""
    _tick = 0
    _ttl = 0
    _waiting = ""
    _lock = threading.Lock()

    @classmethod
    def OnLog(cls, message, level: str) -> None:
        if (level != LogLevel.WARN) and (level != LogLevel.ERROR) and (level != LogLevel.FATAL):
            return
        if (level == LogLevel.ERROR) or (level == LogLevel.FATAL):
            OverlayNotice.Dismiss()
        if not isinstance(message, (str, int, float)):
            return
        trimmed = str(message).strip(" \t\r\n")
        if trimmed == "":
            return
        cls._Set(trimmed.split("\n")[0].replace("\r", ""), level, cls.TTL_MS)

    @classmethod
    def Attention(cls, text: str) -> None:
        OverlayNotice.Dismiss()
        cls._Set(text, LogLevel.ERROR, cls.ATTENTION_TTL_MS)

    @classmethod
    def ClearAttention(cls) -> None:
        with cls._lock:
            cls._text = ""

    @classmethod
    def StartWaiting(cls, text: str) -> None:
        with cls._lock:
            cls._waiting = text[:cls.MAX_CHARS]

    @classmethod
    def StopWaiting(cls) -> None:
        with cls._lock:
            cls._waiting = ""

    @classmethod
    def IsWaiting(cls) -> bool:
        with cls._lock:
            return cls._waiting != ""

    @classmethod
    def Current(cls):
        if ResolutionWatch.Unsupported != "":
            return [ResolutionWatch.Message(), LogLevel.ERROR]
        with cls._lock:
            if cls._waiting != "":
                return [cls._waiting, LogLevel.WARN]
            if (cls._text != "") and ((TickCount() - cls._tick) < cls._ttl):
                return [cls._text, cls._level]
        return ""

    @classmethod
    def _Set(cls, text: str, level: str, ttl: int) -> None:
        with cls._lock:
            cls._text = text[:cls.MAX_CHARS]
            cls._level = level
            cls._tick = TickCount()
            cls._ttl = ttl
