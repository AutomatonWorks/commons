"""A fake game's accounts, teams and stages for the remote settings tests."""

from __future__ import annotations

import pytest

from automaton_commons.remote import RemoteSchema
from automaton_commons.remote.RemoteSettings import RemoteSettings
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_gui.FakeGame import GameConf

ACCOUNTS_TEXT = """[Account0]
AccountName=Main
mail=main@example.com
passwd=secret0
boost=80
use_backup=0
column=1
end_screen=1
PresetSkip=0
PresetType=0
PresetStage=0
TeamAEnabled=1
TeamASlot=3
TeamBEnabled=0
TeamBSlot=1
Hero=2
DefaultTeam=1
StageTeams=

[Account1]
AccountName=
mail=alt@example.com
passwd=secret1
boost=60

[Accounts]
nextId=2
"""

STAGES = {"types": [
    {"id": 1, "name": "Combat", "stages": [{"id": 1, "name": "First"}, {"id": 2, "name": "Second"}]},
    {"id": 2, "name": "Boss", "stages": [{"id": 5, "name": "Dragon"}]},
]}

TEAMS = {
    "key": "StageTeams",
    "default_key": "DefaultTeam",
    "teams": [
        {"id": 1, "label": "Team A", "slot_key": "TeamASlot", "enabled_key": "TeamAEnabled", "mindscape_key": "Hero",
         "mindscape_label": "Hero"},
        {"id": 2, "label": "Team B", "slot_key": "TeamBSlot", "enabled_key": "TeamBEnabled", "mindscape_key": "Hero",
         "mindscape_label": "Hero"},
    ],
}


def AccountGroups(strings):
    return GameConf.AccountSchema([[1, "Home"], [2, "Town"]], 1, strings=strings)


@pytest.fixture
def remote(host, monkeypatch):
    """Accounts.ini with two accounts, the fake game's account form, its teams and its stages."""
    path = FileHelper.GetAccountFileLocation()
    with open(path, "w", encoding="utf-8") as file:
        file.write(ACCOUNTS_TEXT)
    monkeypatch.setattr(RemoteSchema, "AccountGroups", AccountGroups)
    monkeypatch.setattr(RemoteSchema, "StageTeams", lambda: TEAMS)
    monkeypatch.setattr(RemoteSchema, "StageCatalog", lambda: STAGES)
    monkeypatch.setattr(RemoteSchema, "Strings", lambda: None)
    monkeypatch.setattr(RemoteSettings, "isBusy", staticmethod(lambda: False))
    RemoteSettings.Reset()
    yield path
    RemoteSettings.Reset()


def AccountsFile() -> str:
    with open(FileHelper.GetAccountFileLocation(), encoding="utf-8") as file:
        return file.read()


def Write(account: str, values: dict) -> dict:
    return RemoteSettings.Handle({"v": 1, "op": "write", "account": account, "values": values})


def Read(account: str) -> dict:
    return RemoteSettings.Handle({"v": 1, "op": "read", "account": account})
