import os
import sys
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

import numpy as np  # noqa: E402

from automaton_commons.libs.Ocr import OCR, Backend, Line, Rect, Result, Word  # noqa: E402
from automaton_commons.libs.OcrRapid import RapidOcrBackend  # noqa: E402
from automaton_commons.libs.OcrWindows import WindowsOcrBackend  # noqa: E402
from yorha import TargetError  # noqa: E402

BACKENDS = [WindowsOcrBackend, RapidOcrBackend]

# folder of real game screenshots, <game>\<WxH>\<name>.png; the test is skipped without it
SCREENSHOT_LIBRARY = os.environ.get("AUTOMATON_SCREENSHOTS", "")
SCREENSHOT = Path(SCREENSHOT_LIBRARY, "zzz", "2000x837", "team-select-remielle-phoenix-velina.png")
# game captures stay out of the repo; the test is skipped without this one
ERRANDS_CROP = Path(__file__).with_name("ocr_errands_try_1_coffee.png")


def ResultOf(*lines: list[tuple[str, int, int]]) -> Result:
    built = [Line(" ".join(text for text, _, _ in words), [Word(text, Rect(x, y, 10 * len(text), 20)) for text, x, y in words])
             for words in lines]
    return Result(built, "\n".join(line.text for line in built))


def test_FindStringReturnsTheMatchingWords():
    result = ResultOf([("Combat", 0, 0), ("Options", 70, 0)], [("Deploy", 0, 40)])
    found = result.FindString("options")
    assert found.text == "Options"
    assert found.boundingRect == Rect(70, 0, 70, 20)
    with pytest.raises(TargetError):
        result.FindString("Retreat")


def test_ClusterGroupsStackedLines():
    result = ResultOf([("Stage", 0, 0)], [("Name", 0, 25)], [("Far", 300, 0)])
    blocks = OCR.Cluster(result.lines, -1, -1, 1, lambda p1, p2: (abs(p1.x - p2.x) < 50) and (abs(p1.y - p2.y) < 40))
    assert {block.text for block in blocks} == {"Stage Name", "Far"}


def test_PrepareImageScalesAndPadsToFortyPixels():
    pixels = np.zeros((20, 20, 4), dtype=np.uint8)
    pixels[:, :, 2] = 200
    image = OCR.PrepareImage(pixels, 0, 0, 10, 10, {"scale": 2, "monochrome": 150})
    assert image.shape == (40, 40, 3)
    assert int(image.max()) == 0  # red 200 has luminance 60, under the threshold


def test_PrepareImageStretchesByNearestNeighbourLikeOpencv():
    pixels = np.zeros((1, 4, 4), dtype=np.uint8)
    pixels[0, :, 0] = [10, 20, 30, 40]
    image = OCR.PrepareImage(pixels, 0, 0, 4, 1, {"scale": 1.5})
    # 6 columns from 4: source floor(i * 4 / 6) = 0 0 1 2 2 3; the rows past the first are the padding
    assert list(image[0, :6, 0]) == [10, 10, 20, 30, 30, 40]


def test_WordsDetectedApartAreRegroupedIntoLinesReadLeftToRight():
    words = [Word("Try", Rect(0, 102, 30, 20)), Word("coffee", Rect(60, 100, 60, 24)),
             Word("Below", Rect(0, 150, 50, 20)), Word("1", Rect(40, 101, 10, 21))]
    lines = RapidOcrBackend._GroupLines(words)
    assert [" ".join(word.text for word in line) for line in lines] == ["Try 1 coffee", "Below"]


# The errands box Dailies reads, prepared as the macro prepares it (scale 3, monochrome 150): Paddle
# detects "Try", "coffee" and "1" as separate boxes.
@pytest.mark.skipif(not ERRANDS_CROP.exists(), reason="errands capture not available")
@pytest.mark.parametrize("backend", BACKENDS, ids=lambda backend: backend.__name__)
def test_BothBackendsFindAPhrasePaddleDetectsAsSeparateBoxes(backend):
    from PIL import Image
    rgb = np.array(Image.open(ERRANDS_CROP).convert("RGB"))
    result = backend.Recognize(np.ascontiguousarray(rgb[:, :, ::-1]))
    assert result.FindString("Try 1 coffee").text == "Try 1 coffee"


@pytest.mark.skipif((SCREENSHOT_LIBRARY == "") or (not SCREENSHOT.exists()), reason="screenshot library not available")
def test_ReadsAgentNamesFromARealScreenshot():
    from PIL import Image
    rgb = np.array(Image.open(SCREENSHOT).convert("RGB"))
    bgra = np.dstack([rgb[:, :, ::-1], np.zeros(rgb.shape[:2], dtype=np.uint8)])
    x, y, w, h = 420, 680, 880, 50
    image = OCR.PrepareImage(bgra, x, y, w, h, {"scale": 2})
    result = OCR.NormalizeCoordinates(OCR.Recognize(image), 2, x, y)
    assert {"Remielle", "Phoenix", "Velina"} <= {word.text for word in result.words}
    phoenix = result.FindString("Phoenix")
    assert 800 <= phoenix.x <= 820
    assert 685 <= phoenix.y <= 700


def test_PreloadLeavesTheTimerAndOneOffEnginesReady(monkeypatch):
    import threading
    monkeypatch.setattr(Backend, "_engines", {})
    OCR.Preload()
    for thread in threading.enumerate():
        if thread.name == "ocr-preload":
            thread.join()
    assert len(Backend._engines) == 2

def test_SamePixelsReadOnce(monkeypatch):
    import automaton_commons.libs.Ocr as ocr_module
    from automaton_commons.screen.ScreenSnapshot import Frame, ScreenSnapshot

    pixels = np.zeros((20, 60, 4), dtype=np.uint8)
    calls = []

    def Recognize(image):
        calls.append(image.copy())
        return ResultOf([("Dismantle", 0, 0)])

    monkeypatch.setattr(ocr_module, "WinExist", lambda title: 1)
    monkeypatch.setattr(ocr_module, "ClientToScreen", lambda hwnd, x, y: (0, 0))
    monkeypatch.setattr(ScreenSnapshot, "LiveArea", classmethod(lambda cls, x1, y1, x2, y2: Frame(1, pixels.copy(), x1, y1)))
    monkeypatch.setattr(OCR, "Recognize", staticmethod(lambda image, background=False, language="": Recognize(image)))
    monkeypatch.setattr(OCR, "_cache", {})

    first = OCR.FromRect(100, 50, 60, 20)
    first.words[0].boundingRect = Rect(0, 0, 1, 1)
    second = OCR.FromRect(100, 50, 60, 20)
    assert len(calls) == 1
    assert second.text == "Dismantle"
    assert second.words[0].boundingRect == Rect(100, 50, 90, 20)

    pixels[5, 5, :3] = 255
    OCR.FromRect(100, 50, 60, 20)
    assert len(calls) == 2
    OCR.FromRect(100, 50, 60, 20, {"scale": 2})
    assert len(calls) == 3
