"""The map of a walk: a grid with the target in the middle and north the way the walk set out. Each cell holds how sure
it is a wall (over SOLID) or floor (under OPEN); 0 was never seen. A pose is (x, z, heading in degrees), in metres."""

from __future__ import annotations

import math

import numpy as np

from automaton_commons.pathfinding.vision.FloorScan import FINE, RANGE, REACH, SPAN, FarScan, Scan
from automaton_commons.pathfinding.VisionPack import LazyLibrary

cv2 = LazyLibrary("cv2")

CELL, SIZE = 0.2, 320
SOLID, OPEN = 0.4, -0.15
LOWEST, HIGHEST = -3, 4
# A small thing close by may be the companion, so it weighs less than a wall
SMALL_WEIGHT = 0.7
# Reach (m) and half angle that a steep look covers
VIEWED_REACH, VIEWED_ANGLE = 6.5, math.radians(45)
# Align: how far the heading may be off after a walk (degrees), longest walk between two looks (m), least gain
SWING, STRIDE, GAIN = 8, 4.0, 0.05

type Pose = tuple[float, float, float]


def Empty() -> np.ndarray:
    return np.zeros((SIZE, SIZE))


def Cell(x: float, z: float) -> tuple[int, int]:
    return (min(max(int((SIZE / 2) - (z / CELL)), 0), SIZE - 1), min(max(int((x / CELL) + (SIZE / 2)), 0), SIZE - 1))


def Place(cell) -> tuple[float, float]:
    return (cell[1] + 0.5 - (SIZE / 2)) * CELL, ((SIZE / 2) - cell[0] - 0.5) * CELL


def _OnMap(x: np.ndarray, z: np.ndarray, pose: Pose) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Rows, columns and which are inside, of points around a character standing at pose."""
    yaw = math.radians(pose[2])
    east = pose[0] + (x * math.cos(yaw)) + (z * math.sin(yaw))
    north = pose[1] - (x * math.sin(yaw)) + (z * math.cos(yaw))
    row, column = ((SIZE / 2) - (north / CELL)).astype(int), ((east / CELL) + (SIZE / 2)).astype(int)
    return row, column, (row >= 0) & (row < SIZE) & (column >= 0) & (column < SIZE)


def _Points(row: np.ndarray, column: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Metres around the character of cells of a Scan."""
    return (column + 0.5 - (SPAN / 2)) * FINE, ((SPAN / 2) - row - 0.5) * FINE


def _Spread(mask: np.ndarray, pose: Pose) -> np.ndarray:
    """A Scan grid on the map: how much each cell counts, near ones more."""
    grid = Empty()
    row, column = np.nonzero(mask)
    far, across, inside = _OnMap(*_Points(row, column), pose)
    weight = np.clip(1.2 - (REACH[row, column][inside] / RANGE), 0.3, 1)
    np.maximum.at(grid, (far[inside], across[inside]), weight)
    return grid


def Fuse(odds: np.ndarray, scan: Scan, pose: Pose) -> np.ndarray:
    """The map with one more steep look."""
    hits, clears, small = _Spread(scan.solid, pose), _Spread(scan.free, pose), _Spread(scan.small, pose)
    seen = np.clip(odds + np.where(hits > 0, 1.3 * hits, -0.6 * clears), LOWEST, HIGHEST)
    return np.clip(seen + (SMALL_WEIGHT * (small > 0)), LOWEST, HIGHEST)


def _Count(points: tuple[np.ndarray, np.ndarray], pose: Pose) -> np.ndarray:
    row, column, inside = _OnMap(*points, pose)
    return np.bincount((row[inside] * SIZE) + column[inside], minlength=SIZE ** 2).reshape(SIZE, SIZE)


def FuseFar(odds: np.ndarray, far: FarScan, pose: Pose) -> np.ndarray:
    """The map with one more far look, weaker than a steep one."""
    walls, floors = _Count(far.walls, pose), _Count(far.floors, pose)
    solid = (walls >= 3) & (walls > floors)
    # At a flat angle the floor pixels leave gaps between rows
    free = ((floors > 0) & (~solid)).astype(np.uint8)
    free = cv2.morphologyEx(free, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)).astype(bool) & (~solid)
    return np.clip(odds + (0.9 * solid) - (0.4 * free), LOWEST, HIGHEST)


def Viewed(pose: Pose) -> np.ndarray:
    """The cells a steep look from pose covers."""
    rows, columns = np.mgrid[0:SIZE, 0:SIZE]
    x = ((columns + 0.5 - (SIZE / 2)) * CELL) - pose[0]
    z = (((SIZE / 2) - rows - 0.5) * CELL) - pose[1]
    reach, yaw = np.hypot(x, z), math.radians(pose[2])
    ahead = ((x * math.sin(yaw)) + (z * math.cos(yaw))) > (math.cos(VIEWED_ANGLE) * reach)
    return (reach < VIEWED_REACH) & ahead


def _Turned(pose: Pose, swing: float, twist: float) -> Pose:
    """The pose carried around the target by swing, with the camera turned by twist on top (degrees)."""
    c, s = math.cos(math.radians(swing)), math.sin(math.radians(swing))
    return (c * pose[0]) + (s * pose[1]), (c * pose[1]) - (s * pose[0]), pose[2] + swing + twist


def _Picks(mask: np.ndarray, limit: int) -> tuple[np.ndarray, np.ndarray]:
    row, column = np.nonzero(mask & (REACH < 7))
    keep = np.linspace(0, len(row) - 1, min(limit, len(row))).astype(int) if len(row) else np.zeros(0, int)
    return _Points(row[keep], column[keep])


def Align(odds: np.ndarray, scan: Scan, pose: Pose, last: Pose | None, walked: bool) -> tuple[Pose, float]:
    """The pose corrected by the walls already on the map, and how far it swung around the target (degrees).

    Distance and bearing of the target are measured, so an error of the heading carries the whole pose around it: one
    angle to look for, plus a small one for the error of the bearing. last is the corrected pose of the look before;
    walked is False when the character only turned since then, so it cannot have swung.
    """
    window, loose = (20, SWING) if walked else (4, 3)
    walls, floors = _Picks(scan.solid, 500), _Picks(scan.free, 700)
    if (len(walls[0]) < 40) or ((odds > SOLID).sum() < 40):
        return pose, 0.0
    blurred = cv2.GaussianBlur(np.clip(odds, -1, 2).astype(np.float32), (0, 0), 1.0)

    def Fit(swing: float, twist: float) -> float:
        x0, z0, heading = _Turned(pose, swing, twist)
        c, s, total = math.cos(math.radians(heading)), math.sin(math.radians(heading)), 0.0
        for (x, z), weight in ((walls, 1.0), (floors, -0.5)):
            if not len(x):
                continue
            column = np.clip((((x0 + (c * x) + (s * z)) / CELL) + (SIZE / 2)).astype(int), 0, SIZE - 1)
            row = np.clip(((SIZE / 2) - ((z0 - (s * x) + (c * z)) / CELL)).astype(int), 0, SIZE - 1)
            total += weight * float(blurred[row, column].mean())
        jump = max(0.0, math.hypot(x0 - last[0], z0 - last[1]) - STRIDE) if last else 0.0
        return total - ((swing / loose) ** 2) - ((twist / 12) ** 2) - (jump ** 2)

    def Best(swings, twists) -> tuple[float, float, float]:
        return max((Fit(swing, twist), swing, twist) for swing in swings for twist in twists)

    _, swing, twist = Best(range(-window, window + 1, 2), (-6, -3, 0, 3, 6))
    fit, swing, twist = Best(np.arange(swing - 1.5, swing + 1.6, 0.5), np.arange(twist - 2, twist + 2.1, 1))
    if fit < (Fit(0, 0) + GAIN):
        return pose, 0.0
    return _Turned(pose, swing, twist), float(swing)
