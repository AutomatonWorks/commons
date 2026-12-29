"""OCR: the subset of the AHK OCR library (Descolada's OCR.ahk on Windows.Media.Ocr) the automatons use.

  OCR.from_rect(x, y, w, h, options)   screen rect -> Result; options {scale, grayscale, invertcolors, monochrome, lang,
                                       background}
  Result.text / .lines / .words / .bounding_rect, Result.find_string(needle) (TargetError when missing)
  Line.text / .words / .bounding_rect, Word.text / .bounding_rect, all with x, y, w, h
  OCR.cluster(objs, epsX, epsY, minPts, CompareFunc), OCR.sort_array(arr, "N", key)

Two backends read the image: Windows.Media.Ocr on Windows (ocr_windows, a few ms a read) and PaddleOCR
through ONNX elsewhere (ocr_rapid). `background` picks the backend's engine for checks that run on a timer, so
they never wait on a macro's read.

Pixels come from ScreenSnapshot frames (the active window's client area) instead of a screen capture; the rect
and the results stay in screen coordinates like the AHK version.
"""

from __future__ import annotations

import copy
import math
import sys
import threading

import numpy as np

from automaton_commons.libs.OcrLanguageInstall import OcrLanguageInstall, OcrLanguageMissing
from automaton_commons.libs.OcrResult import Cluster, Line, Rect, Result, Word, WordsBoundingRect
from automaton_commons.screen.capture.LibScreen import ScreenScale
from automaton_commons.screen.window.GameFocus import GameWindow
from yorha import ClientToScreen, WinExist

if sys.platform == "win32":
    from automaton_commons.libs.OcrWindows import NAME as BACKEND_NAME
    from automaton_commons.libs.OcrWindows import WindowsOcrBackend as Backend
else:
    from automaton_commons.libs.OcrRapid import NAME as BACKEND_NAME
    from automaton_commons.libs.OcrRapid import RapidOcrBackend as Backend

__all__ = ["OCR", "BACKEND_NAME", "Backend", "Cluster", "Line", "Rect", "Result", "Word"]

MIN_SIDE = 40
# OcrEngine.MaxImageDimension: Windows OCR refuses an image with a longer side
MAX_SIDE = 10000


class OCR:
    # Last image and result per rect and options: the same pixels always read the same, so a timer that
    # checks one marker every tick only runs the engine when the area changes.
    _cache: dict = {}
    CACHE_SIZE = 64
    # Languages loaded or offered to install, so a settings save does not ask again.
    _preloaded: set = set()

    WordsBoundingRect = staticmethod(WordsBoundingRect)

    # Off the startup: loads the backend's engines on a background thread, so the first read finds them ready.
    # English ("") always: digits are read with it. gameLanguage: the one the game's texts are read in, "" for English.
    @classmethod
    def Preload(cls, gameLanguage: str = "") -> None:
        languages = [language for language in dict.fromkeys(["", gameLanguage]) if language not in cls._preloaded]
        if not languages:
            return
        cls._preloaded.update(languages)
        threading.Thread(target=cls._PreloadOrOfferLanguage, args=(languages,), name="ocr-preload", daemon=True).start()

    @staticmethod
    def _PreloadOrOfferLanguage(languages: list[str]) -> None:
        for language in languages:
            try:
                Backend.Preload(language)
            except OcrLanguageMissing as missing:
                OcrLanguageInstall.Offer(missing, lambda language=language: Backend.Preload(language))

    @classmethod
    def FromRect(cls, x: int, y: int, w: int, h: int, options: dict | None = None) -> Result:
        """OCR of a screen rect; word locations are screen coordinates. Raises OSError when the screen
        cannot be captured."""
        from automaton_commons.screen.capture.ScreenSnapshot import ScreenSnapshot
        options = dict(options or {})
        # the scales are tuned to 1080/1440 text; 4K text is 1.5x bigger, so stretch it 1.5x less to hand the
        # engine the same text height
        scale = options.get("scale", 1) / ScreenScale()
        # a wide area stretched x4 is past what the engine takes; read it at the biggest scale that fits
        # (one pixel short, so the rounded-up stretch never lands on MAX_SIDE + 1)
        options["scale"] = min(scale, (MAX_SIDE - 1) / max(int(w), int(h), 1))
        scale = options["scale"]
        hwnd = GameWindow() or WinExist("A")
        if not hwnd:
            raise OSError("no capture of the game window")
        originX, originY = ClientToScreen(hwnd, 0, 0)
        clientX, clientY = int(x) - originX, int(y) - originY
        frame = ScreenSnapshot.LiveArea(clientX, clientY, clientX + int(w) - 1, clientY + int(h) - 1)
        image = cls.PrepareImage(frame.pixels, clientX - frame.left, clientY - frame.top, int(w), int(h), options)
        key = (clientX, clientY, int(w), int(h), repr(sorted(options.items())))
        result = cls._RecognizeCached(key, image, options.get("background", False), options.get("lang", ""))
        return cls.NormalizeCoordinates(result, scale, int(x), int(y))

    # Hands out copies: NormalizeCoordinates and callers change the words in place.
    @classmethod
    def _RecognizeCached(cls, key: tuple, image: np.ndarray, background: bool, language: str) -> Result:
        pixels = image.tobytes()
        cached = cls._cache.get(key)
        if (cached is not None) and (cached[0] == pixels):
            return copy.deepcopy(cached[1])
        result = cls.Recognize(image, background, language)
        if len(cls._cache) >= cls.CACHE_SIZE:
            cls._cache.clear()
        cls._cache[key] = (pixels, copy.deepcopy(result))
        return result

    @staticmethod
    def Recognize(image: np.ndarray, background: bool = False, language: str = "") -> Result:
        """The text of a BGR image, in the image's own pixel coordinates."""
        return Backend.Recognize(image, background, language)

    @staticmethod
    def PrepareImage(pixels: np.ndarray, x: int, y: int, w: int, h: int, options: dict) -> np.ndarray:
        """The BGR image the engine reads: the client-area crop at (x, y, w, h), stretched by `scale` with
        nearest-neighbour sampling (COLORONCOLOR), at least 40x40, then grayscale / only / monochrome /
        invertcolors. `only` (grey, tolerance) keeps text of one flat grey as black on white, whatever is behind it."""
        scale = options.get("scale", 1)
        crop = np.zeros((max(h, 1), max(w, 1), 3), dtype=np.uint8)
        x1, y1 = max(x, 0), max(y, 0)
        x2, y2 = min(x + w, pixels.shape[1]), min(y + h, pixels.shape[0])
        if (x2 > x1) and (y2 > y1):
            crop[(y1 - y):(y2 - y), (x1 - x):(x2 - x)] = pixels[y1:y2, x1:x2, :3]
        scaledW = math.ceil(w * scale)
        scaledH = math.ceil(h * scale)
        scaled = OCR._Nearest(crop, max(scaledW, 1), max(scaledH, 1))
        if (scaledW < MIN_SIDE) or (scaledH < MIN_SIDE):
            # Fills the bitmap so it's at least 40x40, which seems to improve recognition
            canvas = np.empty((max(MIN_SIDE, scaledH), max(MIN_SIDE, scaledW), 3), dtype=np.uint8)
            canvas[:, :] = crop[0, 0]
            canvas[:scaled.shape[0], :scaled.shape[1]] = scaled
            scaled = canvas
        image = scaled.astype(np.int32)
        blue, green, red = image[:, :, 0], image[:, :, 1], image[:, :, 2]
        if options.get("grayscale"):
            gray = ((300 * red) + (590 * green) + (110 * blue)) >> 10
            image = np.stack([gray, gray, gray], axis=2)
            blue, green, red = image[:, :, 0], image[:, :, 1], image[:, :, 2]
        only = options.get("only")
        if only:
            grey, tolerance = only
            isText = np.abs(image - grey).max(axis=2) <= tolerance
            image = np.where(isText[:, :, None], 0, 255).repeat(3, axis=2)
            blue, green, red = image[:, :, 0], image[:, :, 1], image[:, :, 2]
        threshold = options.get("monochrome", 0)
        if threshold:
            luminance = ((77 * red) + (150 * green) + (29 * blue)) >> 8
            mono = np.where(luminance > threshold, 255, 0)
            image = np.stack([mono, mono, mono], axis=2)
        if options.get("invertcolors"):
            image = 255 - image
        return np.ascontiguousarray(image.astype(np.uint8))

    # Nearest-neighbour resize like OpenCV's INTER_NEAREST: target pixel i reads source pixel floor(i * src / dst).
    @staticmethod
    def _Nearest(image: np.ndarray, width: int, height: int) -> np.ndarray:
        rows = np.minimum((np.arange(height) * image.shape[0]) // height, image.shape[0] - 1)
        cols = np.minimum((np.arange(width) * image.shape[1]) // width, image.shape[1] - 1)
        return image[rows][:, cols]

    @staticmethod
    def NormalizeCoordinates(result: Result, scale, x: int = 0, y: int = 0) -> Result:
        if (scale == 1) and (x == 0) and (y == 0):
            return result
        for word in result.words:
            rect = word.boundingRect
            word.boundingRect = Rect(int(rect.x / scale) + x, int(rect.y / scale) + y, int(rect.w / scale), int(rect.h / scale))
        return result

    @classmethod
    def Cluster(cls, objs: list, epsX: float = -1, epsY: float = -1, minPts: int = 1, CompareFunc=None) -> list[Cluster]:
        """Word clusters by a two-dimensional DBSCAN: objects with x, y, w, h and text. CompareFunc(p1, p2)
        decides whether two objects are neighbours; by default the middle y-coordinates must be less than
        epsY apart (median height / 2 when unset) and the objects less than epsX apart on the x-axis."""
        if not isinstance(objs, list):
            raise TypeError("objs argument must be an Array")
        if len(objs) == 0:
            return []
        if CompareFunc is None:
            if epsY < 0:
                epsY = (sum(point.h for point in objs) // len(objs)) // 2

            def CompareFunc(p1, p2):
                closeY = abs(p1.y + (p1.h // 2) - p2.y - (p2.h // 2)) < epsY
                closeX = (epsX < 0) or (abs(p1.x + p1.w - p2.x) < epsX) or (abs(p1.x - p2.x - p2.w) < epsX)
                return closeY and closeX

        # DBSCAN adapted from https://github.com/ninopereira/DBSCAN_1D
        visited: set[int] = set()
        clustered: set[int] = set()
        groups: list[list] = []
        for point in objs:
            visited.add(id(point))
            neighbours = [other for other in objs if (id(other) not in visited) and CompareFunc(point, other)]
            if id(point) not in clustered:
                groups.append([point])
                clustered.add(id(point))
                for other in neighbours:
                    if id(other) not in visited:
                        visited.add(id(other))
                        neighbours.extend(more for more in objs if (id(more) not in visited) and CompareFunc(other, more))
                        if id(other) not in clustered:
                            groups[-1].append(other)
                            clustered.add(id(other))

        groups = [group for group in groups if (len(group) >= minPts)]

        # Sort clusters by x-coordinate, get cluster bounding rects, and concatenate word texts
        clusters = []
        for group in groups:
            cls.SortArray(group, "N", "x")
            clusters.append(Cluster(" ".join(word.text for word in group), group, cls.WordsBoundingRect(*group)))
        # Sort clusters/lines by y-coordinate
        cls.SortArray(clusters, "N", "y")
        return clusters

    @staticmethod
    def SortArray(arr: list, options: str = "N", key: str | None = None) -> list:
        """In-place numeric sort, by attribute `key` when given (only the "N" option is used)."""
        if "N" not in options:
            raise ValueError("No valid options provided!")
        arr.sort(key=(lambda item: getattr(item, key)) if (key is not None) else None)
        return arr
