from __future__ import annotations

from automaton_commons.gui.overlay.OverlayNotice import OverlayNotice
from automaton_commons.i18n.Locale import Locale
from automaton_commons.utils.calendar.EventCalendar import EventCalendar
from automaton_commons.utils.config.IniValidator import IniValidator
from automaton_commons.utils.config.SettingsCache import SettingsCache
from automaton_commons.utils.diagnostics.Logger import Logger, LogLevel
from automaton_commons.utils.storage import FileHelper as FileHelperModule

# @host: the game's conf file path, assigned by the game's main.
CONF_FILE = None
# @host: the calendar's bounty ids the game has a reminder text for (Locale id reminder.bounty.<id>), in display order.
BOUNTY_IDS = None
# @host, optional: () -> bool, True once today's bounty bonus was farmed; its lines are then left out.
BOUNTY_FARMED = None


class Reminder:

    @classmethod
    def CheckReminders(cls) -> str:
        Logger.Log("Checking CheckReminders!", LogLevel.DEBUG)

        reminderOption = IniValidator.ValidateBool(
            SettingsCache.Read(CONF_FILE, FileHelperModule.Ini.Config.Section.EVENT_REMINDERS, "pre_combat_reminder", 1))
        if not reminderOption:
            return ""

        calendar = EventCalendar.Load()
        if calendar is None:
            return ""

        out = ""
        for textId in cls._ActiveTextIds(calendar):
            msg = Locale.Get(textId)
            Logger.Log("Event Ongoing: " + msg, LogLevel.DEBUG)
            out += OverlayNotice.ARROW + " " + msg + "\n"

        if out != "":
            return Locale.Get("reminder.header") + "\n\n" + out
        return ""

    @staticmethod
    def _ActiveTextIds(calendar: dict) -> list[str]:
        textIds = []
        bounties = {event.get("id"): event for event in EventCalendar.Events(calendar, "bounties")}
        if (BOUNTY_FARMED is not None) and BOUNTY_FARMED():
            bounties = {}
        for bountyID in BOUNTY_IDS:
            if (bountyID in bounties) and EventCalendar.IsActive(bounties[bountyID]):
                textIds.append("reminder.bounty." + bountyID)
        if EventCalendar.IsNewPatchWindow(calendar):
            textIds.append("reminder.new_patch")
        return textIds

    @staticmethod
    def ShowReminders() -> None:
        from automaton_commons.gui.GuiBridge import GuiBridge

        Logger.Log("Showing CheckReminders!", LogLevel.DEBUG)

        out = Reminder.CheckReminders()
        if out != "":
            GuiBridge.Alert(out, Locale.Get("reminder.title"))
