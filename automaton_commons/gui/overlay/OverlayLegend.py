"""OverlayLegend: the "[Insert] Reset app    [Delete] Exit app" key legends of the status strip, read from
the conf's [HotkeySettings]. A hotkey whose value is "unassigned" or empty drops out of the legend.

  load()        reads the keys, once at startup
  hotkey(id)    the hint's {id, label, name, default}, which the overlay's own hotkeys register from too
  line(ids)     legend for those hint ids, in the order of HINTS
  key(id)       readable key of one hint ("Shift+F10"), "" when unassigned
  PlaceRows(rows, right)
                fills each {control, ids} row and lines up the "]" of every row's last key, the widest row ending at right
"""

from __future__ import annotations

from automaton_commons.gui.overlay.OverlayWindow import OverlayWindow
from automaton_commons.i18n.Locale import Locale
from automaton_commons.utils.config.IniFile import IniRead
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper
from automaton_gui.screens.settings.schema.IniFile import BatchIniReads


class OverlayLegend:
    # label is a Locale id
    HINTS = [
        {"id": "reset", "label": "overlay.legend.reset", "name": "ReloadHK", "default": "Insert"},
        {"id": "kill", "label": "overlay.legend.kill", "name": "ExitHK", "default": "Delete"},
        {"id": "fold", "label": "overlay.legend.fold", "name": "OverlayHK", "default": "End"},
        {"id": "hide", "label": "overlay.legend.hide", "name": "OverlayHideHK", "default": "+F10"},
        {"id": "darken", "label": "overlay.legend.darken", "name": "DarkenScreenHK", "default": "+F11"},
    ]

    _keys: dict[str, str] = {}

    @classmethod
    def Hotkey(cls, id_: str) -> dict:
        for hint in cls.HINTS:
            if hint["id"] == id_:
                return hint
        raise RuntimeError("No overlay hotkey with id: " + id_)

    @classmethod
    @BatchIniReads()
    def Load(cls) -> None:
        confFile = FileHelper.GetConfFileLocation()
        for hint in cls.HINTS:
            raw = str(IniRead(confFile, FileHelperModule.Ini.Config.Section.HOTKEYS, hint["name"], hint["default"]))
            cls._keys[hint["id"]] = "" if ((raw == "") or (raw.lower() == "unassigned")) else cls.FormatKey(raw)

    @classmethod
    def Key(cls, id_: str) -> str:
        return cls._keys[id_]

    @classmethod
    def Line(cls, ids: list[str]) -> str:
        line = ""
        for hint in cls.HINTS:
            key = cls._keys[hint["id"]]
            if (key != "") and (hint["id"] in ids):
                line += ("    " if (line != "") else "") + "[" + key + "] " + Locale.Get(hint["label"])
        return line

    @classmethod
    def PlaceRows(cls, rows: list[dict], right: int) -> None:
        lines = []
        keyWidths = []
        labelWidth = 0
        for row in rows:
            line = cls.Line(row["ids"])
            keyEnd = line.rfind("]") + 1
            lines.append(line)
            keyWidths.append(OverlayWindow.TextWidth(row["control"], line[:keyEnd]))
            labelWidth = max(labelWidth, OverlayWindow.TextWidth(row["control"], line[keyEnd:]))
        bracketX = right - labelWidth
        for index, row in enumerate(rows):
            row["control"].value = lines[index]
            row["control"].Move(bracketX - keyWidths[index], None, keyWidths[index] + labelWidth + 1)

    @staticmethod
    def FormatKey(raw: str) -> str:
        modifierNames = {"^": "Ctrl+", "!": "Alt+", "+": "Shift+", "#": "Win+"}
        key = raw.lstrip("~$*")
        prefix = ""
        while (len(key) > 1) and (key[0] in modifierNames):
            prefix += modifierNames[key[0]]
            key = key[1:]
        return prefix + key
