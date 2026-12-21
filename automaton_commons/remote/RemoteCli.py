"""RemoteCli: the one-shot run the manager's agent starts to change settings while the app is closed.

    <exe> --remote-settings <request.json> <reply.json>

The request is one RemoteApi request. When the app is running, the request goes to its pipe;
otherwise this run answers it from the files and exits (settings and locks only: a closed app starts no run). The reply is written aside and moved in, so the
agent never reads half of it. Paths, not stdin: a windowed exe has no console streams.
"""

from __future__ import annotations

import json
import os
import sys

from automaton_commons.remote import RemoteApi, RemotePipe
from automaton_commons.utils.storage import FileHelper as FileHelperModule

ARG = "--remote-settings"
USAGE_EXIT = 2


def IsRun() -> bool:
    return (len(sys.argv) >= 2) and (sys.argv[1].lower() == ARG)


def Run() -> int:
    if len(sys.argv) != 4:
        return USAGE_EXIT
    requestFile, replyFile = sys.argv[2], sys.argv[3]
    request, refusal = _ReadRequest(requestFile)
    reply = refusal if (request is None) else _Answer(request)
    with open(replyFile + ".tmp", "w", encoding="utf-8") as file:
        json.dump(reply, file, ensure_ascii=False)
    os.replace(replyFile + ".tmp", replyFile)
    return 0


# (request, None), or (None, the refusal to reply with)
def _ReadRequest(path: str) -> tuple[dict | None, dict | None]:
    with open(path, "rb") as file:
        data = file.read(RemotePipe.MAX_MESSAGE_BYTES + 1)
    if len(data) > RemotePipe.MAX_MESSAGE_BYTES:
        return None, {"ok": False, "error": "bad_request", "detail": "too large"}
    try:
        request = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None, {"ok": False, "error": "bad_request", "detail": "not json"}
    if not isinstance(request, dict):
        return None, {"ok": False, "error": "bad_request", "detail": "not a request"}
    return request, None


def _Answer(request: dict) -> dict:
    reply = RemotePipe.SendRequest(RemotePipe.PipeName(FileHelperModule.App.name), request)
    if reply is None:
        reply = RemoteApi.HandleClosed(request)
    return reply
