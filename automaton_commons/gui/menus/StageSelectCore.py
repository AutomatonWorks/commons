"""StageSelectCore: stage-pick state and the picker flow; the game's energy math, bonus and extras come in
through StageSelectHooks (@host, a StageSelectHooksCore subclass)."""

from __future__ import annotations

import os

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.i18n.Locale import Locale
from automaton_commons.LibCommon import ActivateGame
from automaton_commons.utils.config.IniFile import IniApply, IniRead, IniReadSection
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.screen.ImageLoader import ImageLoader
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import TargetError

# @host: the game's State, StageSelectHooks, StageDatabase, StageTypeDatabase and config_block(), assigned by the game's main.
State = None
StageSelectHooks = None
StageDatabase = None
StageTypeDatabase = None
configBlock = None


# =======================================
# Save / load
# =======================================

def SaveState() -> None:
    gameState = State.GetInstance()

    Logger.Log("*** Saving state to file ***", LogLevel.DEBUG)
    savIniFile = FileHelper.GetSavFileLocation()
    section = FileHelperModule.Ini.Save.Section.STATE

    fields = ReadIniSection(savIniFile, section)
    fields["StageTypeID"] = gameState.GetStageTypeID()
    fields["StageID"] = gameState.GetStageID()
    gameState.SaveExtra(fields)

    # The AHK version wrote the section in one IniWrite (back-to-back writes collided with their own flush).
    IniApply(savIniFile, {(section, key): value for key, value in fields.items()})

    Logger.Log("*** Saved state to file ***", LogLevel.DEBUG)


def ReadIniSection(iniFile: str, section: str) -> dict:
    # A missing file or section reads as empty.
    return dict(IniReadSection(iniFile, section))


def LoadState() -> None:
    gameState = State.GetInstance()

    Logger.Log("*** Loading state from file ***", LogLevel.DEBUG)

    savIniFile = FileHelper.GetSavFileLocation()

    # Load state if file exists, else load defaults.
    if os.path.exists(savIniFile):
        # ini load
        iniStageTypeID = IniRead(savIniFile, FileHelperModule.Ini.Save.Section.STATE, "StageTypeID", 1)
        iniStageID = IniRead(savIniFile, FileHelperModule.Ini.Save.Section.STATE, "StageID", 1)
        Logger.Log(f"iniStageTypeID: {iniStageTypeID} - Type(iniStageTypeID): {type(iniStageTypeID).__name__}", LogLevel.VERBOSE)
        Logger.Log(f"iniStageID: {iniStageID} - Type(iniStageID): {type(iniStageID).__name__}", LogLevel.VERBOSE)

        # Validate ini
        stageTypeID = IniValidator.ValidateSavedStageType(iniStageTypeID)
        stageID = IniValidator.ValidateSavedStage(iniStageID, stageTypeID)

        Logger.Log(f"ValidateSaved stageTypeID: {stageTypeID} - Type(stageTypeID): {type(stageTypeID).__name__}", LogLevel.VERYVERBOSE)
        Logger.Log(f"ValidateSaved stageID: {stageID} - Type(stageID): {type(stageID).__name__}", LogLevel.VERYVERBOSE)

        # Load StageType state
        gameState.SetStageTypeID(stageTypeID)
        # Load Stage state
        gameState.SetStageID(stageID)

        gameState.LoadExtra(savIniFile)

        Logger.Log("*** Load state from file ***", LogLevel.DEBUG)


# =======================================
# Picker flow
# =======================================

class StageSelectHooksCore:
    """What a game overrides about the picker flow. A game defines
    `class StageSelectHooks(StageSelectHooksCore)` and overrides what differs."""

    # Name of the energy resource, as the preset confirmation shows it
    @staticmethod
    def EnergyLabel() -> str:
        return Locale.Get("stage_select.energy_label")

    # True when a remote dispatch left its pick behind for RunStageSelect to use
    @staticmethod
    def HasRemotePick() -> bool:
        return False

    # Resolves the remote pick, returns what RunStageSelect returns
    @staticmethod
    def RunRemotePick() -> bool:
        return True

    # Called before the picker opens
    @staticmethod
    def BeforePick(preset: bool) -> None:
        pass

    # Image file the picker shows before a stage is picked
    @staticmethod
    def PlaceholderImage() -> str:
        return "logo.png"

    # Amount the picker shows before the user touches it
    @staticmethod
    def DefaultAmount(typeID) -> int:
        return 0

    # The game's {"state","on","off","checked"} bonus, None for none
    @staticmethod
    def BonusJson() -> dict | None:
        return None

    # Called with the picker's reply before the pick is processed
    @staticmethod
    def OnPicked(reply: dict) -> None:
        pass

    # Applies the pick to the state and shows the confirmation. True on OK, false on Cancel (the picker is shown again)
    @staticmethod
    def ProcessSelection(typeID, stageID, amount) -> bool:
        gameState = State.GetInstance()
        gameState.SetStageTypeID(typeID)
        gameState.SetStageID(stageID)
        SaveState()
        return True

    # Called after a preset pick was written to the account
    @staticmethod
    def OnPresetSaved() -> None:
        pass


def _IntReply(reply, key: str) -> int:
    value = GuiBridge.JsonNum(reply, key)
    return 0 if (value == "") else value


# Open the stage picker (blocking) and resolve the selection. Returns
# true when the user confirmed combat, false when they closed/cancelled the
# picker. Cancelling the post-pick confirm re-shows the picker.
def RunStageSelect() -> bool:
    if StageSelectHooks.HasRemotePick():
        return StageSelectHooks.RunRemotePick()

    if not GuiBridge.IsConnected():
        Logger.Log("GUI host not connected; cannot open stage select.", LogLevel.WARN)
        return False

    Logger.Log("----> RunStageSelect Start", LogLevel.DEBUG)
    LoadState()
    StageSelectHooks.BeforePick(False)

    while True:
        reply = GuiBridge.RequestWhileShown("show_stage_select", StageSelectPayload())
        if GuiBridge.JsonStr(reply, "type") != "stage_confirmed":
            Logger.Log("<---- RunStageSelect End (cancelled)", LogLevel.DEBUG)
            return False

        typeID = _IntReply(reply, "typeId")
        stageID = _IntReply(reply, "stageId")
        amount = _IntReply(reply, "amount")

        StageSelectHooks.OnPicked(reply)

        if StageSelectHooks.ProcessSelection(typeID, stageID, amount):
            try:
                ActivateGame()
            except TargetError:
                pass
            Logger.Log("<---- RunStageSelect End (confirmed)", LogLevel.DEBUG)
            return True


# Open the picker for the preset launch modes. Stage only: the run spends
# whatever energy the account has, so there is nothing to ask for.
# Writes the pick to the active account (Accounts.ini) - what PlayGameDailiesEnergyPreset
# and DoDailiesEnergyPreset read via PresetStageIDs() - and to the sav's [State].
# The picker only offers the types the game's StageTypeDatabase.PresetAllowed lets the preset farm.
# Returns false when the user backs out, which aborts the launch.
def RunPresetStageSelect() -> bool:
    if not GuiBridge.IsConnected():
        Logger.Log("GUI host not connected; cannot open preset stage select.", LogLevel.WARN)
        return False

    Logger.Log("----> RunPresetStageSelect Start", LogLevel.DEBUG)
    LoadState()
    PreselectPresetStage()
    StageSelectHooks.BeforePick(True)

    while True:
        reply = GuiBridge.RequestWhileShown("show_stage_select", StageSelectPayload(True))
        if GuiBridge.JsonStr(reply, "type") != "stage_confirmed":
            Logger.Log("<---- RunPresetStageSelect End (cancelled)", LogLevel.DEBUG)
            return False

        typeID = _IntReply(reply, "typeId")
        stageID = _IntReply(reply, "stageId")

        if ShowPresetConfirmMsgBox(typeID, stageID):
            SavePresetStage(typeID, stageID)
            Logger.Log("<---- RunPresetStageSelect End (confirmed)", LogLevel.DEBUG)
            return True


# The preset modes ask for a stage unless this is a remote dispatch (nobody is
# sitting there to answer) or the account opted back into just running the
# configured one - and even then only once there IS one to run, so a fresh
# account still gets asked once and the toggle takes effect from the next
# launch.
def PresetStageChosen(isRemote) -> bool:
    if isRemote or PresetSkipReady():
        return True
    return RunPresetStageSelect()


def PresetSkipReady() -> bool:
    return IniValidator.ValidateBool(AccountSettings.Read("PresetModeSkipSelect", 0)) and (PresetStageIDs()[0] != 0)


# The account's configured preset stage - [typeId, stageId], or [0, 0] when
# not set up yet. The one place PlayGameDailiesEnergyPreset, DoDailiesEnergyPreset,
# LaunchOption.selected_preset_stage and PreselectPresetStage all resolve it
# from, so the "0 = not configured" sentinel and the validation range are
# defined once. `account` is a slot, "" the active one.
def PresetStageIDs(account="") -> list[int]:
    sTypeID = IniValidator.ValidateNumberOption(AccountSettings.Read("PresetModeStageTypeID", 0, account),
                                                    StageTypeDatabase.GetInstance().count(), 1)
    if sTypeID == 0:
        return [0, 0]
    stageDB = StageDatabase.GetInstance()
    stageID = IniValidator.ValidateNumberOption(AccountSettings.Read("PresetModeStageID", 0, account),
                                                   stageDB.CountByTypeID(sTypeID), 1)
    return [sTypeID, stageID]


# Point the picker at the stage the preset run would actually use, so reopening
# it shows the last preset pick rather than the last manual one.
def PreselectPresetStage() -> None:
    ids = PresetStageIDs()
    if ids[0] == 0:
        return
    gameState = State.GetInstance()
    gameState.SetStageTypeID(ids[0])
    gameState.SetStageID(ids[1])


def SavePresetStage(typeID, stageID) -> None:
    AccountSettings.Write(typeID, "PresetModeStageTypeID")
    AccountSettings.Write(stageID, "PresetModeStageID")
    StageSelectHooks.OnPresetSaved()

    gameState = State.GetInstance()
    gameState.SetStageTypeID(typeID)
    gameState.SetStageID(stageID)
    SaveState()


# The stage, plus the one line the picker showed instead of an amount field.
def ShowPresetConfirmMsgBox(typeID, stageID) -> bool:
    stageTypeDB = StageTypeDatabase.GetInstance()
    stageDB = StageDatabase.GetInstance()

    image = ""
    try:
        image = ImageLoader.Get(stageDB.GetImageByIDs(typeID, stageID) + ".png")
    except RuntimeError:
        pass

    details = {
        "image": image,
        "heading": stageDB.GetNameByID(typeID, stageID),
        "subheading": stageTypeDB.GetNameByID(typeID),
        "rows": [{"label": StageSelectHooks.EnergyLabel(), "value": Locale.Get("stage_select.preset_all_available")}],
    }
    return GuiBridge.Confirm("", "", 0, "", details)


# Has the GUI build the picker hidden with the current payload, so the first one only reloads it.
def PrepareStageSelect() -> None:
    if GuiBridge.IsConnected():
        GuiBridge.Send("prepare_stage_select", StageSelectPayload())


# The show_stage_select payload: the saved defaults, the energy block and the config block,
# which already carries the stage tables, badges and placeholder. The GUI stays dumb - it never reads the DB.
def StageSelectPayload(preset: bool = False) -> dict:
    gameState = State.GetInstance()
    defTypeID = gameState.GetStageTypeID()
    defaults = {"type_id": defTypeID, "stage_id": gameState.GetStageID(),
                "amount": StageSelectHooks.DefaultAmount(defTypeID)}

    return {
        "defaults": defaults,
        **StageDatabase.GetInstance().EnergyPayloadJson(StageSelectHooks.BonusJson()),
        "preset": 1 if preset else 0, "config": configBlock(),
    }
