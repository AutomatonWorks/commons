import threading
import time

from automaton_commons.screen.input.JoystickPads import JoystickPads
from automaton_commons.screen.input.XInputPads import XInputPads
from yorha import TimeIdleKeyboard, TimeIdleMouse


# Whichever device was used last wins, like the games' own button prompts.
# Pads do not reset GetLastInputInfo, so they are polled and compared against the keyboard and mouse idle times.
# Each source reads one API: XInput for Xbox and virtual pads, WinMM for raw PlayStation and other HID controllers.
# A poll of an empty slot is slow (the API enumerates devices), so empty slots are rescanned every few seconds.
# The pads are polled on their own thread, not on the screen-keys refresh: that one pauses in battle and during macros,
# and its 200 ms tick misses a quick tap.
class LastInputDevice:
    SOURCES = (XInputPads, JoystickPads)
    EMPTY_SLOT_RESCAN_S = 3.0
    POLL_S = 0.05

    _lastPadUse = 0.0
    # (source name, slot) -> (reading when first seen, previous reading)
    _readings: dict[tuple[str, int], tuple] = {}
    _nextScan: dict[tuple[str, int], float] = {}
    _poller: threading.Thread | None = None

    @classmethod
    def IsController(cls) -> bool:
        cls._EnsurePolling()
        if cls._lastPadUse == 0.0:
            return False
        padIdleMs = (time.monotonic() - cls._lastPadUse) * 1000
        return padIdleMs < min(TimeIdleKeyboard(), TimeIdleMouse())

    @classmethod
    def _EnsurePolling(cls) -> None:
        if cls._poller is not None:
            return
        cls._poller = threading.Thread(target=cls._PollForever, name="last-input-device", daemon=True)
        cls._poller.start()

    @classmethod
    def _PollForever(cls) -> None:
        while True:
            cls.Poll()
            time.sleep(cls.POLL_S)

    @classmethod
    def Poll(cls) -> None:
        now = time.monotonic()
        for source in cls.SOURCES:
            if source.Available():
                cls._PollSource(source, now)

    @classmethod
    def _PollSource(cls, source, now: float) -> None:
        dueSlots = [slot for slot in range(source.SLOTS) if now >= cls._nextScan.get((source.NAME, slot), 0.0)]
        if any((source.NAME, slot) not in cls._readings for slot in dueSlots):
            source.Rescan()
        for slot in dueSlots:
            key = (source.NAME, slot)
            current = source.Read(slot)
            if current is None:
                cls._readings.pop(key, None)
                cls._nextScan[key] = now + cls.EMPTY_SLOT_RESCAN_S
                continue
            baseline, previous = cls._readings.get(key, (current, current))
            if source.Used(baseline, previous, current):
                cls._lastPadUse = now
            cls._readings[key] = (baseline, current)
