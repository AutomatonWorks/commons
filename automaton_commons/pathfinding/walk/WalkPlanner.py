"""Where to go and how to steer there: a map and a place in, a camera turn and keys out. Seconds, metres, radians."""

from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np

from automaton_commons.pathfinding.vision import WallMap
from automaton_commons.pathfinding.vision.WallMap import CELL, OPEN, SIZE, SOLID, Cell, Place
from automaton_commons.pathfinding.VisionPack import LazyLibrary
from automaton_commons.pathfinding.walk import CostField
from automaton_commons.pathfinding.walk.PlaceEstimator import WAYS
from automaton_commons.pathfinding.walk.WalkPose import WalkPose

cv2 = LazyLibrary("cv2")

GOAL = (SIZE // 2, SIZE // 2)
# Prices of a cell: seen floor is 1
UNSEEN, WALL_PRICE, BLOCKED = 2.0, 150, 100
# Closer to a wall than CLEAR the price rises
CLEAR = 1.4
# Extra price of ground already walked, per second spent there
TREAD_MOST = 4
# A bump adds this to the cells ahead over this half width; it halves when they are seen as floor again
BUMP, BUMP_MOST, BUMP_WIDE, BUMP_SEEN = 25.0, 120, 0.5, 0.5
# A new way must cost less than this share of the old one
KEEP = 0.8
# How far ahead on the path to aim
AIM = 2.5
# A turn above BIG (degrees) must be wanted for PATIENCE before the camera makes it, one below SMALL is not made
BIG, SMALL, PATIENCE, TURN_REST = 50.0, 5.0, 0.3, 0.30
# A picture this long after a turn is sharp
SETTLE = 0.16
# After a bump go along the wall; after a second one within CALM step back and look again
SLIDE, CALM, BACK = 0.35, 1.0, 0.2


class Action(NamedTuple):
    # real degrees, 0 is none
    turn: float
    # WAYS keys to hold, "" is none
    keys: str
    note: str


def _Between(angle: float, other: float) -> float:
    return math.remainder(angle - other, 2 * math.pi)


class WalkPlanner:
    def __init__(self, pose: WalkPose) -> None:
        self._pose = pose
        self.odds = WallMap.Empty()
        self.maps, self._planned, self._path = 0, -1, []
        self._cost = self._dist = WallMap.Empty()
        self._bumps, self._walked = WallMap.Empty(), WallMap.Empty()
        self._last, self._fast = 0.0, 7.0
        self._walkedSince: float | None = None
        self._slideUntil = self._slideWay = self._backUntil = self._slow = 0.0
        self._hitAt, self._waitMaps = -9.0, 0
        self._wanted: tuple[float, float] | None = None
        self._pushed: float | None = None
        self._busy = self._viewed = False
        self._recent: list[tuple[float, float, float]] = []

    # ---- Map

    def SetMap(self, odds: np.ndarray) -> None:
        seenAgain = (odds < OPEN) & ((odds < (self.odds - 0.05)) | (odds < -2.95))
        self._bumps[seenAgain] *= BUMP_SEEN
        self.odds = odds
        self.maps += 1
        self._busy = False

    def Taken(self) -> None:
        """A picture went to the map."""
        self._busy = self._viewed = True

    def Settled(self, now: float) -> bool:
        """A picture taken now is worth mapping: the camera is not turning."""
        return (now - self._pose.turnedAt) > SETTLE

    # ---- Path

    def _Price(self) -> np.ndarray:
        wall = self.odds > SOLID
        clearance = cv2.distanceTransform((~wall).astype(np.uint8), cv2.DIST_L2, 3) * CELL
        cost = np.where(self.odds < OPEN, 1.0, UNSEEN) + (np.clip(CLEAR - clearance, 0, None) * 2.5)
        cost[clearance <= 0.41] += 8
        cost[clearance <= 0.21] += 25
        cost[wall] = WALL_PRICE
        return cost + self._bumps + np.minimum(self._walked, TREAD_MOST)

    def _Plan(self, x: float, z: float) -> None:
        start = Cell(x, z)
        top, bottom = max(min(start[0], GOAL[0]) - 40, 0), min(max(start[0], GOAL[0]) + 50, SIZE)
        left, right = max(min(start[1], GOAL[1]) - 80, 0), min(max(start[1], GOAL[1]) + 80, SIZE)
        self._cost = self._Price()
        self._cost[start[0] - 1: start[0] + 2, start[1] - 1: start[1] + 2] = 1
        cost = self._cost[top:bottom, left:right]
        dist = CostField.Solve(cost, (GOAL[0] - top, GOAL[1] - left))
        self._dist = np.full((SIZE, SIZE), CostField.FAR)
        self._dist[top:bottom, left:right] = dist
        self._planned = self.maps
        if not (self._path and self._OldHolds(start)):
            path = CostField.Descend(dist, cost, (start[0] - top, start[1] - left))
            self._path = [(row + top, column + left) for row, column in path]

    def _OldHolds(self, start: tuple[int, int]) -> bool:
        """True when the way already chosen is still open and not clearly worse than the best one."""
        cells = np.array(self._path)
        nearest = int(np.argmin(((cells - start) ** 2).sum(1)))
        apart = float(np.hypot(*(cells[nearest] - start)))
        rest = cells[nearest:]
        prices = self._cost[rest[:, 0], rest[:, 1]]
        if (apart > 6) or (len(rest) < 2) or (prices[1:] >= BLOCKED).any():
            return False
        lengths = np.hypot(*np.diff(rest, axis=0).T)
        total = float((lengths * (prices[1:] + prices[:-1]) / 2).sum()) + apart
        if self._dist[start] < (KEEP * total):
            return False
        self._path = self._path[nearest:]
        return True

    def _Aim(self, x: float, z: float) -> tuple[float, float]:
        """Heading of the farthest path point in a free line, and how far the path is seen floor."""
        here = np.array(Cell(x, z))
        nearest = int(np.argmin(((np.array(self._path) - here) ** 2).sum(1)))
        self._path = self._path[nearest:]
        cells = np.array(self._path)
        target, known, seen = cells[min(3, len(cells) - 1)], 0.0, True
        for index in range(1, min(len(cells), 40)):
            apart = float(np.hypot(*(cells[index] - here))) * CELL
            if seen and (self.odds[tuple(cells[index])] < OPEN):
                known = apart
            elif apart > 0.5:
                seen = False
            if apart > AIM:
                if not seen:
                    break
            elif (index >= 3) and self._LineIsFree(here, cells[: index + 1]):
                target = cells[index]
        tx, tz = Place(target)
        return math.atan2(tx - x, tz - z), known

    def _LineIsFree(self, here: np.ndarray, cells: np.ndarray) -> bool:
        """The straight line to the last cell costs no more than the path to it."""
        line = np.linspace(here, cells[-1], 1 + (2 * (len(cells) - 1))).round().astype(int)[1:]
        return self._cost[line[:, 0], line[:, 1]].max() <= (self._cost[cells[:, 0], cells[:, 1]].max() + 1)

    # ---- Bumps

    def _Bumped(self, now: float) -> bool:
        pose = self._pose
        if (not self._walkedSince) or ((now - self._walkedSince) <= 0.45) or (now <= self._slideUntil):
            self._slow, self._recent = 0.0, []
            return False
        self._slow = (self._slow + (now - self._last)) if (pose.speed < (0.35 * self._fast)) else 0.0
        self._recent = [entry for entry in self._recent if (now - entry[0]) < 0.7] + [(now, pose.x, pose.z)]
        since, x, z = self._recent[0]
        lasted = now - since
        held = (lasted > 0.45) and (math.hypot(pose.x - x, pose.z - z) < (0.25 * self._fast * lasted))
        return held or pose.blocked or (self._slow > 0.12)

    def _Hit(self, now: float) -> None:
        """Marks the wall nobody saw and picks the way along it that leads on."""
        x, z, way = self._pose.x, self._pose.z, self._pose.Way()
        marked = {Cell(x + (ahead * math.sin(way)) + (side * math.cos(way)),
                       z + (ahead * math.cos(way)) - (side * math.sin(way)))
                  for ahead in (0.5, 0.7) for side in np.arange(-BUMP_WIDE, BUMP_WIDE + 0.01, 0.1)}
        for cell in marked:
            self._bumps[cell] = min(self._bumps[cell] + BUMP, BUMP_MOST)
        self._path = []
        self._Plan(x, z)

        def Price(to: float) -> float:
            steps = [Cell(x + (far * math.sin(to)), z + (far * math.cos(to))) for far in (0.4, 0.8, 1.2)]
            return sum(self._cost[cell] for cell in steps) + self._dist[steps[-1]]

        self._slideWay = min((way + math.radians(side) for side in (-135, -90, -60, 60, 90, 135)), key=Price)
        self._slideUntil, self._slow, self._recent = now + SLIDE, 0.0, []
        self._wanted = self._pushed = None
        if (now - self._hitAt) < CALM:
            # Stands until a map from a picture taken from now on is in
            self._waitMaps = self.maps + (2 if self._busy else 1)
            self._walkedSince, self._slideUntil, self._backUntil = None, 0.0, now + BACK
        self._hitAt = now

    # ---- Steering

    def Step(self, now: float) -> Action:
        # Where the body will be when the input lands
        x, z = self._pose.Ahead(now, 0.10)
        row, column = Cell(x, z)
        self._walked[max(row - 3, 0): row + 4, max(column - 3, 0): column + 4] += now - self._last
        self._fast = self._pose.runSpeed or self._fast
        action = self._Decide(now, x, z)
        self._last = now
        return action

    def _Decide(self, now: float, x: float, z: float) -> Action:
        if self._Bumped(now):
            self._Hit(now)
        if now < self._backUntil:
            return Action(0, "s", "step back")
        if now < self._slideUntil:
            return self._Steer(now, self._slideWay, "along the wall")
        if (self._planned != self.maps) or (not self._path):
            self._Plan(x, z)
        way, known = self._Aim(x, z)
        if self.maps < self._waitMaps:
            self._walkedSince = None
            turn = math.degrees(_Between(way, self._pose.Goal()))
            wanted = (abs(turn) > 25) and (not self._viewed) and ((now - self._pose.turnedAt) > TURN_REST)
            return Action(turn if wanted else 0, "", "wait for a map")
        return self._Steer(now, way, f"known {known:.1f}")

    def _Steer(self, now: float, way: float, note: str) -> Action:
        """Turns the camera to the way and walks at once; the key that fits best covers the time the camera needs."""
        goal = self._pose.Goal()
        turn = math.degrees(_Between(way, goal))
        since = now - self._pose.turnedAt
        # The map starves when the camera never rests: an idle map gets its picture before the next small turn
        hungry = (not self._busy) and (not self._viewed) and (since < 0.6) and (abs(turn) < 60)
        if (abs(turn) < SMALL) or (since < TURN_REST) or hungry or self._Hasty(now, way, turn):
            turn = 0.0
        self._viewed = self._viewed and (not turn)
        off = math.degrees(_Between(way, goal + math.radians(turn)))
        keys = "w" if (abs(off) < 30) else min(WAYS, key=lambda one: abs(math.remainder(off - WAYS[one], 360)))
        # After a reversal the body needs a moment to follow: no bump is looked for until then
        push = goal + math.radians(turn + WAYS[keys])
        if (self._pushed is not None) and (abs(_Between(push, self._pushed)) > math.radians(70)):
            self._walkedSince = None
        self._pushed = push
        self._walkedSince = self._walkedSince or now
        return Action(turn, keys, note)

    def _Hasty(self, now: float, way: float, turn: float) -> bool:
        """A way that flips to and fro does not swing the camera."""
        if abs(turn) < BIG:
            self._wanted = None
            return False
        if (self._wanted is None) or (abs(_Between(way, self._wanted[1])) > math.radians(40)):
            self._wanted = (now, way)
        return (now - self._wanted[0]) < PATIENCE
