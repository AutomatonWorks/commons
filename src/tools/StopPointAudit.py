"""Finds polling loops a stop can never reach.

A stop (Reload without a full reload) is cooperative: the macro thread only meets it at a stop point (yorha's
Sleep, Checkpoint, WaitEvent, or a commons call built on them). A loop that polls the screen or the clock
without one keeps the macro running until its own timeout, or forever.

A polling loop is a `while True`, or a `while` that reads the clock or the screen. It passes when its condition
or body calls a stop point. A loop that is not the macro's (a worker thread with its own stop, a pure
computation) is exempted by its function, as "path/relative/to/root.py:Function".

    python -m automaton_commons.tools.StopPointAudit <src folder>...
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Container
from pathlib import Path

# yorha's waits, and the commons and yorha calls that go through them
STOP_POINTS = frozenset({
    "Sleep", "Checkpoint", "WaitEvent", "Wait", "IsInScreen", "Click", "MouseClick", "SendKey", "Send",
    "Request", "RequestWhileShown",
})
CLOCK_READS = frozenset({"TickCount", "perf_counter", "monotonic", "time", "Counter"})
SCREEN_READS = frozenset({"Wait", "IsInScreen", "PixelSearch"})


def _CallName(call: ast.Call) -> str:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return ""


def _IsPolling(loop: ast.While, calls: set[str]) -> bool:
    forever = isinstance(loop.test, ast.Constant) and (loop.test.value is True)
    return forever or bool(calls & (CLOCK_READS | SCREEN_READS))


def _LoopOwners(tree: ast.Module) -> dict[ast.While, str]:
    """Each loop's innermost enclosing function (ast.walk visits outer functions first)."""
    owners = {}
    for function in ast.walk(tree):
        if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for node in ast.walk(function):
                if isinstance(node, ast.While):
                    owners[node] = function.name
    return owners


def FileFindings(path: Path, name: str = "", exempt: Container[str] = ()) -> list[str]:
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    tree = ast.parse(source)
    owners = _LoopOwners(tree)
    findings = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.While):
            continue
        calls = {_CallName(call) for call in ast.walk(node) if isinstance(call, ast.Call)}
        if (not _IsPolling(node, calls)) or (calls & STOP_POINTS):
            continue
        if f"{name}:{owners.get(node, '')}" in exempt:
            continue
        findings.append(f"{path}:{node.lineno}: {lines[node.lineno - 1].strip()}")
    return findings


def Findings(root: Path, exempt: Container[str] = ()) -> list[str]:
    """Every polling loop under `root` without a stop point, as "path:line: source"."""
    findings = []
    for path in sorted(root.rglob("*.py")):
        if ".venv" not in path.parts:
            findings.extend(FileFindings(path, path.relative_to(root).as_posix(), exempt))
    return findings


def Main(roots: list[str]) -> int:
    findings = [finding for root in roots for finding in Findings(Path(root))]
    for finding in findings:
        print(finding)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(Main(sys.argv[1:]))
