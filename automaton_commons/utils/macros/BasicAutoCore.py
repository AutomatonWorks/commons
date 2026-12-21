"""BasicAutoCore: the click helpers every game gets. A game's BasicAuto extends it with its own macros.
  AutoClick()  toggle: spams left click until the hotkey is pressed again, handy to skip dialogues
  ClickHere()  one left click at the cursor; posted as window messages when POSTED_CLICKS is on
  start()       registers the hold-to-click key (HoldClickHK, default XButton2) unless HoldClickEnabled is 0.
                Keybinds editor rows have a checkbox and a key; a save applies them at once.
  ReadToggledKey(keyName, enabledName, default)  the key of such a row, "" when switched off or cleared
  hotkey_name(key)  that key as a hotkey name that swallows it, for hotkey()
  ContextActionHotkey()  the hotkey name of the ContextActionHK row, "" when switched off
  StartContextToggle()   registers ContextActionToggleHK, which flips ContextActionOn at runtime, and the status bar indicator
  AutoDisableContext(active, mode)  switches the action off while a special mode is active and back on after, if it was on before
  StartUnsupportedContext()  the same for games without a contextual action: the key passes through and only logs
"""

from __future__ import annotations

import re

from automaton_commons.screen.input.GameInput import MouseClick
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage import FileHelper
from yorha import ControlClick, GetKeyState, Hotkey, MouseGetPos, Sleep, ThisHotkey

# @host: the game's conf file path, assigned by the game's main.
CONF_FILE = None


class BasicAutoCore:

    TOGGLE_CLICK = False
    AUTOCLICK_DELAY = 150
    KEY_PREFIXES = "~*$"
    # Set from AppBootstrap's postedClicks: the game's anti-cheat drops injected clicks but reads window messages
    POSTED_CLICKS = False

    @classmethod
    def AutoClick(cls) -> None:
        cls.TOGGLE_CLICK = not cls.TOGGLE_CLICK
        msg = "Enabled AutoClick!" if cls.TOGGLE_CLICK else "Disable AutoClick!"
        Logger.Log(msg, LogLevel.DEBUG)

        while True:
            if not cls.TOGGLE_CLICK:
                break
            cls.ClickHere()
            Sleep(cls.AUTOCLICK_DELAY)

    # A left click at the cursor, posted to the active window when the game needs it
    @staticmethod
    def ClickHere() -> None:
        if not BasicAutoCore.POSTED_CLICKS:
            MouseClick("left")
            return
        x, y = MouseGetPos()
        ControlClick(f"X{x} Y{y}", "A", "", "left", 1, "NA Pos")

    @classmethod
    def ReadToggledKey(cls, keyName: str, enabledName: str, default: str) -> str:
        section = FileHelper.Ini.Config.Section.HOTKEYS
        enabled = IniValidator.ValidateBool(SettingsCache.Read(CONF_FILE, section, enabledName, 1))
        raw = str(SettingsCache.Read(CONF_FILE, section, keyName, default)).strip()
        if (not enabled) or (raw == "") or (raw == "unassigned"):
            return ""
        return raw.lstrip(cls.KEY_PREFIXES)

    @staticmethod
    def HotkeyName(key: str) -> str:
        return key if ("&" in key) else ("*" + key)

    @staticmethod
    def PhysicalKey(hotkeyName: str) -> str:
        afterCombo = re.sub(r"^.*&\s*", "", hotkeyName)
        return re.sub(r"^[~*$!^+#<>]+", "", afterCombo)

    @classmethod
    def ContextActionHotkey(cls) -> str:
        key = cls.ReadToggledKey("ContextActionHK", "ContextActionEnabled", "RButton")
        return "" if (key == "") else cls.HotkeyName(key)

    ContextActionOn = True

    # Games with a contextual action call this after StatusOverlay.start(). Their binding code reads ContextActionOn.
    @staticmethod
    def StartContextToggle() -> None:
        # Not ported yet (gui/OverlayIndicators is in the overlay wave).
        from automaton_commons.gui.overlay.OverlayIndicators import OverlayIndicators
        IniValidator.MakeHotkey([
            {"name": "ContextActionToggleHK", "default": "~Alt & Up", "opt": "P0 T1", "func": lambda *_: BasicAutoCore.ToggleContextAction()},
        ])
        OverlayIndicators.SetToggle("Context", lambda: BasicAutoCore.ContextActionStatus())

    # Games with no contextual action yet: the key still passes through, it only logs.
    @classmethod
    def StartUnsupportedContext(cls) -> None:
        cls.StartContextToggle()
        contextHotkey = cls.ContextActionHotkey()
        if contextHotkey == "":
            return
        try:
            Hotkey("~" + contextHotkey, lambda *_: BasicAutoCore.LogUnsupportedContext(), "On")
        except Exception:
            Logger.Log(f"Invalid ContextActionHK in the conf file ({contextHotkey}).", LogLevel.ERROR)

    @staticmethod
    def LogUnsupportedContext() -> None:
        if BasicAutoCore.ContextActionOn:
            Logger.Log("Contextual action: unsupported in this game", LogLevel.DEBUG)

    # The mode name that switched the action off ("" when nobody did)
    ContextAutoDisabled = ""

    # For modes where the key must do its own thing (third person shooter). Call every tick with whether the mode is
    # active: it switches the action off on entering and back on at leaving, only if it was this that switched it off.
    @staticmethod
    def AutoDisableContext(active: bool, mode: str) -> None:
        if active and BasicAutoCore.ContextActionOn:
            BasicAutoCore.ContextActionOn = False
            BasicAutoCore.ContextAutoDisabled = mode
            Logger.Log(f"Contextual action: off ({mode})", LogLevel.INFO)
        elif (not active) and (BasicAutoCore.ContextAutoDisabled != ""):
            left = BasicAutoCore.ContextAutoDisabled
            BasicAutoCore.ContextActionOn = True
            BasicAutoCore.ContextAutoDisabled = ""
            Logger.Log(f"Contextual action: on ({left} left)", LogLevel.INFO)

    @staticmethod
    def ToggleContextAction() -> None:
        BasicAutoCore.ContextAutoDisabled = ""
        BasicAutoCore.ContextActionOn = not BasicAutoCore.ContextActionOn
        Logger.Log("Contextual action: " + ("on" if BasicAutoCore.ContextActionOn else "off"), LogLevel.INFO)

    # "" hides the indicator, else [on, note]
    @staticmethod
    def ContextActionStatus():
        if BasicAutoCore.ContextActionHotkey() == "":
            return ""
        return [BasicAutoCore.ContextActionOn, BasicAutoCore.ContextAutoDisabled]

    @classmethod
    def Start(cls) -> None:
        key = cls.ReadToggledKey("HoldClickHK", "HoldClickEnabled", "XButton2")
        if key == "":
            return
        try:
            Hotkey(cls.HotkeyName(key), lambda _name: BasicAutoCore.HoldClick(), "On")
        except Exception:
            Logger.Log(f"Invalid HoldClickHK in the conf file ({key}).", LogLevel.ERROR)

    @classmethod
    def HoldClick(cls) -> None:
        physical = cls.PhysicalKey(ThisHotkey())
        while GetKeyState(physical, "P"):
            cls.ClickHere()
            Sleep(BasicAutoCore.AUTOCLICK_DELAY)
