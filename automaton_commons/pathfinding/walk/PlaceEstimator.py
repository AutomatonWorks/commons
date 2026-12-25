"""Where the character is and which way the camera looks, from the target's distance and bearing and the input sent.

The target is the origin and the way to it at the start is +z. Metres, seconds and radians, right positive. Three
Kalman filters run side by side, one per thing that can happen to a pressed key (FREE, WALL, SLIDE), and share weight.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

# Way of the body for each set of keys, in degrees from the camera's
WAYS = {"w": 0, "wd": 45, "d": 90, "sd": 135, "s": 180, "sa": -135, "a": -90, "wa": -45}

# Running as asked, stopped by something, or pushed along it in an unknown direction
FREE, WALL, SLIDE = 0, 1, 2
REST = (0.93, 0.05, 0.02)

SPEED, SPEED_SIGMA, FASTEST = 6.0, 1.2, 10.0
START_DELAY, START_RAMP, STOP_DELAY, STOP_RAMP = 0.05, 0.10, 0.20, 0.05
TURN_DELAY, TURN_RAMP, TURN_NOISE = 0.02, 0.035, 0.25
LABEL_LAG, LABEL_STEP, LABEL_SIGMA = 0.01, 0.31, 0.13
BEARING_SIGMA = math.radians(0.7)
# Per mode: drift of the place and of the heading in a second of walking
PLACE_NOISE = (0.7, 0.3, 3.0)
YAW_NOISE = (math.radians(2.0), math.radians(2.0), math.radians(3.5))
WALL_RATE, SLIDE_RATE, FREE_RATE, CHANGE_RATE = 0.35, 0.15, 1.0, 0.4


@dataclass
class State:
    x: float
    z: float
    yaw: float
    speed: float
    runSpeed: float
    blocked: bool
    # a turn did nothing on screen: the game is not taking input
    inputDead: bool


@dataclass
class _Turn:
    at: float
    size: float
    bearing: float | None
    label: float
    judged: bool
    done: float = 0.0


def _Ramp(age: float, ramp: float) -> float:
    return 0.0 if (age <= 0) else (1 - math.exp(-age / ramp))


class _Mode:
    """One Kalman filter over x, z, yaw and running speed."""

    def __init__(self, mean, cov, weight: float) -> None:
        self.mean, self.cov, self.weight = np.array(mean, float), np.array(cov, float), weight

    def Update(self, innovation: float, row: np.ndarray, variance: float) -> float:
        """Takes one measurement in and returns how likely it was."""
        spread = float(row @ self.cov @ row) + variance
        gain = (self.cov @ row) / spread
        self.mean = self.mean + (gain * innovation)
        self.cov = self.cov - np.outer(gain, row @ self.cov)
        self.cov = (self.cov + self.cov.T) / 2
        return math.exp(-0.5 * min((innovation * innovation) / spread, 40)) / math.sqrt(spread)


class PlaceEstimator:
    def __init__(self) -> None:
        self._modes: list[_Mode] = []
        self._now = 0.0
        self._turns: list[_Turn] = []
        self._keys: list[tuple[float, bool]] = []
        self._pushes: list[tuple[float, float]] = []
        self._push, self._drive, self._held = 0.0, 0.0, False
        self._label, self._labelTrend, self._labelAt = 0.0, 0.0, 0.0
        self._odd: tuple[float, float] | None = None
        self._lastBearing: float | None = None
        self._blockedSince: float | None = None
        self._frozen: tuple[float, float] | None = None
        self._swings: list[tuple[float, float]] = []

    # ---- What happens

    def Start(self, t: float, distance: float, bearing: float) -> State:
        """The character stands still."""
        cov = np.diag([0.02 ** 2, 0.17 ** 2, 1e-6, SPEED_SIGMA ** 2])
        self._modes = [_Mode([0, -distance, -bearing, SPEED], cov, weight) for weight in REST]
        self._now = self._labelAt = t
        self._label, self._lastBearing = distance, bearing
        return self.State()

    def Turn(self, t: float, degrees: float) -> None:
        """Real degrees of a camera turn, when it is sent."""
        if (abs(degrees) > 0.05) and (not self._frozen):
            judged = self._drive > 0.05
            self._turns.append(_Turn(t, math.radians(degrees), self._lastBearing, self._label, judged))

    def Keys(self, t: float, keys: str) -> None:
        """The WAYS keys held from t on, "" for none."""
        held = bool(keys)
        if held:
            self._pushes.append((t + START_DELAY, math.radians(WAYS[keys])))
        if (self._keys[-1][1] if self._keys else self._held) != held:
            self._keys.append((t + (START_DELAY if held else STOP_DELAY), held))

    def See(self, t: float, distance: float | None = None, bearing: float | None = None) -> State:
        """A picture taken at t, with what was read in it."""
        self._Advance(t)
        if distance and (not self._Plausible(t, distance)):
            distance = None
        likelihood = np.ones(len(self._modes))
        self._Thaw(distance, bearing)
        if bearing is not None:
            self._JudgeTurns(t, bearing)
            likelihood *= self._SeeBearing(t, bearing)
            self._lastBearing = bearing
        if distance:
            likelihood *= self._Pushed(self._SeeDistance, distance)
        for mode, value in zip(self._modes, likelihood, strict=True):
            mode.weight *= value + 1e-6
        self._Normalise()
        self._turns = [turn for turn in self._turns if (t - turn.at) < 0.8]
        return self.State()

    def Swing(self, t: float, degrees: float, sigma: float) -> State:
        """A late correction: how far the heading was off in the picture taken at t."""
        # What other corrections took out since that picture is not taken out twice
        rest = math.radians(degrees) - sum(size for at, size in self._swings if at > t)
        before = self._Blend()[0][2]
        for mode in self._modes:
            mode.Update(rest, np.array([0.0, 0, 1, 0]), math.radians(sigma) ** 2)
        self._swings = [entry for entry in self._swings if (self._now - entry[0]) < 5]
        self._swings.append((self._now, self._Blend()[0][2] - before))
        return self.State()

    def State(self) -> State:
        mean, _ = self._Blend()
        stuck = 1 - self._modes[FREE].weight
        if (self._drive > 0.85) and (stuck > 0.8):
            self._blockedSince = self._now if (self._blockedSince is None) else self._blockedSince
        else:
            self._blockedSince = None
        yaw = math.remainder(float(mean[2]), 2 * math.pi)
        return State(float(mean[0]), float(mean[1]), yaw, float(mean[3] * self._drive * (1 - stuck)), float(mean[3]),
                     self._blockedSince is not None, self._frozen is not None)

    # ---- Motion

    def _Advance(self, t: float) -> None:
        gap = min(t - self._now, 5.0)
        if gap <= 0:
            return
        count = max(1, math.ceil(gap / 0.02))
        for _ in range(count):
            step = gap / count
            while self._pushes and (self._pushes[0][0] <= (self._now + step)):
                self._push = self._pushes.pop(0)[1]
            self._Pushed(self._Slice, step)
        self._now = t
        self._Mix(gap)

    def _Pushed(self, action, value):
        """Runs a step with every mode looking where the body walks; a fixed offset leaves the covariances right."""
        for mode in self._modes:
            mode.mean[2] += self._push
        result = action(value)
        for mode in self._modes:
            mode.mean[2] -= self._push
        return result

    def _Slice(self, dt: float) -> None:
        now = self._now + dt
        while self._keys and (self._keys[0][0] <= now):
            self._held = self._keys.pop(0)[1]
        if self._frozen:
            self._drive = 0.0
        ramp = START_RAMP if self._held else STOP_RAMP
        wanted = 1.0 if (self._held and (not self._frozen)) else 0.0
        self._drive += (wanted - self._drive) * (1 - math.exp(-dt / ramp))
        turned = 0.0
        for turn in self._turns:
            done = turn.size * _Ramp(now - turn.at - TURN_DELAY, TURN_RAMP)
            turned, turn.done = turned + (done - turn.done), done
        largest = max((abs(turn.size) for turn in self._turns), default=0)
        for index, mode in enumerate(self._modes):
            self._Move(index, mode, dt, turned, largest)
        self._now = now

    def _Move(self, index: int, mode: _Mode, dt: float, turned: float, largest: float) -> None:
        yaw, speed = mode.mean[2] + (turned / 2), mode.mean[3]
        length = (self._drive * dt) if (index == FREE) else 0.0
        sin, cos = math.sin(yaw), math.cos(yaw)
        mode.mean = mode.mean + np.array([speed * length * sin, speed * length * cos, turned, 0])
        move = np.eye(4)
        move[0, 2], move[1, 2] = speed * length * cos, -speed * length * sin
        move[0, 3], move[1, 3] = length * sin, length * cos
        across = ((PLACE_NOISE[index] ** 2) * dt * self._drive) + (1e-4 * dt)
        swing = ((YAW_NOISE[index] ** 2) * dt * self._drive) + ((TURN_NOISE ** 2) * abs(turned) * largest)
        noise = np.diag([across, across, swing, (0.15 ** 2) * dt * self._drive])
        mode.cov = (move @ mode.cov @ move.T) + noise

    # ---- Modes

    def _Rates(self, dt: float) -> np.ndarray:
        """Chance to go from mode (column) to mode (row) in dt while the keys push."""
        flow = dt * np.array([[0, FREE_RATE, FREE_RATE], [WALL_RATE, 0, CHANGE_RATE], [SLIDE_RATE, CHANGE_RATE, 0]])
        return flow + np.diag(1 - flow.sum(0))

    def _Mix(self, dt: float) -> None:
        """The modes exchange weight only while the keys push; at rest they are one."""
        if self._drive < 0.05:
            mean, cov = self._Blend()
            self._modes = [_Mode(mean, cov, weight) for weight in REST]
            return
        for mode in self._modes[1:]:
            ahead = math.remainder(mode.mean[2] - self._modes[FREE].mean[2], 2 * math.pi)
            mode.mean[2] = self._modes[FREE].mean[2] + ahead
        rates = self._Rates(min(dt, 0.3) if (self._drive > 0.3) else 0.0)
        mixed = []
        for shares in rates * np.array([mode.weight for mode in self._modes]):
            mean, cov = self._Average(shares / shares.sum())
            mixed.append(_Mode(mean, cov, float(shares.sum())))
        self._modes = mixed
        self._Normalise()

    def _Average(self, shares) -> tuple[np.ndarray, np.ndarray]:
        mean = sum(share * mode.mean for share, mode in zip(shares, self._modes, strict=True))
        cov = sum(share * (mode.cov + np.outer(mode.mean - mean, mode.mean - mean))
                  for share, mode in zip(shares, self._modes, strict=True))
        return mean, cov

    def _Blend(self) -> tuple[np.ndarray, np.ndarray]:
        weights = np.array([mode.weight for mode in self._modes])
        return self._Average(weights / weights.sum())

    def _Normalise(self) -> None:
        total = sum(mode.weight for mode in self._modes)
        for mode in self._modes:
            mode.weight = min(max(mode.weight / total, 0.002), 0.998)

    # ---- Readings

    def _Plausible(self, t: float, distance: float) -> bool:
        """A misread digit jumps farther than legs can. It counts once a second reading says the same."""
        if abs(distance - self._label) < (0.7 + (FASTEST * max(0.0, t - self._labelAt))):
            self._odd, self._labelAt = None, t
            return True
        if (self._odd is None) or (abs(distance - self._odd[1]) > (0.7 + (FASTEST * (t - self._odd[0])))):
            self._odd = (t, distance)
            return False
        self._odd, self._labelAt = None, t
        for mode in self._modes:
            length = max(math.hypot(mode.mean[0], mode.mean[1]), 0.1)
            if abs(length - distance) > 1:
                mode.mean[:2] *= distance / length
                mode.cov[:2, :2] += np.eye(2) * 0.5
        return True

    def _SeeDistance(self, distance: float) -> np.ndarray:
        # The label changes only a step away from the shown value, so on the move the truth is ahead of it
        if abs(distance - self._label) > 0.05:
            self._labelTrend = math.copysign(1.0, distance - self._label)
        elif self._drive < 0.1:
            self._labelTrend *= 0.8
        self._label = distance
        found = []
        for index, mode in enumerate(self._modes):
            x, z, yaw, speed = mode.mean
            reach = max(math.hypot(x, z), 0.5)
            toward = ((x * math.sin(yaw)) + (z * math.cos(yaw))) / reach
            rate = (toward * speed * self._drive) if (index == FREE) else 0.0
            expected = reach - (rate * LABEL_LAG) - ((max(-1.0, min(1.0, rate / 2)) * LABEL_STEP) / 2)
            found.append(mode.Update(distance - expected, np.array([x / reach, z / reach, 0, 0]), LABEL_SIGMA ** 2))
        return np.array(found)

    def _SeeBearing(self, t: float, bearing: float) -> np.ndarray:
        # While a turn is still running the picture's time decides how much of it is in the picture
        running = sum(abs(turn.size - turn.done) for turn in self._turns if turn.at <= t)
        variance = (BEARING_SIGMA ** 2) + ((0.5 * running) ** 2)
        found = []
        for mode in self._modes:
            x, z, yaw, _ = mode.mean
            reach = max((x * x) + (z * z), 0.25)
            innovation = math.remainder(bearing - (math.atan2(-x, -z) - yaw), 2 * math.pi)
            found.append(mode.Update(innovation, np.array([z / reach, -x / reach, -1, 0]), variance))
        return np.array(found)

    # ---- A game that ignores its input

    def _JudgeTurns(self, t: float, bearing: float) -> None:
        """A turn from a standstill that left the target where it was never reached the game: take it back."""
        for turn in self._turns:
            if turn.judged or ((t - turn.at) < 0.25) or (turn.bearing is None):
                continue
            turn.judged = True
            alone = sum(one.at > (turn.at - 0.05) for one in self._turns) == 1
            if (abs(turn.size) < math.radians(12)) or (abs(self._label - turn.label) > 0.05) or (not alone):
                continue
            change = math.remainder(bearing - turn.bearing, 2 * math.pi)
            if abs(change) >= (0.2 * min(abs(turn.size), math.pi)):
                continue
            for mode in self._modes:
                mode.mean[2] -= turn.done
                mode.cov[2, 2] += math.radians(1.5) ** 2
            turn.size = turn.done = 0.0
            self._frozen = (self._label, bearing)
            self._drive, self._held = 0.0, False

    def _Thaw(self, distance: float | None, bearing: float | None) -> None:
        """After a turn without effect nothing sent is believed until the target moves again."""
        if not self._frozen:
            return
        label, before = self._frozen
        swung = (bearing is not None) and (abs(math.remainder(bearing - before, 2 * math.pi)) > math.radians(3))
        if swung or (distance and (abs(distance - label) > 0.5)):
            self._frozen = None
            for mode in self._modes:
                mode.cov += np.diag([0.3, 0.3, math.radians(60) ** 2, 0])
