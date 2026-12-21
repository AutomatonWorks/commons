from __future__ import annotations

from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel


class StateCore:
    _instance = None

    @classmethod
    def GetInstance(cls):
        """The global singleton instance of the game's State."""
        if not cls._instance:
            cls._instance = cls()
        return cls._instance

    def __init__(self) -> None:
        self.stageTypeID = 0
        self.stageID = 0
        self.teamPreset = 0
        self.energy = 0
        self.runs = []
        self.ocrEnergy = ""
        self.interactiveAuto = False

    # =========
    # Setters
    # =========

    # amount: energy to spend (battery, Trailblaze Power)
    def SetEnergy(self, amount) -> None:
        self.energy = amount
        Logger.Log(f">> STATE - Energy set to: {self.energy}", LogLevel.DEBUG)

    # list: energy each run spends
    def SetRuns(self, runs: list) -> None:
        self.runs = runs
        Logger.Log(">> STATE - Runs set to: " + Logger.ArrayToString(self.runs), LogLevel.DEBUG)

    # amount: raw OCR-read energy
    def SetOcrEnergy(self, amount) -> None:
        self.ocrEnergy = amount
        Logger.Log(f">> STATE - OCR Energy set to: {self.ocrEnergy}", LogLevel.DEBUG)

    # flag: true when running in interactive auto mode
    def SetInteractiveAuto(self, flag) -> None:
        self.interactiveAuto = flag
        Logger.Log(">> STATE - InteractiveAuto set to: " + ("True" if flag else "False"), LogLevel.DEBUG)

    # id: StageType constant (e.g. StageType.AREA_PATROL)
    def SetStageTypeID(self, id_) -> None:
        self.stageTypeID = int(id_)
        Logger.Log(f">> STATE - StageType set to ID({self.stageTypeID})", LogLevel.DEBUG)

    # id: stage ID within the current stage type
    def SetStageID(self, id_) -> None:
        self.stageID = int(id_)
        Logger.Log(f">> STATE - Stage set to ID({self.stageID})", LogLevel.DEBUG)

    # id: Team constant (e.g. Team.YSG2)
    def SetTeamPreset(self, id_) -> None:
        self.teamPreset = int(id_)
        Logger.Log(f">> STATE - TeamPreset set to ID({self.teamPreset})", LogLevel.DEBUG)

    # =========
    # Getters
    # =========

    def GetStageTypeID(self) -> int:
        return self.stageTypeID

    def GetStageID(self) -> int:
        return self.stageID

    def GetTeamPreset(self) -> int:
        return self.teamPreset

    def GetEnergy(self):
        return self.energy

    def GetRuns(self) -> list:
        return self.runs

    def GetOcrEnergy(self):
        return self.ocrEnergy

    def IsInteractiveAuto(self) -> bool:
        return self.interactiveAuto

    # =========
    # Clearers
    # =========

    def ClearStageType(self) -> None:
        self.stageTypeID = 0
        Logger.Log(">> STATE - StageType cleared", LogLevel.DEBUG)

    def ClearStage(self) -> None:
        self.stageID = 0
        Logger.Log(">> STATE - Stage cleared", LogLevel.DEBUG)

    def ClearEnergy(self) -> None:
        self.energy = 0
        Logger.Log(">> STATE - Energy cleared", LogLevel.DEBUG)

    def ClearRuns(self) -> None:
        self.runs = []
        Logger.Log(">> STATE - Runs cleared", LogLevel.DEBUG)

    def ClearOcrEnergy(self) -> None:
        self.ocrEnergy = ""
        Logger.Log(">> STATE - OCR Energy cleared", LogLevel.DEBUG)

    # =========
    # Hooks a game overrides to persist its own fields in the .sav [State] section
    # =========

    # fields: dict of the [State] keys, written back in one go after this returns.
    def SaveExtra(self, fields: dict) -> None:
        pass

    def LoadExtra(self, savIniFile: str) -> None:
        pass
