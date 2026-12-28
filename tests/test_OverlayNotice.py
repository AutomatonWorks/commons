"""The centered notice: how long it stays, what a card grows by, and its fade in and time bar."""

import pytest
from HostStubs import App, Ini
from PySide6.QtGui import QColor, QPixmap

from automaton_commons.gui.overlay import OverlayNotice as OverlayNoticeModule
from automaton_commons.gui.overlay.NoticeCard import NoticeCard, NoticeCardLayout, NoticeEvent, NoticeInfo
from automaton_commons.gui.overlay.OverlayNotice import OverlayNotice
from automaton_commons.gui.overlay.OverlayWindow import OverlayWindow
from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.i18n import Locale
from automaton_commons.i18n.LangCommons_en import LangCommons_en
from automaton_commons.utils.diagnostics.DevMode import DevMode
from automaton_commons.utils.storage import FileHelper as FileHelperModule

GAME = (100, 50, 1920, 1080)
X2 = NoticeEvent("Advanced Bounty: Area Patrol", "x2", "ends in 3 days")


@pytest.fixture
def clock(qapp, monkeypatch):
    """The notice without the strip; clock["now"] is the time in ms."""
    now = {"now": 1000}
    monkeypatch.setattr(OverlayNoticeModule, "TickCount", lambda: now["now"])
    monkeypatch.setattr(FileHelperModule, "App", App)
    monkeypatch.setattr(FileHelperModule, "Ini", Ini)
    monkeypatch.setattr(Locale, "Lang_en", LangCommons_en)
    monkeypatch.setattr(DevMode, "CaptureOverlay", staticmethod(lambda: False))
    monkeypatch.setattr(OverlayWindow, "SetDisplayAffinity", staticmethod(lambda window, affinity: None))
    yield now
    OverlayNotice.Dismiss()
    OverlayNotice.window = OverlayNotice._key = OverlayNotice._timeBar = OverlayNotice._frames = None


def Card(**changes):
    fields = {"title": "PRESET STAGE", "name": "Words and Weapons", "typeName": "Area Patrol", "badge": "", "image": "",
              "portraits": (), "infos": (NoticeInfo("Account", "Main"),), "events": ()}
    return NoticeCard(**{**fields, **changes})


def Layout(scale=1, **changes):
    return NoticeCardLayout.Build(Card(**changes), scale)


def Texts(layout):
    return [control.value for control in layout.window.texts if control.value != ""]


def test_ACardLeavesAfterItsTime(clock):
    OverlayNotice.ShowCard(Card())
    OverlayNotice.Update(*GAME, 1)
    assert OverlayNotice._visible
    clock["now"] += OverlayNotice.TTL_MS
    OverlayNotice.Update(*GAME, 1)
    assert not OverlayNotice._visible
    assert not OverlayNotice._frames.isActive()


def test_TheSameNoticeShownAgainGetsItsFullTimeAndStillLeaves(clock):
    for _ in range(2):
        OverlayNotice.Show("Remember!")
        OverlayNotice.Update(*GAME, 1)
        clock["now"] += OverlayNotice.TTL_MS - 1
        OverlayNotice.Update(*GAME, 1)
        assert OverlayNotice._visible
    clock["now"] += 1
    OverlayNotice.Update(*GAME, 1)
    assert not OverlayNotice._visible


def test_ACardFadesInAndItsBarRunsDown(clock):
    OverlayNotice.ShowCard(Card())
    OverlayNotice.Update(*GAME, 1)
    assert OverlayNotice.window.windowOpacity() == 0
    clock["now"] += OverlayNotice.TTL_MS // 2
    OverlayNotice._Animate()
    assert OverlayNotice.window.windowOpacity() == pytest.approx(StatusOverlay.OPACITY / 255, abs=0.01)
    assert OverlayNotice._timeBar.w == round(OverlayNotice._width / 2)


def test_ATextAfterACardHasNoTimeBar(clock):
    OverlayNotice.ShowCard(Card())
    OverlayNotice.Update(*GAME, 1)
    OverlayNotice.Show("Remember!")
    OverlayNotice.Update(*GAME, 1)
    assert not OverlayNotice._frames.isActive()
    assert OverlayNotice.window.windowOpacity() == pytest.approx(StatusOverlay.OPACITY / 255, abs=0.01)


def test_TheEventAreaGrowsByRowAndIsGoneWithoutEvents(clock):
    none, one, three = (Layout(events=(X2,) * count).height for count in (0, 1, 3))
    assert one - none == NoticeCardLayout.EVENT_HEIGHT + (2 * NoticeCardLayout.EVENT_PAD)
    assert three - one == 2 * NoticeCardLayout.EVENT_HEIGHT


def test_EventsPastTheLimitAreCounted(clock):
    events = tuple(NoticeEvent(f"Event {number}") for number in range(6))
    texts = Texts(Layout(events=events))
    assert [text for text in texts if text.startswith("Event")] == ["Event 0", "Event 1", "Event 2"]
    assert "+3 more" in texts


@pytest.mark.parametrize("scale", [2 / 3, 1, 4 / 3, 2])
def test_EverythingStaysInsideTheCard(clock, scale):
    infos = (NoticeInfo("Account", "A rather long account name"), NoticeInfo("Coffee", "80"),
             NoticeInfo("Afterwards", "Hollow Zero, Outposts"), NoticeInfo("After Outposts", "Shutdown computer", True))
    layout = Layout(scale, name="A stage name that is quite a bit longer than usual", badge="x2", infos=infos,
                    events=(X2, NoticeEvent("New patch out", warning=True)))
    for control in layout.window.texts:
        assert control.x >= 0
        assert control.x + control.w <= layout.width, control.value
        assert control.y + control.h <= layout.height, control.value


def test_AMissingPictureIsLeftOut(clock, tmp_path):
    picture = QPixmap(36, 15)
    picture.fill(QColor("red"))
    picture.save(str(tmp_path / "stage.png"))
    assert len(Layout(image=str(tmp_path / "stage.png")).window.images) == 1
    assert Layout(image=str(tmp_path / "gone.png")).window.images == []
