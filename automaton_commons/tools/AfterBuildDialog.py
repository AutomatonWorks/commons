"""AfterBuildDialog: after a successful build, offers to run the exe or open its folder.

The [Dev] compile_skip_prompt key of the game's conf turns it off; "Do not ask again" sets it.
"""

from __future__ import annotations

import os
from pathlib import Path

from automaton_commons.utils.config.IniFile import IniRead, IniWrite

SKIP_SECTION = "Dev"
SKIP_KEY = "compile_skip_prompt"


def _Skipped(conf: Path) -> bool:
    return IniRead(conf, SKIP_SECTION, SKIP_KEY, "0") == "1"


def _Ask(name: str, exe: Path, duration: str) -> str:
    from PySide6.QtWidgets import QApplication, QMessageBox

    app = QApplication.instance() or QApplication([])
    box = QMessageBox()
    box.setWindowTitle("Build Success")
    box.setIcon(QMessageBox.Icon.Information)
    box.setText(f"Build successfully completed in {duration}.")
    box.setInformativeText(f"Output:\n{exe}")
    choices = {
        box.addButton(f"Run {name}", QMessageBox.ButtonRole.AcceptRole): "run",
        box.addButton("Do not ask again", QMessageBox.ButtonRole.ActionRole): "skip",
        box.addButton("Open folder", QMessageBox.ButtonRole.ActionRole): "folder",
        box.addButton("Exit", QMessageBox.ButtonRole.RejectRole): "exit",
    }
    box.setDefaultButton(next(iter(choices)))
    box.exec()
    app.processEvents()
    return choices.get(box.clickedButton(), "exit")


def OfferAfterBuild(name: str, exe: Path, conf: Path, duration: str) -> None:
    if _Skipped(conf):
        return
    choice = _Ask(name, exe, duration)
    if choice == "run":
        # ShellExecute, so the exe's UAC manifest gets its prompt
        os.startfile(exe, cwd=exe.parent)
    elif choice == "skip":
        IniWrite("1", conf, SKIP_SECTION, SKIP_KEY)
    elif choice == "folder":
        os.startfile(exe.parent)
