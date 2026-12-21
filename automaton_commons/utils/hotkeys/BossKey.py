"""BossKey: BossKeyHK minimizes the game and exits the app, which stops any running macro."""

from __future__ import annotations

from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import TargetError, WinMinimize


class BossKey:
    @staticmethod
    def RegisterHotkey() -> None:
        IniValidator.MakeHotkey([
            {"name": "BossKeyHK", "default": "", "opt": "P10 T1", "func": lambda *_: BossKey.Press()}
        ])

    @staticmethod
    def Press() -> None:
        from automaton_commons.utils.lifecycle.AppBootstrap import AppBootstrap

        pid = FileHelper.GetGamePID()
        if pid:
            try:
                WinMinimize(f"ahk_pid {pid}")
            except TargetError:
                pass
        AppBootstrap.ExitApp()
