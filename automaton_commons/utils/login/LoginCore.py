"""LoginCore: the login lifecycle every game shares (log out, switch account, type the
credentials, press Start, wait until in game, puzzle / EULA / terms / maintenance).

A game's LoginManager extends this class and answers the hooks at the bottom: every PixelDef,
coordinate, key and game-specific step stays there. The popup hooks return the game's PixelDef,
or "" when the game has no such popup (the step is then skipped).
"""

from __future__ import annotations

import re
from collections.abc import Callable

from automaton_commons.gui.overlay.OverlayNotice import OverlayNotice
from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.i18n.Locale import Locale
from automaton_commons.LibCommon import SendKey
from automaton_commons.remote import LoginGate
from automaton_commons.remote.AccountLaunch import AccountLaunch
from automaton_commons.remote.RemoteProtocol import Refused
from automaton_commons.remote.RemoteRuns import HALTED_BY_LOGIN_LIMIT, RemoteRuns
from automaton_commons.screen.capture.LibOCR import LibOCR
from automaton_commons.screen.input.GameInput import Send, SendText
from automaton_commons.screen.navigation.ScreenNav import IsInScreen, ScreenNavError
from automaton_commons.utils.config.IniFile import IniRead
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.login.HumanWait import HumanWait
from automaton_commons.utils.login.LastLogin import LastLogin
from automaton_commons.utils.login.LastUsed import LastUsed
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_gui.config import Secrets
from automaton_gui.screens.settings.schema.IniFile import BatchIniReads
from yorha import Checkpoint, GetKeyState, Sleep, TickCount, WinExist
from yorha.vision.PixelGroup import AnyOf


def _SetNumLockState(on: bool) -> None:
    if GetKeyState("NumLock", "T") != on:
        Send("{NumLock}")


class LoginStopped(Refused):
    ERROR = ""

    def __init__(self) -> None:
        super().__init__(self.ERROR, Locale.Get(f"login.account_check.{self.ERROR}"))

    def __str__(self) -> str:
        return self.detail


# The game refuses every login for a while: trying again only makes it last longer.
class LoginLimited(LoginStopped):
    ERROR = "login_limit"


class ReconnectFailed(LoginStopped):
    ERROR = "reconnect_failed"


class DownloadFailed(LoginStopped):
    ERROR = "download_failed"


class LoginCore:
    LOGIN_RETRY_MS = 60000
    LOGIN_SCREEN_MS = 60000
    LOGIN_PROGRESS_MS = 2000
    START_RETRY_MS = 2500
    WORLD_POPUP_MS = 1500
    HUD_BACK_MS = 500
    RELOAD_ESC_MS = 400
    EMAIL_SETTLE_MS = 150

    # The area of the notice that says there were too many requests, None in a game without a known one. The text
    # scrolls through it, so any part of it counts.
    LOGIN_NOTICE = None
    LOGIN_LIMIT = re.compile(r"too\s*many\s*req|many\s*requests|refresh\s*the\s*page|h.{1,2}ufige\s*anfragen", re.IGNORECASE)

    # The slot a targeted run is logging into, None for the active account.
    loginSlot: str | None = None
    # The slot whose credentials this login typed, None when the game went in by itself.
    typedSlot: int | str | None = None

    # Called right after the click that leaves the world, None when nobody waits for it.
    onLeftWorld: Callable[[], None] | None = None

    @classmethod
    def GoToLoginScreen(cls) -> None:
        StatusOverlay.Step(Locale.Get("login.step.going_to_login_screen"))
        Logger.Log("+=+=+ GoToLoginScreen +=+=+", LogLevel.DEBUG)
        if cls._ReachWorld():
            cls.LeaveToLoginScreen()

    # Only the world leads to the login screen, so a menu is left first. False when the game is at the login already.
    @classmethod
    def _ReachWorld(cls) -> bool:
        # LaunchFlow imports this module
        from automaton_commons.utils.launch import LaunchFlow

        if cls.IsInGame(500):
            return True
        if cls.IsShown(cls.LoginBox(), 50) or cls.IsInLoginScreen(250):
            return False
        LaunchFlow.LauncherSuites.ReturnToWorld()
        if not cls.IsInGame(500):
            raise ScreenNavError("Couldn't get back to the world to log out")
        return True

    @classmethod
    def WaitLogOutReload(cls, loops: int = 10) -> None:
        Logger.Log("+=+=+ WaitLogOutReload +=+=+", LogLevel.DEBUG)
        if cls.IsLoginReloaded():
            return
        for _ in range(loops):
            SendKey("Esc")
            pressedAt = TickCount()
            while (TickCount() - pressedAt) < cls.RELOAD_ESC_MS:
                Checkpoint()
                if cls.IsLoginReloaded():
                    return

    # Depending on your state, it can ask for confirmation or directly show the saved acc switcher
    @classmethod
    def LogOutAccount(cls) -> None:
        StatusOverlay.Step(Locale.Get("login.step.switching_saved_account"))
        Logger.Log("+=+=+ LogOutAccount +=+=+", LogLevel.DEBUG)
        if cls.IsInLoginScreen(250):
            LastUsed.Forget()
            cls.SwitchSavedAccount()

    # False when nothing was typed: no login box or no usable credentials.
    @classmethod
    def LogIntoAccount(cls, num) -> bool:
        StatusOverlay.Step(Locale.Get("login.step.logging_into_account"))
        if not cls.IsShown(cls.LoginBox(), 500):
            return False
        LastUsed.Forget()
        OverlayNotice.Dismiss()
        Logger.Log("~~~~~~~~~~~~ LogIntoAccount ~~~~~~~~~~~~", LogLevel.DEBUG)
        Sleep(550)
        accountFile = FileHelper.GetAccountFileLocation()
        section = FileHelperModule.Ini.Accounts.Section.ACCOUNT + str(num)
        with BatchIniReads():
            mail = IniRead(accountFile, section, "mail", "")
            storedPasswd = IniRead(accountFile, section, "passwd", "")
        passwd = Secrets.Reveal(storedPasswd)
        if (storedPasswd != "") and (passwd == ""):
            Logger.Log(f"The password of account {num} was saved by another Windows user or PC;"
                       " type it again in Account settings. Skipping login.", LogLevel.ERROR)
            return False

        if (mail == "") or (passwd == ""):
            Logger.Log(f"No saved credentials for account {num}. Skipping login.", LogLevel.ERROR)
            return False

        if cls.loginSlot is not None:
            LoginGate.Pass()
        cls.FocusEmailField()
        # focusing a field selects its text: clear whatever was typed in it before
        SendKey("Delete")
        SendText(mail)
        Sleep(cls.EMAIL_SETTLE_MS)
        cls.FocusPasswordField()
        SendKey("Delete")
        SendText(passwd)
        Sleep(300)

        deadline = TickCount() + cls.LOGIN_RETRY_MS
        while TickCount() < deadline:
            Checkpoint()
            cls.ClickStartGame()
            if cls.WaitLoginProgress(cls.START_RETRY_MS) or (not cls.IsShown(cls.LoginBox(), 300)):
                break
            cls.StopIfLoginLimited()
            Logger.Log("Login dialog still open after pressing Start game, clicking again", LogLevel.VERBOSE)
        return True

    # Returns true once in game; false on puzzle, maintenance or when the login screen never showed (see LoginScreenMissing).
    @classmethod
    def FocusPasswordField(cls) -> None:
        SendKey("Tab")
        Sleep(150)

    @classmethod
    def LogIntoGame(cls, leaveSaved: bool = False) -> bool:
        StatusOverlay.Step(Locale.Get("login.step.logging_into_game"))
        Logger.Log("+=+=+ LogIntoGame +=+=+", LogLevel.DEBUG)
        Logger.Log("Waiting for the logging screen", LogLevel.VERBOSE)
        cls.typedSlot = None
        if leaveSaved:
            cls.LeaveSavedLogin()
        if not cls.BeginLogin():
            return cls.LoginScreenMissing()
        if not cls._ContinueLogin(False):
            return False
        while not IsInScreen(cls.InGameScreen(), cls.HUD_BACK_MS):
            Logger.Log("The world went away right after the login, waiting for it again", LogLevel.DEBUG)
            if not cls._ContinueLogin(False):
                return False
        # a run on a chosen account may still be on another one: AccountLaunch records it once its UID is read
        if (cls.loginSlot is None) and (cls.typedSlot is not None):
            LastUsed.Record(cls.typedSlot)
        return True

    # Logs the saved account out at the title screen, before its world loads. When that fails the login goes on with
    # it, and the UID check in game switches.
    @classmethod
    def LeaveSavedLogin(cls) -> None:
        deadline = TickCount() + cls.LOGIN_SCREEN_MS
        while TickCount() < deadline:
            Checkpoint()
            if cls.IsShown(cls.LoginBox(), 50):
                return
            # a splash screen can match the HUD's pixel, and no world loads before the title screen
            seen = cls.WaitLoginProgress(50)
            if (seen != "") and (seen is not cls.InGameScreen()):
                return
            if cls.IsInLoginScreen(50):
                try:
                    cls.LogOutAccount()
                except Exception as error:
                    Logger.Log(f"Could not log out at the title screen: {error}", LogLevel.WARN)
                return
            cls.AcceptUpdateNotice()

    @classmethod
    def BeginLogin(cls) -> bool:
        if not cls.IsInLoginScreen(cls.LOGIN_SCREEN_MS):
            return False
        cls.OnLoginScreen()
        return True

    @classmethod
    def _SlotToLogInto(cls):
        return AccountSettings.GetActive() if (cls.loginSlot is None) else cls.loginSlot

    @classmethod
    def _ContinueLogin(cls, triedCredentials: bool) -> bool:
        while True:
            Checkpoint()
            seen = cls.WaitLoginProgress(cls.LOGIN_PROGRESS_MS)
            # the HUD flashes before such a popup slides in: in game, give it the time to show
            waitMs = cls.WORLD_POPUP_MS if (seen is cls.InGameScreen()) else 0
            if cls.AnswerWorldPopup(waitMs):
                continue
            if seen is cls.InGameScreen():
                return True
            if (seen != "") and (seen is cls.MaintenancePopup()):
                if cls.IsInMaintenance():
                    return False
                continue
            cls.ExitIfGameClosed()
            if (seen != "") and (seen is cls.PuzzlePopup()):
                if cls.IsLoginPuzzle():
                    return False
                continue
            if (seen != "") and (seen is cls.EulaPopup()):
                if not cls.AcceptEula():
                    return False
                continue
            if (seen != "") and (seen is cls.TermsPopup()):
                if not cls.AcceptTerms():
                    return False
                continue

            if (not triedCredentials) and cls.IsShown(cls.LoginBox(), 50):
                triedCredentials = True
                slot = cls._SlotToLogInto()
                if not cls.LogIntoAccount(slot):
                    return False
                cls.typedSlot = slot
                StatusOverlay.Step(Locale.Get("login.step.logging_into_game"))
                continue

            # The world may have loaded since the poll; a click now would land as an attack.
            if cls.IsInGame(1):
                return True
            cls.StopIfLoginLimited()
            cls.AdvanceLogin()
            cls.AcceptUpdateNotice()
            cls.DismissEventPopup()

    # An agreement can appear before we ever observe the puzzle.
    @classmethod
    def WaitLoginProgress(cls, timeout: int):
        candidates = (cls.InGameScreen(), cls.PuzzlePopup(), cls.MaintenancePopup(), cls.EulaPopup(), cls.TermsPopup())
        progress = AnyOf(*[pixels for pixels in candidates if not isinstance(pixels, str)])
        progress.Wait(timeout, 0, False)
        return progress.matched

    @classmethod
    def StopIfLoginLimited(cls) -> None:
        if not cls.IsLoginLimited():
            return
        Logger.Log("The game refuses logins: too many requests", LogLevel.ERROR)
        RemoteRuns.MarkHalted(HALTED_BY_LOGIN_LIMIT)
        raise LoginLimited()

    @staticmethod
    def ExitIfGameClosed() -> None:
        from automaton_commons.gui.GuiBridge import GuiBridge
        from automaton_commons.utils.lifecycle.AppBootstrap import AppBootstrap

        if not WinExist(f"ahk_pid {FileHelper.GetGamePID()}"):
            GuiBridge.Alert(Locale.Get("login.game_closed.message"), Locale.Get("login.game_closed.title"))
            AppBootstrap.ExitApp()

    # ================================================
    # Functions for logging out, logging in,
    # relogging, etc etc
    # ================================================
    @classmethod
    def ExitGame(cls) -> None:
        StatusOverlay.Step(Locale.Get("login.step.logging_out"))
        Logger.Log("~~~~~~~~~~~~ Logging out of the game... please wait! ~~~~~~~~~~~~", LogLevel.DEBUG)
        cls.GoToLoginScreen()
        OverlayNotice.Dismiss()
        _SetNumLockState(False)
        cls.LogOutAccount()

    # A game's LeaveToLoginScreen calls it before it waits for the login screen.
    @staticmethod
    def LeftWorld() -> None:
        if LoginCore.onLeftWorld is not None:
            LoginCore.onLeftWorld()

    @staticmethod
    def SwitchLabel(num) -> str:
        return Locale.Get("login.switch_label").replace("{name}", AccountSettings.DisplayName(num))

    @classmethod
    def _LoginSlot(cls, num) -> bool:
        if not cls.LogIntoAccount(num):
            return False
        StatusOverlay.Step(cls.SwitchLabel(num))
        _SetNumLockState(True)
        if not cls._ContinueLogin(True):
            return False
        LastLogin.Record(AccountSettings.Read("uid", "", num))
        LastUsed.Record(num)
        return True

    @classmethod
    def SwitchAccount(cls, num) -> None:
        StatusOverlay.Step(cls.SwitchLabel(num))
        AccountSettings.SetActive(num)
        cls._LoginSlot(num)

    @classmethod
    def SwitchForRun(cls, account: str) -> bool:
        """Only AccountLaunch commits the active slot after reading the resulting in-game UID."""
        if not AccountSettings.IsDefined(account) or not Secrets.Reveal(AccountSettings.Read("passwd", "", account)):
            return False
        StatusOverlay.Step(cls.SwitchLabel(account))
        if not cls.IsShown(cls.LoginBox(), 500):
            cls.ExitGame()
        return cls._LoginSlot(account)

    # The account selector's pick: from the login form it logs straight in, from anywhere else it logs out first, unless
    # that account is the one in game.
    @classmethod
    def SwitchToAccount(cls, num) -> None:
        if cls._ReachWorld() and cls._IsAlreadyOn(num):
            Logger.Log(f"{AccountSettings.DisplayName(num)} is already in game, no login needed", LogLevel.DEBUG)
            AccountSettings.SetActive(num)
            LastUsed.Record(num)
            return
        if not cls.IsShown(cls.LoginBox(), 500):
            cls.ExitGame()
        cls.SwitchAccount(num)

    @staticmethod
    def _IsAlreadyOn(num) -> bool:
        StatusOverlay.Step(Locale.Get("login.step.checking_account"))
        return AccountLaunch.AlreadyOn(str(num))

    @classmethod
    def Relog(cls) -> None:
        StatusOverlay.Step(Locale.Get("login.step.relogging"))
        Logger.Log("~~~~~~~~~~~~ Relogging... please wait! ~~~~~~~~~~~~", LogLevel.DEBUG)
        cls.GoToLoginScreen()
        cls.LogIntoGame()

    @classmethod
    def AcceptEula(cls) -> bool:
        return cls._AcceptAgreement(cls.EulaPopup(), cls.ClickEulaAccept, "eula")

    @classmethod
    def AcceptTerms(cls) -> bool:
        return cls._AcceptAgreement(cls.TermsPopup(), cls.ClickTermsAccept, "terms")

    @staticmethod
    def _AcceptAgreement(popup, accept, kind: str) -> bool:
        if not popup.Wait(50):
            return True
        OverlayNotice.Dismiss()
        StatusOverlay.Step(Locale.Get(f"login.step.accepting_{kind}"))
        accept()
        if popup.Wait(1500):
            Logger.Log(f"{kind} still open after accepting, waiting!", LogLevel.WARN)
            if HumanWait.ForPopup(popup, Locale.Get(f"login.human.{kind}")):
                return False
        StatusOverlay.Step(Locale.Get("login.step.logging_into_game"))
        return True

    @classmethod
    def IsLoginPuzzle(cls):
        Logger.Log("~~~~~~~~~~~~ LoginPuzzle ~~~~~~~~~~~~", LogLevel.VERBOSE)
        popup = cls.PuzzlePopup()
        if cls.IsShown(popup, 50):
            OverlayNotice.Dismiss()
            if cls.SolveLoginPuzzle():
                Logger.Log("Solved the slide puzzle", LogLevel.INFO)
                return ""
            Logger.Log("Found a puzzle popup, waiting!", LogLevel.WARN)
            if HumanWait.ForPopup(popup, Locale.Get("login.human.puzzle"), cls.IsPuzzleRejected):
                Logger.Log("The puzzle was never solved, giving up", LogLevel.ERROR)
                return True
        return ""

    @staticmethod
    def IsPuzzleRejected() -> bool:
        from automaton_commons.utils.login.SlidePuzzle import IsCurrentPuzzleRejected

        return IsCurrentPuzzleRejected()

    @classmethod
    def SolveLoginPuzzle(cls) -> bool:
        from automaton_commons.utils.login.SlidePuzzle import SolveCurrentSlidePuzzle

        result = SolveCurrentSlidePuzzle()
        Logger.Log(f"Slide puzzle: state={result.state}, score={result.score:.3f}, "
                   f"distance={result.deltaImage}, thumb={result.thumbFrom}:{result.thumbTo}", LogLevel.INFO)
        return result.state == "passed"

    @classmethod
    def IsInMaintenance(cls):
        Logger.Log("~~~~~~~~~~~~ IsInMaintenance ~~~~~~~~~~~~", LogLevel.VERBOSE)
        if cls.IsShown(cls.MaintenancePopup(), 1000):
            Logger.Log("Game is in maintenance! Stopping!", LogLevel.ERROR)
            return True
        return ""

    @classmethod
    def IsInGame(cls, delay: int) -> bool:
        return IsInScreen(cls.InGameScreen(), delay)

    @staticmethod
    def IsShown(popup, delay: int) -> bool:
        return (not isinstance(popup, str)) and popup.Wait(delay)

    # =========================
    # Hooks a game overrides:
    # =========================

    # Must be implemented. IsInLoginScreen waits up to `delay` ms for its screen.
    @classmethod
    def IsInLoginScreen(cls, delay: int) -> bool:
        raise RuntimeError("LoginManager.IsInLoginScreen is not implemented")

    # The HUD that means in game: a PixelDef or group, always the same object so the login poll can tell it apart.
    @classmethod
    def InGameScreen(cls):
        raise RuntimeError("LoginManager.InGameScreen is not implemented")

    # From in game, back out to the login screen (including the wait until it shows).
    @classmethod
    def LeaveToLoginScreen(cls) -> None:
        raise RuntimeError("LoginManager.LeaveToLoginScreen is not implemented")

    # From the login screen, drop the saved account so another one can log in.
    @classmethod
    def SwitchSavedAccount(cls) -> None:
        raise RuntimeError("LoginManager.SwitchSavedAccount is not implemented")

    # True once the login form is back after dropping the saved account.
    @classmethod
    def IsLoginReloaded(cls) -> bool:
        raise RuntimeError("LoginManager.IsLoginReloaded is not implemented")

    @classmethod
    def LoginBox(cls):
        raise RuntimeError("LoginManager.LoginBox is not implemented")

    @classmethod
    def ClickStartGame(cls) -> None:
        raise RuntimeError("LoginManager.ClickStartGame is not implemented")

    # One step of pushing the game past its title screen, run every round of the in-game wait.
    @classmethod
    def AdvanceLogin(cls) -> None:
        raise RuntimeError("LoginManager.AdvanceLogin is not implemented")

    # Popups the game may not have: return "" to skip them.
    @classmethod
    def PuzzlePopup(cls):
        return ""

    @classmethod
    def EulaPopup(cls):
        return ""

    @classmethod
    def TermsPopup(cls):
        return ""

    @classmethod
    def MaintenancePopup(cls):
        return ""

    # True while the login screen says there were too many requests.
    @classmethod
    def IsLoginLimited(cls) -> bool:
        if cls.LOGIN_NOTICE is None:
            return False
        result = LibOCR.FromArea(cls.LOGIN_NOTICE, 2)
        return bool(result) and (cls.LOGIN_LIMIT.search(result.text) is not None)

    # Optional steps, empty by default.
    @classmethod
    def FocusEmailField(cls) -> None:
        pass

    @classmethod
    def ClickEulaAccept(cls) -> None:
        pass

    @classmethod
    def ClickTermsAccept(cls) -> None:
        pass

    # Runs once when the login screen shows up, before the in-game wait.
    @classmethod
    def OnLoginScreen(cls) -> None:
        pass

    # An update that has to be confirmed.
    @classmethod
    def AcceptUpdateNotice(cls) -> None:
        pass

    # Event / pull popups that cover the world.
    @classmethod
    def DismissEventPopup(cls) -> None:
        pass

    # A popup the world opens with that must be answered before anything else in the login reacts to it (ZZZ asks to
    # resume the fight a closed game left behind, and its banner reads as the login box). Waits up to `waitMs` for it;
    # True when one was answered.
    @classmethod
    def AnswerWorldPopup(cls, waitMs: int) -> bool:
        return False

    # What LogIntoGame returns when the login screen never showed up.
    @classmethod
    def LoginScreenMissing(cls) -> bool:
        return False
