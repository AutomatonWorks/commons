from __future__ import annotations

import re
import threading
from collections.abc import Callable

from automaton_commons.i18n.Locale import Locale
from automaton_commons.libs.Ocr import OCR
from automaton_commons.screen.capture.LibScreen import GetGameClientOrigin
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from yorha import SetTimer, Sleep

# Umlauts are compared as plain letters: OCR drops their dots now and then, and reads "ü" as "ij".
UMLAUTS = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "Ä": "A", "Ö": "O", "Ü": "U", "ß": "ss"})
DEFAULT_SCALES = (3.0, 2.0, 1.0, 4.0)
# Single isolated digits read badly; invert/grayscale/monochrome
# variants often recover what a plain scale sweep misses (light HUD text on dark bg).
SCAN_TRANSFORMS = (
    {"scale": 3},
    {"scale": 3, "invertcolors": True},
    {"scale": 3, "grayscale": True},
    {"scale": 5, "invertcolors": True},
    {"scale": 3, "monochrome": 140},
    {"scale": 3, "monochrome": 180},
    {"scale": 5},
    {"scale": 2},
)


class LibOCR:
    # Game text removed before names are compared, e.g. a prefix the game adds to some entries.
    NameStripTexts: list[str] = []

    _highlights: list = []
    _highlightLock = threading.Lock()

    # Draws a box around a screen rect (debugging aid; every call site is commented out). No x clears it.
    # showTime > 0 waits that long and clears, < 0 clears after abs(showTime) without waiting.
    @classmethod
    def Highlight(cls, x=None, y=None, w=None, h=None, showTime: int = 0, color: str = "Red", d: int = 2) -> None:
        if x is None:
            cls._OnQt(cls._ClearHighlight)
            return
        cls._OnQt(lambda: cls._DrawHighlight(x, y, w, h, color, d))
        if showTime > 0:
            Sleep(showTime)
            cls.Highlight()
        elif showTime < 0:
            SetTimer(cls.Highlight, -abs(showTime))

    @classmethod
    def _DrawHighlight(cls, x, y, w, h, color: str, d: int) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QWidget
        with cls._highlightLock:
            if len(cls._highlights) == 0:
                flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowTransparentForInput)
                cls._highlights = [QWidget(None, flags) for _ in range(4)]
            for i, box in enumerate(cls._highlights, start=1):
                x1 = (x + w) if (i == 2) else (x - d)
                y1 = (y + h) if (i == 3) else (y - d)
                w1 = (w + (2 * d)) if (i in (1, 3)) else d
                h1 = (h + (2 * d)) if (i in (2, 4)) else d
                box.setStyleSheet(f"background: {color};")
                box.setGeometry(x1, y1, w1, h1)
                box.show()

    @classmethod
    def _ClearHighlight(cls) -> None:
        with cls._highlightLock:
            for box in cls._highlights:
                box.close()
                box.deleteLater()
            cls._highlights = []

    @staticmethod
    def _OnQt(fn: Callable[[], None]) -> None:
        from PySide6.QtCore import QCoreApplication, QTimer
        app = QCoreApplication.instance()
        if app is not None:
            QTimer.singleShot(0, app, fn)

    # Credit: iPhilip, Source: https://www.autohotkey.com/boards/viewtopic.php?style=17&p=509167#p509167
    # https://en.wikipedia.org/wiki/Levenshtein_distance#Iterative_with_two_matrix_rows
    @staticmethod
    def FuzzyMatch(source: str, target: str, caseSense: bool = True) -> int:
        if (source == target) if caseSense else (source.lower() == target.lower()):
            return 0
        if not caseSense:
            source = source.lower()
            target = target.lower()

        if len(source) == 0:
            return len(target)
        if len(target) == 0:
            return len(source)

        v0 = list(range(len(target) + 1))
        v1 = [0] * len(v0)
        for index, sourceChar in enumerate(source, start=1):
            v1[0] = index
            for j, targetChar in enumerate(target):
                v1[j + 1] = min(v1[j] + 1, v0[j + 1] + 1, v0[j] + (1 if (sourceChar != targetChar) else 0))
            v0 = list(v1)

        return v1[len(target)]

    # Normalize text to simple lowercase alphanumeric words.
    # This makes fuzzy matching more robust by removing punctuation and extra spaces.
    @classmethod
    def NormalizeName(cls, text: str) -> str:
        normalized = text
        for stripText in cls.NameStripTexts:
            normalized = normalized.replace(stripText, "")
        normalized = re.sub(r"[^A-Za-z0-9 ]+", "", normalized.translate(UMLAUTS))
        return re.sub(r" +", "", normalized).lower().replace("ij", "u")

    # Edit distance relative to the longer text: 0 is identical, 1 shares nothing.
    @classmethod
    def Score(cls, a: str, b: str) -> float:
        return cls.FuzzyMatch(a, b, False) / max(len(a), len(b), 1)

    # Clicks the leftmost word of an OCR result that matches one of `texts`. Words, not lines: a line can
    # join several buttons ("Cancel Confirm", "Pause Give Up") and its middle is between them.
    @classmethod
    def ClickWord(cls, result, texts, threshold: float = 0.30) -> bool:
        from automaton_commons.LibCommon import Click
        if not result:
            return False

        leftmost = None
        label = ""
        for word in result.words:
            for text in texts:
                if cls.NameMatches(word.text, text, threshold):
                    rect = word.boundingRect
                    if (leftmost is None) or (rect.x < leftmost.x):
                        leftmost = rect
                        label = word.text
                    break
        if leftmost is None:
            return False

        origin = GetGameClientOrigin()
        x = leftmost.x + (leftmost.w // 2) - origin[0]
        y = leftmost.y + (leftmost.h // 2) - origin[1]
        Logger.Log(f"Clicking '{label}' at [{x},{y}]", LogLevel.DEBUG)
        Click([x, y])
        return True

    # OCRs the area of a PixelDef, given in game client coordinates.
    # The words in the result are in screen, subtract GetGameClientOrigin() to click them.
    @staticmethod
    def FromArea(areaDef, scale: float = 1.0, background: bool = False):
        origin = GetGameClientOrigin()
        area = areaDef.Require()
        topLeft = area.GetTopLeftCoords()
        bottomRight = area.GetBottomRightCoords()
        return OCR.FromRect(origin[0] + topLeft[0], origin[1] + topLeft[1], bottomRight[0] - topLeft[0],
                             bottomRight[1] - topLeft[1], {"scale": scale, "lang": Locale.OcrLanguage(), "background": background})

    # Reads text from a screen rect, retrying across scales until a non-empty result is found.
    @staticmethod
    def ReadText(x, y, w, h, scales=DEFAULT_SCALES) -> str:
        Logger.Log(f">>> OCR scanning: x={x} y={y} w={w} h={h}", LogLevel.VERBOSE)
        for scale in scales:
            result = OCR.FromRect(x, y, w, h, {"scale": scale, "lang": Locale.OcrLanguage()})
            if result and (result.text.strip() != ""):
                Logger.Log("-- Detected OCR text: " + result.text, LogLevel.VERBOSE)
                return result.text
            Logger.Log(f"-- OCR empty at scale {scale}, retrying...", LogLevel.VERBOSE)
        return ""

    # True when OCR text matches expectedName, exactly or fuzzily within threshold.
    @classmethod
    def NameMatches(cls, ocrText: str, expectedName: str, threshold: float = 0.30, matchLevel: str = LogLevel.VERBOSE) -> bool:
        normalizedOCR = cls.NormalizeName(ocrText)
        normalizedName = cls.NormalizeName(expectedName)
        Logger.Log("-- Normalized OCR : " + normalizedOCR, LogLevel.VERYVERBOSE)
        Logger.Log("-- Normalized NAME: " + normalizedName, LogLevel.VERYVERBOSE)

        if normalizedOCR == "":
            return False
        if normalizedOCR == normalizedName:
            Logger.Log("-- Exact name match: " + normalizedName, matchLevel)
            return True

        score = cls.Score(normalizedOCR, normalizedName)
        if score <= threshold:
            Logger.Log(f"-- Fuzzy match: {normalizedName} (score={score})", matchLevel)
        return score <= threshold

    # Returns whichever candidate string best matches ocr_text (exact or fuzzily within
    # threshold), or "" if none of them qualify.
    @classmethod
    def BestNameMatch(cls, ocrText: str, candidates, threshold: float = 0.30) -> str:
        normalizedOCR = cls.NormalizeName(ocrText)
        Logger.Log("-- Normalized OCR: " + normalizedOCR, LogLevel.VERYVERBOSE)
        if normalizedOCR == "":
            return ""

        bestName = ""
        bestScore = 1.0
        for candidate in candidates:
            normalizedName = cls.NormalizeName(candidate)
            Logger.Log("-- Normalized DB Name: " + normalizedName, LogLevel.VERYVERBOSE)

            if normalizedOCR == normalizedName:
                Logger.Log("-- Exact name match: " + candidate, LogLevel.DEBUG)
                return candidate

            score = cls.Score(normalizedOCR, normalizedName)
            if score < bestScore:
                bestScore = score
                bestName = candidate
        if (bestName != "") and (bestScore <= threshold):
            Logger.Log(f"-- Best fuzzy match: {bestName} (score={bestScore})", LogLevel.DEBUG)
            return bestName
        return ""

    # OCRs a screen rect and returns the {x,y,w,h} of whichever LINE's text best matches expectedName
    @classmethod
    def LocateLine(cls, x, y, w, h, expectedName: str, threshold: float = 0.30, scales=DEFAULT_SCALES):
        normalizedName = cls.NormalizeName(expectedName)

        for scale in scales:
            result = OCR.FromRect(x, y, w, h, {"scale": scale, "lang": Locale.OcrLanguage()})
            if not result:
                continue
            Logger.Log("-- Detected OCR text: " + result.text, LogLevel.VERBOSE)

            bestRect = None
            bestScore = 1.0
            for line in result.lines:
                normalizedOCR = cls.NormalizeName(line.text)
                if normalizedOCR == "":
                    continue
                if (normalizedOCR == normalizedName) or (normalizedName in normalizedOCR):
                    return line.boundingRect
                score = cls.Score(normalizedOCR, normalizedName)
                if score < bestScore:
                    bestScore = score
                    bestRect = line.boundingRect
            if (bestRect is not None) and (bestScore <= threshold):
                return bestRect
        return False

    # The {x,y,w,h} of every line of an OCR result that holds expectedName, for lists where several rows share a name.
    @classmethod
    def LocateLines(cls, result, expectedName: str, threshold: float = 0.30) -> list:
        normalizedName = cls.NormalizeName(expectedName)
        rects = []
        for line in result.lines:
            if (normalizedName in cls.NormalizeName(line.text)) or cls.NameMatches(line.text, expectedName, threshold):
                rects.append(line.boundingRect)
        return rects

    # LocateLine with a settle-and-retry loop, for screens that may still be mid-animation.
    @classmethod
    def RetryLocateLine(cls, x, y, w, h, expectedName: str, attempts: int, threshold: float = 0.30, scales=DEFAULT_SCALES):
        for index in range(1, attempts + 1):
            line = cls.LocateLine(x, y, w, h, expectedName, threshold, scales)
            if line:
                Logger.Log(f"Matched at [{line.x}, {line.y}]", LogLevel.VERBOSE)
                return line
            if index < attempts:
                Logger.Log("No match yet, retrying after a short settle.", LogLevel.VERBOSE)
                Sleep(500)
        return False

    # OCRs a screen rect and returns the {x,y,w,h} of whichever card text best matches expectedName.
    @classmethod
    def LocateCardBlock(cls, x, y, w, h, expectedName: str, threshold: float = 0.30, scales=DEFAULT_SCALES):
        for scale in scales:
            blocks = cls._ReadCardBlocksAt(x, y, w, h, scale)
            rect = cls.MatchCardBlock(blocks, expectedName, threshold)
            if rect:
                return rect
        return False

    # The cards of a screen rect as (normalized text, {x,y,w,h}) pairs, left to right, from the first scale
    # that reads any text; [] when none does.
    @classmethod
    def ReadCardBlocks(cls, x, y, w, h, scales=DEFAULT_SCALES) -> list:
        for scale in scales:
            blocks = cls._ReadCardBlocksAt(x, y, w, h, scale)
            if blocks:
                return blocks
        return []

    # The {x,y,w,h} of the card in blocks whose text holds expectedName, exactly or fuzzily within threshold.
    @classmethod
    def MatchCardBlock(cls, blocks: list, expectedName: str, threshold: float = 0.30):
        normalizedName = cls.NormalizeName(expectedName)
        bestRect = None
        bestScore = 1.0
        for normalizedOCR, rect in blocks:
            if (normalizedOCR == normalizedName) or (normalizedName in normalizedOCR):
                return rect
            score = cls.Score(normalizedOCR, normalizedName)
            if score < bestScore:
                bestScore = score
                bestRect = rect
        if (bestRect is not None) and (bestScore <= threshold):
            return bestRect
        return False

    @classmethod
    def _ReadCardBlocksAt(cls, x, y, w, h, scale) -> list:
        result = OCR.FromRect(x, y, w, h, {"scale": scale, "lang": Locale.OcrLanguage()})
        if (not result) or (len(result.lines) == 0):
            return []
        Logger.Log("-- Detected OCR text: " + result.text, LogLevel.VERBOSE)

        avgH = 0
        for line in result.lines:
            avgH += line.h
        avgH = avgH // len(result.lines)

        def CompareFunc(p1, p2, avgH=avgH):
            overlapX = (p1.x < (p2.x + p2.w)) and ((p1.x + p1.w) > p2.x)
            return overlapX and (abs(p1.y - p2.y) < (avgH * 2.5))

        blocks = []
        for block in OCR.Cluster(result.lines, -1, -1, 1, CompareFunc):
            lines = block.words
            OCR.SortArray(lines, "N", "y")
            blockText = ""
            for line in lines:
                blockText += line.text + " "
            normalizedOCR = cls.NormalizeName(blockText)
            if normalizedOCR != "":
                blocks.append((normalizedOCR, block.boundingRect))
        blocks.sort(key=lambda pair: pair[1].x)
        return blocks

    # LocateCardBlock with a settle-and-retry loop, for screens that may still be mid-animation.
    @classmethod
    def RetryLocateCardBlock(cls, x, y, w, h, expectedName: str, attempts: int, threshold: float = 0.30, scales=DEFAULT_SCALES):
        for index in range(1, attempts + 1):
            block = cls.LocateCardBlock(x, y, w, h, expectedName, threshold, scales)
            if block:
                Logger.Log(f"Matched at [{block.x}, {block.y}]", LogLevel.VERBOSE)
                return block
            if index < attempts:
                Logger.Log("No match yet, retrying after a short settle.", LogLevel.VERBOSE)
                Sleep(500)
        return False

    # Runs OCR over a region, sweeping image transforms until one yields text.
    # When `pattern` is given, keeps sweeping until a transform's text matches it,
    # falling back to the first non-empty result if none match.
    @staticmethod
    def Scan(x, y, w, h, pattern: str = "", transforms=SCAN_TRANSFORMS, language: str = ""):
        origin = GetGameClientOrigin()
        absX = origin[0] + x
        absY = origin[1] + y
        Logger.Log(f">>> LibOCR.Scan: x={absX} y={absY} w={w} h={h}", LogLevel.VERBOSE)
        fallback = None
        for index, transform in enumerate(transforms, start=1):
            options = {**transform, "lang": language} if (language != "") else transform
            attempt = OCR.FromRect(absX, absY, w, h, options)
            if (not attempt) or (attempt.text.strip() == ""):
                Logger.Log(f">>> OCR empty for transform {index}, retrying...", LogLevel.VERBOSE)
                continue
            if (pattern == "") or re.search(pattern, attempt.text):
                return attempt
            Logger.Log(f">>> OCR transform {index} text '{attempt.text}' didn't match, retrying...", LogLevel.VERBOSE)
            if not fallback:
                fallback = attempt
        return fallback if fallback else ""
