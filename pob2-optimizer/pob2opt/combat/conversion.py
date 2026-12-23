"""Skill damage conversion and gain-as of the typed hit (typed-hit/5 and later).

Types are walked in the engine's type order. Only skill-stat rows exist here (`Skill<From>DamageConvertTo<To>`,
`DamageGainAs<To>`, `<From>DamageGainAs<To>`); gear and passive conversion is not modeled, so the global
conversion pass reduces to the whole-percent rounding.
"""
from __future__ import annotations

from fractions import Fraction

from .modifiers import rnd

# Type order of the conversion walk: physical, lightning, cold, fire, chaos.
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


def after_skill(mods, extra, keystone=False):
    """`mods` with the rows `extra` of another skill's effect. A conversion there acts on what the skill's own conversion leaves of the
    type (the global pass follows the skill pass), so it is scaled by the unconverted share. A whole percent is required."""
    out = list(mods)
    for name, value in extra:
        if "DamageConvertTo" in name:
            if keystone:
                raise ValueError("a conversion from an empowering skill with a keystone conversion is not modeled")
            kind = name.split("DamageConvertTo")[0] + "DamageConvertTo"
            left = max(100 - sum(v for n, v in mods if n.startswith(kind)), 0) * value
            if left % 100:
                raise ValueError("a conversion of a fractional percent is not modeled")
            value = left // 100
        out.append((name, value))
    return out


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
        # Skill pass: conv = max(sum, 0) per destination; over 100 in total, every destination is scaled by
        # 100 / total so the total is 100.
        row = {t: max(_sum(mods, {f"Skill{_name(f)}DamageConvertTo{_name(t)}"}), 0) for t in ORDER}
        total = sum(row.values())
        if total > 100:
            row = {t: Fraction(v * 100, total) for t, v in row.items()}
        else:
            row = {t: Fraction(v) for t, v in row.items()}
        # Each final conversion destination is stored as a whole percent: round(amount * 100) / 100,
        # mult = 1 - min(convertedTotal / 100, 1).
        row = {t: rnd(v) for t, v in row.items()}
        conv[f] = {t: v / 100 for t, v in row.items()}
        mult[f] = 1 - min(sum(row.values()) / 100, 1)
        # Gain: max(sum of DamageGainAs<To> and <From>DamageGainAs<To>, 0) / 100.
        gain[f] = {t: Fraction(max(_sum(mods, {f"DamageGainAs{_name(t)}", f"{_name(f)}DamageGainAs{_name(t)}"}), 0), 100)
                   for t in ORDER}
    return conv, mult, gain


def apply(base, mods):
    """Summed base ranges per type from base ranges {type: (min, max)} (base before conversion).

    summed = base * unconverted share + converted + gained, all taken from the pre-conversion base.
    Types whose summed range is zero are dropped.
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
