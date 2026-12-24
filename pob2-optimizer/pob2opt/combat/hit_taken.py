"""What an enemy hit does to this build, hit by hit (#316, opt-in: `ClientScorer.score_hit_taken`). Spec: docs/specs/hit-taken.md.

`read` sums the raw defence stats of a build into `Terms`; `per_hit` gives the damage of one hit in a given state; `walk` counts the hits to
die while the state changes (Low Life, full Energy Shield, not hit Recently). With no such stat the count is the one of `incoming.survival`.

Client sources: armour share per type 0x27d73f0, 0x27d7500, 0x27d7610, 0x27d7a70 and 0x27d7740 (summed, no maximum); increased damage taken
0x276ec80, 0x2772580, 0x2773350, 0x2773e60, 0x2774bd0, 0x2775a80, 0x2776350, 0x2776c80; more damage taken 0x276fb00 and 0x2771bd0; flat 0x27ca5e0;
damage taken as 0x27ba760..0x27bb910 and 0x2781830; physical reduction 0x273a210; critical damage taken 0x2707fb0; Energy Shield bypass
0x2791bb0..0x2792820. The order of the steps is server side: see the spec for the choices.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..catalog.engine_constants import CHAOS_ES_MULTIPLIER
from . import incoming, modifiers

TYPES = incoming.TYPES
ELEMENTS = ("lightning", "cold", "fire")
READER = "hit taken model (opt-in, score_hit_taken)"
LOW_LIFE_PCT = 35  # KeywordPopups LowLife; GameConstants DefaultLowStatusThresholdPercent (0x27ae770)
SAVAGE_PCT = 15    # KeywordPopups SavageHit
RECENT_S = 4       # KeywordPopups Recently
INFLUX_PCT = -25   # KeywordPopups RunicInflux: 40 to 10 percent less and back at a constant pace, the mean over a cycle

ATTACK = ("strike", "projectile", "other_attack")
PROJECTILE = ("projectile", "spell_projectile")
SPELL = ("spell", "spell_projectile")
MELEE = ("strike",)

# stat -> (types, hit sources or None for any, state or None). States: "full_es", "low_life", "fresh" (not hit Recently), "hit" (hit
# Recently), "savage" (a Savage Hit Recently).
INCREASED = {
    "base_damage_taken_+%": (TYPES, None, None),
    "damage_taken_+%_while_es_full": (TYPES, None, "full_es"),
    "damage_taken_+%_on_low_life": (TYPES, None, "low_life"),
    "damage_taken_+%_if_have_not_been_hit_recently": (TYPES, None, "fresh"),
    "damage_taken_+%_if_you_have_taken_a_savage_hit_recently": (TYPES, None, "savage"),
    "physical_damage_taken_+%": (("physical",), None, None),
    "elemental_damage_taken_+%": (ELEMENTS, None, None),
    "elemental_damage_taken_+%_if_not_hit_recently": (ELEMENTS, None, "fresh"),
    "elemental_damage_taken_+%_if_been_hit_recently": (ELEMENTS, None, "hit"),
    "fire_damage_taken_+%": (("fire",), None, None),
    "cold_damage_taken_+%": (("cold",), None, None),
    "cold_damage_taken_+%_if_have_been_hit_recently": (("cold",), None, "hit"),
    "lightning_damage_taken_+%": (("lightning",), None, None),
    "chaos_damage_taken_+%": (("chaos",), None, None),
    "melee_damage_taken_+%": (TYPES, MELEE, None),
    "projectile_damage_taken_+%": (TYPES, PROJECTILE, None),
    "base_spell_damage_taken_+%": (TYPES, SPELL, None),
    "physical_damage_taken_+%_while_moving": (("physical",), None, None),
    "physical_damage_taken_+%_per_rage": (("physical",), None, None),
    "damage_taken_+%_per_frenzy_charge": (TYPES, None, None),
}
SHAMAN = "ascendancy_shaman_reactive_growth_elemental_damage_taken_+%_final"  # the ascendancy rules read it too: see `drop`
MORE = {"damage_taken_+%_if_not_hit_recently_final": (TYPES, "fresh"), "hand_wraps_damage_taken_+%_final_on_low_life": (TYPES, "low_life"),
        "hand_wraps_damage_taken_+%_final_while_cursed": (TYPES, None), SHAMAN: (ELEMENTS, None)}
INFLUX = "has_alternating_damage_taken_+%_final"
FLAT = {"physical_damage_taken_+": ("physical", None), "physical_attack_damage_taken_+": ("physical", ATTACK),
        "physical_ranged_attack_damage_taken_+": ("physical", ("projectile",)),
        "fire_damage_taken_+": ("fire", None), "cold_damage_taken_+": ("cold", None), "chaos_damage_taken_+": ("chaos", None)}
ARMOUR = {"armour_%_applies_to_fire_cold_lightning_damage": (ELEMENTS, None),
          "x%_of_armour_applies_to_elemental_damage_while_shapeshifted": (ELEMENTS, "while Shapeshifted"),
          "x%_of_armour_applies_to_elemental_damage_while_totem_active": (ELEMENTS, "while you have a Totem"),
          "base_armour_%_applies_to_fire_damage": (("fire",), None), "base_armour_%_applies_to_cold_damage": (("cold",), None),
          "base_armour_%_applies_to_lightning_damage": (("lightning",), None), "base_armour_%_applies_to_chaos_damage": (("chaos",), None)}
ARMOUR_WHOLE = {"base_armour_applies_to_lightning_damage": "lightning", "base_armour_applies_to_chaos_damage": "chaos"}
ARMOUR_CHAOS_FULL_ES = "armour_%_also_applies_to_chaos_damage_while_at_full_es"
REDUCTION = {"base_additional_physical_damage_reduction_%": None, "physical_damage_reduction_rating_%_while_not_moving": "while stationary",
             "physical_damage_reduction_percent_per_power_charge": "per Power Charge",
             "physical_damage_reduction_percent_per_frenzy_charge": "per Frenzy Charge",
             "physical_damage_reduction_%_while_affected_by_herald_of_purity": "while affected by Herald of Purity",
             "additional_physical_damage_reduction_%_during_flask_effect": "during any Flask Effect"}
# stat -> the client's wording of the condition or count the build declares.
WORDING = {**{s: w for s, (_, w) in ARMOUR.items() if w}, **{s: w for s, w in REDUCTION.items() if w},
           "physical_damage_taken_+%_while_moving": "while moving", "physical_damage_taken_+%_per_rage": "for Every Rage",
           "damage_taken_+%_per_frenzy_charge": "per Frenzy Charge", "hand_wraps_damage_taken_+%_final_while_cursed": "while Cursed"}


def _shifts():
    out = {}
    for target in ("fire", "cold", "lightning", "chaos"):
        out[f"physical_damage_taken_%_as_{target}"] = (("physical",), target, 1)
        out[f"physical_hit_and_dot_damage_%_taken_as_{target}"] = (("physical",), target, 1)
    for source in ELEMENTS:
        for target in ELEMENTS:
            if source != target:
                out[f"{source}_hit_and_dot_damage_%_taken_as_{target}"] = ((source,), target, 1)
                out[f"{source}_damage_taken_%_as_{target}"] = ((source,), target, 1)
    out["all_damage_taken_%_as_fire_damage"] = (("physical", "lightning", "cold", "chaos"), "fire", 1)
    out["all_damage_taken_%_as_chaos_damage"] = (("physical", *ELEMENTS), "chaos", 1)
    out["elemental_damage_taken_%_as_chaos"] = (ELEMENTS, "chaos", 1)
    out["elemental_hit_damage_taken_%_as_physical"] = (ELEMENTS, "physical", 1)
    out["base_fire_hit_damage_taken_%_as_physical"] = (("fire",), "physical", 1)
    out["base_fire_hit_damage_taken_%_as_physical_value_negated"] = (("fire",), "physical", -1)
    return out


SHIFT = _shifts()
RANDOM_ELEMENT = {"physical_damage_from_hits_%_taken_as_random_element": "physical",
                  "chaos_damage_from_hits_%_taken_as_random_element": "chaos"}
CRIT = "base_self_critical_strike_multiplier_-%"
BYPASS = "base_all_damage_bypass_energy_shield_%"
BYPASS_CHAOS = "base_chaos_damage_bypass_energy_shield_%"
BYPASS_HALF = "hit_damage_bypass_energy_shield_%_when_below_half_energy_shield"
NO_BYPASS = "unique_body_armour_shavronnes_wrappings_damage_cannot_bypass_energy_shield"
CHAOS_NORMAL = "base_chaos_damage_does_not_damage_energy_shield_extra_hard"
CHAOS_NORMAL_NOT_LOW = "chaos_damage_does_not_damage_energy_shield_extra_hard_while_not_low_life"
# Resistances the community score does not read: 0x2721610, 0x271f1b0, 0x271f8f0, 0x2723420. (The Fire and Lightning, and Cold and Lightning
# pairs are rows of the round 3 stat lexicon.)
RESIST = {"fire_damage_resistance_%_when_on_low_life": (("fire",), "low_life")}
NO_RESIST = {"your_elemental_resistances_do_not_exist": ELEMENTS, "your_lightning_resistance_does_not_exist": ("lightning",),
             "zero_chaos_resistance": ("chaos",)}


@dataclass
class Terms:
    """The sums of a build. increased: [(types, percent, state)]; more: [(types, percent, state)]; shift: {source: {target: percent}};
    bypass: percent of every type; resist: [(types, percent, state)]; no_resist: types whose resistance is 0."""

    armour: dict = field(default_factory=dict)
    armour_chaos_full_es: float = 0
    increased: list = field(default_factory=list)
    more: list = field(default_factory=list)
    flat: dict = field(default_factory=dict)
    shift: dict = field(default_factory=dict)
    reduction: float = 0
    crit: float = 0
    bypass: float = 0
    bypass_chaos: float = 0
    bypass_half: float = 0
    no_bypass: bool = False
    chaos_normal: bool = False
    chaos_normal_not_low: bool = False
    resist: list = field(default_factory=list)
    no_resist: tuple = ()
    immune: tuple = ()  # types that deal nothing (Chaos Inoculation), set by the caller
    consumed: list = field(default_factory=list)  # (source, stat, value)
    skipped: list = field(default_factory=list)   # (source, stat, value, reason)


def _add(d, k, v):
    d[k] = d.get(k, 0) + v


def drop(terms, stat):
    """Take a more damage taken stat out of `terms` that another rule has applied to the pools."""
    for row in [r for r in terms.consumed if r[1] == stat]:
        types, state = MORE[stat]
        terms.more.remove((types, row[2], state))
        terms.consumed.remove(row)


def read(raw, source="", conditions=frozenset(), counts=None):
    """`Terms` of the raw rows [(source, stat, value)] against a hit of kind `source` (`incoming.HIT_SOURCES`, "" when undeclared).
    conditions, counts: the declared ones of the build, in the client's wording."""
    if source and source not in incoming.HIT_SOURCES:
        raise ValueError(f"unknown hit source: {source}")
    t = Terms()
    for row in raw:
        _, stat, v = row
        if not v:
            continue
        sources, wording = None, WORDING.get(stat)
        if stat in INCREASED:
            types, sources, state = INCREASED[stat]
        elif stat in FLAT:
            kind, sources = FLAT[stat]
        elif stat in ARMOUR:
            types = ARMOUR[stat][0]
        elif stat not in REDUCTION and stat not in OTHER:
            continue
        if sources is not None and source not in sources:
            t.skipped.append((*row, "the enemy hit declares no kind" if not source else f"not for a hit of kind {source}"))
            continue
        if wording is not None:
            why, factor = modifiers.resolve({"requires": (wording,), "value": v}, conditions, counts or {})
            if why:
                t.skipped.append((*row, f"needs the declared condition: {wording}"))
                continue
            v = v * factor
        if stat in INCREASED:
            t.increased.append((types, v, state))
        elif stat in FLAT:
            _add(t.flat, kind, v)
        elif stat in ARMOUR:
            for k in types:
                _add(t.armour, k, v)
        elif stat in REDUCTION:
            t.reduction += v
        elif stat in MORE:
            types, state = MORE[stat]
            t.more.append((types, v, state))
        elif stat == INFLUX:
            t.more.append((TYPES, INFLUX_PCT, None))
        elif stat in ARMOUR_WHOLE:
            _add(t.armour, ARMOUR_WHOLE[stat], 100)
        elif stat == ARMOUR_CHAOS_FULL_ES:
            t.armour_chaos_full_es += v
        elif stat in SHIFT:
            origins, target, sign = SHIFT[stat]
            for k in origins:
                _add(t.shift.setdefault(k, {}), target, sign * v)
        elif stat in RANDOM_ELEMENT:
            for k in ELEMENTS:
                _add(t.shift.setdefault(RANDOM_ELEMENT[stat], {}), k, v / 3)
        elif stat == CRIT:
            t.crit -= v
        elif stat == BYPASS:
            t.bypass += v
        elif stat == BYPASS_CHAOS:
            t.bypass_chaos += v
        elif stat == BYPASS_HALF:
            t.bypass_half += v
        elif stat == NO_BYPASS:
            t.no_bypass = True
        elif stat == CHAOS_NORMAL:
            t.chaos_normal = True
        elif stat == CHAOS_NORMAL_NOT_LOW:
            t.chaos_normal_not_low = True
        elif stat in RESIST:
            t.resist.append((*RESIST[stat][:1], v, RESIST[stat][1]))
        elif stat in NO_RESIST:
            t.no_resist += NO_RESIST[stat]
        t.consumed.append(tuple(row))
    return t


OTHER = frozenset((*MORE, INFLUX, *ARMOUR_WHOLE, ARMOUR_CHAOS_FULL_ES, *SHIFT, *RANDOM_ELEMENT, CRIT, BYPASS, BYPASS_CHAOS, BYPASS_HALF,
                   NO_BYPASS, CHAOS_NORMAL, CHAOS_NORMAL_NOT_LOW, *RESIST, *NO_RESIST))


@dataclass(frozen=True)
class State:
    """What holds when a hit arrives. fresh: the share of such hits with no hit taken in the past 4 seconds (0 to 1)."""

    low_life: bool = False
    full_es: bool = False
    half_es: bool = False  # Energy Shield below half
    savage: bool = False
    fresh: float = 0.0


def _weight(state, name):
    if name is None:
        return 1.0
    return {"low_life": float(state.low_life), "full_es": float(state.full_es), "fresh": state.fresh, "hit": 1 - state.fresh,
            "savage": float(state.savage) * (1 - state.fresh)}[name]


def _shifted(terms, raw):
    if not terms.shift:
        return raw
    out = {k: 0.0 for k in TYPES}
    for k in TYPES:
        parts = {t: max(p, 0) for t, p in terms.shift.get(k, {}).items()}
        out[k] += raw.get(k, 0) * max(1 - sum(parts.values()) / 100, 0)
        for target, pct in parts.items():
            out[target] += raw.get(k, 0) * pct / 100
    return out


def resistances(terms, state, capped, totals):
    """{type: resistance}: `capped` (type -> what the pools hold) with the resistance terms. totals: {type: (uncapped, maximum)}."""
    out = dict(capped)
    for types, v, when in terms.resist:
        if _weight(state, when):
            for k in types:
                total, top = totals[k]
                totals = {**totals, k: (total + v, top)}
                change = min(total + v, top) - min(total, top)  # what the capped value gains; flasks may have changed `capped`
                out[k] = max(out.get(k, 0) + change, incoming.RESIST_FLOOR)
    for k in terms.no_resist:
        out[k] = 0
    return out


def evade_chance(defences, hit, rules):
    """The chance to evade the hit with the cap and the rolls of `combat.client_rules`."""
    return incoming.evade_chance(defences.evasion, hit.accuracy, rules=rules, cap=getattr(defences, "evade_cap", None),
                                 rolls=getattr(defences, "evade_rolls", 0))


def per_hit(defences, hit, terms, state, *, rules, totals=None):
    """{type: damage} of one hit that lands, before Energy Shield, in the order: critical strikes, damage taken as, armour, resistance, flat,
    increased and more damage taken, block and deflection (expected). defences: `incoming.Defences`; its `armour_elemental` is replaced by
    the terms, its other fields (ascendancy rules, block, flasks) count beside them."""
    evade = evade_chance(defences, hit, rules)
    crit = max(min(hit.crit_chance * (1 - evade / 100), 100), 0)
    effect = 1 + crit / 100 * (hit.crit_bonus * max(1 + terms.crit / 100, 0) / 100)
    raw = _shifted(terms, incoming.converted(defences, dict(hit.damage)))
    resist = resistances(terms, state, dict(defences.resistances), totals or {})
    pen, multiplier = dict(hit.penetration), dict(getattr(defences, "taken", ()))
    out, cap = {}, rules.player_physical_cap
    armour = defences.armour * getattr(defences, "armour_factor", 1)
    rating = {"physical": getattr(defences, "physical_rating", 0), **dict.fromkeys(ELEMENTS, getattr(defences, "elemental_rating", 0))}
    for k in TYPES:
        damage = raw.get(k, 0) * effect * (1 - hit.reduced_pct / 100)
        if damage <= 0 or k in terms.immune:
            continue
        share = 100 if k == "physical" else terms.armour.get(k, 0) + (getattr(defences, "armour_chaos", 0) if k == "chaos" else 0)
        if k == "chaos" and state.full_es:
            share += terms.armour_chaos_full_es
        top = min(cap, getattr(defences, "physical_cap", 100)) if k == "physical" else cap
        reduct, against = 0, armour * max(share, 0) / 100 + rating.get(k, 0)
        if against > 0:
            reduct = min(top, incoming.armour_reduction(against, damage))
        if k == "physical":
            reduct = min(top, reduct + getattr(defences, "reduction", 0) + terms.reduction)
            left = damage * (1 - max(min(top, reduct - hit.overwhelm), 0) / 100) if reduct >= 0 else damage * (1 - reduct / 100)
        else:
            left = max(damage * (1 - reduct / 100) * incoming._resist_multiplier(resist.get(k, 0), pen.get(k, 0)), 0)
        left = max(left + terms.flat.get(k, 0), 0)
        inc = sum(v * _weight(state, when) for types, v, when in terms.increased if k in types)
        left *= max(1 + inc / 100, 0) * multiplier.get(k, 1)
        for types, v, when in terms.more:
            w = _weight(state, when) if k in types else 0
            left *= 1 - w + w * max(1 + v / 100, 0)
        out[k] = left
    block = incoming.block_chance_of(defences, hit)
    deflect = (incoming.deflect_chance(getattr(defences, "deflection", 0), hit.accuracy, getattr(defences, "deflect_rolls", 0))
               if getattr(hit, "source", "") in incoming.DEFLECTED else 0)
    through = (1 - block * getattr(defences, "block_effect", 100) / 10000) * (1 - deflect * getattr(defences, "deflect_effect", 0) / 10000)
    return {k: v * through for k, v in out.items()}


def spend(pools, damage, terms, state, first=None, eternal=False):
    """(life, energy shield, mana) after `damage`, and the damage left when Life is gone. Chaos first; Energy Shield, Mana, then Life.
    first: {type: percent of the damage to Life that Mana takes} (default all of it). eternal: Life cannot change by a hit that finds Energy
    Shield."""
    life, es, mana = pools
    over, held = 0.0, eternal and es > 0
    for k in reversed(TYPES):
        rest = damage.get(k, 0)
        if not rest:
            continue
        cost = CHAOS_ES_MULTIPLIER if k == "chaos" else 1
        if k == "chaos" and (terms.chaos_normal or (terms.chaos_normal_not_low and not state.low_life)):
            cost = 1
        skip = 0
        if not terms.no_bypass:
            skip = terms.bypass + (terms.bypass_chaos if k == "chaos" else 0) + (terms.bypass_half if state.half_es else 0)
            skip = max(min(skip, 100), 0)
        if es > 0:
            used = min(rest * (1 - skip / 100), es / cost)
            es = max(es - used * cost, 0)
            rest -= used
        if held:
            continue
        used = min(rest * (100 if first is None else first[k]) / 100, mana)
        mana -= used
        rest -= used
        used = min(rest, life)
        life -= used
        over += rest - used
    return (life, es, mana), over


@dataclass(frozen=True)
class Walk:
    """hits: hits that land until death (the last one counted by the share of it that kills, inf when never). first, last: damage per type
    of the first hit and of the hit that kills. low_life_at: the hits taken when Low Life begins (None: it never does)."""

    hits: float
    first: dict
    last: dict
    low_life_at: float | None


def fresh_share(evade_pct, hit_rate):
    """The share of the enemy's hits that find nobody hit in the past 4 seconds: every attempt of those seconds was evaded."""
    if not hit_rate:
        return 0.0
    return (evade_pct / 100) ** math.floor(RECENT_S * hit_rate + 1e-9)


def walk(defences, hit, terms, *, rules, max_life=None, totals=None):
    """`Walk` against the repeating hit. max_life: the maximum the Low Life threshold is a share of (default: the Life pool).
    The pool order of the ascendancy rules (`defences.order`) counts here, except its bypass (the terms hold it) and its delayed damage
    (`PoolOrder.delayed`, the caller's)."""
    order = getattr(defences, "order", None)
    top = max_life or defences.life
    low = top * LOW_LIFE_PCT / 100
    full = defences.energy_shield
    steady = fresh_share(evade_chance(defences, hit, rules), hit.hit_rate)
    pools = (float(defences.life), float(full), float(defences.mana if defences.mana_share else order.mana if order else 0))
    n, savage, first, low_at, fresh = 0.0, False, None, None, 1.0
    eternal = order is not None and order.eternal
    # Mana before Life while it is the higher pool: it pays (100), Life pays (0), and once they have met they fall together ("met").
    higher = None
    if order is not None and order.mana_while_higher:
        higher = 100 if pools[2] > pools[0] else 0 if pools[2] < pools[0] else "met"

    def mana_first():
        if order is None or defences.mana_share:
            return None
        if higher is not None:
            return dict.fromkeys(TYPES, 100 * pools[2] / (pools[2] + pools[0]) if higher == "met" else higher)
        return {k: min(max(order.mana_first_elemental if k in ELEMENTS else order.mana_first, 0), 100) for k in TYPES}

    def state():
        life, es, _ = pools
        return State(life <= low, bool(full) and es >= full, bool(full) and es < full / 2, savage, fresh)
    while True:
        now = state()
        if now.low_life and low_at is None:
            low_at = n
        damage = per_hit(defences, hit, terms, now, rules=rules, totals=totals)
        first = damage if first is None else first
        after, over = spend(pools, damage, terms, now, mana_first(), eternal)
        if after[0] <= 1e-9:
            total = sum(damage.values())
            return Walk(n + 1 - (over / total if total else 0), first, damage, low_at)
        lost = [a - b for a, b in zip(pools, after)]
        pools, fresh, savage = after, steady, lost[0] >= top * SAVAGE_PCT / 100
        n += 1
        if higher in (0, 100) and (pools[2] > pools[0]) != (higher == 100):
            higher = "met"
            continue
        if state() != now:
            continue
        if not any(lost):
            return Walk(math.inf, first, damage, low_at)
        # The same hit repeats while no pool reaches the next bound.
        bounds = (low if pools[0] > low else 0, full / 2 if pools[1] >= full / 2 else 0, 0)
        more = min(math.floor((p - b) / d + 1e-12) for p, b, d in zip(pools, bounds, lost) if d > 0)
        if higher in (0, 100) and lost[0] != lost[2]:
            more = min(more, math.floor(abs(pools[2] - pools[0]) / abs(lost[2] - lost[0]) + 1e-12))
        more = more - 1 if more >= 1 else 0  # the hit that reaches a bound is taken by itself
        if more:
            pools = tuple(max(p - d * more, 0) for p, d in zip(pools, lost))
            n += more


def claims():
    """{stat id: (status, reader, reason)} of the mod and passive stats `score_hit_taken` turns into the hits to die."""
    def why(stat):
        sources = INCREASED[stat][1] if stat in INCREASED else FLAT[stat][1] if stat in FLAT else None
        kind = f"declared as {' or '.join(sources)}" if sources else "(damage per type, accuracy, rate)"
        return f"needs an enemy hit {kind}" + (f"; the build declares \"{WORDING[stat]}\"" if stat in WORDING else "")
    stats = [*INCREASED, *FLAT, *ARMOUR, *REDUCTION, *OTHER]
    return {s: ("modeled_declared" if s in WORDING else "modeled", READER, why(s)) for s in stats}
