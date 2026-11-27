"""What an OCR read returns, whichever backend read it: Result / Line / Word with x, y, w, h like the AHK
OCR library's objects, and Cluster for OCR.cluster."""

from __future__ import annotations

from dataclasses import dataclass, field

from yorha import TargetError


@dataclass(slots=True)
class Rect:
    x: int
    y: int
    w: int
    h: int


class _Common:
    """x, y, w, h read from boundingRect, like OCR.Common."""

    @property
    def x(self) -> int:
        return self.boundingRect.x

    @property
    def y(self) -> int:
        return self.boundingRect.y

    @property
    def w(self) -> int:
        return self.boundingRect.w

    @property
    def h(self) -> int:
        return self.boundingRect.h


def WordsBoundingRect(*words) -> Rect:
    if len(words) == 0:
        raise ValueError("This function requires at least one argument")
    x1 = min(word.x for word in words)
    y1 = min(word.y for word in words)
    x2 = max(word.x + word.w for word in words)
    y2 = max(word.y + word.h for word in words)
    return Rect(x1, y1, x2 - x1, y2 - y1)


@dataclass(eq=False)
class Word(_Common):
    text: str
    boundingRect: Rect


@dataclass(eq=False)
class Line(_Common):
    text: str
    words: list[Word] = field(default_factory=list)

    @property
    def boundingRect(self) -> Rect:
        return WordsBoundingRect(*self.words)


@dataclass(eq=False)
class Cluster(_Common):
    text: str
    words: list
    boundingRect: Rect


@dataclass(eq=False)
class Result(_Common):
    lines: list[Line]
    text: str = ""

    @property
    def words(self) -> list[Word]:
        return [word for line in self.lines for word in line.words]

    @property
    def boundingRect(self) -> Rect:
        return WordsBoundingRect(*self.words)

    def FindString(self, needle: str, caseSense: bool = False) -> Result:
        """A Result holding the words of the first match of `needle`; TargetError when it is not there.
        A partial match takes the whole word: in "hello world" searching "wo" returns "world"."""
        if not isinstance(needle, str):
            raise TypeError(f"Needle is required to be a string, not type {type(needle).__name__}")
        if needle.strip(" \t\n\r") == "":
            raise ValueError("Needle cannot be an empty string")
        needle = " ".join(needle.replace("\t", " ").split(" "))
        haystack = ""
        spans: list[tuple[int, int, Word]] = []
        for line in self.lines:
            haystack += "\n"
            for index, word in enumerate(line.words):
                if index > 0:
                    haystack += " "
                spans.append((len(haystack), len(haystack) + len(word.text), word))
                haystack += word.text
        haystack += "\n"
        searchIn = haystack if caseSense else haystack.lower()
        position = searchIn.find(needle if caseSense else needle.lower())
        if position < 0:
            raise TargetError(f'The target string "{needle}" was not found')
        end = position + len(needle)
        foundWords = [word for (start, stop, word) in spans if (start < end) and (stop > position)]
        foundLines = [Line(" ".join(word.text for word in line.words if word in foundWords),
                            [word for word in line.words if word in foundWords])
                       for line in self.lines if any(word in foundWords for word in line.words)]
        return Result(foundLines, " ".join(line.text for line in foundLines))
