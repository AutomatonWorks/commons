"""Metres to every pixel of a picture, with Depth Anything V2 (small, metric) on the processor."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from automaton_commons.pathfinding.VisionPack import LazyLibrary

cv2 = LazyLibrary("cv2")
onnxruntime = LazyLibrary("onnxruntime")

HEIGHT = 252
# The model takes sides that are multiples of this
PATCH = 14
THREADS = 8
MEAN, STD = np.float32([0.485, 0.456, 0.406]), np.float32([0.229, 0.224, 0.225])


class DepthModel:
    def __init__(self, path: Path, aspect: float) -> None:
        """aspect: width of the pictures over their height."""
        self.width = round((aspect * HEIGHT) / PATCH) * PATCH
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = THREADS
        # Spinning threads fight the game for the cores
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        # A known input size lets the graph be folded and its memory planned once
        options.add_free_dimension_override_by_name("height", HEIGHT)
        options.add_free_dimension_override_by_name("width", self.width)
        self._session = onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
        self._input = self._session.get_inputs()[0].name
        self._Run(np.zeros((1, 3, HEIGHT, self.width), np.float32))

    def Depth(self, picture: np.ndarray) -> np.ndarray:
        """picture: B, G, R rows x columns of the whole screen, any size."""
        small = cv2.resize(picture, (self.width, HEIGHT), interpolation=cv2.INTER_AREA)
        colors = cv2.cvtColor(small, cv2.COLOR_BGR2RGB).astype(np.float32) / 255
        return self._Run(((colors - MEAN) / STD).transpose(2, 0, 1)[None])

    def _Run(self, tensor: np.ndarray) -> np.ndarray:
        return self._session.run(None, {self._input: tensor})[0].reshape(HEIGHT, self.width)
