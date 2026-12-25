"""GameCore: how every game ends a run. A game's Game extends this class, sets REPORT and opens its own end screen."""

from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage.FileHelper import FileHelper


class GameCore:
    # the game's GlobalReport
    REPORT = None

    @classmethod
    def EndScreen(cls, status="completed") -> None:
        Logger.Log("+=+=+ EndScreen +=+=+", LogLevel.DEBUG)
        if RemoteRuns.IsFollowed():
            Logger.Log("The queue goes on in this game: no end screen", LogLevel.DEBUG)
            cls.PrepareNextStep()
        else:
            screenName = cls.OpenEndScreen()
            Logger.Log(f"Ending the Macro in the {screenName}.", LogLevel.DEBUG)
        FileHelper.WriteEndStatus(cls.REPORT.EndStatus(status))

    # Must be implemented: opens the screen the user chose and returns its name for the log.
    @classmethod
    def OpenEndScreen(cls) -> str:
        raise RuntimeError("Game.OpenEndScreen is not implemented")

    # What the queue's next step in this same game needs, nothing by default.
    @classmethod
    def PrepareNextStep(cls) -> None:
        pass
