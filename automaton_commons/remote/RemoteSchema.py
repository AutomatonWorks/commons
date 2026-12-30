"""RemoteSchema: which account settings the manager may read and write, and how the manifest describes them.

Only the game's account form is offered, never the general, hotkey or dev settings. From that form only
bools, numbers, choices and rosters go out, and never the account's identity or login (name, mail, password, UID, server).
The teams and the preset stage are added when the game has them, the preset stage with the game's PresetFields beside
it. A switch with a stage of its own (stageKey) is followed by a choice of that type's stages. The numbers of a lock's
rule (LockLimits) get a group named like the lock. A group goes on the manager tab its SettingGroup names (its shown
name, "" = General). The teams' groups go on a Teams tab: the default team first in a group with no title, then one
group per team whose "I have it" switch is the group's toggle.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from automaton_commons.gui import ConfigPayloadCore
from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.remote.RemoteFields import (
    MINDSCAPE_MAX,
    MINDSCAPE_MIN,
    REMOTE_CONTROLS,
    SLOT_MAX,
    SLOT_MIN,
    Catalog,
    PresetStageField,
    SettingField,
)
from automaton_commons.remote.RemoteLockLimits import LimitFields
from automaton_gui.runtime import Game
from automaton_gui.runtime.I18n import T
from automaton_gui.screens.settings.schema.SettingsSchema import (
    BoolSetting,
    ChoiceSetting,
    NumberSetting,
    Setting,
    SettingType,
)

SCHEMA_VERSION = 1
# never offered, whatever type the game gives them
IDENTITY_KEYS = {"accountname", "mail", "passwd", "uid", "server"}

# @host: the game's account form, (strings) -> list[SettingGroup], assigned by the game's main.
AccountGroups: Callable | None = None
# @host: the game's team block (StageTeams.PayloadJson), None for a game without teams.
StageTeams: Callable[[], dict] | None = None
# @host: account settings with no row in the game's own form that the manager's stage modal still edits beside the
# preset stage (ZZZ's preset coffee), (strings) -> list[Setting]; None for a game without them.
PresetFields: Callable[[dict | None], list] | None = None
# @host: the lock_limits of the game's config block, {} for a game without them.
LockLimits: dict[str, list[dict]] = {}


def _StageCatalogFromDatabase() -> dict | None:
    stageTypeDB = ConfigPayloadCore.StageTypeDatabase
    stageDB = ConfigPayloadCore.StageDatabase
    if (stageTypeDB is None) or (stageDB is None):
        return None
    stages = stageDB.GetInstance()
    types = []
    for typeEntry in stageTypeDB.GetInstance().GetAll():
        items = []
        for displayName in stages.GetAllNamesByTypeID(typeEntry.id):
            stage = stages.GetByNameAndType(displayName, typeEntry.id)
            item = {"id": stage.id, "name": displayName}
            # the image key names a PNG the manager bundles a copy of (ZZZ's "Discs-001")
            image = getattr(stage, "image", "")
            if image:
                item["image"] = image
            items.append(item)
        described = {"id": typeEntry.id, "name": typeEntry.name, "stages": items}
        if not stageTypeDB.GetInstance().PresetAllowed(typeEntry.id):
            described["preset_allowed"] = False
        if getattr(typeEntry, "quickFarm", False):
            described["quick_farm"] = True
        types.append(described)
    return {"types": types}


# the stage list the preset stage picks from, None for a game without stages
StageCatalog: Callable[[], dict | None] = _StageCatalogFromDatabase
# the labels' texts in the app's language
Strings: Callable[[], dict | None] = GuiBridge.Strings


@dataclass
class RemoteGroup:
    title: str
    fields: list = field(default_factory=list)
    # the manager's tab for the group by its shown name, "" for General
    tab: str = ""
    # the key of a bool field the manager shows in the group's header, greying the rest of the group while it is off
    toggle: str = ""
    team: dict | None = None

    def Describe(self) -> dict:
        out = {"title": self.title, "fields": [f.Describe() for f in self.fields]}
        if self.tab:
            out["tab"] = self.tab
        if self.toggle:
            out["toggle"] = self.toggle
        if self.team:
            out["team"] = self.team
        return out


@dataclass
class TeamRules:
    """Keys the default-team check reads: a default must be one of the enabled teams."""
    defaultKey: str
    enabledKeys: dict[int, str]


@dataclass
class Schema:
    groups: list[RemoteGroup]
    stages: dict | None
    teamRules: TeamRules | None

    def Fields(self) -> dict:
        return {f.key: f for group in self.groups for f in group.fields}


def Build() -> Schema:
    strings = Strings()
    raw = StageCatalog()
    catalog = None if (raw is None) else Catalog(raw)
    groups = _AccountGroups(strings, raw)
    groups += [RemoteGroup(T(strings, f"config_menu.lock_name.{lockId}", lockId), LimitFields(lockId, limits, strings))
               for lockId, limits in LockLimits.items()]
    hasPreset = (catalog is not None) and _AddPresetStage(groups, catalog, strings)
    teamRules = None if (StageTeams is None) else _AddTeams(groups, StageTeams(), strings)
    # the stage list only goes out when a field picks from it
    stages = raw if hasPreset else None
    return Schema([group for group in groups if group.fields], stages, teamRules)


def ManifestJson() -> dict:
    schema = Build()
    out = {
        "version": SCHEMA_VERSION,
        "includeFirst": True,
        "groups": [group.Describe() for group in schema.groups],
    }
    if schema.stages is not None:
        out["stages"] = schema.stages
    return out


def Excluded(setting: Setting) -> bool:
    return (setting.key.casefold() in IDENTITY_KEYS) or setting.localOnly or setting.transient or (
        setting.type in (SettingType.INFO, SettingType.PASSWORD)
    )


def _Editable(setting: Setting) -> bool:
    return (not Excluded(setting)) and (setting.type in REMOTE_CONTROLS)


def _AccountGroups(strings: dict | None, stages: dict | None) -> list[RemoteGroup]:
    groups = []
    for settingGroup in AccountGroups(strings):
        remote = RemoteGroup(settingGroup.title, tab=settingGroup.tab)
        for row in settingGroup.rows:
            for setting in row:
                if _Editable(setting):
                    remote.fields.append(SettingField(setting))
                    if setting.stageKey and (setting.stageKey.casefold() not in IDENTITY_KEYS) and (stages is not None):
                        remote.fields.append(_SwitchStage(setting, stages, strings))
        groups.append(remote)
    return groups


# The stage of a switch with a stageKey, 0 for none; greyed out while the switch is off.
def _SwitchStage(switch: Setting, stages: dict, strings: dict | None) -> SettingField:
    stageType = next(entry for entry in stages["types"] if (entry["id"] == switch.stageType))
    choices = [(0, T(strings, "remote_settings.no_team", "None"))]
    choices += [(stage["id"], stage["name"]) for stage in stageType["stages"]]
    return SettingField(ChoiceSetting(switch.stageKey, stageType["name"], choices, default=0, enabledBy=switch.key))


# Returns whether the game has a preset stage (its GameConf leaves the keys blank when not).
def _AddPresetStage(groups: list[RemoteGroup], catalog, strings: dict | None) -> bool:
    conf = Game.Module()
    if (conf.PRESET_TYPE_KEY == "") or (conf.PRESET_STAGE_KEY == ""):
        return False
    label = T(strings, "remote_settings.preset_stage", "Preset stage")
    stageField = PresetStageField(conf.PRESET_TYPE_KEY, conf.PRESET_STAGE_KEY, catalog, label)
    extras = [] if (PresetFields is None) else [SettingField(s) for s in PresetFields(strings) if _Editable(s)]
    for group in groups:
        if any(f.key == conf.PRESET_SKIP_KEY for f in group.fields):
            group.fields[0:0] = [stageField, *extras]
            return True
    groups.append(RemoteGroup(label, [stageField, *extras]))
    return True


def _AddTeams(groups: list[RemoteGroup], payload: dict, strings: dict | None) -> TeamRules:
    teams = payload["teams"]
    choices = [(0, T(strings, "remote_settings.no_team", "None"))] + [(team["id"], team["label"]) for team in teams]
    defaultTeam = ChoiceSetting(payload["default_key"], T(strings, "team_settings.default_team", "Default team used"),
                                choices, default=0)
    teamsTab = T(strings, "remote_settings.teams_tab", "Teams")
    groups.append(RemoteGroup("", [SettingField(defaultTeam)], tab=teamsTab))
    for team in teams:
        mindscapeLabel = T(strings, "team_settings.mindscape", "{name} mindscape", name=team["mindscape_label"])
        groups.append(RemoteGroup(team["label"], [
            SettingField(BoolSetting(team["enabled_key"], T(strings, "team_settings.have", "Enable"), default=0)),
            SettingField(NumberSetting(team["slot_key"], T(strings, "team_settings.slot", "Squad preset slot"),
                                       default=SLOT_MIN, min=SLOT_MIN, max=SLOT_MAX)),
            SettingField(NumberSetting(team["mindscape_key"], mindscapeLabel, default=MINDSCAPE_MIN,
                                       min=MINDSCAPE_MIN, max=MINDSCAPE_MAX)),
        ], tab=teamsTab, toggle=team["enabled_key"], team={
            "id": team["id"], "default_key": payload["default_key"], "slot_key": team["slot_key"],
            "mindscape_key": team["mindscape_key"],
            "labels": [variant["label"] for variant in team.get("by_mindscape", [])],
        }))
    return TeamRules(payload["default_key"], {team["id"]: team["enabled_key"] for team in teams})
