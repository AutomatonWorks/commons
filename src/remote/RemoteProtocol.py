"""RemoteProtocol: the request checks and refusals the remote settings and the remote runs share.

Every request is a JSON object {"v": PROTOCOL_VERSION, "op": ..., ...} with exactly the fields its op lists;
every refusal is {"ok": false, "error": <code>, "detail": "..."}.
"""

from __future__ import annotations

import re

PROTOCOL_VERSION = 1
# what a run id, a mode key or a macro id may look like: never a path or a command line
NAME = re.compile(r"[A-Za-z0-9_.-]{1,64}")


class Refused(Exception):
    def __init__(self, error: str, detail: str = "") -> None:
        super().__init__(error)
        self.error = error
        self.detail = detail


def Refusal(error: str, detail: str = "") -> dict:
    return {"ok": False, "error": error, "detail": detail}


# requestFields: op -> (required fields, optional fields)
def CheckRequest(request, requestFields: dict[str, tuple[set[str], set[str]]]) -> str:
    if (not isinstance(request, dict)) or ("v" not in request):
        raise Refused("bad_request", "not a request")
    if request["v"] != PROTOCOL_VERSION:
        raise Refused("unsupported_version", str(PROTOCOL_VERSION))
    op = request.get("op")
    if op not in requestFields:
        raise Refused("bad_request", "unknown op")
    required, optional = requestFields[op]
    fields = set(request)
    if (not required <= fields) or (fields - required - optional):
        raise Refused("bad_request", "fields")
    return op


def CheckName(request: dict, field: str) -> str:
    value = request[field]
    if (not isinstance(value, str)) or (not NAME.fullmatch(value)):
        raise Refused("bad_request", field)
    return value
