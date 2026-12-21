import os

from PySide6.QtGui import QFont, QFontDatabase


# Falls back to Segoe UI so a moved game install never breaks the hints.
class KeyCapFonts:
    FALLBACK = "Segoe UI"
    STYLE_BOLD = 1
    STYLE_ITALIC = 2
    STYLE_UNDERLINE = 4
    STYLE_STRIKEOUT = 8

    _collections: dict[str, list[str]] = {}

    @classmethod
    def Create(cls, name: str, file: str, fontStyle: int, pixels: float) -> QFont:
        font = QFont(cls._Family(name, file))
        font.setPixelSize(max(1, round(pixels)))
        font.setBold(bool(fontStyle & cls.STYLE_BOLD))
        font.setItalic(bool(fontStyle & cls.STYLE_ITALIC))
        font.setUnderline(bool(fontStyle & cls.STYLE_UNDERLINE))
        font.setStrikeOut(bool(fontStyle & cls.STYLE_STRIKEOUT))
        return font

    @classmethod
    def _Family(cls, name: str, file: str) -> str:
        families = cls._Collection(file)
        if families is None:
            families = QFontDatabase.families()
        return name if (name in families) else cls.FALLBACK

    @classmethod
    def _Collection(cls, file: str) -> list[str] | None:
        if (file == "") or not os.path.exists(file):
            return None
        if file not in cls._collections:
            fontId = QFontDatabase.addApplicationFont(file)
            cls._collections[file] = QFontDatabase.applicationFontFamilies(fontId) if (fontId >= 0) else []
        return cls._collections[file]
