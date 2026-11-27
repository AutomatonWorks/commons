"""LaunchOptionCore: what every game's LaunchOption does with its BUTTONS dict.
Per game: id -> {key, label, tip, needsStage?, endsInGame?}, in launch menu order (@host BUTTONS).
  key         stable name Ultra stores and sends, survives renumbering
  needsStage  the mode farms a stage that has to be picked first
  endsInGame  the mode leaves the player in the game, closing it afterwards defeats it
"""

from __future__ import annotations


def _TipText(tip) -> str:
    return tip() if callable(tip) else tip


class LaunchOptionCore:
    BUTTONS: dict[int, dict] = {}

    @classmethod
    def GetLabels(cls) -> list[str]:
        labels = []
        for btn in cls.BUTTONS.values():
            labels.append(btn["label"])
        return labels

    @classmethod
    def GetTips(cls) -> list[str]:
        tips = []
        for btn in cls.BUTTONS.values():
            tips.append(_TipText(btn["tip"]))
        return tips

    # index is 1-based, as in the AHK version
    @classmethod
    def Get(cls, index: int) -> int:
        allIds = []
        for id_ in cls.BUTTONS:
            allIds.append(id_)
        return allIds[index - 1]

    @classmethod
    def Max(cls) -> int:
        max_ = 0
        for id_ in cls.BUTTONS:
            if id_ > max_:
                max_ = id_
        return max_

    # [[id, label], ...] for an IniEditor ChoiceSetting (config launchMode).
    @classmethod
    def Choices(cls) -> list[list]:
        out = []
        for id_, btn in cls.BUTTONS.items():
            out.append([id_, btn["label"]])
        return out

    # A launch mode given by key or number, as its number. Unknown values pass through.
    @classmethod
    def Resolve(cls, mode):
        for id_, btn in cls.BUTTONS.items():
            if (str(btn["key"]).lower() == str(mode).lower()) or (str(id_) == str(mode).strip()):
                return id_
        return mode

    @classmethod
    def NeedsStage(cls, id_) -> bool:
        return (id_ in cls.BUTTONS) and bool(cls.BUTTONS[id_].get("needsStage", False))

    # The "launch_modes" list of the manifest Ultra-Automaton reads.
    @classmethod
    def ManifestJson(cls) -> list[dict]:
        modes = []
        for id_, btn in cls.BUTTONS.items():
            modes.append({
                "key": btn["key"], "id": id_, "label": btn["label"],
                "needs_stage": cls.NeedsStage(id_), "ends_in_game": bool(btn.get("endsInGame", False)),
            })
        return modes
