from __future__ import annotations

from pathlib import Path

from automaton_commons.utils.config.IniFile import IniRead
from automaton_commons.utils.lifecycle.FirstRun import FirstRun
from automaton_commons.utils.storage.FileHelper import FileHelper


def test_FirstRunAppliesTheStagedFiles(host, tmp_path):
    staged = tmp_path / "staged"
    staged.mkdir()
    (staged / "c.conf").write_text("[General]\ngame_exe=C:/game.exe\n", encoding="utf-8")
    (staged / "a.ini").write_text("[Account0]\nmail=a@b.c\n", encoding="utf-8")
    FirstRun.Apply({"conf": str(staged / "c.conf"), "accounts": str(staged / "a.ini"), "backup": ""})
    assert IniRead(FileHelper.GetConfFileLocation(), "General", "game_exe") == "C:/game.exe"
    assert IniRead(FileHelper.GetConfFileLocation(), "General", "setup_done") == "1"
    assert IniRead(FileHelper.GetAccountFileLocation(), "Account0", "mail") == "a@b.c"
    assert FirstRun.IsDone()
    assert not Path(staged).exists()
