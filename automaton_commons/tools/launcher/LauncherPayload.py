"""Packs a game's files into the payload the native launcher unpacks (the layouts are in Launcher.h)."""

from __future__ import annotations

import ctypes
import hashlib
import os
import struct
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from pathlib import Path, PureWindowsPath
from typing import NamedTuple

MAGIC = b"AWPACK1\0"
HEADER = struct.Struct("<8sIII32s128s")
FILE = struct.Struct("<QII32sII")
APP_NAME_CHARS = 64
COMPRESS_ALGORITHM_LZMS = 5


class PackedFile(NamedTuple):
    name: str
    digest: bytes
    size: int
    packed: bytes


def _Cabinet():
    cabinet = ctypes.WinDLL("cabinet", use_last_error=True)
    cabinet.CreateCompressor.argtypes = [wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.HANDLE)]
    cabinet.Compress.argtypes = [wintypes.HANDLE, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
                                 ctypes.POINTER(ctypes.c_size_t)]
    cabinet.CloseCompressor.argtypes = [wintypes.HANDLE]
    return cabinet


def Compressed(data: bytes) -> bytes:
    """LZMS, which Windows unpacks by itself; the data as it is when that is not smaller."""
    if not data:
        return data
    cabinet = _Cabinet()
    handle = wintypes.HANDLE()
    if not cabinet.CreateCompressor(COMPRESS_ALGORITHM_LZMS, None, ctypes.byref(handle)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        # a result that does not fit in one byte less than the data is not worth unpacking
        packed = ctypes.create_string_buffer(len(data))
        written = ctypes.c_size_t()
        if not cabinet.Compress(handle, data, len(data), packed, len(data) - 1, ctypes.byref(written)):
            return data
        return packed.raw[:written.value]
    finally:
        cabinet.CloseCompressor(handle)


def _CheckedName(name: str) -> str:
    path = PureWindowsPath(name)
    if path.anchor or (".." in path.parts) or (not path.parts):
        raise ValueError(f"{name!r} would be unpacked outside the app's folder")
    return str(path)


def _Pack(entry: tuple[str, Path]) -> PackedFile:
    name, source = entry
    data = source.read_bytes()
    return PackedFile(_CheckedName(name), hashlib.sha256(data).digest(), len(data), Compressed(data))


def _Identity(files: list[PackedFile], boot: bytes) -> bytes:
    identity = hashlib.sha256(boot)
    for file in files:
        identity.update(file.name.encode("utf-16-le") + b"\0\0" + file.digest)
    return identity.digest()


def BuildPayload(app: str, sources: list[tuple[str, Path]], boot: bytes) -> bytes:
    """`sources` holds (path inside the app's folder, file to read)."""
    if len(app) >= APP_NAME_CHARS:
        raise ValueError(f"{app!r} is too long a name for the launcher")
    with ThreadPoolExecutor(max_workers=os.cpu_count()) as pool:
        files = sorted(pool.map(_Pack, sources))
    names = [file.name.encode("utf-16-le") + b"\0\0" for file in files]
    nameStart = HEADER.size + (FILE.size * len(files))
    bootOffset = nameStart + sum(len(name) for name in names)
    dataOffset = bootOffset + len(boot)
    table = []
    data = []
    offsets: dict[bytes, int] = {}
    nameOffset = nameStart
    for file, name in zip(files, names, strict=True):
        repeated = file.digest in offsets
        if not repeated:
            offsets[file.digest] = dataOffset
            data.append(file.packed)
            dataOffset += len(file.packed)
        table.append(FILE.pack(offsets[file.digest], len(file.packed), file.size, file.digest, nameOffset, repeated))
        nameOffset += len(name)
    header = HEADER.pack(MAGIC, len(files), bootOffset, len(boot), _Identity(files, boot), app.encode("utf-16-le"))
    return b"".join([header, *table, *names, boot, *data])
