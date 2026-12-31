"""Builds the game's single exe: a small C program carrying the game's PyInstaller files.

It unpacks them once and starts from there afterwards. The C compiler is Zig's, which uv fetches into its own cache;
nothing is installed.
"""

from __future__ import annotations

import logging
import marshal
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from automaton_commons.tools.launcher.LauncherPayload import BuildPayload

ZIG = "ziglang==0.15.2"
SOURCE_DIR = Path(__file__).parent
# one for all the games: Zig takes a minute to build its Windows libraries the first time
ZIG_CACHE = SOURCE_DIR.parents[2] / "build" / "zig"
SOURCES = ("Launcher.c", "PythonHost.c", "RuntimeCache.c", "RuntimeCleanup.c", "RuntimeStore.c", "Payload.c", "Trust.c")
LIBRARIES = ("-ladvapi32", "-lole32", "-lshell32", "-luser32", "-luuid")
# the main thread's stack in PyInstaller's own exe
STACK_BYTES = 0x1E8480
PAYLOAD_RESOURCE = 1
RT_RCDATA = 10
LANG_NEUTRAL = 0

log = logging.getLogger(__name__)
_program: Future | None = None


def _Uv() -> list[str]:
    if shutil.which("uv") is not None:
        return ["uv"]
    # installed with pip, as the VS Code extension does: only its Python can start it
    for python in (shutil.which("python"), sys._base_executable):
        if python is None:
            continue
        if subprocess.run([python, "-m", "uv", "--version"], check=False, capture_output=True).returncode == 0:
            return [python, "-m", "uv"]
    raise SystemExit("The build needs uv, which provides its C compiler (--onefile does without it)")


@contextmanager
def _OneCompileAtATime() -> Iterator[None]:
    """Compile All starts every game at once, and several Zigs together can use up the memory."""
    import msvcrt

    ZIG_CACHE.mkdir(parents=True, exist_ok=True)
    with (ZIG_CACHE / "compile.lock").open("ab") as lock:
        while True:
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
                break
            except OSError:
                # LK_LOCK gives up after ten seconds
                continue
        yield


def CompileC(sources: list[Path], target: Path, flags: list[str]) -> None:
    major, minor = sys.version_info[:2]
    command = [*_Uv(), "tool", "run", "--from", ZIG, "python-zig", "cc", "-target", "x86_64-windows-gnu",
               "-O2", "-s", "-municode", "-DUNICODE", f'-DPYTHON_DLL=L"python{major}{minor}.dll"',
               f'-DPYTHON_FOLDER=L"python{major}.{minor}"', f"-I{SOURCE_DIR}",
               *flags, *(str(source) for source in sources), *LIBRARIES, f"-Wl,--stack,{STACK_BYTES}", "-o", str(target)]
    environment = {**os.environ, "ZIG_GLOBAL_CACHE_DIR": str(ZIG_CACHE), "ZIG_LOCAL_CACHE_DIR": str(ZIG_CACHE)}
    with _OneCompileAtATime():
        compiled = subprocess.run(command, check=False, env=environment, capture_output=True, text=True,
                                  encoding="utf-8", errors="replace")
    if compiled.returncode != 0:
        raise SystemExit(f"The launcher did not compile:\n{compiled.stderr}")


def StartCompile(build: Path, name: str, console: bool) -> None:
    """The C program compiles while PyInstaller looks for the game's files; BuildLauncher waits for it."""
    global _program
    target = build / f"{name}.exe"
    flags = [] if console else ["-DWINDOWED", "-Wl,--subsystem,windows"]

    def Compile() -> Path:
        CompileC([SOURCE_DIR / source for source in SOURCES], target, flags)
        return target

    _program = ThreadPoolExecutor(max_workers=1).submit(Compile)


def AttachPayload(exe: Path, payload: bytes) -> None:
    import win32api

    update = win32api.BeginUpdateResource(str(exe), False)
    win32api.UpdateResource(update, RT_RCDATA, PAYLOAD_RESOURCE, payload, LANG_NEUTRAL)
    win32api.EndUpdateResource(update, False)


def _AttachIdentity(exe: Path, icon: str, version: str, uacAdmin: bool) -> None:
    from PyInstaller.utils.win32 import icon as iconResource
    from PyInstaller.utils.win32 import versioninfo, winmanifest

    iconResource.CopyIcons(str(exe), icon)
    versioninfo.write_version_info_to_executable(str(exe), versioninfo.load_version_info_from_text_file(version))
    winmanifest.write_manifest_to_executable(str(exe), winmanifest.create_application_manifest(uac_admin=uacAdmin))


def _BootCode(pyz, scripts: list[tuple], pyzName: str) -> bytes:
    """The code PyInstaller keeps in the exe's own archive: its bootstrap, the runtime hooks and the game's script."""
    from PyInstaller.building.utils import get_code_object, replace_filename_in_code_object

    modules = []
    entries = []
    for name, source, typecode in [*pyz.dependencies, *scripts]:
        if typecode == "PYMODULE":
            code = marshal.loads(Path(source).read_bytes()[16:])
            modules.append((name, replace_filename_in_code_object(code, f"{name}.py")))
        elif typecode.startswith("PYSOURCE"):
            code = get_code_object(name, source, optimize=int(typecode.partition("-")[2] or 0))
            entries.append((name, replace_filename_in_code_object(code, f"{Path(name).stem}.py")))
        elif typecode != "OPTION":
            raise SystemExit(f"The launcher does not know how to start {name} ({typecode})")
    boot = compile((SOURCE_DIR / "LauncherBoot.py").read_text(encoding="utf-8"), "LauncherBoot.py", "exec")
    return marshal.dumps((boot, modules, entries, pyzName))


def _Publish(unfinished: Path, exe: Path) -> None:
    from PyInstaller.building.api import EXE

    exe.parent.mkdir(parents=True, exist_ok=True)
    # in one step, so a failed build leaves the previous exe whole; retried because antivirus holds new exes for a moment
    EXE._retry_operation(os.replace, unfinished, exe)


def BuildLauncher(analysis, pyz, *, name: str, icon: str, version: str, uacAdmin: bool, target: str) -> None:
    """Called by the spec in place of PyInstaller's EXE."""
    log.info("Building PKG (launcher)")
    pyzName = f"{name}.pyz"
    files = [(entry[0], Path(entry[1])) for entry in [*analysis.binaries, *analysis.datas]]
    payload = BuildPayload(name, [*files, (pyzName, Path(pyz.name))], _BootCode(pyz, analysis.scripts, pyzName))
    log.info("Building EXE from launcher")
    unfinished = _program.result()
    _AttachIdentity(unfinished, icon, version, uacAdmin)
    AttachPayload(unfinished, payload)
    _Publish(unfinished, Path(target))
