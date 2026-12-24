"""The stats of a coin (item class AssassinCoin) only build 27615557 and later have: Hulking Form and Pyromantic Pact.

The engine has no coin slot. The caller gives a coin's stats in `Build.extra_stats`, as (source, stat, value) rows; the ones here then count wherever the
client's functions use them, once each. docs/specs/client-build-rules.md.

* Hulking Form: 7% increased maximum Life (0x265a020), 10% increased area of effect of an Attack (0x2748f60), and 10% of all damage as extra
  Physical (`combat.damage_matrix`). Having it twice adds nothing: the client asks whether it is there.
* Pyromantic Pact: percent of all damage as extra Fire per whole 100 current Mana for a Spell that is not channelled (`combat.damage_matrix`), and a base
  Mana cost of a percent of maximum Mana, rounded half away from zero, on the same Spells (0x27e33a0).
"""
from __future__ import annotations

from ..catalog.damage_conversion import FIRE_PER_MANA, HULKING_FORM

MANA_COST = "base_mana_cost_+_with_non_channelling_spells_%_maximum_mana"
HIT = frozenset((HULKING_FORM, FIRE_PER_MANA))
HULKING_LIFE, HULKING_AREA = 7, 10
READER = "combat/coins.py (Build.extra_stats)"


def _row(source, name, value, tags=()):
    return {"source": source, "stat": HULKING_FORM, "name": name, "kind": "INC", "value": value, "damage_types": None, "tags_required": tags,
            "keywords_required": (), "requires": ()}


def _hulking(extra):
    return next((src for src, st, v in extra if st == HULKING_FORM and v), None)


def hit_stats(extra):
    """The rows the damage conversion model reads (`HitRequest.own_stats`)."""
    return tuple(tuple(r) for r in extra if r[1] in HIT)


def life_rows(extra):
    """The rows of the defences."""
    src = _hulking(extra)
    return () if src is None else (_row(src, "Life", HULKING_LIFE),)


def area_rows(extra):
    """The rows of the hit: the area of effect of an Attack."""
    src = _hulking(extra)
    return () if src is None else (_row(src, "AreaOfEffect", HULKING_AREA, ("Attack",)),)


def mana_cost(rows, tags, maximum_mana):
    """The whole base Mana cost the build's `rows` add to a use of a skill with these types."""
    if "Spell" not in tags or "Channel" in tags:
        return 0
    percent = max(sum(v for _, st, v in rows if st == MANA_COST), 0)
    return (int(maximum_mana) * percent * 2 + 100) // 200


def claims():
    return {MANA_COST: READER}
