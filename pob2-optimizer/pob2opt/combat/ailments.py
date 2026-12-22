"""Damaging ailments (ignite, bleed, poison) and skill damage over time from client rules (#315, opt-in).

Rules read from the client (`catalog.ailments`): an ailment deals a percent of the pre-mitigation hit damage per second
(ignite 20 percent of fire, bleed 30 percent of physical, poison 20 percent of physical and chaos), for a default duration
(5, 8 on non-players, 4 seconds), and the magnitude is not changed by modifiers to the damage dealt. Ignite chance is the
Flammability on the target: 1 percent per 5 percent of the monster's Ailment Threshold dealt as fire damage, stacking from
earlier hits for 8 seconds. Bleed and poison have no inherent chance. "Unless otherwise stated, Debuffs of the same type do not stack": the strongest applies; the
stats that state otherwise (additional poisons and ignites, bleeding stacks, necrotic poison) raise the number held.
What the rules leave open is declared in `Scenario` or stated as an engine model choice in docs/specs/ailments.md.

All arithmetic is exact (`Fraction`), except one real power in the strongest-of-several crit term.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from . import support_stats

AILMENTS = ("ignite", "bleed", "poison")
TYPES = ("physical", "fire", "cold", "lightning", "chaos")
DAMAGE_TYPE = {"ignite": "fire", "bleed": "physical", "poison": "chaos"}
SOURCE = {"ignite": ("fire",), "bleed": ("physical",), "poison": ("physical", "chaos")}
PERCENT_CONSTANT = {"ignite": "IgniteHitDamagePercentPerMinute", "bleed": "BleedingHitDamagePercentPerMinute",
                    "poison": "PoisonHitDamagePercentPerMinute"}
DURATION_CONSTANT = {"ignite": "BaseIgniteDuration", "bleed": "BaseBleedingDuration", "poison": "BasePoisonDuration"}
# Row names the hit model's vocabulary gives the stats this model reads (`catalog/fixtures/stat_lexicon.json`). A row of the
# build's score with one of these names, the same source and value is the same unit as the stat, so it counts as read.
ROW_NAMES = {
    "base_ignite_effect_+%": ("IgniteMagnitude",), "base_bleeding_effect_+%": ("BleedMagnitude",),
    "base_poison_effect_+%": ("PoisonMagnitude",), "base_damaging_ailment_effect_+%": ("AilmentMagnitude",),
    "ignite_duration_+%": ("IgniteDuration",), "base_bleed_duration_+%": ("BleedDuration",),
    "base_poison_duration_+%": ("PoisonDuration",), "base_all_ailment_duration_+%": ("DamagingAilmentDuration",),
    "ailment_chance_+%": ("AilmentChance",),
    "decay_inflicted_+%": ("DecayInflicted",), "support_decay_decay_inflicted_+%_final": ("DecayInflicted",),
}
MODEL = ("engine model choice: expected value over the hit chance and crit chance; the strongest instance of a debuff applies and "
         "the number held is the expected number applied in one duration; ailment chance is capped at 100 percent")


@dataclass(frozen=True)
class Scenario:
    """What the build and the client do not state. Every entry is declared and reported with its label.

    enemy_level: monster level whose Ailment Threshold divides the Flammability (required for ignite).
    dot_taken: ((label, percent), ...) increased damage over time taken by the enemy; withered: Withered stacks (5 percent each
    from the client popup, at most the buff limit); moving: the target is moving (bleed deals the popup's extra percent);
    stack_limits: ((ailment, most held, label), ...) for stacking sources the stat vocabulary does not read;
    stats: ((source, stat id, value), ...) stat rows of the build that are not on a node or item (a skill, a support, a unique effect);
    dot_skills: ((effect id, level) or (effect id, level, part), ...) skills whose own damage over time, Decay and Decay consumption
    are added; conditions: the conditions that hold ("dual wielding", "at least 100 Tribute") for stats that name them;
    consumer_uptime: ((effect id, fraction, label), ...) the share of time a Decay consuming skill is used (default 1, declared)."""

    enemy_level: int | None = None
    dot_taken: tuple = ()
    withered: int = 0
    moving: bool = False
    stack_limits: tuple = ()
    stats: tuple = ()
    dot_skills: tuple = ()
    conditions: frozenset = frozenset()
    consumer_uptime: tuple = ()


@dataclass(frozen=True)
class HitInput:
    """One hit of the skill, before mitigation. ranges: ((type, lo, hi), ...) before crit; crit_multiplier: factor of a crit;
    crit: chance that a hit that lands is a crit (0..1); hit: chance to hit (0..1); rate: attempts per second."""

    ranges: tuple
    crit_multiplier: Fraction
    crit: Fraction
    hit: Fraction
    rate: Fraction


class Inputs:
    """The build's ailment and damage over time stats, read from raw stat rows with the engine vocabulary."""

    def __init__(self):
        self.chance = {a: 0 for a in AILMENTS}
        self.chance_inc = 0
        self.magnitude_inc = {a: 0 for a in AILMENTS}
        self.duration_inc = {a: 0 for a in AILMENTS}
        self.faster = {a: 0 for a in AILMENTS}
        self.stacks_set = {a: 0 for a in AILMENTS}   # "up to X times": the number held
        self.stacks_add = {a: 0 for a in AILMENTS}   # "additional": added to the base number
        self.poison_double = False
        self.multi = False                          # poison chance above 100 percent applies more than one
        self.unlimited = False                      # necrotic poison: the number held has no limit
        self.decay_inc = 0
        self.decay_more = []
        self.decay_on_hit = 0
        self.can = {a: set() for a in AILMENTS}
        self.dot_inc = {t: 0 for t in (*TYPES, "all")}
        self.hit_inc = {t: 0 for t in (*TYPES, "all")}
        self.spell_inc = 0
        self.consumed = []  # (source, stat, value)
        self.feeds = {}     # (source, stat, value) -> the ailments (or "dot") the stat changes
        self.skipped = []   # (source, stat, value, reason): a vocabulary stat that does not apply here
        support_stats.neutral(self, "ailments")  # #379: what only supports carry


def read_stats(snapshot, stats, attack, spell, conditions=frozenset(), melee=False):
    """Inputs of the raw rows [(source, stat id, value)]. attack: the skill is an attack (a local weapon stat applies);
    spell: the skill is a spell (spell damage modifiers reach a skill's damage over time that says so); conditions: those that
    hold, for stats that name one; melee: the skill is a Melee skill."""
    from ..catalog.ailments import CONDITION, MELEE
    vocab = _vocab(snapshot)
    out = Inputs()
    for source, stat, value in stats:
        entry = vocab.get(stat)
        if entry is None:
            continue
        role, target, local = entry
        if local and not (attack and source.startswith("item:Weapon")):
            out.skipped.append((source, stat, value, "weapon stat: needs an attack with the worn weapon"))
            continue
        if stat in CONDITION and CONDITION[stat] not in conditions:
            out.skipped.append((source, stat, value, f"condition not declared: {CONDITION[stat]}"))
            continue
        if stat in MELEE and not melee:
            out.skipped.append((source, stat, value, "melee hits only"))
            continue
        if role == "chance":
            out.chance[target] += value
        elif role == "chance_inc":
            out.chance_inc += value
        elif role == "magnitude_inc":
            for a in target:
                out.magnitude_inc[a] += value
        elif role == "duration_inc":
            for a in target:
                out.duration_inc[a] += value
        elif role == "faster":
            for a in target:
                out.faster[a] += value
        elif role == "stacks_set":
            out.stacks_set[target[0]] = max(out.stacks_set[target[0]], value)
        elif role == "stacks_add":
            out.stacks_add[target[0]] += value
        elif role == "stacks_double":
            out.poison_double = True
        elif role == "multi":
            out.multi = True
        elif role == "unlimited":
            out.unlimited = True
        elif role == "decay_inc":
            out.decay_inc += value
        elif role == "decay_more":
            out.decay_more.append(value)
        elif role == "decay_on_hit":
            out.decay_on_hit += value
        elif role == "can":
            out.can[target[0]].add(target[1])
        elif role == "dot_inc":
            out.dot_inc[target] += value
        elif role == "dot_inc_hit":
            out.hit_inc[target] += value
        elif role == "dot_inc_spell":
            if not spell:
                out.skipped.append((source, stat, value, "spell damage: the skill is not a spell"))
                continue
            out.spell_inc += value
        out.consumed.append((source, stat, value))
        out.feeds[(source, stat, value)] = ("dot",) if role.startswith("dot_inc") else (
            (target,) if role == "chance" else
        ("decay",) if role.startswith("decay") else target if role in ("chance_inc", "magnitude_inc", "duration_inc", "faster") else (target[0],))
    support_stats.apply("ailments", out, stats)
    return out


def used(inp, applied, dot):
    """(consumed, skipped) once the ailments that applied and the presence of a damage over time skill are known: a stat that feeds
    only an ailment that was not inflicted (or a damage over time skill that is absent) changed nothing, so it is not counted read."""
    keep, drop = [], list(inp.skipped)
    for row in inp.consumed:
        feeds = inp.feeds[row]
        if any(f == "dot" and dot or f in applied or f == support_stats.ALWAYS for f in feeds):
            keep.append(row)
        else:
            drop.append((*row, "feeds " + ", ".join(feeds) + ": " + ("no damage over time skill" if feeds == ("dot",) else "not inflicted")))
    return keep, drop


def _vocab(snapshot):
    from ..catalog.ailments import VOCAB
    for stat in VOCAB:
        if stat not in snapshot["stats"]:
            raise ValueError(f"the ailments snapshot lacks {stat}")
    return VOCAB


def source_types(ailment, inp):
    """Damage types that contribute: the ailment's own, plus what the build's stats add."""
    types = set(SOURCE[ailment])
    for t in inp.can[ailment]:
        types |= set(TYPES) if t == "all" else {"fire", "cold", "lightning"} if t == "elemental" else {t}
    return tuple(t for t in TYPES if t in types)


def enemy_multiplier(damage_type, enemy, rules, taken_inc):
    """(1 - resistance) x (1 + increased damage taken over time). Physical damage over time has no resistance (armour is for hits)."""
    res = 0
    if damage_type != "physical":
        res = dict(enemy.resistances).get(damage_type, 0) - dict(getattr(enemy, "exposure", ())).get(damage_type, 0)
        res = max(min(res, rules.monster_max_resist), -200)
    return Fraction(100 - res, 100) * Fraction(100 + taken_inc, 100), res


def dot_taken(snapshot, scenario):
    """(total percent, parts): the declared increases and the Withered stacks (percent and limit from the client popup)."""
    parts = [(label, Fraction(v)) for label, v in scenario.dot_taken]
    r = snapshot["rules"]
    if scenario.withered:
        if not 0 < scenario.withered <= r["withered_max_stacks"]:
            raise ValueError(f"Withered has at most {r['withered_max_stacks']} stacks")
        parts.append((f"Withered x{scenario.withered}", Fraction(scenario.withered * r["withered_dot_taken_percent"])))
    return sum((v for _, v in parts), Fraction(0)), parts


def _threshold(snapshot, level):
    table = snapshot["ailment_threshold"]
    if type(level) is not int or not 1 <= level <= len(table):
        raise ValueError(f"enemy level must be 1..{len(table)}")
    return table[level - 1]


# The number of instances of an ailment one attacker's target holds, before the stats below. The client states no base: searched without a
# value in GameConstants (257 rows), Character.ot, Monster.ot, the BuffDefinitions rows (BuffLimit 0, Maximum_Stat empty), the buff
# MergeMode numbers (their names are not in the readable tables), the keyword popups and the stat texts. What it does state: "Unless
# otherwise stated, Debuffs of the same type do not stack", "You can inflict an additional Ignite", "Targets can be affected by +N of
# your Poisons at the same time", "Bleeding up to X times", and that Necrotic Poison is not counted towards the maximum of Poisons.
# One is an engine model choice (docs/specs/ailments.md), not a client value.
BASE_INSTANCES = 1


def _stack_limit(ailment, inp, scenario):
    """(limit, basis): the instances held at most, or None when unlimited (necrotic poison)."""
    declared = [(n, label) for a, n, label in scenario.stack_limits if a == ailment]
    if declared:
        return max(n for n, _ in declared), "declared: " + declared[0][1]
    if ailment == "poison" and inp.unlimited:
        return None, "stat: the Poison is Necrotic and does not count towards the maximum of Poisons"
    if ailment == "bleed" and inp.stacks_set["bleed"]:
        return inp.stacks_set["bleed"], "stat: Bleeding up to X times"
    n = BASE_INSTANCES + inp.stacks_add[ailment]
    basis = f"model choice: base {BASE_INSTANCES}" + (f" + {inp.stacks_add[ailment]} from stats" if inp.stacks_add[ailment] else "")
    if ailment == "poison" and inp.poison_double:
        n, basis = n * 2, basis + ", doubled by a stat"
    return n, basis


def ailment(name, snapshot, inp, hit, scenario, enemy, rules):
    """One damaging ailment of a skill's hits: chance, duration, magnitude, instances held, damage per second. A dict."""
    r, c = snapshot["rules"], snapshot["constants"]
    types = source_types(name, inp)
    ranges = {t: (lo, hi) for t, lo, hi in hit.ranges}
    lo = sum((ranges[t][0] for t in types if t in ranges), Fraction(0))
    hi = sum((ranges[t][1] for t in types if t in ranges), Fraction(0))
    out = {"ailment": name, "source_types": list(types), "applies": False}
    if hi <= 0:
        out.update(chance_on_hit=Fraction(0), chance_on_crit=Fraction(0), chance_per_hit=Fraction(0), dps=Fraction(0),
                   reason="no source damage")
        return out
    if name in inp.cannot:
        out.update(chance_on_hit=Fraction(0), chance_on_crit=Fraction(0), chance_per_hit=Fraction(0), dps=Fraction(0),
                   reason="a support stops the skill from inflicting it")
        return out
    base, inc = Fraction(inp.chance[inp.chance_from.get(name, name)]), Fraction(inp.chance_inc)
    mult = hit.crit_multiplier
    avg, avg_crit = (lo + hi) / 2, (lo + hi) / 2 * mult
    if name == "ignite":
        if scenario.enemy_level is None:
            raise ValueError("ignite needs the enemy level (its Ailment Threshold divides the Flammability)")
        threshold = _threshold(snapshot, scenario.enemy_level)
        flam = Fraction(c["IgniteChanceMultiplier"], threshold)
        ch, cr = (avg * flam + base) * (100 + inc) / 100, (avg_crit * flam + base) * (100 + inc) / 100
        ch, cr = ch * inp.chance_more[name], cr * inp.chance_more[name]
        # Flammability of earlier hits lasts its own duration and adds to the chance of the next hit.
        mean = ch * (1 - hit.crit) + cr * hit.crit
        carry = mean * max(hit.hit * hit.rate * r["flammability_duration"] - 1, Fraction(0))
        ch, cr = ch + carry, cr + carry
        out["flammability_threshold"] = threshold
        out["flammability_carried_percent"] = carry
    else:
        ch = cr = base * (100 + inc) / 100 * inp.chance_more[name]
    # "Hits can apply Poison more than once" (engine model choice: poison chance above 100 percent applies that many per hit, in expectation)
    cap = Fraction(10 ** 9) if (name == "poison" and inp.multi) else Fraction(100)
    ch, cr = min(ch, cap), min(cr, cap)
    p = (ch * (1 - hit.crit) + cr * hit.crit) / 100
    out.update(chance_on_hit=ch, chance_on_crit=cr, chance_per_hit=p, source_average=avg)
    if p <= 0:
        out.update(reason="no chance to inflict", dps=Fraction(0))
        return out
    faster = Fraction(100 + inp.faster[name], 100)
    duration = (Fraction(c[DURATION_CONSTANT[name]]) * max(Fraction(100 + inp.duration_inc[name], 100), Fraction(0)) * inp.duration_more[name] / faster)
    concurrent = hit.hit * p * hit.rate * duration
    limit, limit_basis = _stack_limit(name, inp, scenario)
    if limit is None:
        # No limit: every instance counts at the middle of the range, so no strongest is picked.
        potential, roll, crit_present = Fraction(0), Fraction(1, 2), hit.crit
    else:
        potential = concurrent / limit
        # Expected strongest of the instances held: the mean of the top `limit` of `concurrent` uniform rolls, or the middle when
        # the instances do not overlap.
        roll = (concurrent - Fraction(limit - 1, 2)) / (concurrent + 1) if potential > 1 else Fraction(1, 2)
        crit_present = hit.crit if potential <= 1 else Fraction(str(round(1 - float(1 - hit.crit) ** float(potential), 12)))
    fh, fc = ch * (1 - crit_present), cr * crit_present
    lo_v, hi_v = lo + (hi - lo) * roll, (lo + (hi - lo) * roll) * mult
    source = (lo_v * fh + hi_v * fc) / (fh + fc)
    magnitude = Fraction(100 + inp.magnitude_inc[name], 100) * inp.effect_more[name]
    per_s = Fraction(c[PERCENT_CONSTANT[name]], 6000) * magnitude
    moving = name == "bleed" and scenario.moving
    if moving:
        per_s *= 1 + Fraction(r["bleed_moving_extra_percent"], 100)
    taken, parts = dot_taken(snapshot, scenario)
    eff, res = enemy_multiplier(DAMAGE_TYPE[name], enemy, rules, taken)
    active = concurrent if limit is None else min(concurrent, Fraction(limit))
    dps = source * per_s * faster * active * eff
    out.update(applies=True, duration_s=duration, concurrent=concurrent, max_stacks=limit, max_stacks_basis=limit_basis,
               stack_potential=potential, roll_average=roll, source_damage=source, magnitude_factor=magnitude,
               per_second_of_source=per_s, damage_rate_factor=faster, active=active, resistance=res, damage_taken_percent=taken,
               enemy_multiplier=eff, moving=moving, dps=dps, per_instance_damage=source * per_s * faster * duration * eff)
    return out


def skill_dot(row, inp, scenario, enemy, rules, spell, snapshot):
    """Damage per second of a skill's own damage over time (`catalog.skill_dot` row): the per-minute value over 60, times the
    increases that name damage over time of its type, the damage increases of its type, and spell damage when the row says
    spell modifiers apply and the skill is a spell, times the enemy's multiplier. Always applied: no chance, no duration."""
    taken, parts = dot_taken(snapshot, scenario)
    items = []
    for t, per_minute in sorted(row["dot_per_minute"].items()):
        inc = inp.dot_inc[t] + inp.dot_inc["all"] + inp.hit_inc[t] + inp.hit_inc["all"]
        spell_inc = inp.spell_inc if row["spell_modifiers_apply"] and spell else 0
        eff, res = enemy_multiplier(t, enemy, rules, taken)
        dps = Fraction(per_minute, 60) * Fraction(100 + inc + spell_inc, 100) * inp.dot_more * eff
        items.append({"effect_id": row["effect_id"], "level": row["level"], "part": row["part"], "type": t,
                      "per_minute": per_minute, "increased_percent": inc, "spell_increased_percent": spell_inc,
                      "resistance": res, "damage_taken_percent": taken, "enemy_multiplier": eff, "dps": dps})
    return items


def decay(rows, inp, scenario, hit, enemy, rules, snapshot, attack, spell):
    """Decay a build inflicts and the chaos damage of the skills that consume it, per second (steady state). Client data used:
    "Inflicts N Decay per second" (`base_decay_to_inflict_per_minute`), "Non-Herald Attack Hits inflict N Decay", "Removes N Decay from
    targets per second" with "Deals M Chaos damage per second if target has Decay" (`base_decay_to_consume_per_minute`,
    `base_chaos_damage_to_deal_per_minute_if_target_has_decay`: M / N chaos damage per Decay consumed), increased and more Decay
    inflicted, and the Decay popup (damage skills remove Decay "until all the Decay is depleted"; fully Decayed means a consuming skill
    can be used for at least 3 seconds). Engine model choices: Decay has no lifetime or cap (none is stated), so it is only removed by
    consuming; each consumer is used for the declared share of time (`Scenario.consumer_uptime`, default 1); Decay is consumed up to the
    consumers' capacity, and what exceeds it stays on the target. The damage takes the damage over time increases of its type and the
    enemy multiplier. `rows`: skill rows (`catalog.skill_dot`) of the skills in `Scenario.dot_skills`."""
    mult = Fraction(100 + inp.decay_inc, 100)
    for m in inp.decay_more:
        mult *= Fraction(100 + m, 100)
    hits_per_s = hit.hit * hit.rate
    gains, consumers, notes = [], [], []
    uptime = {k[0]: Fraction(str(k[1])) for k in scenario.consumer_uptime}
    labels = {k[0]: k[2] for k in scenario.consumer_uptime if len(k) > 2}
    for row in rows:
        eid = row["effect_id"]
        if row["damage_per_decay_consumed"]:
            notes.append(f"{eid}: deals {row['damage_per_decay_consumed']} chaos damage per Decay consumed, but the client does not "
                         "state how much Decay one hit consumes: not scored")
        if row["indicator"]:
            notes.append(f"{eid}: shows a fully Decayed target at {row['indicator']} Decay (client indicator value)")
        if row["cannot_inflict_decay"]:
            continue
        if row["decay_per_minute"]:
            gains.append({"source": eid, "kind": "skill", "per_second": Fraction(row["decay_per_minute"], 60) * mult})
        if row["decay_on_hit_attacks"] and attack:
            gains.append({"source": eid, "kind": "non-Herald attack hits", "per_hit": row["decay_on_hit_attacks"],
                          "per_second": row["decay_on_hit_attacks"] * hits_per_s * mult})
        if row["decay_on_hit_all"]:
            gains.append({"source": eid, "kind": "hits", "per_hit": row["decay_on_hit_all"],
                          "per_second": row["decay_on_hit_all"] * hits_per_s * mult})
        if row["consume_per_minute"] and row["damage_if_decay_per_minute"]:
            up = uptime.get(eid, Fraction(1))
            if not 0 <= up <= 1:
                raise ValueError("consumer uptime must be 0..1")
            consumers.append({"source": eid, "level": row["level"], "part": row["part"], "uptime": up,
                              "uptime_basis": "declared: " + labels[eid] if eid in labels else "declared: default, used all the time",
                              "capacity_per_second": Fraction(row["consume_per_minute"], 60) * up,
                              "damage_per_decay": Fraction(row["damage_if_decay_per_minute"], row["consume_per_minute"]),
                              "full_decay_for_three_seconds": Fraction(row["consume_per_minute"], 60) * 3})
    if inp.decay_on_hit:
        gains.append({"source": "stat", "kind": "hits", "per_hit": inp.decay_on_hit, "per_second": inp.decay_on_hit * hits_per_s * mult})
    inflicted = sum((g["per_second"] for g in gains), Fraction(0))
    capacity = sum((c["capacity_per_second"] for c in consumers), Fraction(0))
    consumed = min(inflicted, capacity)
    dps = Fraction(0)
    eff, res = enemy_multiplier("chaos", enemy, rules, dot_taken(snapshot, scenario)[0])
    inc = inp.dot_inc["chaos"] + inp.dot_inc["all"] + inp.hit_inc["chaos"] + inp.hit_inc["all"]
    spell_flag = any(r["spell_modifiers_apply"] for r in rows if r["consume_per_minute"])
    inc += inp.spell_inc if spell_flag and spell else 0
    for c in consumers:
        c["consumed_per_second"] = consumed * c["capacity_per_second"] / capacity if capacity else Fraction(0)
        c["dps"] = c["consumed_per_second"] * c["damage_per_decay"] * Fraction(100 + inc, 100) * eff
        dps += c["dps"]
    notes.append("not modelled: Decay transferred from killed targets (`inflict_%_of_killed_targets_decay_to_another_target`: needs a kill "
                 "rate), Decay per 100 maximum Life, Decay lost with no consumer (the client states none)")
    return {"inflicted_per_second": inflicted, "multiplier": mult, "gains": gains, "consumers": consumers,
            "consumption_capacity_per_second": capacity, "consumed_per_second": consumed,
            "stock_growth_per_second": max(inflicted - capacity, Fraction(0)),
            "consumers_busy_share": min(inflicted / capacity, Fraction(1)) if capacity else Fraction(0),
            "increased_percent": inc, "resistance": res, "enemy_multiplier": eff, "dps": dps, "notes": notes}
