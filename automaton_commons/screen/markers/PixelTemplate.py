from automaton_commons.screen.capture.LibScreen import Resolution, SupportedResolutions
from yorha.vision.Geometry import UltrawideProfile, _16_10BaseHeight, _YZone

_ROWS = {
    "FHD": Resolution.FHD,
    "WUXGA": Resolution.WUXGA,
    "QHD": Resolution.QHD,
    "WQXGA": Resolution.WQXGA,
}


def PixelRows(x, y, width, height):
    position = _EstimatePosition(x, width)
    known = SupportedResolutions.Contains(width, height)
    wide = width >= (1.9 * height)
    source, nudge = _16_10BaseHeight(height)
    baseY = y - (nudge * _YZone(y, source))
    rows = ""
    for name, target in _ROWS.items():
        tx, ty, hint = x, y, ""
        if known and (height != target):
            base, shift = _16_10BaseHeight(target)
            tx, hint = _ScaleX(x, source, base, wide, position)
            if nudge and shift:
                ty = round((y * base) / source)
            else:
                ty = round((baseY * base) / source)
                ty += shift * _YZone(ty, base)
        rows += f"    Resolution.{name}: [{tx}, {ty}, Offset.NONE],{hint}\n"
    return position, ("U" if wide else "W"), rows


def _EstimatePosition(x, width):
    if (3 * x) < width:
        return "L"
    if (3 * x) < (2 * width):
        return "C"
    return "R"


def _ScaleX(x, source, target, wide, position):
    left = round((x * target) / source)
    if not wide or (source == target):
        return left, ""

    before = UltrawideProfile(source)
    after = UltrawideProfile(target)
    center = round(((x - before.centerOffset) * target) / source) + after.centerOffset
    right = round(((x - before.rightOffset) * target) / source) + after.rightOffset
    coords = {"L": left, "C": center, "R": right}
    selected = coords.pop(position)
    alternatives = ", ".join(f"Position.{key} = {value}" for key, value in coords.items())
    return selected, f"  # X for {alternatives}"
