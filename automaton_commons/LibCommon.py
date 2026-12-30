"""LibCommon: the key, click, camera and power helpers every macro uses, and ServerTime."""

from __future__ import annotations

import ctypes
from datetime import UTC, datetime

from automaton_commons.screen.capture import LibScreen, ScreenSnapshot
from automaton_commons.screen.input.GameInput import MouseClick, MouseEventMove, MouseMove, Send
from automaton_commons.screen.window.GameFocus import KeepGameInFront
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.diagnostics import Logger as LoggerModule
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.login.AccountSettings import AccountSettings
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from yorha import (
    DateAdd,
    FormatTime,
    MouseGetPos,
    Navigation,
    ParseTimestamp,
    ProcessClose,
    ProcessExist,
    Random,
    Sleep,
    TargetError,
    TickCount,
    WinActivate,
    WinMinimize,
    WinWaitActive,
)

# @host: the game's ResetRules class (HOUR, WEEK_START, DEFAULT_REGION, REGION_UTC_OFFSETS), assigned by the game's main.
ResetRules = None

ZOOM_BURST_NOTCHES = 10
ZOOM_BURST_PAUSE_MS = 20


# Throws when the process stays alive but its window cannot be activated within timeoutMs.
def ActivateGame(timeoutMs: int = 120000) -> None:
    start = TickCount()
    while True:
        if (TickCount() - start) >= timeoutMs:
            Logger.Log(f"Game window could not be activated within {timeoutMs}ms", LogLevel.ERROR)
            raise TargetError(f"Game window could not be activated within {timeoutMs} ms")
        # refresh each round: the PID changes when the launcher hands off
        pid = FileHelper.GetGamePID()
        if not pid:
            return
        winTitle = f"ahk_pid {pid}"
        try:
            WinActivate(winTitle)
            if WinWaitActive(winTitle, 2):
                return
        except TargetError:
            # process is up but hasn't created its window yet
            Sleep(500)


# Blocks until the game process appears (polling GetGamePID) or timeoutMs
# elapses. ActivateGame() assumes the process already exists and returns
# immediately if not - this is the front half, covering the gap between
# starting the launcher/exe and the process actually showing up.
def WaitForGameProcess(timeoutMs: int = 120000) -> bool:
    start = TickCount()
    while (TickCount() - start) < timeoutMs:
        if FileHelper.GetGamePID():
            return True
        Sleep(500)
    Logger.Log(f"Game process did not appear within {timeoutMs}ms", LogLevel.ERROR)
    return False


# Sends a key in a way that ZZZ can register it
def SendKey(key: str, howLong: int | None = None) -> None:
    if howLong is None:
        howLong = Random(15, 35)
    Send("{" + key + " down}")
    Sleep(howLong)
    Send("{" + key + " up}")


def SendModKey(modifier: str, key: str, howLong: int | None = None) -> None:
    if howLong is None:
        howLong = Random(15, 35)
    Send("{" + key + " down}")
    Send("{" + modifier + " down}")
    Sleep(howLong)
    Send("{" + key + " up}")
    Send("{" + modifier + " up}")


def MoveCamera(x) -> None:
    MouseEventMove(int(x), 0)


def MoveCameraY(y) -> None:
    MouseEventMove(0, -int(y))


# Isn't accurate but is close
def MoveCamByDegree(degree: float = 90) -> None:
    oneTurn = 3754
    oneDegree = oneTurn / 360
    moveCamBy = oneDegree * degree
    MoveCamera(moveCamBy)


# Accepts an [x, y] list, a pixel object (GetCoords) or an object with a coords attribute.
def ResolveClickCoords(position):
    if hasattr(position, "GetCoords"):
        return position.GetCoords()
    if hasattr(position, "coords"):
        return position.coords
    return position


# The game samples the pointer once per frame (~16 ms), so a click in the same frame the cursor lands
# can resolve at the stale position (mid-glide, or the centre while the game still recenters the cursor).
CLICK_ARRIVE_TIMEOUT_MS = 500
CLICK_ARRIVE_POLL_MS = 10
CLICK_SETTLE_MS = 40


def _WaitForCursorAt(x: int, y: int) -> None:
    start = TickCount()
    while MouseGetPos() != (x, y):
        if (TickCount() - start) >= CLICK_ARRIVE_TIMEOUT_MS:
            Logger.Log(f"Cursor did not reach [{x}, {y}] within {CLICK_ARRIVE_TIMEOUT_MS}ms, clicking anyway", LogLevel.WARN)
            return
        Sleep(CLICK_ARRIVE_POLL_MS)
        MouseMove(x, y, 0)


# Accepts both an object or a list
def Click(position, delay: int = 0, speed: int | None = None, *, postDelay: int = 100) -> None:
    coords = ResolveClickCoords(position)

    if isinstance(coords, (list, tuple)):
        x = int(coords[0])
        y = int(coords[1])
        Sleep(delay)
        KeepGameInFront()
        MouseMove(x, y, speed)
        _WaitForCursorAt(x, y)
        Sleep(CLICK_SETTLE_MS)
        MouseClick("left")
        if postDelay:
            Sleep(postDelay)


def ClickUntil(clickPixel, waitPixel, delay, variation: int = 0, timeout: int = 5000, *, raiseOnTimeout=True) -> bool:
    return Navigation.ClickUntil(clickPixel, waitPixel, delay, variation, timeout, click=Click,
                                 raiseOnTimeout=raiseOnTimeout)


# Presses `key` until `waitPixel` shows, for screens that drop keys while they load. False when it never shows.
def SendKeyUntil(key: str, waitPixel, waitMs: int = 3000, attempts: int = 3, variation: int = 0) -> bool:
    return Navigation.SendKeyUntil(key, waitPixel, waitMs, attempts, variation, sendKey=SendKey)


def ClickWhile(clickPixel, whilePixel, delay: int = 300, variation: int = 0, timeout: int = 5000,
               clickDelay: int = 0, settleMs: int = 0, *, retryMs=0) -> bool:
    return Navigation.ClickWhile(clickPixel, whilePixel, delay, variation, timeout, clickDelay, settleMs,
                                 click=Click, retryMs=retryMs)


def TestClick(position, delay: int = 0, speed: int | None = None) -> None:
    coords = ResolveClickCoords(position)

    if isinstance(coords, (list, tuple)):
        Sleep(delay)
        MouseMove(int(coords[0]), int(coords[1]), speed)
        ShowPixelInfo()


def HoldClick(howLong: int | None = None) -> None:
    if howLong is None:
        howLong = Random(15, 35)
    Send("{LButton down}")
    Sleep(howLong)
    Send("{LButton up}")


def MouseWheel(wheel: str, amount) -> None:
    Send("{" + wheel + " " + str(amount) + "}")


# Windows beeps when one burst holds more wheel events than the game's input queue takes
def _ZoomWheel(wheel: str, amount: int) -> None:
    for sent in range(0, amount, ZOOM_BURST_NOTCHES):
        MouseWheel(wheel, min(ZOOM_BURST_NOTCHES, amount - sent))
        Sleep(ZOOM_BURST_PAUSE_MS)


def ZoomOut(amount=None) -> None:
    if amount is None:
        amount = FileHelperModule.App.ZOOM_AMOUNT
    Logger.Log(f"+=+=+ ZoomOut {amount}+=+=+", LogLevel.DEBUG)
    MouseMove(int(LibScreen.GetGameCenter()[0]), int(LibScreen.GetGameCenter()[1]), 0)
    _ZoomWheel("WheelDown", amount)
    Sleep(500)


def ZoomIn(amount=None) -> None:
    if amount is None:
        amount = FileHelperModule.App.ZOOM_AMOUNT
    Logger.Log(f"+=+=+ ZoomIn {amount} +=+=+", LogLevel.DEBUG)
    MouseMove(int(LibScreen.GetGameCenter()[0]), int(LibScreen.GetGameCenter()[1]), 0)
    _ZoomWheel("WheelUp", amount)
    Sleep(500)


def Drag(start, end, speed) -> None:
    MouseMove(start[0], start[1], 5)
    Sleep(500)
    Send("{LButton down}")
    Sleep(500)
    MouseMove(end[0], end[1], speed)
    Sleep(1000)
    Send("{LButton up}")
    Sleep(500)


def GetColor(obj) -> str:
    coords = obj.GetCoords() if hasattr(obj, "GetCoords") else obj.coords

    currentColor = ScreenSnapshot.ScreenSnapshot.PixelGetColor(int(coords[0]), int(coords[1]))
    return f"0x{currentColor:06X}"


# Shows pixel coordinates and color at the current mouse position.
# Output is a PixelDef template ready to paste into a definition site.
def ShowPixelInfo() -> None:
    Logger.Log("+=+=+ ShowPixelInfo +=+=+", LogLevel.DEBUG)
    x, y = MouseGetPos()
    color = f"0x{ScreenSnapshot.ScreenSnapshot.PixelGetColor(x, y):06X}"

    from automaton_commons.screen.markers.PixelTemplate import PixelRows
    position, ratio, rows = PixelRows(x, y, *LibScreen.GetGameClientSize())
    msg = f'\n\nVAR_NAME = PixelDef("{color}", Position.{position}, AspectRatio.{ratio}, "__changeMe__.VAR_NAME", {{\n'
    msg += rows
    msg += "})\n"
    msg += "VAR_NAME.Wait(3000)\n"
    msg += "Click(VAR_NAME, 500)\n"
    Logger.Log(msg, LogLevel.DEBUG)


# Searches a specified area for an exclamation mark
# startPixel - pixel to start looking for
# apothem - the "radius" of a square
# The mark's color is the game's App.exclamationColor, unless a screen draws its marks in another `color`.
def FindExclamation(startPixel, delay: int = 200, apothem: int = 24, color: str | None = None):
    from automaton_commons.types.PixelColorArea import PixelColorArea
    from automaton_commons.types.PixelDef import PixelDef
    Logger.Log(" ---> FindExclamation", LogLevel.VERBOSE)

    pixel = startPixel.Require() if isinstance(startPixel, PixelDef) else startPixel
    ratio = pixel.GetRatio()
    name = pixel.GetName()

    if isinstance(pixel, PixelColorArea):
        c1 = pixel.GetTopLeftCoords()
        c2 = pixel.GetBottomRightCoords()
        x1, y1 = (c1[0] - apothem), (c1[1] - apothem)
        x2, y2 = (c2[0] + apothem), (c2[1] + apothem)
    else:
        coords = pixel.GetCoords()
        x1, y1 = (coords[0] - apothem), (coords[1] - apothem)
        x2, y2 = (coords[0] + apothem), (coords[1] + apothem)

    # x1..y2 are already converted to the current screen, so Position.F keeps them from being converted twice
    markColor = FileHelperModule.App.exclamationColor if (color is None) else color
    scanPixel = PixelColorArea(markColor, x1, y1, x2, y2, LibScreen.Position.F, ratio, 0, name)
    found = scanPixel.Wait(delay, 0, LoggerModule.LOG_WAIT)
    if found:
        Logger.Log(f"Found exclamation mark at [{found[0]},{found[1]}]", LogLevel.VERBOSE)
        return found
    Logger.Log(" <--- FindExclamation", LogLevel.VERBOSE)
    return None


# The cell at 1-based (col, row) of a grid whose first cell is origin and whose cells are dx, dy apart.
# origin is a pixel object (a moved clone comes back) or [x, y].
def GridCell(origin, col, row, dx, dy):
    xOffset = (col - 1) * dx
    yOffset = (row - 1) * dy
    if isinstance(origin, (list, tuple)):
        return [origin[0] + xOffset, origin[1] + yOffset]
    return AddOffset(origin, xOffset, yOffset)


def AddOffset(pixelObject, xOffset, yOffset):
    from automaton_commons.types.PixelColor import PixelColor
    from automaton_commons.types.PixelColorArea import PixelColorArea
    Logger.Log("+=+=+ AddOffset +=+=+", LogLevel.VERYVERBOSE)

    newAnchor = pixelObject.Clone()

    if isinstance(newAnchor, PixelColor):
        c = newAnchor.GetCoords()
        x = c[0] + xOffset
        y = c[1] + yOffset
        newAnchor.SetCoords([x, y])
        Logger.Log(f"Created a new anchor at: [{x}, {y}] with color: {newAnchor.color}", LogLevel.VERYVERBOSE)
    elif isinstance(newAnchor, PixelColorArea):
        c1 = newAnchor.GetTopLeftCoords()
        c2 = newAnchor.GetBottomRightCoords()
        newAnchor.SetTopLeftCoords([c1[0] + xOffset, c1[1] + yOffset])
        newAnchor.SetBottomRightCoords([c2[0] + xOffset, c2[1] + yOffset])
        Logger.Log(f"Created a new area anchor at: [{c1[0] + xOffset}, {c1[1] + yOffset}] to "
                   f"[{c2[0] + xOffset}, {c2[1] + yOffset}] with color: {newAnchor.color}", LogLevel.VERYVERBOSE)
    else:
        raise TypeError("Undefined Pixel Object. Adding Offset failed.")

    return newAnchor


POWER_CONFIRM_SECONDS = 60


# Gate a suspend/shutdown behind a confirm dialog with a live countdown.
# Returns true to proceed, false if the user cancelled.
def ConfirmPowerAction(kind: str) -> bool:
    from automaton_commons.gui.GuiBridge import GuiBridge
    from automaton_commons.i18n.Locale import Locale
    from automaton_commons.utils.macros.MacroStack import MacroStack
    if kind == "shutdown":
        textId = "power.shutdown"
        icon = "shutdown"
    else:
        textId = "power.suspend"
        icon = "sleep"
    # The macro is still running while the countdown waits; without this the overlay keeps its last step.
    MacroStack.Step(Locale.Get(textId + ".step"))
    msg = Locale.Get(textId + ".message").replace("{n}", str(POWER_CONFIRM_SECONDS))
    return GuiBridge.Confirm(msg, Locale.Get(textId + ".title"), POWER_CONFIRM_SECONDS, icon)


def SuspendComputer() -> None:
    if not ConfirmPowerAction("suspend"):
        Logger.Log("Suspend cancelled by user.", LogLevel.INFO)
        return
    ctypes.WinDLL("PowrProf").SetSuspendState(
        0,  # Hibernate = false (Suspend)
        0,  # Force = false
        0,  # DisableWakeEvent = false
    )


def ShutdownComputer() -> None:
    if not ConfirmPowerAction("shutdown"):
        Logger.Log("Shutdown cancelled by user.", LogLevel.INFO)
        return
    ctypes.WinDLL("user32").ExitWindowsEx(
        0x00000008,  # EWX_POWEROFF
        0,
    )


# Account "end action" choices: 0 nothing, 1 sleep, 2 shutdown, 3 minimize game, 4 close game
def RunEndAction(action) -> None:
    gamePid = ProcessExist(FileHelper.GetGamePID())
    if action == 1:
        SuspendComputer()
    elif action == 2:
        ShutdownComputer()
    elif (action == 3) and gamePid:
        WinMinimize(f"ahk_pid {gamePid}")
    elif (action == 4) and gamePid:
        ProcessClose(gamePid)


def _Stamp(moment: datetime) -> str:
    return moment.strftime("%Y%m%d%H%M%S")


# FormatTime(stamp, "WDay"): 1 is Sunday.
def _WeekDay(stamp: str) -> int:
    return ((ParseTimestamp(stamp).weekday() + 1) % 7) + 1


class ServerTime:
    # `account` is an account id; "" means the active one.
    @staticmethod
    def ServerUtcOffset(account="") -> float:
        region = IniValidator.ValidateServer(AccountSettings.Read("Server", ResetRules.DEFAULT_REGION, account))
        return ResetRules.REGION_UTC_OFFSETS[region]

    # The local offset is the one in force at the converted stamp, so a stamp across a DST change gets its own offset.
    @classmethod
    def ToServer(cls, localStamp, account="") -> str:
        return DateAdd(cls._LocalToUtc(localStamp), cls.ServerUtcOffset(account) * 60, "Minutes")

    @classmethod
    def ToLocal(cls, serverStamp, account="") -> str:
        return cls._UtcToLocal(DateAdd(serverStamp, -(cls.ServerUtcOffset(account) * 60), "Minutes"))

    # SystemTimeToTzSpecificLocalTime / TzSpecificLocalTimeToSystemTime with the current time zone.
    @staticmethod
    def _UtcToLocal(utcStamp) -> str:
        moment = ParseTimestamp(utcStamp).replace(tzinfo=UTC)
        return _Stamp(moment.astimezone().replace(tzinfo=None))

    @staticmethod
    def _LocalToUtc(localStamp) -> str:
        moment = ParseTimestamp(localStamp).astimezone(UTC)
        return _Stamp(moment.replace(tzinfo=None))

    @classmethod
    def ResetForDate(cls, serverDate, account="") -> str:
        resetAt = FormatTime(serverDate, "yyyyMMdd") + f"{ResetRules.HOUR:02d}0000"
        return cls.ToLocal(resetAt, account)

    @classmethod
    def NextReset(cls, localStamp, account="") -> str:
        return cls.ToLocal(cls._NextServerReset(localStamp, account), account)

    @classmethod
    def _NextServerReset(cls, localStamp, account) -> str:
        serverStamp = cls.ToServer(localStamp, account)
        resetAt = FormatTime(serverStamp, "yyyyMMdd") + f"{ResetRules.HOUR:02d}0000"
        if resetAt <= serverStamp:
            resetAt = DateAdd(resetAt, 1, "Days")
        return resetAt

    @classmethod
    def NextWeeklyReset(cls, localStamp, account="") -> str:
        # days are added in server time, which has no DST change
        resetAt = cls._NextServerReset(localStamp, account)
        while _WeekDay(resetAt) != ResetRules.WEEK_START:
            resetAt = DateAdd(resetAt, 1, "Days")
        return cls.ToLocal(resetAt, account)
