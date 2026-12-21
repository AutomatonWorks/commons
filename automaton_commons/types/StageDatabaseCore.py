"""Stages of a game. The game's StageDatabase subclasses this and provides _LoadAllStages (@host),
which calls _add for each stage."""

from __future__ import annotations

from automaton_commons.types.StageEnergyCore import StageEnergyCore
from automaton_commons.utils.collections.ArrayUtils import ArrayUtils
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel

# @host: the game's StageTypeDatabase class, assigned by the game's main.
StageTypeDatabase = None


class StageDatabaseCore(StageEnergyCore):
    _instance = None
    ShowShortNames = False

    @classmethod
    def GetInstance(cls):
        """The global singleton instance of the game's StageDatabase."""
        if not cls._instance:
            cls._instance = cls()
        return cls._instance

    def __init__(self) -> None:
        self._byType = {}
        self._byName = {}
        self._LoadAllStages()

    def _LoadAllStages(self) -> None:
        raise NotImplementedError

    # =================================
    # Public accessors for Stages:
    # =================================

    def GetByTypeAndID(self, type_, stageID):
        """Stage for a StageType object and a stage ID within it, "" if the IDs are invalid."""
        if (type_.id > 0) and (stageID > 0):
            stages = self._byType.get(type_, "")
            if stages == "":
                return ""
            return stages.get(stageID, "")
        return ""

    def GetByIDs(self, typeID, stageID):
        if typeID <= 0:
            return ""
        return self.GetByTypeAndID(StageTypeDatabase.GetInstance().GetById(typeID), stageID)

    def GetByTypeID(self, typeID) -> dict:
        """dict of stageID -> Stage for all stages of that type."""
        stageTypeDB = StageTypeDatabase.GetInstance()

        type_ = stageTypeDB.GetById(typeID)
        return self._byType[type_]

    def GetAllNamesByTypeID(self, typeID) -> list[str]:
        """Stage names for a type, in the order the game lists them.
        A game shapes the order and the labels through _IsDescending and _ListLabel."""
        stages = self.GetByTypeID(typeID)

        names = []
        for stage in self._Ordered(stages, "desc" if self._IsDescending(typeID) else "asc"):
            names.append(self._ListLabel(stage))

        return names

    def GetByName(self, name: str):
        """Stage by name (list-only prefixes are stripped automatically); raises if not found."""
        cleanName = self.PlainName(name)
        if cleanName in self._byName:
            stage = self._byName[cleanName]
            return stage
            # return self._byName.get(cleanName, "")
        else:
            raise RuntimeError("No StageType with name: " + name)

    def GetByNameAndType(self, name: str, typeID):
        """Stage by name, checked against its type; raises if not found or the type differs."""
        stageTypeDB = StageTypeDatabase.GetInstance()

        type_ = stageTypeDB.GetById(typeID)
        cleanName = self.PlainName(name)
        if cleanName in self._byName:
            stage = self._byName[cleanName]
            if stage.type.id == type_.id:
                return stage
            else:
                raise RuntimeError(f"No Stage with name: {name} and type: {type_.name}")
        else:
            raise RuntimeError("No Stage with name: " + name)

    def GetIdByName(self, name: str):
        """Stage ID, or None if name is empty or the stage has no id."""
        if name != "":
            stage = self.GetByName(name)
            if (stage != "") and hasattr(stage, "id"):
                return stage.id
        return None

    def GetNameByID(self, typeID, stageID):
        """Stage name, or None if not found."""
        stageTypeDB = StageTypeDatabase.GetInstance()

        stage = self.GetByTypeAndID(stageTypeDB.GetById(typeID), stageID)
        if stage != "":
            return stage.name
        return None

    def GetDisplayNameByID(self, typeID, stageID) -> str:
        """On-screen stage label."""
        name = self.PlainName(self.GetNameByID(typeID, stageID))
        parts = name.split("\t")
        return parts[-1]

    def GetOcrNameByID(self, typeID, stageID):
        """Text to OCR-match against the on-screen card; falls back to shortName then the display name
        if ocrName isn't set. Needed because long display names wrap onto a second line on the card,
        which breaks single-line OCR matching."""
        stageTypeDB = StageTypeDatabase.GetInstance()

        stage = self.GetByTypeAndID(stageTypeDB.GetById(typeID), stageID)
        if stage == "":
            return None
        if hasattr(stage, "ocrName"):
            return stage.ocrName
        if hasattr(stage, "shortName") and (stage.shortName != ""):
            return stage.shortName
        return self.GetDisplayNameByID(typeID, stageID)

    def GetImageByIDs(self, typeID, stageID) -> str:
        """Stage image key (e.g. "Discs-001"); raises if not found."""
        stageTypeDB = StageTypeDatabase.GetInstance()

        stage = self.GetByTypeAndID(stageTypeDB.GetById(typeID), stageID)
        if stage == "":
            raise RuntimeError(f"No stage found for TypeID: {typeID} and StageID: {stageID}")
        return stage.image

    def GetOrderedIndexByID(self, typeID, stageID) -> int:
        """1-based position in the ordered GUI list for that stage."""
        names = self.GetAllNamesByTypeID(typeID)
        targetName = self.GetNameByID(typeID, stageID)
        for i, name in enumerate(names, start=1):
            cleanName = self.PlainName(name)
            if cleanName == targetName:
                return i
        return 1

    def CountByTypeID(self, typeID) -> int:
        return len(self.GetByTypeID(typeID))

    def GetGroupByID(self, typeID, stageID) -> str:
        """The stage's group header, "" when the type has no groups."""
        stage = self.GetByIDs(typeID, stageID)
        return stage.group if ((stage != "") and hasattr(stage, "group")) else ""

    def GetNotFound(self):
        """The sentinel stage used when a commission cannot be identified."""
        return self.GetByName("Unidentified Commission")

    # =========================
    # Hooks a game overrides:
    # =========================

    def PlainName(self, name: str) -> str:
        """The stage name without any list-only prefix."""
        return name

    def ExtraJson(self, stage) -> dict:
        """Extra members for this stage in the picker payload: its group header and the label the list
        shows under it. A game that sets ShowShortNames lists a stage by its shortName when it has one.
        A game adding its own fields calls super().extra_json(stage) first."""
        extra = {}
        if hasattr(stage, "group"):
            extra["group"] = stage.group
        label = stage.label if hasattr(stage, "label") else ""
        if self.ShowShortNames and hasattr(stage, "shortName") and (stage.shortName != ""):
            label = stage.shortName
        if label != "":
            extra["label"] = label
        return extra

    # =========================
    # Internal helpers
    # =========================

    def _Add(self, stage) -> None:
        if hasattr(stage, "label") and (not hasattr(stage, "name")):
            stage.name = self._FullName(stage)
        if (not hasattr(stage, "id")) or (not hasattr(stage, "type")) or (not hasattr(stage, "name")):
            raise RuntimeError("Stage must have id, type and name")

        # -------------------------
        # byType (type + id index)
        # -------------------------
        bucket = self._byType.get(stage.type, "")
        if bucket == "":
            bucket = {}
            self._byType[stage.type] = bucket

        if stage.id in bucket:
            raise RuntimeError(f"Duplicate stage for type {stage.type.name} with id {stage.id}")
        bucket[stage.id] = stage

        # -------------------------
        # byName (name index)
        # -------------------------
        if stage.name in self._byName:
            raise RuntimeError("Duplicate stage name: " + stage.name)
        self._byName[stage.name] = stage

    def _IsDescending(self, typeID) -> bool:
        return False

    def _ListLabel(self, stage) -> str:
        return stage.name

    def _FullName(self, stage) -> str:
        return f"{stage.group} ({stage.label})"

    # Stages for which this returns true are listed ahead of the rest (ZZZ: burnout stages).
    def _ListsFirst(self, stage) -> bool:
        return False

    def _Ordered(self, stages: dict, order: str) -> list:
        if not isinstance(stages, dict):
            raise TypeError("_ordered expects Map, but got: " + type(stages).__name__)

        firstIds = []
        restIds = []
        for id_, stage in stages.items():
            if self._ListsFirst(stage):
                firstIds.append(id_)
            else:
                restIds.append(id_)

        out = []
        for ids in [firstIds, restIds]:
            ordered = ArrayUtils.SortDesc(ids) if (order == "desc") else ArrayUtils.SortAsc(ids)
            for id_ in ordered:
                out.append(stages[id_])
        return out

    def ToString(self, stage) -> str | None:
        try:
            line = f"{stage.id}: "
            line += f'"{self._ListLabel(stage)}"'
            if hasattr(stage, "type"):
                line += f" - Type: [{stage.type.id}: {stage.type.name}]"
            if hasattr(stage, "shortName") and (stage.shortName != ""):
                line += f" ({stage.shortName})"
            if hasattr(stage, "image"):
                line += " - " + stage.image
            return line
        except AttributeError as e:
            Logger.Log("Error in toString for stage: " + str(e), LogLevel.ERROR)
            return None
