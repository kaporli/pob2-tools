"""Mana regeneration, skill mana cost per second and mana sustain of a build (#280). Opt-in: `client_score` calls it with
`mana=True`; nothing else reads it.

Client data only. The regeneration rate is the client constant `character_inherent_mana_regeneration_rate_per_minute_%`
(Character.ot, `Constants.mana_regen_per_minute_percent`), the modifiers are the stat lexicon's rows of the build, the
keystone is the client text of Mind Over Matter ("50% less Mana Recovery Rate"), the skill cost is the client cost row.
The client does not say how these combine; the choices below are the engine's, checked against the oracle
(the oracle in scripts/, rows `*/keystone_mana_shield`; docs/specs/keystones.md).

Engine model choices:
* Regeneration per second = (maximum Mana x the client rate per minute / 6000 + flat "Regenerate N Mana per second") x
  (1 + increases / 100) x more, rounded to 0.1. Increases: "increased Mana Regeneration Rate", "increased Mana Recovery Rate" and
  "increased Life and Mana Regeneration Rate" rows. More: the keystone's 50% less Recovery Rate (0.5). The no-regeneration flags
  set it to 0. Degeneration is not modeled (listed unread).
* Cost per use = the paid cost of the replay (client level cost) x (1 + cost increases / 100), doubled by Eldritch Battery (0x2765e00), then
  divided by (1 + cost efficiency / 100), rounded to a whole number (ceil when the increase is negative, floor otherwise), at least 0.
  Cost per second = cost per use x uses per second + the drain per minute / 60 of a skill that drains Mana.
* Leech and on-hit gains read the client stat ids in LEECH and GAIN. Leech per second = the physical damage the skill deals per
  second (expected, hit chance and crit included) x the leech percent / 100 x (1 + leech amount increases / 100), average and not paced
  by instances; it needs an Attack. A gain per hit is per landed hit of an Attack. The recovery rate factor applies to
  regeneration and leech, not to the gains. Gains on kill have no kill rate here and are listed unread.
* Blood Magic converts the skill's Mana cost to Life (client text) and the pool is 0: `cost_resource` is "life". With `cost` given, what is
  paid in Life and Energy Shield is in its own fields and the Mana cost is 0; without it the cost numbers are the amount paid in Life.
* Sustain ratio = mana gained per second / mana cost per second. It sustains when the ratio is at least 1 (or the skill costs
  nothing). Reported only; a build is never refused for it. When it does not sustain, `seconds_to_empty` is the pool over the net loss.
"""
from __future__ import annotations

import math
from fractions import Fraction

from . import modifiers

SCHEMA = "mana-sustain/1"
REGEN_INC = ("ManaRegen", "text:mana_recovery_rate", "text:life_and_mana_regeneration_rate")
REGEN_FLAT_STAT = "base_mana_regeneration_rate_per_minute"
NO_REGEN = frozenset({"no_mana_regeneration", "cannot_leech_or_regenerate_mana"})
NO_LEECH = frozenset({"base_cannot_leech_mana", "cannot_leech_or_regenerate_mana"})
COST_INC = ("text:mana_cost_of_skills",)
COST_INC_ATTACK = ("text:mana_cost_of_attacks",)
COST_EFFICIENCY = ("ManaCostEfficiency",)
LEECH_AMOUNT = ("ManaLeechAmount",)
# Client stat ids with the text each reads: "Leech {0}% of Physical Attack Damage as Mana" (permyriad, 100 = 1%),
# "Grants {0} Mana per Enemy Hit". The lexicon refuses these (no sentence shape), so they are read by id.
LEECH = {"base_mana_leech_from_physical_attack_damage_permyriad": Fraction(1, 100),
         "local_mana_leech_from_physical_damage_permyriad": Fraction(1, 100)}
GAIN = ("mana_gain_per_target", "local_mana_gain_per_target")
# Mana recovered from kills: no kill rate in this model.
ON_KILL = ("base_mana_gained_on_enemy_death", "mana_gained_on_enemy_death_per_level", "maximum_mana_%_gained_on_kill")


def _round1(x):
    return math.floor(x * 10 + 0.5) / 10


def raw_stats(passives, gear, nodes, items, character=None, ascendancy=None):
    """[(source, stat id, value)] of the allocated nodes and worn items, as the client tables hold them (no lexicon).
    character, ascendancy: a switchable node reads the option of that class or ascendancy (catalog.passives.resolve_node)."""
    from ..catalog.passives import resolve_node
    out = []
    for graph in nodes:
        out += [(f"passive:{graph}", s, v) for s, v in passives[resolve_node(passives, graph, character, ascendancy)]["stats"]]
    for item in items:
        for mod in item["mods"]:
            entry = gear[mod["mod_id"]]
            out += [(f"item:{item['slot']}:{mod['mod_id']}", s, v) for (s, _), v in zip(entry["stats"], mod["values"])]
    return out


def _sum(rows, names, kind, conditions, counts):
    """(total of the matching rows, rows left out for their conditions): a row whose `requires` the conditions do not meet is left out."""
    total, left = 0, []
    for r in rows:
        if r["name"] in names and r["kind"] == kind and not r["tags_required"] and not r["keywords_required"] \
                and not r.get("weapon_class") and not r.get("scale"):
            why, factor = modifiers.resolve(r, conditions, counts)
            if why:
                left.append((r["source"], r["name"], why))
            else:
                total += modifiers.times(r["value"], factor)
    return total, left


def _flat_regen(rows):
    """Flat Mana per second of the "Regenerate N Mana per second" rows (the stat value is per minute)."""
    return sum(Fraction(r["value"]) * Fraction(r["scale"]) for r in rows
               if r["stat"] == REGEN_FLAT_STAT and r["kind"] == "RECOVER" and tuple(r["requires"]) == ("per second",))


def regeneration(constants, mana, rows, flags, conditions=frozenset(), counts=None):
    """{"per_second", "base", "increase", "more", "recovery_factor"} of the Mana regeneration."""
    counts = {} if counts is None else counts
    if constants.mana_regen_per_minute_percent is None:
        raise ValueError("the client constants have no mana regeneration rate")
    inc, left = _sum(rows, REGEN_INC, "INC", conditions, counts)
    more = 0.5 if "mana_recovery_halved" in flags else 1.0
    base = mana * constants.mana_regen_per_minute_percent / 6000 + float(_flat_regen(rows))
    gone = any(r["name"] in NO_REGEN and r["kind"] == "FLAG" and not r.get("requires") for r in rows)
    per_second = 0.0 if gone else _round1(base * (1 + inc / 100) * more)
    return {"per_second": per_second, "base": base, "increase": inc, "more": more, "recovery_factor": more,
            "no_regeneration": gone, "left_out": left}


def cost_per_use(paid, rows, attack, conditions=frozenset(), counts=None, doubled=False):
    """Whole Mana of one use after the cost increases and efficiency (see the module text). doubled: `paid` holds Eldritch Battery's doubling."""
    paid = paid // 2 if doubled else paid
    counts = {} if counts is None else counts
    inc, left = _sum(rows, COST_INC + (COST_INC_ATTACK if attack else ()), "INC", conditions, counts)
    eff, left2 = _sum(rows, COST_EFFICIENCY, "INC", conditions, counts)
    x = paid * (1 + inc / 100)
    x = max(0, math.ceil(x) if inc < 0 else math.floor(x)) * (2 if doubled else 1)
    x = max(0, math.floor(x / (1 + eff / 100) + 0.5)) if x else 0
    return x, inc, eff, left + left2


def report(constants, mana, rows, raw, flags, *, paid, drain_per_minute, rate, attack, physical_per_use, hit_pct,
           conditions=frozenset(), counts=None, cost=None, hits=1):
    """The mana sustain of one build and skill. mana: the pool (`defences()["Mana"]`), rows: the lexicon rows of the build,
    raw: `raw_stats` of it, flags: the keystone flags, paid: the Mana cost of one use from the replay, drain_per_minute: the
    ManaPerMinute cost (0 for none), rate: uses per second (Fraction), attack: the skill is an Attack, physical_per_use: the expected
    physical damage of one use, hit_pct: hit chance in percent, hits: hits of one use on the target."""
    regen = regeneration(constants, mana, rows, flags, conditions, counts)
    if cost is None:
        per_use, cost_inc, cost_eff, left = cost_per_use(paid, rows, attack, conditions, counts, "mana_cost_doubled" in flags)
        life_use = es_use = 0
        drains = {"mana": drain_per_minute, "life": 0, "energy_shield": 0}
    else:  # #353: the cost of `combat.skill_timing_mods.cost` (the client's order), with the Life cost and the conversion
        per_use, life_use, cost_inc, cost_eff, left = cost["mana"], cost["life"], cost["mana_increase"], cost["mana_efficiency"], []
        es_use = cost.get("energy_shield", 0)
        drains = cost.get("drain") or {"mana": drain_per_minute, "life": 0, "energy_shield": 0}
    cost_s = float(per_use * rate) + drains["mana"] / 60
    stats = [(s, st, v) for s, st, v in raw]
    leech_inc, _ = _sum(rows, LEECH_AMOUNT, "INC", conditions, counts or {})
    no_leech = any(st in NO_LEECH for _, st, _ in stats)
    leech_pct = sum(Fraction(v) * LEECH[st] for _, st, v in stats if st in LEECH)
    leech_s = 0.0
    if attack and not no_leech and leech_pct:
        leech_s = float(Fraction(physical_per_use) * rate * leech_pct / 100) * (1 + leech_inc / 100) * regen["recovery_factor"]
    gain_hit = sum(v for _, st, v in stats if st in GAIN)
    gain_s = float(rate * hits * Fraction(hit_pct, 100)) * gain_hit if attack and gain_hit else 0.0
    total = regen["per_second"] + leech_s + gain_s
    sustains = cost_s <= total
    ratio = None if cost_s == 0 else total / cost_s
    net = total - cost_s
    unread = sorted({(s, st) for s, st, _ in stats if st in ON_KILL})
    return {"schema": SCHEMA, "mana": mana, "regeneration": regen["per_second"], "leech": leech_s, "on_hit": gain_s,
            "gain": total, "cost_resource": "life" if "no_mana" in flags else "mana", "cost_per_use": per_use,
            **({"life_cost_per_use": life_use, "life_cost_per_second": float(life_use * rate) + drains["life"] / 60,
                "energy_shield_cost_per_use": es_use,
                "energy_shield_cost_per_second": float(es_use * rate) + drains["energy_shield"] / 60,
                "life_drain_per_minute": drains["life"], "energy_shield_drain_per_minute": drains["energy_shield"]} if cost is not None else {}), "cost_per_second": cost_s, "ratio": ratio, "sustains": sustains,
            "seconds_to_empty": None if sustains else mana / -net,
            "cost_increase": cost_inc, "cost_efficiency": cost_eff, "regen_increase": regen["increase"],
            "recovery_more": regen["more"], "unread": unread, "left_out": regen["left_out"] + left}
