import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)


from automaton_commons.utils.config.IniValidator import IniValidator


@pytest.mark.parametrize(("value", "expected"), [
    (1, True), ("1", True), ("true", True), (" TRUE ", True), (0, False), ("yes", False), ("", False), ([1], False),
])
def test_ValidateBool(host, value, expected):
    assert IniValidator.ValidateBool(value) is expected


@pytest.mark.parametrize(("value", "expected"), [("5", 5), (" 7 ", 7), ("11", 0), ("-1", 0), ("abc", 0), ("0x0A", 10)])
def test_ValidateNumberOption(host, value, expected):
    assert IniValidator.ValidateNumberOption(value, 10, 0) == expected


@pytest.mark.parametrize(("level", "expected"), [
    ("Warning", "WARNING"),
    ("  debug  ", "DEBUG"), ("VERBOSE", "VERBOSE"),
    # the level is named WARNING, as in the AHK Logger
    ("Warn", "INFO"), ("", "INFO"), (123, "INFO"), ([], "INFO"),
])
def test_ValidateLogLevelNormalizesOrFallsBackToInfo(host, level, expected):
    assert IniValidator.ValidateLogLevel(level) == expected


VALID_KEYS = [
    "A", "z", "9", "F1", "f24", "Tab", "PrintScreen", "-", "vkdc", 0,
]
INVALID_KEYS = [
    "10", "F0", "F25", "UnknownKey", "", " ", "vkG1", "\\t", "!", "vkDCX", 12, -1, [],
]


@pytest.mark.parametrize("key", VALID_KEYS, ids=repr)
def test_ValidKeyIsKeptAsWritten(host, key):
    assert IniValidator.ValidateKey(key, "F9") == key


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
