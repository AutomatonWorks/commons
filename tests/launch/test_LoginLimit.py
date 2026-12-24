import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.utils.login import LoginCore as module
from automaton_commons.utils.login.LoginCore import LoginCore


class Login(LoginCore):
    LOGIN_NOTICE = "area"


@pytest.mark.parametrize(("banner", "limited"), [
    ("Too many requests. Please", True),
    ("-equests. Please refresh the page", True),
    ("Account or password error", False),
    ("", False),
])
def test_AnyPartOfTheScrollingBannerTellsTheLoginLimit(monkeypatch, banner, limited):
    monkeypatch.setattr(module.LibOCR, "FromArea", staticmethod(lambda *args: SimpleNamespace(text=banner)))
    assert Login.IsLoginLimited() is limited


def test_AnUnreadableBannerIsNoLimit(monkeypatch):
    monkeypatch.setattr(module.LibOCR, "FromArea", staticmethod(lambda *args: None))
    assert Login.IsLoginLimited() is False


def test_AGameWithoutAKnownNoticeNeverReadsOne(monkeypatch):
    monkeypatch.setattr(module.LibOCR, "FromArea", staticmethod(lambda *args: pytest.fail("read the screen")))
    assert LoginCore.IsLoginLimited() is False
