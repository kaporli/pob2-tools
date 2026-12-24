"""Condition wordings of the conversion, gain and penetration stats (#376, opt-in, scoring side only).

`classify` and `derive` are called by `combat.condition_states` for a wording nothing before them reads. Families:
* skill resource: "for Spells which cost Life", "per N Life Cost" (whole Life cost of a use, opt-in mana model) and "per N Runic Ward Cost"
  (`combat.ward`). The client divides the whole cost and drops the rest: trunc(life_cost / 3) (0x2661f10), trunc(life_cost / 20)
  (0x265fb30), trunc(ward_cost / 50) (0x2661670). A Spell costs Life when its Life cost, per use or per minute, is above 0 (0x265fb30).
  The mana model gives the part of a cost per minute paid with Life (`life_drain_per_minute`, #353). "per N current Mana": whole hundreds (or N)
  of the Mana pool, taken as full (0x26744c0).
* chill magnitude: "per N% Chill Magnitude on enemy": the elemental model's chill, its average magnitude times the share of time the enemy is
  Chilled, whole percent (a lower bound).
* "against Electrocuted Enemies": the enemy state of the elemental model.
* scenario states and declared counts: nothing in the build gives them, so `Scenario.declared` and `Scenario.counts` do. Without a value
  the uptime is 0 and the basis "no source".

Left to the models that own the state: "while you have a Totem" (#333), "per Undead Minion" (#330), Glory skills used (#375), "per Curse on
target" (#368).
"""
from __future__ import annotations

import re

_COST_LIFE = re.compile(r"^for Spells which cost Life$", re.I)
_PER_LIFE = re.compile(r"^per (\d+) Life cost(?:, up to \d+%)?$", re.I)
_PER_MANA = re.compile(r"^per (\d+) current Mana$", re.I)
_PER_WARD = re.compile(r"^per (\d+) Runic Ward Cost$", re.I)
_PER_CHILL = re.compile(r"^per (\d+)% Chill Magnitude on enemy$", re.I)
_ELECTROCUTED = re.compile(r"^against Electrocuted Enemies$", re.I)


def _is(text):
    return re.compile("^" + re.escape(text) + "$", re.I)


# (wording, name, skill types it applies to, why the build does not give it): rows of `condition_states.SCENARIO_STATES`
STATES = tuple((_is(text), name, types, why) for text, name, types, why in (
    ("for Skills used while Readied", "readied", (), "Readied is a stance the player holds before the use"),
    ("while on Ignited Ground", "on_ignited_ground", (), "the ground the player stands on (layout)"),
    ("while on Chilled Ground", "on_chilled_ground", (), "the ground the player stands on (layout)"),
    ("while on Shocked Ground", "on_shocked_ground", (), "the ground the player stands on (layout)"),
    ("for Skills that have consumed a Frenzy Charge", "consumed_frenzy", (),
     "whether the use had a Frenzy Charge to consume: the charge economy of a skill that spends them"),
    ("for Empowered Skills", "empowered_skill", (), "Empowered comes from a warcry or skill used before this one"),
    ("for Fire Whirlwinds", "fire_whirlwind", (), "the element a whirlwind took from the ground it crossed"),
    ("for Cold Whirlwinds", "cold_whirlwind", (), "the element a whirlwind took from the ground it crossed"),
    ("for Lightning Whirlwinds", "lightning_whirlwind", (), "the element a whirlwind took from the ground it crossed"),
    ("for Electrified blades", "electrified_blades", (), "which blades of the skill are Electrified"),
    ("for Spectral blades", "spectral_blades", (), "which blades of the skill are Spectral"),
    ("while Walking Calamity is active", "walking_calamity", (), "a Buff of a skill the player uses"),
    ("for Skills consuming Heat", "consuming_heat", (), "Heat builds and is spent over the rotation"),
    ("for Bow Attacks that Sacrifice a Minion", "sacrificed_minion", (), "whether a Minion is there to Sacrifice"),
    ("if all Equipped Items are Shaper Items", "all_shaper", (), "the build's items carry no influence"),
    ("if all Equipped Items are Elder Items", "all_elder", (), "the build's items carry no influence"),
))
# (wording, name, why): rows of `condition_states.SCENARIO_COUNTS`
COUNTS = tuple((_is(text), name, why) for text, name, why in (
    ("per Spirit Charge", "spirit_charges", "Spirit Charges have no source the charge model reads"),
    ("per Shaper Item Equipped", "shaper_items", "the build's items carry no influence"),
    ("per Sacrificial Flame", "sacrificial_flames", "Sacrificial Flames are gained and spent over the rotation"),
    ("for every different Grenade fired in the past 8 seconds", "grenade_types", "the grenades the player fires"),
    ("per ten percent missing Mana", "missing_mana_tenths", "whole tenths of maximum Mana that are missing at the use"),
))
DERIVES = ("skill resource", "chill magnitude")


def classify(w):
    """The tuple `condition_states.classify` returns for a wording of this module, else None."""
    if _COST_LIFE.match(w):
        return ("derived", "skill resource", "life", 0)
    for rx, what in ((_PER_LIFE, "life"), (_PER_WARD, "ward")):
        m = rx.match(w)
        if m:
            return ("derived", "skill resource", what, int(m[1]))
    m = _PER_MANA.match(w)
    if m:
        return ("derived", "skill resource", "mana", int(m[1]))
    m = _PER_CHILL.match(w)
    if m:
        return ("derived", "chill magnitude", int(m[1]))
    if _ELECTROCUTED.match(w):
        return ("derived", "enemy state", "electrocute")
    return None


def needs_mana_model(info):
    """True when the derivation reads the opt-in mana model."""
    return info[1] == "skill resource" and info[2] == "life"


def _life_cost(facts):
    """(Life cost of a use or None, True when Life pays a cost per minute)."""
    m = (facts.survival or {}).get("mana") or {}
    return m.get("life_cost_per_use"), m.get("life_drain_per_minute", 0) > 0


def derive(info, facts, rates):
    """(uptime or None, basis, detail), as `condition_states.derive`."""
    if info[1] == "chill magnitude":
        from . import conditions
        chill = facts.states.get("chill") or {}
        magnitude = chill.get("magnitude_pct")
        if not magnitude:
            return None, "no source", {"count": 0, "note": chill.get("reason") or "no Chill from the build's hits"}
        share, _, _ = conditions._hit_state("chill", facts, rates["hit"])
        return None, "sources", {"count": int(share * magnitude + 1e-9) // info[2], "magnitude_pct": magnitude, "uptime": share,
                                 "note": "average magnitude times the share of time Chilled, whole percent"}
    _, _, what, per = info
    if what == "ward":
        if facts.ward is None:
            return None, "no source", {"count": 0, "note": "needs the condition keywords snapshot (/3) for the Ward rules"}
        cost = facts.ward["cost_per_use"]
        short = "; the maximum Ward does not cover it" if cost > facts.ward.get("maximum", cost) else ""
        return None, "sources", {"count": int(cost // per), "cost_per_use": cost, "note": "the skill's own Ward cost, no cost modifiers" + short}
    if what == "mana":
        pool = int(facts.pools.get("Mana", 0))
        return None, "sources", {"count": pool // per, "maximum_mana": pool, "note": "counted at full Mana"}
    cost, drains = _life_cost(facts)
    if cost is None:
        why = {"note": "needs the mana model (ClientScorer(mana=True))"}
        return (None, "no source", {"count": 0, **why}) if per else (0.0, "no source", why)
    if per:
        return None, "sources", {"count": int(cost // per), "life_cost_per_use": cost}
    ok = "Spell" in facts.tags and (cost > 0 or drains)
    return (1.0 if ok else 0.0), "sources", {"life_cost_per_use": cost}
