import json
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from HostStubs import App  # noqa: E402
from RemoteFixtures import remote  # noqa: E402, F401

from automaton_commons.remote import RemoteCli, RemotePipe  # noqa: E402
from automaton_commons.utils.FileHelper import FileHelper  # noqa: E402
from automaton_commons.utils.IniFile import IniRead  # noqa: E402


def _Run(monkeypatch, tmp_path, request) -> tuple[int, dict | None]:
    requestFile = tmp_path / "request.json"
    replyFile = tmp_path / "reply.json"
    requestFile.write_bytes(request if isinstance(request, bytes) else json.dumps(request).encode("utf-8"))
    monkeypatch.setattr(sys, "argv", ["app.exe", "--Remote-Settings", str(requestFile), str(replyFile)])
    code = RemoteCli.Run()
    reply = json.loads(replyFile.read_text(encoding="utf-8")) if replyFile.exists() else None
    return code, reply


def test_ItIsARunOnlyWithTheArgumentFirst(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["app.exe", "--remote-settings", "a", "b"])
    assert RemoteCli.IsRun()
    monkeypatch.setattr(sys, "argv", ["app.exe", "--export-manifest", "--remote-settings"])
    assert not RemoteCli.IsRun()


def test_WithTheAppClosedTheRunWritesTheFileItself(remote, monkeypatch, tmp_path):
    code, reply = _Run(monkeypatch, tmp_path, {"v": 1, "op": "write", "account": "0", "values": {"boost": 60}})

    assert (code, reply) == (0, {"ok": True, "applied": "now"})
    assert IniRead(FileHelper.GetAccountFileLocation(), "Account0", "boost") == "60"
    assert not list(tmp_path.glob("*.tmp"))


def test_WithTheAppRunningTheRequestGoesToItsPipe(remote, monkeypatch, tmp_path):
    seen = []
    server = RemotePipe.RemotePipeServer(RemotePipe.PipeName(App.name), lambda request: seen.append(request) or {"ok": True, "from": "app"})
    server.Start()
    try:
        code, reply = _Run(monkeypatch, tmp_path, {"v": 1, "op": "write", "account": "0", "values": {"boost": 60}})
    finally:
        server.Stop()

    assert (code, reply) == (0, {"ok": True, "from": "app"})
    assert seen == [{"v": 1, "op": "write", "account": "0", "values": {"boost": 60}}]
    assert IniRead(FileHelper.GetAccountFileLocation(), "Account0", "boost") == "80"


@pytest.mark.parametrize("request_, detail", [
    (b"\xff not json", "not json"),
    (b'["read", "0"]', "not a request"),
    (b'{"ok": false, "error": "x"}', "not a request"),
    (b" " * (RemotePipe.MAX_MESSAGE_BYTES + 1), "too large"),
])
def test_ABrokenRequestGetsARefusal(remote, monkeypatch, tmp_path, request_, detail):
    code, reply = _Run(monkeypatch, tmp_path, request_)

    assert code == 0
    assert reply["ok"] is False
    assert reply["detail"] == detail


def test_MissingPathsAreAUsageError(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["app.exe", "--remote-settings", "only-one"])

    assert RemoteCli.Run() == RemoteCli.USAGE_EXIT
