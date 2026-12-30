"""DevMode: the [Dev] section of the conf, switched on by its Dev key (General settings > Dev mode).
  IsEnabled()                  whether Dev is 1
  IsEnabledCached()           same through SettingsCache, for callers on a timer
  ShowConsole()                Dev is 1 and console_enabled is 1
  PerfMetrics()                Dev is 1 and PerfMetrics is 1
  FullReload()                 Dev is 1 and FullReload is 1: Reload restarts the app instead of only stopping the macros
  ToggleCaptureOverlay()      flips CaptureOverlay in the conf (CaptureOverlayHK); the status overlay picks it up on its next tick
  RegisterHotkeys(test_fn)     CaptureOverlayHK always; ShowPixelHK, TestFunctionHK and (source runs only) KeyRecorderHK only while dev mode is on
  ExtraVariation()             BETA_VARIATION while Dev is 1 and betaTestMode is 1, else 0
  CaptureOverlay()             capture_overlay is 1, with or without Dev: the status overlay and key hints show up in screenshots
"""

from __future__ import annotations

from automaton_commons.utils.config.IniFile import IniRead
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.storage import FileHelper
from automaton_gui.screens.settings.schema.IniFile import BatchIniReads

# @host: the game's conf file path, assigned by the game's main.
CONF_FILE = None


def _DevSection() -> str:
    return FileHelper.Ini.Config.Section.DEV


class DevMode:

    BETA_VARIATION = 10

    @staticmethod
    def IsEnabled() -> bool:
        return IniValidator.ValidateBool(IniRead(CONF_FILE, _DevSection(), "Dev", 0))

    @staticmethod
    def IsEnabledCached() -> bool:
        return IniValidator.ValidateBool(SettingsCache.Read(CONF_FILE, _DevSection(), "Dev", 0))

    @classmethod
    @BatchIniReads()
    def ShowConsole(cls) -> bool:
        return cls.IsEnabled() and IniValidator.ValidateBool(IniRead(CONF_FILE, _DevSection(), "console_enabled", 1))

    @classmethod
    @BatchIniReads()
    def FullReload(cls) -> bool:
        return cls.IsEnabled() and IniValidator.ValidateBool(IniRead(CONF_FILE, _DevSection(), "full_reload", 0))

    @classmethod
    def PerfMetrics(cls) -> bool:
        devOn = cls.IsEnabledCached()
        perfOn = IniValidator.ValidateBool(SettingsCache.Read(CONF_FILE, _DevSection(), "perf_metrics", 0))
        return devOn and perfOn

    @classmethod
    def ExtraVariation(cls) -> int:
        devOn = cls.IsEnabledCached()
        betaOn = IniValidator.ValidateBool(SettingsCache.Read(CONF_FILE, _DevSection(), "beta_test_mode", 0))
        return cls.BETA_VARIATION if (devOn and betaOn) else 0

    @classmethod
    def CaptureOverlay(cls) -> bool:
        return IniValidator.ValidateBool(SettingsCache.Read(CONF_FILE, _DevSection(), "capture_overlay", 0))

    @staticmethod
    def ToggleCaptureOverlay() -> None:
        captureOn = IniValidator.ValidateBool(SettingsCache.Read(CONF_FILE, _DevSection(), "capture_overlay", 0))
        SettingsCache.Write(0 if captureOn else 1, CONF_FILE, _DevSection(), "capture_overlay")

    @classmethod
    @BatchIniReads()
    def RegisterHotkeys(cls, testFunction) -> None:
        from automaton_commons.LibCommon import ShowPixelInfo
        IniValidator.MakeHotkey([
            {"name": "CaptureOverlayHK", "default": "!c", "opt": "P10 T1", "func": lambda *_: DevMode.ToggleCaptureOverlay()},
        ], _DevSection())
        if not cls.IsEnabled():
            return
        devHotkeys = [
            {"name": "ShowPixelHK", "default": "PgUp", "opt": "P0 T1", "func": lambda *_: ShowPixelInfo()},
            {"name": "TestFunctionHK", "default": "PgDn", "opt": "P0 T1", "func": lambda *_: testFunction()},
        ]
        if not FileHelper.A_IS_COMPILED:
            # the exe leaves the dev tools out
            from automaton_commons.tools.KeyRecorder import KeyRecorder
            devHotkeys.append({"name": "KeyRecorderHK", "default": "ScrollLock", "opt": "P0 T1", "func": lambda *_: KeyRecorder.Toggle()})
        IniValidator.MakeHotkey(devHotkeys, _DevSection())
