import os
import re
import sys
import threading
import zipfile

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)


from HostStubs import App  # noqa: E402

from automaton_commons.utils.diagnostics import Logger as LoggerModule  # noqa: E402
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel, LogRotation  # noqa: E402
from automaton_commons.utils.storage.FileHelper import FileHelper  # noqa: E402

LINE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} \[(.{7})\] (.*)$")


def LogLines() -> list[str]:
    with open(FileHelper.GetLogFileLocation(), encoding="utf-8") as file:
        return file.read().splitlines()


def test_LineFormatAndLevelFilter(host, monkeypatch):
    monkeypatch.setattr(LoggerModule, "LOG_LEVEL", LogLevel.INFO)
    Logger.Log("hidden", LogLevel.DEBUG)
    Logger.Log("shown", LogLevel.INFO)
    Logger.Log(["a", 1], LogLevel.WARN)
    Logger.Log({"k": [1, 2]}, LogLevel.ERROR)
    Logger.CloseLog()
    matches = [LINE.match(line) for line in LogLines()]
    assert all(matches)
    assert [(m[1], m[2]) for m in matches] == [("INFO   ", "shown"), ("WARNING", "[a, 1]"), ("ERROR  ", "{k: [1, 2]}")]


def test_LogExceptionWritesTheTraceback(host):
    try:
        raise ValueError("boom")
    except ValueError as error:
        Logger.LogException(error)
    Logger.CloseLog()
    text = "\n".join(LogLines())
    assert "[ERROR  ] Unhandled ValueError: boom" in text
    assert "Traceback (most recent call last)" in text


def test_ThreadsNeverInterleaveLines(host):
    def Worker(index: int) -> None:
        for line in range(50):
            Logger.Log(f"thread {index} line {line}", LogLevel.INFO)

    threads = [threading.Thread(target=Worker, args=(index,)) for index in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    Logger.CloseLog()
    lines = LogLines()
    assert len(lines) == 200
    assert all(LINE.match(line) for line in lines)


def test_RotationZipsTheLogAndStartsANewOne(host, monkeypatch):
    monkeypatch.setattr(LogRotation, "LOG_SIZE_MB", 1)
    with open(FileHelper.GetLogFileLocation(), "w", encoding="utf-8") as file:
        file.write("x" * (1024 * 1024 + 10))
    Logger.LogRotate()
    Logger.CloseLog()
    archive = FileHelper.GetLogZipLocation(1)
    assert os.path.exists(archive)
    with zipfile.ZipFile(archive) as zipped:
        assert zipped.namelist() == [f"{App.name}.log"]
    lines = LogLines()
    assert len(lines) == 0
