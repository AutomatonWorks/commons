import sys
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtGui import QImage

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.utils.login import AccountCheckCore as module
from automaton_commons.utils.login.AccountCheckCore import AccountCheckCore


class Check(AccountCheckCore):
    TRANSFORMS = ({"scale": 1}, {"scale": 2}, {"scale": 3})
    READ_MS = QUIET_READ_MS = REREAD_PAUSE_MS = 0


MINE, OTHER, MISREAD, MISREAD_AGAIN = "1234567890", "1234567891", "1234561890", "1234361890"


@pytest.fixture(autouse=True)
def savedUids(monkeypatch):
    slots = {MINE: "1", OTHER: "2"}
    monkeypatch.setattr(module.LastLogin, "SlotOf", staticmethod(lambda uid: slots.get(uid, "")))


@pytest.mark.parametrize("texts,uid", [
    (["UID: 1234567890", "UiD:1234567890"], "1234567890"),
    (["UID: 1234567890", "UID: 1234567390", "UID: 123 456 7890"], "1234567890"),
    (["UID: 700000001", "UID: 700000001"], "700000001"),
    (["UID: 1234567890.", "UID: 1234567890"], "1234567890"),
    (["S12345678_D123456", "S12345678_D123456"], None),
    (["UID: 1234567890"], None),
    (["UID: 1234567890", "UID: 1234567390"], None),
    (["12345", "12345"], None),
    ([], None),
])
def test_AUidCountsOnlyWhenTwoReadsAgree(monkeypatch, texts, uid):
    left = list(texts)
    area = SimpleNamespace(GetTopLeftCoords=lambda: (10, 20), GetBottomRightCoords=lambda: (110, 40))
    monkeypatch.setattr(Check, "UID_AREA", SimpleNamespace(Require=lambda: area))
    monkeypatch.setattr(module.LibOCR, "Scan",
                        staticmethod(lambda *_: SimpleNamespace(text=left.pop(0)) if left else ""))
    assert Check.ReadUid(0) == uid


@pytest.mark.parametrize("entered,formShown,uid", [(True, False, "1234567890"), (False, True, ""), (False, False, None)])
def test_OnlyARecognizedLoginFormCountsAsLoggedOut(monkeypatch, entered, formShown, uid):
    calls = []
    monkeypatch.setattr(Check, "LAUNCHER", SimpleNamespace(EnterGame=lambda: entered))
    monkeypatch.setattr(Check, "LOGIN", SimpleNamespace(LoginBox=lambda: "form", IsShown=lambda *_: formShown))
    monkeypatch.setattr(module.ModsToggle, "Begin", classmethod(lambda cls: calls.append("mods off")))
    monkeypatch.setattr(Check, "ReadUid", classmethod(lambda cls, _ms: calls.append("read") or "1234567890"))
    assert Check.CurrentUid() == uid
    assert calls == (["mods off", "read"] if entered else [])


@pytest.mark.parametrize("inWorld,uid", [(True, "1234567890"), (False, None)])
def test_TheSwitcherLooksForTheWorldOnce(monkeypatch, inWorld, uid):
    looks = []
    monkeypatch.setattr(Check, "LOGIN", SimpleNamespace(InGameScreen=lambda: "world"))
    monkeypatch.setattr(module, "IsInScreen", lambda *look: looks.append(look) or inWorld)
    monkeypatch.setattr(Check, "_ReadOnce", classmethod(lambda cls: "1234567890"))
    assert Check.SeenUid() == uid
    assert looks == [("world", 1)]


@pytest.mark.parametrize("hasQuietScreen,quietRead,uid,steps", [
    (True, "1234567890", "1234567890", ["enter", "read", "picture", "menu", "read", "enter"]),
    (True, None, None, ["enter", "read", "picture", "menu", "read", "enter"]),
    (False, None, None, ["enter", "read", "picture", "menu"]),
])
def test_AnUnreadUidIsPicturedAndTriedAgainInAQuietScreen(monkeypatch, hasQuietScreen, quietRead, uid, steps):
    calls, reads = [], [None, quietRead]
    monkeypatch.setattr(module.Logger, "Log", lambda *_: None)
    monkeypatch.setattr(Check, "LAUNCHER", SimpleNamespace(EnterGame=lambda: calls.append("enter") or True))
    monkeypatch.setattr(module.ModsToggle, "Begin", classmethod(lambda cls: None))
    monkeypatch.setattr(Check, "ReadUid", classmethod(lambda cls, _ms: calls.append("read") or reads.pop(0)))
    monkeypatch.setattr(Check, "_KeepPicture", classmethod(lambda cls, *_: calls.append("picture")))
    monkeypatch.setattr(Check, "OpenQuietScreen", classmethod(lambda cls: calls.append("menu") or hasQuietScreen))
    assert Check.CurrentUid() == uid
    assert calls == steps


@pytest.mark.parametrize("reads,uid,pictures", [
    ([MINE], MINE, []),
    ([OTHER], OTHER, []),
    ([MISREAD, MINE], MINE, [Check.UNKNOWN_PICTURE]),
    ([MISREAD, MISREAD], MISREAD, [Check.UNKNOWN_PICTURE]),
    ([MISREAD, None, MINE], MINE, [Check.UNKNOWN_PICTURE]),
    ([MISREAD, MISREAD_AGAIN, MISREAD_AGAIN], MISREAD_AGAIN, [Check.UNKNOWN_PICTURE]),
    ([MISREAD, MISREAD_AGAIN, MISREAD, MISREAD_AGAIN, None], None, [Check.UNKNOWN_PICTURE, Check.PICTURE]),
])
def test_AUidInNoSlotIsPicturedAndHasToBeReadTwice(monkeypatch, reads, uid, pictures):
    left, kept = list(reads), []
    monkeypatch.setattr(module.Logger, "Log", lambda *_: None)
    monkeypatch.setattr(Check, "LAUNCHER", SimpleNamespace(EnterGame=lambda: True))
    monkeypatch.setattr(module.ModsToggle, "Begin", classmethod(lambda cls: None))
    monkeypatch.setattr(Check, "ReadUid", classmethod(lambda cls, _ms: left.pop(0)))
    monkeypatch.setattr(Check, "OpenQuietScreen", classmethod(lambda cls: True))
    monkeypatch.setattr(Check, "_KeepPicture", classmethod(lambda cls, name, _reason: kept.append(name)))
    assert Check.CurrentUid() == uid
    assert kept == pictures
    assert left == []


def test_ThePictureOfAnUnreadUidGoesNextToTheLog(monkeypatch, tmp_path):
    area = SimpleNamespace(GetTopLeftCoords=lambda: (10, 20), GetBottomRightCoords=lambda: (13, 21))
    pixels = np.zeros((2, 4, 4), dtype=np.uint8)
    pixels[1, 3] = (10, 20, 30, 0)
    monkeypatch.setattr(Check, "UID_AREA", SimpleNamespace(Require=lambda: area))
    monkeypatch.setattr(module.ScreenSnapshot, "LiveArea",
                        classmethod(lambda cls, *_: SimpleNamespace(pixels=pixels, width=4, height=2)))
    monkeypatch.setattr(module.FileHelper, "GetLogFileLocation", classmethod(lambda cls: str(tmp_path / "Game.log")))
    monkeypatch.setattr(module.Logger, "Log", lambda *_: None)
    Check._KeepPicture(Check.PICTURE, "No UID read in game")
    saved = QImage(str(tmp_path / Check.PICTURE))
    assert (saved.width(), saved.height()) == (4, 2)
    assert saved.pixelColor(3, 1).getRgb()[:3] == (30, 20, 10)
