"""LoginCore: the login lifecycle every game shares (log out, switch account, type the
credentials, press Start, wait until in game, puzzle / EULA / terms / maintenance).

A game's LoginManager extends this class and answers the hooks at the bottom: every PixelDef,
coordinate, key and game-specific step stays there. The popup hooks return the game's PixelDef,
or "" when the game has no such popup (the step is then skipped).
"""

from __future__ import annotations

from automaton_commons.gui.overlay.OverlayNotice import OverlayNotice
from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
from automaton_commons.i18n.Locale import Locale
from automaton_commons.LibCommon import SendKey
from automaton_commons.screen.input.GameInput import Send, SendText
from automaton_commons.screen.navigation.ScreenNav import IsInScreen
from automaton_commons.utils.config.IniFile import IniRead
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.login.HumanWait import HumanWait
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_gui.config import Secrets
from yorha import Checkpoint, GetKeyState, Sleep, TickCount, WinExist
from yorha.vision.PixelGroup import AnyOf


def _SetNumLockState(on: bool) -> None:
    if GetKeyState("NumLock", "T") != on:
        Send("{NumLock}")


class LoginCore:
    LOGIN_RETRY_MS = 60000
    LOGIN_SCREEN_MS = 60000
    LOGIN_PROGRESS_MS = 2000
    START_RETRY_MS = 2500
    WORLD_POPUP_MS = 1500
    RELOAD_ESC_MS = 400
    EMAIL_SETTLE_MS = 150

    @classmethod
    def GoToLoginScreen(cls) -> None:
        StatusOverlay.Step(Locale.Get("login.step.going_to_login_screen"))
        Logger.Log("+=+=+ GoToLoginScreen +=+=+", LogLevel.DEBUG)
        if cls.IsInGame(500):
            cls.LeaveToLoginScreen()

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
            cls.SwitchSavedAccount()

    # False when nothing was typed: no login box or no usable credentials.
    @classmethod
    def LogIntoAccount(cls, num) -> bool:
        StatusOverlay.Step(Locale.Get("login.step.logging_into_account"))
        if not cls.IsShown(cls.LoginBox(), 500):
            return False
        OverlayNotice.Dismiss()
        Logger.Log("~~~~~~~~~~~~ LogIntoAccount ~~~~~~~~~~~~", LogLevel.DEBUG)
        Sleep(550)
        accountFile = FileHelper.GetAccountFileLocation()
        section = FileHelperModule.Ini.Accounts.Section.ACCOUNT + str(num)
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
            Logger.Log("Login dialog still open after pressing Start game, clicking again", LogLevel.VERBOSE)
        return True

    # Returns true once in game; false on puzzle, maintenance or when the login screen never showed (see LoginScreenMissing).
    @classmethod
    def FocusPasswordField(cls) -> None:
        SendKey("Tab")
        Sleep(150)

    @classmethod
    def LogIntoGame(cls) -> bool:
        StatusOverlay.Step(Locale.Get("login.step.logging_into_game"))
        Logger.Log("+=+=+ LogIntoGame +=+=+", LogLevel.DEBUG)
        Logger.Log("Waiting for the logging screen", LogLevel.VERBOSE)
        if not cls.BeginLogin():
            return cls.LoginScreenMissing()
        return cls._ContinueLogin(False)

    @classmethod
    def BeginLogin(cls) -> bool:
        if not cls.IsInLoginScreen(cls.LOGIN_SCREEN_MS):
            return False
        cls.OnLoginScreen()
        return True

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
                cls.IsInMaintenance()
                return False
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
                if not cls.LogIntoAccount(AccountSettings.GetActive()):
                    return False
                StatusOverlay.Step(Locale.Get("login.step.logging_into_game"))
                continue

            # The world may have loaded since the poll; a click now would land as an attack.
            if cls.IsInGame(1):
                return True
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
        _SetNumLockState(False)
        cls.LogOutAccount()

    @staticmethod
    def SwitchLabel(num) -> str:
        name = AccountSettings.Read("AccountName", "", num)
        if name == "":
            name = Locale.Get("login.account_n").replace("{n}", str(num))
        return Locale.Get("login.switch_label").replace("{name}", name)

    @classmethod
    def SwitchAccount(cls, num) -> None:
        StatusOverlay.Step(cls.SwitchLabel(num))
        AccountSettings.SetActive(num)
        if not cls.LogIntoAccount(num):
            return
        StatusOverlay.Step(cls.SwitchLabel(num))
        _SetNumLockState(True)
        cls._ContinueLogin(True)

    # The account selector's pick: from the login form it logs straight in, from anywhere else it logs out first.
    @classmethod
    def SwitchToAccount(cls, num) -> None:
        if not cls.IsShown(cls.LoginBox(), 500):
            cls.ExitGame()
        cls.SwitchAccount(num)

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
            if HumanWait.ForPopup(popup, Locale.Get("login.human.puzzle")):
                Logger.Log("The puzzle was never solved, giving up", LogLevel.ERROR)
                return True
        return ""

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
