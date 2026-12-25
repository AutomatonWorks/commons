import hashlib
import io
import sys
import zipfile

import pytest

from automaton_commons.pathfinding import VisionPack as Module
from automaton_commons.pathfinding.VisionPack import LazyLibrary, PackFile, VisionPack

MODEL_BYTES = b"the model"


def _Wheel() -> bytes:
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        archive.writestr("packedlibrary/__init__.py", "ANSWER = 42\n")
    return packed.getvalue()


def _File(name: str, content: bytes) -> PackFile:
    return PackFile(name, f"https://example.invalid/{name}", len(content), hashlib.sha256(content).hexdigest())


@pytest.fixture
def pack(tmp_path, monkeypatch):
    """A tiny pack; the value is the opener, which records what was asked for."""
    wheel = _Wheel()
    content = {"model": MODEL_BYTES, "wheel": wheel}
    monkeypatch.setattr(Module.FileHelperModule.FileHelper, "dataDir", str(tmp_path))
    monkeypatch.setattr(Module, "MODEL", _File("model", MODEL_BYTES))
    monkeypatch.setattr(Module, "WHEELS", (_File("wheel", wheel),))
    monkeypatch.setattr(Module.Logger, "Log", classmethod(lambda cls, message, level=None: None))
    monkeypatch.setattr(sys, "path", list(sys.path))
    asked = []

    def OpenUrl(url: str):
        asked.append(url)
        return io.BytesIO(content[url.rsplit("/", 1)[1]])

    OpenUrl.asked, OpenUrl.content = asked, content
    yield OpenUrl
    sys.modules.pop("packedlibrary", None)


def test_ThePackIsDownloadedOnceAndItsLibrariesCanBeImported(pack, tmp_path):
    assert not VisionPack.IsReady()
    VisionPack.Ensure(pack)
    VisionPack.Ensure(pack)
    assert len(pack.asked) == 2
    assert VisionPack.IsReady()
    assert VisionPack.ModelPath().read_bytes() == MODEL_BYTES
    assert VisionPack.Folder().parent == tmp_path / "lib"
    assert LazyLibrary("packedlibrary").ANSWER == 42


def test_AFileWithAnotherChecksumIsRefused(pack):
    pack.content["model"] = b"tampered!"
    with pytest.raises(ValueError):
        VisionPack.Ensure(pack)
    assert not VisionPack.IsReady()
    assert not VisionPack.ModelPath().exists()


def test_ACutDownloadStartsOver(pack):
    pack.content["model"] = MODEL_BYTES[:3]
    with pytest.raises(ValueError):
        VisionPack.Ensure(pack)
    pack.content["model"] = MODEL_BYTES
    VisionPack.Ensure(pack)
    assert VisionPack.IsReady()


def test_ANewPackRemovesOlderOnesAndNothingElse(pack, tmp_path):
    (tmp_path / "lib" / "vision-0").mkdir(parents=True)
    (tmp_path / "lib" / "other").mkdir()
    VisionPack.Ensure(pack)
    assert sorted(path.name for path in (tmp_path / "lib").iterdir()) == ["other", Module.PACK]


def test_ALazyLibraryIsNotImportedUntilUsed():
    library = LazyLibrary("not_a_library_anywhere")
    with pytest.raises(ModuleNotFoundError):
        _ = library.anything
