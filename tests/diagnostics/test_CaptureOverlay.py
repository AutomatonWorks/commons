import pytest

from automaton_commons.utils.config import IniValidator as IniValidatorModule
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics import DevMode as DevModeModule
from automaton_commons.utils.diagnostics.DevMode import DevMode


def _SetDev(value: int) -> None:
    SettingsCache.Write(value, DevModeModule.CONF_FILE, "Dev", "Dev")


@pytest.mark.parametrize("dev", [0, 1])
def test_TogglesWithOrWithoutDevMode(host, dev):
    _SetDev(dev)
    assert not DevMode.CaptureOverlay()
    DevMode.ToggleCaptureOverlay()
    assert DevMode.CaptureOverlay()
    DevMode.ToggleCaptureOverlay()
    assert not DevMode.CaptureOverlay()


def test_OnlyItsHotkeyIsBoundWithoutDevMode(host, monkeypatch):
    bound = []
    monkeypatch.setattr(IniValidatorModule, "Hotkey", lambda key, func, opt: bound.append(key))
    _SetDev(0)
    DevMode.RegisterHotkeys(lambda: None)
    assert bound == ["~!c"]
