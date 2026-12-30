"""Game adapters opt in only for modes tested with live UID verification."""

from collections.abc import Callable
from dataclasses import dataclass

from automaton_commons.remote.RemoteProtocol import Refused
from automaton_commons.utils.login.LastLogin import LastLogin, SavedLogin
from automaton_gui.screens.settings.schema.IniFile import BatchIniReads


@dataclass(frozen=True)
class AccountAdapter:
    modes: tuple[str, ...]
    # Open or focus the game. Return a verified UID, "" for a recognized login form, or None if unknown.
    # A matching saved login name can avoid reauthentication, but never substitutes for the in-game UID.
    currentUid: Callable[[], str | None]
    switch: Callable[[str], bool]
    # The last account by the game's own files. Only asked while the game is closed.
    gameLogin: Callable[[], SavedLogin | None] = lambda: None
    # The UID on screen right now, None when there is none to read. Never touches the game.
    seenUid: Callable[[], str | None] = lambda: None


class AccountLaunch:
    adapter: AccountAdapter | None = None

    @classmethod
    def Modes(cls) -> list[str]:
        return list(cls.adapter.modes) if cls.adapter else []

    @classmethod
    def Ready(cls, account: str) -> bool:
        from automaton_commons.utils.login.AccountSettings import AccountSettings
        from automaton_gui.config import Secrets

        try:
            cls._BoundUid(account)
        except Refused:
            return False
        return AccountSettings.IsDefined(account) and bool(Secrets.Reveal(AccountSettings.Read("passwd", "", account)))

    # The UID saved in the slot. The same UID in two slots means one of them is wrong, so neither is trusted.
    @staticmethod
    @BatchIniReads()
    def _BoundUid(account: str) -> str:
        from automaton_commons.utils.config.IniFile import IniRead, IniReadSectionNames
        from automaton_commons.utils.storage import FileHelper as FileHelperModule
        from automaton_commons.utils.storage.FileHelper import FileHelper

        accountsFile = FileHelper.GetAccountFileLocation()
        own = (FileHelperModule.Ini.Accounts.Section.ACCOUNT + account).casefold()
        uid = str(IniRead(accountsFile, own, "uid", ""))
        if not (uid.isascii() and uid.isdecimal()):
            raise Refused("missing_account_uid", account)
        for section in IniReadSectionNames(accountsFile):
            if (section.casefold() != own) and (str(IniRead(accountsFile, section, "uid", "")) == uid):
                raise Refused("duplicate_account_uid", account)
        return uid

    @classmethod
    def Check(cls, account: str, mode: str) -> str:
        if (cls.adapter is None) or (mode not in cls.adapter.modes):
            raise Refused("unsupported_account_launch", mode)
        from automaton_commons.remote.RemoteSettings import RemoteSettings

        RemoteSettings.AccountSection(account)
        return cls._BoundUid(account)

    @classmethod
    def Ensure(cls, account: str, mode: str) -> None:
        from automaton_commons.utils.login.LoginCore import LoginCore

        expected = cls.Check(account, mode)
        LoginCore.loginSlot = account
        try:
            cls._Verify(account, expected)
        finally:
            LoginCore.loginSlot = None

    # For a run started at the PC: puts the active account in the game. False when it has no UID to compare with.
    @classmethod
    def EnsureActive(cls) -> bool:
        from automaton_commons.utils.login.AccountSettings import AccountSettings

        account = str(AccountSettings.GetActive())
        if (cls.adapter is None) or (not AccountSettings.IsDefined(account)):
            return True
        try:
            expected = cls._BoundUid(account)
        except Refused as refused:
            if refused.error != "missing_account_uid":
                raise
            return False
        cls._Verify(account, expected)
        return True

    # For a closed game: true when it most likely opens on another account and this one can be logged in instead.
    @classmethod
    def OpensOnAnother(cls, account: str) -> bool:
        if (cls.adapter is None) or (not cls.Ready(account)):
            return False
        likely = LastLogin.Likely(cls.adapter.gameLogin())
        return likely not in ("", cls._BoundUid(account))

    # One look at the screen: safe while a window is open or a person plays.
    @classmethod
    def IsSeenInGame(cls, account: str) -> bool:
        if cls.adapter is None:
            return False
        try:
            expected = cls._BoundUid(account)
        except Refused:
            return False
        return cls.adapter.seenUid() == expected

    # Only asked with the world on screen. False when the UID in game cannot be told or compared.
    @classmethod
    def AlreadyOn(cls, account: str) -> bool:
        if cls.adapter is None:
            return False
        try:
            expected = cls._BoundUid(account)
            return cls._ReadableUid(account) == expected
        except Refused:
            return False

    @classmethod
    def _Verify(cls, account: str, expected: str) -> None:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
        from automaton_commons.i18n.Locale import Locale
        from automaton_commons.utils.login.AccountSettings import AccountSettings
        from automaton_commons.utils.login.LastUsed import LastUsed

        StatusOverlay.Step(Locale.Get("login.step.checking_account"))
        adapter = cls.adapter
        current = cls._ReadableUid(account)
        if (current != expected) and ((not adapter.switch(account)) or (cls._ReadableUid(account) != expected)):
            raise Refused("account_verification_failed", account)
        AccountSettings.SetActive(int(account))
        LastUsed.Record(account)

    @classmethod
    def _ReadableUid(cls, account: str) -> str:
        uid = cls.adapter.currentUid()
        if uid is None:
            raise Refused("account_unreadable", account)
        LastLogin.Record(uid)
        return uid
