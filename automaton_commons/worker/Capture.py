import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

import mss
import numpy as np

from automaton_commons.worker.Region import Region

# Grab start to grab start; a grab longer than this is followed by the next one right away.
DEFAULT_PERIOD_S = 0.010
IDLE_WAIT_S = 0.1
BLACK_CHECK_INTERVAL_S = 0.5
BLACK_TIMEOUT_S = 3.0


class CaptureGeometry(Protocol):
    def CaptureRegion(self) -> Region: ...


@dataclass(frozen=True, slots=True, eq=False)
class Frame:
    pixels: np.ndarray  # BGRA rows x columns x 4, straight from mss
    region: Region
    geometry: Any  # the CaptureGeometry the region came from, so readers map pixels with the same layout
    capturedAt: float  # perf_counter seconds


class FrameCapture:
    # Grabs only geometry.CaptureRegion(): a grab costs ~4.4 ms fixed plus area (~8 ms for a 3440-wide band).

    def __init__(
        self,
        geometry: CaptureGeometry,
        onBlack: Callable[[], None],
        onError: Callable[[BaseException], None],
        name: str,
        periodS: float = DEFAULT_PERIOD_S,
    ) -> None:
        self._geometry = geometry
        self._onBlack = onBlack
        self._onError = onError
        self._periodS = periodS
        self._frame: Frame | None = None
        self._newFrame = threading.Condition()
        self._blackSince: float | None = None
        self._active = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._Run, name=name, daemon=True)

    def Start(self) -> None:
        self._thread.start()

    def Stop(self) -> None:
        self._stop.set()
        self._active.set()
        self._thread.join()

    def SetActive(self, active: bool) -> None:
        self._frame = None
        self._blackSince = None
        if active:
            self._active.set()
        else:
            self._active.clear()

    def SetGeometry(self, geometry: CaptureGeometry) -> None:
        self._geometry = geometry

    def SetPeriod(self, periodS: float) -> None:
        self._periodS = periodS

    def NextFrame(self, previous: Frame | None, timeout: float) -> Frame | None:
        with self._newFrame:
            fresh = self._newFrame.wait_for(lambda: self._Fresh(previous), timeout)
            return self._frame if fresh else None

    def _Fresh(self, previous: Frame | None) -> bool:
        return (self._frame is not None) and (self._frame is not previous)

    def _Run(self) -> None:
        try:
            self._Loop()
        except Exception as exc:
            self._onError(exc)

    def _Loop(self) -> None:
        with mss.MSS() as sct:
            nextBlackCheck = 0.0
            while not self._stop.is_set():
                if not self._active.wait(IDLE_WAIT_S):
                    continue
                started = time.perf_counter()
                frame = self._Grab(sct)
                if not self._active.is_set():
                    continue
                with self._newFrame:
                    self._frame = frame
                    self._newFrame.notify_all()
                now = time.perf_counter()
                if now >= nextBlackCheck:
                    nextBlackCheck = now + BLACK_CHECK_INTERVAL_S
                    if self._BlackForTooLong(frame, now):
                        self._onBlack()
                        return
                self._stop.wait(max(0.0, (started + self._periodS) - time.perf_counter()))

    def _Grab(self, sct) -> Frame:
        return GrabFrame(sct, self._geometry)

    def _BlackForTooLong(self, frame: Frame, now: float) -> bool:
        if frame.pixels[:, :, :3].any():
            self._blackSince = None
            return False
        if self._blackSince is None:
            self._blackSince = now
        return (now - self._blackSince) >= BLACK_TIMEOUT_S


def GrabFrame(sct, geometry: CaptureGeometry) -> Frame:
    # For workers that grab on their own schedule instead of running a FrameCapture thread.
    region = geometry.CaptureRegion()
    before = time.perf_counter()
    shot = sct.grab(region.AsMss())
    after = time.perf_counter()
    # The pixels are copied at some point inside the call; its midpoint halves the worst error.
    capturedAt = (before + after) / 2
    # Zero copy: mss hands out a fresh buffer per grab, so frames never change under a reader.
    return Frame(np.asarray(shot), region, geometry, capturedAt)
