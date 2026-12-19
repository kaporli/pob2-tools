"""Enemy mitigation of the deterministic components of a connected hit."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

RESISTED = ("fire", "cold", "lightning", "chaos")
BASE_RESIST_CAP = 75
ARMOUR_CAP = Fraction(3, 4)  # PoB monsterConstants, distinct from the player cap


@dataclass(frozen=True)
class Enemy:
    """Armour, evasion and explicit effective resistances (unlisted elements are 0)."""

    armour: int = 0
    resistances: tuple[tuple[str, int], ...] = ()
    evasion: int = 0

    def __post_init__(self) -> None:
        if type(self.armour) is not int:
            raise TypeError("armour must be an int")
        if self.armour < 0:
            raise ValueError("armour must be nonnegative")
        if type(self.evasion) is not int:
            raise TypeError("evasion must be an int")
        if self.evasion < 0:
            raise ValueError("evasion must be nonnegative")
        if not isinstance(self.resistances, tuple):
            raise TypeError("resistances must be a tuple")
        seen: set[str] = set()
        for entry in self.resistances:
            if not (isinstance(entry, tuple) and len(entry) == 2):
                raise TypeError("resistance must be a (name, value) pair")
            name, value = entry
            if not isinstance(name, str):
                raise TypeError("resistance name must be a str")
            if name not in RESISTED:
                raise ValueError(f"unknown resistance: {name}")
            if name in seen:
                raise ValueError(f"duplicate resistance: {name}")
            if type(value) is not int:
                raise TypeError("resistance value must be an int")
            if not -200 <= value <= BASE_RESIST_CAP:
                raise ValueError(f"resistance must be in [-200, {BASE_RESIST_CAP}]")
            seen.add(name)


def mitigate(damage: dict[str, Fraction], enemy: Enemy) -> dict[str, Fraction]:
    """Return expected damage after armour (physical) and resistances."""
    if not isinstance(enemy, Enemy):
        raise TypeError("enemy must be an Enemy")
    if not isinstance(damage, dict):
        raise TypeError("damage must be a dict")
    resist = dict(enemy.resistances)
    out: dict[str, Fraction] = {}
    for kind, raw in damage.items():
        if kind != "physical" and kind not in RESISTED:
            raise ValueError(f"unknown damage type: {kind}")
        if type(raw) not in (int, Fraction):
            raise TypeError("damage must be an int or Fraction")
        amount = Fraction(raw)
        if amount < 0:
            raise ValueError("damage must be nonnegative")
        if kind == "physical":
            reduction = Fraction(0)
            if amount:
                reduction = min(ARMOUR_CAP, Fraction(enemy.armour, enemy.armour + 10 * amount))
            out[kind] = amount * (1 - reduction)
        else:
            out[kind] = amount * Fraction(100 - resist.get(kind, 0), 100)
    return out
