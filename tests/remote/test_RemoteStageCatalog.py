import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("commons runtime is Windows-only", allow_module_level=True)

from automaton_commons.gui import ConfigPayloadCore  # noqa: E402
from automaton_commons.remote import RemoteSchema  # noqa: E402

BOSS = SimpleNamespace(id=2, name="Boss")
STAGES = {
    "Dragon": SimpleNamespace(id=5, image="Boss-005"),
    "Slime": SimpleNamespace(id=6),
}


class _Types:
    presetAllowed = True

    @classmethod
    def GetInstance(cls):
        return cls

    @staticmethod
    def GetAll():
        return [BOSS]

    @staticmethod
    def PresetAllowed(typeID):
        return _Types.presetAllowed


class _Stages:
    @classmethod
    def GetInstance(cls):
        return cls

    @staticmethod
    def GetAllNamesByTypeID(typeID):
        return list(STAGES)

    @staticmethod
    def GetByNameAndType(name, typeID):
        return STAGES[name]


def test_AStageCarriesItsImageKeyOnlyWhenItHasOne(monkeypatch):
    monkeypatch.setattr(ConfigPayloadCore, "StageTypeDatabase", _Types)
    monkeypatch.setattr(ConfigPayloadCore, "StageDatabase", _Stages)

    assert RemoteSchema.StageCatalog() == {"types": [{"id": 2, "name": "Boss", "stages": [
        {"id": 5, "name": "Dragon", "image": "Boss-005"},
        {"id": 6, "name": "Slime"},
    ]}]}


def test_ATypeThePresetCannotFarmSaysSo(monkeypatch):
    monkeypatch.setattr(_Types, "presetAllowed", False)
    monkeypatch.setattr(ConfigPayloadCore, "StageTypeDatabase", _Types)
    monkeypatch.setattr(ConfigPayloadCore, "StageDatabase", _Stages)

    assert RemoteSchema.StageCatalog()["types"][0]["preset_allowed"] is False


def test_ATypeWithQuickFarmSaysSo(monkeypatch):
    monkeypatch.setattr(_Types, "GetAll", staticmethod(lambda: [SimpleNamespace(id=2, name="Boss", quickFarm=True)]))
    monkeypatch.setattr(ConfigPayloadCore, "StageTypeDatabase", _Types)
    monkeypatch.setattr(ConfigPayloadCore, "StageDatabase", _Stages)

    assert RemoteSchema.StageCatalog()["types"][0]["quick_farm"] is True
