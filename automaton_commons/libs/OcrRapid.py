"""OCR backend on PaddleOCR models through ONNX (rapidocr + onnxruntime), for systems without Windows OCR.

Two engines, each created once: a light one for checks that run on a timer (background) and a multi-threaded
one for one-off reads, each with its own lock.
"""

from __future__ import annotations

import os
import threading

import numpy as np

from automaton_commons.libs.OcrResult import Line, Rect, Result, Word

NAME = "rapidocr"
# words whose vertical overlap covers this share of the shorter one sit on the same line
LINE_OVERLAP = 0.5


class RapidOcrBackend:
    _engines: dict = {}
    _locks = {True: threading.Lock(), False: threading.Lock()}

    # Detection keeps a crop's own size up to 2000 px; the default scaled its short side up to 736, so a
    # 225x60 marker ran as 2760x736 (over 1 s a call). Game text is never rotated, so the angle classifier
    # is off. Timer checks run on two threads to leave the other cores to the game.
    ENGINE_PARAMS = {
        "Global.log_level": "error",
        "Global.use_cls": False,
        "Det.limit_type": "max",
        "Det.limit_side_len": 2000,
        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
    }
    # One-off reads use the physical cores: on 16 logical cores, 8 threads were fastest and 16 slower than 2.
    ONE_OFF_THREADS = max(2, (os.cpu_count() or 4) // 2)

    @classmethod
    def _GetEngine(cls, background: bool):
        if background not in cls._engines:
            from rapidocr import RapidOCR
            params = dict(cls.ENGINE_PARAMS)
            if not background:
                params["EngineConfig.onnxruntime.intra_op_num_threads"] = cls.ONE_OFF_THREADS
            cls._engines[background] = RapidOCR(params=params)
        return cls._engines[background]

    # Loading the models takes seconds and each engine's first read another ~0.25 s; doing both at startup
    # keeps them off the first real read. Holds each engine's lock, so a read that comes first waits for this
    # load instead of starting a second one.
    @classmethod
    def Preload(cls, language: str = "") -> None:
        import cv2
        # text at the battery band's size: a blank image detects no box, so it left recognition cold
        sample = np.full((65, 1280, 3), 30, dtype=np.uint8)
        cv2.putText(sample, "123/240 77 311", (40, 48), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (230, 230, 230), 3)
        for background in (False, True):
            with cls._locks[background]:
                cls._GetEngine(background)
            cls.Recognize(sample, background)

    @staticmethod
    def Languages() -> list[str]:
        """None to install: the models carry their languages."""
        return []

    # The models read English and Chinese whatever the language asked for.
    @classmethod
    def Recognize(cls, image: np.ndarray, background: bool = False, language: str = "") -> Result:
        with cls._locks[background]:
            output = cls._GetEngine(background)(image, return_word_box=True)
        boxes = output.boxes if (output.boxes is not None) else []
        texts = output.txts or ()
        wordResults = output.word_results or ()
        words = []
        for index, (box, text) in enumerate(zip(boxes, texts)):
            words.extend(cls._LineWords(text, box, wordResults[index] if (index < len(wordResults)) else ()))
        lines = [Line(" ".join(word.text for word in lineWords), lineWords) for lineWords in cls._GroupLines(words)]
        return Result(lines, "\n".join(line.text for line in lines))

    # Paddle detects text by box and can split one line into several ("Try", "coffee", "1"). Windows OCR
    # returned whole lines, so the words are regrouped: words that share most of their height are one
    # line, read left to right, and lines go top to bottom.
    @staticmethod
    def _GroupLines(words: list[Word]) -> list[list[Word]]:
        lines: list[list[Word]] = []
        for word in sorted(words, key=lambda item: item.y):
            for line in lines:
                top = max(word.y, min(other.y for other in line))
                bottom = min(word.y + word.h, max(other.y + other.h for other in line))
                shortest = min(word.h, min(other.h for other in line))
                if (shortest > 0) and ((bottom - top) >= (shortest * LINE_OVERLAP)):
                    line.append(word)
                    break
            else:
                lines.append([word])
        return [sorted(line, key=lambda item: item.x) for line in lines]

    @staticmethod
    def _BoxRect(box) -> Rect:
        points = np.asarray(box, dtype=float)
        left, top = points[:, 0].min(), points[:, 1].min()
        return Rect(int(left), int(top), int(points[:, 0].max() - left), int(points[:, 1].max() - top))

    @classmethod
    def _LineWords(cls, text: str, box, wordBoxes) -> list[Word]:
        words = [Word(str(entry[0]), cls._BoxRect(entry[2])) for entry in wordBoxes if str(entry[0]).strip() != ""]
        if words:
            return words
        # No word boxes: split the line's box by character count, like a monospaced line.
        rect = cls._BoxRect(box)
        parts = text.split()
        total = max(len(text), 1)
        words = []
        offset = 0
        for part in parts:
            start = text.index(part, offset)
            offset = start + len(part)
            left = rect.x + int((rect.w * start) / total)
            right = rect.x + int((rect.w * offset) / total)
            words.append(Word(part, Rect(left, rect.y, right - left, rect.h)))
        return words
