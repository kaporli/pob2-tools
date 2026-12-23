"""Enemy presets from client data: the natural monster of a level (DefaultMonsterStats) with the Monster.ot rules.

A preset gives the hit side an `Enemy` (armour, evasion) and the defence side the monster's accuracy, damage scale and
critical damage bonus. What the client does not state stays an explicit argument: resistances, how a monster's damage
level turns into one hit (`multiplier`, the split over types `shares`), crit chance, hit rate, penetration. Boss
tiers (Pinnacle and so on) are not client data: there is no boss preset.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ..catalog.client_constants import Constants
from ..catalog.monster_stats import MonsterLevel
from .incoming import Hit, TYPES
from .mitigation import Enemy


@dataclass(frozen=True)
class EnemyPreset:
    name: str
    stats: MonsterLevel
    rules: Constants
    resistances: tuple = ()  # explicit (type, percent) pairs: the client table has no natural resistance by level

    @property
    def level(self):
        return self.stats.level

    @property
    def enemy(self):
        """The hit side: Enemy(armour, evasion, resistances)."""
        return Enemy(armour=self.stats.armour, evasion=self.stats.evasion, resistances=self.resistances)

    def unapplied(self):
        """Client values of the level that no preset applies."""
        return tuple((k, getattr(self.stats, k)) for k in ("more_elemental_damage", "more_chaos_damage")
                     if getattr(self.stats, k))

    def hit(self, shares, multiplier, *, crit_chance=0, hit_rate=None, penetration=(), overwhelm=0, whole=False):
        """The enemy's hit as `incoming.Hit`: damage = level damage x multiplier x share per type (no rounding unless
        whole), accuracy of the level, crit bonus of Monster.ot. shares: {type: Fraction or int}."""
        if not shares or any(t not in TYPES or s < 0 for t, s in dict(shares).items()):
            raise ValueError("shares must name damage types with nonnegative factors")
        if Fraction(multiplier) <= 0:
            raise ValueError("multiplier must be positive")
        out = []
        for t in TYPES:
            if t in dict(shares):
                amount = self.stats.damage * Fraction(multiplier) * Fraction(dict(shares)[t])
                out.append((t, float(int(amount + Fraction(1, 2))) if whole else float(amount)))
        return Hit(tuple(out), self.stats.accuracy, crit_chance, self.rules.monster_crit_bonus,
                   tuple(penetration), overwhelm, hit_rate)


def natural(levels, rules, level, resistances=()):
    """The natural monster of a client level: levels is `monster_stats.load()`, rules the client Constants."""
    if level not in levels:
        raise ValueError(f"no monster stats for level {level}")
    return EnemyPreset(f"natural level {level}", levels[level], rules, tuple(resistances))


def calculated(levels, rules, level, base_rules, armour_ratio=0, evasion_ratio=0, resistances=()):
    """`natural` with the armour and evasion the client calculates for a monster (#388), not the columns of DefaultMonsterStats.
    base_rules: `catalog.monster_base.load()`. The ratios are the monster type's (`MonsterTypes.Armour`, `Evasion`). Its Energy Shield share of
    the life is not applied. Opt-in: the pinned scores use `natural`."""
    base = natural(levels, rules, level, resistances)
    stats = replace(base.stats, armour=base_rules.armour(level, armour_ratio), evasion=base_rules.evasion(level, evasion_ratio))
    return replace(base, name=f"calculated level {level}", stats=stats)
