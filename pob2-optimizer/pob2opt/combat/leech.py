"""Leech, recovery on hit and on kill, and regeneration of a build (#354). Opt-in: nothing calls it unless
`ClientScorer(leech=)` is given a `catalog.leech/1` snapshot; `survival["recovery"]` then carries its report and the survival
timeline uses its rates.

Client data only: the KeywordPopups text of Leech, the damage cap and the monster Leech Resistance, Character.ot and GameConstants for
the regeneration constants (see catalog/leech.py), and the stat ids of VOCAB read from the nodes and worn items by id. The client states
these rules and the engine applies them as written:
* A hit's leech recovers a percentage of the damage dealt over one second (`leech_duration_s`), as modified by "faster" and "slower".
* A hit above 40,000 total damage counts as 40,000, the damage types keeping their ratios. The text says "hits", so the cap is applied to
  the normal hit and to the critical hit apart (`crit_after`), then the expected value is taken.
* Only one instance of a resource's leech recovers at a time; all of it is removed when the pool is full.
* Monsters have a Leech Resistance by level (`LeechResistance`, permyriad).
The client does not say how these combine, nor which hit's instance is the one that recovers, nor whether monster resistance cuts the
amount or the rate. The choices below are the engine's. The data dump and the executable hold no maximum leech rate (no constant, no
stat); the only limit is the single instance.

Engine model choices:
* The damage of a hit is its damage after the enemy's mitigation. The normal and the critical hit are capped apart and the leech is
  their expected value; the scorer derives the critical hit as the normal hit times the crit multiplier (an approximation: the enemy's
  mitigation of the larger hit is not redone). The cap is not applied to each roll of the damage range.
* Leech per hit = sum over damage types of damage x share / 100, x (1 + increased amount / 100) x (1 - resistance / 10000). The share of
  a type is the stat's own (physical for attack leech, every type for spell leech), the types of "also recovers based on" stats get the
  physical share, and "instead" replaces physical by the named type. Attack stats need an Attack, spell stats a non-Attack. A
  weapon's local stat counts when the weapon is the hand that strikes. The increased amount is the sum of the matching stats.
* Duration = one second / (1 + increased speed / 100) (at least 1 / 100). Instances = duration x hits per second, the expected number of
  instances alive at once. With one instance at a time the over-time rate is amount / duration x min(instances, 1) x recovery rate
  (hits per second = uses per second x strikes x hit chance). The expected hit is used whatever the number of instances: no roll of
  the strongest of several. The maximum rate of one resource is amount / duration (reached from one hit per duration).
* Instant share = the "% of Leech is Instant" stat, 1 for a weapon's instant stat, plus the critical chance for instant on critical
  (at most 1). The instant part is recovered at once at the hit rate and has no recovery rate factor.
* Recovery rate (increased Life, Mana and Energy Shield recovery rate, and Mind Over Matter's 50% less Mana recovery) applies to
  leech over time and regeneration, not to the instant part, on hit or on kill.
* Regeneration: Life = (flat per minute / 60 + maximum Life x percent per minute / 6000) x (1 + regeneration and recovery increases / 100).
  Mana = (maximum Mana x the client rate / 6000 + flat / 60) x the same. Energy Shield recharge = maximum x the client rate / 6000 x
  (1 + (recharge increases + recovery increases) / 100), one sum as in the executable (0x2656f70), after a delay of (client delay - sooner) / (1 + faster / 100). Nothing is
  rounded.
* On hit: a flat amount per landed hit (hit rate). On kill: flat, per character level and percent of the maximum per kill, times a
  declared kill rate (`Scenario.kill_rate`, no client value). Both average rates, not paced.
* Conversion: Life leech converted to Energy Shield leech moves its amount, speed and instants to Energy Shield.
* Vaal Pact (`keystone_vaal_pact`, client text "50% more amount of Life Leeched, Leech Life 67% less quickly, Cannot Recover Life other than
  from Leech, Life Leech effects are not removed when Unreserved Life is Filled"): Life leech amount x 1.5, Life leech speed x 0.33 (the
  executable's multiplier for "67% less"), Life regeneration, Life on hit and Life on kill are 0. Not being removed at full Life changes nothing here.
* `cannot_leech_or_regenerate_mana` ("Cannot Leech or Regenerate Mana") blocks Mana leech and Mana regeneration.
* Monster Leech Resistance: the two client columns are equal at every level, so which column a rarity uses does not matter to the number.
  Whether Rare and Unique monsters add resistance (the executable has a stat for it) is unverified and not applied.
* Not read (UNMODELLED, `unread`): leech overflow, excess to Energy Shield, delay override, thorns and conditional stats (while
  stationary, per rage, recently and so on), leech from jewels and sockets (only nodes and worn mods are read), bleeding-only
  leech, remnants and Flasks (see combat.flasks).
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

SCHEMA = "leech/1"
TYPES = ("physical", "fire", "cold", "lightning", "chaos")
RESOURCES = ("life", "mana", "energy_shield")


@dataclass(frozen=True)
class Scenario:
    """Inputs the client does not give: the enemy's level and rarity (Leech Resistance) and kills per second."""

    enemy_level: int | None = None
    rarity: str = "Normal"
    kill_rate: float = 0.0

    def __post_init__(self):
        if self.enemy_level is not None and (type(self.enemy_level) is not int or self.enemy_level < 1):
            raise ValueError("enemy_level: expected an integer >= 1")
        if self.rarity not in ("Normal", "Magic", "Rare", "Unique"):
            raise ValueError("rarity: Normal, Magic, Rare or Unique")
        if isinstance(self.kill_rate, bool) or not isinstance(self.kill_rate, (int, float)) or not 0 <= self.kill_rate < float("inf"):
            raise ValueError("kill_rate: expected a finite number >= 0")


def _zero():
    return {r: Fraction(0) for r in RESOURCES}


def read(snapshot, raw, hand="Weapon 1"):
    """The vocabulary stats of `raw` ((source, stat id, value), ...) as sums. A local stat counts only from the worn item in slot `hand`
    (item sources read `item:<slot>:<mod id>`). Returns (inputs, unread) where unread lists (source, stat) the model names and does not read."""
    from ..catalog.leech import UNMODELLED, VOCAB
    inp = {"pct": {}, "also": {r: set() for r in RESOURCES}, "instead": {r: set() for r in RESOURCES}, "amount_inc": _zero(),
           "rate_inc": _zero(), "instant": _zero(), "instant_hand": set(), "instant_crit": set(), "cannot": set(), "convert": {},
           "hit": {}, "kill": _zero(), "kill_pct": _zero(), "kill_level": _zero(), "regen_flat": _zero(), "regen_percent": _zero(),
           "regen_inc": _zero(), "recovery_inc": _zero(), "recharge_inc": Fraction(0), "delay_faster": Fraction(0),
           "delay_sooner": Fraction(0), "no_regen": set(), "vaal_pact": False}
    unread = []
    seen = []
    for source, stat, value in raw:
        spec = VOCAB.get(stat)
        if spec is None:
            if stat in UNMODELLED:
                unread.append((source, stat))
            continue
        local = stat.startswith("local_")
        if local and source != f"item:{hand}" and not source.startswith(f"item:{hand}:"):
            continue
        v = Fraction(value)
        role = spec[0]
        seen.append(stat)
        if role == "amount":
            _, res, types, scope, _local = spec
            slot = inp["pct"].setdefault((res, scope), {})
            for t in types:
                slot[t] = slot.get(t, Fraction(0)) + v / 10000  # permyriad to a fraction
        elif role in ("amount_inc", "rate_inc"):
            for r in (RESOURCES if spec[1] == "all" else (spec[1],)):
                inp[role][r] += v
        elif role == "also":
            inp["also"][spec[1]] |= set(spec[2])
        elif role == "instead":
            inp["instead"][spec[1]] |= set(spec[2])
        elif role == "instant":
            for r in RESOURCES:
                inp["instant"][r] += v
        elif role == "instant_hand":
            inp["instant_hand"].add(spec[1])
        elif role == "instant_crit":
            inp["instant_crit"] |= set(RESOURCES)
        elif role == "cannot":
            inp["cannot"] |= set(RESOURCES if spec[1] == "all" else (spec[1],))
            if stat == "cannot_leech_or_regenerate_mana":
                inp["no_regen"].add("mana")
        elif role == "vaal_pact":
            inp["vaal_pact"] = True
        elif role == "convert":
            inp["convert"][spec[1]] = spec[2]
        elif role == "hit":
            for r in (spec[1] if isinstance(spec[1], tuple) else (spec[1],)):
                inp["hit"][(r, spec[2])] = inp["hit"].get((r, spec[2]), Fraction(0)) + v
        elif role in ("kill", "kill_pct", "kill_level", "regen_flat", "regen_percent"):
            inp[role][spec[1]] += v
        elif role in ("regen_inc", "recovery_inc"):
            for r in spec[1]:
                inp[role][r] += v
        elif role == "recharge_inc":
            inp["recharge_inc"] += v
        elif role == "delay_faster":
            inp["delay_faster"] += v
        elif role == "delay_sooner":
            inp["delay_sooner"] += v
        elif role == "no_regen":
            inp["no_regen"].add(spec[1])
    return inp, sorted(set(unread)), sorted(set(seen))


def resistance_permyriad(snapshot, scenario, rarity=None):
    """The monster Leech Resistance (permyriad) at the scenario's level, 0 with no level declared is refused by the caller."""
    level = scenario.enemy_level
    rare = (rarity or scenario.rarity) in ("Rare", "Unique")
    table = snapshot["leech_resistance_rare_unique" if rare else "leech_resistance"]
    return table[min(level, len(table)) - 1]


def _types_of(inp, resource, scope):
    """{type: share as a fraction} the resource's leech reads for a hit of `scope`."""
    base = dict(inp["pct"].get((resource, scope), {}))
    if scope == "attack" and base.get("physical"):
        share = base["physical"]
        if inp["instead"][resource]:
            base = {t: share for t in inp["instead"][resource]}
        for t in inp["also"][resource]:
            base[t] = base.get(t, Fraction(0)) + share
    return base


def _capped(after, cap):
    """({type: damage scaled to the cap}, scale): a hit above `cap` counts as `cap`, the type ratios kept."""
    total = float(sum(Fraction(v) for v in after.values()))
    scale = min(1.0, cap / total) if total > 0 else 1.0
    return {t: float(Fraction(v)) * scale for t, v in after.items()}, scale


def hit_leech(snapshot, inp, after, hit_rate, crit_chance, scope, scenario, flags=frozenset(), hand_instant=True, crit_after=None):
    """{resource: report} of the leech of one skill. after: {type: damage of one normal hit after mitigation}; crit_after: the same for a
    critical hit (default: the normal hit); the cap applies to each, the leech is their expected value. hit_rate: landed hits per
    second; crit_chance: 0..1; scope: "attack" or "spell"."""
    rules = snapshot["rules"]
    cap = rules["leech_damage_cap"]
    normal, s1 = _capped(after, cap)
    crit, s2 = _capped(crit_after if crit_after is not None else after, cap)
    res_pm = resistance_permyriad(snapshot, scenario)
    effect = max(1 - res_pm / 10000, 0)
    out = {}
    moves = inp["convert"]
    pact = inp["vaal_pact"]
    for src in ("life", "mana", "energy_shield"):
        dst = moves.get(src, src)
        shares = _types_of(inp, src, scope)
        crit_part = 0.0 if src in inp.get("no_crit", ()) else crit_chance  # "Cannot Leech Life from Critical Hits" (combat.sustain)
        by_type = {t: ((1 - crit_chance) * normal.get(t, 0.0) + crit_part * crit.get(t, 0.0)) * float(share)
                   for t, share in shares.items()}
        raw = sum(by_type.values())
        if not shares or raw <= 0 or src in inp["cannot"] or dst in inp["cannot"]:
            continue
        by_type = {t: v for t, v in by_type.items() if v}
        amount_mod = max(1 + float(inp["amount_inc"][src]) / 100, 0)
        rate_mod = max(1 + float(inp["rate_inc"][src]) / 100, 0.01)
        if pact and src == "life":
            amount_mod *= 1 + rules["vaal_pact_more_amount_percent"] / 100
            rate_mod = max(rate_mod * (1 - rules["vaal_pact_slower_percent"] / 100), 0.01)
        per_hit = raw * amount_mod * effect
        duration = rules["leech_duration_s"] / rate_mod
        recovery = 1 + float(inp["recovery_inc"][dst]) / 100
        if dst == "mana" and "mana_recovery_halved" in flags:
            recovery *= 0.5
        share = float(inp["instant"][src]) / 100
        if hand_instant and src in inp["instant_hand"]:
            share = 1.0
        if src in inp["instant_crit"]:
            share += crit_chance
        share = min(max(share, 0.0), 1.0)
        if share >= 1:
            duration = 0.0
        instances = duration * hit_rate
        over_amount = per_hit * (1 - share)
        over_rate = over_amount / duration * recovery * min(instances, 1.0) if duration > 0 else 0.0
        instant_rate = per_hit * share * hit_rate
        row = out.setdefault(dst, {"resource": dst, "amount_per_hit": 0.0, "duration_s": duration, "instances": instances,
                                   "instant_share": share, "over_time_rate": 0.0, "instant_rate": 0.0, "rate": 0.0,
                                   "max_rate": 0.0, "by_type": {}, "damage_capped": s1 < 1.0 or s2 < 1.0,
                                   "resistance_permyriad": res_pm, "recovery_factor": recovery, "vaal_pact": bool(pact and src == "life")})
        row["amount_per_hit"] += per_hit
        row["over_time_rate"] += over_rate
        row["instant_rate"] += instant_rate
        row["rate"] += over_rate + instant_rate
        row["max_rate"] += over_amount / duration * recovery if duration > 0 else 0.0
        for t, v in by_type.items():
            row["by_type"][t] = row["by_type"].get(t, 0.0) + v * amount_mod * effect
    return out


def regeneration(snapshot, inp, pools, flags=frozenset()):
    """{resource: {"per_second", ...}} of the Life and Mana regeneration, the Energy Shield recharge and its delay for `pools`
    ({"life", "mana", "energy_shield"} maxima)."""
    g = snapshot["regen"]
    life_inc = float(inp["regen_inc"]["life"] + inp["recovery_inc"]["life"])
    life_base = float(inp["regen_flat"]["life"]) / 60 + pools["life"] * float(inp["regen_percent"]["life"]) / 6000
    life = 0.0 if ("life" in inp["no_regen"] or inp["vaal_pact"]) else life_base * (1 + life_inc / 100)
    mana_inc = float(inp["regen_inc"]["mana"] + inp["recovery_inc"]["mana"])
    mana_more = 0.5 if "mana_recovery_halved" in flags else 1.0
    mana_base = pools["mana"] * g["mana_per_minute_percent"] / 6000 + float(inp["regen_flat"]["mana"]) / 60
    mana = 0.0 if "mana" in inp["no_regen"] else mana_base * (1 + mana_inc / 100) * mana_more
    es_base = pools["energy_shield"] * g["es_recharge_per_minute_percent"] / 6000
    es_rate = es_base * max(1 + float(inp["recharge_inc"] + inp["recovery_inc"]["energy_shield"]) / 100, 0)
    sooner = float(inp["delay_sooner"]) / 1000
    delay = max(g["es_recharge_delay_ms"] / 1000 - sooner, 0) / max(1 + float(inp["delay_faster"]) / 100, 0.01)
    return {"life": {"per_second": life, "base": life_base, "increase": life_inc},
            "mana": {"per_second": mana, "base": mana_base, "increase": mana_inc, "more": mana_more},
            "energy_shield": {"per_second": es_rate, "base": es_base, "delay_s": delay, "sooner_s": sooner,
                              "faster_percent": float(inp["delay_faster"])}}


def on_hit_and_kill(inp, pools, hit_rate, scope, level, scenario):
    """({resource: per second from hits}, {resource: per second from kills})."""
    hit = {r: 0.0 for r in RESOURCES}
    kill = {r: 0.0 for r in RESOURCES}
    for (r, sc), v in inp["hit"].items():
        if sc == scope:
            hit[r] += float(v) * hit_rate
    for r in RESOURCES:
        per_kill = float(inp["kill"][r]) + float(inp["kill_level"][r]) * level + pools[r] * float(inp["kill_pct"][r]) / 100
        kill[r] = per_kill * scenario.kill_rate
    if inp["vaal_pact"]:  # "Cannot Recover Life other than from Leech"
        hit["life"] = kill["life"] = 0.0
    return hit, kill


def report(snapshot, raw, pools, after, hit_rate, crit_chance, scope, level, scenario, flags=frozenset(), hand="Weapon 1", crit_after=None,
           adjust=None):
    """The leech, regeneration, on hit and on kill recovery of one build and skill. pools: maxima of life, mana, energy_shield;
    after, crit_after: {type: damage of a normal and of a critical hit after mitigation}; hit_rate: landed hits per second; scope: "attack" or "spell".
    adjust: a function that adds the terms of `combat.sustain` to the inputs `read` returns (None changes nothing)."""
    if scenario.enemy_level is None:
        raise ValueError("the leech scenario needs enemy_level (Leech Resistance depends on it)")
    inp, unread, seen = read(snapshot, raw, hand)
    if adjust is not None:
        adjust(inp)
    leech = hit_leech(snapshot, inp, after, hit_rate, crit_chance, scope, scenario, flags, crit_after=crit_after)
    regen = regeneration(snapshot, inp, pools, flags)
    hit, kill = on_hit_and_kill(inp, pools, hit_rate, scope, level, scenario)
    per_s = {}
    for r in RESOURCES:
        base = regen[r]["per_second"] if r != "energy_shield" else 0.0
        per_s[r] = base + leech.get(r, {}).get("rate", 0.0) + hit[r] + kill[r]
    return {"schema": SCHEMA, "leech": leech, "regeneration": regen, "on_hit": hit, "on_kill": kill, "per_second": per_s,
            "recharge_per_second": regen["energy_shield"]["per_second"], "recharge_delay_s": regen["energy_shield"]["delay_s"],
            "stats_read": seen, "unread": unread, "scenario": {"enemy_level": scenario.enemy_level, "rarity": scenario.rarity,
                                                               "kill_rate": scenario.kill_rate}}


def survives(pools, hit, rules, window_s, rates, recharge_per_s=0.0, recharge_delay_s=0.0, between=None, life_floor=None):
    """The hits-to-die search of `incoming.survival` as a timeline with recovery: a hit every 1 / (hit rate x (1 - evade chance)) seconds
    (the first after one interval), each taking its `taken_per_hit` damage after block and deflection. Between hits Life, Mana (only a pool
    that takes damage first) and Energy Shield gain `rates` ({"life", "mana", "energy_shield"} per second, capped at the pool), and the
    Energy Shield recharge adds `recharge_per_s` once `recharge_delay_s` has passed since the last hit that took Energy Shield or Life.
    The pools reported are those at the end of the window. Returns {"survives", "died_at_s", "life_left", "energy_shield_left"}.
    between (#392): replaces the recovery between two hits: a function (life, energy shield, mana or None, start, end, last hit) that returns
    the same three pools, the time the recharge delay started and the time of death or None (damage over time, `combat.dot_taken`).
    life_floor (#316): a negative Life rate stops there (Life spent on a skill). None: no floor (a burn).
    window_s: seconds, or a `window.Window`, which also decides when a death counts. died_at_s is when the killing hit lands, at most the end."""
    from . import incoming, window as win
    fight = win.of(window_s)
    window_s = fight.end
    inc = incoming.taken_per_hit(pools, hit, rules=rules)
    taken = {k: v * inc.damage_chance / 100 for k, v in inc.taken.items()}
    taken = {k: v for k, v in taken.items() if v > 0}
    block = inc.block_chance / 100
    gain = tuple(g * block for g in incoming._opt(pools, "block_gain", (0, 0, 0)))
    dt = 1 / (hit.hit_rate * (1 - inc.evade_chance / 100))
    life, es = float(pools.life), float(pools.energy_shield)
    mana = [float(pools.mana)] if pools.mana_share else None
    t, last = 0.0, 0.0
    for _ in range(200_000):
        start = t
        t += dt
        end = min(t, window_s)
        step = end - start
        if between is not None:
            life, es, left, last, died = between(life, es, None if mana is None else mana[0], start, end, last)
            if mana is not None:
                mana[0] = left
            if died is not None:
                return {"survives": False, "died_at_s": fight.shown(died), "life_left": 0.0, "energy_shield_left": es}
        else:
            low = -float("inf") if life_floor is None else min(life, life_floor)
            life = min(pools.life, max(life + rates["life"] * step, low))
            es_gain = rates["energy_shield"] * step
            if recharge_per_s:
                ready = max(start, last + recharge_delay_s)
                es_gain += recharge_per_s * max(end - ready, 0.0)
            es = min(pools.energy_shield, es + es_gain)
            if mana is not None:
                mana[0] = min(pools.mana, mana[0] + rates["mana"] * step)
        before = (life, es)
        life, es, overkill = incoming._reduce(life, es, dict(taken), mana, incoming._opt(pools, "bypass", ()))
        if life <= 0 and fight.dies(win.death(t, dt, overkill, taken)):
            return {"survives": False, "died_at_s": fight.shown(t), "life_left": 0.0, "energy_shield_left": es}
        if life <= 0 or t >= window_s:
            return {"survives": True, "died_at_s": None, "life_left": before[0], "energy_shield_left": before[1]}
        if (life, es) != before:
            last = t
        if any(gain):
            life = min(pools.life, life + gain[0])
            es = min(pools.energy_shield, es + gain[2])
            if mana is not None:
                mana[0] = min(pools.mana, mana[0] + gain[1])
    return {"survives": True, "died_at_s": None, "life_left": life, "energy_shield_left": es}


READER = "combat/leech.py (opt-in leech, regeneration and recovery, ClientScorer(leech=))"
# Roles the model reads whatever the build is. Every other role of VOCAB is read only in a case (a scope, a hand, a declared kill rate).
_ALWAYS = frozenset({"amount_inc", "rate_inc", "instant", "cannot", "convert", "regen_flat", "regen_percent", "regen_inc", "recovery_inc",
                     "recharge_inc", "delay_faster", "delay_sooner", "no_regen"})
_SCOPE = "read only for a skill of that scope (attack or spell) and, for a local stat, from the striking weapon"
_KILL = "needs a declared kill rate (Scenario.kill_rate)"
_WHY = {"amount": _SCOPE, "hit": _SCOPE, "also": "read only with an attack leech stat of the resource",
        "instead": "read only with an attack leech stat of the resource", "instant_hand": "read only from the striking weapon",
        "instant_crit": "read as the crit chance share of the leech", "kill": _KILL, "kill_pct": _KILL, "kill_level": _KILL}


def claims():
    """{stat id: reader} the model reads for every build (the coverage map's modeled claims). The keystone is not claimed."""
    from ..catalog.leech import VOCAB
    return {s: READER for s, v in VOCAB.items() if v[0] in _ALWAYS}


def partial_claims():
    """{stat id: (reader, reason)} read only in a case: a scope, a hand or a declared kill rate."""
    from ..catalog.leech import VOCAB
    return {s: (READER, _WHY[v[0]]) for s, v in VOCAB.items() if v[0] in _WHY}
