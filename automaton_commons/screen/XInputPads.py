import ctypes
import sys

ERROR_SUCCESS = 0


class XInputGamepad(ctypes.Structure):
    _fields_ = [("wButtons", ctypes.c_uint16), ("bLeftTrigger", ctypes.c_uint8), ("bRightTrigger", ctypes.c_uint8),
                ("sThumbLX", ctypes.c_int16), ("sThumbLY", ctypes.c_int16),
                ("sThumbRX", ctypes.c_int16), ("sThumbRY", ctypes.c_int16)]


class XInputState(ctypes.Structure):
    _fields_ = [("dwPacketNumber", ctypes.c_uint32), ("Gamepad", XInputGamepad)]


def _LoadXInput():
    if sys.platform != "win32":
        return None
    try:
        return ctypes.windll.xinput1_4
    except OSError:
        return None


_xinput = _LoadXInput()


# Xbox pads, plus anything Steam Input, DS4Windows or a streaming client (Parsec, Moonlight, Steam Link) exposes as one.
# The packet number also moves on stick drift, so a new packet only counts as use past the deadzones.
class XInputPads:
    NAME = "xinput"
    SLOTS = 4
    STICK_DEADZONE = 8689  # XINPUT_GAMEPAD_RIGHT_THUMB_DEADZONE, the larger of the two sticks
    TRIGGER_THRESHOLD = 30  # XINPUT_GAMEPAD_TRIGGER_THRESHOLD

    @staticmethod
    def Available() -> bool:
        return _xinput is not None

    @staticmethod
    def Rescan() -> None:
        pass

    @staticmethod
    def Read(slot: int) -> XInputState | None:
        state = XInputState()
        if _xinput.XInputGetState(slot, ctypes.byref(state)) != ERROR_SUCCESS:
            return None
        return state

    @classmethod
    def Used(cls, baseline: XInputState, previous: XInputState, current: XInputState) -> bool:
        if previous.dwPacketNumber == current.dwPacketNumber:
            return False
        pad = current.Gamepad
        if (pad.wButtons != 0) or (pad.wButtons != previous.Gamepad.wButtons):
            return True
        if max(pad.bLeftTrigger, pad.bRightTrigger) > cls.TRIGGER_THRESHOLD:
            return True
        sticks = (pad.sThumbLX, pad.sThumbLY, pad.sThumbRX, pad.sThumbRY)
        return max(abs(axis) for axis in sticks) > cls.STICK_DEADZONE
