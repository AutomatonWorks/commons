"""Walks a character to an on-screen target through walls nobody mapped, only by looking at the screen."""

from __future__ import annotations

import math
import time
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Protocol

import numpy as np

from automaton_commons.pathfinding.vision.CameraRig import CameraRig
from automaton_commons.pathfinding.vision.DepthModel import DepthModel
from automaton_commons.pathfinding.vision.MapBuilder import MapBuilder
from automaton_commons.pathfinding.vision.MarkerReader import LINES, Marker, MarkerReader
from automaton_commons.pathfinding.VisionPack import LazyLibrary
from automaton_commons.pathfinding.walk.PlaceEstimator import PlaceEstimator, State
from automaton_commons.pathfinding.walk.WalkPlanner import Action, WalkPlanner
from automaton_commons.pathfinding.walk.WalkPose import WalkPose
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from yorha import Sleep

cv2 = LazyLibrary("cv2")

# The game levels the camera while the character runs, so a small tilt goes out on every step
TILT_DOWN, TILT_HOLD = 3000, 80
# A tilt that lands while the camera still turns makes the turn larger
TILT_PAUSE = 0.25
# How long the first turn and the first tilt take on screen (ms)
TURN_WAIT, TILT_WAIT = 220, 350
# The second far look is taken only when the target is farther off than this (degrees)
FACE_OFF = 12.0
START_READS = 20
# How long the target may take to show when the stage has just loaded (s)
SHOW_WAIT = 5.0
SWING_SIGMA = 3.0
# Pictures without the target before the walk is thought to be over
GONE_READS = 2
# Walking this long without the distance changing this much: the game is not taking the input
DEAF_SECONDS, DEAF_METERS = 3.0, 0.3


class WalkHost(Protocol):
    """What the game gives. Turn takes real degrees and Tilt pixels down; Hold keeps exactly those keys pressed."""

    def Grab(self) -> np.ndarray: ...
    def Arrived(self, picture: np.ndarray) -> bool: ...
    def Turn(self, degrees: float) -> None: ...
    def Tilt(self, pixels: int) -> None: ...
    def Hold(self, keys: str) -> None: ...
    def Wake(self) -> None: ...


class _Arrival(Exception):
    pass


class VisionWalker:
    def __init__(self, host: WalkHost, reader: MarkerReader, model: DepthModel, rig: CameraRig) -> None:
        self._host, self._reader, self._rig = host, reader, rig
        self._builder = MapBuilder(model, rig)
        self._track, self._pose = PlaceEstimator(), WalkPose()
        self._planner = WalkPlanner(self._pose)
        self._began, self._gone = 0.0, 0
        self._walked = self._walkedSinceMap = False
        self._pending: tuple[Future, float] | None = None
        self._movedAt, self._movedFrom = 0.0, 0.0

    def Walk(self, seconds: float) -> bool:
        """True once the host says the character arrived."""
        self._began = time.perf_counter()
        steps = 0
        mapper = ThreadPoolExecutor(1, "walk-map")
        try:
            if not self._Open(mapper):
                Logger.Log("Vision walk: the target was not read at the start", LogLevel.DEBUG)
                return False
            while self._Now() < seconds:
                # a stop point: reload must be able to end the walk
                Sleep(1)
                self._Step(mapper)
                steps += 1
        except _Arrival:
            Logger.Log(f"Vision walk: arrived in {self._Now():.1f} s, {steps} steps, {self._planner.maps} maps",
                       LogLevel.DEBUG)
            return True
        finally:
            self._host.Hold("")
            mapper.shutdown(wait=False, cancel_futures=True)
        Logger.Log(f"Vision walk: not there after {seconds} s and {self._planner.maps} maps", LogLevel.DEBUG)
        return False

    def _Now(self) -> float:
        return time.perf_counter() - self._began

    def _Look(self) -> tuple[float, np.ndarray, Marker | None]:
        """When the picture was taken, the picture at LINES lines, and the target."""
        before = self._Now()
        picture = self._host.Grab()
        t = (before + self._Now()) / 2
        whole = picture
        height, width = picture.shape[:2]
        if height != LINES:
            whole = cv2.resize(picture, (round((width * LINES) / height), LINES), interpolation=cv2.INTER_LINEAR)
        marker = self._reader.Read(whole)
        # What says the walk is over can have look-alikes, but the target only goes away when it is
        self._gone = 0 if marker else (self._gone + 1)
        if self._planner.maps and (self._gone >= GONE_READS) and self._host.Arrived(picture):
            raise _Arrival
        return t, whole, marker

    def _Bearing(self, picture: np.ndarray, marker: Marker) -> float:
        return self._rig.Bearing(marker.x - (picture.shape[1] / 2), (LINES / 2) - marker.y, marker.distance)

    # ---- Before the first step

    def _Aside(self, picture: np.ndarray, marker: Marker) -> float:
        """Rough degrees to the target while the camera is not tilted, where the oval does not hold."""
        if marker.y >= (LINES / 2):
            return math.degrees(self._Bearing(picture, marker))
        focal = (LINES / 2) / math.tan(self._rig.fov / 2)
        return 1.2 * math.degrees(math.atan((marker.x - (picture.shape[1] / 2)) / focal))

    def _Open(self, mapper: ThreadPoolExecutor) -> bool:
        """Far looks before the camera goes down, as it stands and facing the target: the walls beyond a steep look."""
        _, picture, marker = self._Look()
        while (marker is None) and (self._Now() < SHOW_WAIT):
            Sleep(50)
            _, picture, marker = self._Look()
        looks = [mapper.submit(self._builder.LookFar, picture)]
        turn = self._Aside(picture, marker) if marker else 0.0
        if abs(turn) > FACE_OFF:
            self._host.Turn(turn)
            Sleep(TURN_WAIT)
            looks.append(mapper.submit(self._builder.LookFar, self._Look()[1]))
        else:
            turn = 0.0
        self._host.Tilt(TILT_DOWN)
        Sleep(TILT_WAIT)
        for _ in range(START_READS):
            t, picture, marker = self._Look()
            if marker:
                break
        else:
            return False
        self._pose.Feed(t, self._track.Start(t, marker.distance, self._Bearing(picture, marker)))
        self._movedAt, self._movedFrom = t, marker.distance
        x, z, heading = self._pose.Degrees()
        for look in looks:
            look.result()
        poses = [(x, z, heading - turn), (x, z, heading)][-len(looks):]
        self._planner.SetMap(self._builder.LayFar(poses))
        return True

    # ---- Every step

    def _Step(self, mapper: ThreadPoolExecutor) -> None:
        t, picture, marker = self._Look()
        if marker:
            state = self._track.See(t, marker.distance, self._Bearing(picture, marker))
        else:
            state = self._track.See(t)
        self._pose.Feed(t, state)
        self._TakeMap(t)
        self._SendPicture(mapper, t, picture)
        action = self._planner.Step(self._Now())
        self._Act(action)
        self._WakeIfDeaf(t, marker, state)
        distance = f"{marker.distance:.1f} m" if marker else "not read"
        Logger.Log(f"Vision walk: {t:.2f} s at {self._pose.x:.1f},{self._pose.z:.1f} target {distance}, "
                   f"speed {state.speed:.1f}{' blocked' if state.blocked else ''}, turn {action.turn:.0f} "
                   f"keys {action.keys or '-'} ({action.note}, map {self._planner.maps})", LogLevel.VERBOSE)

    def _TakeMap(self, t: float) -> None:
        if (self._pending is None) or (not self._pending[0].done()):
            return
        look, takenAt = self._pending
        self._pending = None
        odds, swing = look.result()
        if swing:
            self._pose.Feed(t, self._track.Swing(takenAt, swing, SWING_SIGMA))
        self._planner.SetMap(odds)

    def _SendPicture(self, mapper: ThreadPoolExecutor, t: float, picture: np.ndarray) -> None:
        if self._pending or (not self._planner.Settled(t)):
            return
        look = mapper.submit(self._builder.Look, picture, self._pose.Degrees(), self._walkedSinceMap, self._walked)
        self._pending = (look, t)
        self._walkedSinceMap = False
        self._planner.Taken()

    def _Act(self, action: Action) -> None:
        if (not action.turn) and ((self._Now() - self._pose.turnedAt) > TILT_PAUSE):
            self._host.Tilt(TILT_HOLD)
        if action.turn:
            self._host.Turn(action.turn)
        self._host.Hold(action.keys)
        now = self._Now()
        self._pose.Sent(now, action.turn, action.keys)
        if action.turn:
            self._track.Turn(now, action.turn)
        self._track.Keys(now, action.keys)
        self._walked = self._walked or bool(action.keys)
        self._walkedSinceMap = self._walkedSinceMap or bool(action.keys)

    def _WakeIfDeaf(self, t: float, marker: Marker | None, state: State) -> None:
        moved = (marker is None) or (abs(marker.distance - self._movedFrom) > DEAF_METERS)
        if moved:
            self._movedAt = t
            self._movedFrom = marker.distance if marker else self._movedFrom
        elif state.inputDead or ((t - self._movedAt) > DEAF_SECONDS):
            self._host.Hold("")
            self._host.Wake()
            self._movedAt = self._Now()
