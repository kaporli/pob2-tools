"""Leech, recovery on hit and on kill, and regeneration of a build (#354). Opt-in: nothing calls it unless
`ClientScorer(leech=)` is given a `catalog.leech/2` snapshot; `survival["recovery"]` then carries its report and the survival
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
* Leech per hit = sum over damage types of damage x share x (1 - resistance / 10000). The share of a type is the client's own calculation
  (`shares`; functions of Steam build 27491293 in docs/specs/leech.md): a whole permyriad number per damage type and hand,
  (100 + increased amount) x permyriad / 100, cut to a whole number. Attack stats need an Attack, spell stats a non-Attack. A weapon's local
  stat counts when the weapon is the hand that strikes.
  - Life: physical leech is the sum of the physical, any-damage, per Rage, vampiric and local stats. Fire, cold and lightning get the
    any-damage stat, or without one that same sum when an "also recovers based on" stat names them. Chaos gets the sum with a chaos stat,
    else the any-damage stat. "Chaos instead of physical" takes physical away.
  - Mana: elemental damage gets the sum with "instead of physical" (which takes physical and chaos away), "other damage types" or its own "also"
    stat; chaos gets it with "other damage types", and without the local part with the stat that adds chaos to all leech.
  - Life leech converted to Energy Shield takes only what applies to all leech and to Energy Shield leech: no Life-only increase of amount
    or speed, no Vaal Pact, no instant Life leech of the weapon.
  A sum that is not whole (a condition weighted by its uptime) is read between the results of the two whole numbers around it.
* Duration = one second / (1 + increased speed / 100) (at least 1 / 100). Instances = duration x hits per second, the expected number of
  instances alive at once. With one instance at a time the over-time rate is amount / duration x min(instances, 1) x recovery rate
  (hits per second = uses per second x strikes x hit chance). The expected hit is used whatever the number of instances: no roll of
  the strongest of several. The maximum rate of one resource is amount / duration (reached from one hit per duration).
* Instant share = the "% of Leech is Instant" stat, 1 for a weapon's instant stat, and for instant on critical the part of the rest that
  critical hits leech. The instant part is recovered at once at the hit rate and has no recovery rate factor.
* Recovery rate (increased Life, Mana and Energy Shield recovery rate, and Mind Over Matter's 50% less Mana recovery) applies to
  leech over time and regeneration, not to the instant part, on hit or on kill.
* Regeneration: Life = (flat per minute / 60 + maximum Life x percent per minute / 6000) x (1 + regeneration and recovery increases / 100).
  Mana = (maximum Mana x the client rate / 6000 + flat / 60) x the same. Energy Shield recharge = maximum x the client rate / 6000 x
  (1 + (recharge increases + recovery increases) / 100), one sum as in the executable (0x2656f70), after a delay of (client delay - sooner) / (1 + faster / 100). Nothing is
  rounded.
* On hit: a flat amount per landed hit (hit rate). On kill: flat, per character level and percent of the maximum per kill, times a
  declared kill rate (`Scenario.kill_rate`, no client value). Both average rates, not paced.
* Conversion: Life leech converted to Energy Shield leech moves its amount, speed and instants to Energy Shield.
* Vaal Pact (`keystone_vaal_pact`): Life leech amount x 1.5, Life leech speed x 0.33 (the numbers of its text), each rounded with the
  increases to a whole percent (0x2719670, 0x2791810), Life regeneration, Life on hit and Life on kill are 0. Not being removed at full Life changes nothing here.
* `cannot_leech_or_regenerate_mana` ("Cannot Leech or Regenerate Mana") blocks Mana leech and Mana regeneration.
* Monster Leech Resistance: the two client columns are equal at every level, so which column a rarity uses does not matter to the number.
  Whether Rare and Unique monsters add resistance (the executable has a stat for it) is unverified and not applied.
* Not read (UNMODELLED, `unread`): leech overflow, excess to Energy Shield, delay override, thorns and conditional stats (while
  stationary, recently and so on), leech from jewels and sockets (only nodes and worn mods are read), bleeding-only
  leech, remnants and Flasks (see combat.flasks).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from .spirit import _factor, f32, round_f32

SCHEMA = "leech/2"
TYPES = ("physical", "fire", "cold", "lightning", "chaos")
ELEMENTS = ("fire", "cold", "lightning")
RESOURCES = ("life", "mana", "energy_shield")


@dataclass(frozen=True)
class Scenario:
    """Inputs the client does not give: the enemy's level and rarity (Leech Resistance), kills per second and the Rage held."""

    enemy_level: int | None = None
    rarity: str = "Normal"
    kill_rate: float = 0.0
    rage: int = 0

    def __post_init__(self):
        if self.enemy_level is not None and (type(self.enemy_level) is not int or self.enemy_level < 1):
            raise ValueError("enemy_level: expected an integer >= 1")
        if self.rarity not in ("Normal", "Magic", "Rare", "Unique"):
            raise ValueError("rarity: Normal, Magic, Rare or Unique")
        if isinstance(self.kill_rate, bool) or not isinstance(self.kill_rate, (int, float)) or not 0 <= self.kill_rate < float("inf"):
            raise ValueError("kill_rate: expected a finite number >= 0")
        if type(self.rage) is not int or self.rage < 0:
            raise ValueError("rage: expected an integer >= 0")


def _zero():
    return {r: Fraction(0) for r in RESOURCES}


def read(snapshot, raw, hand="Weapon 1", rage=0):
    """The vocabulary stats of `raw` ((source, stat id, value), ...) as sums. A local stat counts only from the worn item in slot `hand`
    (item sources read `item:<slot>:<mod id>`). Returns (inputs, unread) where unread lists (source, stat) the model names and does not read."""
    from ..catalog.leech import UNMODELLED, VOCAB
    inp = {"pm": {}, "extra": {}, "leech_chaos": False, "also": {r: set() for r in RESOURCES}, "instead": {r: set() for r in RESOURCES}, "amount_inc": _zero(),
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
            key = (spec[1], spec[3], "local" if spec[4] else "global")
            inp["pm"][key] = inp["pm"].get(key, Fraction(0)) + v
        elif role == "per_rage":
            key = ("life", "attack", "global")
            inp["pm"][key] = inp["pm"].get(key, Fraction(0)) + v * rage
        elif role == "any":
            inp["pm"][("life", "attack", "any")] = inp["pm"].get(("life", "attack", "any"), Fraction(0)) + v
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


def _between(f, x):
    """f(x) for a whole x, else on the line between the whole numbers around it."""
    low = math.floor(x)
    at = f(low)
    return float(at) if x == low else at + float(x - low) * (f(low + 1) - at)


def with_final(increase, final):
    """Whole percent of an increase and a final multiplier together (0x2719670, 0x2791810), in float32 as the client does it."""
    return _between(lambda inc: round_f32(f32(f32(_factor(inc) * 100) * _factor(final)) - 100), Fraction(increase))


def applied(permyriad, increase):
    """The permyriad after increases: (100 + increase) x permyriad / 100, cut to a whole number (0x2719ec0)."""
    inc = Fraction(increase).limit_denominator(10 ** 9)
    if inc <= -100:
        return 0.0
    return _between(lambda pm: _between(lambda i: (100 + i) * pm // 100, inc), Fraction(permyriad))


def duration_s(rules, inp, target):
    """Seconds one leech instance of `target` takes: the client's second over its speed, at least 1 percent of it."""
    slower = -rules["vaal_pact_slower_percent"] if inp["vaal_pact"] and target == "life" else 0
    return rules["leech_duration_s"] / max(1 + with_final(inp["rate_inc"][target], slower) / 100, 0.01)


def amount_increase(rules, inp, target):
    """Whole percent more a leech of `target` recovers: its increases and, for Life, Vaal Pact."""
    if target != "life":
        return inp["amount_inc"][target]
    return with_final(inp["amount_inc"]["life"], rules["vaal_pact_more_amount_percent"] if inp["vaal_pact"] else 0)


def permyriads(inp, resource, scope):
    """{type: permyriad} the resource's leech stats give before increases, for a hit of `scope`."""
    pm = inp["pm"]
    if scope != "attack":
        v = pm.get((resource, scope, "global"), 0)
        return {t: v for t in TYPES} if v else {}
    local, base, any_ = (pm.get((resource, "attack", k), Fraction(0)) for k in ("local", "global", "any"))
    also, instead = inp["also"][resource], inp["instead"][resource]
    whole = base + any_ + local
    if resource == "mana":
        turned = bool(instead)
        out = {"physical": 0 if turned else whole}
        for t in ELEMENTS:
            out[t] = whole if t in instead or t in also else 0
        out["chaos"] = 0 if turned else (base if "chaos" in also or inp["leech_chaos"] else 0) + (local if "chaos" in also else 0)
    else:
        out = {"physical": 0 if "chaos" in instead else whole}
        for t in ELEMENTS:
            out[t] = any_ if any_ else whole if t in also else 0
        out["chaos"] = whole if "chaos" in instead or "chaos" in also or inp["leech_chaos"] else any_
    return {t: v for t, v in out.items() if v}


def shares(rules, inp, resource, scope, target):
    """{type: share as a fraction} of a hit's damage that `resource`'s stats leech as `target`, increases included. Each client stat is cut to
    a whole permyriad apart, the ones for a kind of enemy or hit (`extra`) too."""
    increase = amount_increase(rules, inp, target)
    rows = [permyriads(inp, resource, scope)]
    if scope == "attack" and resource == "life":
        rows += [{t: v for t in types} for types, v in inp["extra"].values()]
    out = {}
    for row in rows:
        for t, v in row.items():
            out[t] = out.get(t, 0.0) + applied(v, increase) / 10000
    return {t: v for t, v in out.items() if v > 0}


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
    for src in ("life", "mana"):
        dst = moves.get(src, src)
        by_share = shares(rules, inp, src, scope, dst)
        crit_part = 0.0 if src in inp.get("no_crit", ()) else crit_chance  # "Cannot Leech Life from Critical Hits" (combat.sustain)
        by_type = {t: ((1 - crit_chance) * normal.get(t, 0.0) + crit_part * crit.get(t, 0.0)) * share for t, share in by_share.items()}
        from_crits = sum(crit_part * crit.get(t, 0.0) * share for t, share in by_share.items())
        by_type = {t: v for t, v in by_type.items() if v}
        raw = sum(by_type.values())
        if raw <= 0 or dst in inp["cannot"]:
            continue
        per_hit = raw * effect
        duration = duration_s(rules, inp, dst)
        recovery = 1 + float(inp["recovery_inc"][dst]) / 100
        if dst == "mana" and "mana_recovery_halved" in flags:
            recovery *= 0.5
        share = min(max(float(inp["instant"][src]) / 100, 0.0), 1.0)
        if hand_instant and dst == src and src in inp["instant_hand"]:
            share = 1.0
        if src in inp["instant_crit"]:
            share += (1 - share) * from_crits / raw
        if share >= 1:
            duration = 0.0
        instances = duration * hit_rate
        over_amount = per_hit * (1 - share)
        over_rate = over_amount / duration * recovery * min(instances, 1.0) if duration > 0 else 0.0
        instant_rate = per_hit * share * hit_rate
        row = out.setdefault(dst, {"resource": dst, "amount_per_hit": 0.0, "duration_s": duration, "instances": instances,
                                   "instant_share": share, "over_time_rate": 0.0, "instant_rate": 0.0, "rate": 0.0,
                                   "max_rate": 0.0, "by_type": {}, "damage_capped": s1 < 1.0 or s2 < 1.0,
                                   "resistance_permyriad": res_pm, "recovery_factor": recovery, "vaal_pact": bool(pact and dst == "life")})
        row["amount_per_hit"] += per_hit
        row["over_time_rate"] += over_rate
        row["instant_rate"] += instant_rate
        row["rate"] += over_rate + instant_rate
        row["max_rate"] += over_amount / duration * recovery if duration > 0 else 0.0
        for t, v in by_type.items():
            row["by_type"][t] = row["by_type"].get(t, 0.0) + v * effect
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
    inp, unread, seen = read(snapshot, raw, hand, scenario.rage)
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
            "hit_rate": hit_rate, "rules": snapshot["rules"], "stats_read": seen, "unread": unread, "scenario": {"enemy_level": scenario.enemy_level, "rarity": scenario.rarity,
                                                               "kill_rate": scenario.kill_rate, **({"rage": scenario.rage} if scenario.rage else {})}}


def mean(reports):
    """One report for hands that strike in turn: the mean of the hands' reports, each made at the rate of the whole cycle. A hand that does not
    leech counts as 0 and the single instance rule is applied per hand, so two hands with overlapping instances are a floor."""
    n = len(reports)
    out = dict(reports[0])
    leech = {}
    for r in RESOURCES:
        rows = [rep["leech"][r] for rep in reports if r in rep["leech"]]
        if not rows:
            continue
        row = dict(max(rows, key=lambda x: x["duration_s"]))
        for k in ("amount_per_hit", "over_time_rate", "instant_rate", "rate", "max_rate"):
            row[k] = sum(x[k] for x in rows) / n
        amount = sum(x["amount_per_hit"] for x in rows)
        row["instant_share"] = sum(x["amount_per_hit"] * x["instant_share"] for x in rows) / amount if amount else 0.0
        row["by_type"] = {t: sum(x["by_type"].get(t, 0.0) for x in rows) / n for t in sorted({t for x in rows for t in x["by_type"]})}
        row["damage_capped"] = any(x["damage_capped"] for x in rows)
        leech[r] = row
    out["leech"] = leech
    out["hit_rate"] = sum(rep["hit_rate"] for rep in reports) / n
    for key in ("on_hit", "on_kill", "per_second"):
        out[key] = {r: sum(rep[key][r] for rep in reports) / n for r in RESOURCES}
    for key in ("stats_read", "unread"):
        out[key] = sorted({x for rep in reports for x in rep[key]})
    return out


def survives(pools, hit, rules, window_s, rates, recharge_per_s=0.0, recharge_delay_s=0.0, between=None, life_floor=None):
    """The hits-to-die search of `incoming.survival` as a timeline with recovery: a hit every 1 / (hit rate x (1 - evade chance)) seconds
    (the first after one interval), each taking its `taken_per_hit` damage after block and deflection. Between hits Life, Mana (only a pool
    that takes damage first) and Energy Shield gain `rates` ({"life", "mana", "energy_shield"} per second, capped at the pool), and the
    Energy Shield recharge adds `recharge_per_s` once `recharge_delay_s` has passed since the last hit that took Energy Shield or Life.
    The pools reported are those at the end of the window; a hit that lands after it meets the recovery up to its landing, so that the time of
    death does not depend on the window (`window.death` can place it before the end). Returns {"survives", "died_at_s", "life_left", "energy_shield_left"}.
    between (#392): replaces the recovery between two hits: a function (life, energy shield, mana or None, start, end, last hit) that returns
    the same three pools, the time the recharge delay started and the time of death or None (damage over time, `combat.dot_taken`).
    life_floor (#316): a negative Life rate stops there (Life spent on a skill). None: no floor (a burn). Energy Shield stops at 0.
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

    def recover(life, es, held, start, end, last):
        """The pools at `end`, the start of the recharge delay and the time of a death before `end`."""
        if between is not None:
            return between(life, es, held, start, end, last)
        step = end - start
        low = -float("inf") if life_floor is None else min(life, life_floor)
        es_gain = rates["energy_shield"] * step
        if recharge_per_s:
            ready = max(start, last + recharge_delay_s)
            es_gain += recharge_per_s * max(end - ready, 0.0)
        return (min(pools.life, max(life + rates["life"] * step, low)), max(min(pools.energy_shield, es + es_gain), 0.0),
                None if held is None else min(pools.mana, held + rates["mana"] * step), last, None)

    t, last, held = 0.0, 0.0, None  # held: the Mana, None before `between` gave one for a pool that takes no damage
    for _ in range(200_000):
        start = t
        t += dt
        if mana is not None:
            held = mana[0]
        state = (life, es, held, last)
        life, es, held, last, died = recover(life, es, held, start, t, last)
        shown = (life, es) if t <= window_s else recover(*state[:3], start, window_s, state[3])[:2]
        if mana is not None:
            mana[0] = held
        if died is not None and died <= window_s:
            return {"survives": False, "died_at_s": fight.shown(died), "life_left": 0.0, "energy_shield_left": es}
        if died is not None:
            return {"survives": True, "died_at_s": None, "life_left": shown[0], "energy_shield_left": shown[1]}
        before = (life, es)
        life, es, overkill = incoming._reduce(life, es, dict(taken), mana, incoming._opt(pools, "bypass", ()))
        if life <= 0 and fight.dies(win.death(t, dt, overkill, taken)):
            return {"survives": False, "died_at_s": fight.shown(t), "life_left": 0.0, "energy_shield_left": es}
        if life <= 0 or t >= window_s:
            return {"survives": True, "died_at_s": None, "life_left": shown[0], "energy_shield_left": shown[1]}
        if (life, es) != before:
            last = t
        if any(gain):
            life = min(pools.life, life + gain[0])
            es = min(pools.energy_shield, es + gain[2])
            if mana is not None:
                mana[0] = min(pools.mana, mana[0] + gain[1])
    return {"survives": True, "died_at_s": None, "life_left": life, "energy_shield_left": es}


READER = "combat/leech.py (opt-in leech, regeneration and recovery, ClientScorer(leech=))"
_KILL = "needs a declared kill rate (Scenario.kill_rate)"
_MANA = "read; Mana reaches the survival only while damage is taken from Mana first"
_WHY = {"per_rage": "needs a declared Rage count (Scenario.rage)", "kill": _KILL, "kill_pct": _KILL, "kill_level": _KILL}


def _kind(spec):
    """The kind of skill a stat of VOCAB names ("Attack", "spell"), None: every skill. Types leeched too or instead, and a weapon's own stats,
    belong to attack leech."""
    if spec[0] in ("also", "instead", "instant_hand"):
        return "Attack"
    return {"attack": "Attack", "spell": "spell"}.get(spec[3 if spec[0] in ("amount", "any", "per_rage") else 2]) if spec[0] in (
        "amount", "any", "per_rage", "hit") else None


def _claims(kinds):
    from ..catalog.leech import VOCAB
    from . import skill_kinds
    out = {}
    for stat, spec in VOCAB.items():
        if spec[0] == "vaal_pact":
            continue  # the keystone is claimed with the keystones
        why = _WHY.get(spec[0], _MANA if spec[0] in ("amount", "hit", "also", "instead") and spec[1] == "mana" else "")
        got = skill_kinds.claim(_kind(spec), kinds, "partial" if why else "modeled", why)
        if got:
            out[stat] = got
    return out


def claims(kinds=None):
    """{stat id: reader} of the stats that change the survival of every skill they apply to, whatever the scenario declares. kinds: `skill_kinds.counts`
    with "Attack". The Vaal Pact keystone is not claimed."""
    return {s: READER for s, (status, _) in _claims(kinds).items() if status == "modeled"}


def partial_claims(kinds=None):
    """{stat id: (reader, reason)}: stats of a kind of skill the score refuses some of, that need a declared input, or that move Mana alone."""
    return {s: (READER, why) for s, (status, why) in _claims(kinds).items() if status == "partial"}
