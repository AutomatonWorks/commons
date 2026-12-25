"""Drawn scenes: the depth a camera would see of a flat floor and upright walls."""

import math
from dataclasses import replace

import numpy as np
import pytest

from automaton_commons.pathfinding.vision import WallMap
from automaton_commons.pathfinding.vision.CameraRig import CameraRig
from automaton_commons.pathfinding.vision.FloorScan import FINE, SPAN, FloorScanner

RIG = CameraRig(fov=math.radians(50), pitch=math.radians(42), freshPitch=math.radians(46), boom=3.2, pivot=1.08,
                farHeight=3.1, ovalSquash=1.4, ovalOffset=0.9, hudTopLeft=(0.6, 0.23), hudBottomRight=(0.5, 0.28))
HEIGHT, WIDTH = 252, 602


def _Scene(pitch: float, wallAhead: float, wallTall: float = 3.0) -> np.ndarray:
    """Depth of a floor with a wall across the way, wallAhead metres in front of the character."""
    focal = (HEIGHT / 2) / math.tan(RIG.fov / 2)
    v = (np.arange(HEIGHT) + 0.5 - (HEIGHT / 2)) / focal
    down = (v * math.cos(pitch)) + math.sin(pitch)
    forward = math.cos(pitch) - (v * math.sin(pitch))
    floor = np.where(down > 0.01, RIG.Height(pitch) / np.maximum(down, 0.01), 60.0)
    wall = np.where(forward > 0.01, (wallAhead + RIG.Back(pitch)) / np.maximum(forward, 0.01), 60.0)
    wallHeight = RIG.Height(pitch) - (wall * down)
    column = np.where((wallHeight > 0) & (wallHeight < wallTall), np.minimum(wall, floor), floor)
    return np.repeat(column[:, None], WIDTH, 1).astype(np.float32)


def _Ahead(scan, metres: float) -> np.ndarray:
    row = int((SPAN / 2) - (metres / FINE))
    return scan[row - 2: row + 3, (SPAN // 2) - 5: (SPAN // 2) + 5]


def test_AWallAcrossTheWayIsSeenWhereItStands():
    scanner = FloorScanner(RIG)
    scan = scanner.Scan(scanner.Look(_Scene(RIG.pitch, 3.0), RIG.pitch))
    assert _Ahead(scan.solid, 3.0).any()
    assert _Ahead(scan.free, 2.0).any()
    assert not _Ahead(scan.solid, 2.0).any()


@pytest.mark.parametrize("degrees", [12, 20, 30])
def test_ThePitchIsReadFromTheFloor(degrees):
    depth = _Scene(math.radians(degrees), 40.0)
    assert math.degrees(FloorScanner(RIG).Pitch(depth)) == pytest.approx(degrees, abs=1.0)


def test_AFarLookShowsAWallBeyondTheSteepOne():
    pitch = math.radians(15)
    far = FloorScanner(replace(RIG, farHeight=RIG.Height(pitch))).Far(_Scene(pitch, 11.0))
    odds = WallMap.FuseFar(WallMap.Empty(), far, (0.0, -20.0, 0.0))
    walls = [WallMap.Place(cell)[1] for cell in np.argwhere(odds > WallMap.SOLID)]
    assert np.median(walls) == pytest.approx(-9.0, abs=0.8)


def test_TheMapFollowsTheHeading():
    scanner = FloorScanner(RIG)
    scan = scanner.Scan(scanner.Look(_Scene(RIG.pitch, 3.0), RIG.pitch))
    odds = WallMap.Fuse(WallMap.Empty(), scan, (0.0, -10.0, 90.0))
    # Facing east, the wall stands 3 m to the east
    assert max(odds[WallMap.Cell(x, -10.0)] for x in np.arange(2.8, 3.4, 0.2)) > WallMap.SOLID
    assert odds[WallMap.Cell(0.0, -7.0)] <= WallMap.SOLID


def test_AlignFindsAHeadingThatWasOff():
    scanner = FloorScanner(RIG)
    scan = scanner.Scan(scanner.Look(_Scene(RIG.pitch, 3.0), RIG.pitch))
    odds = WallMap.Fuse(WallMap.Empty(), scan, (0.0, -10.0, 0.0))
    _, swing = WallMap.Align(odds, scan, (0.0, -10.0, 0.0), None, True)
    assert abs(swing) < 1
    wrong = 6.0
    turned = (-10.0 * math.sin(math.radians(wrong)), -10.0 * math.cos(math.radians(wrong)), wrong)
    fixed, _ = WallMap.Align(odds, scan, turned, None, True)
    assert fixed[2] == pytest.approx(0, abs=1.5)


def test_ASteepLookCoversWhatIsAheadOnly():
    seen = WallMap.Viewed((0.0, -10.0, 0.0))
    assert seen[WallMap.Cell(0.0, -6.0)]
    assert not seen[WallMap.Cell(0.0, -13.0)]
    assert not seen[WallMap.Cell(0.0, -2.0)]
