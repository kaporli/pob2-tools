"""Hit rules read from the client's own functions (#388): critical hits rolled twice and double damage.

Each rule names the function of `PathOfExileSteam.exe`, build 27491293 (static reading). `take` of `client_rules` moves the rows.

* Bifurcated critical hits (0x2743980 the chance to be critical, 0x2743bd0 the chance to be double critical; off hand 0x2743df0, 0x2744040):
  with `local_weapon_roll_crits_twice` on the weapon that hits, a hit is critical with 1 - (1 - p)^2 and double critical with p^2, both
  rounded half away to a hundredth of a percent. `critical_strike_chance_cannot_be_rerolled` turns it off. The client text (KeywordPopups
  ForksCrit) says the Critical Damage Bonus then applies twice; no function read here applies it, so 1 + 2 x bonus is a model choice.
* Double damage (0x27bc7b0): the chances add, the total is at most 100 here. trunc(Strength / 500) x
  `chance_to_deal_double_damage_%_per_500_strength`. Two texts state it without a chance: against enemies on Full Life and, for the weapon that
  carries it, against Chilled enemies. They count when the caller declares the enemy's state. The hit is doubled before mitigation
  (model choice: the function gives the chance only).
"""
from __future__ import annotations

from fractions import Fraction

from .client_rules import _drop, _take_local, take

READER = "combat/client_hits.py (client functions)"
TWICE = "local_weapon_roll_crits_twice"
NO_REROLL = "critical_strike_chance_cannot_be_rerolled"
DOUBLE_PER_STR = "chance_to_deal_double_damage_%_per_500_strength"
DOUBLE_FULL_LIFE = "deal_double_damage_to_enemies_on_full_life"
DOUBLE_CHILLED = "local_double_damage_to_chilled_enemies"
FULL_LIFE, CHILLED = "on Full Life", "against Chilled Enemies"
LOCAL = frozenset({TWICE, DOUBLE_CHILLED})  # item-local: the lexicon refuses them, the hit reads them
IMPLICIT = frozenset({TWICE})  # read from a weapon base's implicit


def _hundredth(x):
    """Percent rounded half away to a hundredth (the client's permyriad)."""
    return Fraction(int(x * 100 + Fraction(1, 2)), 100)


def twice(chance):
    """(chance to be critical, chance to be double critical) in percent, of a critical chance in percent rolled twice."""
    p = Fraction(chance) / 100
    return _hundredth((1 - (1 - p) ** 2) * 100), _hundredth(p * p * 100)


def rolls_twice(got, slot, implicit=()):
    """(whether the hit rolls its critical chance twice, applied rows). slot: the weapon slot of an attack's hit, else None. implicit: the
    (stat id, value) pairs of the weapon base."""
    if slot is None:
        return False, []
    rows = _take_local(got, TWICE, slot) + [(f"item:{slot}:implicit", TWICE, "FLAG", v) for s, v in implicit if s == TWICE and v]
    if not rows:
        return False, []
    off, more = take(got, {NO_REROLL})
    return not off, rows + more


def reads_strength(got):
    return any(r.get("stat") == DOUBLE_PER_STR for r in got.rows)


def double_damage(got, slot, strength, conditions):
    """(chance in percent to deal double damage, applied rows). strength: the character's Strength or None when it is not known."""
    chance, rows, left = 0, [], []
    for r in got.rows:
        if r.get("stat") == DOUBLE_PER_STR and strength is not None and type(r["value"]) is int:
            chance += strength // 500 * r["value"]
            rows.append((r["source"], r["name"], r["kind"], r["value"]))
        elif r.get("stat") == DOUBLE_FULL_LIFE and FULL_LIFE in conditions and r["value"]:
            chance += 100
            rows.append((r["source"], r["name"], r["kind"], r["value"]))
        else:
            left.append(r)
    if rows:
        got.rows = left
    if slot is not None and CHILLED in conditions:
        local = _take_local(got, DOUBLE_CHILLED, slot)
        chance += 100 if local else 0
        rows += local
    return min(chance, 100), rows


def settle(applied, refused, partial):
    """The refused and partial lists without the item-local stats the hit applied (`client_rules.settle`)."""
    gone = {(a[0], a[1]) for a in applied if a[1] in LOCAL}
    return _drop(refused, partial, gone) if gone else (refused, partial)


def claims():
    return {TWICE: ("modeled", READER, ""),
            NO_REROLL: ("partial", READER, "read only where a weapon rolls critical hits twice"),
            DOUBLE_PER_STR: ("modeled", READER, ""),
            DOUBLE_FULL_LIFE: ("modeled_declared", READER + "; condition declared: " + FULL_LIFE, ""),
            DOUBLE_CHILLED: ("modeled_declared", READER + "; condition declared: " + CHILLED, "")}
