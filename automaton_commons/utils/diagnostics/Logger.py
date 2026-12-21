"""Logging helpers.

Every thread logs (macro, hotkeys, timers, GUI), so a line is formatted and written under one lock.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import sys
import threading
import traceback
import zipfile
from datetime import datetime

from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import FormatTime, Sleep


# ==============================================
# Log levels
# ==============================================
# string priority table for logging
class LogLevel:
    VERYVERBOSE = "VERYVERBOSE"
    VERBOSE = "VERBOSE"
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARN = "WARNING"
    ERROR = "ERROR"
    FATAL = "FATAL"


levelNum = {
    LogLevel.VERYVERBOSE: -1,
    LogLevel.VERBOSE: 0,
    LogLevel.DEBUG: 1,
    LogLevel.INFO: 2,
    LogLevel.WARN: 3,
    LogLevel.ERROR: 4,
    LogLevel.FATAL: 5,
}

# current log level (overridden by the main script after it reads the conf)
LOG_LEVEL = LogLevel.INFO

# enable .wait() logging
LOG_WAIT = True


# ==============================================
# ANSI console colors
# ==============================================
class AnsiColor:
    RESET = chr(0x1B) + "[0m"
    GRAY = chr(0x1B) + "[90m"
    RED = chr(0x1B) + "[31m"
    GREEN = chr(0x1B) + "[32m"
    YELLOW = chr(0x1B) + "[33m"
    CYAN = chr(0x1B) + "[36m"
    BRIGHT_RED = chr(0x1B) + "[91m"


# ==============================================
# Log rotation settings
# ==============================================
class LogRotation:
    LOG_SIZE_MB = 1
    LOG_MAX_FILES = 5


class Logger:
    vtEnabled = False
    OnLog = None
    logHandle = None
    logHandlePath = ""
    alerting = False
    _lock = threading.RLock()

    # Unhandled errors also land in the log, with timestamp and stack (AHK's OnError handler).
    @classmethod
    def LogException(cls, error: BaseException) -> None:
        stack = "".join(traceback.format_exception(type(error), error, error.__traceback__))
        cls.Log(f"Unhandled {type(error).__name__}: {error}\n{stack.rstrip()}", LogLevel.ERROR)

    @classmethod
    def LogUnhandled(cls, thrown, mode) -> None:
        try:
            if isinstance(thrown, BaseException):
                stack = "".join(traceback.format_exception(type(thrown), thrown, thrown.__traceback__))
                cls.Log(f"Unhandled {type(thrown).__name__} ({mode}): {thrown}\n{stack.rstrip()}", LogLevel.ERROR)
            else:
                cls.Log(f"Unhandled throw ({mode}): {thrown}", LogLevel.ERROR)
        except Exception:
            pass

    # Enable ANSI escape sequence processing on the console
    @classmethod
    def EnableVt(cls, hStdOut) -> None:
        if cls.vtEnabled:
            return
        if sys.platform != "win32":
            cls.vtEnabled = True
            return
        kernel32 = ctypes.windll.kernel32
        mode = ctypes.c_uint32(0)
        if kernel32.GetConsoleMode(hStdOut, ctypes.byref(mode)) and kernel32.SetConsoleMode(hStdOut, mode.value | 0x0004):
            cls.vtEnabled = True

    # ANSI foreground color for a log level
    @staticmethod
    def LevelColor(level: str) -> str:
        match level:
            case LogLevel.VERYVERBOSE | LogLevel.VERBOSE:
                return AnsiColor.GRAY
            case LogLevel.DEBUG:
                return AnsiColor.CYAN
            case LogLevel.INFO:
                return AnsiColor.GREEN
            case LogLevel.WARN:
                return AnsiColor.YELLOW
            case LogLevel.ERROR:
                return AnsiColor.RED
            case LogLevel.FATAL:
                return AnsiColor.BRIGHT_RED
            case _:
                return AnsiColor.RESET

    # Wrap timestamp - level - message in ANSI color codes for the console
    @classmethod
    def Colorize(cls, timestamp: str, level: str, message: str) -> str:
        levelColor = cls.LevelColor(level)

        msgColor = ""
        if (level == LogLevel.ERROR) or (level == LogLevel.FATAL):
            msgColor = AnsiColor.RED
        elif level == LogLevel.WARN:
            msgColor = AnsiColor.YELLOW

        return (AnsiColor.GRAY + timestamp + AnsiColor.RESET
                + " [" + levelColor + f"{level:<7}" + AnsiColor.RESET + "] "
                + msgColor + message + AnsiColor.RESET)

    @classmethod
    def PrintAscii(cls, asciiArt) -> None:
        for line in asciiArt:
            cls.Log(line, LogLevel.INFO)

    @staticmethod
    def ArrayToString(arr) -> str:
        return "[" + ", ".join(str(v) for v in arr) + "]"

    @classmethod
    def MapToString(cls, mp) -> str:
        parts = []
        for k, v in mp.items():
            vStr = cls.ArrayToString(v) if isinstance(v, list) else v
            parts.append(f"{k}: {vStr}")
        return "{" + ", ".join(parts) + "}"

    # Logs without all the boilerplate code
    @classmethod
    def Log(cls, message, level: str) -> None:
        if cls.OnLog:
            cls.OnLog(message, level)
        debugLevel = levelNum[LOG_LEVEL]
        if levelNum[level] < debugLevel:
            return

        now = datetime.now()
        timestamp = FormatTime(now.strftime("%Y%m%d%H%M%S"), "yyyy-MM-dd HH:mm:ss") + "." + f"{now.microsecond // 1000:03d}"

        # detect and convert
        if isinstance(message, list):
            message = cls.ArrayToString(message)
        elif isinstance(message, dict):
            message = cls.MapToString(message)
        elif not isinstance(message, str):
            message = str(message)

        logMsg = timestamp + " [" + f"{level:<7}" + "] " + message
        with cls._lock:
            filePath = FileHelper.GetLogFileLocation()
            cls._WriteConsole(timestamp, level, message)
            if cls.WriteThroughHandle(filePath, logMsg + "\n"):
                return
            for index in range(1, 11):
                try:
                    with open(filePath, "a", encoding="utf-8", newline="") as file:
                        file.write(logMsg + "\n")
                    return
                except OSError as error:
                    if index == 10:
                        cls.AlertFailure("write_failed", error)
                        return
                    Sleep(25)

    @classmethod
    def _WriteConsole(cls, timestamp: str, level: str, message: str) -> None:
        stream = sys.stdout
        if (stream is None) or (not stream.isatty()):
            return
        if sys.platform == "win32":
            cls.EnableVt(ctypes.windll.kernel32.GetStdHandle(-11))
        try:
            stream.write(cls.Colorize(timestamp, level, message) + "\n")
            stream.flush()
        except (OSError, ValueError):
            pass

    # Opening and closing the file on every line is slow, a kept-open handle is not.
    # Seeking to the end writes at the file's current end: if it was emptied while open, a stale position pads the gap with NULs.
    # flush() pushes the buffered text to the OS so other processes read it right away.
    @classmethod
    def WriteThroughHandle(cls, filePath: str, text: str) -> bool:
        try:
            if cls.logHandlePath != filePath:
                cls.CloseLog()
                cls.logHandle = open(filePath, "a", encoding="utf-8", newline="")  # noqa: SIM115
                cls.logHandlePath = filePath
            cls.logHandle.seek(0, os.SEEK_END)
            cls.logHandle.write(text)
            cls.logHandle.flush()
            return True
        except (OSError, ValueError):
            cls.CloseLog()
            return False

    @classmethod
    def CloseLog(cls) -> None:
        with cls._lock:
            if cls.logHandle is not None:
                try:
                    cls.logHandle.close()
                except OSError:
                    pass
            cls.logHandle = None
            cls.logHandlePath = ""

    # The alert logs too: while one is up, a failure inside it must not open another.
    @classmethod
    def AlertFailure(cls, key: str, err: BaseException) -> None:
        if cls.alerting:
            return
        cls.alerting = True
        try:
            from automaton_commons.gui.GuiBridge import GuiBridge
            from automaton_commons.i18n.Locale import Locale
            GuiBridge.Alert(Locale.Get("log." + key).replace("{error}", str(err)), Locale.Get("log.error_title"))
        finally:
            cls.alerting = False

    @classmethod
    def LogRotate(cls) -> None:
        logPath = FileHelper.GetLogFileLocation()
        if not os.path.exists(logPath):
            return

        fileSize = os.path.getsize(logPath) // (1024 * 1024)
        if fileSize < LogRotation.LOG_SIZE_MB:
            return

        cls.Log(f"Rotating log (size exceeded {LogRotation.LOG_SIZE_MB} MB)", LogLevel.INFO)
        with cls._lock:
            cls.CloseLog()
            archiveDir = os.path.dirname(FileHelper.GetLogZipLocation(1))
            stagedLog = os.path.join(archiveDir, "rotating", FileHelperModule.App.name + ".log")
            try:
                os.makedirs(os.path.join(archiveDir, "rotating"), exist_ok=True)
                os.replace(logPath, stagedLog)
            except OSError as error:
                cls.AlertFailure("rotate_failed", error)
                return
            try:
                open(logPath, "a", encoding="utf-8").close()
            except OSError as error:
                cls.AlertFailure("new_file_failed", error)
        cls.CompressLog(stagedLog)

    # Compress the staged log and manage archives; a log that could not be zipped is kept as a plain .log
    @classmethod
    def CompressLog(cls, stagedLog: str) -> None:
        maxArchives = LogRotation.LOG_MAX_FILES

        # Delete the oldest (maxArchives th) archive
        oldest = FileHelper.GetLogZipLocation(maxArchives)
        if os.path.exists(oldest):
            try:
                os.remove(oldest)
            except OSError as error:
                cls.AlertFailure("delete_oldest_failed", error)

        # Rename existing archives. 4 -> 5, 3 -> 4 etc
        for index in range(1, maxArchives + 1):
            i = maxArchives - index
            src = FileHelper.GetLogZipLocation(i + 1)
            dst = FileHelper.GetLogZipLocation(i + 2)
            if os.path.exists(src):
                try:
                    os.replace(src, dst)
                except OSError as error:
                    cls.AlertFailure("rename_archive_failed", error)

        newZip = FileHelper.GetLogZipLocation(1)
        cls._Zip(stagedLog, newZip)

        if os.path.exists(newZip):
            try:
                os.remove(stagedLog)
            except OSError as error:
                cls.AlertFailure("delete_rotated_failed", error)
            return
        archiveDir = os.path.dirname(newZip)
        keptLog = os.path.join(archiveDir, FileHelperModule.App.name + "_log-" + FormatTime("", "yyyyMMdd-HHmmss") + ".log")
        try:
            shutil.move(stagedLog, keptLog)
            cls.Log("Could not zip the rotated log, kept it as " + keptLog, LogLevel.WARN)
        except OSError as error:
            cls.AlertFailure("keep_rotated_failed", error)

    # The AHK version ran PowerShell's Compress-Archive; zipfile writes the same archive without a process.
    @staticmethod
    def _Zip(source: str, target: str) -> None:
        try:
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.write(source, os.path.basename(source))
        except OSError:
            if os.path.exists(target):
                os.remove(target)

