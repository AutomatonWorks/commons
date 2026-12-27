import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)


from automaton_commons.utils.config.IniFile import IniApply  # noqa: E402
from automaton_commons.utils.hotkeys.KeyCore import KeyCore  # noqa: E402
from automaton_commons.utils.hotkeys.QoLKey import QoLKey  # noqa: E402
from automaton_commons.utils.login.AccountSettings import AccountSettings  # noqa: E402
from automaton_commons.utils.storage.FileHelper import FileHelper  # noqa: E402
from automaton_gui.screens.settings.schema.IniFile import IniApply as GuiIniApply  # noqa: E402


@pytest.fixture
def keys(host):
    IniApply(FileHelper.GetConfFileLocation(), {
        ("General", "activeAccount"): 0, ("GameKeys", "bag_key"): "b", ("GameKeys", "events_key"): "F5",
    })
    IniApply(FileHelper.GetAccountFileLocation(), {("Account1", "events_key"): "F1", ("Account1", "qol_up"): "x"})


def test_AnAccountsKeyWinsOverTheSharedOne(keys):
    AccountSettings.SetActive(1)
    assert KeyCore.Get("events_key", "F9") == "F1"
    assert KeyCore.Get("bag_key", "i") == "b"
    assert KeyCore.Get("map_key", "m") == "m"


def test_SwitchingAccountsChangesTheNextKey(keys):
    assert KeyCore.Get("events_key", "F9") == "F5"
    AccountSettings.SetActive(1)
    assert KeyCore.Get("events_key", "F9") == "F1"
    AccountSettings.SetActive(0)
    assert KeyCore.Get("events_key", "F9") == "F5"


def test_ASaveFromTheSettingsWindowAppliesToTheNextKey(keys):
    assert KeyCore.Get("events_key", "F9") == "F5"
    GuiIniApply(FileHelper.GetAccountFileLocation(), {("Account0", "events_key"): "F2"})
    assert KeyCore.Get("events_key", "F9") == "F2"


def test_AnInvalidAccountKeyFallsBackToTheSharedOne(keys):
    IniApply(FileHelper.GetAccountFileLocation(), {("Account0", "events_key"): "nonsense"})
    assert KeyCore.Get("events_key", "F9") == "F5"


def test_QolKeysIgnoreTheAccount(keys):
    AccountSettings.SetActive(1)
    assert QoLKey.Up == "w"


def test_SavingTheMasterSwitchAppliesToTheNextCheck(keys):
    assert QoLKey.IsEnabled()
    GuiIniApply(FileHelper.GetConfFileLocation(), {("QoLKeys", "qol_enabled"): "0"})
    assert not QoLKey.IsEnabled()
