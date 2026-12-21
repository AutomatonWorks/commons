import math
import os
import struct
import tempfile

from automaton_commons.screen.capture.ScreenSnapshot import ScreenSnapshot


# Finds a round marker drawn as a bright disc inside a dark ring (waypoint dots, map pins) at any of several sizes.
# The template is sparse: a cross of points in the disc and eight on the ring, everything else transparent, so whatever
# shows through a semi-transparent ring does not matter. Coordinates are game client ones, like PixelSearch.
# ImageSearch time grows with the area times the number of sizes, and nothing else runs meanwhile (timers included):
# a 600x600 window takes about 100 ms, a whole 2300x1100 screen area several seconds. Search small windows (around the
# last hit, or around something cheaper to find first) and leave big areas for when there is no other way.
class RingMarker:
    TRANSPARENT = 0xFF00FF
    # Areas bigger than this are searched in bands, calling stop() in between
    BAND_AREA = 400000

    # radii: disc radii in pixels at the current resolution, one template each (a breathing marker needs a few).
    # ringFactor: where the ring points sit, as a multiple of the disc radius.
    def __init__(self, name, radii, bright=0xDCDCDC, dark=0x1E1E1E, variation=45, ringFactor=1.4):
        self.variation = variation
        self.templates = []
        for radius in radii:
            path = os.path.join(tempfile.gettempdir(), f"{name}_r{radius}.bmp")
            half = RingMarker.WriteTemplate(path, radius, bright, dark, ringFactor)
            self.templates.append({"path": path, "radius": radius, "half": half})

    # Returns {x, y, radius} of the marker center, or False (also when stop() returned True first).
    # firstRadius: tried before the other sizes, usually the radius of the last hit.
    # stop: optional function called between searches; returning True abandons the search.
    def Find(self, x1, y1, x2, y2, firstRadius=0, stop=None):
        if (x2 <= x1) or (y2 <= y1):
            return False
        templates = self.Ordered(firstRadius)
        overlap = 0
        for template in templates:
            overlap = max(overlap, (template["half"] * 2) + 1)
        bands = max(1, math.ceil(((x2 - x1) * (y2 - y1)) / RingMarker.BAND_AREA))
        bandHeight = math.ceil((y2 - y1) / bands)
        for index in range(bands):
            top = y1 + (index * bandHeight)
            for template in templates:
                if stop and stop():
                    return False
                try:
                    found = ScreenSnapshot.ImageSearch(x1, top, x2, min(y2, top + bandHeight + overlap), template["path"],
                                                        self.variation, RingMarker.TRANSPARENT)
                except Exception:
                    return False
                if found:
                    return {"x": found[0] + template["half"], "y": found[1] + template["half"], "radius": template["radius"]}
        return False

    def Ordered(self, firstRadius):
        ordered = []
        for template in self.templates:
            if template["radius"] == firstRadius:
                ordered.insert(0, template)
            else:
                ordered.append(template)
        return ordered

    # Writes a 24-bit BMP template and returns the offset from its top left corner to the marker center.
    @staticmethod
    def WriteTemplate(path, radius, bright, dark, ringFactor):
        half = math.ceil(radius * ringFactor) + 1
        size = (half * 2) + 1
        pixels = {}
        core = max(2, int((radius * 0.5) + 0.5))
        for point in [[0, 0], [core, 0], [-core, 0], [0, core], [0, -core]]:
            pixels[((half + point[1]) * size) + half + point[0]] = bright
        ringRadius = radius * ringFactor
        for index in range(8):
            angle = (index * 3.14159265358979) / 4
            dx = _Round(ringRadius * math.cos(angle))
            dy = _Round(ringRadius * math.sin(angle))
            pixels[((half + dy) * size) + half + dx] = dark

        rowBytes = ((size * 3) + 3) & ~3
        dataSize = rowBytes * size
        bmp = bytearray(54 + dataSize)
        struct.pack_into("<H", bmp, 0, 0x4D42)
        struct.pack_into("<I", bmp, 2, 54 + dataSize)
        struct.pack_into("<I", bmp, 10, 54)
        struct.pack_into("<I", bmp, 14, 40)
        struct.pack_into("<i", bmp, 18, size)
        struct.pack_into("<i", bmp, 22, size)
        struct.pack_into("<H", bmp, 26, 1)
        struct.pack_into("<H", bmp, 28, 24)
        struct.pack_into("<I", bmp, 34, dataSize)
        for y in range(size):
            row = 54 + ((size - 1 - y) * rowBytes)
            for x in range(size):
                color = pixels.get((y * size) + x, RingMarker.TRANSPARENT)
                offset = row + (x * 3)
                bmp[offset] = color & 0xFF
                bmp[offset + 1] = (color >> 8) & 0xFF
                bmp[offset + 2] = (color >> 16) & 0xFF
        with open(path, "wb") as file:
            file.write(bmp)
        return half


# AHK Round: halves away from zero (Python round() goes to even)
def _Round(value):
    return math.floor(abs(value) + 0.5) * (1 if value >= 0 else -1)
