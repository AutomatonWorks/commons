"""OverlayIndicators: the small state cells on the status strip's top line, chained after the account name.
A cell with no text takes no room, so the ones after it move left.

  SetToggle(label, getter)  one "label [ON]" (green) / "label [OFF]" (red) cell; getter returns "" to hide, else [on, note]; the note shows after OFF
  build(g, scale)            adds the cells to the strip, at every rebuild
  update(startX)            refreshes every cell from startX on; true when something on screen changed
  MuteCell()                the mute cell {control, text, color}, for OverlayDarken to copy

Cells: XXMI mods, the SetToggle one, and the game's mute state as the volume mixer shows it
(green speaker, red crossed speaker, nothing while the game has no entry in the mixer). Last, only while
Dev or capture_overlay is 1, whether pixel reads and OCR see through the overlay
(green eye) or hit it (the same eye in red under a blocked sign).
"""

from __future__ import annotations

from collections.abc import Callable

from automaton_commons.gui.overlay.OverlayWindow import OverlayCanvas, OverlayWindow
from automaton_commons.utils.diagnostics.DevMode import DevMode
from automaton_commons.utils.launch.ModsToggle import ModsToggle


class OverlayIndicators:
    ICON_FONT = "Segoe MDL2 Assets"
    GLYPH_SPEAKER = chr(0xE767)
    GLYPH_MUTED = chr(0xE74F)
    GLYPH_EYE = chr(0xE890)
    GLYPH_BLOCKED = chr(0xF140)
    BADGE_OFFSET_X = 9
    GAP = 10

    _toggleLabel = ""
    _toggleGetter: Callable[[], object] | None = None
    _cells: list[dict] = []
    _scale = 1

    @classmethod
    def SetToggle(cls, label: str, getter: Callable[[], object]) -> None:
        cls._toggleLabel = label
        cls._toggleGetter = getter

    @classmethod
    def Build(cls, g: OverlayCanvas, scale: float) -> None:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
        cls._scale = scale

        def Px(value: float) -> int:
            return round(value * scale)

        def Font(size: int) -> int:
            return max(8, Px(size))

        cls._cells = [
            cls._Cell(g, Px, 4, Font(9), False, "Segoe UI", 110, cls._Mods),
            cls._Cell(g, Px, 4, Font(9), True, "Segoe UI", 130, cls._Toggle),
            cls._Cell(g, Px, 5, Font(10), False, cls.ICON_FONT, 18, cls._Mute),
            cls._Cell(g, Px, 5, Font(10), False, cls.ICON_FONT, 18, cls._Capture),
        ]
        # Small blocked sign over the bottom right of the capture eye
        g.SetFont(max(5, Px(6)), False, None, cls.ICON_FONT)
        captureCell = cls._cells[3]
        captureCell["badge"] = g.AddText(0, Px(12), Px(10), Px(10), vcenter=True)
        captureCell["badge_text"] = ""
        g.SetFont(Font(9), False, StatusOverlay.COLOR_DIM, "Segoe UI")

    @classmethod
    def MuteCell(cls) -> dict:
        return cls._cells[2]

    @staticmethod
    def _Cell(g: OverlayCanvas, px, y: int, size: int, bold: bool, fontName: str, width: int, read) -> dict:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
        g.SetFont(size, bold, StatusOverlay.COLOR_DIM, fontName)
        control = g.AddText(0, px(y), px(width), px(16), vcenter=True)
        return {"control": control, "read": read, "color": "", "text": "", "x": -1}

    @classmethod
    def Update(cls, startX: int) -> bool:
        changed = False
        x = startX
        for cell in cls._cells:
            state = cell["read"]()
            if cls._Apply(cell, state):
                changed = True
            if state["text"] == "":
                continue
            textWidth = OverlayWindow.TextWidth(cell["control"], state["text"])
            if x != cell["x"]:
                cell["x"] = x
                cell["control"].Move(x)
                if "badge" in cell:
                    cell["badge"].Move(x + round(cls.BADGE_OFFSET_X * cls._scale))
                changed = True
            x += textWidth + round(cls.GAP * cls._scale)
        return changed

    @staticmethod
    def _Apply(cell: dict, state: dict) -> bool:
        """The color, badge and text half of update() for one cell; true when one of them changed."""
        changed = False
        if state["color"] != cell["color"]:
            cell["color"] = state["color"]
            cell["control"].SetColor(state["color"])
            if "badge" in cell:
                cell["badge"].SetColor(state["color"])
            changed = True
        if ("badge" in cell) and (state["badge"] != cell["badge_text"]):
            cell["badge_text"] = state["badge"]
            cell["badge"].value = state["badge"]
            changed = True
        if state["text"] != cell["text"]:
            cell["text"] = state["text"]
            cell["control"].value = state["text"]
            changed = True
        return changed

    @staticmethod
    def _Mods() -> dict:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
        mods = ModsToggle.Status()
        if mods["level"] == "on":
            color = StatusOverlay.COLOR_RUNNING
        elif mods["level"] == "off":
            color = StatusOverlay.COLOR_ERROR
        else:
            color = StatusOverlay.COLOR_DIM
        return {"text": mods["text"], "color": color}

    @classmethod
    def _Toggle(cls) -> dict:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
        state = cls._toggleGetter() if cls._toggleGetter else ""
        if state == "":
            return {"text": "", "color": StatusOverlay.COLOR_DIM}
        isOn = state[0]
        note = f" ({state[1]})" if ((not isOn) and (state[1] != "")) else ""
        return {
            "text": cls._toggleLabel + " [" + ("ON" if isOn else "OFF") + note + "]",
            "color": StatusOverlay.COLOR_RUNNING if isOn else StatusOverlay.COLOR_ERROR,
        }

    @classmethod
    def _Mute(cls) -> dict:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
        from automaton_commons.utils.audio.GameAudio import GameAudio
        muted = GameAudio.Muted()
        if muted == "":
            return {"text": "", "color": StatusOverlay.COLOR_DIM}
        if muted:
            return {"text": cls.GLYPH_MUTED, "color": StatusOverlay.COLOR_ERROR}
        return {"text": cls.GLYPH_SPEAKER, "color": StatusOverlay.COLOR_RUNNING}

    @classmethod
    def _Capture(cls) -> dict:
        from automaton_commons.gui.overlay.StatusOverlay import StatusOverlay
        if not (DevMode.IsEnabledCached() or DevMode.CaptureOverlay()):
            return {"text": "", "color": StatusOverlay.COLOR_DIM, "badge": ""}
        if StatusOverlay.CaptureAllowed() or OverlayWindow.ExcludeFailed(StatusOverlay.ShownWindow()):
            return {"text": cls.GLYPH_EYE, "color": StatusOverlay.COLOR_ERROR, "badge": cls.GLYPH_BLOCKED}
        return {"text": cls.GLYPH_EYE, "color": StatusOverlay.COLOR_RUNNING, "badge": ""}
