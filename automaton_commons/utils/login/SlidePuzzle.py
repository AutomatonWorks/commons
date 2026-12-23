from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np

# --- geometry, native 3440x1440 -------------------------------------------------
REFERENCE_SCREEN = (3440, 1440)
DEFAULT_PUZZLE_RECT = (1450, 482, 540, 360)
DEFAULT_TRACK_Y = 900
DEFAULT_THUMB_TRAVEL = (1522, 1918)
DEFAULT_REFRESH_ICON = (1536, 1008)
DEFAULT_ACCENT_STRIP = (1700, 377, 40, 3)
PICTURE_TO_THUMB_RATIO = 1.0
ACCENT_GREEN = (0x4C, 0xC0, 0x2A)
ACCENT_RED = (0xF0, 0x4B, 0x32)
ACCENT_BLUE = (0x53, 0x81, 0xFD)
MIN_MATCH_SCORE = 0.85
FLAT_PATCH_NORM = 1.0
RESULT_POLLS = 25
RESULT_POLL_SECONDS = 0.1
READY_POLLS = 50
STABLE_FRAMES = 3
# press to release, picked at random for each drag
DRAG_SECONDS = (0.5, 1.5)
REFRESH_CLICK_SECONDS = 0.2
# still time after the press and before the release, inside the drag's total
DRAG_HOLD_SECONDS = 0.1
DRAG_FRAME_MS = 8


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
        scale = min(height / REFERENCE_SCREEN[1], width / 2560)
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
    return patches[pieceXs] @ patches.T


def _MatchPiece(rgb: np.ndarray) -> tuple[int, int, float]:
    """Match tile interiors without depending on the changing outline shape."""
    gray = _Gray(rgb)
    gradient = _Gradient(gray)
    scale = gray.shape[1] / 540
    size = max(8, round(48 * scale))
    step = max(1, round(4 * scale))
    separation = round(100 * scale)
    bestScore, pieceX, gapX = 0.0, 0, 0
    for y in range(round(10 * scale), gray.shape[0] - size, step):
        # Flat patches correlate ambiguously; require some internal edges.
        pieceXs = [x for x in range(round(20 * scale), round(65 * scale), step)
                   if gradient[y:y + size, x:x + size].mean() >= 5]
        if not pieceXs:
            continue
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
    previous = None
    stableFrames = 0
    for _ in range(READY_POLLS):
        wait(RESULT_POLL_SECONDS)
        if _AccentState(grab(*geometry.accentStrip)) != "idle":
            previous, stableFrames = None, 0
            continue
        art = grab(*geometry.puzzleRect)
        sample = art[::4, ::4, :3]
        if (previous is not None) and np.array_equal(sample, previous):
            stableFrames += 1
        else:
            stableFrames = 1
        if stableFrames >= STABLE_FRAMES:
            return art
        previous = sample.copy()
    return None


def SolveSlidePuzzle(
    grab: Grab,
    drag: DragTo,
    *,
    attempts: int = 3,
    rng: np.random.Generator | None = None,
    geometry: SlidePuzzleGeometry = DEFAULT_GEOMETRY,
    wait: Callable[[float], None] = time.sleep,
) -> SlidePuzzleResult:
    """Locate the notch, drag the thumb onto it, verify via the accent strip."""
    rng = rng or np.random.default_rng()
    result = SlidePuzzleResult(0, 0, 0, geometry.thumbTravel[0], geometry.thumbTravel[0], 0.0, "unknown")

    for attempt in range(attempts):
        art = _WaitForArtwork(grab, wait, geometry)
        if art is None:
            return result
        result = MeasureSlidePuzzle(art)
        if (result.score < MIN_MATCH_SCORE) or (result.deltaImage <= 0):
            return result

        thumbTo = geometry.thumbTravel[0] + result.deltaImage / PICTURE_TO_THUMB_RATIO
        thumbTo = int(max(geometry.thumbTravel[0], min(geometry.thumbTravel[1], round(thumbTo))))
        result.thumbFrom = geometry.thumbTravel[0]
        result.thumbTo = thumbTo

        _HumanDrag(drag, geometry.trackY, geometry.thumbTravel[0], thumbTo, rng)

        # Give the dialog a moment to resolve, then read the accent strip.
        for _ in range(RESULT_POLLS):
            wait(RESULT_POLL_SECONDS)
            result.state = _AccentState(grab(*geometry.accentStrip))
            if result.state == "passed":
                return result
            if result.state == "failed":
                break

        if attempt + 1 < attempts:
            wait(1.0)
            # Request a fresh puzzle.
            drag(*geometry.refreshIcon, *geometry.refreshIcon, REFRESH_CLICK_SECONDS)
            wait(1.0)

    return result


def _HumanDrag(drag: DragTo, trackY: int, x0: int, x1: int, rng: np.random.Generator) -> None:
    """Perform one continuous drag so the input backend keeps the button held."""
    if x0 == x1:
        return
    jitteredY = trackY + int(rng.normal(0, 1.5))
    drag(x0, jitteredY, x1, jitteredY, float(rng.uniform(*DRAG_SECONDS)))


def _EaseInOut(progress: float) -> float:
    return (1 - math.cos(math.pi * min(1.0, max(0.0, progress)))) / 2


def _DragMouse(x0: int, y0: int, x1: int, y1: int, seconds: float) -> None:
    from yorha import MouseClick, MouseMove, Sleep

    MouseMove(x0, y0, 0)
    MouseClick("left", downOrUp="D")
    try:
        pressed = time.perf_counter()
        Sleep(round(DRAG_HOLD_SECONDS * 1000))
        glideStart = time.perf_counter()
        glideSeconds = (pressed + seconds - DRAG_HOLD_SECONDS) - glideStart
        # Placed by the clock, so a late Sleep does not stretch the drag
        while (elapsed := time.perf_counter() - glideStart) < glideSeconds:
            eased = _EaseInOut(elapsed / glideSeconds)
            MouseMove(round(x0 + ((x1 - x0) * eased)), round(y0 + ((y1 - y0) * eased)), 0)
            Sleep(DRAG_FRAME_MS)
        MouseMove(x1, y1, 0)
        Sleep(max(0, round((pressed + seconds - time.perf_counter()) * 1000)))
    finally:
        MouseClick("left", downOrUp="U")


def SolveCurrentSlidePuzzle(*, attempts: int = 3,
                            rng: np.random.Generator | None = None) -> SlidePuzzleResult:
    """Solve the puzzle using the active game window and native input helpers."""
    from automaton_commons.screen.capture.ScreenSnapshot import ScreenSnapshot
    from automaton_commons.screen.window.GameFocus import GameWindow, KeepGameInFront
    from yorha import Sleep, WinActive, WinGetClientPos

    window = GameWindow()
    if not window:
        raise OSError("Game window is unavailable")
    KeepGameInFront()
    _, _, width, height = WinGetClientPos(window)
    geometry = DEFAULT_GEOMETRY.ForScreen(width, height)

    def Capture(x: int, y: int, width: int, height: int) -> np.ndarray:
        return ScreenSnapshot.AreaPixels(x, y, width, height)[:, :, 2::-1]

    def Drag(x0: int, y0: int, x1: int, y1: int, seconds: float) -> None:
        KeepGameInFront()
        if not WinActive(window):
            raise OSError("Game must be active before dragging the puzzle")
        _DragMouse(x0, y0, x1, y1, seconds)

    return SolveSlidePuzzle(Capture, Drag, attempts=attempts, rng=rng, geometry=geometry,
                            wait=lambda seconds: Sleep(round(seconds * 1000)))
