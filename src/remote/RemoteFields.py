"""The kinds of account field the manager may read and write. Each one turns a JSON value into the account
keys it writes and refuses anything else, so a value never reaches the file the way it arrived."""

from __future__ import annotations

from automaton_gui.screens.SettingsSchema import Setting, SettingType

# Squad preset slots the team settings offer (NewTeamPrompt.PRESET_MAX)
SLOT_MIN = 1
SLOT_MAX = 20
MINDSCAPE_MIN = 0
MINDSCAPE_MAX = 6


class InvalidValue(Exception):
    pass


def IsInt(value) -> bool:
    return isinstance(value, int) and (not isinstance(value, bool))


def _IniInt(text: str | None, fallback: int) -> int:
    try:
        return int(text)
    except (TypeError, ValueError):
        return fallback


def _Exact(value, keys: set[str]) -> dict:
    if (not isinstance(value, dict)) or (set(value) != keys):
        raise InvalidValue
    for key in keys:
        if not IsInt(value[key]):
            raise InvalidValue
    return value


class SettingField:
    """A bool, number or choice of the game's account form."""

    def __init__(self, setting: Setting) -> None:
        self.setting = setting
        self.key = setting.key

    def Describe(self) -> dict:
        s = self.setting
        out = {"key": s.key, "type": s.type, "label": s.label, "default": self._Typed(s.default)}
        if s.help:
            out["help"] = s.help
        if s.type == SettingType.NUMBER:
            out["min"] = s.min
            out["max"] = s.max
        if s.type == SettingType.CHOICE:
            out["choices"] = [{"value": value, "label": label} for value, label in zip(s.values, s.labels)]
        if s.disabledBy:
            out["disabled_by"] = s.disabledBy
        if s.shownWhen:
            out["shown_when"] = list(s.shownWhen)
        return out

    def Current(self, values: dict[str, str]):
        text = values.get(self.key.casefold())
        if text is None:
            return self._Typed(self.setting.default)
        return self._Typed(text)

    def Updates(self, value) -> dict[str, str]:
        s = self.setting
        if s.type == SettingType.BOOL:
            if isinstance(value, bool) or (IsInt(value) and (value in (0, 1))):
                return {s.key: "1" if value else "0"}
            raise InvalidValue
        if s.type == SettingType.NUMBER:
            tooLow = (s.min is not None) and IsInt(value) and (value < s.min)
            tooHigh = (s.max is not None) and IsInt(value) and (value > s.max)
            if (not IsInt(value)) or tooLow or tooHigh:
                raise InvalidValue
            return {s.key: str(value)}
        for choice in s.values:
            if (type(choice) is type(value)) and (choice == value):
                return {s.key: str(choice)}
        raise InvalidValue

    def _Typed(self, raw):
        s = self.setting
        if s.type == SettingType.BOOL:
            return _IniInt(str(raw), 0) == 1
        if s.type == SettingType.NUMBER:
            return _IniInt(str(raw), _IniInt(str(s.default), 0))
        for choice in s.values:
            if str(choice) == str(raw):
                return choice
        return raw


class Catalog:
    """The game's stage types and stages, by id."""

    def __init__(self, raw: dict) -> None:
        self.raw = raw
        self._stages = {entry["id"]: {stage["id"] for stage in entry["stages"]} for entry in raw.get("types", [])}

    def Has(self, typeID: int, stageID: int) -> bool:
        return stageID in self._stages.get(typeID, set())


class PresetStageField:
    """The stage the preset launch modes farm: {"type": id, "stage": id}, or null for none."""

    key = "preset_stage"

    def __init__(self, typeKey: str, stageKey: str, catalog: Catalog, label: str) -> None:
        self.typeKey = typeKey
        self.stageKey = stageKey
        self.catalog = catalog
        self.label = label

    def Describe(self) -> dict:
        return {"key": self.key, "type": "stage", "label": self.label, "default": None}

    def Current(self, values: dict[str, str]):
        typeID = _IniInt(values.get(self.typeKey.casefold()), 0)
        stageID = _IniInt(values.get(self.stageKey.casefold()), 0)
        if not self.catalog.Has(typeID, stageID):
            return None
        return {"type": typeID, "stage": stageID}

    def Updates(self, value) -> dict[str, str]:
        if value is None:
            return {self.typeKey: "0", self.stageKey: "0"}
        value = _Exact(value, {"type", "stage"})
        if not self.catalog.Has(value["type"], value["stage"]):
            raise InvalidValue
        return {self.typeKey: str(value["type"]), self.stageKey: str(value["stage"])}


class StageTeamsField:
    """The team each stage plays with: [{"type": id, "stage": id, "team": id}], stored as type-stage:team,..."""

    key = "stage_teams"

    def __init__(self, iniKey: str, teamIDs: list[int], catalog: Catalog, label: str) -> None:
        self.iniKey = iniKey
        self.teamIDs = teamIDs
        self.catalog = catalog
        self.label = label

    def Describe(self) -> dict:
        return {"key": self.key, "type": "stage_teams", "label": self.label, "default": []}

    def Current(self, values: dict[str, str]):
        entries = []
        for item in (values.get(self.iniKey.casefold()) or "").split(","):
            stagePart, _sep, teamPart = item.strip().partition(":")
            typePart, _sep, stagePartID = stagePart.partition("-")
            if not (typePart.isdigit() and stagePartID.isdigit() and teamPart.isdigit()):
                continue
            entry = {"type": int(typePart), "stage": int(stagePartID), "team": int(teamPart)}
            if self.catalog.Has(entry["type"], entry["stage"]) and (entry["team"] in self.teamIDs):
                entries.append(entry)
        return entries

    def Updates(self, value) -> dict[str, str]:
        if not isinstance(value, list):
            raise InvalidValue
        saved = {}
        for item in value:
            entry = _Exact(item, {"type", "stage", "team"})
            stage = (entry["type"], entry["stage"])
            if (stage in saved) or (not self.catalog.Has(*stage)) or (entry["team"] not in self.teamIDs):
                raise InvalidValue
            saved[stage] = entry["team"]
        text = ",".join(f"{typeID}-{stageID}:{teamID}" for (typeID, stageID), teamID in sorted(saved.items()))
        return {self.iniKey: text}
