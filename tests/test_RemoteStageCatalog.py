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
    @classmethod
    def GetInstance(cls):
        return cls

    @staticmethod
    def GetAll():
        return [BOSS]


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
