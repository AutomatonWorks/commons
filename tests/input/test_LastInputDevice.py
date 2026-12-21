import pytest

from automaton_commons.screen.input import LastInputDevice as LastInputDeviceModule
from automaton_commons.screen.input.JoystickPads import JoyInfoEx, JoystickPads
from automaton_commons.screen.input.LastInputDevice import LastInputDevice
from automaton_commons.screen.input.XInputPads import XInputPads, XInputState

STICK_CENTRE = 32767
POV_CENTRED = 0xFFFF


def XboxState(packet: int, buttons: int = 0, leftX: int = 0, rightTrigger: int = 0) -> XInputState:
    state = XInputState()
    state.dwPacketNumber = packet
    state.Gamepad.wButtons = buttons
    state.Gamepad.sThumbLX = leftX
    state.Gamepad.bRightTrigger = rightTrigger
    return state


def PlayStationState(buttons: int = 0, pov: int = POV_CENTRED, leftX: int = STICK_CENTRE,
                     rightTrigger: int = 0) -> JoyInfoEx:
    info = JoyInfoEx()
    info.dwButtons = buttons
    info.dwPOV = pov
    info.dwXpos = leftX
    info.dwYpos = STICK_CENTRE
    info.dwZpos = STICK_CENTRE
    info.dwRpos = STICK_CENTRE
    info.dwVpos = rightTrigger
    return info


@pytest.fixture
def pads(monkeypatch):
    world = {XInputPads.NAME: None, JoystickPads.NAME: None, "keyboardIdle": 10_000, "mouseIdle": 10_000,
             "rescans": 0}
    for source in (XInputPads, JoystickPads):
        monkeypatch.setattr(source, "Available", staticmethod(lambda: True))
        monkeypatch.setattr(source, "Read",
                            staticmethod(lambda slot, name=source.NAME: world[name] if (slot == 0) else None))
    monkeypatch.setattr(JoystickPads, "Rescan", staticmethod(lambda: world.update(rescans=world["rescans"] + 1)))
    monkeypatch.setattr(LastInputDeviceModule, "TimeIdleKeyboard", lambda: world["keyboardIdle"])
    monkeypatch.setattr(LastInputDeviceModule, "TimeIdleMouse", lambda: world["mouseIdle"])
    monkeypatch.setattr(LastInputDevice, "_EnsurePolling", classmethod(lambda cls: None))
    monkeypatch.setattr(LastInputDevice, "_lastPadUse", 0.0)
    monkeypatch.setattr(LastInputDevice, "_readings", {})
    monkeypatch.setattr(LastInputDevice, "_nextScan", {})

    def Send(name: str, state) -> None:
        world[name] = state
        LastInputDevice.Poll()

    world["xbox"] = lambda state: Send(XInputPads.NAME, state)
    world["playstation"] = lambda state: Send(JoystickPads.NAME, state)
    return world


def test_NoPadMeansKeyboard(pads):
    LastInputDevice.Poll()
    assert LastInputDevice.IsController() is False


def test_PluggedButUntouchedPadsMeanKeyboard(pads):
    for _ in range(2):
        pads["xbox"](XboxState(1))
        pads["playstation"](PlayStationState())
    assert LastInputDevice.IsController() is False


def test_AnXboxButtonPressSwitchesToController(pads):
    pads["xbox"](XboxState(1))
    pads["xbox"](XboxState(2, buttons=0x1000))
    assert LastInputDevice.IsController() is True


def test_AnXboxButtonReleaseCounts(pads):
    pads["xbox"](XboxState(1, buttons=0x1000))
    pads["xbox"](XboxState(2))
    assert LastInputDevice.IsController() is True


def test_XboxStickDriftInsideTheDeadzoneDoesNotCount(pads):
    pads["xbox"](XboxState(1))
    pads["xbox"](XboxState(2, leftX=1500))
    pads["xbox"](XboxState(3, leftX=-900))
    assert LastInputDevice.IsController() is False


@pytest.mark.parametrize("state", [XboxState(2, leftX=20000), XboxState(2, rightTrigger=200)])
def test_XboxStickOrTriggerPastTheDeadzoneCounts(pads, state):
    pads["xbox"](XboxState(1))
    pads["xbox"](state)
    assert LastInputDevice.IsController() is True


@pytest.mark.parametrize("state", [PlayStationState(buttons=0x2), PlayStationState(pov=9000),
                                   PlayStationState(leftX=60000), PlayStationState(rightTrigger=40000)])
def test_PlayStationInputSwitchesToController(pads, state):
    pads["playstation"](PlayStationState())
    pads["playstation"](state)
    assert LastInputDevice.IsController() is True


def test_PlayStationStickDriftDoesNotCount(pads):
    pads["playstation"](PlayStationState())
    pads["playstation"](PlayStationState(leftX=STICK_CENTRE + 3000))
    pads["playstation"](PlayStationState(leftX=STICK_CENTRE - 2000))
    assert LastInputDevice.IsController() is False


def test_ADriverWithAnotherCentredPovValueIsNotStuckOnController(pads):
    pads["playstation"](PlayStationState(pov=0xFFFFFFFF))
    pads["playstation"](PlayStationState(pov=0xFFFFFFFF))
    assert LastInputDevice.IsController() is False


def test_EmptySlotsAskWinmmToRescanOncePerRound(pads):
    LastInputDevice.Poll()
    assert pads["rescans"] == 1
    LastInputDevice.Poll()
    assert pads["rescans"] == 1


@pytest.mark.parametrize("idle", ["keyboardIdle", "mouseIdle"])
def test_KeyboardOrMouseAfterThePadSwitchesBack(pads, idle):
    pads["xbox"](XboxState(1))
    pads["xbox"](XboxState(2, buttons=0x1000))
    pads[idle] = 0
    assert LastInputDevice.IsController() is False
