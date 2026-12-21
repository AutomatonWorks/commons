from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF

from automaton_commons.gui.keyhints.KeyCapFonts import KeyCapFonts


def _Round(value: float) -> int:
    """AHK Round: halves go away from zero."""
    return int(value + 0.5) if (value >= 0) else -int(-value + 0.5)


def _Color(argb: int) -> QColor:
    return QColor.fromRgba(argb & 0xFFFFFFFF)


# hint: {"rows": [[{"key", "label", "arrow"?}, ...], ...], "at": PixelDef, "style": KeyCapStyle, "endArrows"?: True}
class KeyCapPainter:
    LABEL_BAND = 0.64
    ARROW_CENTER = 0.74
    CHEVRON_HALF_WIDTH = 0.5
    CHEVRON_HALF_HEIGHT = 0.25
    CHEVRON_STROKE = 0.22
    ARROW_UP = [[0, -0.5], [0.5, 0], [0.18, 0], [0.18, 0.5], [-0.18, 0.5], [-0.18, 0], [-0.5, 0]]

    @classmethod
    def Measure(cls, hint: dict, scale: float) -> list[int]:
        layout = cls._Layout(hint, scale)
        return [layout["width"], layout["height"]]

    @classmethod
    def paint(cls, hint: dict, scale: float, pressedKey: str = "") -> QImage:
        """The hint drawn in physical pixels on a transparent image, the window's whole content."""
        layout = cls._Layout(hint, scale)
        image = QImage(layout["width"], layout["height"], QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        gfx = QPainter(image)
        gfx.setRenderHint(QPainter.RenderHint.Antialiasing)
        gfx.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        tools = cls._CreateTools(hint["style"], scale)
        pressedTools = cls._CreateTools(hint["style"].AsPressed(), scale) if (pressedKey != "") else None
        for placed in layout["caps"]:
            isPressed = (pressedTools is not None) and (placed["keyCap"]["key"] == pressedKey)
            cls._DrawCap(gfx, pressedTools if isPressed else tools, layout["cap"], placed)
        cls._DrawEndArrows(gfx, tools, layout)
        gfx.end()
        return image

    @staticmethod
    def _Layout(hint: dict, scale: float) -> dict:
        style = hint["style"]
        cap = _Round(style.size * scale)
        gap = _Round(style.gap * scale)
        widest = 0
        for row in hint["rows"]:
            widest = max(widest, len(row))
        # endArrows: a small arrow above the first row and below the last, outside the caps.
        arrowBand = (_Round(style.arrowSize * scale) + gap) if ("endArrows" in hint) else 0
        width = (widest * cap) + ((widest - 1) * gap)
        height = (len(hint["rows"]) * cap) + ((len(hint["rows"]) - 1) * gap) + (2 * arrowBand)
        caps = []
        for rowIndex, row in enumerate(hint["rows"]):
            rowWidth = (len(row) * cap) + ((len(row) - 1) * gap)
            for keyIndex, keyCap in enumerate(row):
                x = ((width - rowWidth) // 2) + (keyIndex * (cap + gap))
                y = arrowBand + (rowIndex * (cap + gap))
                caps.append({"x": x, "y": y, "keyCap": keyCap})
        return {"width": width, "height": height, "cap": cap, "caps": caps, "arrowBand": arrowBand}

    @classmethod
    def _DrawEndArrows(cls, gfx: QPainter, tools: dict, layout: dict) -> None:
        if layout["arrowBand"] == 0:
            return
        centerX = layout["width"] / 2
        cls._DrawChevron(gfx, tools, -1, centerX, layout["arrowBand"] / 2)
        cls._DrawChevron(gfx, tools, 1, centerX, layout["height"] - (layout["arrowBand"] / 2))

    # A thin ^ (direction -1) or v (direction 1), as wide as arrowSize.
    @classmethod
    def _DrawChevron(cls, gfx: QPainter, tools: dict, direction: int, centerX: float, centerY: float) -> None:
        half = tools["arrowSize"] * cls.CHEVRON_HALF_WIDTH
        depth = tools["arrowSize"] * cls.CHEVRON_HALF_HEIGHT
        points = QPolygonF([QPointF(centerX - half, centerY - (direction * depth)),
                            QPointF(centerX, centerY + (direction * depth)),
                            QPointF(centerX + half, centerY - (direction * depth))])
        gfx.setPen(tools["arrowPen"])
        gfx.setBrush(Qt.BrushStyle.NoBrush)
        gfx.drawPolyline(points)

    @classmethod
    def _DrawCap(cls, gfx: QPainter, tools: dict, cap: int, placed: dict) -> None:
        cls._DrawBody(gfx, tools, cap, placed["x"], placed["y"])
        cls._DrawLegend(gfx, tools, cap, placed["x"], placed["y"], placed["keyCap"])

    @classmethod
    def _DrawBody(cls, gfx: QPainter, tools: dict, cap: int, x: int, y: int) -> None:
        fillInset = tools["fillInset"]
        fillSize = cap - (2 * fillInset)
        gfx.setPen(Qt.PenStyle.NoPen)
        gfx.setBrush(tools["fill"])
        if tools["shape"] == "circle":
            gfx.drawEllipse(QRectF(x + fillInset, y + fillInset, fillSize, fillSize))
        else:
            gfx.drawPath(cls._RoundedPath(x + fillInset, y + fillInset, fillSize, max(1, tools["radius"] - fillInset)))
        if tools["ring"] is not None:
            inset = tools["ringWidth"] / 2
            gfx.setPen(tools["ring"])
            gfx.setBrush(Qt.BrushStyle.NoBrush)
            if tools["shape"] == "circle":
                gfx.drawEllipse(QRectF(x + inset, y + inset, cap - tools["ringWidth"], cap - tools["ringWidth"]))
            else:
                gfx.drawPath(cls._RoundedPath(x + inset, y + inset, cap - tools["ringWidth"], tools["radius"]))
        if tools["accent"] is not None:
            gfx.fillRect(QRectF(x + tools["radius"], y + cap - tools["accentHeight"], cap - (2 * tools["radius"]),
                                tools["accentHeight"]), tools["accent"])

    @classmethod
    def _DrawLegend(cls, gfx: QPainter, tools: dict, cap: int, x: int, y: int, keyCap: dict) -> None:
        if "arrow" not in keyCap:
            cls._DrawText(gfx, keyCap["label"], tools, x + tools["textShiftX"], y + tools["textShiftY"], cap, cap)
            return
        cls._DrawText(gfx, keyCap["label"], tools, x + tools["textShiftX"], y + tools["textShiftY"], cap,
                       cap * cls.LABEL_BAND)
        cls._DrawArrow(gfx, tools["arrow"], keyCap["arrow"], x + (cap / 2), y + (cap * cls.ARROW_CENTER),
                        tools["arrowSize"])

    @classmethod
    def _DrawArrow(cls, gfx: QPainter, brush: QBrush, direction: str, centerX: float, centerY: float,
                    size: float) -> None:
        points = QPolygonF()
        for point in cls.ARROW_UP:
            rotated = cls._Rotate(point[0], point[1], direction)
            points.append(QPointF(centerX + (rotated[0] * size), centerY + (rotated[1] * size)))
        gfx.setPen(Qt.PenStyle.NoPen)
        gfx.setBrush(brush)
        gfx.drawPolygon(points, Qt.FillRule.OddEvenFill)

    @staticmethod
    def _Rotate(x: float, y: float, direction: str) -> list[float]:
        if direction == "right":
            return [-y, x]
        if direction == "down":
            return [-x, -y]
        if direction == "left":
            return [y, -x]
        return [x, y]

    @staticmethod
    def _DrawText(gfx: QPainter, text: str, tools: dict, x: float, y: float, width: float, height: float) -> None:
        gfx.setFont(tools["font"])
        gfx.setPen(tools["text"])
        gfx.drawText(QRectF(x, y, width, height), Qt.AlignmentFlag.AlignCenter, text)

    @staticmethod
    def _RoundedPath(x: float, y: float, size: float, radius: float) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(QRectF(x, y, size, size), radius, radius)
        return path

    @classmethod
    def _CreateTools(cls, style, scale: float) -> dict:
        tools = {
            "shape": style.shape,
            "radius": _Round(style.cornerRadius * scale),
            "fillInset": _Round(style.fillInset * scale),
            "ringWidth": max(1, _Round(style.ringWidth * scale)),
            "accentHeight": max(2, _Round(style.accentHeight * scale)),
            "fill": QBrush(_Color(style.fill)),
            "text": _Color(style.text),
            "arrow": QBrush(_Color(style.arrowColor)),
            "arrowSize": style.arrowSize * scale,
            "textShiftX": style.textShiftX * style.size * scale,
            "textShiftY": style.textShiftY * style.size * scale,
            "accent": QBrush(_Color(style.accent)) if style.accent else None,
            "ring": None,
            "font": KeyCapFonts.Create(style.font, style.fontFile, style.fontStyle, style.fontSize * scale),
        }
        if style.ring and style.ringWidth:
            tools["ring"] = QPen(_Color(style.ring), tools["ringWidth"])
        arrowPen = QPen(_Color(style.arrowColor), max(1, tools["arrowSize"] * cls.CHEVRON_STROKE))
        arrowPen.setCapStyle(Qt.PenCapStyle.RoundCap)
        arrowPen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        tools["arrowPen"] = arrowPen
        return tools
