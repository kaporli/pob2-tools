"""Damaging ailments (ignite, bleed, poison) and skill damage over time from client rules (#315, opt-in).

Rules read from the client (`catalog.ailments`): an ailment deals a percent of the pre-mitigation hit damage per second
(ignite 20 percent of fire, bleed 30 percent of physical, poison 20 percent of physical and chaos), for a default duration
(5, 8 on non-players, 4 seconds), and the magnitude is not changed by modifiers to the damage dealt. Ignite chance is the
Flammability on the target: 1 percent per 5 percent of the monster's Ailment Threshold dealt as fire damage, stacking from
earlier hits for 8 seconds. Bleed and poison have no inherent chance. Of several instances only the strongest deals damage; the
stats that state otherwise (additional poisons and ignites, bleeding stacks, necrotic poison) raise the number held.
What the rules leave open is declared in `Scenario` or stated as an engine model choice in docs/specs/ailments.md.

All arithmetic is exact (`Fraction`), except the expected strongest of several instances (`strongest`, 13 digits).
"""
from __future__ import annotations

import functools
import math
from dataclasses import dataclass
from fractions import Fraction

from . import dot_damage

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
    # stats of `catalog.dot_rules` read through `_read_shared`
    "ignite_chance_+%": ("FlammabilityMagnitude",), "ailment_effect_+%": ("AilmentMagnitude",),
    "damaging_ailment_duration_+%": ("DamagingAilmentDuration",),
    "ignite_shock_chill_duration_+%": ("text:duration_of_ignite_shock_and_chill_on_enemies",),
    "master_at_arms_ignite_duration_+%_final": ("IgniteDuration",), "pathfinder_poison_duration_+%_final": ("PoisonDuration",),
    "faster_burn_%": ("IgniteDamageSpeed",), "faster_bleed_%": ("BleedDamageSpeed",), "faster_poison_%": ("PoisonDamageSpeed",),
}
MODEL = ("engine model choice: hits come at a steady pace; of the instances that last, the strongest that can be held deal damage, in "
         "expectation over hit chance, crit chance, ailment chance and roll; ailment chance is capped at 100 percent")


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
        self.chance_inc_own = {a: 0 for a in AILMENTS}        # increased chance of one ailment
        self.chance_more = {a: Fraction(1) for a in AILMENTS}
        self.magnitude_more = {a: Fraction(1) for a in AILMENTS}
        self.duration_more = {a: Fraction(1) for a in AILMENTS}
        self.poison_sum = 0      # the part of the poison chance that `poison_chance_+%` multiplies
        self.poison_whole = 0    # `poison_chance_+%`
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
        self.dot_mult = {t: 0 for t in (*TYPES, "all")}               # damage over time multiplier
        self.dot_more = {}  # {term of `dot_damage.more`: [percent, ...]}
        self.no_moving = False  # Bleeding deals no extra damage while the target moves
        self.consumed = []  # (source, stat, value)
        self.feeds = {}     # (source, stat, value) -> the ailments (or "dot") the stat changes
        self.skipped = []   # (source, stat, value, reason): a vocabulary stat that does not apply here


def whole_factor(percent):
    """`poison_chance_+%` as the client applies it (0x27977e0): the multiplier is rounded to a whole number first, so +49 percent changes
    nothing and +50 percent doubles."""
    return int(max(Fraction(100) + percent, Fraction(0)) / 100 + Fraction(1, 2))


_ELEMENTAL = ("fire", "cold", "lightning")
_DOT = ("dot_inc", "dot_mult", "dot_more")
_SHARED = (*_DOT, "chance_inc", "chance_more", "chance_double", "chance_whole", "magnitude_inc", "magnitude_more", "duration_inc", "duration_more", "faster")


def _read_shared(out, source, stat, value, spell):
    """A stat only the vocabulary of `catalog.dot_rules` holds: read when it plays one of the `_SHARED` parts without a limit (kind of
    skill, condition, count). Increases add to the stats above, "more" multiplies them, as in 0x28136b0, 0x2813f00 and 0x28147d0."""
    from ..catalog.dot_rules import VOCAB
    rule = VOCAB.get(stat)
    if rule is not None and rule.role == "no_moving":
        out.no_moving = True
        out.consumed.append((source, stat, value))
        out.feeds[(source, stat, value)] = rule.target
        return
    if rule is None or rule.role not in _SHARED:
        return
    spell_more = rule.role == "dot_more" and rule.scope == "spell modifiers" and spell
    if rule.scope and not spell_more or rule.when or rule.need or rule.per or rule.each:
        out.skipped.append((source, stat, value, "read by score_dot only"))
        return
    more = max(Fraction(100 + value, 100), Fraction(0))
    if rule.role in _DOT:
        names = rule.target if isinstance(rule.target, tuple) else (rule.target,)
        if rule.role == "dot_more":
            for t in ("spell",) if spell_more else ("dot",) if "_damage_over_time_" in stat else names:
                out.dot_more.setdefault(t, []).append(Fraction(value))
        else:
            for t in _ELEMENTAL if rule.target == "elemental" else names:
                getattr(out, rule.role)[t] += value
        out.consumed.append((source, stat, value))
        out.feeds[(source, stat, value)] = ("dot",)
        return
    for a in rule.target:
        if rule.role == "chance_inc":
            out.chance_inc_own[a] += value
        elif rule.role in ("magnitude_inc", "duration_inc", "faster"):
            getattr(out, rule.role)[a] += value
        elif rule.role == "chance_whole":
            out.poison_whole += value
        else:
            role = "chance_more" if rule.role == "chance_double" else rule.role
            getattr(out, role)[a] *= 2 if rule.role == "chance_double" else more
    out.consumed.append((source, stat, value))
    out.feeds[(source, stat, value)] = tuple(rule.target)


def read_stats(snapshot, stats, attack, spell, conditions=frozenset(), melee=False):
    """Inputs of the raw rows [(source, stat id, value)]. attack: the skill is an attack (a local weapon stat applies);
    spell: the skill is a spell (spell damage modifiers reach a skill's damage over time that says so); conditions: those that
    hold, for stats that name one; melee: the skill is a Melee skill."""
    from ..catalog.ailments import CONDITION, MELEE
    from ..catalog.dot_rules import POISON_SUM
    vocab = _vocab(snapshot)
    out = Inputs()
    for source, stat, value in stats:
        entry = vocab.get(stat)
        if entry is None:
            _read_shared(out, source, stat, value, spell)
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
            if stat in POISON_SUM:
                out.poison_sum += value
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


# The number of instances of an ailment one attacker's target holds, before the stats below. The client states no base: searched without a
# value in GameConstants (257 rows), Character.ot, Monster.ot, the BuffDefinitions rows (BuffLimit 0, Maximum_Stat empty), the buff
# MergeMode numbers (their names are not in the readable tables), the keyword popups and the stat texts. What it does state: the
# strongest copy of a debuff applies unless a text says otherwise, and some stats add an ignite or poisons, hold up to X bleeds or leave
# Necrotic Poison out of the count.
# One is an engine model choice (docs/specs/ailments.md), not a client value.
BASE_INSTANCES = 1


def _stack_limit(ailment, inp, scenario):
    """(limit, basis): the instances held at most, or None when unlimited (necrotic poison)."""
    declared = [(n, label) for a, n, label in scenario.stack_limits if a == ailment]
    if declared:
        return max(n for n, _ in declared), "declared: " + declared[0][1]
    if ailment == "poison" and inp.unlimited:
        return None, "stat: the Poison is Necrotic, which has no limit"
    if ailment == "bleed" and inp.stacks_set["bleed"]:
        return inp.stacks_set["bleed"], "stat: Bleeding up to X times"
    n = BASE_INSTANCES + inp.stacks_add[ailment]
    basis = f"model choice: base {BASE_INSTANCES}" + (f" + {inp.stacks_add[ailment]} from stats" if inp.stacks_add[ailment] else "")
    if ailment == "poison" and inp.poison_double:
        n, basis = n * 2, basis + ", doubled by a stat"
    return n, basis


def whole_chance(base, increased, more):
    """Bleeding or Poison chance: base x (100 + increased) and then x (100 + more), cut to a whole percent after each step as the client does
    (0x27b7760, 0x27b7ac0, 0x27b88d0, 0x27b8c30). more: a factor."""
    return Fraction(int(int(Fraction(base) * max(100 + Fraction(increased), Fraction(0)) / 100) * Fraction(more)))


@functools.lru_cache(maxsize=1)
def _gauss():
    """((node, weight), ...) of the 48 point Gauss-Legendre rule on 0..1, exact for polynomials up to degree 95."""
    n, out = 48, []
    for k in range(n):
        x = math.cos(math.pi * (k + 0.75) / (n + 0.5))
        for _ in range(100):
            p0, p1 = 1.0, x
            for j in range(2, n + 1):
                p0, p1 = p1, ((2 * j - 1) * x * p1 - (j - 1) * p0) / j
            slope = n * (x * p1 - p0) / (x * x - 1)
            step = p1 / slope
            x -= step
            if abs(step) < 1e-15:
                break
        out.append(((1 - x) / 2, 1 / ((1 - x * x) * slope * slope)))
    return tuple(out)


def _join(limit, a, b):
    out = [0.0] * (limit + 1)
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            out[min(i + j, limit)] += x * y
    return out


def _least(limit, hits, per_hit):
    """The chances of 0, 1, ... limit as min(limit, instances) of `hits` hits. per_hit: chance of 0, 1, 2, ... instances from one hit."""
    if len(per_hit) == 2:
        none, one = per_hit
        out = [0.0] * (limit + 1)
        if none <= 0:
            out[min(limit, hits)] = 1.0
            return out
        for j in range(min(limit, hits + 1)):
            out[j] = math.exp(math.lgamma(hits + 1) - math.lgamma(j + 1) - math.lgamma(hits - j + 1)
                              + (j * math.log(one) if j else 0.0) + (hits - j) * math.log(none)) if one > 0 or not j else 0.0
        out[limit] = max(0.0, 1.0 - sum(out[:limit]))
        return out
    total, power, n = [1.0], list(per_hit), hits
    while n:
        if n & 1:
            total = _join(limit, total, power)
        power, n = _join(limit, power, power) if n > 1 else power, n >> 1
    return total


def strongest(limit, hits, kinds):
    """`strongest_of` for one stream of hits."""
    return strongest_of(limit, [(hits, kinds)])


def _ages(parts):
    """[(chance, one more hit or not for each stream)] at a random moment. parts: for each stream the fraction of a hit beyond the whole ones
    its instances last. The streams strike in turn, 1 / len(parts) of a cycle apart, so their last hits are not independent."""
    n = len(parts)
    cuts = sorted({0.0, 1.0, *((x - i / n) % 1 for i, part in enumerate(parts) for x in (0.0, part))})
    out = {}
    for a, b in zip(cuts, cuts[1:]):
        key = tuple(((a + b) / 2 + i / n) % 1 < part for i, part in enumerate(parts))
        out[key] = out.get(key, 0.0) + b - a
    return sorted((w, key) for key, w in out.items())


def strongest_of(limit, streams):
    """(instances active, sum of their values) expected at a random moment. streams: ((hits, kinds), ...), one for each hand that strikes in turn.
    The hands strike equally often, each one as far from the other's strikes on both sides (`_ages`). An instance lasts for `hits` hits of its
    stream, which come at a steady pace, and of those that last the `limit` strongest of all streams deal
    damage (None: all). kinds: ((share of the hits, chance, low, high), ...) for the kinds of hit; a value is uniform between low and high; a
    chance above 1 gives more than one instance with the value of the hit.

    The sum is the integral over v of E[min(limit, instances stronger than v)]. A higher chance, value, limit or duration never lowers it."""
    streams = [(hits, [tuple(Fraction(x) for x in k) for k in kinds if k[0] > 0 and k[1] > 0]) for hits, kinds in streams]
    count = sum((p * c * hits for hits, kinds in streams for p, c, _, _ in kinds), Fraction(0))
    value = sum((p * c * hits * (lo + hi) / 2 for hits, kinds in streams for p, c, lo, hi in kinds), Fraction(0))
    most = [max((math.ceil(c) for _, c, _, _ in kinds), default=0) for _, kinds in streams]
    if limit is None or sum(math.ceil(hits) * m for (hits, _), m in zip(streams, most)) <= limit:  # never more than can be held
        return count, value
    rolls = [(int(hits), float(hits - int(hits)), m, [(float(p), int(c), float(c - int(c)), float(lo), float(hi)) for p, c, lo, hi in kinds])
             for (hits, kinds), m in zip(streams, most)]
    ages = _ages([part for _, part, _, _ in rolls])

    def least(v):
        held = []
        for whole, part, top, kinds in rolls:
            per_hit = [0.0] * (top + 1)
            for p, sure, extra, lo, hi in kinds:
                above = p * (1.0 if v < lo else 0.0 if v >= hi else (hi - v) / (hi - lo))
                per_hit[sure] += above * (1 - extra)
                if extra:
                    per_hit[sure + 1] += above * extra
            per_hit[0] += max(0.0, 1.0 - sum(per_hit))
            held.append((_least(limit, whole, per_hit), _least(limit, whole + 1, per_hit) if part else None))
        mean = 0.0
        for chance, longer in ages:
            total = [1.0]
            for (plain, more), one in zip(held, longer):
                total = _join(limit, total, more if one else plain)
            mean += chance * sum(i * x for i, x in enumerate(total))
        return mean
    edges, total = sorted({0.0, *(x for *_, kinds in rolls for r in kinds for x in r[3:])}), 0.0
    for a, b in zip(edges, edges[1:]):
        total += (b - a) * sum(w * least(a + (b - a) * x) for x, w in _gauss())
    return tuple(Fraction(f"{x:.13g}") for x in (least(-1.0), total))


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
    base, inc, more = Fraction(inp.chance[name]), Fraction(inp.chance_inc + inp.chance_inc_own[name]), inp.chance_more[name]
    if name == "poison":
        base += inp.poison_sum * (whole_factor(inp.poison_whole) - 1)
    mult = hit.crit_multiplier
    avg, avg_crit = (lo + hi) / 2, (lo + hi) / 2 * mult
    if name == "ignite":
        if scenario.enemy_level is None:
            raise ValueError("ignite needs the enemy level (its Ailment Threshold divides the Flammability)")
        threshold = _threshold(snapshot, scenario.enemy_level)
        flam = Fraction(c["IgniteChanceMultiplier"], threshold)
        ch, cr = (avg * flam + base) * (100 + inc) / 100 * more, (avg_crit * flam + base) * (100 + inc) / 100 * more
        # Flammability of earlier hits lasts its own duration and adds to the chance of the next hit.
        mean = ch * (1 - hit.crit) + cr * hit.crit
        carry = mean * max(hit.hit * hit.rate * r["flammability_duration"] - 1, Fraction(0))
        ch, cr = ch + carry, cr + carry
        out["flammability_threshold"] = threshold
        out["flammability_carried_percent"] = carry
    else:
        ch = cr = whole_chance(base, inc, more)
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
    potential = Fraction(0) if limit is None else concurrent / limit
    active, total = strongest(limit, hit.rate * duration, ((hit.hit * (1 - hit.crit), ch / 100, lo, hi),
                                                          (hit.hit * hit.crit, cr / 100, lo * mult, hi * mult)))
    source = total / active if active else Fraction(0)
    magnitude = Fraction(100 + inp.magnitude_inc[name], 100) * inp.magnitude_more[name]  # (1 + increased) x (1 + more)
    per_s = Fraction(c[PERCENT_CONSTANT[name]], 6000) * magnitude
    moving = name == "bleed" and scenario.moving and not (inp.stacks_set["bleed"] or inp.no_moving)
    if moving:
        per_s *= 1 + Fraction(r["bleed_moving_extra_percent"], 100)
    taken, parts = dot_taken(snapshot, scenario)
    eff, res = enemy_multiplier(DAMAGE_TYPE[name], enemy, rules, taken)
    dps = total * per_s * faster * eff
    out.update(applies=True, duration_s=duration, concurrent=concurrent, max_stacks=limit, max_stacks_basis=limit_basis,
               stack_potential=potential, source_damage=source, magnitude_factor=magnitude,
               per_second_of_source=per_s, damage_rate_factor=faster, active=active, resistance=res, damage_taken_percent=taken,
               enemy_multiplier=eff, moving=moving, dps=dps, per_instance_damage=source * per_s * faster * duration * eff)
    return out


def _dot_mods(inp, damage_type, spell):
    """(multiplier percent, more factor) of skill damage over time of a type; spell: spell modifiers reach it."""
    names = {"dot", "all", "spell", damage_type} | ({"elemental"} if damage_type in _ELEMENTAL else set())
    more = dot_damage.more({t: v for t, v in inp.dot_more.items() if t in names}, {"spell": spell})
    return inp.dot_mult[damage_type] + inp.dot_mult["all"], more


def nearest(x):
    """The client holds damage per minute as a whole number, rounded half up."""
    return int(Fraction(x) + Fraction(1, 2))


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
        mult, more = _dot_mods(inp, t, row["spell_modifiers_apply"] and spell)
        dps = Fraction(nearest(per_minute * max(Fraction(100 + inc + spell_inc, 100), Fraction(0)) * max(Fraction(100 + mult, 100), Fraction(0)) * more), 60) * eff
        items.append({"effect_id": row["effect_id"], "level": row["level"], "part": row["part"], "type": t,
                      "per_minute": per_minute, "increased_percent": inc, "spell_increased_percent": spell_inc,
                      "resistance": res, "damage_taken_percent": taken, "enemy_multiplier": eff, "dps": dps,
                      **({"dot_multiplier_percent": mult} if mult else {}), **({"more_factor": more} if more != 1 else {})})
    return items


def decay(rows, inp, scenario, hit, enemy, rules, snapshot, attack, spell):
    """Decay a build inflicts and the chaos damage of the skills that consume it, per second (steady state). Client data used:
    "Inflicts N Decay per second" (`base_decay_to_inflict_per_minute`), "Non-Herald Attack Hits inflict N Decay", "Removes N Decay from
    targets per second" with "Deals M Chaos damage per second if target has Decay" (`base_decay_to_consume_per_minute`,
    `base_chaos_damage_to_deal_per_minute_if_target_has_decay`: M / N chaos damage per Decay consumed), increased and more Decay
    inflicted, and the Decay popup (damage skills remove Decay while there is some; fully Decayed means a consuming skill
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
    dot_mult, dot_more = _dot_mods(inp, "chaos", spell_flag and spell)
    inc_factor = Fraction(100 + inc, 100) * max(Fraction(100 + dot_mult, 100), Fraction(0)) * dot_more
    for c in consumers:
        c["consumed_per_second"] = consumed * c["capacity_per_second"] / capacity if capacity else Fraction(0)
        c["dps"] = c["consumed_per_second"] * c["damage_per_decay"] * inc_factor * eff
        dps += c["dps"]
    notes.append("not modelled: Decay transferred from killed targets (`inflict_%_of_killed_targets_decay_to_another_target`: needs a kill "
                 "rate), Decay per 100 maximum Life, Decay lost with no consumer (the client states none)")
    return {"inflicted_per_second": inflicted, "multiplier": mult, "gains": gains, "consumers": consumers,
            "consumption_capacity_per_second": capacity, "consumed_per_second": consumed,
            "stock_growth_per_second": max(inflicted - capacity, Fraction(0)),
            "consumers_busy_share": min(inflicted / capacity, Fraction(1)) if capacity else Fraction(0),
            "increased_percent": inc, "resistance": res, "enemy_multiplier": eff, "dps": dps, "notes": notes}
