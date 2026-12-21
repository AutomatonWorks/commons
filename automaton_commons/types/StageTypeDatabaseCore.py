"""Stage types of a game. The game's StageTypeDatabase subclasses this and provides _LoadAllStageTypes
(@host), which calls _add for each type."""

from __future__ import annotations

from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel


class StageTypeDatabaseCore:
    _instance = None

    @classmethod
    def GetInstance(cls):
        """The global singleton instance of the game's StageTypeDatabase."""
        if not cls._instance:
            cls._instance = cls()
        return cls._instance

    def __init__(self) -> None:
        self._byId = {}
        self._byName = {}
        self._LoadAllStageTypes()

    def _LoadAllStageTypes(self) -> None:
        raise NotImplementedError

    # =================================
    # Public accessors for StageTypes:
    # =================================

    def GetAll(self) -> list:
        return list(self._byId.values())

    def GetById(self, typeID):
        """StageType for a StageType constant (e.g. StageType.AREA_PATROL); raises if not found."""
        if typeID in self._byId:
            return self._byId[typeID]
        raise RuntimeError(f"No StageType with ID: {typeID}")

    def GetAllNames(self) -> list[str]:
        return [stageType.name for stageType in self._byId.values()]

    def GetByName(self, name: str):
        """StageType for a name (e.g. "Area Patrol"); raises if not found."""
        if name in self._byName:
            return self._byName[name]
        raise RuntimeError("No StageType with name: " + name)

    def GetIdByName(self, name: str):
        """Stage type ID, or None if name is empty."""
        if name != "":
            stageType = self.GetByName(name)
            if (stageType != "") and hasattr(stageType, "id"):
                return stageType.id
        return None

    def GetNameByID(self, typeID) -> str:
        return self.GetById(typeID).name

    def count(self) -> int:
        return len(self._byId)

    # =========================
    # Hook a game overrides:
    # =========================

    def ExtraJson(self, typeEntry) -> dict:
        """Extra members for this type in the picker payload."""
        return {}

    def PresetAllowed(self, typeID) -> bool:
        """True when the preset run can farm this type; the preset pickers hide the others."""
        return True

    # =========================
    # Internal helpers
    # =========================

    def _Add(self, stage) -> None:
        if (not hasattr(stage, "id")) or (not hasattr(stage, "name")):
            raise RuntimeError("Stage must have id and name")
        # -------------------------
        # byID (id index)
        # -------------------------
        if stage.id in self._byId:
            raise RuntimeError(f"Duplicate stage ID: {stage.id}")
        self._byId[stage.id] = stage

        # -------------------------
        # byName (name index)
        # -------------------------
        if stage.name in self._byName:
            raise RuntimeError("Duplicate stage name: " + stage.name)
        self._byName[stage.name] = stage

    def ToString(self, stage) -> str | None:
        try:
            line = f"{stage.id}: "
            line += f'"{stage.name}"'
            return line
        except AttributeError as e:
            Logger.Log("Error in toString for stage type: " + str(e), LogLevel.ERROR)
            return None
