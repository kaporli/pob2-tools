"""Thorns: the damage a build deals back to the enemy that hits it (#316, opt-in: `ClientScorer.score_hit_taken`). Spec: docs/specs/hit-taken.md.

Client sources: base damage per type 0x267e0b0..0x267ee20, scaled damage 0x26a4b00..0x26aac30, increased Thorns damage 0x26c8f20, critical
chance 0x27430f0, critical damage bonus 0x274bb70 and 0x274cf00, chance on hit 0x282c5a0. KeywordPopups Thorns and RetaliateAgainstAll: hit
damage that is neither attack nor spell damage; it answers Melee Attack hits, or every hit with `thorns_proc_off_any_hit`.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction

from . import typed_hit

TYPES = ("physical", "lightning", "cold", "fire", "chaos")
ELEMENTS = ("lightning", "cold", "fire")
READER = "Thorns model (opt-in, score_hit_taken)"

BASE = {f"thorns_{side}_base_{k}_damage": (k, i) for k in TYPES for i, side in enumerate(("minimum", "maximum"))}
ADDED = {f"global_{side}_added_{k}_damage": (k, i) for k in TYPES for i, side in enumerate(("minimum", "maximum"))}
LIFE = {"gain_minimum_physical_thorns_damage_equal_to_x%_of_maximum_life": (0,),
        "gain_maximum_physical_thorns_damage_equal_to_x%_of_maximum_life": (1,),
        "gain_physical_thorns_damage_equal_to_x%_of_maximum_life_while_shapeshifted": (0, 1)}
MANA = {"added_thorns_cold_base_damage_%_of_maximum_mana": "cold", "max_mana_%_as_lightning_thorns_damage": "lightning"}
INCREASED = {"thorns_damage_+%": TYPES, "body_armour_grants_thorns_damage_+%": TYPES, "damage_+%": TYPES, "hit_damage_+%": TYPES,
             "elemental_damage_+%": ELEMENTS, **{f"{k}_damage_+%": (k,) for k in TYPES},
             "thorns_damage_+%_if_consumed_endurance_charge_recently": TYPES}
CONDITION = {"gain_physical_thorns_damage_equal_to_x%_of_maximum_life_while_shapeshifted": "while Shapeshifted",
             "thorns_damage_+%_if_consumed_endurance_charge_recently": "if you've consumed an Endurance Charge Recently"}
CRIT_BASE = "base_thorns_critical_strike_chance"  # in hundredths of a percent
CRIT_INC = ("thorns_critical_strike_chance_+%", "critical_strike_chance_+%")
CRIT_BONUS = ("base_thorns_critical_strike_multiplier_+", "base_critical_strike_multiplier_+")
IGNORE_ARMOUR = "thorns_damage_has_%_chance_to_ignore_armour"
ANY_HIT = "thorns_proc_off_any_hit"
ON_HIT = {"base_deal_thorns_damage_chance_%_on_hit": False, "melee_attack_deal_thorns_damage_chance_%_on_hit": True}  # True: melee attacks only
ON_MELEE_CRIT = "deal_thorns_damage_on_melee_crit"
# Flat damage returned to a melee attacker: (type, slot) with slot None for a stat that is both ends of the range.
RETURN = {"physical_damage_to_return_to_melee_attacker": ("physical", None), "cold_damage_to_return_to_melee_attacker": ("cold", None),
          "fire_damage_to_return_to_melee_attacker": ("fire", None), "chaos_damage_to_return_to_melee_attacker": ("chaos", None),
          **{f"{side}_{k}_damage_to_return_to_melee_attacker": (k, i) for k in ("physical", "lightning")
             for i, side in enumerate(("minimum", "maximum"))}}
# Stats the community score already reads for the skill's own hit: used here, not claimed here.
SHARED = frozenset((*ADDED, "damage_+%", "hit_damage_+%", "elemental_damage_+%", *(f"{k}_damage_+%" for k in TYPES),
                    "critical_strike_chance_+%", "base_critical_strike_multiplier_+"))
VOCAB = frozenset((*BASE, *ADDED, *LIFE, *MANA, *INCREASED, CRIT_BASE, *CRIT_INC, *CRIT_BONUS, IGNORE_ARMOUR, ANY_HIT, *ON_HIT,
                   ON_MELEE_CRIT, *RETURN))


def _round(x):
    """Round half away from zero, for x >= 0."""
    return int(x + Fraction(1, 2))


@dataclass
class Thorns:
    """damage: {type: (min, max)} of one Thorns hit before the enemy's mitigation, critical strikes apart; crit: chance in percent; bonus:
    critical damage bonus in percent; returned: {type: (min, max)} flat damage to melee attackers, not scaled."""

    damage: dict = field(default_factory=dict)
    crit: Fraction = Fraction(0)
    bonus: int = 0
    ignore_armour: int = 0
    any_hit: bool = False
    on_hit: int = 0
    on_melee_hit: int = 0
    on_melee_crit: bool = False
    returned: dict = field(default_factory=dict)
    consumed: list = field(default_factory=list)
    skipped: list = field(default_factory=list)

    @property
    def deals(self):
        return any(hi for _, hi in self.damage.values())


def read(raw, *, life, mana, crit_bonus, body_armour=True, conditions=frozenset()):
    """`Thorns` of the raw rows [(source, stat, value)]. life, mana: maxima; crit_bonus: the character's base critical damage bonus."""
    out = Thorns()
    sums, used, base = {}, [], {k: [Fraction(0), Fraction(0)] for k in TYPES}
    added, back = {k: [0, 0] for k in TYPES}, {k: [0, 0] for k in TYPES}
    share, inc = [0, 0], {k: 0 for k in TYPES}
    for row in raw:
        _, stat, v = row
        if stat not in VOCAB or not v:
            continue
        if stat in CONDITION and CONDITION[stat] not in conditions:
            out.skipped.append((*row, "needs the declared condition: " + CONDITION[stat]))
            continue
        if stat == "body_armour_grants_thorns_damage_+%" and not body_armour:
            out.skipped.append((*row, "no body armour is worn"))
            continue
        used.append(tuple(row))
        if stat in BASE:
            base[BASE[stat][0]][BASE[stat][1]] += v
        elif stat in ADDED:
            added[ADDED[stat][0]][ADDED[stat][1]] += v
        elif stat in LIFE:
            for i in LIFE[stat]:
                share[i] += v
        elif stat in INCREASED:
            for k in INCREASED[stat]:
                inc[k] += v
        elif stat in RETURN:
            kind, slot = RETURN[stat]
            for i in ((0, 1) if slot is None else (slot,)):
                back[kind][i] += v
        else:
            sums[stat] = sums.get(stat, 0) + v
    for i in (0, 1):
        base["physical"][i] += _round(Fraction(life) * max(share[i], 0) / 100)
        for stat, kind in MANA.items():
            base[kind][i] += _round(Fraction(mana) * max(sums.get(stat, 0), 0) / 100)
    for k in TYPES:
        pair = tuple(_round(max(base[k][i] + added[k][i], 0) * max(100 + inc[k], 0) / 100) for i in (0, 1))
        if any(pair):
            out.damage[k] = pair
        if any(back[k]):
            out.returned[k] = tuple(back[k])
    chance = sums.get(CRIT_BASE, 0)
    if chance >= 1:
        out.crit = Fraction(min(max(_round(Fraction(chance) * max(100 + sum(sums.get(s, 0) for s in CRIT_INC), 0) / 100), 0), 10000), 100)
    out.bonus = _round(Fraction(crit_bonus) * max(100 + sum(sums.get(s, 0) for s in CRIT_BONUS), 0) / 100)
    out.ignore_armour = min(max(sums.get(IGNORE_ARMOUR, 0), 0), 100)
    out.any_hit, out.on_melee_crit = bool(sums.get(ANY_HIT)), bool(sums.get(ON_MELEE_CRIT))
    out.on_hit = sums.get("base_deal_thorns_damage_chance_%_on_hit", 0)
    out.on_melee_hit = sums.get("melee_attack_deal_thorns_damage_chance_%_on_hit", 0)
    # Only what this build's Thorns use: scaling stats without any Thorns damage change nothing.
    out.consumed = [r for r in used if r[1] in RETURN or (out.deals and (r[1] not in SHARED))]
    return out


def _after(ranges, enemy, crit, bonus, rules):
    before = {k: Fraction(lo + hi, 2) for k, (lo, hi) in ranges.items()}
    got = typed_hit.expected(before, enemy, typed_hit.CritInput(100, Fraction(crit), 1 + Fraction(bonus, 100)), rules)[1]
    return sum(got.values(), Fraction(0))


def per_hit(thorns, enemy, rules):
    """Expected damage of one Thorns hit after the enemy's armour and resistances. It is not an attack: it cannot be evaded."""
    if not thorns.deals:
        return Fraction(0)
    p = Fraction(thorns.ignore_armour, 100)
    whole = _after(thorns.damage, enemy, thorns.crit, thorns.bonus, rules)
    return whole if not p else (1 - p) * whole + p * _after(thorns.damage, replace(enemy, armour=0), thorns.crit, thorns.bonus, rules)


def returned_per_hit(thorns, enemy, rules):
    """Damage one melee attack hit returns by the flat return stats: not scaled, no critical strikes, met by the enemy's defences."""
    return _after(thorns.returned, enemy, 0, 0, rules) if thorns.returned else Fraction(0)


def rates(thorns, *, source, hits_taken, melee_attack, hits_dealt, crit_pct):
    """{"retaliate", "on_hit", "returned"} per second. source: kind of the enemy hit; hits_taken: enemy hits that land per second;
    hits_dealt: the skill's hits that land per second, crit_pct: the percent of those that are critical."""
    melee = source == "strike"
    chance = thorns.on_hit + (thorns.on_melee_hit if melee_attack else 0)
    p = Fraction(min(max(chance, 0), 100), 100)
    if thorns.on_melee_crit and melee_attack:  # a critical hit always deals it, the others by the chance
        c = min(max(Fraction(crit_pct) / 100, 0), 1)
        p = c + (1 - c) * p
    return {"retaliate": Fraction(hits_taken) if melee or thorns.any_hit else Fraction(0), "on_hit": p * Fraction(hits_dealt),
            "returned": Fraction(hits_taken) if melee else Fraction(0)}


def claims():
    """{stat id: (status, reader, reason)} of the mod and passive stats this model turns into dps."""
    def why(stat):
        if stat in ON_HIT or stat == ON_MELEE_CRIT:
            return "needs Thorns damage" + ("" if stat in ON_HIT and not ON_HIT[stat] else " and a melee attack skill")
        need = "needs an enemy hit of any kind" if stat == ANY_HIT else "needs an enemy hit declared as strike"
        other = "" if stat in RETURN or stat == ANY_HIT else ", or a stat that deals Thorns on more hits"
        return need + other + (f"; the build declares \"{CONDITION[stat]}\"" if stat in CONDITION else "")
    return {s: ("modeled_declared" if s in CONDITION else "modeled", READER, why(s)) for s in sorted(VOCAB - SHARED)}
