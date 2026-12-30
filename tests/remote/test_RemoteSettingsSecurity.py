"""What the manager must never be able to do through the remote settings: written before the code."""

import json
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from RemoteFixtures import AccountGroups, AccountsFile, Read, Write  # noqa: E402

from automaton_commons.remote import RemoteSchema  # noqa: E402
from automaton_commons.remote.RemoteSettings import RemoteSettings  # noqa: E402
from automaton_commons.utils.config.IniFile import IniWrite  # noqa: E402
from automaton_commons.utils.storage.FileHelper import FileHelper  # noqa: E402
from automaton_gui.screens.settings.schema.SettingsSchema import ChoiceSetting, Group  # noqa: E402

IDENTITY_KEYS = ["AccountName", "mail", "passwd", "uid", "Server"]


def _WithServer(strings):
    server = ChoiceSetting("Server", "Server", [("europe", "Europe"), ("asia", "Asia")], default="europe")
    return [Group("Account", [server]), *AccountGroups(strings)]


def _SchemaKeys() -> list[str]:
    keys = []
    for group in RemoteSchema.ManifestJson()["groups"]:
        keys.extend(field["key"] for field in group["fields"])
    return keys


def test_LocalOnlyFieldsAreAbsentFromTheSchemaAndBothOperations(remote, monkeypatch):
    private = ChoiceSetting("Private", "Local choice", [1, 2], default=1, localOnly=True)
    monkeypatch.setattr(RemoteSchema, "AccountGroups", lambda strings: [Group("Local", [private])])
    monkeypatch.setattr(RemoteSchema, "PresetFields", lambda strings: [private])
    assert "Private" not in _SchemaKeys()
    assert "Private" not in Read("0")["values"]
    assert Write("0", {"Private": 2})["error"] == "unknown_key"


@pytest.mark.parametrize("key", IDENTITY_KEYS)
def test_IdentityAndCredentialsCannotBeWritten(remote, monkeypatch, key):
    monkeypatch.setattr(RemoteSchema, "AccountGroups", _WithServer)
    before = AccountsFile()

    reply = Write("0", {key: "asia"})

    assert reply == {"ok": False, "error": "unknown_key", "detail": key}
    assert AccountsFile() == before


def test_IdentityAndCredentialsAreNeverRead(remote, monkeypatch):
    monkeypatch.setattr(RemoteSchema, "AccountGroups", _WithServer)

    values = Read("0")["values"]
    text = json.dumps(Read("0")) + json.dumps(RemoteSettings.Handle({"v": 1, "op": "accounts"}))

    for key in IDENTITY_KEYS:
        assert key not in values
    for secret in ["main@example.com", "alt@example.com", "secret0", "secret1"]:
        assert secret not in text


def test_TheSchemaOffersNoIdentityTextPasswordFileOrHotkeyField(remote, monkeypatch):
    monkeypatch.setattr(RemoteSchema, "AccountGroups", _WithServer)

    fieldTypes = {field["type"] for group in RemoteSchema.ManifestJson()["groups"] for field in group["fields"]}

    assert not (set(IDENTITY_KEYS) & set(_SchemaKeys()))
    assert fieldTypes <= {"bool", "number", "choice", "stage"}


def test_TheAccountListCarriesTheUidAndNothingElseDoes(remote):
    path = FileHelper.GetAccountFileLocation()
    IniWrite("800000001", path, "Account0", "uid")
    IniWrite("alt@example.com", path, "Account1", "uid")

    accounts = RemoteSettings.Handle({"v": 1, "op": "accounts"})["accounts"]

    assert accounts == [{"id": "0", "name": "Main", "uid": "800000001"}, {"id": "1", "name": "Account 1"}]
    assert "800000001" not in json.dumps(Read("0"))


def test_AnAccountWithoutANameIsListedByNumberNotByMail(remote):
    accounts = RemoteSettings.Handle({"v": 1, "op": "accounts"})["accounts"]

    assert accounts == [{"id": "0", "name": "Main"}, {"id": "1", "name": "Account 1"}]


@pytest.mark.parametrize("key", ["game_exe", "log_level", "language", "RunHK", "menu_key", "nextId", "../Account1"])
def test_KeysOutsideTheAllowlistAreRefused(remote, key):
    before = AccountsFile()

    reply = Write("0", {key: 1})

    assert reply["error"] == "unknown_key"
    assert AccountsFile() == before


def test_ARefusedKeyWritesNothingElseFromTheSameRequest(remote):
    before = AccountsFile()

    reply = Write("0", {"boost": 60, "mail": "evil@example.com"})

    assert not reply["ok"]
    assert AccountsFile() == before


@pytest.mark.parametrize("value", [
    "1\n[General]\ngame_exe=C:/evil.exe",
    "80\r\npasswd=x",
    "80;game_exe=x",
    "",
    None,
    [80],
    {"value": 80},
])
def test_ValuesThatAreNotOneOfTheChoicesAreRefused(remote, value):
    before = AccountsFile()

    reply = Write("0", {"boost": value})

    assert reply["error"] == "invalid_value"
    assert AccountsFile() == before


@pytest.mark.parametrize("value", [0, 9, -1, 1.5, "3", True, "3\n[General]"])
def test_NumbersOutsideTheirRangeOrNotIntegersAreRefused(remote, value):
    assert Write("0", {"column": value})["error"] == "invalid_value"


@pytest.mark.parametrize("value", ["1", "true", 2, -1, None, "1\n[General]"])
def test_BoolsTakeOnlyTrueFalseZeroOrOne(remote, value):
    assert Write("0", {"use_backup": value})["error"] == "invalid_value"


@pytest.mark.parametrize("account", ["", "x", "0]\n[General", "../0", "-1", "01", " 0", "0 ", "7", 0, None, ["0"]])
def test_AccountsThatAreNotAnExistingNumberAreRefused(remote, account):
    before = AccountsFile()

    assert RemoteSettings.Handle({"v": 1, "op": "read", "account": account})["ok"] is False
    assert Write(account, {"boost": 60})["ok"] is False
    assert AccountsFile() == before


@pytest.mark.parametrize("request_", [
    {"v": 1, "op": "write", "account": "0", "values": {"boost": 60}, "file": "C:/Windows/win.ini"},
    {"v": 1, "op": "write", "account": "0", "values": {"boost": 60}, "section": "General"},
    {"v": 1, "op": "write", "account": "0", "values": {"boost": 60}, "exe": "evil.exe"},
    {"v": 1, "op": "run", "account": "0"},
    {"v": 1, "op": "write", "account": "0", "values": [["boost", 60]]},
    {"v": 1, "op": "write", "account": "0"},
    {"op": "read", "account": "0"},
    ["read", "0"],
    "read",
])
def test_MalformedRequestsAndUnknownFieldsAreRefused(remote, request_):
    before = AccountsFile()

    reply = RemoteSettings.Handle(request_)

    assert reply["ok"] is False
    assert reply["error"] in {"bad_request", "unsupported_version"}
    assert AccountsFile() == before


def test_AnotherProtocolVersionIsRefused(remote):
    reply = RemoteSettings.Handle({"v": 2, "op": "read", "account": "0"})

    assert reply == {"ok": False, "error": "unsupported_version", "detail": "1"}


def test_PresetStageOnlyTakesAKnownStage(remote):
    for value in [{"type": 2, "stage": 1}, {"type": 1, "stage": 1, "file": "x"}, {"type": True, "stage": 1}, "1-1"]:
        assert Write("0", {"preset_stage": value})["error"] == "invalid_value"
