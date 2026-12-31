"""AllAccounts: one launch mode played on several accounts, one after another, ending on the one picked as the last.

The window sends back the accounts in the order they are played. Only the last one opens its end screen, shows the
report (AccountsReport) and runs an end action; the others end like a run the manager's queue follows
(RemoteRuns.IsFollowed)."""

from __future__ import annotations

from collections.abc import Callable

from automaton_commons.gui.GuiBridge import GuiBridge
from automaton_commons.gui.menus.StageSelectCore import PresetStageIDs
from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.i18n.Locale import Locale
from automaton_commons.remote import RemoteSchema
from automaton_commons.remote.AccountLaunch import AccountLaunch
from automaton_commons.remote.RemoteProtocol import Refused
from automaton_commons.remote.RemoteRuns import RemoteRuns
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.launch import LauncherCore as LauncherCoreModule
from automaton_commons.utils.launch.LauncherCore import LauncherCore
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.login.LoginCore import LoginCore, LoginLimited
from automaton_commons.utils.reporting.AccountsReport import AccountsReport
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_gui.screens.settings.schema.IniFile import BatchIniReads
from yorha import MacroStopped, ProcessExist

END_SCREEN_KEY = "end_screen"


class _AccountCard:
    """The preset card of one account, shown once: before it is the active one its settings are read by its slot."""

    def __init__(self, slot: int, show: Callable[[], None]) -> None:
        self._slot = slot
        self._show = show
        self._isShown = False

    def Show(self) -> None:
        if self._isShown:
            return
        self._isShown = True
        with AccountSettings.ReadingAs(self._slot):
            self._show()


class AllAccounts:
    # Asks for the accounts, then runs `play` on each. `mode` is the launch mode played, for the account check.
    # `showCard` shows the preset card of the active account. False when the window was closed.
    @classmethod
    def Start(cls, label: str, mode: str, play: Callable[[], None], showCard: Callable[[], None]) -> bool:
        reply = GuiBridge.RequestWhileShown("show_all_accounts", cls.Payload(mode))
        if GuiBridge.JsonStr(reply, "type") != "all_accounts_chosen":
            return False
        slots = [int(slot) for slot in reply["slots"]]
        # saved like the launch menu's own team and stage picks
        AccountSettings.Write(int(reply["end_screen"]), END_SCREEN_KEY, slots[-1])
        Logger.Log(f"Accounts to play, in order: {slots}", LogLevel.INFO)
        StatusOverlay.RunMacro(label, lambda: cls._Run(slots, mode, play, showCard))
        return True

    # =======================================
    # The window
    # =======================================
    @classmethod
    @BatchIniReads()
    def Payload(cls, mode: str) -> dict:
        setting = cls._EndScreenSetting()
        active = AccountSettings.GetActive()
        accounts = []
        for slot in AccountSettings.DefinedSlots():
            problem = cls._Problem(slot, mode)
            accounts.append({
                "slot": slot,
                "name": AccountSettings.DisplayName(slot),
                "stage": "" if problem else cls._StageName(slot),
                "problem": problem,
                "last": slot == active,
                "end_screen": int(AccountSettings.Read(END_SCREEN_KEY, setting.default, slot) or 0),
            })
        endScreens = [[value, label] for value, label in zip(setting.values, setting.labels, strict=True)]
        return {"accounts": accounts, "end_screens": endScreens, "strings": GuiBridge.Strings()}

    # Why the account cannot be played with nobody there to answer, "" when it can.
    @staticmethod
    def _Problem(slot: int, mode: str) -> str:
        from automaton_commons.gui import ConfigPayloadCore

        account = str(slot)
        try:
            AccountLaunch.Check(account, mode)
        except Refused as refused:
            return Locale.Get(f"login.account_check.{refused.error}")
        if not AccountLaunch.Ready(account):
            return Locale.Get("gui.all_accounts.no_password")
        typeID, stageID = PresetStageIDs(slot)
        if 0 in (typeID, stageID):
            return Locale.Get("gui.all_accounts.no_stage")
        if not ConfigPayloadCore.StageTypeDatabase.GetInstance().PresetAllowed(typeID):
            return Locale.Get("gui.all_accounts.stage_not_allowed")
        return ""

    @staticmethod
    def _StageName(slot: int) -> str:
        from automaton_commons.gui import ConfigPayloadCore

        return ConfigPayloadCore.StageDatabase.GetInstance().GetNameByID(*PresetStageIDs(slot))

    # The account form's own row, so both offer the same screens.
    @staticmethod
    def _EndScreenSetting():
        for group in RemoteSchema.AccountGroups(GuiBridge.Strings()):
            for row in group.rows:
                for setting in row:
                    if setting.key == END_SCREEN_KEY:
                        return setting
        raise RuntimeError("The account settings have no end screen")

    # =======================================
    # The run
    # =======================================
    @classmethod
    def _Run(cls, slots: list[int], mode: str, play: Callable[[], None], showCard: Callable[[], None]) -> None:
        report = LauncherCoreModule.GlobalReport
        accounts = AccountsReport()
        report.accounts = accounts
        RemoteRuns.allAccountsRun = True
        LauncherCore.accountVerified = True
        try:
            for index, slot in enumerate(slots):
                isLast = index == (len(slots) - 1)
                RemoteRuns.accountFollows = not isLast
                name = AccountSettings.DisplayName(slot)
                accounts.Begin(name, isLast)
                Logger.Log(f"------------------- Account {index + 1}/{len(slots)}: {name} -------------------", LogLevel.INFO)
                if not cls._PlayOn(slot, mode, play, _AccountCard(slot, showCard)):
                    cls._ReportNotPlayed(accounts, slots[index + 1:])
                    return
        except MacroStopped:
            # before the accounts' reports are let go below
            report.RecordStopped()
            raise
        finally:
            # also when the run is stopped by hand
            RemoteRuns.accountFollows = False
            RemoteRuns.allAccountsRun = False
            LauncherCore.accountVerified = False
            LoginCore.onLeftWorld = None
            report.accounts = None

    # An account that fails does not stop the others. False when none of them could play either: the game refuses
    # logins, or it is closed.
    @staticmethod
    def _PlayOn(slot: int, mode: str, play: Callable[[], None], card: _AccountCard) -> bool:
        report = LauncherCoreModule.GlobalReport
        report.Clear()
        goOn = True
        try:
            LoginCore.onLeftWorld = card.Show
            if not ProcessExist(FileHelper.GetGamePID()):
                # while the game starts, as in a run on one account
                card.Show()
            AccountLaunch.Ensure(str(slot), mode)
            # the account was in game already
            card.Show()
            play()
            # an early way out of a suite leaves its report open
            if not report.ended:
                report.EndReport()
        except Refused as refused:
            report.Clear()
            goOn = not isinstance(refused, LoginLimited)
            LauncherCore.EndRunWithError(Locale.Get(f"login.account_check.{refused.error}"))
        except Exception as error:
            LauncherCore.EndRunWithException(error)
        return goOn and bool(ProcessExist(FileHelper.GetGamePID()))

    @staticmethod
    def _ReportNotPlayed(accounts: AccountsReport, slots: list[int]) -> None:
        for index, slot in enumerate(slots):
            accounts.Begin(AccountSettings.DisplayName(slot), index == (len(slots) - 1))
            LauncherCore.EndRunWithError(Locale.Get("report.account_not_played"))
