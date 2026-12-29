from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace

import numpy as np

from automaton_commons.utils.login.SliderMotion import DragMouse

# --- geometry, native 3440x1440 -------------------------------------------------
REFERENCE_SCREEN = (3440, 1440)
# the popup grows with the height only up to this shape: narrower screens (16:9, 16:10) scale it by their width
POPUP_ASPECT = 64 / 27
DEFAULT_PUZZLE_RECT = (1450, 482, 540, 360)
DEFAULT_TRACK_Y = 900
DEFAULT_THUMB_TRAVEL = (1522, 1918)
DEFAULT_REFRESH_ICON = (1536, 1008)
DEFAULT_ACCENT_STRIP = (1700, 377, 40, 3)
PICTURE_TO_THUMB_RATIO = 1.0
PIECE_WIDTH = 88
# how far from the exact gap a drag may end, as a part of the piece's width
LANDING_ERROR = 0.06
# never 0 or 1: the match can be 1 px off and cancel it out
MIN_LANDING_ERROR_PX = 2
ACCENT_GREEN = (0x4C, 0xC0, 0x2A)
ACCENT_RED = (0xF0, 0x4B, 0x32)
ACCENT_BLUE = (0x53, 0x81, 0xFD)
MIN_MATCH_SCORE = 0.85
MIN_EDGES = 5
FLAT_PATCH_NORM = 1.0
RESULT_POLLS = 25
RESULT_POLL_SECONDS = 0.1
READY_POLLS = 50
STABLE_FRAMES = 3
# press to release, picked at random for each drag
DRAG_SECONDS = (0.5, 1.5)
REFRESH_CLICK_SECONDS = 0.2
REFRESH_SETTLE_SECONDS = 1.0


@dataclass
class SlidePuzzleResult:
    pieceX: int          # puzzle-image coords
    gapX: int
    deltaImage: int
    thumbFrom: int
    thumbTo: int
    score: float
    state: str            # "idle" | "passed" | "failed" | "unknown"


@dataclass(frozen=True)
class SlidePuzzleGeometry:
    puzzleRect: tuple[int, int, int, int] = DEFAULT_PUZZLE_RECT
    trackY: int = DEFAULT_TRACK_Y
    thumbTravel: tuple[int, int] = DEFAULT_THUMB_TRAVEL
    refreshIcon: tuple[int, int] = DEFAULT_REFRESH_ICON
    accentStrip: tuple[int, int, int, int] = DEFAULT_ACCENT_STRIP

    def ForScreen(self, width: int, height: int) -> SlidePuzzleGeometry:
        scale = min(height, width / POPUP_ASPECT) / REFERENCE_SCREEN[1]
        centerX = width / 2
        centerY = height / 2

        def ScalePoint(point: tuple[int, int]) -> tuple[int, int]:
            return (round(centerX + ((point[0] - (REFERENCE_SCREEN[0] / 2)) * scale)),
                    round(centerY + ((point[1] - (REFERENCE_SCREEN[1] / 2)) * scale)))

        x, y, w, h = self.puzzleRect
        return replace(
            self,
            puzzleRect=(*ScalePoint((x, y)), round(w * scale), round(h * scale)),
            trackY=ScalePoint((0, self.trackY))[1],
            thumbTravel=(ScalePoint((self.thumbTravel[0], 0))[0], ScalePoint((self.thumbTravel[1], 0))[0]),
            refreshIcon=ScalePoint(self.refreshIcon),
            accentStrip=(*ScalePoint(self.accentStrip[:2]),
                         max(1, round(self.accentStrip[2] * scale)), max(1, round(self.accentStrip[3] * scale))),
        )


DEFAULT_GEOMETRY = SlidePuzzleGeometry()


# --- capture / input injection --------------------------------------------------
Grab = Callable[[int, int, int, int], np.ndarray]   # x, y, w, h -> HxWx3 uint8
DragTo = Callable[[int, int, int, int, float], None]   # x0, y0, x1, y1, seconds from press to release
KeepPicture = Callable[[np.ndarray, float], None]   # the puzzle picture, its score
Note = Callable[[str], None]   # a step that just ended


# --- image helpers --------------------------------------------------------------
def _Gray(rgb: np.ndarray) -> np.ndarray:
    return rgb[:, :, :3].mean(axis=2, dtype=np.float32)


def _Gradient(gray: np.ndarray) -> np.ndarray:
    g = gray.astype(np.float32, copy=False)
    gx = np.zeros_like(g)
    gy = np.zeros_like(g)
    gx[:, 1:] = np.abs(np.diff(g, axis=1))
    gy[1:, :] = np.abs(np.diff(g, axis=0))
    return np.minimum(gx, 255.0) + np.minimum(gy, 255.0)


def _PatchScores(strip: np.ndarray, pieceXs: list[int], size: int) -> np.ndarray:
    """Normalized correlation (-1 to 1) of the patch at each pieceX with the patch at every x of the strip."""
    windows = np.lib.stride_tricks.sliding_window_view(strip, size, axis=1)
    patches = windows.transpose(1, 0, 2).reshape(windows.shape[1], -1)
    patches = patches - patches.mean(axis=1, keepdims=True)
    norms = np.sqrt(np.einsum("ij,ij->i", patches, patches))
    # A flat patch has no pattern to compare: it scores 0
    patches[norms < FLAT_PATCH_NORM] = 0.0
    patches /= np.maximum(norms, FLAT_PATCH_NORM)[:, None]
    # Not @: its worker threads fight a running game for the CPU, and the search takes seconds instead of half of one
    return np.einsum("ik,jk->ij", patches[pieceXs], patches)


def _PieceRows(gradient: np.ndarray) -> Iterator[tuple[int, list[int]]]:
    """Each y with the xs where the piece may be. Flat patches correlate ambiguously: they need some internal edges."""
    scale = gradient.shape[1] / 540
    size = max(8, round(48 * scale))
    step = max(1, round(4 * scale))
    for y in range(round(10 * scale), gradient.shape[0] - size, step):
        pieceXs = [x for x in range(round(20 * scale), round(65 * scale), step)
                   if gradient[y:y + size, x:x + size].mean() >= MIN_EDGES]
        if pieceXs:
            yield y, pieceXs


def _HasPieceEdges(rgb: np.ndarray) -> bool:
    return any(True for _ in _PieceRows(_Gradient(_Gray(rgb))))


def _MatchPiece(rgb: np.ndarray) -> tuple[int, int, float]:
    """Match tile interiors without depending on the changing outline shape."""
    gray = _Gray(rgb)
    scale = gray.shape[1] / 540
    size = max(8, round(48 * scale))
    separation = round(100 * scale)
    bestScore, pieceX, gapX = 0.0, 0, 0
    for y, pieceXs in _PieceRows(_Gradient(gray)):
        for x, scores in zip(pieceXs, _PatchScores(gray[y:y + size], pieceXs, size)):
            firstGap = x + separation
            offset = int(np.argmax(scores[firstGap:]))
            score = float(scores[firstGap + offset])
            if score > bestScore:
                bestScore, pieceX, gapX = score, x, firstGap + offset
    return pieceX, gapX, bestScore


def _AccentState(rgb: np.ndarray) -> str:
    s = rgb[:, :, :3].reshape(-1, 3).mean(axis=0)
    cands = {
        "passed": ACCENT_GREEN,
        "failed": ACCENT_RED,
        "idle": ACCENT_BLUE,
    }
    best, bestD = "unknown", 1e9
    for name, ref in cands.items():
        d = sum((int(a) - int(b)) ** 2 for a, b in zip(s, ref))
        if d < bestD:
            best, bestD = name, d
    return best if bestD < 3 * 45 ** 2 else "unknown"


# --- public API -----------------------------------------------------------------
def MeasureSlidePuzzle(puzzleRgb: np.ndarray) -> SlidePuzzleResult:
    """Pure-image half: where is the piece, where does it need to go."""
    # Build the image template from the piece once it is located.
    pieceX, gapX, score = _MatchPiece(puzzleRgb)

    return SlidePuzzleResult(
        pieceX=pieceX,
        gapX=gapX,
        deltaImage=gapX - pieceX,
        thumbFrom=DEFAULT_THUMB_TRAVEL[0],
        thumbTo=DEFAULT_THUMB_TRAVEL[0],
        score=score,
        state="unknown",
    )


def _WaitForArtwork(grab: Grab, wait: Callable[[float], None], geometry: SlidePuzzleGeometry) -> np.ndarray | None:
    """The still picture once a piece can be seen in it, else the last still one. None without a still picture."""
    previous = None
    stillArt = None
    stableFrames = 0
    for _ in range(READY_POLLS):
        wait(RESULT_POLL_SECONDS)
        if _AccentState(grab(*geometry.accentStrip)) != "idle":
            previous, stillArt, stableFrames = None, None, 0
            continue
        art = grab(*geometry.puzzleRect)
        sample = art[::4, ::4, :3]
        if (previous is not None) and np.array_equal(sample, previous):
            stableFrames += 1
        else:
            stableFrames = 1
        if stableFrames >= STABLE_FRAMES:
            if _HasPieceEdges(art):
                return art
            stillArt = art
        previous = sample.copy()
    return stillArt


def SolveSlidePuzzle(
    grab: Grab,
    drag: DragTo,
    *,
    attempts: int = 3,
    rng: np.random.Generator | None = None,
    geometry: SlidePuzzleGeometry = DEFAULT_GEOMETRY,
    wait: Callable[[float], None] = time.sleep,
    keepWeakMatch: KeepPicture = lambda art, score: None,
    note: Note = lambda step: None,
) -> SlidePuzzleResult:
    """Locate the notch, drag the thumb onto it, verify via the accent strip."""
    rng = rng or np.random.default_rng()
    result = SlidePuzzleResult(0, 0, 0, geometry.thumbTravel[0], geometry.thumbTravel[0], 0.0, "unknown")

    for attempt in range(attempts):
        if attempt > 0:
            _RequestFreshPuzzle(drag, wait, geometry)
        art = _WaitForArtwork(grab, wait, geometry)
        note(f"attempt {attempt + 1}, {'no picture' if (art is None) else 'picture ready'}")
        if art is None:
            return result
        result = MeasureSlidePuzzle(art)
        note(f"measured, score={result.score:.3f}")
        if result.score < MIN_MATCH_SCORE:
            keepWeakMatch(art, result.score)
            continue

        thumbTo = _LandingSpot(result.deltaImage, geometry, rng)
        result.thumbFrom = geometry.thumbTravel[0]
        result.thumbTo = thumbTo

        _HumanDrag(drag, geometry.trackY, geometry.thumbTravel[0], thumbTo, rng)
        note("dragged")
        result.state = _WaitForVerdict(grab, wait, geometry)
        note(f"verdict: {result.state}")
        if result.state == "passed":
            return result

    return result


def _LandingSpot(deltaImage: int, geometry: SlidePuzzleGeometry, rng: np.random.Generator) -> int:
    """Where to release the thumb: near the gap, never exactly on it."""
    trackStart, trackEnd = geometry.thumbTravel
    exact = min(trackEnd, round(trackStart + (deltaImage / PICTURE_TO_THUMB_RATIO)))
    pieceWidth = PIECE_WIDTH * (geometry.puzzleRect[2] / DEFAULT_PUZZLE_RECT[2])
    largest = max(MIN_LANDING_ERROR_PX, round(pieceWidth * LANDING_ERROR))
    error = int(rng.integers(MIN_LANDING_ERROR_PX, largest + 1))
    canOvershoot = (exact + error) <= trackEnd
    return (exact + error) if (canOvershoot and (rng.random() < 0.5)) else (exact - error)


def _WaitForVerdict(grab: Grab, wait: Callable[[float], None], geometry: SlidePuzzleGeometry) -> str:
    state = "unknown"
    for _ in range(RESULT_POLLS):
        wait(RESULT_POLL_SECONDS)
        state = _AccentState(grab(*geometry.accentStrip))
        if state in ("passed", "failed"):
            break
    return state


def _RequestFreshPuzzle(drag: DragTo, wait: Callable[[float], None], geometry: SlidePuzzleGeometry) -> None:
    wait(REFRESH_SETTLE_SECONDS)
    drag(*geometry.refreshIcon, *geometry.refreshIcon, REFRESH_CLICK_SECONDS)
    wait(REFRESH_SETTLE_SECONDS)


def _HumanDrag(drag: DragTo, trackY: int, x0: int, x1: int, rng: np.random.Generator) -> None:
    """Perform one continuous drag so the input backend keeps the button held."""
    if x0 == x1:
        return
    jitteredY = trackY + int(rng.normal(0, 1.5))
    drag(x0, jitteredY, x1, jitteredY, float(rng.uniform(*DRAG_SECONDS)))


def _KeepWeakMatch(art: np.ndarray, score: float) -> None:
    from PySide6.QtGui import QImage

    from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
    from automaton_commons.utils.storage.FileHelper import FileHelper

    height, width = art.shape[:2]
    # the archive folder, unlike the log's own, is ignored by git when running from source
    folder = os.path.dirname(FileHelper.GetLogZipLocation(1))
    path = os.path.join(folder, f"slide_puzzle_{time.strftime('%Y%m%d-%H%M%S')}_{score:.3f}.png")
    saved = QImage(art.tobytes(), width, height, width * 3, QImage.Format.Format_RGB888).save(path)
    Logger.Log(f"Slide puzzle: weak match, score={score:.3f}, picture {path if saved else 'not saved'}", LogLevel.WARN)


def _LogStep(step: str) -> None:
    from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel

    Logger.Log(f"Slide puzzle: {step}", LogLevel.VERBOSE)


def _Capture(x: int, y: int, width: int, height: int) -> np.ndarray:
    from automaton_commons.screen.capture.ScreenSnapshot import ScreenSnapshot

    return ScreenSnapshot.AreaPixels(x, y, width, height)[:, :, 2::-1]


def IsCurrentPuzzleRejected() -> bool:
    """The popup is still open, red after a wrong drag."""
    from automaton_commons.screen.window.GameFocus import GameWindow
    from yorha import WinGetClientPos

    window = GameWindow()
    if not window:
        return False
    _, _, width, height = WinGetClientPos(window)
    return _AccentState(_Capture(*DEFAULT_GEOMETRY.ForScreen(width, height).accentStrip)) == "failed"


def SolveCurrentSlidePuzzle(*, attempts: int = 3,
                            rng: np.random.Generator | None = None) -> SlidePuzzleResult:
    """Solve the puzzle using the active game window and native input helpers."""
    from automaton_commons.screen.window.GameFocus import GameWindow, KeepGameInFront
    from yorha import Sleep, WinActive, WinGetClientPos

    window = GameWindow()
    if not window:
        raise OSError("Game window is unavailable")
    KeepGameInFront()
    _, _, width, height = WinGetClientPos(window)
    geometry = DEFAULT_GEOMETRY.ForScreen(width, height)
    rng = rng or np.random.default_rng()

    def Drag(x0: int, y0: int, x1: int, y1: int, seconds: float) -> None:
        KeepGameInFront()
        if not WinActive(window):
            raise OSError("Game must be active before dragging the puzzle")
        DragMouse(x0, y0, x1, y1, seconds, rng)

    return SolveSlidePuzzle(_Capture, Drag, attempts=attempts, rng=rng, geometry=geometry,
                            wait=lambda seconds: Sleep(round(seconds * 1000)), keepWeakMatch=_KeepWeakMatch,
                            note=_LogStep)
