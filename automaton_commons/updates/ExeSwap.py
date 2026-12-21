"""Replacing the running automaton exe with a newer one (Windows).

A running exe cannot be overwritten but can be renamed: the new file is downloaded beside it, the running one becomes
<name>.old and the new one takes its name. AppBootstrap.Restart then starts it, and it waits for this process to end
before it opens. The .old file goes at the next start.
"""

from __future__ import annotations

import hashlib
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

from automaton_commons.updates.Published import USER_AGENT, Release
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel

DOWNLOAD_SUFFIX = ".download"
OLD_SUFFIX = ".old"
CHUNK_BYTES = 1 << 20
DOWNLOAD_TIMEOUT_SECONDS = 60

type OpenUrl = Callable[[str], BinaryIO]


def _Open(url: str) -> BinaryIO:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_SECONDS)


def DownloadPath(exePath: Path) -> Path:
    return exePath.with_name(exePath.name + DOWNLOAD_SUFFIX)


def OldPath(exePath: Path) -> Path:
    return exePath.with_name(exePath.name + OLD_SUFFIX)


def Download(release: Release, target: Path, openUrl: OpenUrl = _Open) -> None:
    """Raises OSError (network, disk) or ValueError (the file is not the one the release lists); nothing is left
    behind on failure."""
    digest = hashlib.sha256()
    size = 0
    try:
        with openUrl(release.exeUrl) as response, target.open("wb") as output:
            while chunk := response.read(CHUNK_BYTES):
                digest.update(chunk)
                size += len(chunk)
                output.write(chunk)
        if size != release.exeSize:
            raise ValueError(f"the download stopped early ({size} of {release.exeSize} bytes)")
        if release.exeDigest and (release.exeDigest != f"sha256:{digest.hexdigest()}"):
            raise ValueError("the downloaded file does not match the release")
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def Swap(exePath: Path, downloaded: Path) -> None:
    """The downloaded exe takes the running one's name; on failure the running one keeps it."""
    old = OldPath(exePath)
    old.unlink(missing_ok=True)
    exePath.rename(old)
    try:
        downloaded.rename(exePath)
    except OSError:
        old.rename(exePath)
        raise


def RemoveOld(exePath: Path) -> None:
    try:
        OldPath(exePath).unlink(missing_ok=True)
    except OSError as error:
        Logger.Log(f"Could not remove the previous exe yet: {error}", LogLevel.DEBUG)
