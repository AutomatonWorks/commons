"""Version numbers as released: "3.4.2", or a release tag "v3.4.2". Anything else is not a version."""

from __future__ import annotations

import re

VERSION_PATTERN = re.compile(r"v?(\d+(?:\.\d+)*)")


def Parse(text: str) -> tuple[int, ...] | None:
    match = VERSION_PATTERN.fullmatch(text.strip())
    if match is None:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def Plain(text: str) -> str:
    """"v0.66.151" -> "0.66.151"."""
    return text.strip().removeprefix("v")


def IsNewer(candidate: str, current: str) -> bool:
    candidateParts, currentParts = Parse(candidate), Parse(current)
    if (candidateParts is None) or (currentParts is None):
        return False
    return candidateParts > currentParts


def Newest(texts: list[str]) -> str | None:
    """The highest version among them, without the "v"; None when none is a version."""
    versions = [Plain(text) for text in texts if Parse(text) is not None]
    if not versions:
        return None
    return max(versions, key=Parse)
