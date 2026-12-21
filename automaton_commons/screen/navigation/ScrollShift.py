from automaton_commons.screen.capture.ScreenSnapshot import ScreenSnapshot
from yorha import Sleep


def _Round(value: float) -> int:
    """AHK Round: halves go away from zero."""
    return int(value + 0.5) if (value >= 0) else -int(-value + 0.5)


# A wheel notch scrolls a different, non-whole-row distance per game, so scrolls are measured.
class ScrollShift:
    STRIP_WIDTH = 8
    SETTLE_POLL_MS = 25
    SETTLE_START_POLLS = 8
    SETTLE_MAX_POLLS = 15
    SETTLED_POLLS = 2
    SETTLED_DIFF = 2
    COARSE_ROW_STEP = 4
    REFINE_RADIUS = 2
    MATCH_SLACK = 1.5
    MIN_OVERLAP = 2
    OVERSHOOT_RATIO = 1.25
    OVERSHOOT_PX = 8

    @classmethod
    def Capture(cls, x: int, top: int, bottom: int) -> list[float]:
        width = cls.STRIP_WIDTH
        height = bottom - top
        pixels = ScreenSnapshot.AreaPixels(x - (width // 2), top, width, height)
        sums = pixels[:, :, :3].astype("int64").sum(axis=(1, 2))
        return [float(total) / (3 * width) for total in sums]

    # The game reacts to the wheel a frame or two late and eases the list in: waiting only for two equal captures
    # could read the list before it moved (0 px) or mid-ease (a wrong shift). So first wait for the strip to
    # leave `before`, then for it to hold still twice in a row. A list at its end never moves: that costs
    # SETTLE_START_POLLS polls and reads 0 px, as it should.
    @classmethod
    def WaitSettled(cls, x: int, top: int, bottom: int, before: list[float]) -> list[float]:
        current = cls.Capture(x, top, bottom)
        for _ in range(cls.SETTLE_START_POLLS):
            if cls._Cost(before, current, 0, 1) > cls.SETTLED_DIFF:
                break
            Sleep(cls.SETTLE_POLL_MS)
            current = cls.Capture(x, top, bottom)
        stillPolls = 0
        for _ in range(cls.SETTLE_MAX_POLLS):
            Sleep(cls.SETTLE_POLL_MS)
            previous = current
            current = cls.Capture(x, top, bottom)
            if cls._Cost(previous, current, 0, 1) <= cls.SETTLED_DIFF:
                stillPolls += 1
                if stillPolls >= cls.SETTLED_POLLS:
                    return current
            else:
                stillPolls = 0
        return current

    # Identical tiles also match one row further: prefer the shift closest to expected, never far past it.
    @classmethod
    def Measure(cls, before: list, after: list, direction: int, expected: float = 0) -> int:
        limit = len(before) - (len(before) // cls.MIN_OVERLAP)
        if expected > 0:
            limit = min(limit, _Round(expected * cls.OVERSHOOT_RATIO) + cls.OVERSHOOT_PX)
        costs = []
        best = cls.SETTLED_DIFF * 1000
        for shift in range(limit + 1):
            costs.append(cls._Cost(before, after, shift * direction, cls.COARSE_ROW_STEP))
            best = min(best, costs[shift])
        chosen = -1
        for shift, cost in enumerate(costs):
            if (cost <= (best + cls.MATCH_SLACK)) and ((chosen < 0) or (abs(shift - expected) < abs(chosen - expected))):
                chosen = shift
        return cls._Refine(before, after, cls._LocalMinimum(costs, chosen), direction) * direction

    @staticmethod
    def _LocalMinimum(costs: list, shift: int) -> int:
        while True:
            if (shift > 0) and (costs[shift - 1] < costs[shift]):
                shift -= 1
            elif (shift < (len(costs) - 1)) and (costs[shift + 1] < costs[shift]):
                shift += 1
            else:
                return shift

    @classmethod
    def _Refine(cls, before: list, after: list, coarse: int, direction: int) -> int:
        bestShift = coarse
        bestCost = cls._Cost(before, after, coarse * direction, 1)
        for offset in range((2 * cls.REFINE_RADIUS) + 1):
            shift = coarse - cls.REFINE_RADIUS + offset
            if shift < 0:
                continue
            cost = cls._Cost(before, after, shift * direction, 1)
            if cost < bestCost:
                bestCost = cost
                bestShift = shift
        return bestShift

    @classmethod
    def _Cost(cls, before: list, after: list, shift: int, rowStep: int) -> float:
        first = max(0, -shift)
        last = min(len(after) - 1, len(before) - 1 - shift)
        total = 0.0
        count = 0
        y = first
        while y <= last:
            total += abs(after[y] - before[y + shift])
            count += 1
            y += rowStep
        return (total / count) if (count > 0) else (cls.SETTLED_DIFF * 1000)
