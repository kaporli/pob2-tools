"""Skill damage conversion and gain-as of the typed hit (typed-hit/5), as PoB CalcOffence.lua does.

Types are walked in PoB's dmgTypeList order. Only skill-stat rows exist here (`Skill<From>DamageConvertTo<To>`,
`DamageGainAs<To>`, `<From>DamageGainAs<To>`); gear and passive conversion is not modeled, so PoB's global
conversion pass reduces to the whole-percent rounding.
"""
from __future__ import annotations

from fractions import Fraction

from .modifiers import rnd

# PoB dmgTypeList order (CalcOffence.lua: physical, lightning, cold, fire, chaos).
ORDER = ("physical", "lightning", "cold", "fire", "chaos")


def _name(t):
    return t.capitalize()


def mod_names():
    """Every mod name the model reads."""
    out = {f"Skill{_name(f)}DamageConvertTo{_name(t)}" for f in ORDER for t in ORDER if f != t}
    out |= {f"DamageGainAs{_name(t)}" for t in ORDER}
    out |= {f"{_name(f)}DamageGainAs{_name(t)}" for f in ORDER for t in ORDER}
    return frozenset(out)


NAMES = mod_names()


def _sum(mods, names):
    return sum(v for n, v in mods if n in names)


def tables(mods):
    """(conv, mult, gain) from [(mod name, value)] BASE rows.

    conv[from][to] and gain[from][to] are Fractions, mult[from] the unconverted share.
    """
    for name, value in mods:
        if name not in NAMES or type(value) is not int:
            raise ValueError(f"unmodeled conversion row {name!r}")
    conv, mult, gain = {}, {}, {}
    for f in ORDER:
        # processDamageConversion (74-107), skill pass: conv = max(sum, 0) per destination, then
        # "if total > 100 then factor = 100 / total" scales every destination, total = 100.
        row = {t: max(_sum(mods, {f"Skill{_name(f)}DamageConvertTo{_name(t)}"}), 0) for t in ORDER}
        total = sum(row.values())
        if total > 100:
            row = {t: Fraction(v * 100, total) for t, v in row.items()}
        else:
            row = {t: Fraction(v) for t, v in row.items()}
        # Second step (2702-2709): "The game stores each final conversion destination as a whole
        # percent": round(amount * 100) / 100, mult = 1 - min(convertedTotal / 100, 1).
        row = {t: rnd(v) for t, v in row.items()}
        conv[f] = {t: v / 100 for t, v in row.items()}
        mult[f] = 1 - min(sum(row.values()) / 100, 1)
        # gainTable (4320-4343): max(sum of DamageGainAs<To> and <From>DamageGainAs<To>, 0) / 100.
        gain[f] = {t: Fraction(max(_sum(mods, {f"DamageGainAs{_name(t)}", f"{_name(f)}DamageGainAs{_name(t)}"}), 0), 100)
                   for t in ORDER}
    return conv, mult, gain


def apply(base, mods):
    """Summed base ranges per type from base ranges {type: (min, max)} (CalcOffence.lua 4381-4390).

    summed = base * unconverted share + converted (calcConvertedDamage, 156-171)
             + gained (calcGainedDamage, 173-190), all taken from the pre-conversion base.
    Types whose summed range is zero are dropped (calcDamage returns 0 for them).
    """
    conv, mult, gain = tables(mods)
    out = {}
    for end in (0, 1):
        b = {t: Fraction(base.get(t, (0, 0))[end]) for t in ORDER}
        converted = {t: sum((b[o] * conv[o][t] for o in ORDER if conv[o][t] > 0), Fraction(0)) for t in ORDER}
        for t in ORDER:
            gained = sum(((b[o] * mult[o] + converted[o]) * gain[o][t] for o in ORDER if gain[o][t] > 0), Fraction(0))
            out.setdefault(t, [0, 0])[end] = b[t] * mult[t] + converted[t] + gained
    return {t: (lo, hi) for t, (lo, hi) in out.items() if lo or hi}
