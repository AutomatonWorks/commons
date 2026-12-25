"""Replacing the running automaton exe with a newer one (Windows).

A running exe cannot be overwritten but can be renamed: the new file is downloaded beside it, the running one becomes
<name>.old and the new one takes its name. AppBootstrap.Restart then starts it, and it waits for this process to end
before it opens. The .old file goes at the next start.
"""

from __future__ import annotations

from pathlib import Path

from automaton_commons.updates import FileDownload
from automaton_commons.updates.Published import Release
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel

DOWNLOAD_SUFFIX = ".download"
OLD_SUFFIX = ".old"


def DownloadPath(exePath: Path) -> Path:
    return exePath.with_name(exePath.name + DOWNLOAD_SUFFIX)


def OldPath(exePath: Path) -> Path:
    return exePath.with_name(exePath.name + OLD_SUFFIX)


def Download(release: Release, target: Path) -> None:
    """Raises OSError (network, disk) or ValueError (the file is not the one the release lists)."""
    FileDownload.Download(release.exeUrl, release.exeSize, release.exeDigest.removeprefix("sha256:"), target)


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
