"""Damaging ailments, Withered, Decay and damage over time of skills with the stats a build can change (#315, opt-in).

`combat.ailments` holds the first model, which reads only the unlimited rows of this vocabulary. This one reads the vocabulary of `catalog.dot_rules`: chance (on hit, on
a critical hit, always, never), increased and more chance, magnitude (also of critical hits), duration, faster damage, instances held,
chance beyond 100 percent, Aggravated Bleeding, contributing and dealt damage types, the damage over time multiplier, Withered applied
by the hits and Decay. The formulas are the client's (docs/specs/dot-rules.md gives the function of each and the model choices).

All arithmetic is exact (`Fraction`) except the expected strongest of several instances (`ailments.strongest`) and one exponential (Aggravated share).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..catalog import dot_rules as cat
from . import dot_damage
from .ailments import DAMAGE_TYPE, DURATION_CONSTANT, PERCENT_CONSTANT, SOURCE, TYPES, enemy_multiplier, nearest, strongest, whole_chance, whole_factor

AILMENTS = ("ignite", "bleed", "poison")
ELEMENTAL = ("fire", "cold", "lightning")
WITHER_SECONDS = 4  # "Withered for 4 seconds on Hit": the stat ids and texts name it
BASE_INSTANCES = 1
BASE_BASIS = {"poison": "client: 1 plus the additional poisons (0x2763da0)",
              "ignite": "model choice: base 1 (the client states none)", "bleed": "model choice: base 1 (the client states none)"}
READER = "damage over time rules (opt-in, score_dot)"


@dataclass(frozen=True)
class Scenario:
    """What the build does not hold; every entry is the caller's declaration.

    enemy_level: monster level, whose Ailment Threshold divides Flammability (needed for ignite). moving: the target moves (Bleeding
    deals its extra damage). withered: stacks held on the target; None takes the stacks the hits of the build keep up. dot_taken:
    ((label, percent), ...) other increased damage taken over time. stack_limits: ((ailment, most held, label), ...). stats: ((source,
    stat id, value), ...) stat rows that are on no node, item or jewel. dot_skills: ((effect id, level[, part]), ...) other skills, or
    other parts of the main skill, whose damage over time and Decay hold on the target. conditions: conditions that hold, in the words of `catalog.dot_rules`. counts:
    {"Rage" | "Tribute" | "Frenzy Charge" | "Power Charge" | "Endurance Charge": n}."""

    enemy_level: int | None = None
    moving: bool = False
    withered: int | None = None
    dot_taken: tuple = ()
    stack_limits: tuple = ()
    stats: tuple = ()
    dot_skills: tuple = ()
    conditions: frozenset = frozenset()
    counts: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Facts:
    """What a rule's limits are checked against. types: the client skill types; weapons: ((slot, item class), ...) worn."""

    types: frozenset = frozenset()
    weapons: tuple = ()
    shield: bool = False
    attributes: dict = field(default_factory=dict)
    life: int = 0
    rarity: str = "Normal"
    counts: dict = field(default_factory=dict)
    conditions: frozenset = frozenset()

    def scope(self, scope, source):
        t = self.types
        attack, main = "Attack" in t, next((c for s, c in self.weapons if s == "Weapon 1"), "")
        if scope == "weapon":
            return attack and source.startswith("item:Weapon 1")
        if scope == "melee attack":
            return attack and "Melee" in t
        if scope == "bow":
            return attack and main == "Bow"
        if scope == "one handed attack":
            return attack and main in ONE_HANDED
        if scope == "physical spell":
            return "Spell" in t and "Physical" in t
        if scope == "non-channelling spell":
            return "Spell" in t and "Channel" not in t
        return {"attack": "Attack", "spell": "Spell", "projectile": "Projectile", "fire": "Fire", "cold": "Cold",
                "lightning": "Lightning"}[scope] in t

    def need(self, need):
        if need == "dual wielding":
            return len(self.weapons) == 2
        if need == "holding a Shield":
            return self.shield
        if need == "rare or unique enemy":
            return self.rarity in ("Rare", "Unique")
        n, name = need.split(" ", 1)
        return self.amount({"Intelligence": "Int"}.get(name, name)) >= int(n)

    def amount(self, name):
        """The count of a `per` rule: 0 when nothing declares it."""
        if name == "maximum Life":
            return int(self.life)
        return int(self.attributes.get(name, self.counts.get(name, 0)))


ONE_HANDED = frozenset({"Claw", "Dagger", "Wand", "One Hand Sword", "Thrusting One Hand Sword", "One Hand Axe", "One Hand Mace",
                        "Sceptre", "Flail", "Spear"})
ROW_SCOPES = ("spell modifiers", "projectile modifiers")  # settled per damage over time, by the flags of its skill


@dataclass(frozen=True)
class Row:
    source: str
    stat: str
    value: int  # as the stat holds it
    amount: Fraction  # what counts: whole steps of `per` times the value, or the percent a flag's text states
    rule: object


class Inputs:
    """The rows that hold for one skill. `used` collects the rows that changed a result, `skipped` the others with the reason."""

    def __init__(self, rows):
        self.rows, self.used, self.skipped = rows, set(), []
        self.lines = dot_damage.Lines()  # the hit model's conditional damage rows that reach skill damage over time

    def find(self, role, *targets):
        return [r for r in self.rows if r.rule.role == role
                and any(t in (r.rule.target if isinstance(r.rule.target, tuple) else (r.rule.target,)) for t in targets)]


def read(stats, facts):
    """`Inputs` of raw rows [(source, stat id, value)]."""
    out = Inputs([])
    for source, stat, value in stats:
        rule = cat.VOCAB.get(stat)
        if rule is None or not value:
            continue
        why = ""
        if rule.scope and rule.scope not in ROW_SCOPES and not facts.scope(rule.scope, source):
            why = f"needs: {rule.scope}"
        elif rule.when and rule.when not in facts.conditions:
            why = f"condition not declared: {rule.when}"
        elif rule.need and not facts.need(rule.need):
            why = f"does not hold: {rule.need}"
        amount = Fraction(rule.value or value)
        if not why and rule.per:
            steps = facts.amount(rule.per[0]) // rule.per[1]
            amount *= steps
            if not steps:
                why = f"fewer than {rule.per[1]} {rule.per[0]}"
        if why:
            out.skipped.append((source, stat, value, why))
        else:
            out.rows.append(Row(source, stat, value, amount, rule))
    return out


def _sum(rows, events=None):
    """Sum of the rows. A row "for each time ... Recently" counts the expected events of the past seconds, up to its cap."""
    total = Fraction(0)
    for r in rows:
        total += min(r.amount * events[r.rule.each], Fraction(r.rule.cap)) if r.rule.each else r.amount
    return total


def _more(rows, *percent):
    """One family of more stats, with `percent` that is no stat row: the client holds the product as a whole percent."""
    return dot_damage.whole(dot_damage.product((*(r.amount for r in rows), *percent)))


def _types(names):
    return set(TYPES) if names == "all" else set(ELEMENTAL) if names == "elemental" else set(TYPES) - {"chaos"} if names == "non-chaos" else {names}


def withered(snapshot, rules, inp, hit, scenario, aura=Fraction(0)):
    """{"stacks", "percent", ...}: increased damage taken over time from Withered. The stacks are declared, or what the hits keep up:
    hits per second x stacks per hit x duration, and the `aura` stacks of a Withering Presence, at most the client's limit."""
    limit = rules["withered_max_stacks"]
    take = inp.find("wither_magnitude", "wither")
    each = Fraction(rules["withered_dot_taken_percent"]) * max(Fraction(100) + _sum(take), Fraction(0)) / 100
    if scenario.withered is not None:
        if type(scenario.withered) is not int or not 0 <= scenario.withered <= limit:
            raise ValueError(f"Withered has 0 to {limit} stacks")
        stacks, basis, rows = Fraction(scenario.withered), "declared", []
    else:
        surpass, forever = inp.find("wither_surpass", "wither"), inp.find("wither_forever", "wither")
        longer = inp.find("wither_duration_inc", "wither")
        base = inp.find("wither_duration", "wither")
        inc = max(Fraction(100) + _sum(longer), Fraction(0)) / 100
        named = max((r.amount for r in base), default=Fraction(WITHER_SECONDS * 1000)) / 1000
        fixed = [r for r in inp.find("wither_chance", "wither") if "4_seconds" in r.stat or r.stat.startswith("spells_have")]
        plain = [r for r in inp.find("wither_chance", "wither") if r not in fixed]
        chaos = inp.find("wither_chaos", "wither")
        share = Fraction(0)
        if chaos:
            avg = sum((lo + hi for t, lo, hi in hit.ranges if t == "chaos"), Fraction(0)) / 2 * (1 + hit.crit * (hit.crit_multiplier - 1))
            share = _sum(chaos) * avg / _threshold(snapshot, scenario)

        def chance(pct):
            return pct / 100 if surpass else min(pct / 100, Fraction(1))
        applied = inp.find("wither_stacks", "wither")
        held = hit.hit * hit.rate * inc * (chance(_sum(fixed)) * WITHER_SECONDS + (chance(_sum(plain) + share) + _sum(applied)) * named)
        stacks = Fraction(limit) if forever and held + aura > 0 else min(held + aura, Fraction(limit))
        basis = "kept up by the hits" + (" and the aura" if aura else "")
        rows = [*fixed, *plain, *chaos, *applied, *surpass, *forever, *longer, *base]
    return {"stacks": stacks, "percent_per_stack": each, "percent": stacks * each, "basis": basis}, (rows + take if stacks > 0 else [])


def _threshold(snapshot, scenario):
    table, level = snapshot["ailment_threshold"], scenario.enemy_level
    if type(level) is not int or not 1 <= level <= len(table):
        raise ValueError(f"the Ailment Threshold needs the enemy level (1..{len(table)})")
    return table[level - 1]


def _limit(name, inp, scenario):
    """(most instances held or None, basis, rows)."""
    declared = [(n, label) for a, n, label in scenario.stack_limits if a == name]
    if declared:
        n, label = max(declared)
        return n, "declared: " + label, []
    free = inp.find("unlimited", name)
    if free:
        return None, "stat: Necrotic Poison has no limit", free
    fixed = inp.find("stacks_set", name)
    if fixed:
        return int(max(r.amount for r in fixed)), "stat: up to X times", fixed
    one = inp.find("stacks_one", name)
    if one:
        return 1, "stat: cannot Poison a Poisoned target again", one
    add, double = inp.find("stacks_add", name), inp.find("stacks_double", name)
    n = max(int(BASE_INSTANCES + _sum(add)), 0) * (2 if double else 1)
    return n, BASE_BASIS[name] + (f", {n} with the stats" if add or double else ""), add + double


def _aggravated(inp, hit, duration):
    """(share of the Bleeding's time it is Aggravated, rows). An instance is Aggravated from the first later hit that does it."""
    always = inp.find("aggravated", "bleed")
    if always:
        return Fraction(1), always
    on_hit, on_crit = inp.find("aggravate_hit", "bleed"), inp.find("aggravate_crit", "bleed")
    chance = min((_sum(on_hit) + hit.crit * _sum(on_crit)) / 100, Fraction(1))
    x = float(hit.hit * hit.rate * chance * duration)
    share = 1 - (1 - math.exp(-x)) / x if x > 0 else 0.0
    return Fraction(str(round(share, 12))), on_hit + on_crit


def ailment(name, rules, snapshot, inp, hit, scenario, enemy, limits, taken):
    """One damaging ailment of the skill's hits: {"applies", "dps", ...}. rules: the `catalog.dot_rules` rules; snapshot: the
    `catalog.ailments` snapshot; limits: `rules.monster_max_resist` of the hit model; taken: increased damage taken over time."""
    r, c = snapshot["rules"], snapshot["constants"]
    out = {"ailment": name, "applies": False, "dps": Fraction(0)}
    touched = []

    def take(role, *targets):
        rows = inp.find(role, *(targets or (name,)))
        touched.extend(rows)
        return rows
    can, cannot = inp.find("can", name), inp.find("cannot", name)
    types = set(SOURCE[name])
    for row in can:
        types |= _types(row.rule.target[1])
    for row in cannot:
        types -= _types(row.rule.target[1])
    touched += can + cannot
    ranges = {t: (Fraction(lo), Fraction(hi)) for t, lo, hi in hit.ranges}
    out["source_types"] = [t for t in TYPES if t in types]
    lo = sum((ranges[t][0] for t in out["source_types"] if t in ranges), Fraction(0))
    hi = sum((ranges[t][1] for t in out["source_types"] if t in ranges), Fraction(0))
    if hi <= 0:
        return {**out, "reason": "no source damage"}
    never = inp.find("never", name) + inp.find("no_dot", name)

    # Chance. The base may be the other ailment's ("calculated from your base chance to Poison instead").
    swap = take("swap")
    origin = {"bleed": "poison", "poison": "bleed"}[name] if swap else name
    chances, on_crit = take("chance", origin), _sum(take("chance_crit", origin))
    base = _sum(chances)
    summed = [r for r in chances if r.stat in cat.POISON_SUM]
    if summed and inp.find("chance_whole", origin):
        base += _sum(summed) * (whole_factor(_sum(take("chance_whole", origin))) - 1)
    increased, more = _sum(take("chance_inc")), _more(take("chance_more"), *((100,) if take("chance_double") else ()))
    mult, avg = Fraction(hit.crit_multiplier), (lo + hi) / 2
    carry = Fraction(0)
    ch, cr = whole_chance(base, increased, more), whole_chance(base + on_crit, increased, more)
    if name == "ignite":
        factor = max(Fraction(100) + increased, Fraction(0)) / 100 * more
        ch, cr = base * factor, (base + on_crit) * factor
        if c["AilmentChanceExponent"] != 1:
            raise ValueError("the client's AilmentChanceExponent is no longer 1")
        threshold = _threshold(snapshot, scenario)
        flam = Fraction(c["IgniteChanceMultiplier"], threshold) * factor
        ch, cr = ch + avg * flam, cr + avg * mult * flam
        # Flammability of earlier hits lasts its own duration and adds to the chance of the next hit.
        carry = (ch * (1 - hit.crit) + cr * hit.crit) * max(hit.hit * hit.rate * r["flammability_duration"] - 1, Fraction(0))
        ch, cr = ch + carry, cr + carry
        out.update(flammability_threshold=threshold, flammability_carried_percent=carry)
    always, always_crit = take("always"), take("always_crit")
    if always:
        ch, cr = max(ch, Fraction(100)), max(cr, Fraction(100))
    if always_crit:
        cr = max(cr, Fraction(100))
    surpass = inp.find("surpass", name)
    if surpass:
        if max(ch, cr) > 100:
            touched += surpass
    else:
        ch, cr = min(ch, Fraction(rules["chance_cap_percent"])), min(cr, Fraction(rules["chance_cap_percent"]))
    p = (ch * (1 - hit.crit) + cr * hit.crit) / 100
    if p <= 0:
        return {**out, "reason": "no chance to inflict", "chance_per_hit": Fraction(0)}
    if never:
        inp.used.update(never)
        return {**out, "reason": "a stat prevents it: " + never[0].stat, "chance_per_hit": Fraction(0)}
    out.update(chance_on_hit=ch, chance_on_crit=cr, chance_per_hit=p)

    # Faster damage and duration. Expected events of the past seconds feed the "Recently" rows.
    recent = hit.hit * hit.rate * rules["recently_seconds"]
    events = {"hits": recent, "inflicted": recent * p}
    faster = max(Fraction(100) + _sum(take("faster"), events), Fraction(1)) / 100
    base_s, crimson = Fraction(c[DURATION_CONSTANT[name]]), take("crimson_assault")
    if crimson:
        base_s = Fraction(rules["crimson_assault_duration_seconds"])
    duration = (base_s * max(Fraction(100) + _sum(take("duration_inc"), events), Fraction(0)) / 100 * _more(take("duration_more")) / faster)
    if duration <= 0:
        return {**out, "reason": "no duration"}

    # Instances held.
    concurrent = hit.hit * p * hit.rate * duration
    limit, basis, rows = _limit(name, inp, scenario)
    touched += rows
    if limit == 0:
        return {**out, "reason": "no instance can be held"}

    # Magnitude. A critical hit's own increase joins the other increases of the instances it inflicts.
    inc, crit_inc = _sum(take("magnitude_inc"), events), Fraction(0)
    crit_rows = inp.find("magnitude_crit", name)
    if hit.crit > 0 and cr > 0:
        touched += crit_rows
        crit_inc = _sum(crit_rows)
    rows = take("magnitude_more")  # two families: all damaging ailments, and the ailment's own with Crimson Assault
    shared = [x for x in rows if x.rule.target == cat.ALL]
    own = [x for x in rows if x not in shared]
    more = _more(shared) * _more(own, *((rules["crimson_assault_more_percent"],) if crimson else ()))
    magnitude, magnitude_crit = (max(Fraction(100) + x, Fraction(0)) / 100 * more for x in (inc, inc + crit_inc))
    # The strongest of those that last deal damage. Their value is source damage x magnitude.
    active, total = strongest(limit, hit.rate * duration, (
        (hit.hit * (1 - hit.crit), ch / 100, lo * magnitude, hi * magnitude),
        (hit.hit * hit.crit, cr / 100, lo * mult * magnitude_crit, hi * mult * magnitude_crit)))
    per_s = Fraction(c[PERCENT_CONSTANT[name]], 6000)
    aggravated = Fraction(0)
    if name == "bleed":
        still = inp.find("no_moving", name) or inp.find("stacks_set", name)
        if still:  # no extra damage on a moving target, so none from Aggravated Bleeding either
            touched += still if scenario.moving or crimson or _aggravated(inp, hit, duration)[0] else []
        elif scenario.moving:
            per_s *= 1 + Fraction(r["bleed_moving_extra_percent"], 100)
        else:  # Aggravated Bleeding deals the damage of a moving target, so it adds nothing on a moving one
            aggravated, rows = _aggravated(inp, hit, duration)
            if crimson:
                aggravated, rows = Fraction(1), []
            touched += rows
            per_s *= 1 + Fraction(rules["aggravated_extra_percent"], 100) * aggravated
    deals = take("deals")
    damage_type = deals[0].rule.target[1] if deals else DAMAGE_TYPE[name]
    multiplier, resistance = enemy_multiplier(damage_type, enemy, limits, taken)
    inp.used.update(touched)
    out.update(applies=True, damage_type=damage_type, duration_s=duration, concurrent=concurrent, max_stacks=limit, max_stacks_basis=basis,
               active=active, magnitude_factor=magnitude, magnitude_factor_crit=magnitude_crit, damage_rate_factor=faster,
               aggravated_share=aggravated, resistance=resistance, damage_taken_percent=taken, enemy_multiplier=multiplier,
               source_damage=total / active if active else Fraction(0), dps=total * per_s * faster * multiplier)
    return out


def _term(rule, damage_type):
    """The client function that multiplies a more damage stat of the vocabulary (`dot_damage.more`)."""
    if rule.scope in ROW_SCOPES:
        return rule.scope.split(" ")[0]
    return rule.target if isinstance(rule.target, str) else damage_type


def _dot_factor(damage_type, stats, inp):
    """(increased percent, multiplier percent, more factor, rows) of one skill's damage over time of a type."""
    names = ("all", damage_type) + (("elemental",) if damage_type in ELEMENTAL else ())
    flags = {"spell": bool(stats.get(cat.SPELL_FLAG)), "projectile": bool(stats.get(cat.PROJECTILE_FLAG))}
    fits = {"spell modifiers": flags["spell"], "projectile modifiers": flags["projectile"]}
    inc = [r for r in inp.find("dot_inc", *names) if fits.get(r.rule.scope, True)]
    mult, more = inp.find("dot_mult", *names), [r for r in inp.find("dot_more", *names) if fits.get(r.rule.scope, True)]
    lines, parts = inp.lines.find(damage_type, flags), {}
    for row in more:
        parts.setdefault("dot" if "_damage_over_time_" in row.stat else _term(row.rule, damage_type), []).append(row.amount)
    for line in lines:
        if line.kind == "MORE":
            parts.setdefault(line.term, []).append(line.amount)
    total = _sum(inc) + sum((x.amount for x in lines if x.kind == "INC"), Fraction(0))
    return total, _sum(mult), dot_damage.more(parts, flags), inc + mult + more + lines


def own_part(stats, first):
    """The stats of a later part without the damage over time and Decay of the first part, which the catalog repeats on every later part."""
    amounts = (*cat.SKILL_DOT, cat.DECAY_INFLICT, cat.DECAY_CONSUME, cat.DECAY_DAMAGE)
    return {s: v - (first.get(s, 0) if s in amounts else 0) for s, v in stats.items()}


def skill_dot(key, stats, inp, enemy, limits, taken):
    """The damage over time a skill's own stat set deals, by type: per minute x increases x multiplier x more, as a whole number, / 60 x the enemy."""
    out = []
    blocked = inp.find("no_dot", *AILMENTS)
    for stat, damage_type in cat.SKILL_DOT.items():
        per_minute = stats.get(stat, 0)
        if not per_minute:
            continue
        if blocked:
            inp.used.update(blocked)
            continue
        inc, mult, more, rows = _dot_factor(damage_type, stats, inp)
        multiplier, resistance = enemy_multiplier(damage_type, enemy, limits, taken)
        inp.used.update(rows)
        out.append({"skill": list(key), "type": damage_type, "per_minute": per_minute, "increased_percent": inc,
                    "dot_multiplier_percent": mult, "more_factor": more, "resistance": resistance, "enemy_multiplier": multiplier,
                    "dps": Fraction(nearest(per_minute * max(100 + inc, Fraction(0)) / 100 * max(100 + mult, Fraction(0)) / 100 * more), 60) * multiplier})
    return out


def decay(skills, hit, enemy, limits, taken):
    """Decay inflicted per second and the chaos damage of the skills that consume it, or None. skills: [(key, stats, inputs, main)], main
    True for the skill whose hits are scored. As in `combat.ailments`: Decay is only removed by consuming it, a consumer is used all the time."""
    gains, consumers = [], []
    for key, stats, inp, main in skills:
        rows = inp.find("decay_inc", "decay") + inp.find("decay_more", "decay")
        factor = max(Fraction(100) + _sum(inp.find("decay_inc", "decay")), Fraction(0)) / 100 * _more(inp.find("decay_more", "decay"))
        per_s = Fraction(0) if stats.get(cat.NO_DECAY) else Fraction(stats.get(cat.DECAY_INFLICT, 0), 60)
        on_hit = inp.find("decay_hit", "decay") if main else []
        per_s += _sum(on_hit) * hit.hit * hit.rate
        if per_s > 0:
            gains.append({"skill": list(key), "per_second": per_s * factor, "factor": factor, "rows": (inp, rows + on_hit)})
        used, damage = stats.get(cat.DECAY_CONSUME, 0), stats.get(cat.DECAY_DAMAGE, 0)
        if used and damage:
            inc, mult, more, rows = _dot_factor("chaos", stats, inp)
            multiplier, _ = enemy_multiplier("chaos", enemy, limits, taken)
            consumers.append({"skill": list(key), "capacity_per_second": Fraction(used, 60), "damage_per_decay": Fraction(damage, used),
                              "factor": max(100 + inc, Fraction(0)) / 100 * max(100 + mult, Fraction(0)) / 100 * more * multiplier,
                              "rows": (inp, rows)})
    if not gains and not consumers:
        return None
    inflicted = sum((g["per_second"] for g in gains), Fraction(0))
    capacity = sum((c["capacity_per_second"] for c in consumers), Fraction(0))
    consumed, dps = min(inflicted, capacity), Fraction(0)
    for c in consumers:
        c["dps"] = consumed * c["capacity_per_second"] / capacity * c["damage_per_decay"] * c["factor"]
        dps += c["dps"]
    if dps > 0:
        for item in consumers + (gains if inflicted < capacity else []):  # above the capacity, more Decay changes nothing
            item["rows"][0].used.update(item["rows"][1])
    for item in gains + consumers:
        del item["rows"]
    return {"inflicted_per_second": inflicted, "consumed_per_second": consumed, "capacity_per_second": capacity, "gains": gains,
            "consumers": consumers, "dps": dps}


# ---------------------------------------------------------------- supports

def support_route(record):
    """("split", "") when this model reads every stat of the support, else ("refused", reason). A split support changes no hit, so the
    hit model scores the build without it. record: a `catalog.dot_rules` support."""
    if record["weapons"]:
        return "refused", "weapon restriction"
    if record["sets"]:
        return "refused", "additional stat sets"
    added = [t for t in record["added"] if t not in ("Duration", "Cooldown") and not t.startswith("SupportedBy")]
    if added:
        return "refused", "added skill types: " + ", ".join(added)
    hits = sorted({s for stats in record["levels"].values() for s in stats if s in cat.HIT_MORE})
    if hits:
        return "refused", "changes the hit too: " + ", ".join(hits)
    unread = sorted({s for stats in record["levels"].values() for s in stats if s not in cat.VOCAB and s not in cat.NEUTRAL})
    if unread:
        return "refused", "stats not read: " + ", ".join(unread)
    return "split", ""


# ---------------------------------------------------------------- coverage claims

DECLARED_COUNTS = ("Tribute", "Rage", "Power Charge", "Frenzy Charge", "Endurance Charge")
COMPANION = "the caller lists the skill and part whose damage over time holds (Scenario.dot_skills)"


def status_of(rule):
    """(coverage status, reason) of a rule: `modeled` when the build alone settles it, `modeled_declared` when the caller declares its
    condition, count or enemy, `partial` when it is read for one kind of skill only."""
    if rule.scope:
        return "partial", ("read for hits with the weapon that carries it" if rule.scope == "weapon" else f"read only for: {rule.scope}")
    if rule.when:
        return "modeled_declared", f"the caller declares: {rule.when}"
    if rule.per and rule.per[0] in DECLARED_COUNTS:
        return "modeled_declared", f"the caller declares the count: {rule.per[0]}"
    if rule.need in ("100 Tribute", "rare or unique enemy"):
        return "modeled_declared", f"the caller declares: {rule.need}"
    return "modeled", ""


# Stats of the vocabulary that reach Shock, Chill, Freeze or Electrocute too. This model reads them for Ignite, Bleeding and Poison only.
ALSO_ELEMENTAL = frozenset({
    "chance_to_freeze_shock_ignite_%", "cannot_inflict_elemental_ailments", "active_skill_never_freeze_shock_ignite", "ailment_chance_+%",
    "ailment_chance_+%_vs_rare_or_unique_enemy", "projectile_ailment_chance_+%", "one_handed_attack_ailment_chance_+%",
    "elemental_ailment_chance_+%", "support_ailment_cooldown_ailment_chance_+%_final", "ailment_effect_+%",
    "ailment_effect_+%_with_skills_that_have_consumed_charges", "spell_ailment_magnitude_+%_per_100_max_life_with_non_channelling_skills",
    "elemental_ailment_magnitude_+%", "spell_elemental_ailment_magnitude_+%", "base_all_ailment_duration_+%",
    "status_ailments_you_inflict_duration_+%_with_bows", "base_elemental_status_ailment_duration_+%", "ignite_shock_chill_duration_+%",
    "support_unending_ailments_all_ailment_duration_+%_final", "all_damage_can_ignite_freeze_shock",
    "elemental_damage_also_contributes_to_flammability_ignite_chill_freeze_and_shock", "physical_damage_can_ignite_freeze_shock",
    "chaos_damage_can_ignite_chill_and_shock"})
HALF = "read for Ignite, Bleeding and Poison only, not for the elemental ailments it reaches too"


def _elemental_reads(where):
    """The stats the elemental ailment model (#344) reads in full. where: "mods" (nodes, items, jewels), "skills" or "supports", whose stats
    it does not read. A stat of ALSO_ELEMENTAL counts as read when both models read it."""
    from ..catalog import elemental_ailments
    from . import elemental
    if where == "supports":
        return frozenset()
    own = getattr(elemental, "claims" if where == "mods" else "skill_claims", None)
    return frozenset(own() if own else elemental_ailments.VOCAB)


def _both(stat, claim, elemental):
    if stat not in ALSO_ELEMENTAL or stat in elemental:
        return claim
    return ("partial", claim[1], HALF + (f"; {claim[2]}" if claim[2] else ""))


def claims(where="mods"):
    """{stat id: (status, reader, reason)} of the stats `score_dot` consumes from nodes, items and jewels ("mods") or from "supports"."""
    elemental = _elemental_reads(where)
    out = {s: _both(s, (status_of(r)[0], READER, status_of(r)[1]), elemental) for s, r in cat.VOCAB.items()}
    for s in ("active_skill_withered_base_duration_ms", "support_withered_base_duration_ms"):
        del out[s]
    return out


def skill_claims(types, hit, first):
    """{stat id: (status, reader, reason)} of the stats of a skill's own stat sets. types: its client skill types, which settle a rule read
    for one kind of skill; hit: the hit model scores the skill; first: the stats with a value on its first part. Damage over time and Decay of
    a skill are declared: they mostly sit on a part without a hit, which the caller lists, and they are taken to hold all the time."""
    out = {s: ("modeled_declared", READER, COMPANION) for s in cat.SKILL_STATS if s != cat.NO_DECAY}
    own, elemental = Facts(types=frozenset(types)), _elemental_reads("skills")
    for stat, rule in cat.VOCAB.items() if hit else ():
        if rule.scope in ROW_SCOPES:
            continue
        status, why = status_of(replace(rule, scope="") if rule.scope and own.scope(rule.scope, "") else rule)
        out[stat] = _both(stat, (status, READER, why), elemental) if stat in first else ("partial", READER, "read only when the build scores the later part that holds it")
    return out


RANK = {"modeled": 3, "modeled_declared": 2, "partial": 1}


def better(now, claim):
    """The claim when it says more than the present (status, reader, reason), else the present: a claim never lowers a unit."""
    return claim if claim and RANK[claim[0]] > RANK.get(now[0], 0) else now


def collect(inputs):
    """For the coverage map, from `read_tables(typed3=True)`: {"skills": {effect id: [the stat ids with a value on the first part, those of
    any part]}, "supports": {support id: "split" or the reason it is refused}}."""
    from ..catalog import stat_sets, typed_damage
    tables = inputs[-1]["tables"]
    levels = typed_damage.build(inputs, "catalog.typed_damage/3")["levels"]
    skills = {}
    for row in cat.project_skills(tables, levels, stat_sets.project_parts(tables, levels)):
        first, whole = skills.setdefault(row["effect_id"], (set(), set()))
        whole.update(row["stats"])
        first.update(row["stats"] if row["part"] == 1 else ())
    routes = {k: support_route(r) for k, r in cat.project_supports(tables).items()}
    return {"skills": {k: [sorted(x) for x in v] for k, v in sorted(skills.items())}, "supports": {k: why or route for k, (route, why) in routes.items()}}
