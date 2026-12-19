"""Reads of the game window's client area, captured when a check asks and only as much as it asks for,
like AHK's PixelSearch / PixelGetColor / ImageSearch: no capture runs between checks, so the game is
only read back from the GPU for the few pixels a check needs (a whole-window capture loop halves its FPS).

Captures use BitBlt without CAPTUREBLT, so the app's own layered overlays stay out of them.

Two ways to read, as in the AHK version:
- `take()` / `drop()` pin one capture of the whole client area for the calling thread, so a refresh that
  checks dozens of pixels sees one consistent picture (`covers`, `search`, `signature` read the pin).
- `PixelSearch` / `PixelGetColor` / `ImageSearch` / `AreaPixels` / `LiveArea` capture their own
  area at the moment of the call.
Coordinates are client ones, like PixelSearch.
"""

from __future__ import annotations

import ctypes
import sys
import threading
from ctypes import wintypes
from dataclasses import dataclass

import numpy as np

from automaton_commons.screen.GameFocus import GameWindow
from yorha import WinExist

SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0
# far past any client area: take() asks for all of it
WHOLE_CLIENT = 1 << 20


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
    ]


# The capture is Windows-only; CI imports this module on Linux.
if sys.platform == "win32":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    _gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    _gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(_BitmapInfoHeader), wintypes.UINT,
                                        ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    _gdi32.CreateCompatibleDC.restype = wintypes.HDC
    _gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    _gdi32.SelectObject.restype = wintypes.HGDIOBJ
    _gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    _gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                              wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    _gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    _gdi32.DeleteDC.argtypes = [wintypes.HDC]
    _user32.GetDC.restype = wintypes.HDC
    _user32.GetDC.argtypes = [wintypes.HWND]
    _user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    _user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]


@dataclass(frozen=True, slots=True)
class Frame:
    """One capture: `pixels` is height x width x 4 (B, G, R, unused), top-down, and covers the client
    area from (left, top). An area outside the client area gives an empty capture."""

    hwnd: int
    pixels: np.ndarray
    left: int = 0
    top: int = 0

    @property
    def width(self) -> int:
        return self.pixels.shape[1]

    @property
    def height(self) -> int:
        return self.pixels.shape[0]

    def Clip(self, x1, y1, x2, y2) -> tuple[int, int, int, int] | None:
        """The area clipped to this capture, in client coordinates; None when nothing of it is inside."""
        x1 = max(int(x1), self.left)
        y1 = max(int(y1), self.top)
        x2 = min(int(x2), self.left + self.width - 1)
        y2 = min(int(y2), self.top + self.height - 1)
        if (x2 < x1) or (y2 < y1):
            return None
        return x1, y1, x2, y2

    def Area(self, x1, y1, x2, y2) -> np.ndarray:
        """The pixels of an area already clipped by `clip`."""
        return self.pixels[(y1 - self.top):(y2 - self.top + 1), (x1 - self.left):(x2 - self.left + 1)]


def _Grab(hwnd: int, x1: int, y1: int, x2: int, y2: int) -> Frame:
    """BitBlt of the client area from (x1, y1) to (x2, y2), clipped to it."""
    rect = wintypes.RECT()
    _user32.GetClientRect(hwnd, ctypes.byref(rect))
    left, top = max(int(x1), 0), max(int(y1), 0)
    right, bottom = min(int(x2), rect.right - 1), min(int(y2), rect.bottom - 1)
    width, height = (right - left) + 1, (bottom - top) + 1
    if (width <= 0) or (height <= 0):
        return Frame(hwnd, np.zeros((0, 0, 4), dtype=np.uint8), left, top)
    origin = wintypes.POINT(0, 0)
    _user32.ClientToScreen(hwnd, ctypes.byref(origin))
    info = _BitmapInfoHeader(ctypes.sizeof(_BitmapInfoHeader), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
    screenDc = _user32.GetDC(0)
    memDc = _gdi32.CreateCompatibleDC(screenDc)
    bits = ctypes.c_void_p()
    bitmap = _gdi32.CreateDIBSection(memDc, ctypes.byref(info), DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
    try:
        if not bitmap:
            raise OSError("CreateDIBSection failed")
        oldBitmap = _gdi32.SelectObject(memDc, bitmap)
        _gdi32.BitBlt(memDc, 0, 0, width, height, screenDc, origin.x + left, origin.y + top, SRCCOPY)
        _gdi32.SelectObject(memDc, oldBitmap)
        view = np.ctypeslib.as_array(ctypes.cast(bits, ctypes.POINTER(ctypes.c_uint8)), shape=(height, width, 4))
        return Frame(hwnd, view.copy(), left, top)
    finally:
        if bitmap:
            _gdi32.DeleteObject(bitmap)
        _gdi32.DeleteDC(memDc)
        _user32.ReleaseDC(0, screenDc)


def _SplitColor(color) -> tuple[int, int, int]:
    target = int(color, 0) if isinstance(color, str) else int(color)
    return ((target >> 16) & 0xFF, (target >> 8) & 0xFF, target & 0xFF)


def _SearchFrame(frame: Frame, x1, y1, x2, y2, color, variation) -> tuple[int, int] | None:
    clipped = frame.Clip(x1, y1, x2, y2)
    if clipped is None:
        return None
    x1, y1, x2, y2 = clipped
    red, green, blue = _SplitColor(color)
    area = frame.Area(x1, y1, x2, y2)[:, :, :3].astype(np.int16)
    match = ((np.abs(area[:, :, 2] - red) <= variation)
             & (np.abs(area[:, :, 1] - green) <= variation)
             & (np.abs(area[:, :, 0] - blue) <= variation))
    if not match.any():
        return None
    row, column = np.unravel_index(int(np.argmax(match)), match.shape)
    return (x1 + int(column), y1 + int(row))


# Pixel comparisons held in memory at once while filtering candidates (candidates x needle pixels).
IMAGE_SEARCH_BUDGET = 4_000_000

_needleCache: dict[str, np.ndarray] = {}
_needleLock = threading.Lock()


def LoadImageBgr(path: str) -> np.ndarray:
    """The image at `path` as height x width x 3 (B, G, R) int16, decoded once per path."""
    with _needleLock:
        cached = _needleCache.get(path)
    if cached is not None:
        return cached
    from PySide6.QtGui import QImage

    image = QImage(path)
    if image.isNull():
        raise OSError("cannot load image " + path)
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    rows = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(image.height(), image.bytesPerLine())
    pixels = rows[:, :(image.width() * 4)].reshape(image.height(), image.width(), 4)[:, :, :3].astype(np.int16)
    with _needleLock:
        _needleCache[path] = pixels
    return pixels


def _FilterCandidates(haystack, needle, points, candY, candX, variation):
    """Keeps the candidate top-lefts where every needle pixel in `points` is within `variation`,
    checking as many needle pixels per pass as the budget allows."""
    start = 0
    while (start < len(points)) and (len(candY) > 0):
        block = max(1, min(len(points) - start, IMAGE_SEARCH_BUDGET // len(candY)))
        rows = points[start:(start + block), 0]
        columns = points[start:(start + block), 1]
        found = haystack[candY[:, None] + rows[None, :], candX[:, None] + columns[None, :]]
        keep = np.all(np.abs(found - needle[rows, columns][None, :, :]) <= variation, axis=(1, 2))
        candY = candY[keep]
        candX = candX[keep]
        start += block
    return candY, candX


def _ImageSearchFrame(frame: Frame, x1, y1, x2, y2, needle, variation, transColor) -> tuple[int, int] | None:
    clipped = frame.Clip(x1, y1, x2, y2)
    if clipped is None:
        return None
    x1, y1, x2, y2 = clipped
    height, width = needle.shape[:2]
    # The whole image has to fit inside the area
    spanY = (y2 - y1) - height + 2
    spanX = (x2 - x1) - width + 2
    if (spanY <= 0) or (spanX <= 0):
        return None
    opaque = np.ones((height, width), dtype=bool)
    if transColor is not None:
        red, green, blue = _SplitColor(transColor)
        opaque = ~np.all(needle == np.array([blue, green, red], dtype=np.int16), axis=2)
    points = np.argwhere(opaque)
    if len(points) == 0:
        return (x1, y1)
    haystack = frame.Area(x1, y1, x2, y2)[:, :, :3].astype(np.int16)
    firstY, firstX = (int(value) for value in points[0])
    window = haystack[firstY:(firstY + spanY), firstX:(firstX + spanX)]
    firstMatch = np.all(np.abs(window - needle[firstY, firstX]) <= variation, axis=2)
    candY, candX = np.nonzero(firstMatch)
    candY, candX = _FilterCandidates(haystack, needle, points[1:], candY, candX, variation)
    if len(candY) == 0:
        return None
    # np.nonzero is row-major, so the first survivor is the first match row by row from the top-left
    return (x1 + int(candX[0]), y1 + int(candY[0]))


class ScreenSnapshot:
    # Kept from the AHK version, where bigger areas were searched live; numpy searches any size.
    MAX_AREA = 4096

    _local = threading.local()

    # The one place that reads the screen; tests replace it.
    @classmethod
    def _Capture(cls, x1, y1, x2, y2) -> Frame | None:
        """The game window's client area from (x1, y1) to (x2, y2), the active window's without a game; None when
        there is neither. A window covering the game shows up in the capture: BitBlt copies the screen."""
        hwnd = GameWindow() or WinExist("A")
        return _Grab(hwnd, x1, y1, x2, y2) if hwnd else None

    @classmethod
    def LiveArea(cls, x1, y1, x2, y2) -> Frame:
        """A capture of the area taken now. Raises OSError when the screen cannot be captured, like
        PixelSearch."""
        frame = cls._Capture(x1, y1, x2, y2)
        if frame is None:
            raise OSError("no capture of the game window")
        return frame

    # ---- pinned snapshot (Take / Drop) -------------------------------------------

    # The capture is taken on the first read, not in take(): a refresh whose screens are all OCR (which
    # captures its own small area) never reads it, and a whole-client BitBlt costs ~50 ms at 3440x1440.
    @classmethod
    def Take(cls) -> bool:
        cls._local.pinned = None
        cls._local.pending = True
        return True

    @classmethod
    def Drop(cls) -> None:
        cls._local.pinned = None
        cls._local.pending = False

    @classmethod
    def IsActive(cls) -> bool:
        return getattr(cls._local, "pending", False) or (getattr(cls._local, "pinned", None) is not None)

    @classmethod
    def _Pinned(cls) -> Frame | None:
        if getattr(cls._local, "pending", False):
            cls._local.pending = False
            cls._local.pinned = cls._Capture(0, 0, WHOLE_CLIENT, WHOLE_CLIENT)
        return getattr(cls._local, "pinned", None)

    @classmethod
    def Covers(cls, x1, y1, x2, y2) -> bool:
        """Whether a search over this area is answered from the pinned capture."""
        return cls.IsActive()

    @classmethod
    def Signature(cls, x1, y1, x2, y2, step: int = 6):
        """A number that changes when what is drawn in the area changes, from every `step`-th pixel;
        "" outside the capture or when nothing is active. Lets a reader skip an OCR while its area looks the
        same as last time. Reads the pinned capture when there is one, else captures just the area."""
        frame = cls._Pinned() if cls.IsActive() else cls._Capture(x1, y1, x2, y2)
        clipped = frame.Clip(x1, y1, x2, y2) if (frame is not None) else None
        if clipped is None:
            return ""
        sample = frame.Area(*clipped)[::step, ::step, :3]
        return hash(sample.tobytes()) & 0xFFFFFFFFFFFF

    @classmethod
    def Search(cls, x1, y1, x2, y2, color, variation):
        """PixelSearch on the pinned capture: the first pixel, row by row, with every channel within
        `variation` of `color`. Returns [x, y], or "" when none matches (also outside the capture)."""
        frame = cls._Pinned()
        if frame is None:
            return ""
        found = _SearchFrame(frame, x1, y1, x2, y2, color, variation)
        return "" if (found is None) else [found[0], found[1]]

    # ---- live reads (PixelSearch / PixelGetColor / ImageSearch) --------------------------

    @classmethod
    def PixelSearch(cls, x1, y1, x2, y2, color, variation=0) -> tuple[int, int] | None:
        """PixelSearch on a capture of the area taken now. Raises OSError when the screen cannot be
        captured, like PixelSearch."""
        return _SearchFrame(cls.LiveArea(x1, y1, x2, y2), x1, y1, x2, y2, color, variation)

    @classmethod
    def ImageSearch(cls, x1, y1, x2, y2, imagePath, variation=0, transColor=None) -> tuple[int, int] | None:
        """ImageSearch on a capture of the area taken now: the top-left of the first spot, row by row
        from the top-left, where the whole image fits inside the area and every channel of every pixel
        is within `variation` (*n). `transColor` (RGB, *TransN) matches anything. Raises OSError when
        the screen cannot be captured or the image cannot be loaded, like ImageSearch."""
        needle = LoadImageBgr(imagePath)
        frame = cls.LiveArea(x1, y1, x2, y2)
        return _ImageSearchFrame(frame, x1, y1, x2, y2, needle, variation, transColor)

    @classmethod
    def AreaPixels(cls, x, y, w, h) -> np.ndarray:
        """The B, G, R, unused pixels of a w x h area captured now (what a BitBlt of that area reads);
        clipped at the client area's edges."""
        return cls.LiveArea(x, y, int(x) + int(w) - 1, int(y) + int(h) - 1).pixels

    @classmethod
    def PixelGetColor(cls, x, y) -> int:
        frame = cls.LiveArea(x, y, x, y)
        if frame.width == 0:
            raise OSError(f"pixel {x},{y} is outside the client area")
        blue, green, red = (int(value) for value in frame.pixels[0, 0, :3])
        return (red << 16) | (green << 8) | blue
