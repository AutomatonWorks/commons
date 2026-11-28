"""Functions that make sure the config ini don't accept garbage data.
The game-domain validators (coffee, dailies areas, promoter/training
target positions, team presets, saved battery) live in each game's own
GameIni - IniValidator itself stays the fixed name every call site uses.
"""

from __future__ import annotations

import re

from automaton_commons.utils import FileHelper as FileHelperModule
from automaton_commons.utils import Logger as LoggerModule
from automaton_commons.utils.FileHelper import FileHelper
from automaton_commons.utils.IniFile import IniRead
from automaton_commons.utils.Logger import Logger, LogLevel
from automaton_commons.utils.SettingsCache import SettingsCache
from yorha import DateAdd, Hotkey

# @host: the game's StageDatabase, StageTypeDatabase and ResetRules classes, assigned by the game's main.
StageDatabase = None
StageTypeDatabase = None
ResetRules = None


# Layout-dependent keys (º, ^ on German, ...) the GUI saves as their virtual-key code.
_LAYOUT_KEY = re.compile(r"^VK[0-9A-F]{2}$")


def _BuildValidKeys() -> dict[str, bool]:
    keys = {}
    # Letters
    for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        keys[ch] = True

    # Digits
    for n in "0123456789":
        keys[n] = True

    # Function keys
    for fk in ["F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9",
               "F10", "F11", "F12", "F13", "F14", "F15", "F16",
               "F17", "F18", "F19", "F20", "F21", "F22", "F23", "F24"]:
        keys[fk] = True

    # Common special keys
    for k in ["TAB", "ENTER", "ESC", "ESCAPE", "SPACE", "BACKSPACE", "DELETE",
              "INSERT", "HOME", "END", "PGUP", "PGDN", "UP", "DOWN", "LEFT", "RIGHT",
              "CAPSLOCK", "NUMLOCK", "SCROLLLOCK", "PRINTSCREEN", "PAUSE",
              "APPSKEY", "LWIN", "RWIN"]:
        keys[k] = True

    # Symbols and punctuation
    for s in ["-", "=", "[", "]", ";", ",", ".", "/", "\\", "^",
              "_", "+", "{", "}", ":", "<", ">", "?", "|"]:
        keys[s] = True
    return keys


def _ToInt(value) -> int:
    """AHK's Integer(Trim(value)): a decimal or 0x hex string, or a number."""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    if text.lower().startswith("0x"):
        return int(text, 16)
    if "." in text:
        return int(float(text))
    return int(text)


class IniValidator:
    # hotkey def name -> the key it was registered on, so AppBootstrap.LockHotkeysTo can find ReloadHK and PauseHK
    registeredKeys: dict[str, str] = {}

    @staticmethod
    def ValidateSavedStageType(stageTypeID) -> int:
        stageTypeDB = StageTypeDatabase.GetInstance()

        Logger.Log(f"===> ValidateSavedStageType: {stageTypeID}", LogLevel.VERYVERBOSE)
        try:
            num = 1 if isinstance(stageTypeID, (list, dict)) else _ToInt(stageTypeID)
        except (TypeError, ValueError):
            num = 1

        if (num < 1) or (num > stageTypeDB.count()):
            Logger.Log(f"Invalid StageTypeID: {num} (out of range)", LogLevel.WARN)
            return 1
        return num

    @staticmethod
    def ValidateSavedStage(stageID, stageTypeID) -> int:
        stageDB = StageDatabase.GetInstance()

        Logger.Log(f"===> ValidateSavedStage: {stageID} [{stageTypeID}]", LogLevel.VERYVERBOSE)
        try:
            num = 1 if isinstance(stageID, (list, dict)) else _ToInt(stageID)
        except (TypeError, ValueError):
            num = 1

        stageList = stageDB.GetAllNamesByTypeID(stageTypeID)
        # Check if ID is within valid range
        if (num < 1) or (num > len(stageList)):
            Logger.Log(f"Invalid StageID: {num} (out of range)", LogLevel.WARN)
            return 1
        return num

    @staticmethod
    def ValidateLogLevel(level) -> str:
        if not isinstance(level, (str, int, float)):
            return "INFO"

        levelStr = str(level).strip().upper()
        # Check if this key exists in the global levelNum map
        return levelStr if (levelStr in LoggerModule.levelNum) else "INFO"

    @staticmethod
    def ValidateLanguage(value) -> str:
        from automaton_commons.i18n.Locale import Locale
        Logger.Log(f"===> ValidateLanguage: {value}", LogLevel.VERYVERBOSE)
        if not isinstance(value, (str, int, float)):
            return Locale.DEFAULT
        lang = str(value).strip()
        return lang if (lang in Locale.Langs()) else Locale.DEFAULT

    @staticmethod
    def ValidateServer(value) -> str:
        region = str(value).strip().lower()
        return region if (region in ResetRules.REGION_UTC_OFFSETS) else ResetRules.DEFAULT_REGION

    _validKeys = _BuildValidKeys()

    @classmethod
    def ValidateKey(cls, key, default=False):
        Logger.Log(f"===> ValidateKey: {key}", LogLevel.VERYVERBOSE)

        # Ensure input is text
        if not isinstance(key, (str, int, float)):
            return default

        keyStr = str(key).upper().strip()

        # Return key if valid, otherwise the provided default
        return key if ((keyStr in cls._validKeys) or _LAYOUT_KEY.match(keyStr)) else default

    @classmethod
    def ValidateBool(cls, value) -> bool:
        if isinstance(value, (list, dict)):
            return False
        return SettingsCache.Get(f"ValidateBool|{value}", lambda: cls._ValidateBool(value))

    @staticmethod
    def _ValidateBool(value) -> bool:
        Logger.Log(f"===> ValidateBool: {value}", LogLevel.VERYVERBOSE)
        text = str(value).lower().strip()
        # Accept only numeric 1, string "1", or string "true"
        return (value == 1) or (text == "1") or (text == "true")

    @classmethod
    def ValidateNumberOption(cls, value, max_, min_=0) -> int:
        if isinstance(value, (list, dict)):
            return 0
        return SettingsCache.Get(f"ValidateNumberOption|{value}|{max_}|{min_}",
                                 lambda: cls._ValidateNumberOption(value, max_, min_))

    @staticmethod
    def _ValidateNumberOption(value, max_, min_) -> int:
        Logger.Log(f"===> ValidateNumberOption: {value}", LogLevel.VERYVERBOSE)
        try:
            num = _ToInt(value)
        except (TypeError, ValueError):
            num = 0
        return num if ((num >= min_) and (num <= max_)) else 0

    @staticmethod
    def ForcePassthrough(hotkeyName: str) -> str:
        prefix = re.match(r"^[~*$]*", hotkeyName).group(0)
        if (hotkeyName == "") or ("~" in prefix):
            return hotkeyName
        return "~" + hotkeyName

    @classmethod
    def MakeHotkey(cls, hotkeys, section=None) -> None:
        """hotkeys: dicts {name, default, opt, func}."""
        if section is None:
            section = FileHelperModule.Ini.Config.Section.HOTKEYS
        Logger.Log("===> Validate MakeHotkey. ", LogLevel.VERYVERBOSE)
        for hkDef in hotkeys:
            # Read and validate
            confIniFile = FileHelper.GetConfFileLocation()
            value = cls.ForcePassthrough(str(IniRead(confIniFile, section, hkDef["name"], hkDef["default"])).strip())
            if value == "":
                Logger.Log(f"Hotkey {hkDef['name']} is empty in the conf file, left disabled.", LogLevel.VERBOSE)
                continue
            try:
                Hotkey(value, hkDef["func"], hkDef["opt"])
                cls.registeredKeys[hkDef["name"]] = value
            except Exception:
                if hkDef["default"] == "unassigned":
                    continue
                elif hkDef["default"] != "":
                    Logger.Log(f"Invalid hotkey in conf file for {hkDef['name']} ({value}).", LogLevel.ERROR)
                    Logger.Log("Using default: " + hkDef["default"], LogLevel.ERROR)
                    default = cls.ForcePassthrough(hkDef["default"])
                    Hotkey(default, hkDef["func"], hkDef["opt"])
                    cls.registeredKeys[hkDef["name"]] = default
                else:
                    Logger.Log(f"Secret hotkey in conf file for {hkDef['name']} ({value}) not defined.", LogLevel.VERBOSE)

    # =======================
    # Validate the Events.ini file
    # =======================
    @staticmethod
    def ValidateDate(date, section: str = ""):
        Logger.Log(f"===> ValidateDate: {date}", LogLevel.VERYVERBOSE)

        date = str(date)
        try:
            if re.match(r"^\d{8}$", date):
                normalized = date
            elif m := re.match(r"^(\d{4})-(\d{2})-(\d{2})$", date):
                normalized = m[1] + m[2] + m[3]
            elif m := re.match(r"^(\d{4})/(\d{2})/(\d{2})$", date):
                normalized = m[1] + m[2] + m[3]
            else:
                Logger.Log(f"Date format not recognized ({section}): {date}", LogLevel.WARN)
                return -1

            return DateAdd(normalized, 0, "Days")
        except ValueError:
            Logger.Log(f"Invalid date format ({section}): {date}.", LogLevel.WARN)
            return -1
