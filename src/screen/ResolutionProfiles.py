from __future__ import annotations

from automaton_commons.screen.LibScreen import Resolution, _16_10BaseHeight, GetGameClientSize


# AR translation offsets for one height + aspect ratio combination.
# centerOffset - X pixels to add/subtract for Position.C elements
# rightOffset  - X pixels to add/subtract for Position.R elements
class ResProfile:
    def __init__(self, centerOffset: int, rightOffset: int) -> None:
        self.centerOffset = centerOffset
        self.rightOffset = rightOffset


# Lookup table of AR offsets keyed by "height_AR".
# 16:9 profiles are omitted - no offset needed (centerOffset = rightOffset = 0).
# 16:10 heights resolve to their 16:9 base via _16_10BaseHeight() before lookup.
class ResolutionProfiles:
    _profiles = {
        f"{Resolution.FHD}_U": ResProfile(320, 640),
        f"{Resolution.QHD}_U": ResProfile(440, 880),
        f"{Resolution.UHD}_U": ResProfile(640, 1280),
    }

    @staticmethod
    def GetUltrawideProfile() -> ResProfile:
        height = _16_10BaseHeight(GetGameClientSize()[1])[0]
        key = f"{height}_U"
        if key in ResolutionProfiles._profiles:
            return ResolutionProfiles._profiles[key]
        raise RuntimeError(f"ResolutionProfiles: unsupported resolution {GetGameClientSize()[0]}x{GetGameClientSize()[1]}")
