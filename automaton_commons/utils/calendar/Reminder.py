from __future__ import annotations

import time

from automaton_commons.gui.overlay.NoticeCard import NoticeEvent
from automaton_commons.gui.overlay.OverlayNotice import OverlayNotice
from automaton_commons.i18n.Locale import Locale
from automaton_commons.utils.calendar.EventCalendar import DAY_SECONDS, EventCalendar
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

HOUR_SECONDS = 3600


class Reminder:

    @classmethod
    def CheckReminders(cls) -> str:
        Logger.Log("Checking CheckReminders!", LogLevel.DEBUG)

        out = ""
        for textId, _bounty in cls._Active():
            msg = Locale.Get(textId)
            Logger.Log("Event Ongoing: " + msg, LogLevel.DEBUG)
            out += OverlayNotice.ARROW + " " + msg + "\n"

        if out != "":
            return Locale.Get("reminder.header") + "\n\n" + out
        return ""

    # The same reminders as rows of a notice card
    @classmethod
    def CardEvents(cls) -> tuple[NoticeEvent, ...]:
        rows = []
        for textId, bounty in cls._Active():
            text = Locale.Get(textId)
            Logger.Log("Event Ongoing: " + text, LogLevel.DEBUG)
            if bounty is None:
                rows.append(NoticeEvent(text, warning=True))
                continue
            multiplier = bounty.get("multiplier", 0)
            badge = f"x{multiplier}" if (multiplier > 0) else ""
            rows.append(NoticeEvent(text, badge, cls._EndsIn(EventCalendar.ResolveEndpoint(bounty["end"]))))
        return tuple(rows)

    @staticmethod
    def _EndsIn(end: int) -> str:
        left = end - int(time.time())
        unit, count = ("day", left // DAY_SECONDS) if (left >= DAY_SECONDS) else ("hour", max(1, left // HOUR_SECONDS))
        plural = "" if (count == 1) else "s"
        return Locale.Get(f"notice_card.ends_in_{unit}{plural}").replace("{n}", str(count))

    # (Locale id, its bounty in the calendar, None for the new patch) of everything to remind of, nothing while reminders are off
    @classmethod
    def _Active(cls) -> list[tuple[str, dict | None]]:
        reminderOption = IniValidator.ValidateBool(
            SettingsCache.Read(CONF_FILE, FileHelperModule.Ini.Config.Section.EVENT_REMINDERS, "pre_combat_reminder", 1))
        if not reminderOption:
            return []

        calendar = EventCalendar.Load()
        if calendar is None:
            return []

        active = []
        bounties = {event.get("id"): event for event in EventCalendar.Events(calendar, "bounties")}
        if (BOUNTY_FARMED is not None) and BOUNTY_FARMED():
            bounties = {}
        for bountyID in BOUNTY_IDS:
            if (bountyID in bounties) and EventCalendar.IsActive(bounties[bountyID]):
                active.append(("reminder.bounty." + bountyID, bounties[bountyID]))
        if EventCalendar.IsNewPatchWindow(calendar):
            active.append(("reminder.new_patch", None))
        return active

    @staticmethod
    def ShowReminders() -> None:
        from automaton_commons.gui.GuiBridge import GuiBridge

        Logger.Log("Showing CheckReminders!", LogLevel.DEBUG)

        out = Reminder.CheckReminders()
        if out != "":
            GuiBridge.Alert(out, Locale.Get("reminder.title"))
