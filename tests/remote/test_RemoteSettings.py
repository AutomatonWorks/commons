import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteFixtures import STAGES, AccountsFile, Read, Write

from automaton_commons.remote import RemoteSchema
from automaton_commons.remote.RemoteSettings import RemoteSettings
from automaton_commons.tools.RemoteSettingsAudit import CheckCoverage
from automaton_commons.utils.config.IniFile import IniRead
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_gui.screens.settings.schema.SettingsSchema import BoolSetting, ChoiceSetting, Group, RosterItem, RosterSetting


def _Ini(key: str, account: str = "0") -> str:
    return IniRead(FileHelper.GetAccountFileLocation(), f"Account{account}", key, "")


def _Groups() -> dict[str, list[str]]:
    return {group["title"]: [f["key"] for f in group["fields"]] for group in RemoteSchema.ManifestJson()["groups"]}


def test_CoverageNamesMissingUnsupportedAndPrivateSettings(remote):
    settings = [BoolSetting("NewOption", "New option"), BoolSetting("Private", "Private", localOnly=True)]
    manifest = {"groups": [{"fields": [{"key": "Private", "type": "bool"}, {"key": "Fancy", "type": "dial"}]}]}
    with pytest.raises(AssertionError) as error:
        CheckCoverage(settings, manifest, set())
    for key in ("NewOption", "Private", "Fancy"):
        assert key in str(error.value)


def test_RosterUsesEachAccountsChangesFromTheGamesDefaults(remote, monkeypatch):
    roster = RosterSetting("Agents", "Agents", [
        RosterItem(11, "First", "", "", True), RosterItem(22, "Second", "", "", False),
    ], default="", enabledBy="Run")
    monkeypatch.setattr(RemoteSchema, "AccountGroups", lambda strings: [Group("Run", [roster])])
    field = RemoteSchema.ManifestJson()["groups"][0]["fields"][0]
    assert field["fallback"] == "multi_choice"
    CheckCoverage([roster], RemoteSchema.ManifestJson(), set())
    assert field["choices"] == [{"value": 11, "label": "First"}, {"value": 22, "label": "Second"}]
    assert field["default"] == [11]
    assert field["enabled_by"] == "Run"
    for bad in ([True], [11, 11], [33], ["22"], [{}], "+22"):
        assert Write("1", {"Agents": bad})["error"] == "invalid_value"
    assert Write("1", {"Agents": [22]})["ok"]
    assert _Ini("Agents", "1") == "+22,-11"
    assert Read("1")["values"]["Agents"] == [22]
    assert Read("0")["values"]["Agents"] == [11]
    assert Write("1", {"Agents": []})["ok"]
    assert Read("1")["values"]["Agents"] == []


def test_TheSchemaOffersTheAccountFormTeamsAndStages(remote):
    groups = _Groups()

    assert groups["Daily run"] == ["boost", "use_backup", "column", "end_screen"]
    assert groups["Preset stage"] == ["preset_stage", "PresetSkip"]
    assert groups["Team A"] == ["TeamAEnabled", "TeamASlot", "Hero"]
    assert groups["Team B"] == ["TeamBEnabled", "TeamBSlot", "Hero"]
    assert groups[""] == ["DefaultTeam"]
    assert "Account" not in groups
    assert RemoteSchema.ManifestJson()["stages"]["types"][1]["stages"] == [{"id": 5, "name": "Dragon"}]


def test_FieldsDescribeTheirTypeRangeAndChoices(remote):
    fields = {f["key"]: f for group in RemoteSchema.ManifestJson()["groups"] for f in group["fields"]}

    assert fields["column"] == {"key": "column", "type": "number", "label": "Column", "default": 1, "min": 1, "max": 8}
    assert fields["boost"]["choices"] == [{"value": 80, "label": "80"}, {"value": 60, "label": "60"}]
    assert fields["use_backup"]["type"] == "bool"
    assert fields["DefaultTeam"]["choices"] == [{"value": 0, "label": "None"}, {"value": 1, "label": "Team A"},
                                                {"value": 2, "label": "Team B"}]


@pytest.mark.parametrize(("rule", "sent"), [
    ("shownWhen", "shown_when"), ("fixedWhen", "fixed_when"), ("choiceWhen", "choice_when")])
def test_ARowTiedToAChoiceTellsTheManager(remote, monkeypatch, rule, sent):
    tied = ChoiceSetting("PresetCoffee", "Preset coffee", [80, 60], default=80, **{rule: ("column", 2)})
    monkeypatch.setattr(RemoteSchema, "PresetFields", lambda strings: [tied])
    fields = {f["key"]: f for group in RemoteSchema.ManifestJson()["groups"] for f in group["fields"]}
    assert {name: fields["PresetCoffee"].get(name) for name in ("shown_when", "fixed_when", "choice_when")} == {
        "shown_when": None, "fixed_when": None, "choice_when": None, sent: ["column", 2]}


def test_PresetFieldsGoOutBesideThePresetStage(remote, monkeypatch):
    coffee = ChoiceSetting("PresetCoffee", "Preset coffee", [80, 60], default=80)
    monkeypatch.setattr(RemoteSchema, "PresetFields", lambda strings: [coffee])

    assert _Groups()["Preset stage"] == ["preset_stage", "PresetCoffee", "PresetSkip"]
    assert Read("0")["values"]["PresetCoffee"] == 80
    assert Write("0", {"PresetCoffee": 60})["ok"]
    assert _Ini("PresetCoffee") == "60"
    assert not Write("0", {"PresetCoffee": 70})["ok"]


def test_AGameWithoutStagesOrTeamsOffersOnlyItsAccountForm(remote, monkeypatch):
    monkeypatch.setattr(RemoteSchema, "StageCatalog", lambda: None)
    monkeypatch.setattr(RemoteSchema, "StageTeams", None)

    assert list(_Groups()) == ["Daily run", "Preset stage"]
    assert _Groups()["Preset stage"] == ["PresetSkip"]
    assert "stages" not in RemoteSchema.ManifestJson()


def test_AccountsCanIncludeOnlyTheFirstEditorsPublicFields(remote):
    request = {"v": 1, "op": "accounts"}
    plain = RemoteSettings.Handle(request)
    assert "first" not in plain
    assert RemoteSchema.ManifestJson()["includeFirst"] is True
    reply = RemoteSettings.Handle({**request, "includeFirst": True})
    assert reply == {**plain, "first": Read(plain["accounts"][0]["id"])}
    assert not ({"uid", "mail", "passwd", "AccountName"} & reply["first"]["values"].keys())
    assert RemoteSettings.Handle({**request, "includeFirst": 1})["error"] == "bad_request"


def test_ReadGivesTypedValues(remote):
    reply = Read("0")

    assert reply["ok"] and (reply["pending"] is False)
    values = reply["values"]
    assert (values["boost"], values["use_backup"], values["column"], values["end_screen"]) == (80, False, 1, 1)
    assert (values["TeamAEnabled"], values["TeamASlot"], values["Hero"], values["DefaultTeam"]) == (True, 3, 2, 1)
    assert values["preset_stage"] is None


def test_MissingKeysReadAsTheirDefaults(remote):
    values = Read("1")["values"]

    assert values["boost"] == 60
    assert values["column"] == 1
    assert values["TeamAEnabled"] is False


def test_AWriteChangesOnlyItsKeysAndAccount(remote):
    other = _Ini("boost", "1")

    assert Write("0", {"boost": 60, "use_backup": True, "column": 8}) == {"ok": True, "applied": "now"}

    assert (_Ini("boost"), _Ini("use_backup"), _Ini("column")) == ("60", "1", "8")
    assert _Ini("mail") == "main@example.com"
    assert _Ini("boost", "1") == other


def test_PresetStageRoundTrips(remote):
    assert Write("0", {"preset_stage": {"type": 1, "stage": 2}})["ok"]

    assert (_Ini("PresetType"), _Ini("PresetStage")) == ("1", "2")
    assert Read("0")["values"]["preset_stage"] == {"type": 1, "stage": 2}
    assert Write("0", {"preset_stage": None})["ok"]
    assert (_Ini("PresetType"), _Ini("PresetStage")) == ("0", "0")


def test_ATypeThePresetCannotFarmIsRefusedAsThePresetStage(remote, monkeypatch):
    combat, boss = STAGES["types"]
    monkeypatch.setattr(RemoteSchema, "StageCatalog", lambda: {"types": [combat, {**boss, "preset_allowed": False}]})
    reply = Write("0", {"preset_stage": {"type": 2, "stage": 5}})
    assert (reply["error"], reply["detail"]) == ("invalid_value", "preset_stage")
    assert Write("0", {"preset_stage": {"type": 1, "stage": 2}})["ok"] is True


def test_ASwitchWithAStageOffersTheStagesOfItsType(remote, monkeypatch):
    switch = BoolSetting("WeeklyBoss", "Weekly boss", default=0, stageKey="WeeklyBossStage", stageType=2)
    monkeypatch.setattr(RemoteSchema, "AccountGroups", lambda strings: [Group("Weekly", [switch])])
    fields = RemoteSchema.ManifestJson()["groups"][0]["fields"]
    assert [field["key"] for field in fields] == ["WeeklyBoss", "WeeklyBossStage"]
    assert (fields[1]["type"], fields[1]["label"], fields[1]["enabled_by"]) == ("choice", "Boss", "WeeklyBoss")
    assert fields[1]["choices"] == [{"value": 0, "label": "None"}, {"value": 5, "label": "Dragon"}]
    assert Read("0")["values"]["WeeklyBossStage"] == 0
    assert Write("0", {"WeeklyBossStage": 5})["ok"] is True
    assert Read("0")["values"]["WeeklyBossStage"] == 5
    assert Write("0", {"WeeklyBossStage": 1})["error"] == "invalid_value"


def test_TheTeamsGoOnTheTeamsTabWithTheirSwitchAsTheToggle(remote):
    groups = RemoteSchema.ManifestJson()["groups"]
    teamGroups = [group for group in groups if group.get("tab") == "Teams"]
    assert teamGroups[1]["team"] == {
        "id": 1, "default_key": "DefaultTeam", "slot_key": "TeamASlot", "mindscape_key": "Hero", "labels": [],
    }

    assert [(group["title"], group.get("toggle")) for group in teamGroups] == [
        ("", None), ("Team A", "TeamAEnabled"), ("Team B", "TeamBEnabled")]
    assert all("tab" not in group for group in groups if group not in teamGroups)


def test_TheDefaultTeamMustBeAnEnabledTeam(remote):
    before = AccountsFile()

    assert Write("0", {"DefaultTeam": 2})["error"] == "default_team_disabled"
    assert Write("0", {"TeamAEnabled": False, "TeamBEnabled": True})["error"] == "default_team_disabled"
    assert AccountsFile() == before
    assert Write("0", {"TeamBEnabled": True, "DefaultTeam": 2})["ok"]
    assert Write("0", {"TeamAEnabled": False, "TeamBEnabled": False, "DefaultTeam": 0})["ok"]


def test_AWriteThatTouchesNoTeamIgnoresABrokenTeamSetup(remote):
    assert Write("0", {"TeamAEnabled": False, "TeamBEnabled": False, "DefaultTeam": 0})["ok"]
    with open(FileHelper.GetAccountFileLocation(), encoding="utf-8") as file:
        text = file.read().replace("TeamAEnabled=0", "TeamAEnabled=1")
    with open(FileHelper.GetAccountFileLocation(), "w", encoding="utf-8") as file:
        file.write(text)

    assert Write("0", {"boost": 60})["ok"]


def test_AWriteDuringAMacroIsHeldUntilItEnds(remote, monkeypatch):
    busy = [True]
    monkeypatch.setattr(RemoteSettings, "isBusy", staticmethod(lambda: busy[0]))
    monkeypatch.setattr(RemoteSettings, "_StartFlusher", classmethod(lambda cls: None))

    assert Write("0", {"boost": 60}) == {"ok": True, "applied": "next_run"}

    assert _Ini("boost") == "80"
    reply = Read("0")
    assert (reply["values"]["boost"], reply["pending"]) == (60, True)
    busy[0] = False
    RemoteSettings.FlushPending()
    assert _Ini("boost") == "60"
    assert Read("0")["pending"] is False


def test_TheHeldChangesAreWrittenOnceTheMacroEnds(remote, monkeypatch):
    busy = [True]
    monkeypatch.setattr(RemoteSettings, "isBusy", staticmethod(lambda: busy[0]))
    monkeypatch.setattr("automaton_commons.remote.RemoteSettings.FLUSH_POLL_S", 0.01)

    Write("0", {"column": 5})
    busy[0] = False
    RemoteSettings._flusher.join(timeout=2)

    assert _Ini("column") == "5"


def test_EveryChangeIsLogged(remote, monkeypatch):
    lines = []
    monkeypatch.setattr("automaton_commons.remote.RemoteSettings.Logger.Log", lambda message, level: lines.append(message))

    RemoteSettings.Handle({"v": 1, "op": "write", "account": "0", "values": {"boost": 60}, "source": "manager:carlos"})

    assert lines == ["Remote settings (manager:carlos): Account0 boost: '80' -> '60', now"]


def test_TheSchemaOpMatchesTheManifestBlock(remote):
    assert RemoteSettings.Handle({"v": 1, "op": "schema"}) == {"ok": True, "schema": RemoteSchema.ManifestJson()}


def test_HeldChangesThatFailToBeWrittenStayHeld(remote, monkeypatch):
    busy = [True]
    monkeypatch.setattr(RemoteSettings, "isBusy", staticmethod(lambda: busy[0]))
    monkeypatch.setattr(RemoteSettings, "_StartFlusher", classmethod(lambda cls: None))
    Write("0", {"boost": 60})
    busy[0] = False

    def Fail(*_):
        raise PermissionError("busy file")

    with monkeypatch.context() as patch:
        patch.setattr("automaton_commons.remote.RemoteSettings.IniApply", Fail)
        with pytest.raises(PermissionError):
            RemoteSettings.FlushPending()
    assert Read("0")["pending"] is True

    # the next write takes them along
    assert Write("0", {"column": 5}) == {"ok": True, "applied": "now"}
    assert (_Ini("boost"), _Ini("column")) == ("60", "5")
