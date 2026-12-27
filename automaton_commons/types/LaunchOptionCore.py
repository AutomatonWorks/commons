"""LaunchOptionCore: what every game's LaunchOption does with its BUTTONS dict.
Per game: key -> {label, tip, needsStage?, endsInGame?, lock?, lockSetting?, notWorking?}, in launch menu order (@host BUTTONS).
  key         the mode's identity: what the conf's launchMode, remoteLaunch and the manifest carry.
              Renaming one needs a conf migration, like renaming a setting
  needsStage  the mode farms a stage that has to be picked first
  endsInGame  the mode leaves the player in the game, closing it afterwards defeats it
  lock        the lock id the mode checks before it starts (the manager warns before running it, see RemoteLocks)
  lockSetting the account setting that turns that check on, when the mode only checks its lock while it is on
  notWorking  the mode is not finished yet, its launch menu button is red
"""

from __future__ import annotations


def _TipText(tip) -> str:
    return tip() if callable(tip) else tip


class LaunchOptionCore:
    # Opens the launch menu instead of running a mode; the generated conf starts with it.
    LAUNCH_GUI = "launch_menu"
    BUTTONS: dict[str, dict] = {}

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

    # [[key, label], ...] for an IniEditor ChoiceSetting (config launchMode).
    @classmethod
    def Choices(cls) -> list[list]:
        out = []
        for key, btn in cls.BUTTONS.items():
            out.append([key, btn["label"]])
        return out

    # The launch mode a conf or remote value names, or "" when it names none.
    @classmethod
    def Resolve(cls, mode) -> str:
        text = str(mode).strip()
        if (text == cls.LAUNCH_GUI) or (text in cls.BUTTONS):
            return text
        return ""

    @classmethod
    def NeedsStage(cls, key) -> bool:
        return (key in cls.BUTTONS) and bool(cls.BUTTONS[key].get("needsStage", False))

    # The "launch_modes" list of the manifest Ultra-Automaton reads.
    @classmethod
    def ManifestJson(cls) -> list[dict]:
        modes = []
        for key, btn in cls.BUTTONS.items():
            modes.append({
                "key": key, "label": btn["label"],
                "needs_stage": cls.NeedsStage(key), "ends_in_game": bool(btn.get("endsInGame", False)),
            })
        return modes
