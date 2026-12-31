"""What the native launcher leaves on disk: its real C code, built with a payload of a few small files."""

import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from automaton_commons.tools.launcher import LauncherExe, LauncherPayload

pytestmark = pytest.mark.skipif((sys.platform != "win32") or (shutil.which("uv") is None),
                                reason="the launcher is a Windows program built with uv's Zig")

SHARED = {"python.dll": b"interpreter" * 5000, "Qt/plugins/qt.dll": b"qt" * 9000}
STORE_SOURCES = ("RuntimeCache.c", "RuntimeCleanup.c", "RuntimeStore.c", "Payload.c", "Trust.c")


@pytest.fixture(scope="module")
def program(tmp_path_factory):
    folder = tmp_path_factory.mktemp("probe")
    probe = Path(__file__).parent / "launcher" / "StoreProbe.c"
    sources = [probe, *(LauncherExe.SOURCE_DIR / name for name in STORE_SOURCES)]
    LauncherExe.CompileC(sources, folder / "StoreProbe.exe", ["-Wall", "-Wextra", "-Werror", "-Wno-cast-function-type"])
    return folder / "StoreProbe.exe"


@pytest.fixture
def build(program, tmp_path):
    """Makes the exe of an app version; returns its path."""
    def Build(app: str, version: str, files: dict[str, bytes], boot: bytes = b"boot") -> Path:
        sources = tmp_path / "sources" / app / version
        entries = []
        for name, data in files.items():
            source = sources / name
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(data)
            entries.append((name, source))
        exe = sources / f"{app}.exe"
        shutil.copy2(program, exe)
        LauncherExe.AttachPayload(exe, LauncherPayload.BuildPayload(app, entries, boot))
        return exe

    return Build


@pytest.fixture
def cache(tmp_path):
    folder = tmp_path / "cache"
    folder.mkdir()
    return folder


def _Run(exe: Path, *arguments) -> str:
    done = subprocess.run([str(exe), *map(str, arguments)], capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout.strip()


def _Use(exe: Path, cache: Path, action: str = "use") -> Path:
    return Path(_Run(exe, action, cache))


def _Summary(home: Path) -> dict[str, int]:
    lines = (home / ".complete").read_text().split()
    return {name: int(value) for name, value in (line.split("=") for line in lines)}


def _Stored(cache: Path) -> list[Path]:
    return list((cache / "AutomatonWorks" / "runtime" / "files").iterdir())


def _Hold(exe: Path, cache: Path) -> tuple[subprocess.Popen, Path]:
    process = subprocess.Popen([str(exe), "hold", str(cache)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    return process, Path(process.stdout.readline().strip())


def _Release(process: subprocess.Popen) -> None:
    process.communicate(timeout=30)


def test_UnpacksTheFilesInTheirFolders(build, cache):
    files = {**SHARED, "empty.txt": b"", "game.pyz": os.urandom(3000)}
    home = _Use(build("ZZZ", "1", files), cache)
    assert {name: (home / name).read_bytes() for name in files} == files


def test_ASecondStartRewritesNothing(build, cache):
    exe = build("ZZZ", "1", SHARED)
    home = _Use(exe, cache)
    written = (home / ".complete").stat().st_mtime_ns
    assert _Use(exe, cache) == home
    assert (home / ".complete").stat().st_mtime_ns == written


def test_AnotherGameReusesTheSameFiles(build, cache):
    zzz = _Use(build("ZZZ", "1", {**SHARED, "zzz.pyz": b"zzz"}), cache)
    hsr = _Use(build("HSR", "1", {**SHARED, "hsr.pyz": b"hsr!"}), cache)
    assert _Summary(hsr) == {"reused": sum(map(len, SHARED.values())), "extracted": 4}
    assert (zzz / "python.dll").samefile(hsr / "python.dll")


def test_ADifferentVersionOfALibraryStaysApart(build, cache):
    zzz = _Use(build("ZZZ", "1", {"python.dll": b"3.14.0"}), cache)
    hsr = _Use(build("HSR", "1", {"python.dll": b"3.14.1"}), cache)
    assert (zzz / "python.dll").read_bytes() == b"3.14.0"
    assert (hsr / "python.dll").read_bytes() == b"3.14.1"


def test_FilesWithTheSameContentAreStoredOnce(build, cache):
    home = _Use(build("ZZZ", "1", {"a.txt": b"same", "folder/b.txt": b"same"}), cache)
    assert (home / "folder" / "b.txt").read_bytes() == b"same"
    assert len(_Stored(cache)) == 1


def test_AMissingFileIsPutBack(build, cache):
    exe = build("ZZZ", "1", SHARED)
    home = _Use(exe, cache)
    (home / "python.dll").unlink()
    _Use(exe, cache)
    assert (home / "python.dll").read_bytes() == SHARED["python.dll"]


def test_ADamagedStoredFileIsNotReused(build, cache):
    zzz = _Use(build("ZZZ", "1", {"python.dll": b"good"}), cache)
    (zzz / "python.dll").write_bytes(b"evil")
    hsr = _Use(build("HSR", "1", {"python.dll": b"good"}), cache)
    assert (hsr / "python.dll").read_bytes() == b"good"


def test_AnUnfinishedExtractionIsFinished(build, cache):
    exe = build("ZZZ", "1", SHARED)
    home = _Use(exe, cache)
    (home / ".complete").unlink()
    (home / "python.dll").write_bytes(b"half")
    _Use(exe, cache)
    assert (home / "python.dll").read_bytes() == SHARED["python.dll"]


def test_GamesStartedTogetherAllGetCompleteFolders(build, cache):
    exes = [build(app, "1", {**SHARED, f"{app}.pyz": app.encode()}) for app in ("ZZZ", "HSR", "GI", "SP")]
    with ThreadPoolExecutor() as pool:
        homes = list(pool.map(lambda exe: _Use(exe, cache), exes * 3))
    assert len(set(homes)) == 4
    for home in homes:
        assert (home / "python.dll").read_bytes() == SHARED["python.dll"]
        assert (home / f"{home.parent.name}.pyz").read_bytes() == home.parent.name.encode()


def test_AnUpdateRemovesTheOldVersionAndItsOwnFilesOnly(build, cache):
    old = _Use(build("ZZZ", "1", {**SHARED, "zzz.pyz": b"old"}), cache)
    hsr = _Use(build("HSR", "1", {**SHARED, "hsr.pyz": b"hsr!"}), cache)
    new = _Use(build("ZZZ", "2", {"zzz.pyz": b"new"}), cache, "clean")
    assert not old.exists()
    assert (new / "zzz.pyz").read_bytes() == b"new"
    assert {name: (hsr / name).read_bytes() for name in SHARED} == SHARED
    assert len(_Stored(cache)) == len(SHARED) + 2


def test_AVersionInUseIsKeptUntilItCloses(build, cache):
    old, oldHome = _Hold(build("ZZZ", "1", SHARED), cache)
    newExe = build("ZZZ", "2", {"zzz.pyz": b"new"})
    try:
        _Use(newExe, cache, "clean")
        assert (oldHome / "python.dll").read_bytes() == SHARED["python.dll"]
        with pytest.raises(PermissionError):
            (cache / "AutomatonWorks").rename(cache / "moved")
    finally:
        _Release(old)
    _Use(newExe, cache, "clean")
    assert not oldHome.exists()


def test_CleanupDoesNotFollowAJunction(build, cache, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "mine.txt").write_text("keep")
    old = _Use(build("ZZZ", "1", SHARED), cache)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(old / "link"), str(outside)], check=True, capture_output=True)
    _Use(build("ZZZ", "2", {"zzz.pyz": b"new"}), cache, "clean")
    assert not old.exists()
    assert (outside / "mine.txt").read_text() == "keep"


def test_AJunctionInPlaceOfTheStoreIsRefused(build, cache, tmp_path):
    exe = build("ZZZ", "1", SHARED)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (cache / "AutomatonWorks").mkdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(cache / "AutomatonWorks" / "runtime"), str(elsewhere)],
                   check=True, capture_output=True)
    done = subprocess.run([str(exe), "use", str(cache)], capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 1
    assert list(elsewhere.iterdir()) == []


def test_AStoreOthersCanWriteToIsRefused(build, cache):
    exe = build("ZZZ", "1", SHARED)
    store = cache / "AutomatonWorks" / "runtime"
    store.mkdir(parents=True)
    subprocess.run(["icacls", str(store), "/grant", "*S-1-1-0:(OI)(CI)F"], check=True, capture_output=True)
    done = subprocess.run([str(exe), "use", str(cache)], capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 1


def test_ElevatedStartsTrustOnlyFoldersOfAdministrators(program, build, cache):
    home = _Use(build("ZZZ", "1", SHARED), cache)
    windowsFolder = Path(os.environ["ProgramFiles"]) / "WindowsPowerShell"
    assert _Run(program, "trust", home, "user") == "trusted"
    assert _Run(program, "trust", home, "admins") == "refused"
    assert _Run(program, "trust", cache, "admins") == "refused"
    assert _Run(program, "trust", windowsFolder, "admins") == "trusted"


@pytest.mark.parametrize("name", ["..\\evil.dll", "C:\\evil.dll", "folder/../../evil.dll", "\\evil.dll"])
def test_APathOutsideTheAppFolderIsNotPacked(tmp_path, name):
    source = tmp_path / "file"
    source.write_bytes(b"data")
    with pytest.raises(ValueError, match="outside"):
        LauncherPayload.BuildPayload("ZZZ", [(name, source)], b"boot")
