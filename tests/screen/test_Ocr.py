import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

import numpy as np  # noqa: E402

from automaton_commons.libs.Ocr import OCR, Backend, Line, Rect, Result, Word  # noqa: E402
from automaton_commons.libs.OcrRapid import RapidOcrBackend  # noqa: E402
from automaton_commons.libs.OcrWindows import WindowsOcrBackend  # noqa: E402
from yorha import TargetError  # noqa: E402
from yorha.vision.Capture import LoadImageBgr  # noqa: E402

BACKENDS = [WindowsOcrBackend, RapidOcrBackend]

# folder of real game screenshots, <game>\<WxH>\<name>.png; the test is skipped without it
SCREENSHOT_LIBRARY = os.environ.get("AUTOMATON_SCREENSHOTS", "")
SCREENSHOT = Path(SCREENSHOT_LIBRARY, "zzz", "2000x837", "team-select-remielle-phoenix-velina.png")
# game captures stay out of the repo; the test is skipped without this one
ERRANDS_CROP = Path(__file__).parents[1] / "ocr_errands_try_1_coffee.png"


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


def test_PrepareImageKeepsOnlyTheTextsGreyWhateverIsBehind():
    pixels = np.zeros((1, 5, 4), dtype=np.uint8)
    pixels[0, :, :3] = [(102, 102, 102), (108, 96, 102), (255, 255, 255), (102, 102, 140), (0, 0, 0)]
    image = OCR.PrepareImage(pixels, 0, 0, 5, 1, {"only": (102, 6)})
    assert image[0, :5].tolist() == [[0] * 3, [0] * 3, [255] * 3, [255] * 3, [255] * 3]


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
    bgr = LoadImageBgr(str(ERRANDS_CROP)).astype(np.uint8)
    result = backend.Recognize(bgr)
    assert result.FindString("Try 1 coffee").text == "Try 1 coffee"


# Real reads of the Hollow Zero "Remove" buttons (area 1860x430 at scale 2): the same button read level and at 4.6 degrees.
@pytest.mark.parametrize(("angle", "centerX", "centerY"), [(None, 344, 204), (0.0, 344, 204), (4.6, 330, 334)])
def test_WordsComeBackWhereTheyAreWhenWindowsDetectsATiltedText(monkeypatch, angle, centerX, centerY):
    rect = SimpleNamespace(x=centerX - 80, y=centerY - 20, width=160, height=40)
    line = SimpleNamespace(text="Remove", words=[SimpleNamespace(text="Remove", bounding_rect=rect)])

    async def Read(engine, bitmap):
        return SimpleNamespace(text="Remove", text_angle=angle, lines=[line])

    monkeypatch.setattr(WindowsOcrBackend, "_Read", staticmethod(Read))
    word = WindowsOcrBackend.Recognize(np.zeros((860, 3720, 3), dtype=np.uint8)).words[0]
    assert abs((word.x + (word.w // 2)) - 344) <= 10
    assert abs((word.y + (word.h // 2)) - 204) <= 10


@pytest.mark.skipif((SCREENSHOT_LIBRARY == "") or (not SCREENSHOT.exists()), reason="screenshot library not available")
def test_ReadsAgentNamesFromARealScreenshot():
    bgr = LoadImageBgr(str(SCREENSHOT)).astype(np.uint8)
    bgra = np.dstack([bgr, np.zeros(bgr.shape[:2], dtype=np.uint8)])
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
    monkeypatch.setattr(OCR, "_preloaded", set())
    OCR.Preload()
    for thread in threading.enumerate():
        if thread.name == "ocr-preload":
            thread.join()
    assert len(Backend._engines) == 2


def FakeCapture(monkeypatch, pixels, recognize, client=(2560, 1440)):
    """FromRect reads `pixels` from a game client of size `client`; `recognize` stands in for the engine."""
    import automaton_commons.libs.Ocr as ocr_module
    from automaton_commons.screen.capture import LibScreen
    from automaton_commons.screen.capture.ScreenSnapshot import ScreenSnapshot
    from yorha.vision.Capture import Frame

    monkeypatch.setattr(LibScreen, "GetGameClientSize", lambda: list(client))
    monkeypatch.setattr(ocr_module, "GameWindow", lambda: 1)
    monkeypatch.setattr(ocr_module, "ClientToScreen", lambda hwnd, x, y: (0, 0))
    monkeypatch.setattr(ScreenSnapshot, "LiveArea", classmethod(lambda cls, x1, y1, x2, y2: Frame(1, pixels.copy(), x1, y1)))
    monkeypatch.setattr(OCR, "Recognize", staticmethod(lambda image, background=False, language="": recognize(image)))
    monkeypatch.setattr(OCR, "_cache", {})


def test_SamePixelsReadOnce(monkeypatch):
    pixels = np.zeros((20, 60, 4), dtype=np.uint8)
    calls = []

    def Recognize(image):
        calls.append(image.copy())
        return ResultOf([("Dismantle", 0, 0)])

    FakeCapture(monkeypatch, pixels, Recognize)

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


def test_4kTextIsStretchedToTheSizeItHasAtQhd(monkeypatch):
    sizes = []

    def Recognize(image):
        sizes.append(image.shape[:2])
        return ResultOf([("Go", 300, 150)])

    # the same Go button area: 300x273 at 2560x1440, 450x410 at 3840x2160
    FakeCapture(monkeypatch, np.zeros((410, 450, 4), dtype=np.uint8), Recognize, (3840, 2160))
    result = OCR.FromRect(0, 0, 450, 410, {"scale": 3})

    assert sizes[0] == (820, 900)
    assert result.words[0].boundingRect.x == 150


def test_WideAreaIsStretchedNoFurtherThanTheEngineTakes(monkeypatch):
    sizes = []

    def Recognize(image):
        sizes.append(image.shape[:2])
        return ResultOf([("Investigation", 3000, 300)])

    # a 4K carousel band asked at x4 would be 10240 px wide even at the 4K scale (x4 / 1.5)
    FakeCapture(monkeypatch, np.zeros((300, 3840, 4), dtype=np.uint8), Recognize, (3840, 2160))
    result = OCR.FromRect(0, 0, 3840, 300, {"scale": 4})

    import automaton_commons.libs.Ocr as ocr_module
    assert max(sizes[0]) <= ocr_module.MAX_SIDE
    # the words come back in screen pixels, divided by the scale actually used
    assert result.words[0].boundingRect.x == int(3000 / (9999 / 3840))
