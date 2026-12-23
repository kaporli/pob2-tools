"""Base armour, evasion, life and Energy Shield of a monster from its level and its type, as the client computes them (build 27491293).

A MonsterTypes row is written into stats by 0x21f4d20: `Armour`, `Evasion` and `EnergyShieldFromLife` become a strength, a dexterity and an
intelligence ratio. They are not percents of the level's value:

* armour (0x282b440) and evasion (0x282b0f0): b = trunc(level x incremental + base), r = trunc(ratio x multiplier), g = trunc(100 x (1 +
  improvement%) ^ level), value = g x (r x b / 100 + b) / 100. The ratio is added on top, so armour is (1 + 3 x ratio%) and evasion
  (1 + 2 x ratio%) times the value of a type with 0.
* life (0x282aa00) and Energy Shield (0x282ad80): the ratio's share of the life is taken out of it and becomes Energy Shield.

The client works in 32 bit floats and drops the fraction at each step; at level 80 that decides a whole percent of g. The armour and evasion
columns of DefaultMonsterStats are the same curves without the dropped fractions (5375 against 5356 armour at level 82)."""
from __future__ import annotations

import struct
from dataclasses import dataclass
from fractions import Fraction

# field -> GameConstants id (the client's own spelling)
CONSTANTS = {
    "armour_base": "MonsterArmourBase", "armour_incremental": "MonsterArmourIncremental",
    "armour_multiplier": "MonsterArmourStrengthRatioMultiplier", "armour_improvement": "MonsterArmourImprovement",
    "evasion_base": "MonsterEvasionBase", "evasion_incremental": "MonsterEvasionIncremental",
    "evasion_multiplier": "MonsterEvasionDexterityRatioMultiplier", "evasion_improvement": "MonsterEvasionImprovement",
    "energy_shield_share": "MonsterIntRatioCovertLifeToEnergyShield",
}


def capture(rows):
    """{field: [value, divisor]} from GameConstants rows."""
    found = {r["Id"]: [r["Value"], r["Divisor"]] for r in rows}
    missing = sorted(set(CONSTANTS.values()) - set(found))
    if missing:
        raise ValueError("GameConstants lacks " + ", ".join(missing))
    return {k: found[i] for k, i in CONSTANTS.items()}


def _f32(x):
    return struct.unpack("f", struct.pack("f", x))[0]


@dataclass(frozen=True)
class Rules:
    armour_base: Fraction
    armour_incremental: Fraction
    armour_multiplier: Fraction
    armour_improvement: Fraction  # percent per level
    evasion_base: Fraction
    evasion_incremental: Fraction
    evasion_multiplier: Fraction
    evasion_improvement: Fraction
    energy_shield_share: Fraction  # percent

    def _value(self, name, level, ratio):
        base = int(level * getattr(self, f"{name}_incremental") + getattr(self, f"{name}_base"))
        extra = int(ratio * getattr(self, f"{name}_multiplier"))
        step = _f32(1 + _f32(float(getattr(self, f"{name}_improvement")) / 100))
        growth = int(_f32(_f32(step ** level) * 100))
        return growth * (extra * base // 100 + base) // 100

    def armour(self, level, ratio):
        return self._value("armour", level, ratio)

    def evasion(self, level, ratio):
        return self._value("evasion", level, ratio)

    def pool(self, life, ratio):
        """(life, Energy Shield) of a monster with `life` before the split."""
        shield = min(int(ratio * self.energy_shield_share / 100) * life // 100, life - 1) if life > 1 else 0
        return max(life - shield, 1), shield


def load(raw):
    if set(raw) != set(CONSTANTS) or any(type(x) is not int or x <= 0 for v in raw.values() for x in v):
        raise ValueError("invalid monster base constants")
    return Rules(**{k: Fraction(*v) for k, v in raw.items()})
