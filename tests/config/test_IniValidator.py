import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)


from automaton_commons.utils.config.IniValidator import IniValidator  # noqa: E402


@pytest.mark.parametrize(("value", "expected"), [
    (1, True), ("1", True), ("true", True), (" TRUE ", True), (0, False), ("yes", False), ("", False), ([1], False),
])
def test_ValidateBool(host, value, expected):
    assert IniValidator.ValidateBool(value) is expected


@pytest.mark.parametrize(("value", "expected"), [("5", 5), (" 7 ", 7), ("11", 0), ("-1", 0), ("abc", 0), ("0x0A", 10)])
def test_ValidateNumberOption(host, value, expected):
    assert IniValidator.ValidateNumberOption(value, 10, 0) == expected


@pytest.mark.parametrize(("level", "expected"), [
    ("verbose", "VERBOSE"), ("DEBUG", "DEBUG"), ("info", "INFO"), ("Warning", "WARNING"), ("ERROR", "ERROR"),
    ("fatal", "FATAL"), ("  debug  ", "DEBUG"), ("VERBOSE", "VERBOSE"),
    # the level is named WARNING, as in the AHK Logger
    ("Warn", "INFO"), ("invalid", "INFO"), ("", "INFO"), (123, "INFO"), ({}, "INFO"), ([], "INFO"), (lambda: None, "INFO"),
])
def test_ValidateLogLevelNormalizesOrFallsBackToInfo(host, level, expected):
    assert IniValidator.ValidateLogLevel(level) == expected


VALID_KEYS = [
    "A", "Z", "a", "z", "M", "m", "0", "9", "5", "F1", "F12", "F24", "f3", "f13", "f24",
    "Tab", "Enter", "Esc", "Space", "Backspace", "Delete", "Insert", "Home", "End", "PgUp", "PgDn", "Pause",
    "PrintScreen", "^", "-", "_", "+", "=", "[", "]", "{", "}", ";", ":", "<", ">", ",", ".", "/", "?", "|", "\\",
    "vkDC", "vkdc", "vkC0", "vkE2", 0, 1, 5,
]
INVALID_KEYS = [
    "10", "F25", "f0", "F0", "UnknownKey", "Mouse4", "", " ", "   ", "\\t", "\\n",
    "!", "@", "#", "$", "%", "&", "*", "(", ")", "'", "''", "\\\\", '"', "~",
    "vk", "vkDCX", "vkG1", 12, 60, 100, -1, chr(0), chr(127), chr(128), [], {},
]


@pytest.mark.parametrize("key", VALID_KEYS, ids=repr)
def test_ValidKeyIsKeptAsWritten(host, key):
    assert IniValidator.ValidateKey(key, "F1") == key


@pytest.mark.parametrize("key", INVALID_KEYS, ids=repr)
def test_InvalidKeyFallsBackToTheDefault(host, key):
    assert IniValidator.ValidateKey(key, "F1") == "F1"


def test_ValidateServer(host):
    assert IniValidator.ValidateServer(" Asia ") == "asia"
    assert IniValidator.ValidateServer("mars") == "europe"


def test_ForcePassthrough():
    assert IniValidator.ForcePassthrough("F5") == "~F5"
    assert IniValidator.ForcePassthrough("*~F5") == "*~F5"
    assert IniValidator.ForcePassthrough("") == ""


def test_ValidateDate(host):
    assert IniValidator.ValidateDate("20261124") == "20261124000000"
    assert IniValidator.ValidateDate("2026-11-24") == "20261124000000"
    assert IniValidator.ValidateDate("2026/11/24") == "20261124000000"
    assert IniValidator.ValidateDate("24.11.2026") == -1
    assert IniValidator.ValidateDate("2026-13-40") == -1
