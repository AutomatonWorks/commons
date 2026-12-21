from __future__ import annotations

import os
import time

from automaton_commons.utils.diagnostics.DevMode import DevMode
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from yorha import ProcessStartTimeMs


class PerfTimer:

    def __init__(self, label: str) -> None:
        self.enabled = DevMode.PerfMetrics()
        self.label = label
        self.laps = ""
        self.startedAt = PerfTimer.Counter()
        self.lastLapAt = self.startedAt

    def Lap(self, name: str) -> None:
        if not self.enabled:
            return
        now = PerfTimer.Counter()
        if self.laps != "":
            self.laps += ", "
        self.laps += f"{name} {PerfTimer.ToMs(now - self.lastLapAt)} ms"
        self.lastLapAt = now

    def Note(self, name: str, ms) -> None:
        if not self.enabled:
            return
        if self.laps != "":
            self.laps += ", "
        self.laps += f"{name} {ms} ms"

    def Done(self) -> None:
        if not self.enabled:
            return
        total = PerfTimer.ToMs(PerfTimer.Counter() - self.startedAt)
        Logger.Log(f"[PERF] {self.label}: {total} ms ({self.laps})", LogLevel.DEBUG)

    @staticmethod
    def ProcessAgeMs() -> float:
        return round((time.time() * 1000) - ProcessStartTimeMs(os.getpid()), 1)

    # QueryPerformanceCounter in nanoseconds; ToMs turns a difference into milliseconds.
    @staticmethod
    def Counter() -> int:
        return time.perf_counter_ns()

    @staticmethod
    def ToMs(ticks: int) -> float:
        return round(ticks / 1_000_000, 1)
