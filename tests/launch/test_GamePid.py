import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.utils.config.IniFile import IniWrite  # noqa: E402
from automaton_commons.utils.storage import FileHelper as FileHelperModule  # noqa: E402
from automaton_commons.utils.storage.FileHelper import FileHelper  # noqa: E402


@pytest.fixture
def processes(host, monkeypatch):
    state = {"running": {}, "snapshots": 0, "now": 10_000}

    def ProcessExist(name):
        state["snapshots"] += 1
        for pid, exe in state["running"].items():
            if exe.lower() == name.lower():
                return pid
        return 0

    monkeypatch.setattr(FileHelperModule, "ProcessExist", ProcessExist)
    monkeypatch.setattr(FileHelperModule, "ProcessImagePath",
                        lambda pid: ("C:\\Games\\" + state["running"][pid]) if (pid in state["running"]) else "")
    monkeypatch.setattr(FileHelperModule, "TickCount", lambda: state["now"])
    monkeypatch.setattr(FileHelper, "_gamePid", {"exes": (), "pid": 0, "checkedAt": -FileHelper.GAME_PID_RECHECK_MS})
    IniWrite("C:\\Games\\Game.exe", FileHelper.GetConfFileLocation(), "General", "game_exe")
    return state


def test_ARunningGameIsFoundWithOneSnapshot(processes):
    processes["running"] = {42: "Game.exe"}
    assert FileHelper.GetGamePID() == 42
    assert FileHelper.GetGamePID() == 42
    assert processes["snapshots"] == 1


def test_AClosedGameIsNoticedAtOnce(processes):
    processes["running"] = {42: "Game.exe"}
    assert FileHelper.GetGamePID() == 42
    processes["running"] = {}
    assert FileHelper.GetGamePID() == 0


def test_NotRunningIsRecheckedOncePerInterval(processes):
    assert FileHelper.GetGamePID() == 0
    processes["running"] = {42: "Game.exe"}
    assert FileHelper.GetGamePID() == 0
    processes["now"] += FileHelper.GAME_PID_RECHECK_MS
    assert FileHelper.GetGamePID() == 42


def test_APidReusedByAnotherProgramIsNotTheGame(processes):
    processes["running"] = {42: "Game.exe"}
    assert FileHelper.GetGamePID() == 42
    processes["running"] = {42: "notepad.exe", 77: "Game.exe"}
    assert FileHelper.GetGamePID() == 77


def test_AGameThatKnowsItsExecutableIgnoresThePickedLauncher(processes, monkeypatch):
    monkeypatch.setattr(FileHelperModule.App, "gameExecutable", "Client-Shipping.exe")
    IniWrite("C:\\Games\\Launcher.exe", FileHelper.GetConfFileLocation(), "General", "game_exe")
    processes["running"] = {42: "Launcher.exe"}
    assert FileHelper.GetGamePID() == 0
    processes["now"] += FileHelper.GAME_PID_RECHECK_MS
    processes["running"] = {42: "Launcher.exe", 77: "Client-Shipping.exe"}
    assert FileHelper.GetGamePID() == 77
