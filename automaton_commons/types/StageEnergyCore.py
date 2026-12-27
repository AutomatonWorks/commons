"""Energy of a stage picker: the numbers a game overrides, and the rules every game shares.
StageDatabaseCore extends it, so a game's StageDatabase overrides these hooks directly.
The *_json hooks build the picker payload's members as dicts (the AHK side wrote JSON text).
"""

from __future__ import annotations

from automaton_commons.utils.collections.ArrayUtils import ArrayUtils


class StageEnergyCore:
    RunSplit = "even"
    PreviewRoundsUp = False
    EnergyFacts = ["spent", "runs"]
    EnergyStepper = False
    UnitsCap = 1

    def EnergyUnit(self, typeID) -> str:
        """"energy" (an amount broken down into runs) or "count" (a plain run count)."""
        return "energy"

    def GetEnergyStepByType(self, typeID) -> int:
        """Energy per unit (a card, an attempt), 0 when the type has nothing to break down."""
        return 0

    def GetMaxUnitsPerRun(self, typeID, stageID=0) -> int:
        """Most units one run takes; stageID 0 asks for the type's own."""
        return 1

    def UnitsAdjustable(self, typeID) -> bool:
        """True when the units per run are the user's pick (AdjustableUnits) rather than the game's."""
        return False

    def AdjustableUnits(self) -> int:
        """The user's units per run for the adjustable types."""
        return 1

    def GetEnergyRange(self, typeID) -> list[int]:
        """[min, max] amount: one step up to the highest multiple under 10000 by default."""
        step = self.GetEnergyStepByType(typeID)
        return [step, (9999 // step) * step] if step else [0, 9999]

    def GetDefaultEnergy(self, typeID) -> int:
        """Amount the picker fills in when the type is picked, 0 for none."""
        return 0

    def EnergyUnavailableReason(self, typeID) -> str:
        """Why the type cannot run right now, "" when it can."""
        return ""

    def EnergyNote(self, typeID) -> str:
        """A line under the amount while the type can run, "" for none."""
        return ""

    def BonusMode(self, typeID) -> str:
        """"choose", "off" (locked to the off bonus) or "hidden"."""
        return "hidden"

    def BonusStep(self, typeID) -> int:
        """What amount + bonus is rounded to."""
        return self.GetEnergyStepByType(typeID)

    def RoundEnergy(self, amount, typeID, bonus=0) -> int:
        """The amount in whole units: with a bonus, floored so amount + bonus lands on bonus_step;
        without, a sub-step amount rounds up to one unit and anything else down, capped at the range's max."""
        if bonus:
            return 0 if (amount == 0) else max(0, amount - ((amount + bonus) % self.BonusStep(typeID)))
        step = self.GetEnergyStepByType(typeID)
        if amount < step:
            return step
        return min(self.GetEnergyRange(typeID)[1], amount - (amount % step))

    def SplitEnergy(self, total, typeID, stageID=0) -> list[int]:
        """Energy each run spends, largest first."""
        step = self.GetEnergyStepByType(typeID)
        if (total <= 0) or (step <= 0):
            return []
        maxUnits = self.UnitsPerRun(typeID, stageID)
        if self.RunSplit == "fill":
            units = total // step
            runs = []
            for _ in range(units // maxUnits):
                runs.append(maxUnits * step)
            if units % maxUnits:
                runs.append((units % maxUnits) * step)
            return runs
        denominations = []
        for index in range(1, maxUnits + 1):
            denominations.append((maxUnits - index + 1) * step)
        return self._EvenSplit(total, denominations)

    def UnitsPerRun(self, typeID, stageID=0) -> int:
        """Units per run the split uses for this stage."""
        return self.AdjustableUnits() if self.UnitsAdjustable(typeID) else self.GetMaxUnitsPerRun(typeID, stageID)

    def EnergyTypeJson(self, typeID) -> dict:
        """Energy members for this type in the picker payload."""
        energyRange = self.GetEnergyRange(typeID)
        return {
            "unit": self.EnergyUnit(typeID),
            "step": self.GetEnergyStepByType(typeID),
            "maxUnits": self.UnitsPerRun(typeID),
            "unitsAdjustable": 1 if self.UnitsAdjustable(typeID) else 0,
            "minAmount": energyRange[0], "maxAmount": energyRange[1],
            "defaultAmount": self.GetDefaultEnergy(typeID),
            "bonusMode": self.BonusMode(typeID), "bonusStep": self.BonusStep(typeID),
            "unavailable": self.EnergyUnavailableReason(typeID),
            "note": self.EnergyNote(typeID),
        }

    def EnergyStageJson(self, typeID, stageID, typeUnits) -> dict:
        """The stage's own units per run when it differs from typeUnits, {} otherwise."""
        if self.UnitsAdjustable(typeID):
            return {}
        units = self.GetMaxUnitsPerRun(typeID, stageID)
        return {"maxUnits": units} if (units != typeUnits) else {}

    def EnergyPayloadJson(self, bonusJson: dict | None = None) -> dict:
        """The picker payload's "energy" member; bonus_json is the game's {"state","on","off","checked"} bonus, None for none."""
        energy = {
            "split": self.RunSplit, "previewRoundsUp": 1 if self.PreviewRoundsUp else 0,
            "facts": list(self.EnergyFacts), "stepper": 1 if self.EnergyStepper else 0,
            "maxUnits": self.AdjustableUnits(), "unitsCap": self.UnitsCap,
        }
        if bonusJson is not None:
            energy["bonus"] = bonusJson
        return {"energy": energy}

    # Greedy over the sizes, then one size for every run when that costs no extra run: 160 is 80,80, not 100,60.
    @staticmethod
    def _EvenSplit(value, denominations: list[int]) -> list[int]:
        combo = {}
        remaining = value
        turns = 0
        for denom in denominations:
            count = remaining // denom
            if count > 0:
                combo[denom] = count
                remaining -= count * denom
                turns += count
        for denom in denominations:
            if (value % denom) == 0:
                count = value // denom
                if count <= turns:
                    combo = {denom: count}
                    turns = count
        flat = []
        for denom in sorted(combo):
            flat.extend([denom] * combo[denom])
        return ArrayUtils.SortDesc(flat)
