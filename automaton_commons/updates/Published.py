"""Where a newer automaton is published: its repo's latest GitHub release, which carries the exe as an asset (the
game's release workflow uploads .compiled/<App.name>.exe). Read anonymously, so a private repo answers 404 like a
missing one; a failure raises OSError or ValueError and the caller tries at the next launch.

The lookup takes the fetch as an argument (url, headers) -> parsed JSON, so tests never reach the network."""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable
from typing import NamedTuple

from automaton_commons.updates import Versions

RELEASE_URL = "https://api.github.com/repos/{repo}/releases/latest"
TIMEOUT_SECONDS = 20
USER_AGENT = "AutomatonWorks"

type FetchJson = Callable[[str, dict[str, str]], object]


class Release(NamedTuple):
    version: str
    pageUrl: str
    exeUrl: str
    exeSize: int
    # "sha256:<hex>" as GitHub reports it; "" when it reports none
    exeDigest: str


def Fetch(url: str, headers: dict[str, str]) -> object:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return json.loads(response.read().decode("utf-8"))


def LatestRelease(repo: str, asset: str, fetch: FetchJson = Fetch) -> Release | None:
    """The repo's latest GitHub release that carries that exe; None when it has none."""
    release = fetch(RELEASE_URL.format(repo=repo), {"Accept": "application/vnd.github+json"})
    if not isinstance(release, dict):
        raise ValueError("the answer is not a JSON object")  # noqa: TRY004
    version = Versions.Plain(str(release.get("tag_name", "")))
    if Versions.Parse(version) is None:
        raise ValueError(f"the latest release tag is not a version: {version!r}")
    for entry in release.get("assets") or []:
        if isinstance(entry, dict) and (entry.get("name") == asset):
            return Release(version, str(release.get("html_url", "")), str(entry.get("browser_download_url", "")),
                           int(entry.get("size", 0)), str(entry.get("digest") or ""))
    return None
