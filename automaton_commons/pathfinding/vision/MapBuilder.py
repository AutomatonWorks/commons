from __future__ import annotations

import math

import numpy as np

from automaton_commons.pathfinding.vision import WallMap
from automaton_commons.pathfinding.vision.CameraRig import CameraRig
from automaton_commons.pathfinding.vision.DepthModel import DepthModel
from automaton_commons.pathfinding.vision.FloorScan import FarScan, FloorScanner, Surfaces
from automaton_commons.pathfinding.vision.WallMap import Pose

# A floor that comes out leaning more than this was seen with another pitch
LEAN_MOST = math.radians(4.5)


class MapBuilder:
    """Pictures in, map out. Slow (about 200 ms a picture): the walker runs it on its own thread."""

    def __init__(self, model: DepthModel, rig: CameraRig) -> None:
        self._model, self._scanner, self._rig = model, FloorScanner(rig), rig
        self._odds, self._guess = WallMap.Empty(), WallMap.Empty()
        self._far: list[FarScan | None] = []
        self._last: Pose | None = None

    def LookFar(self, picture: np.ndarray) -> None:
        """A look before the camera is tilted, kept until LayFar says from where it was taken."""
        self._far.append(self._scanner.Far(self._model.Depth(picture)))

    def LayFar(self, poses: list[Pose]) -> np.ndarray:
        for found, pose in zip(self._far, poses, strict=True):
            if found is not None:
                self._guess = WallMap.FuseFar(self._guess, found, pose)
        return self._Map()

    def Look(self, picture: np.ndarray, pose: Pose, walked: bool, settled: bool) -> tuple[np.ndarray, float]:
        """The map with a steep look from pose, and how far off its heading was (degrees). settled: the tilt ended."""
        surfaces = self._Surfaces(self._model.Depth(picture), settled)
        if surfaces is None:
            return self._Map(), 0.0
        scan = self._scanner.Scan(surfaces)
        fixed, swing = WallMap.Align(self._odds, scan, pose, self._last, walked)
        self._odds, self._last = WallMap.Fuse(self._odds, scan, fixed), fixed
        # Far looks are metres off at their far end: they do not count where a steep one has looked
        self._guess[WallMap.Viewed(fixed)] = 0
        return self._Map(), swing

    def _Surfaces(self, depth: np.ndarray, settled: bool) -> Surfaces | None:
        if settled:
            surfaces = self._scanner.Look(depth, self._rig.pitch)
            if (surfaces is not None) and (abs(math.atan(surfaces.plane.b)) < LEAN_MOST):
                return surfaces
        return self._scanner.Look(depth, self._scanner.Level(depth))

    def _Map(self) -> np.ndarray:
        return np.where(np.abs(self._odds) > 0.1, self._odds, self._guess)
