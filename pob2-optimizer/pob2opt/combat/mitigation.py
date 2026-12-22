"""Enemy mitigation of the deterministic components of a connected hit."""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ..catalog.client_constants import Constants

RESISTED = ("fire", "cold", "lightning", "chaos")
# The enemy caps (resistance and physical reduction, 75) are Monster.ot values passed as `rules`.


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
            if value < -200:
                raise ValueError("resistance must be at least -200")
            seen.add(name)


def mitigate(damage: dict[str, Fraction], enemy: Enemy, rules: Constants) -> dict[str, Fraction]:
    """Return expected damage after armour (physical) and resistances. rules: the client constants."""
    if not isinstance(enemy, Enemy):
        raise TypeError("enemy must be an Enemy")
    if not isinstance(rules, Constants):
        raise TypeError("rules must be client Constants")
    for name, value in enemy.resistances:
        if value > rules.monster_max_resist:
            raise ValueError(f"resistance must be in [-200, {rules.monster_max_resist}]")
    armour_cap = Fraction(rules.monster_physical_cap, 100)
    if not isinstance(damage, dict):
        raise TypeError("damage must be a dict")
    resist = dict(enemy.resistances)
    typed = dict(getattr(enemy, "type_taken", ()))  # #378: increased damage taken per type (Fully Broken Armour and Sundered Armour)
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
            own = getattr(enemy, "physical_reduction", None)  # an enemy with debuffs (#378): its armour while it breaks, Crushed
            if own is not None:
                reduction = own(amount, armour_cap)
            elif amount:
                reduction = min(armour_cap, Fraction(enemy.armour, enemy.armour + 10 * amount))
            more = Fraction(getattr(enemy, "physical_taken_pct", 0)) + Fraction(getattr(enemy, "taken_pct", 0)) + typed.get(kind, 0)
            out[kind] = amount * (1 - reduction) * (1 + more / 100)
        else:
            res = resist.get(kind, 0) - dict(getattr(enemy, "exposure", ())).get(kind, 0)  # exposure, before penetration and the cap
            res = max(min(res, rules.monster_max_resist), -200)
            if kind in getattr(enemy, "negated", ()):  # #378: the hit counts the final resistance negated, the maximum holds again
                res = min(-res, rules.monster_max_resist)
            res = dict(getattr(enemy, "resist_as", ())).get(kind, res)  # #378: the hit uses this resistance instead of the enemy's
            more = Fraction(getattr(enemy, "taken_pct", 0)) + typed.get(kind, 0)
            if kind == "chaos":
                more += Fraction(getattr(enemy, "chaos_taken_pct", 0))
            if kind not in getattr(enemy, "unpenetrated", ()):
                res = _effective(res, kind, enemy, rules)
            out[kind] = amount * Fraction(100 - res, 100) * (1 + more / 100)
    return out


def for_hit(enemy, crit: bool):
    """The enemy as one kind of hit meets it: round 3 penetration of crit hits (or of non-crit hits) is added to the hit's penetration."""
    if hasattr(enemy, "of_hit"):  # #376 (opt-in): resistances only the critical hit ignores
        enemy = enemy.of_hit(crit)
    extra = getattr(enemy, "crit_penetration" if crit else "plain_penetration", ())
    if not extra:
        return enemy
    merged = dict(enemy.penetration)
    for kind, value in extra:
        merged[kind] = merged.get(kind, 0) + value
    return replace(enemy, penetration=tuple(sorted(merged.items())))


def _effective(res, kind, enemy, rules):
    """The resistance a hit meets: the enemy's own rule (#376, `damage_matrix.MatrixEnemy`), else `penetrated`."""
    return enemy.met(res, kind, rules) if hasattr(enemy, "met") else penetrated(res, kind, enemy, rules)


def penetrated(res, kind, enemy, rules):
    """The resistance after the enemy's penetration (round 3, `round3.PenEnemy`; any other enemy: unchanged)."""
    pen = dict(getattr(enemy, "penetration", ())).get(kind, 0)
    if not pen:
        return res
    if pen < 0:  # "treat resistance as higher"
        return max(res, min(res - pen, rules.monster_max_resist))
    floor = getattr(enemy, "elemental_floor", 0) if kind != "chaos" else 0
    return res if res <= floor else max(res - pen, floor)
