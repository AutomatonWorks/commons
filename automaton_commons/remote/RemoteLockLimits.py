"""RemoteLockLimits: the numbers a lock's rule works with, for the manager. The same ones as in the PC's Locks menu
(GUI LockLimits), with its rules: an invalid saved number is the default, none passes the other of its lock, and a
change releases the lock so that it checks again.
"""

from __future__ import annotations

from automaton_commons.remote.RemoteFields import InvalidValue, SettingField
from automaton_gui.runtime.I18n import T
from automaton_gui.screens.settings.schema.SettingsSchema import NumberSetting


class LimitField(SettingField):
    def __init__(self, lockId: str, limit: dict, strings: dict | None) -> None:
        key = limit["key"]
        label = T(strings, f"remote_settings.lock_limit.{key}", key)
        helpText = T(strings, f"remote_settings.lock_limit_help.{key}", "")
        super().__init__(NumberSetting(key, label, default=limit["default"], min=0, max=limit["max"], help=helpText))
        self.lockId = lockId
        self.notBelow = limit.get("not_below")
        self.notAbove = limit.get("not_above")

    def Describe(self) -> dict:
        out = super().Describe()
        if self.notBelow:
            out["not_below"] = self.notBelow
        if self.notAbove:
            out["not_above"] = self.notAbove
        return out

    def Current(self, values: dict[str, str]) -> int:
        text = values.get(self.key.casefold(), "").strip()
        isValid = text.isascii() and text.isdecimal() and (int(text) <= self.setting.max)
        return int(text) if isValid else self.setting.default


def LimitFields(lockId: str, limits: list[dict], strings: dict | None) -> list[LimitField]:
    return [LimitField(lockId, limit, strings) for limit in limits]


# Raises InvalidValue with the key of a changed number that would pass the other one. values has the updates in it.
def CheckOrder(fields: dict, values: dict[str, str], updates: dict[str, str]) -> None:
    for key in updates:
        field = fields.get(key)
        if not isinstance(field, LimitField):
            continue
        number = field.Current(values)
        isTooLow = (field.notBelow is not None) and (number < fields[field.notBelow].Current(values))
        isTooHigh = (field.notAbove is not None) and (number > fields[field.notAbove].Current(values))
        if isTooLow or isTooHigh:
            raise InvalidValue(key)


# A held lock would keep the old numbers until its next reset.
def ReleaseChanged(fields: dict, before: dict[str, str], updates: dict[str, str], account: str) -> None:
    after = before | {key.casefold(): value for key, value in updates.items()}
    limits = [fields[key] for key in updates if isinstance(fields.get(key), LimitField)]
    changed = {field.lockId for field in limits if (field.Current(before) != field.Current(after))}
    if not changed:
        return
    from automaton_commons.utils.lifecycle import AppBootstrap

    for lockId in sorted(changed):
        AppBootstrap.Lock.ReleaseLock(lockId, "manager", account)
