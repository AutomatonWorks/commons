"""A file from the web, kept only when its size and checksum are the expected ones."""

from __future__ import annotations

import hashlib
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

from automaton_commons.updates.Published import USER_AGENT

CHUNK_BYTES = 1 << 20
DOWNLOAD_TIMEOUT_SECONDS = 60

type OpenUrl = Callable[[str], BinaryIO]


def Open(url: str) -> BinaryIO:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_SECONDS)


def Download(url: str, size: int, sha256: str, target: Path, openUrl: OpenUrl = Open) -> None:
    """Raises OSError (network, disk) or ValueError (not the expected file); nothing is left behind on failure.
    An empty sha256 is not checked."""
    digest = hashlib.sha256()
    received = 0
    try:
        with openUrl(url) as response, target.open("wb") as output:
            while chunk := response.read(CHUNK_BYTES):
                digest.update(chunk)
                received += len(chunk)
                output.write(chunk)
        if received != size:
            raise ValueError(f"the download stopped early ({received} of {size} bytes)")
        if sha256 and (sha256 != digest.hexdigest()):
            raise ValueError("the downloaded file does not match its checksum")
    except BaseException:
        target.unlink(missing_ok=True)
        raise
