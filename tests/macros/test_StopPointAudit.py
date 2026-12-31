from pathlib import Path

from automaton_commons.tools.StopPointAudit import FileFindings, Findings

SRC = Path(__file__).resolve().parents[2] / "automaton_commons"
NOT_THE_MACRO = {
    "gui/GuiBridge.py:_Wait": "Qt thread",
    "screen/input/LastInputDevice.py:_PollForever": "pad poller thread",
    "screen/navigation/ScreenKeys.py:_Work": "key press worker",
    "screen/navigation/ScrollShift.py:_LocalMinimum": "pure computation",
    "tools/launcher/LauncherExe.py:_OneCompileAtATime": "exe build, no macro running",
    "utils/lifecycle/GameWatcher.py:_WaitForGame": "game watcher thread",
    "worker/Capture.py:_Loop": "capture thread, own stop",
}


def _Audit(tmp_path, source: str, exempt=()) -> list[str]:
    path = tmp_path / "loop.py"
    path.write_text(source, encoding="utf-8")
    return FileFindings(path, "loop.py", exempt)


def test_EveryPollingLoopInCommonsReachesAStopPoint():
    assert Findings(SRC, NOT_THE_MACRO) == []


def test_ScreenPollWithoutStopPointIsReported(tmp_path):
    source = "def F(px):\n    while True:\n        if px.PixelSearch():\n            return\n"
    assert len(_Audit(tmp_path, source)) == 1


def test_ClockPollWithSleepPasses(tmp_path):
    source = "def F(end):\n    while TickCount() < end:\n        Sleep(20)\n"
    assert _Audit(tmp_path, source) == []


def test_WaitIsAStopPoint(tmp_path):
    source = "def F(px):\n    while not px.Wait(100):\n        pass\n"
    assert _Audit(tmp_path, source) == []


def test_ExemptFunctionIsSkipped(tmp_path):
    source = "def F(q):\n    while True:\n        q.get()\n"
    assert _Audit(tmp_path, source, {"loop.py:F"}) == []


def test_DataLoopIsNotPolling(tmp_path):
    source = "def F(items):\n    while len(items) > 1:\n        items.pop()\n"
    assert _Audit(tmp_path, source) == []
