"""RemoteProtocol: the request checks and refusals the remote settings and the remote runs share.

Every request is a JSON object {"v": PROTOCOL_VERSION, "op": ..., ...} with exactly the fields its op lists;
every refusal is {"ok": false, "error": <code>, "detail": "..."}.
"""

from __future__ import annotations

import re

PROTOCOL_VERSION = 1
# what a run id, a mode key or a macro id may look like: never a path or a command line
NAME = re.compile(r"[A-Za-z0-9_.-]{1,64}")
# a stage pick: a few named whole numbers, whose meaning is the game's own
PICK_KEY = re.compile(r"[A-Za-z][A-Za-z0-9]{0,31}")
PICK_NUMBER = re.compile(r"-?[0-9]{1,7}")
PICK_MAX_KEYS = 8
PICK_LIMIT = 1_000_000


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


# An optional true/false field, false when absent; 1 and "true" are not a flag.
def CheckFlag(request: dict, field: str) -> bool:
    value = request.get(field, False)
    if not isinstance(value, bool):
        raise Refused("bad_request", field)
    return value


def _IsPickNumber(value) -> bool:
    # bool is an int in Python, and true is not a stage
    return isinstance(value, int) and (not isinstance(value, bool)) and (abs(value) <= PICK_LIMIT)


def CheckPick(value) -> dict[str, int]:
    if (not isinstance(value, dict)) or (not (1 <= len(value) <= PICK_MAX_KEYS)):
        raise Refused("bad_request", "pick")
    for key, number in value.items():
        if (not isinstance(key, str)) or (not PICK_KEY.fullmatch(key)) or (not _IsPickNumber(number)):
            raise Refused("bad_request", "pick")
    return dict(value)


# The command line form of a pick, "typeId=3,stageId=12", with the same checks as the pipe's.
def ParsePick(text: str) -> dict[str, int]:
    pick: dict[str, int] = {}
    for pair in text.split(","):
        key, separator, number = pair.partition("=")
        if (separator == "") or (not PICK_NUMBER.fullmatch(number)) or (key in pick):
            raise Refused("bad_request", "pick")
        pick[key] = int(number)
    return CheckPick(pick)
