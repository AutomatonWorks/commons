"""The local pipe the running automaton answers on: written before the code."""

import os
import sys
import uuid

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

import pywintypes  # noqa: E402
import win32api  # noqa: E402
import win32con  # noqa: E402
import win32file  # noqa: E402
import win32security  # noqa: E402

from automaton_commons.remote import RemotePipe  # noqa: E402

SYSTEM_SID = win32security.ConvertStringSidToSid("S-1-5-18")


def _CurrentUserSid():
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    return win32security.GetTokenInformation(token, win32security.TokenUser)[0]


@pytest.fixture
def server():
    name = rf"\\.\pipe\AutomatonWorks.Test-{uuid.uuid4().hex}.settings"
    seen = []

    def Handle(request):
        seen.append(request)
        return {"ok": True, "echo": request}

    pipe = RemotePipe.RemotePipeServer(name, Handle)
    pipe.Start()
    yield name, seen
    pipe.Stop()


def test_ARequestGetsTheHandlersReply(server):
    name, seen = server

    reply = RemotePipe.SendRequest(name, {"v": 1, "op": "accounts"})

    assert reply == {"ok": True, "echo": {"v": 1, "op": "accounts"}}
    assert seen == [{"v": 1, "op": "accounts"}]


def test_SeveralRequestsInARowAreAnswered(server):
    name, _seen = server

    for index in range(5):
        assert RemotePipe.SendRequest(name, {"n": index})["echo"] == {"n": index}


def test_NoServerMeansNoReply():
    assert RemotePipe.SendRequest(rf"\\.\pipe\AutomatonWorks.Nobody-{uuid.uuid4().hex}.settings", {"v": 1}) is None


def test_OnlyThisUserAndSystemMayOpenThePipe(server):
    name, _seen = server
    handle = win32file.CreateFile(name, win32con.GENERIC_READ | win32con.READ_CONTROL, 0, None,
                                  win32con.OPEN_EXISTING, 0, None)
    try:
        descriptor = win32security.GetSecurityInfo(handle, win32security.SE_KERNEL_OBJECT,
                                                   win32security.DACL_SECURITY_INFORMATION)
    finally:
        handle.Close()
    dacl = descriptor.GetSecurityDescriptorDacl()

    sids = {str(dacl.GetAce(index)[2]) for index in range(dacl.GetAceCount())}

    assert sids == {str(_CurrentUserSid()), str(SYSTEM_SID)}


def test_TheSecurityDescriptorGrantsNobodyElse():
    sddl = RemotePipe.SecurityDescriptorSddl()

    for everyoneOrNetwork in ["WD", "AU", "NU", "AN", "BU", "BA", "IU"]:
        assert f";;;{everyoneOrNetwork})" not in sddl
    assert sddl.startswith("D:P")


def test_ARemoteClientIsRefused(server):
    name, seen = server
    remoteName = name.replace(r"\\.", r"\\localhost", 1)

    with pytest.raises(pywintypes.error):
        handle = win32file.CreateFile(remoteName, win32con.GENERIC_READ | win32con.GENERIC_WRITE, 0, None,
                                      win32con.OPEN_EXISTING, 0, None)
        try:
            win32file.WriteFile(handle, b'{"v": 1, "op": "accounts"}')
            win32file.ReadFile(handle, RemotePipe.MAX_MESSAGE_BYTES)
        finally:
            handle.Close()
    assert seen == []


def test_AnOversizedRequestIsRefusedUnread(server):
    name, seen = server

    reply = RemotePipe.SendRequest(name, {"padding": "x" * (RemotePipe.MAX_MESSAGE_BYTES + 1)})

    assert reply == {"ok": False, "error": "bad_request", "detail": "too large"}
    assert seen == []


def test_NotJsonIsRefused(server):
    name, seen = server
    handle = win32file.CreateFile(name, win32con.GENERIC_READ | win32con.GENERIC_WRITE, 0, None,
                                  win32con.OPEN_EXISTING, 0, None)
    try:
        win32file.WriteFile(handle, b"\xff not json")
        _result, data = win32file.ReadFile(handle, RemotePipe.MAX_MESSAGE_BYTES)
    finally:
        handle.Close()

    assert b'"bad_request"' in data
    assert seen == []


def test_ASecondServerCannotTakeOverTheName(server):
    name, _seen = server
    squatter = RemotePipe.RemotePipeServer(name, lambda request: {"ok": True, "squatter": True})

    with pytest.raises(pywintypes.error):
        squatter.Start()
    assert "squatter" not in RemotePipe.SendRequest(name, {"v": 1})


def test_ThePipeNameCarriesTheApp():
    assert RemotePipe.PipeName("ZZZ-Automaton") == r"\\.\pipe\AutomatonWorks.ZZZ-Automaton.settings"
    assert os.path.basename(RemotePipe.PipeName("a/b")) != "b.settings"
