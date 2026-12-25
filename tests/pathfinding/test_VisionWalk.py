"""A character in a drawn arena, steered by the real estimator and planner; no screen and no real time."""

import math

import numpy as np
import pytest

from automaton_commons.pathfinding.vision import WallMap
from automaton_commons.pathfinding.vision.WallMap import Cell
from automaton_commons.pathfinding.walk import CostField
from automaton_commons.pathfinding.walk.PlaceEstimator import WAYS, PlaceEstimator
from automaton_commons.pathfinding.walk.WalkPlanner import WalkPlanner
from automaton_commons.pathfinding.walk.WalkPose import WalkPose

STEP = 0.1
SIGHT = 6.0


class Arena:
    """The target at 0,0 and the character 20 m south of it; walls are (x1, z1, x2, z2)."""

    def __init__(self, walls, speed: float) -> None:
        self.solid = np.zeros((WallMap.SIZE, WallMap.SIZE), bool)
        for x1, z1, x2, z2 in walls:
            top, left = Cell(x1, z2)
            bottom, right = Cell(x2, z1)
            self.solid[top: bottom + 1, left: right + 1] = True
        self.x, self.z, self.yaw, self.speed = 0.0, -20.0, 0.0, speed

    def Move(self, turn: float, keys: str) -> None:
        self.yaw += math.radians(turn)
        if not keys:
            return
        way, far = self.yaw + math.radians(WAYS[keys]), self.speed * STEP
        x, z = self.x + (far * math.sin(way)), self.z + (far * math.cos(way))
        for to in ((x, z), (x, self.z), (self.x, z)):
            if not self.solid[Cell(*to)]:
                self.x, self.z = to
                return

    def Read(self) -> tuple[float, float]:
        return math.hypot(self.x, self.z), math.remainder(math.atan2(-self.x, -self.z) - self.yaw, 2 * math.pi)

    def Seen(self, odds: np.ndarray) -> np.ndarray:
        rows, columns = np.mgrid[0:WallMap.SIZE, 0:WallMap.SIZE]
        row, column = Cell(self.x, self.z)
        near = np.hypot(rows - row, columns - column) < (SIGHT / WallMap.CELL)
        return np.where(near, np.where(self.solid, 3.0, -3.0), odds)


def _Walk(arena: Arena, seconds: float = 25.0) -> float | None:
    """Seconds until the character is at the target, or None."""
    track, pose = PlaceEstimator(), WalkPose()
    planner = WalkPlanner(pose)
    pose.Feed(0.0, track.Start(0.0, *arena.Read()))
    planner.SetMap(arena.Seen(WallMap.Empty()))
    for index in range(1, int(seconds / STEP)):
        t = index * STEP
        pose.Feed(t, track.See(t, *arena.Read()))
        if (index % 3) == 0:
            planner.Taken()
            planner.SetMap(arena.Seen(planner.odds))
        action = planner.Step(t)
        pose.Sent(t, action.turn, action.keys)
        if action.turn:
            track.Turn(t, action.turn)
        track.Keys(t, action.keys)
        arena.Move(action.turn, action.keys)
        if arena.Read()[0] < 1.5:
            return t
    return None


def test_AnOpenFieldIsWalkedStraight():
    assert _Walk(Arena([], 6.0)) < 5.0


@pytest.mark.parametrize("speed", [4.5, 6.0, 7.5])
def test_AWallWithAGapIsPassedAtAnySpeed(speed):
    fence = [(-12.0, -14.0, 3.0, -13.4), (6.0, -14.0, 12.0, -13.4)]
    assert _Walk(Arena(fence, speed)) is not None


def test_TwoWallsWithGapsOnOppositeSides():
    fences = [(-12.0, -14.0, 3.0, -13.4), (-3.0, -7.0, 12.0, -6.4)]
    assert _Walk(Arena(fences, 6.0)) is not None


def test_TheCostFieldGoesAroundAWall():
    cost = np.ones((40, 40))
    cost[20, 5:35] = 150
    dist = CostField.Solve(cost, (5, 20))
    path = CostField.Descend(dist, cost, (35, 20))
    assert path[-1] == (5, 20)
    assert all(cost[cell] == 1 for cell in path)


def test_ATurnTheGameIgnoredIsNoticed():
    track = PlaceEstimator()
    track.Start(0.0, 20.0, 0.0)
    track.Turn(0.1, 60.0)
    states = [track.See(t, 20.0, 0.0) for t in (0.2, 0.4, 0.6)]
    assert states[-1].inputDead
    assert abs(math.degrees(states[-1].yaw)) < 10


def test_AMisreadDistanceDoesNotMoveTheCharacter():
    track = PlaceEstimator()
    track.Start(0.0, 20.0, 0.0)
    state = track.See(0.1, 28.0, 0.0)
    assert state.z == pytest.approx(-20.0, abs=0.3)
