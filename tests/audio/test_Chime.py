import sys
import wave

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.tools.Compiler import _DataFiles
from automaton_commons.utils.audio import Chime as ChimeModule
from automaton_commons.utils.audio.Chime import Chime


def test_TheSoundIsOneWindowsCanPlay():
    with wave.open(str(Chime.ATTENTION), "rb") as sound:
        assert (sound.getcomptype(), sound.getsampwidth()) == ("NONE", 2)


def test_TheExeCarriesTheSound():
    assert (str(Chime.ATTENTION), "automaton_commons/utils/audio/sounds") in _DataFiles(["automaton_commons"])


def test_APcWithoutSoundDoesNotStopTheMacro(monkeypatch):
    def NoDevice(sound, flags):
        raise RuntimeError("Failed to play sound")

    monkeypatch.setattr(ChimeModule.winsound, "PlaySound", NoDevice)
    Chime.Attention()
