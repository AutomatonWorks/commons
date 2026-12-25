"""Floor and walls around the character in a depth picture. Geometry only: no colour or texture is read, so any
flooring will do, but the floor is taken as one flat plane (ramps and stairs are not understood)."""

from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np

from automaton_commons.pathfinding.vision.CameraRig import CameraRig
from automaton_commons.pathfinding.VisionPack import LazyLibrary

cv2 = LazyLibrary("cv2")

# How far a steep look is trusted, and its grid around the character: cell size and cells per side (m)
RANGE = 8.0
FINE = 0.1
SPAN = int(2 * (RANGE + 1) / FINE)
# Heights over the floor: floor up to, wall from, and what hangs over the character
FLOOR, WALL, TALL = 0.15, 0.25, 1.2
# The floor leans no more than this when the pitch is known, and when it is not
LEAN, LEAN_UNKNOWN = math.tan(math.radians(6)), math.tan(math.radians(25))
# The character's column, the circle a companion stays in, and nearer than this a small thing is hair or weapon
BODY, COMPANION, OWN = 0.75, 2.4, 1.15
FAR_REACH, FAR_NEAR = 15.0, 1.0
SAMPLES, TRIES = 2500, 300


class View(NamedTuple):
    """What a pixel's ray fixes, for one picture size and pitch."""

    rays: np.ndarray
    keep: np.ndarray
    region: np.ndarray
    high: float
    across: np.ndarray
    ahead: np.ndarray
    back: float


class Plane(NamedTuple):
    """The floor, y = a x + b z + c, and the share of the samples on it."""

    a: float
    b: float
    c: float
    support: float


class Surfaces(NamedTuple):
    """Per pixel: place around the character, and what is there."""

    x: np.ndarray
    z: np.ndarray
    floor: np.ndarray
    wall: np.ndarray
    # cones, signs, or the companion
    small: np.ndarray
    plane: Plane


class Scan(NamedTuple):
    """Grids of SPAN x SPAN cells, the character in the middle and the camera looking up the rows."""

    solid: np.ndarray
    free: np.ndarray
    small: np.ndarray


class FarScan(NamedTuple):
    """Wall and floor points (x, z) around the character, and the pitch they were seen with."""

    walls: tuple[np.ndarray, np.ndarray]
    floors: tuple[np.ndarray, np.ndarray]
    pitch: float


def _Reach() -> np.ndarray:
    axis = (np.arange(SPAN) + 0.5 - (SPAN / 2)) * FINE
    return np.hypot(axis[None], axis[:, None])


REACH = _Reach()
# A far pixel covers more ground: the count that makes a wall falls with distance
NEEDED = np.clip(5 - (REACH * 0.4), 2, 5)


class FloorScanner:
    def __init__(self, rig: CameraRig) -> None:
        self.rig = rig
        self._views: dict[tuple, View] = {}

    # ---- Steep looks

    def Look(self, depth: np.ndarray, pitch: float) -> Surfaces | None:
        return self._Surfaces(depth, pitch, LEAN, RANGE)

    def Level(self, depth: np.ndarray) -> float:
        """The pitch of a look taken while the camera is still tilting."""
        pitch = self.Pitch(depth) or self.rig.freshPitch
        return min(max(pitch, math.radians(30)), self.rig.freshPitch)

    @staticmethod
    def Scan(surfaces: Surfaces) -> Scan:
        x, z = surfaces.x.ravel(), surfaces.z.ravel()

        def Table(mask: np.ndarray) -> np.ndarray:
            spot = np.flatnonzero(mask)
            column = ((x[spot] / FINE) + (SPAN / 2)).astype(np.int32)
            row = ((SPAN / 2) - (z[spot] / FINE)).astype(np.int32)
            inside = (column >= 0) & (column < SPAN) & (row >= 0) & (row < SPAN)
            return np.bincount((row[inside] * SPAN) + column[inside], minlength=SPAN * SPAN).reshape(SPAN, SPAN)

        walls, floors, smalls = Table(surfaces.wall), Table(surfaces.floor), Table(surfaces.small)
        solid = (walls >= NEEDED) & (walls > floors)
        return Scan(solid, (floors > 0) & (~solid), (smalls >= NEEDED) & (smalls > floors) & (~solid))

    # ---- Looks with the camera as the game left it

    def Far(self, depth: np.ndarray) -> FarScan | None:
        """Floor and walls to FAR_REACH; None when no level floor is seen."""
        pitch = self.Pitch(depth)
        found = self._Surfaces(depth, pitch, LEAN_UNKNOWN, FAR_REACH) if pitch else None
        if found is None:
            return None
        far = np.hypot(found.x, found.z) > FAR_NEAR
        stretch = self.rig.farHeight / self.rig.Height(pitch)
        walls, floors = found.wall & far, found.floor & far
        return FarScan((found.x[walls] * stretch, found.z[walls] * stretch),
                       (found.x[floors] * stretch, found.z[floors] * stretch), pitch)

    def Pitch(self, depth: np.ndarray) -> float | None:
        """The pitch that makes the fitted floor level."""
        pitch = math.radians(18)
        for _ in range(4):
            view = self._View(*depth.shape, round(pitch, 4))
            plane = FitFloor(view, depth, LEAN_UNKNOWN)
            if (plane is None) or (plane.support < 0.3):
                return None
            lean = math.atan(plane.b)
            pitch += lean
            if not (math.radians(4) < pitch < math.radians(50)):
                return None
            if abs(lean) < math.radians(0.3):
                break
        return round(pitch, 4)

    # ---- Pixels to places

    def _View(self, height: int, width: int, pitch: float) -> View:
        key = (height, width, pitch)
        if key not in self._views:
            if len(self._views) >= 8:
                self._views.clear()
            self._views[key] = self._MakeView(height, width, pitch)
        return self._views[key]

    def _MakeView(self, height: int, width: int, pitch: float) -> View:
        focal = (height / 2) / math.tan(self.rig.fov / 2)
        u, v = np.meshgrid((np.arange(width) + 0.5 - (width / 2)) / focal,
                           (np.arange(height) + 0.5 - (height / 2)) / focal)
        # Right, up and forward per metre of depth, turned level
        rays = np.stack([u, -((v * math.cos(pitch)) + math.sin(pitch)), math.cos(pitch) - (v * math.sin(pitch))], -1)
        rays = rays.astype(np.float32)
        keep = np.ones((height, width), bool)
        (left, top), (right, bottom) = self.rig.hudTopLeft, self.rig.hudBottomRight
        keep[: int(height * top), : int(height * left)] = False
        keep[height - int(height * bottom):, width - int(height * right):] = False
        # The floor is sampled away from the character and from the far end
        region = keep.copy()
        region[:, int((width / 2) - (0.24 * height)): int((width / 2) + (0.24 * height))] = False
        region[: int(height * 0.35)] = False
        high = self.rig.Height(pitch)
        # Rays at or above the horizon never meet the floor
        ground = high / np.maximum(-rays[..., 1], 1e-3)
        return View(rays, keep, np.flatnonzero(region), high, ground * rays[..., 0], ground * rays[..., 2],
                    self.rig.Back(pitch))

    def _Surfaces(self, depth: np.ndarray, pitch: float, maxLean: float, reachLimit: float) -> Surfaces | None:
        view = self._View(*depth.shape, pitch)
        plane = FitFloor(view, depth, maxLean)
        if (plane is None) or (plane.support < 0.25):
            return None
        rays = view.rays
        # The model is only trusted as a ratio: how far along its ray to the floor a pixel stops. The ray is exact, so
        # the lean and scale of the model's floor do not move anything on the ground.
        part = depth * ((rays[..., 1] - (plane.a * rays[..., 0]) - (plane.b * rays[..., 2])) / plane.c)
        x, z, above = part * view.across, (part * view.ahead) - view.back, view.high * (1 - part)
        reach = cv2.magnitude(x, z)
        edge = cv2.morphologyEx(depth, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > (0.08 * depth)
        body, small = _Body(x, z, above, edge, reach)
        usable = view.keep & (~edge) & (reach < reachLimit) & (~body)
        slack = 0.02 * reach
        return Surfaces(x, z, usable & (np.abs(above) < (FLOOR + slack)),
                        usable & (above > (WALL + slack)) & (above < TALL),
                        small & view.keep & (above > WALL) & (above < TALL), plane)


def FitFloor(view: View, depth: np.ndarray, maxLean: float) -> Plane | None:
    """The lowest well supported plane that leans no more than maxLean."""
    # The same picture always gives the same floor
    rng = np.random.default_rng(1)
    picked = view.region[rng.integers(0, len(view.region), SAMPLES)]
    floor = (view.rays.reshape(-1, 3)[picked] * depth.ravel()[picked, None]).astype(np.float32)
    picks = floor[rng.integers(0, SAMPLES, (TRIES, 3))].astype(np.float64)
    matrix = np.stack([picks[..., 0], picks[..., 2], np.ones((TRIES, 3))], -1)
    sound = np.abs(np.linalg.det(matrix)) > 1e-3
    planes = np.linalg.solve(matrix[sound], picks[sound][..., 1:2])[..., 0]
    level = (np.abs(planes[:, 0]) < maxLean) & (np.abs(planes[:, 1]) < maxLean) & (planes[:, 2] < -0.4)
    planes = planes[level].astype(np.float32)
    if not len(planes):
        return None
    flat = np.stack([floor[:, 0], floor[:, 2], np.ones(SAMPLES, np.float32)])
    error = floor[:, 1] - (planes @ flat)
    band = 0.03 * np.abs(planes[:, 2:])
    # Points far under a plane cannot be: a roof or a crate top loses to the ground below it
    score = (np.abs(error) < band).sum(1) - (2 * (error < (-3 * band)).sum(1))
    best = int(score.argmax())
    near = np.abs(error[best]) < (1.3 * band[best])
    solution, *_ = np.linalg.lstsq(flat[:, near].T, floor[near, 1], rcond=None)
    return Plane(*(float(value) for value in solution), float(near.mean()))


def _Body(x: np.ndarray, z: np.ndarray, above: np.ndarray, edge: np.ndarray,
          reach: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Pixels of the character, and of small things on their own close by."""
    core = (above > 0.1) & (reach < np.where(above > 0.8, BODY + 0.35, BODY)) & (above < 2.6)
    loose = (reach < COMPANION) & (above > (WALL * 0.6)) & (~core) & (~edge)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(loose.astype(np.uint8), connectivity=4)
    mask, small = core.astype(np.uint8), np.zeros(core.shape, bool)
    for index in range(1, count):
        left, top, wide, tall, area = stats[index]
        if area < 12:
            continue
        box = np.s_[top: top + tall, left: left + wide]
        blob = labels[box] == index
        # A wall or a rock goes on past the circle around the character
        goesOn = (reach[box][blob] > (COMPANION - 0.2)).sum() >= 6
        if goesOn or any(np.ptp(np.percentile(side[box][blob], (5, 95))) >= 0.9 for side in (x, z)):
            continue
        mask[box] |= blob
        if np.median(reach[box][blob]) > OWN:
            small[box] |= blob
    return cv2.dilate(mask, np.ones((5, 5), np.uint8)) > 0, small
