import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons import LibCommon


@pytest.fixture
def capture(host, monkeypatch):
    messages = []
    monkeypatch.setattr(LibCommon.Logger, "Log", lambda message, level: messages.append(message))
    monkeypatch.setattr(LibCommon.ScreenSnapshot.ScreenSnapshot, "PixelGetColor", lambda x, y: 0x313131)

    def Sample(size, point):
        monkeypatch.setattr(LibCommon.LibScreen, "GetGameClientSize", lambda: size)
        monkeypatch.setattr(LibCommon, "MouseGetPos", lambda: point)
        LibCommon.ShowPixelInfo()
        return messages[-1]

    return Sample


def test_Ultrawide(capture):
    message = capture((3440, 1440), (2162, 151))
    assert 'PixelDef("0x313131", Position.C, AspectRatio.U, "__changeMe__.VAR_NAME"' in message
    assert "Resolution.QHD: [2162, 151, Offset.NONE]," in message
    assert "Resolution.WQXGA: [2162, 151, Offset.NONE]," in message
    assert "Resolution.WUXGA: [1612, 113, Offset.NONE]," in message
    assert "Resolution.FHD: [1612, 113, Offset.NONE]," in message
    assert "Position.L = 1622, Position.R = 1602" in message
    assert message.endswith("})\nVAR_NAME.wait(3000)\nclick(VAR_NAME, 500)\n")


@pytest.mark.parametrize("size,point", [
    ((1920, 1080), (960, 540)),
    ((1920, 1200), (960, 600)),
    ((2560, 1440), (1280, 720)),
    ((2560, 1600), (1280, 800)),
    ((3840, 2160), (1920, 1080)),
])
def test_StandardCenter(capture, size, point):
    message = capture(size, point)
    assert "Position.C, AspectRatio.W" in message
    assert "Resolution.FHD: [960, 540," in message
    assert "Resolution.WUXGA: [960, 600," in message
    assert "Resolution.QHD: [1280, 720," in message
    assert "Resolution.WQXGA: [1280, 800," in message


@pytest.mark.parametrize("x,position,scaled", [
    (120, "L", 160),
    (1280, "C", 1720),
    (2440, "R", 3280),
])
def test_MouseThirdSelectsAnchor(capture, x, position, scaled):
    message = capture((2560, 1080), (x, 60))
    assert f"Position.{position}, AspectRatio.U" in message
    assert f"Resolution.FHD: [{x}, 60," in message
    assert f"Resolution.QHD: [{scaled}, 80," in message


def test_TopHud(capture):
    assert "Resolution.WQXGA: [160, 80," in capture((1920, 1200), (120, 60))
    assert "Resolution.QHD: [160, 199," in capture((2560, 1600), (160, 199))
    assert "Resolution.WQXGA: [160, 280," in capture((1920, 1080), (120, 150))


def test_UnknownSize(capture):
    assert capture((1366, 768), (325, 182)).count("[325, 182, Offset.NONE]") == 4
