"""RememberedSize: the window size a Unity game stored for itself, which it opens with when no size is sent.
Unity keeps it in the registry under the company and product named in <exe>_Data\\app.info.
"""

from __future__ import annotations

import ntpath
import winreg

from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.storage import FileHelper as FileHelperModule
from automaton_commons.utils.storage.FileHelper import FileHelper

# Unity appends a hash of the name, the same in every game
WIDTH_VALUE = "Screenmanager Resolution Width_h182942802"
HEIGHT_VALUE = "Screenmanager Resolution Height_h2627697771"


# None when the game is not found or never stored a size.
def RememberedSize() -> tuple[int, int] | None:
    gameExe = str(SettingsCache.Read(FileHelper.GetConfFileLocation(), FileHelperModule.Ini.Config.Section.GENERAL, "game_exe", ""))
    try:
        with open(ntpath.splitext(gameExe)[0] + "_Data\\app.info", encoding="utf-8-sig") as file:
            company, product = file.read().splitlines()[:2]
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"Software\\{company}\\{product}") as key:
            return winreg.QueryValueEx(key, WIDTH_VALUE)[0], winreg.QueryValueEx(key, HEIGHT_VALUE)[0]
    except (OSError, ValueError):
        return None
