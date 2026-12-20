"""Damaging ailments (ignite, bleed, poison) and skill damage over time from client rules (#315, opt-in).

Rules read from the client (`catalog.ailments`): an ailment deals a percent of the pre-mitigation hit damage per second
(ignite 20 percent of fire, bleed 30 percent of physical, poison 20 percent of physical and chaos), for a default duration
(5, 8 on non-players, 4 seconds), and the magnitude is not changed by modifiers to the damage dealt. Ignite chance is the
Flammability on the target: 1 percent per 5 percent of the monster's Ailment Threshold dealt as fire damage, stacking from
earlier hits for 8 seconds. Bleed and poison have no inherent chance. Debuffs of one type do not stack: the strongest applies.
What the rules leave open is declared in `Scenario` or stated as an engine model choice in docs/specs/ailments.md.

All arithmetic is exact (`Fraction`), except one real power in the strongest-of-several crit term.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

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
    dot_skills: ((effect id, level) or (effect id, level, part), ...) skills whose own damage over time is added."""

    enemy_level: int | None = None
    dot_taken: tuple = ()
    withered: int = 0
    moving: bool = False
    stack_limits: tuple = ()
    stats: tuple = ()
    dot_skills: tuple = ()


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
        self.stacks = {a: 0 for a in AILMENTS}
        self.can = {a: set() for a in AILMENTS}
        self.dot_inc = {t: 0 for t in (*TYPES, "all")}
        self.hit_inc = {t: 0 for t in (*TYPES, "all")}
        self.spell_inc = 0
        self.consumed = []  # (source, stat, value)
        self.feeds = {}     # (source, stat, value) -> the ailments (or "dot") the stat changes
        self.skipped = []   # (source, stat, value, reason): a vocabulary stat that does not apply here


def read_stats(snapshot, stats, attack, spell):
    """Inputs of the raw rows [(source, stat id, value)]. attack: the skill is an attack (a local weapon stat applies);
    spell: the skill is a spell (spell damage modifiers reach a skill's damage over time that says so)."""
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
        elif role == "stacks":
            out.stacks[target[0]] = max(out.stacks[target[0]], value)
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
            (target,) if role == "chance" else target if role != "can" and role != "stacks" else (target[0],))
    return out


def used(inp, applied, dot):
    """(consumed, skipped) once the ailments that applied and the presence of a damage over time skill are known: a stat that feeds
    only an ailment that was not inflicted (or a damage over time skill that is absent) changed nothing, so it is not counted read."""
    keep, drop = [], list(inp.skipped)
    for row in inp.consumed:
        feeds = inp.feeds[row]
        if any(f == "dot" and dot or f in applied for f in feeds):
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


def _stack_limit(ailment, inp, scenario):
    declared = [(n, label) for a, n, label in scenario.stack_limits if a == ailment]
    stats = inp.stacks[ailment]
    if declared:
        return max(n for n, _ in declared), "declared: " + declared[0][1]
    if stats:
        return stats, "stat"
    return 1, "client rule: the strongest instance of a debuff applies"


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
    base, inc = Fraction(inp.chance[name]), Fraction(inp.chance_inc)
    mult = hit.crit_multiplier
    avg, avg_crit = (lo + hi) / 2, (lo + hi) / 2 * mult
    if name == "ignite":
        if scenario.enemy_level is None:
            raise ValueError("ignite needs the enemy level (its Ailment Threshold divides the Flammability)")
        threshold = _threshold(snapshot, scenario.enemy_level)
        flam = Fraction(c["IgniteChanceMultiplier"], threshold)
        ch, cr = (avg * flam + base) * (100 + inc) / 100, (avg_crit * flam + base) * (100 + inc) / 100
        # Flammability of earlier hits lasts its own duration and adds to the chance of the next hit.
        mean = ch * (1 - hit.crit) + cr * hit.crit
        carry = mean * max(hit.hit * hit.rate * r["flammability_duration"] - 1, Fraction(0))
        ch, cr = ch + carry, cr + carry
        out["flammability_threshold"] = threshold
        out["flammability_carried_percent"] = carry
    else:
        ch = cr = base * (100 + inc) / 100
    ch, cr = min(ch, Fraction(100)), min(cr, Fraction(100))
    p = (ch * (1 - hit.crit) + cr * hit.crit) / 100
    out.update(chance_on_hit=ch, chance_on_crit=cr, chance_per_hit=p, source_average=avg)
    if p <= 0:
        out.update(reason="no chance to inflict", dps=Fraction(0))
        return out
    faster = Fraction(100 + inp.faster[name], 100)
    duration = (Fraction(c[DURATION_CONSTANT[name]]) * max(Fraction(100 + inp.duration_inc[name], 100), Fraction(0)) / faster)
    concurrent = hit.hit * p * hit.rate * duration
    limit, limit_basis = _stack_limit(name, inp, scenario)
    potential = concurrent / limit
    # Expected strongest of the instances held: the mean of the top `limit` of `concurrent` uniform rolls, or the middle when
    # the instances do not overlap.
    roll = (concurrent - Fraction(limit - 1, 2)) / (concurrent + 1) if potential > 1 else Fraction(1, 2)
    crit_present = hit.crit if potential <= 1 else Fraction(str(round(1 - float(1 - hit.crit) ** float(potential), 12)))
    fh, fc = ch * (1 - crit_present), cr * crit_present
    lo_v, hi_v = lo + (hi - lo) * roll, (lo + (hi - lo) * roll) * mult
    source = (lo_v * fh + hi_v * fc) / (fh + fc)
    magnitude = Fraction(100 + inp.magnitude_inc[name], 100)
    per_s = Fraction(c[PERCENT_CONSTANT[name]], 6000) * magnitude
    moving = name == "bleed" and scenario.moving
    if moving:
        per_s *= 1 + Fraction(r["bleed_moving_extra_percent"], 100)
    taken, parts = dot_taken(snapshot, scenario)
    eff, res = enemy_multiplier(DAMAGE_TYPE[name], enemy, rules, taken)
    active = min(concurrent, Fraction(limit))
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
        dps = Fraction(per_minute, 60) * Fraction(100 + inc + spell_inc, 100) * eff
        items.append({"effect_id": row["effect_id"], "level": row["level"], "part": row["part"], "type": t,
                      "per_minute": per_minute, "increased_percent": inc, "spell_increased_percent": spell_inc,
                      "resistance": res, "damage_taken_percent": taken, "enemy_multiplier": eff, "dps": dps})
    return items
