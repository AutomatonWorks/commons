"""Cost to a goal from every cell of a grid, by vector sweeps along rows, columns and diagonals instead of a heap."""

from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import as_strided

FAR = 1e7
OUTSIDE = 1e4
SQRT2 = 2 ** 0.5
ROUNDS = 60


def _Sweeps(cost: np.ndarray) -> tuple[np.ndarray, list[tuple[np.ndarray, np.ndarray, int]]]:
    """The distances, and views of them in which every line of a direction is a row or a column."""
    height, width = cost.shape
    block = np.full((height, width + (2 * height)), FAR)
    price = np.full(block.shape, OUTSIDE)
    price[:, height: height + width] = cost
    row, item = block.strides
    shape = (height, width + height)

    def Diagonals(array: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return (as_strided(array[:, 0:], shape, (row + item, item)),
                as_strided(array[:, height:], shape, (row - item, item)))

    dist = block[:, height: height + width]
    lines = []
    for view, cells, axis, length in ((dist, cost, 1, 1), (dist, cost, 0, 1),
                                      (Diagonals(block)[0], Diagonals(price)[0], 0, SQRT2),
                                      (Diagonals(block)[1], Diagonals(price)[1], 0, SQRT2)):
        lines.append((view, (np.cumsum(cells, axis) - (cells / 2)) * length, axis))
    return dist, lines


def Solve(cost: np.ndarray, goal: tuple[int, int]) -> np.ndarray:
    """Moving between two cells costs the mean of both times the length."""
    dist, lines = _Sweeps(cost)
    dist[goal] = 0
    for _ in range(ROUNDS):
        before = dist.copy()
        for view, total, axis in lines:
            ahead = np.minimum.accumulate(view - total, axis) + total
            back = np.flip(np.minimum.accumulate(np.flip(view + total, axis), axis), axis) - total
            np.minimum(view, np.minimum(ahead, back), out=view)
        if (before - dist).max() < 1e-3:
            break
    return dist


def Descend(dist: np.ndarray, cost: np.ndarray, start: tuple[int, int], limit: int = 2000) -> list[tuple[int, int]]:
    """Cells from start to the goal, always to the neighbour on the cheapest way."""
    height, width = dist.shape
    path, here = [start], start
    for _ in range(limit):
        options = []
        for row in range(max(here[0] - 1, 0), min(here[0] + 2, height)):
            for column in range(max(here[1] - 1, 0), min(here[1] + 2, width)):
                if (row, column) != here:
                    length = SQRT2 if ((row != here[0]) and (column != here[1])) else 1
                    price = (length * (cost[row, column] + cost[here])) / 2
                    options.append((dist[row, column] + price, (row, column)))
        to = min(options)[1]
        if dist[to] >= dist[here]:
            break
        path.append(to)
        here = to
        if dist[to] <= 0:
            break
    return path
