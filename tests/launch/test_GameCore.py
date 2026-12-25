"""The end of a run: the end screen stays shut when the queue goes on in the same game, its status is always written."""

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.utils.launch import GameCore as module
from automaton_commons.utils.launch.GameCore import GameCore


class FakeReport:
    @staticmethod
    def EndStatus(status: str) -> str:
        return f"reported {status}"


@pytest.mark.parametrize(("isFollowed", "step"), [(False, "opened"), (True, "prepared")])
def test_TheEndScreenOpensOnlyWhenTheQueueLeavesTheGame(monkeypatch, isFollowed, step):
    done = []

    class Game(GameCore):
        REPORT = FakeReport

        @classmethod
        def OpenEndScreen(cls) -> str:
            done.append("opened")
            return "Bag"

        @classmethod
        def PrepareNextStep(cls) -> None:
            done.append("prepared")

    monkeypatch.setattr(module.Logger, "Log", lambda *_args: None)
    monkeypatch.setattr(module.RemoteRuns, "IsFollowed", lambda: isFollowed)
    monkeypatch.setattr(module.FileHelper, "WriteEndStatus", done.append)
    Game.EndScreen("error")
    assert done == [step, "reported error"]


def test_AGameWithoutItsEndScreenFailsLoudly(monkeypatch):
    monkeypatch.setattr(module.Logger, "Log", lambda *_args: None)
    monkeypatch.setattr(module.RemoteRuns, "IsFollowed", lambda: False)
    with pytest.raises(RuntimeError, match="OpenEndScreen"):
        GameCore.EndScreen()
