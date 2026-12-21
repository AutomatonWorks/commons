"""RemotePipe: the named pipe the running app answers remote settings requests on, and its client.

Only this machine and this Windows user get in: the pipe refuses remote clients, its access list names
only the user and SYSTEM, and its medium integrity label lets the unelevated client talk to the elevated
app. It is created as the first and only instance of its name, so nothing can answer in its place.
One JSON request per connection, one JSON reply.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Callable

import pywintypes
import win32api
import win32con
import win32file
import win32pipe
import win32security

from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel

MAX_MESSAGE_BYTES = 64 * 1024
CONNECT_TIMEOUT_MS = 5000
PIPE_REJECT_REMOTE_CLIENTS = 0x00000008
FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00080000
ERROR_FILE_NOT_FOUND = 2
ERROR_PIPE_BUSY = 231
ERROR_MORE_DATA = 234
ERROR_PIPE_CONNECTED = 535
SYSTEM_SID = "SY"


def PipeName(appName: str) -> str:
    return rf"\\.\pipe\AutomatonWorks.{re.sub(r'[^A-Za-z0-9._-]', '_', appName)}.remote"


def _CurrentUserSid() -> str:
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    return win32security.ConvertSidToStringSid(win32security.GetTokenInformation(token, win32security.TokenUser)[0])


# Full access for SYSTEM and this user only, no inherited entries; medium label so the unelevated client may write.
def SecurityDescriptorSddl() -> str:
    return f"D:P(A;;GA;;;{SYSTEM_SID})(A;;GA;;;{_CurrentUserSid()})S:(ML;;NW;;;ME)"


def _Reply(error: str, detail: str) -> dict:
    return {"ok": False, "error": error, "detail": detail}


def _ReadMessage(handle) -> bytes | None:
    """The whole message, or None when it is longer than MAX_MESSAGE_BYTES (the rest is read and dropped)."""
    result, data = win32file.ReadFile(handle, MAX_MESSAGE_BYTES)
    if result != ERROR_MORE_DATA:
        return bytes(data)
    while result == ERROR_MORE_DATA:
        result, _rest = win32file.ReadFile(handle, MAX_MESSAGE_BYTES)
    return None


class RemotePipeServer:
    def __init__(self, name: str, handler: Callable[[object], dict]) -> None:
        self.name = name
        self.handler = handler
        self._handle = None
        self._stopping = False
        self._thread: threading.Thread | None = None

    # Raises pywintypes.error (an OSError) when the name is already taken.
    def Start(self) -> None:
        attributes = win32security.SECURITY_ATTRIBUTES()
        attributes.SECURITY_DESCRIPTOR = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
            SecurityDescriptorSddl(), win32security.SDDL_REVISION_1)
        self._handle = win32pipe.CreateNamedPipe(
            self.name,
            win32pipe.PIPE_ACCESS_DUPLEX | FILE_FLAG_FIRST_PIPE_INSTANCE,
            win32pipe.PIPE_TYPE_MESSAGE | win32pipe.PIPE_READMODE_MESSAGE | win32pipe.PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
            1, MAX_MESSAGE_BYTES, MAX_MESSAGE_BYTES, 0, attributes)
        self._thread = threading.Thread(target=self._Serve, name="remote-pipe", daemon=True)
        self._thread.start()

    def Stop(self) -> None:
        self._stopping = True
        # wakes the thread out of its wait for a client
        try:
            win32file.CreateFile(self.name, win32con.GENERIC_READ, 0, None, win32con.OPEN_EXISTING, 0, None).Close()
        except pywintypes.error:
            pass
        self._thread.join()
        self._handle.Close()

    def _Serve(self) -> None:
        while not self._stopping:
            try:
                win32pipe.ConnectNamedPipe(self._handle, None)
            except pywintypes.error as error:
                if error.winerror != ERROR_PIPE_CONNECTED:
                    Logger.Log(f"Remote settings pipe: {error}", LogLevel.WARN)
                    continue
            if not self._stopping:
                self._Answer()
            win32pipe.DisconnectNamedPipe(self._handle)

    def _Answer(self) -> None:
        try:
            message = _ReadMessage(self._handle)
            reply = self._Handle(message)
            win32file.WriteFile(self._handle, json.dumps(reply, ensure_ascii=False).encode("utf-8"))
            win32file.FlushFileBuffers(self._handle)
        except pywintypes.error as error:
            Logger.Log(f"Remote settings pipe: the client left ({error})", LogLevel.DEBUG)

    def _Handle(self, message: bytes | None) -> dict:
        if message is None:
            return _Reply("bad_request", "too large")
        try:
            request = json.loads(message.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return _Reply("bad_request", "not json")
        try:
            return self.handler(request)
        except Exception as error:
            Logger.LogException(error)
            return _Reply("internal", type(error).__name__)


# The reply of the app answering on `name`, or None when no app answers there.
def SendRequest(name: str, request: dict, timeoutMs: int = CONNECT_TIMEOUT_MS) -> dict | None:
    handle = _Connect(name, timeoutMs)
    if handle is None:
        return None
    try:
        win32pipe.SetNamedPipeHandleState(handle, win32pipe.PIPE_READMODE_MESSAGE, None, None)
        win32file.WriteFile(handle, json.dumps(request, ensure_ascii=False).encode("utf-8"))
        chunks = []
        result = ERROR_MORE_DATA
        while result == ERROR_MORE_DATA:
            result, data = win32file.ReadFile(handle, MAX_MESSAGE_BYTES)
            chunks.append(bytes(data))
        return json.loads(b"".join(chunks).decode("utf-8"))
    finally:
        handle.Close()


def _Connect(name: str, timeoutMs: int):
    try:
        return win32file.CreateFile(name, win32con.GENERIC_READ | win32con.GENERIC_WRITE, 0, None,
                                    win32con.OPEN_EXISTING, 0, None)
    except pywintypes.error as error:
        if error.winerror == ERROR_FILE_NOT_FOUND:
            return None
        if error.winerror != ERROR_PIPE_BUSY:
            raise
    win32pipe.WaitNamedPipe(name, timeoutMs)
    return win32file.CreateFile(name, win32con.GENERIC_READ | win32con.GENERIC_WRITE, 0, None,
                                win32con.OPEN_EXISTING, 0, None)
