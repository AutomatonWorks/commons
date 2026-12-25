from __future__ import annotations

import math

from automaton_commons.pathfinding.walk.PlaceEstimator import TURN_DELAY, TURN_RAMP, WAYS, State


class WalkPose:
    """The estimator's last state carried forward over the input sent since that picture."""

    def __init__(self) -> None:
        self.x = self.z = self.yaw = self.speed = 0.0
        self.runSpeed, self.blocked = 6.0, False
        self.time, self.turnedAt, self.keys = 0.0, -9.0, ""
        self._turns: list[tuple[float, float]] = []

    def Feed(self, t: float, state: State) -> None:
        """state as it was at t, when the picture was taken."""
        self.x, self.z, self.yaw, self.speed = state.x, state.z, state.yaw, state.speed
        self.runSpeed, self.blocked, self.time = state.runSpeed, state.blocked, t
        self._turns = [turn for turn in self._turns if (t - turn[0]) < 0.4]

    def Sent(self, now: float, turn: float, keys: str) -> None:
        if turn:
            self._turns.append((now, turn))
            self.turnedAt = now
        self.keys = keys

    def Goal(self) -> float:
        """Heading of the camera once every turn sent has ended."""
        left = 0.0
        for at, size in self._turns:
            age = self.time - at - TURN_DELAY
            left += math.radians(size) * (1.0 if (age <= 0) else math.exp(-age / TURN_RAMP))
        return self.yaw + left

    def Way(self) -> float:
        """Heading of the body."""
        return self.Goal() + math.radians(WAYS.get(self.keys, 0))

    def Ahead(self, now: float, seconds: float) -> tuple[float, float]:
        """Place that long after now if nothing changes."""
        far = self.speed * min(max(now - self.time, 0) + seconds, 0.4)
        return self.x + (far * math.sin(self.Way())), self.z + (far * math.cos(self.Way()))

    def Degrees(self) -> tuple[float, float, float]:
        """(x, z, heading in degrees), as the map takes it."""
        return self.x, self.z, math.degrees(self.yaw)
