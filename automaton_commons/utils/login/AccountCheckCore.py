"""AccountCheckCore: which account is in the game, told by the UID it prints in the bottom right corner. A game's
AccountCheck sets the attributes below and registers Adapter() as AccountLaunch.adapter."""

import os
import re

from automaton_commons.remote.AccountLaunch import AccountAdapter
from automaton_commons.screen.capture.LibOCR import LibOCR
from automaton_commons.screen.capture.ScreenSnapshot import ScreenSnapshot
from automaton_commons.screen.navigation.ScreenNav import IsInScreen
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.launch.ModsToggle import ModsToggle
from automaton_commons.utils.login.LastLogin import LastLogin, SavedLogin
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import Sleep, TickCount


class AccountCheckCore:
    # the launch modes the manager may start on a chosen account
    MODES: tuple[str, ...] = ()
    LAUNCHER = None
    LOGIN = None
    UID_AREA = None
    # LibOCR.Scan transforms, tried in this order until two of them read the same UID
    TRANSFORMS: tuple[dict, ...] = ()

    # room for ModsToggle's second try, 4 s after a missed key press
    READ_MS = 10000
    QUIET_READ_MS = 3000
    RETRY_MS = 250
    # the OCR may see a stray mark after the last digit
    UID = re.compile(r"(?:^|\D)(\d{8,10})\W*$")
    PICTURE = "uid_unreadable.png"
    UNKNOWN_PICTURE = "uid_unknown.png"
    # time for the scenery behind the text to change
    REREAD_PAUSE_MS = 1000
    REREADS = 3

    @classmethod
    def Adapter(cls) -> AccountAdapter:
        return AccountAdapter(cls.MODES, cls.CurrentUid, cls.LOGIN.SwitchForRun, cls.GameLogin, cls.SeenUid)

    # The last account by the files or registry of the closed game, None when they do not tell.
    @classmethod
    def GameLogin(cls) -> SavedLogin | None:
        return None

    @classmethod
    def CurrentUid(cls) -> str | None:
        if cls.LAUNCHER.EnterGame():
            # a mod can hide the UID, and a game this run opened loaded its mods after the macro turned them off
            ModsToggle.Begin()
            return cls._ReadConfirmedUid() or cls._ReadUidInQuietScreen()
        return "" if cls.LOGIN.IsShown(cls.LOGIN.LoginBox(), 500) else None

    # Two transforms can share a misread: a UID in no slot counts only when the next reading repeats it.
    @classmethod
    def _ReadConfirmedUid(cls) -> str | None:
        uid = cls.ReadUid(cls.READ_MS)
        if (uid is None) or LastLogin.SlotOf(uid):
            return uid
        cls._KeepPicture(cls.UNKNOWN_PICTURE, f"UID {SavedLogin(uid)} is in no account slot, reading it again")
        for _ in range(cls.REREADS):
            Sleep(cls.REREAD_PAUSE_MS)
            again = cls.ReadUid(cls.QUIET_READ_MS)
            if (again is not None) and ((again == uid) or LastLogin.SlotOf(again)):
                Logger.Log(f"Unknown UID {'confirmed' if (again == uid) else 'was a misread'}", LogLevel.DEBUG)
                return again
            uid = again or uid
        return None

    # One look, not LOGIN.IsInGame: HSR waits a second in it, and the switcher opens only after this.
    @classmethod
    def SeenUid(cls) -> str | None:
        return cls._ReadOnce() if IsInScreen(cls.LOGIN.InGameScreen(), 1) else None

    # A game whose UID shows over a dark menu opens it here and returns True.
    @classmethod
    def OpenQuietScreen(cls) -> bool:
        return False

    @classmethod
    def _ReadUidInQuietScreen(cls) -> str | None:
        cls._KeepPicture(cls.PICTURE, "No UID read in game")
        if not cls.OpenQuietScreen():
            return None
        uid = cls.ReadUid(cls.QUIET_READ_MS)
        Logger.Log(f"UID {'read' if uid else 'not read either'} in the quiet screen", LogLevel.INFO)
        return uid if cls.LAUNCHER.EnterGame() else None

    # What the reader had in front of it, next to the log.
    @classmethod
    def _KeepPicture(cls, name: str, reason: str) -> None:
        from PySide6.QtGui import QImage

        area = cls.UID_AREA.Require()
        frame = ScreenSnapshot.LiveArea(*area.GetTopLeftCoords(), *area.GetBottomRightCoords())
        path = os.path.join(os.path.dirname(FileHelper.GetLogFileLocation()), name)
        QImage(frame.pixels.tobytes(), frame.width, frame.height, frame.width * 4, QImage.Format.Format_RGB32).save(path)
        Logger.Log(f"{reason}, what it looked like: {path}", LogLevel.WARN)

    @classmethod
    def ReadUid(cls, readMs: int) -> str | None:
        deadline = TickCount() + readMs
        while True:
            uid = cls._ReadOnce()
            if (uid is not None) or (TickCount() >= deadline):
                return uid
            Sleep(cls.RETRY_MS)

    # A misread digit would log a right account out, so two different reads have to agree.
    @classmethod
    def _ReadOnce(cls) -> str | None:
        area = cls.UID_AREA.Require()
        left, top = area.GetTopLeftCoords()
        right, bottom = area.GetBottomRightCoords()
        seen = set()
        for transform in cls.TRANSFORMS:
            result = LibOCR.Scan(left, top, right - left, bottom - top, "", (transform,))
            match = cls.UID.search(re.sub(r"\s", "", result.text)) if result else None
            if match is None:
                continue
            uid = match.group(1)
            if uid in seen:
                return uid
            seen.add(uid)
        return None
