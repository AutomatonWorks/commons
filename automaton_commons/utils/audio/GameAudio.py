"""GameAudio: mutes the game the way the Windows volume mixer does, through the Core Audio session API.
Every audio session the game process owns on every active output device is muted or unmuted together.

  RegisterHotkey()  binds MuteGameHK from the conf to ToggleMute
  ToggleMute()      mutes the game, or unmutes it when it is already muted (MuteGameHK)
  muted()            "" while the game has no session in the mixer, else True / False; re-read every 2 s at most
"""

from __future__ import annotations

import ctypes
import threading
import uuid
from ctypes import wintypes

from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import TickCount

HRESULT = ctypes.c_long


def _Guid(text: str) -> ctypes.Array:
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def _ComCall(ptr: int, index: int, *args: tuple) -> None:
    """ComCall(index, ptr, ...): args are (ctype, value) pairs; raises OSError on a failed HRESULT."""
    vtable = ctypes.cast(ctypes.c_void_p(ptr), ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, *(argType for argType, _ in args))
    result = prototype(vtable[index])(ptr, *(value for _, value in args))
    if result < 0:
        raise OSError(result, f"COM call {index} failed: 0x{result & 0xFFFFFFFF:08X}")


def _Release(ptr: int) -> None:
    if ptr:
        vtable = ctypes.cast(ctypes.c_void_p(ptr), ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])(ptr)


def _Query(ptr: int, iid: str) -> int:
    out = ctypes.c_void_p()
    iidBuffer = _Guid(iid)
    _ComCall(ptr, 0, (ctypes.c_void_p, ctypes.addressof(iidBuffer)), (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(out)))
    return out.value or 0


class GameAudio:
    CLSID_DEVICE_ENUMERATOR = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
    IID_DEVICE_ENUMERATOR = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"
    IID_SESSION_MANAGER2 = "{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}"
    IID_SESSION_CONTROL2 = "{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}"
    IID_SIMPLE_VOLUME = "{87CE5498-68D6-44E5-9215-6DA47EF883D8}"
    E_RENDER = 0
    DEVICE_STATE_ACTIVE = 1
    CLSCTX_ALL = 0x17
    SESSION_STATE_EXPIRED = 2
    REFRESH_MS = 2000

    _muted = ""
    _readTick = 0
    # The hotkey thread mutes, the overlay thread reads.
    _lock = threading.Lock()

    @staticmethod
    def RegisterHotkey() -> None:
        IniValidator.MakeHotkey([
            {"name": "MuteGameHK", "default": "!m", "opt": "P10 T1", "func": lambda *_: GameAudio.ToggleMute()}
        ])

    @classmethod
    def ToggleMute(cls) -> None:
        volumes = cls._GameVolumes()
        if len(volumes) == 0:
            Logger.Log("The game has no entry in the volume mixer yet, nothing to mute.", LogLevel.WARN)
            return
        try:
            mute = not cls._AllMuted(volumes)
            for volume in volumes:
                _ComCall(volume, 5, (ctypes.c_int, int(mute)), (ctypes.c_void_p, None))
        finally:
            for volume in volumes:
                _Release(volume)
        with cls._lock:
            cls._muted = mute
            cls._readTick = TickCount()
        Logger.Log("Game muted." if mute else "Game unmuted.", LogLevel.INFO)

    @classmethod
    def Muted(cls):
        with cls._lock:
            if cls._readTick and ((TickCount() - cls._readTick) < cls.REFRESH_MS):
                return cls._muted
        volumes = cls._GameVolumes()
        try:
            state = "" if (len(volumes) == 0) else cls._AllMuted(volumes)
        finally:
            for volume in volumes:
                _Release(volume)
        with cls._lock:
            cls._muted = state
            cls._readTick = TickCount()
            return cls._muted

    @staticmethod
    def _AllMuted(volumes: list[int]) -> bool:
        for volume in volumes:
            muted = ctypes.c_int(0)
            _ComCall(volume, 6, (ctypes.POINTER(ctypes.c_int), ctypes.byref(muted)))
            if not muted.value:
                return False
        return True

    # ISimpleAudioVolume of every live session the game owns, on every active output device
    @classmethod
    def _GameVolumes(cls) -> list[int]:
        volumes: list[int] = []
        pid = FileHelper.GetGamePID()
        if not pid:
            return volumes
        ctypes.windll.ole32.CoInitializeEx(None, 0)
        enumerator = ctypes.c_void_p()
        collection = ctypes.c_void_p()
        try:
            hR = ctypes.windll.ole32.CoCreateInstance(
                ctypes.byref(_Guid(cls.CLSID_DEVICE_ENUMERATOR)), None, cls.CLSCTX_ALL,
                ctypes.byref(_Guid(cls.IID_DEVICE_ENUMERATOR)), ctypes.byref(enumerator))
            if hR < 0:
                raise OSError(hR, "CoCreateInstance failed")
            _ComCall(enumerator.value, 3, (ctypes.c_int, cls.E_RENDER), (ctypes.c_uint, cls.DEVICE_STATE_ACTIVE),
                      (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(collection)))
            deviceCount = wintypes.UINT(0)
            _ComCall(collection.value, 3, (ctypes.POINTER(wintypes.UINT), ctypes.byref(deviceCount)))
            for index in range(deviceCount.value):
                device = ctypes.c_void_p()
                _ComCall(collection.value, 4, (ctypes.c_uint, index), (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(device)))
                try:
                    cls._CollectSessions(device.value, pid, volumes)
                finally:
                    _Release(device.value)
        except OSError as e:
            Logger.Log("Could not read the volume mixer: " + str(e), LogLevel.WARN)
        finally:
            _Release(collection.value)
            _Release(enumerator.value)
        return volumes

    @classmethod
    def _CollectSessions(cls, device: int, pid: int, volumes: list[int]) -> None:
        manager = ctypes.c_void_p()
        sessions = ctypes.c_void_p()
        iidBuffer = _Guid(cls.IID_SESSION_MANAGER2)
        _ComCall(device, 3, (ctypes.c_void_p, ctypes.addressof(iidBuffer)),
                  (ctypes.c_uint, cls.CLSCTX_ALL), (ctypes.c_void_p, None), (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(manager)))
        try:
            _ComCall(manager.value, 5, (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(sessions)))
            sessionCount = ctypes.c_int(0)
            _ComCall(sessions.value, 3, (ctypes.POINTER(ctypes.c_int), ctypes.byref(sessionCount)))
            for index in range(sessionCount.value):
                control = ctypes.c_void_p()
                _ComCall(sessions.value, 4, (ctypes.c_int, index), (ctypes.POINTER(ctypes.c_void_p), ctypes.byref(control)))
                try:
                    cls._CollectSession(control.value, pid, volumes)
                finally:
                    _Release(control.value)
        finally:
            _Release(sessions.value)
            _Release(manager.value)

    @classmethod
    def _CollectSession(cls, control: int, pid: int, volumes: list[int]) -> None:
        state = ctypes.c_int(0)
        _ComCall(control, 3, (ctypes.POINTER(ctypes.c_int), ctypes.byref(state)))
        if state.value == cls.SESSION_STATE_EXPIRED:
            return
        control2 = _Query(control, cls.IID_SESSION_CONTROL2)
        try:
            sessionPid = wintypes.DWORD(0)
            _ComCall(control2, 14, (ctypes.POINTER(wintypes.DWORD), ctypes.byref(sessionPid)))
        finally:
            _Release(control2)
        if sessionPid.value == pid:
            volumes.append(_Query(control, cls.IID_SIMPLE_VOLUME))
