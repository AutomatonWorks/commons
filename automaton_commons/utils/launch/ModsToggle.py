"""ModsToggle: keeps XXMI mods out of the way while a macro runs.
3dmigoto flips $costume_mods with a key (a blind cycle), so the state is read from d3dx_user.ini:
ensure() turns the variable into a persist one and shortens the autosave interval in the
importer's d3dx.ini, and 3dmigoto then dumps the live value into d3dx_user.ini. ensure()
also writes the conf's ModsToggleKey into the importer's [KeyToggleMods] binding.

  configure(importer)   ZZMI / GIMI / SRMI, called once at startup; every other call is inert without it
  launch()              starts the game through XXMI when the conf asks for it, true if it did
  begin() / end()       the outermost macro starts / the macro stack is empty (MacroStack.run_macro)
  status()              {text, level} for the overlay, level is "on", "off", "unknown" or "" (not applicable)

Mods that were already off when a macro starts are left off afterwards.
"""

from __future__ import annotations

import atexit
import ctypes
import ntpath
import os
import re
import threading
from ctypes import wintypes

from automaton_commons.screen.input.GameInput import Send
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.launch.XxmiLaunchOptions import XxmiLaunchOptions
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import Run, SetTimer, SetTimerOnOwnThread, Sleep, TickCount, WinActivate

_KEY_NAMES = {"esc": "ESCAPE", "enter": "RETURN", "pgup": "PRIOR", "pgdn": "NEXT", "ins": "INSERT", "del": "DELETE",
              "backspace": "BACK"}
_MODIFIER_NAMES = {"^": ("Ctrl", "CTRL "), "!": ("Alt", "ALT "), "+": ("Shift", "SHIFT ")}
_RAW_VK = re.compile(r"^vk([0-9a-f]{2})$", re.IGNORECASE)
TH32CS_SNAPMODULE = 0x08
TH32CS_SNAPMODULE32 = 0x10


def _MigotoKeyName(raw: str) -> str:
    vk = _RAW_VK.match(raw)
    if vk:
        return "0x" + vk[1].upper()
    return _KEY_NAMES[raw.lower()] if (raw.lower() in _KEY_NAMES) else raw.upper()


class _ModuleEntry32W(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("th32ModuleID", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("GlblcntUsage", wintypes.DWORD), ("ProccntUsage", wintypes.DWORD), ("modBaseAddr", ctypes.c_void_p),
                ("modBaseSize", wintypes.DWORD), ("hModule", wintypes.HMODULE), ("szModule", ctypes.c_wchar * 256),
                ("szExePath", ctypes.c_wchar * 260)]


def _FileStamp(path: str) -> str:
    info = os.stat(path)
    return f"{info.st_mtime_ns}:{info.st_size}"


class ModsToggle:
    VARIABLE = "$costume_mods"
    SAVE_INTERVAL = 1
    SETTLE_MS = 4000
    IDLE_MS = 3000
    ATTEMPTS = 3
    INJECTED_TTL_MS = 2000

    _importer = ""
    _modsOff = False
    _target = 0
    _retriesLeft = 0
    _expected = ""
    _expectedAt = 0
    _stateStamp = ""
    _stateValue = ""
    _patchStamp = ""
    _patched = False
    _injectedPid = 0
    _injectedTick = 0
    _injectedValue = False
    # begin/end run on the macro thread, the restore and verify timers on the timer thread.
    _lock = threading.RLock()

    @classmethod
    def Configure(cls, importer: str) -> None:
        cls._importer = importer
        atexit.register(cls._OnExit)

    @classmethod
    def Launch(cls) -> bool:
        if not cls._Wanted():
            return False
        cls.Ensure()
        XxmiLaunchOptions.Apply(cls._Conf("xxmi_exe", ""), cls._importer)
        Run(f'"{cls._Conf("xxmi_exe", "")}" --nogui --xxmi {cls._importer} --silent_update')
        return True

    @classmethod
    def Ensure(cls) -> None:
        folder = cls._Folder()
        cls._PatchFile(folder + "\\d3dx.ini", cls._WithPersist)
        migoto = cls._Binding()["migoto"]
        for name in ["KeyBindings.ini", "main.ini"]:
            cls._PatchFile(folder + "\\Core\\" + cls._importer + "\\" + name,
                            lambda text: re.sub(r"(?im)(^\[KeyToggleMods\][^\[]*?^[ \t]*Key[ \t]*=)[^\r\n]*",
                                                lambda m: m[1] + " " + migoto, text))

    @classmethod
    def _WithPersist(cls, text: str) -> str:
        text = re.sub(r"(?m)^(global\s+)(" + re.escape(cls.VARIABLE) + r"\s*=)", r"\1persist \2", text)
        return re.sub(r"(?m)^(settings_auto_save_interval\s*=\s*)\d+", lambda m: m[1] + str(cls.SAVE_INTERVAL), text)

    @classmethod
    def _Binding(cls) -> dict:
        raw = str(cls._KeyConf()).strip().lstrip("~$*")
        mods = []
        migotoMods = ""
        while (len(raw) > 1) and (raw[0] in "^!+"):
            name, migotoName = _MODIFIER_NAMES[raw[0]]
            mods.append(name)
            migotoMods += migotoName
            raw = raw[1:]
        migotoKey = _MigotoKeyName(raw)
        return {"mods": mods, "key": raw, "migoto": (migotoMods if (migotoMods != "") else "no_modifiers ") + migotoKey}

    @classmethod
    def _SendToggle(cls) -> None:
        from automaton_commons.LibCommon import SendKey
        binding = cls._Binding()
        for modifier in binding["mods"]:
            Send("{" + modifier + " down}")
        SendKey(binding["key"])
        for modifier in binding["mods"]:
            Send("{" + modifier + " up}")

    @staticmethod
    def _KeyConf():
        return SettingsCache.Read(FileHelper.GetConfFileLocation(), FileHelperModule.Ini.Config.Section.GAME_KEYS, "mods_toggle_key", "F6")

    @staticmethod
    def _PatchFile(path: str, transform) -> None:
        if not os.path.exists(path):
            return
        try:
            with open(path, encoding="utf-8", newline="") as file:
                text = file.read()
            patched = transform(text)
            if patched != text:
                with open(path, "w", encoding="utf-8", newline="") as file:
                    file.write(patched)
                Logger.Log("Patched " + path, LogLevel.DEBUG)
        except (OSError, UnicodeError) as e:
            Logger.Log(f"Could not patch {path}: {e}", LogLevel.DEBUG)

    @classmethod
    def Begin(cls) -> None:
        if not cls._Wanted():
            return
        with cls._lock:
            if cls._modsOff:
                SetTimer(cls._Restore, 0)
                return
            if cls._Controllable() and (cls._EffectiveState() == 1):
                cls._modsOff = True
                cls._Toggle(0, cls.ATTEMPTS - 1)

    @classmethod
    def End(cls) -> None:
        if cls._modsOff:
            SetTimer(cls._Restore, -cls.IDLE_MS)

    @classmethod
    def Status(cls) -> dict:
        from automaton_commons.i18n.Locale import Locale
        if not cls._Wanted():
            return {"text": "", "level": ""}
        if not cls._Injected():
            return {"text": Locale.Get("overlay.mods.disabled"), "level": "off"}
        state = cls._EffectiveState()
        if state == 1:
            return {"text": Locale.Get("overlay.mods.enabled"), "level": "on"}
        if state == 0:
            return {"text": Locale.Get("overlay.mods.disabled"), "level": "off"}
        return {"text": Locale.Get("overlay.mods.unknown"), "level": "unknown"}

    @classmethod
    def _Restore(cls) -> None:
        with cls._lock:
            if not cls._modsOff:
                return
            cls._modsOff = False
            if cls._Controllable() and (cls._EffectiveState() == 0):
                cls._Toggle(1, cls.ATTEMPTS - 1)

    @classmethod
    def _OnExit(cls) -> None:
        if (not cls._modsOff) or (not cls._Controllable()) or (cls._EffectiveState() != 0):
            return
        try:
            WinActivate(f"ahk_pid {FileHelper.GetGamePID()}")
        except Exception:
            pass
        Sleep(100)
        cls._SendToggle()

    @classmethod
    def _Toggle(cls, target: int, retriesLeft: int) -> None:
        from automaton_commons.LibCommon import ActivateGame
        cls._target = target
        cls._retriesLeft = retriesLeft
        cls._expected = target
        cls._expectedAt = TickCount()
        ActivateGame()
        cls._SendToggle()
        # a macro that starts meanwhile clears the macro timers, and a missed press would never be retried
        SetTimerOnOwnThread(cls._Verify, -cls.SETTLE_MS, "mods-toggle")

    @classmethod
    def _Verify(cls) -> None:
        with cls._lock:
            # a newer press came while this check waited for the lock, and has its own
            if (TickCount() - cls._expectedAt) < cls.SETTLE_MS:
                return
            target = cls._target
            retriesLeft = cls._retriesLeft
            if cls._State() == target:
                Logger.Log(f"Mods {'enabled' if target else 'disabled'} through {cls._Binding()['migoto']}", LogLevel.DEBUG)
                return
            if (retriesLeft > 0) and cls._Controllable():
                cls._Toggle(target, retriesLeft - 1)
                return
            cls._expected = ""
            if target == 0:
                cls._modsOff = False
            Logger.Log("The mods state did not change after pressing " + cls._Binding()["migoto"], LogLevel.WARN)

    @classmethod
    def _EffectiveState(cls):
        if (cls._expected != "") and ((TickCount() - cls._expectedAt) < cls.SETTLE_MS):
            return cls._expected
        return cls._State()

    @classmethod
    def _Controllable(cls) -> bool:
        return bool(FileHelper.GetGamePID()) and cls._Injected() and (cls._State() != "")

    @classmethod
    def _Wanted(cls) -> bool:
        return (cls._importer != "") and cls.Enabled()

    @classmethod
    def Enabled(cls) -> bool:
        """The settings ask for a launch with mods: an XXMI exe that exists and "Launch with mods" ticked."""
        path = str(cls._Conf("xxmi_exe", ""))
        return (path != "") and os.path.exists(path) and IniValidator.ValidateBool(cls._Conf("xxmi_enabled", 1))

    @classmethod
    def LauncherPath(cls) -> str:
        return cls._Conf("xxmi_exe", "")

    @staticmethod
    def _Conf(key: str, default):
        return SettingsCache.Read(FileHelper.GetConfFileLocation(), FileHelperModule.Ini.Config.Section.GENERAL, key, default)

    @classmethod
    def _Folder(cls) -> str:
        folder = str(cls._Conf("xxmi_exe", ""))
        for _ in range(3):
            folder = ntpath.dirname(folder)
        return folder + "\\" + cls._importer

    @classmethod
    def _State(cls):
        folder = cls._Folder()
        if not cls._IsPatched(folder + "\\d3dx.ini"):
            return ""
        userIni = folder + "\\d3dx_user.ini"
        try:
            stamp = _FileStamp(userIni)
            if stamp != cls._stateStamp:
                with open(userIni, encoding="utf-8", errors="replace", newline="") as file:
                    text = file.read()
                found = re.search(r"(?mi)^" + re.escape(cls.VARIABLE) + r"\s*=\s*(\d+)", text)
                cls._stateValue = int(found[1]) if found else ""
                cls._stateStamp = stamp
        except OSError:
            return ""
        return cls._stateValue

    @classmethod
    def _IsPatched(cls, iniPath: str) -> bool:
        try:
            stamp = _FileStamp(iniPath)
            if stamp != cls._patchStamp:
                with open(iniPath, encoding="utf-8", errors="replace", newline="") as file:
                    text = file.read()
                cls._patched = re.search(r"(?mi)^global\s+persist\s+" + re.escape(cls.VARIABLE) + r"\s*=", text) is not None
                cls._patchStamp = stamp
        except OSError:
            return False
        return cls._patched

    @classmethod
    def _Injected(cls) -> bool:
        pid = FileHelper.GetGamePID()
        if not pid:
            return False
        if (pid == cls._injectedPid) and ((TickCount() - cls._injectedTick) < cls.INJECTED_TTL_MS):
            return cls._injectedValue
        cls._injectedPid = pid
        cls._injectedTick = TickCount()
        cls._injectedValue = cls._ImporterDllLoadedOrUnreadable(pid)
        return cls._injectedValue

    @classmethod
    def _ImporterDllLoadedOrUnreadable(cls, pid: int) -> bool:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
        if (snapshot is None) or (snapshot == wintypes.HANDLE(-1).value):
            return True
        entry = _ModuleEntry32W()
        entry.dwSize = ctypes.sizeof(_ModuleEntry32W)
        needle = "\\" + cls._importer + "\\d3d11.dll"
        found = False
        more = kernel32.Module32FirstW(snapshot, ctypes.byref(entry))
        while more:
            if needle.lower() in entry.szExePath.lower():
                found = True
                break
            more = kernel32.Module32NextW(snapshot, ctypes.byref(entry))
        kernel32.CloseHandle(snapshot)
        return found
