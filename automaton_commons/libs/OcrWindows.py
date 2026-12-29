"""OCR backend on Windows.Media.Ocr (WinRT), the engine the AHK OCR library used: a few ms a read.

Two engines per language, created once: one for checks that run on a timer (background) and one for one-off
reads. An engine runs one read at a time, so each has its own lock and a timer check never makes a macro
read wait.
"""

from __future__ import annotations

import asyncio
import math
import threading

import numpy as np

from automaton_commons.libs.OcrLanguageInstall import OcrLanguageMissing
from automaton_commons.libs.OcrResult import Line, Rect, Result, Word

NAME = "Windows.Media.Ocr"
DEFAULT_LANGUAGE = "en-US"


class WindowsOcrBackend:
    _engines: dict = {}
    _locks: dict = {}
    _locksGuard = threading.Lock()

    @classmethod
    def _Lock(cls, key: tuple) -> threading.Lock:
        with cls._locksGuard:
            return cls._locks.setdefault(key, threading.Lock())

    # Caller holds the key's lock.
    @classmethod
    def _GetEngine(cls, key: tuple):
        if key not in cls._engines:
            from winrt.windows.globalization import Language
            from winrt.windows.media.ocr import OcrEngine
            engine = OcrEngine.try_create_from_language(Language(key[1]))
            if engine is None:
                raise OcrLanguageMissing(key[1])
            cls._engines[key] = engine
        return cls._engines[key]

    # Creating an engine takes a few ms; loaded here so the first read skips importing WinRT.
    @classmethod
    def Preload(cls, language: str = DEFAULT_LANGUAGE) -> None:
        for background in (False, True):
            key = (background, language or DEFAULT_LANGUAGE)
            with cls._Lock(key):
                cls._GetEngine(key)

    @staticmethod
    def Languages() -> list[str]:
        """The language tags Windows has OCR installed for, like "en-US"."""
        from winrt.windows.media.ocr import OcrEngine
        return [language.language_tag for language in OcrEngine.available_recognizer_languages]

    @classmethod
    def Recognize(cls, image: np.ndarray, background: bool = False, language: str = DEFAULT_LANGUAGE) -> Result:
        key = (background, language or DEFAULT_LANGUAGE)
        bitmap = cls._Bitmap(image)
        with cls._Lock(key):
            engine = cls._GetEngine(key)
            output = asyncio.run(cls._Read(engine, bitmap))
        height, width = image.shape[:2]
        angle = output.text_angle or 0
        lines = [Line(line.text, [Word(word.text, cls._Rect(word.bounding_rect, angle, width, height)) for word in line.words])
                 for line in output.lines]
        return Result(lines, output.text)

    @staticmethod
    async def _Read(engine, bitmap):
        return await engine.recognize_async(bitmap)

    @staticmethod
    def _Bitmap(image: np.ndarray):
        from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter
        height, width = image.shape[:2]
        bgra = np.empty((height, width, 4), dtype=np.uint8)
        bgra[:, :, :3] = image[:, :, :3]
        bgra[:, :, 3] = 255
        writer = DataWriter()
        writer.write_bytes(bgra.tobytes())
        return SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8, width, height,
                                                      BitmapAlphaMode.PREMULTIPLIED)

    # Windows gives the rects in the image turned by the text angle it detected, which italics can fool:
    # the word's centre is turned back around the image's.
    @staticmethod
    def _Rect(rect, angle: float, imageWidth: int, imageHeight: int) -> Rect:
        radians = math.radians(angle)
        dx = rect.x + (rect.width / 2) - (imageWidth / 2)
        dy = rect.y + (rect.height / 2) - (imageHeight / 2)
        centerX = (imageWidth / 2) + (dx * math.cos(radians)) - (dy * math.sin(radians))
        centerY = (imageHeight / 2) + (dx * math.sin(radians)) + (dy * math.cos(radians))
        return Rect(int(centerX - (rect.width / 2)), int(centerY - (rect.height / 2)), int(rect.width), int(rect.height))
