"""What the walker must know about a game's third person camera. Angles in radians, lengths in metres of the
distance label. Every value is measured in the game, at the lowest camera tilt unless it says otherwise."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class CameraRig:
    # vertical field of view
    fov: float
    # looking down at the lowest tilt: while walking, and right after tilting, before the game levels the camera
    pitch: float
    freshPitch: float
    # the camera hangs on a boom around a point at chest height
    boom: float
    pivot: float
    # camera height at the tilt the game starts with
    farHeight: float
    # the target's icon moves on an oval around the screen centre: its height to width ratio, and how far (m) the
    # oval's centre is from the character
    ovalSquash: float
    ovalOffset: float
    # HUD areas that hide the scene, as shares of the screen height: (width, height) at the top left and bottom right
    hudTopLeft: tuple[float, float]
    hudBottomRight: tuple[float, float]

    def Height(self, pitch: float) -> float:
        return self.pivot + (self.boom * math.sin(pitch))

    def Back(self, pitch: float) -> float:
        """How far behind the character the camera is."""
        return self.boom * math.cos(pitch)

    def Bearing(self, side: float, up: float, distance: float) -> float:
        """Direction of the target from the character, right positive, from its icon's offset to the screen centre."""
        up = self.ovalSquash * up
        share = (self.ovalOffset / max(distance, 2.0)) * side / max(math.hypot(side, up), 1e-6)
        return math.remainder(math.atan2(side, up) + math.asin(max(-1.0, min(1.0, share))), 2 * math.pi)
