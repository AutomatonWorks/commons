import ctypes
import sys

JOYERR_NOERROR = 0
JOY_RETURNALL = 0xFF


class JoyInfoEx(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint32) for name in
                ("dwSize", "dwFlags", "dwXpos", "dwYpos", "dwZpos", "dwRpos", "dwUpos", "dwVpos",
                 "dwButtons", "dwButtonNumber", "dwPOV", "dwReserved1", "dwReserved2")]

    def Axes(self) -> tuple[int, ...]:
        return (self.dwXpos, self.dwYpos, self.dwZpos, self.dwRpos, self.dwUpos, self.dwVpos)


def _LoadWinMM():
    if sys.platform != "win32":
        return None
    try:
        return ctypes.windll.winmm
    except OSError:
        return None


_winmm = _LoadWinMM()


# Every HID game controller Windows knows, as listed in joy.cpl: a DualShock 4 or DualSense on USB or Bluetooth with
# no Steam Input, Switch Pro, generic pads, also wheels and flight sticks. Xbox pads show up here too, harmlessly.
# WinMM has no packet number and its axes do not rest at one value (sticks centre, triggers sit at 0), so an axis
# counts as used once it is past the deadzone from where it was when the pad was first seen.
# A slow stick push still gets there within a few polls.
class JoystickPads:
    NAME = "winmm"
    SLOTS = 16
    AXIS_DEADZONE = 17000  # ~26% of the 0-65535 range, like XInput's stick deadzone

    @staticmethod
    def Available() -> bool:
        return _winmm is not None

    # WinMM lists controllers once per process; this makes it see one plugged in after start.
    @staticmethod
    def Rescan() -> None:
        _winmm.joyConfigChanged(0)

    @staticmethod
    def Read(slot: int) -> JoyInfoEx | None:
        info = JoyInfoEx()
        info.dwSize = ctypes.sizeof(JoyInfoEx)
        info.dwFlags = JOY_RETURNALL
        if _winmm.joyGetPosEx(slot, ctypes.byref(info)) != JOYERR_NOERROR:
            return None
        return info

    @classmethod
    def Used(cls, baseline: JoyInfoEx, previous: JoyInfoEx, current: JoyInfoEx) -> bool:
        if (current.dwButtons != 0) or (current.dwButtons != previous.dwButtons):
            return True
        # Drivers disagree on the centred POV value, so the D-pad is compared with its own resting reading.
        if (current.dwPOV != baseline.dwPOV) or (current.dwPOV != previous.dwPOV):
            return True
        for rest, axis in zip(baseline.Axes(), current.Axes(), strict=True):
            if abs(axis - rest) > cls.AXIS_DEADZONE:
                return True
        return False
