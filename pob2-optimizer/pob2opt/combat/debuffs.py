"""Armour Break, Exposure, Intimidate, Blind, Maim, Hinder and Crushed that the build's hits put on the enemy (#378, opt-in).

Client data only (`catalog.debuffs`); formulas, addresses and model choices are in docs/specs/enemy-debuffs.md. `read_stats` reads the build's
raw stats, `break_cycle` how long the enemy's armour takes to break and how long it stays Fully Broken, `states` the debuffs as independent
dimensions with their uptime (`combat.uptime`), and `DebuffedEnemy` is the enemy the hit model meets in one joint state.
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field, fields, replace
from fractions import Fraction

from ..catalog.debuffs import CONDITION, CONSUMES, VOCAB
from . import uptime
from .mitigation import for_hit, mitigate, penetrated
from .round3 import PenEnemy

SUFFIX = "+debuffs"
RARITIES = ("normal", "magic", "rare", "unique")
ELEMENTS = ("cold", "fire", "lightning")
CONDITIONS = tuple(sorted(set(CONDITION.values())))
MAX_STEPS = 64       # armour values kept of one fill (a longer fill is averaged in 64 equal parts)
MAX_HITS = 20_000    # landing hits simulated before a fill counts as never ending
MAX_STATES = 1024
DEMOLISHED_CAP = 20  # the text of the Smelting support's stat: "up to 20%"
# The game's wording of the rows a state enables (stat lexicon, verbatim).
WORDS = {
    "broken": ("against Enemies with Fully Broken Armour",),
    "exposure": ("against Enemies with Exposure", "against enemies with Exposure"),
    "blind": ("against Blinded Enemies", "for Enemies Blinded by you"),
    "maim": ("against Maimed Enemies",),
    "hinder": ("against Hindered Enemies",),
}
BROKEN_TENTHS = "per 10% of target's Armour that is Broken"
# Wordings the states give: a build that declares one itself would have it in every state.
COMPUTED = frozenset(w.casefold() for words in WORDS.values() for w in words) | {BROKEN_TENTHS.casefold()}
# Rows those words enable that the hit model applies: the score weights them by the state's uptime.
STATE_STATS = ("damage_+%_against_enemies_with_fully_broken_armour", "critical_strike_damage_+%_against_enemies_with_fully_broken_armour",
               "fire_damage_+%_per_10%_armour_break")
# Row names the stat lexicon gives the vocabulary (the coverage count moves such an unapplied row to applied).
ROW_NAMES = {"broken_armour_and_sundered_armour_debuff_effect_+%": ("SunderedArmourEffect", "BrokenArmourEffect"),
             "exposure_effect_+%": ("ExposureEffect",), "base_intimidate_effect_+%": ("IntimidateEffect",)}


def num(x):
    """12 significant digits as a Fraction: the same on every Python version, with a bounded denominator."""
    return Fraction(f"{float(x):.12g}")


@dataclass(frozen=True)
class Scenario:
    """What the build and the client do not state. rarity: normal, magic, rare or unique (None: the build's). stats: extra (source, stat id,
    value) rows. conditions: "boosted" (the skill is a Boosted Skill), "enemy_in_presence" (the enemy stands in the player's Presence).
    block: a `combat.block.Scenario`: blocks happen at the rate `score_block` finds with it (needs its snapshots), not at the community rate."""

    rarity: str | None = None
    stats: tuple = ()
    conditions: frozenset = frozenset()
    block: object = None

    def __post_init__(self):
        if self.rarity is not None and self.rarity not in RARITIES:
            raise ValueError(f"rarity must be one of {RARITIES}")
        if not set(self.conditions) <= set(CONDITIONS):
            raise ValueError(f"unknown condition: the model reads {CONDITIONS}")


def _added(a, b):
    out = dict(a)
    for k, v in b:
        out[k] = out.get(k, 0) + v
    return tuple(sorted(out.items()))


def _union(a, b):
    return tuple(sorted({*a, *b}))


@dataclass(frozen=True)
class DebuffedEnemy(PenEnemy):
    """An enemy in one joint state of the debuffs. armour_steps: the armour values its hits meet, equally likely (the fill of an Armour Break);
    reduction: additional physical damage reduction in percent (Crushed: negative); type_taken: ((type, percent), ...) increased damage taken;
    resist_as: ((type, percent), ...) the resistance the hit uses instead of the enemy's own; unpenetrated: the types of a treated or ignored
    resistance, which penetration does not lower further (0x2806430); negated: the types whose final resistance (after exposure, the floor
    and the maximum) counts negated.
    The rest is the opt-in conversion model's (#376). ignore_positive: types ignored only above 0; crit_ignore, crit_ignore_positive: the
    same for the critical part of the hit; no_pen: types the hit can neither penetrate nor ignore, a treated resistance still counts;
    negate_pct: percent chance that the hit counts all three elemental resistances negated, None when the joint state already says it."""

    armour_steps: tuple = ()
    reduction: Fraction = Fraction(0)
    type_taken: tuple = ()
    resist_as: tuple = ()
    unpenetrated: tuple = ()
    negated: tuple = ()
    ignore_positive: tuple = ()
    crit_ignore: tuple = ()
    crit_ignore_positive: tuple = ()
    no_pen: tuple = ()
    negate_pct: Fraction | None = Fraction(0)

    def _bare(self, **changes):
        """A plain copy for the mitigation of one hit."""
        return DebuffedEnemy(**{**{f.name: getattr(self, f.name) for f in fields(DebuffedEnemy)}, **changes})

    def of_hit(self, crit):
        """This enemy as the critical or the other part of the hit meets it."""
        extra = self.crit_penetration if crit else self.plain_penetration
        ignore, positive = (self.crit_ignore, self.crit_ignore_positive) if crit else ((), ())
        if not (extra or ignore or positive):
            return self
        return self._bare(penetration=_added(self.penetration, extra), resist_as=_added(self.resist_as, tuple((t, 0) for t in ignore)),
                          unpenetrated=_union(self.unpenetrated, ignore), ignore_positive=_union(self.ignore_positive, positive))

    def negations(self):
        """[(probability, enemy)] of the joint state of the elemental resistances: negated or not."""
        p = Fraction(min(max(self.negate_pct or 0, 0), 100)) / 100
        return [(q, self._bare(negate_pct=None, **more)) for q, more in ((1 - p, {}), (p, {"negated": _union(self.negated, ELEMENTS)})) if q]

    def met(self, res, kind, rules):
        """The resistance the hit meets, `res` being the enemy's after exposure, the floor and the maximum. The client's order (0x2806430,
        chaos 0x2806fd0): treated, "cannot penetrate or ignore", ignored, penetrated."""
        if kind in self.negated:  # the hit counts the final resistance negated, the maximum holds again
            res = min(-res, rules.monster_max_resist)
        treated = dict(self.resist_as).get(kind)
        if kind in self.no_pen:
            return treated or res
        res = res if treated is None else treated
        if kind in self.ignore_positive and treated is None:
            res = min(res, 0)
        return res if kind in self.unpenetrated else penetrated(res, kind, self, rules)

    def physical_reduction(self, amount, cap):
        """min(cap, additional + armour / (armour + 10 x damage)), averaged over the armour values. The cap comes last, as in the client
        (executable function 0x2b94cd0), and nothing stops the result from being negative (Crushed popup)."""
        steps = self.armour_steps or (self.armour,)
        extra = Fraction(self.reduction, 100)
        total = Fraction(0)
        for a in steps:
            ratio = Fraction(a) / (Fraction(a) + 10 * amount) if amount else Fraction(0)
            total += min(cap, extra + (num(ratio) if self.armour_steps else ratio))
        return total / len(steps)

    def with_hit(self, other):
        """This enemy with the penetration, resistance rules and states a hit's own rows give (`round3.Taken.enemy`,
        `damage_matrix.Read.enemy`). `negate_pct` is not taken over: the caller decides the negation once."""
        rules = {}
        if isinstance(other, DebuffedEnemy):
            rules = {k: _union(getattr(self, k), getattr(other, k))
                     for k in ("unpenetrated", "ignore_positive", "crit_ignore", "crit_ignore_positive", "no_pen")}
            rules["resist_as"] = _added(self.resist_as, other.resist_as)  # treated resistances add up, an ignored one is 0
        return replace(self, penetration=_added(self.penetration, other.penetration), exposure=_added(self.exposure, other.exposure),
                       elemental_floor=min(self.elemental_floor, other.elemental_floor),
                       crit_penetration=_added(self.crit_penetration, other.crit_penetration),
                       plain_penetration=_added(self.plain_penetration, other.plain_penetration), **rules, taken_pct=self.taken_pct + other.taken_pct,
                       physical_taken_pct=self.physical_taken_pct + other.physical_taken_pct,
                       chaos_taken_pct=self.chaos_taken_pct + other.chaos_taken_pct)


@dataclass
class Inputs:
    """Sums of the build's debuff stats by role. rows: {role: [(source, stat, value)]}; skipped: (source, stat, value, reason)."""

    sums: dict = field(default_factory=dict)
    rows: dict = field(default_factory=dict)
    skipped: list = field(default_factory=list)
    refused: list = field(default_factory=list)
    cannot_break: bool = False

    def __getitem__(self, role):
        return self.sums.get(role, 0)

    def values(self, role):
        return [v for _, _, v in self.rows.get(role, ()) if v]


def read_stats(stats, attack=False, spell=False, conditions=frozenset(), local_slots=("Weapon 1",)):
    """`Inputs` of raw rows [(source, stat id, value)]. attack, spell: the skill's kind; local_slots: the weapon slots the skill hits with."""
    out = Inputs()
    for source, stat, value in stats:
        if stat in CONSUMES and value:
            if stat == "cannot_break_armour":
                out.cannot_break = True
            else:
                out.refused.append(f"{source} {stat}: a hit that consumes Fully Broken Armour is not modelled")
            continue
        entry = VOCAB.get(stat)
        if entry is None:
            continue
        role, scope = entry
        if scope == "support" and not source.startswith("support:"):
            continue  # nodes and items: the round 3 rules of the hit model read it
        why = ""
        if scope == "local" and not (attack and any(source.startswith(f"item:{s}:") for s in local_slots)):
            why = "weapon stat: needs an attack with that weapon"
        elif scope == "attack" and not attack:
            why = "attacks only"
        elif scope == "spell" and not spell:
            why = "spells only"
        elif stat in CONDITION and CONDITION[stat] not in conditions:
            why = f"condition not declared: {CONDITION[stat]}"
        if why:
            out.skipped.append((source, stat, value, why))
            continue
        out.sums[role] = out.sums.get(role, 0) + value
        out.rows.setdefault(role, []).append((source, stat, value))
    return out


@dataclass(frozen=True)
class HitFacts:
    """The skill's hit as the hit model has it. average: {type: damage of a non-crit hit before the enemy's mitigation}; crit_multiplier;
    crit and hit: chances 0..1 (crit: of a landing hit); attempts: hits a second before the hit chance; own: a `PenEnemy` with the
    penetration and enemy states of the hit's own rows (`round3.Taken.enemy`), None without."""

    average: dict
    crit_multiplier: Fraction
    crit: float
    hit: float
    attempts: float
    own: object = None

    @property
    def landing(self):
        return self.attempts * self.hit


def _round_away(x):
    """Half away from zero, then truncated: how the client rounds the amount (executable 0x27fd7fc to 0x27fd825)."""
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


def breaker(inp, hit, states, rules, snapshot, rarity):
    """f(armour left) -> (armour broken by a non-crit hit, by a crit). states: [(probability, `DebuffedEnemy`)] the enemy may be in, apart
    from its armour. Flat amounts: round(sum x (1 + increased) x more), both factors at least 0 (0x27fd510); the flat amount of a crit is
    rounded on its own (0x27fde90). Percent of damage dealt: the mean over the states of the damage after the enemy's mitigation, with the
    same factors, not rounded."""
    if inp.cannot_break:
        return lambda armour: (0.0, 0.0)
    more = 1.0
    for v in inp.values("break_more"):
        more *= max(100 + v, 0) / 100
    final = max(100 + snapshot["break_final"][rarity], 0) / 100
    parts = []  # (armour does not change this much, {what the physical hit meets: [weight, amount, enemy]}) for a hit and for a crit
    for crit in (False, True):
        inc = max(100 + inp["break_inc"] + (inp["break_inc_crit"] if crit else 0), 0) / 100
        fixed_part = float(_round_away(inp["break_flat"] * inc * more) + (_round_away(inp["break_flat_crit"] * inc * more) if crit else 0))
        damage = {t: v * (hit.crit_multiplier if crit else 1) for t, v in hit.average.items()}
        pct = {t: inp["break_pct_all"] + (inp["break_pct_" + t] if t in ("fire", "chaos") else 0) for t in damage if t != "physical"}
        others, physical = {t: damage[t] for t, v in pct.items() if v}, {}
        for p, foe in states:
            met = for_hit(foe if hit.own is None else foe.with_hit(hit.own), crit)
            for t, v in mitigate(others, met, rules).items() if others else ():
                fixed_part += p * float(v) * pct[t] / 100 * inc * more
            own = inp["break_pct_all"] + inp["break_pct_physical"] + (inp["break_pct_crushed"] if foe.reduction < 0 else 0)
            if own and damage.get("physical"):
                key = met.reduction, met.taken_pct, met.physical_taken_pct, met.type_taken, own
                physical.setdefault(key, [0.0, damage["physical"], met])[0] += p * own / 100 * inc * more
        parts.append((fixed_part, list(physical.values())))

    def amounts(armour):
        out = []
        for fixed_part, physical in parts:
            total = fixed_part
            for weight, amount, met in physical:
                total += weight * float(mitigate({"physical": amount}, replace(met, armour=int(armour)), rules)["physical"])
            out.append(total * final)
        return tuple(out)
    amounts.by_armour = any(physical for _, physical in parts)
    return amounts


def break_amounts(inp, hit, enemy, rules, snapshot, rarity, states=None):
    """(armour broken by a non-crit hit, by a crit) at the enemy's full armour. states: as in `breaker`, None for the enemy as it is."""
    return breaker(inp, hit, states or [(1.0, enemy_in(enemy, ()))], rules, snapshot, rarity)(enemy.armour)


def _steps(armour):
    """At most MAX_STEPS equally likely values with the mean of `armour`: a longer fill is cut in equal parts, a hit on a cut counts in both."""
    n = len(armour)
    if n <= MAX_STEPS:
        return tuple(num(a) for a in armour)
    before = [0.0]
    for a in armour:
        before.append(before[-1] + a)

    def upto(k):  # the armour summed over the first k / MAX_STEPS of the fill
        whole, rest = divmod(k * n, MAX_STEPS)
        return before[whole] + (armour[whole] * rest / MAX_STEPS if rest else 0.0)
    return tuple(num((upto(k + 1) - upto(k)) * MAX_STEPS / n) for k in range(MAX_STEPS))


def break_cycle(inp, hit, enemy, rules, snapshot, rarity, states=None):
    """The steady cycle of the enemy's armour: hits break it down to 0, it stays Fully Broken for its duration (a hit does not refresh it),
    then it is whole again. A dict: breaks, hits_to_break, fill_s, broken_s, uptime, steps (armour each filling hit meets), tenths (mean
    of the whole tenths broken over the fill). states: as in `breaker`, None for the enemy as it is."""
    out = {"breaks": False, "uptime": 0.0, "hits_to_break": None, "fill_s": None, "steps": (), "tenths": 0.0,
           "broken_s": snapshot["rules"]["broken_seconds"] * max(100 + inp["break_duration"], 0) / 100}
    amounts = breaker(inp, hit, states or [(1.0, enemy_in(enemy, ()))], rules, snapshot, rarity)
    first = amounts(enemy.armour)
    out["per_hit"], out["per_crit"] = first
    if hit.landing <= 0 or (1 - hit.crit) * first[0] + hit.crit * first[1] <= 0:
        out["reason"] = "no Armour Break"
        return out
    by_armour = getattr(amounts, "by_armour", False)
    left, armour, tenths = float(enemy.armour), [], 0.0
    while left > 0 or not armour:
        if len(armour) >= MAX_HITS:
            out["reason"] = f"more than {MAX_HITS} hits to break the armour"
            return out
        plain, crit = amounts(left) if by_armour else first
        armour.append(left)
        if enemy.armour:
            tenths += math.floor(10 * (1 - left / enemy.armour) + 1e-9)
        left -= (1 - hit.crit) * plain + hit.crit * crit
    n = len(armour)
    fill = n / hit.landing
    out.update(breaks=True, hits_to_break=n, fill_s=fill, steps=_steps(armour), tenths=tenths / n,
               uptime=out["broken_s"] / (out["broken_s"] + fill))
    return out


def _more(x):
    return max(1.0 + x / 100, 0.0)


@dataclass(frozen=True)
class Option:
    """One value of a state dimension: its probability and what it does. exposure: ((type or "elemental", points), ...);
    evasion, accuracy, dealt: factors on the enemy's evasion, accuracy and damage; negated: its elemental resistances count negated."""

    p: float
    words: frozenset = frozenset()
    counts: tuple = ()
    armour_steps: tuple = ()
    armour_zero: bool = False
    type_taken: tuple = ()
    exposure: tuple = ()
    taken_pct: float = 0.0
    reduction: float = 0.0
    evasion: float = 1.0
    accuracy: float = 1.0
    dealt: float = 1.0
    negated: bool = False


def _on_off(p, **on):
    p = min(max(p, 0.0), 1.0)
    return [o for o in (Option(1 - p), Option(p, **on)) if o.p > 0]


def dimensions(inp, hit, enemy, rules, snapshot, rarity, block_rate=0.0):
    """(dimensions, report): {name: [Option]} of the independent debuffs with uptime above 0, and what each one is."""
    r = snapshot["rules"]
    trial = uptime.Stream(hit.landing, "hits that land", hit.landing, 1.0, "trial")
    dims, report = {}, {}

    def up(parts, seconds):
        """Uptime over parts of (chance per landing hit): each a separate roll on the same hits."""
        miss = 1.0
        for p in parts:
            miss *= 1 - min(max(p, 0.0), 1.0)
        return uptime.streams_uptime([(trial, 1 - miss)], seconds) if hit.landing > 0 and seconds > 0 else 0.0

    # Crushed
    crush_s = max([r["crushed_seconds"] if inp["crush_always"] or inp["crush_chance"] else 0]
                  + [v / 1000 for v in inp.values("crush_ms")])
    crushed = up([1.0 if inp["crush_always"] or inp["crush_ms"] else inp["crush_chance"] / 100], crush_s)
    if crushed:
        dims["crushed"] = _on_off(crushed, reduction=-float(r["crushed_reduction"]))
        report["crushed"] = {"uptime": crushed, "duration_s": crush_s, "reduction": -r["crushed_reduction"]}
    # Exposure: one dimension per source; the strongest of one kind counts, kinds add (0x271f680)
    scale = _more(inp["exposure_effect"]) * _more(snapshot["exposure_final"][rarity])
    seconds = r["exposure_seconds"]
    sources = []
    for source, _, v in inp.rows.get("exposure_magnitude", ()):
        sources.append((f"{source} on hit", "elemental", v, 1.0, seconds))
    if inp["exposure_always"]:
        sources.append(("on hit", "elemental", r["exposure_points"], 1.0, seconds))
    for v in inp.values("exposure_ms"):
        sources.append(("on hit (support)", "elemental", r["exposure_points"], 1.0, v / 1000))
    if inp["exposure_chance"]:
        sources.append(("chance on hit", "elemental", r["exposure_points"], inp["exposure_chance"] / 100, seconds))
    for t in ELEMENTS:
        if inp["exposure_chance_" + t]:
            sources.append((f"{t} chance on hit", t, r["exposure_points"], inp["exposure_chance_" + t] / 100, seconds))
    if inp["exposure_crit_lightning"]:
        sources.append(("lightning on crit", "lightning", r["exposure_points"], hit.crit, seconds))
    timed = [(label, kind, points, up([p], s)) for label, kind, points, p, s in sources]
    if inp["exposure_presence"]:
        timed.append(("in Presence (declared)", "elemental", r["exposure_points"], 1.0))

    def expose(label, kind, points, u):
        extra = inp["exposure_extra"] + (inp["exposure_extra_cold"] if kind == "cold" else 0)
        value = math.floor((points + extra) * scale + 0.5 + 1e-9)  # a whole point, as every resistance the client adds up (0x271f680)
        if u > 0 and value > 0:
            dims[f"exposure {len(dims)} {label}"] = _on_off(u, exposure=((kind, value),), words=frozenset(WORDS["exposure"]))
            report[f"exposure {label}"] = {"uptime": u, "kind": kind, "points": value}
    for row in timed:
        expose(*row)
    # Intimidate: on hit, or on the player's blocks
    p = up([inp["intimidate_chance"] / 100], r["intimidate_seconds"])
    if inp["intimidate_block_always"] and block_rate > 0:
        p = 1.0
    for ms in inp.values("intimidate_block_ms"):
        p = 1 - (1 - p) * (1 - uptime.window_uptime(block_rate, ms / 1000))
    if p > 0:
        effect = _more(inp["intimidate_effect"])
        taken, less = r["intimidate_taken"] * effect, min(r["intimidate_dealt"] * effect, 100.0)
        dims["intimidated"] = _on_off(p, taken_pct=taken, dealt=1 - less / 100)
        report["intimidated"] = {"uptime": p, "damage_taken": taken, "damage_dealt_less": less}
    # Blind and Maim lower the enemy's evasion; Blind its accuracy
    p = up([inp["blind_chance"] / 100, hit.crit * min(inp["blind_crit"], 100) / 100], r["blind_seconds"] * _more(inp["blind_duration"]))
    p = 1.0 if inp["blind_presence"] else p
    if p > 0:
        less = min(r["blind_less"] * _more(inp["blind_effect"]), 100.0)
        dims["blind"] = _on_off(p, evasion=1 - less / 100, accuracy=1 - less / 100, words=frozenset(WORDS["blind"]))
        report["blind"] = {"uptime": p, "accuracy_and_evasion_less": less}
    p = up([1.0 if inp["maim_always"] else inp["maim_chance"] / 100, hit.crit if inp["maim_crit"] else 0.0], r["maim_seconds"])
    if p > 0:
        dims["maim"] = _on_off(p, evasion=1 - r["maim_evasion"] / 100, words=frozenset(WORDS["maim"]))
        report["maim"] = {"uptime": p, "evasion_reduced": r["maim_evasion"], "movement_speed_less": r["maim_slow"]}
    p = up([inp["hinder_chance"] / 100], r["hinder_seconds"] * _more(inp["hinder_duration"]))
    if p > 0:
        dims["hinder"] = _on_off(p, words=frozenset(WORDS["hinder"]))
        report["hinder"] = {"uptime": p, "movement_speed_less": r["hinder_slow"]}
    if inp["negate_chance"]:
        p = min(inp["negate_chance"], 100) / 100
        dims["negated"] = _on_off(p, negated=True)
        report["negated_resistances"] = {"chance": p}
    # Armour Break: last, its percent of the damage dealt meets the enemy the other debuffs leave
    pen, as_ = fixed(inp)
    others = {k: v for k, v in dims.items() if k in ("crushed", "intimidated", "negated") or k.startswith("exposure ")}

    def cycle(more=()):
        return break_cycle(inp, hit, enemy, rules, snapshot, rarity, [(p, enemy_in(enemy, (*combo, *more), pen, as_)) for p, combo in joint(others)])
    cyc = cycle()
    demolished = [Option(1.0, type_taken=(("physical", Fraction(DEMOLISHED_CAP)),))] if inp["demolish"] and cyc["breaks"] else []
    if demolished:
        cyc = cycle(demolished)
    if cyc["breaks"]:
        effect = _more(inp["break_effect"])
        types = {"physical"}
        for role, t in (("fire", ("fire",)), ("cold", ("cold",)), ("lightning", ("lightning",)), ("cold_lightning", ("cold", "lightning")),
                        ("all", (*ELEMENTS, "physical", "chaos"))):
            if inp["break_types_" + role]:
                types |= set(t)
        base, extra = r["broken_physical_taken"] * effect, r["sundered_physical_taken"] * effect
        chance = 1.0 if inp["sunder_always"] else min(inp["sunder_chance"], 100) / 100
        lam = hit.landing * chance * cyc["broken_s"]
        sundered = 1 + math.expm1(-lam) / lam if lam > 0 else 0.0  # share of the broken time after the first Sunder
        broken, share = cyc["uptime"], cyc["tenths"] / 10
        taken = tuple(sorted((t, num(base)) for t in types))
        more = tuple(sorted((t, num(base + extra)) for t in types))
        on = dict(words=frozenset(WORDS["broken"]), armour_zero=True, counts=((BROKEN_TENTHS, 10),))
        options = [Option((1 - broken) * (1 - share), armour_steps=cyc["steps"]),
                   Option((1 - broken) * share, armour_steps=cyc["steps"], counts=((BROKEN_TENTHS, 10),)),
                   Option(broken * (1 - sundered), type_taken=taken, **on), Option(broken * sundered, type_taken=more, **on)]
        dims["armour"] = [o for o in options if o.p > 0]
        report["armour_break"] = {k: cyc[k] for k in ("per_hit", "per_crit", "hits_to_break", "fill_s", "broken_s", "uptime")}
        report["armour_break"].update(taken={t: float(v) for t, v in taken}, sundered_share=sundered)
        if demolished:
            dims["demolished"] = demolished
            report["demolished"] = {"uptime": 1.0, "physical_taken": DEMOLISHED_CAP,
                                    "breaks_to_reach_it": math.ceil(DEMOLISHED_CAP / inp["demolish"])}
        if inp["exposure_on_break"]:
            expose("on full Armour Break", "elemental", r["exposure_points"], min(1.0, seconds / (cyc["fill_s"] + cyc["broken_s"])))
    else:
        report["armour_break"] = {k: cyc.get(k) for k in ("per_hit", "per_crit", "uptime", "reason")}
    return dims, report


def fixed(inp):
    """(penetration, resist_as) the supports' and the hit's own resistance rules give in every state. A treated resistance (the sum of the
    stat) goes before an ignored one (0x2806430)."""
    pen = tuple((t, inp["pen_" + t]) for t in ELEMENTS if inp["pen_" + t])
    as_ = {t: Fraction(inp["treat_" + t]) for t in ELEMENTS if inp["treat_" + t] or inp["ignore_" + t]}
    return pen, as_


def joint(dims):
    """[(probability, [Option])] of every joint state of the independent dimensions."""
    count = 1
    for options in dims.values():
        count *= len(options)
    if count > MAX_STATES:
        raise ValueError(f"{count} joint debuff states, at most {MAX_STATES}")
    out = []
    for combo in itertools.product(*dims.values()):
        p = 1.0
        for o in combo:
            p *= o.p
        out.append((p, combo))
    return out


def enemy_in(enemy, combo, pen=(), resist_as=None):
    """The `DebuffedEnemy` of one joint state."""
    armour, steps, evasion, reduction, taken = enemy.armour, (), 1.0, 0.0, 0.0
    types, exposure, negated = {}, {}, False
    for o in combo:
        if o.armour_zero:
            armour = 0
        steps = o.armour_steps or steps
        evasion *= o.evasion
        reduction += o.reduction
        taken += o.taken_pct
        negated = negated or o.negated
        for t, v in o.type_taken:
            types[t] = types.get(t, 0) + v
        for t, v in o.exposure:
            exposure[t] = max(exposure.get(t, 0), v)
    general = exposure.pop("elemental", 0)
    exposed = {t: exposure.get(t, 0) + general for t in ELEMENTS if exposure.get(t, 0) + general}
    as_ = dict(resist_as or {})
    return DebuffedEnemy(armour, enemy.resistances, math.floor(enemy.evasion * evasion + 1e-9), penetration=tuple(sorted(pen)),
                         exposure=tuple(sorted(exposed.items())), taken_pct=num(taken), armour_steps=steps, reduction=num(reduction),
                         type_taken=tuple(sorted(types.items())), resist_as=tuple(sorted(as_.items())), unpenetrated=tuple(sorted(as_)),
                         negated=ELEMENTS if negated else ())


# Which report entry has to be there for a role to have changed anything.
_FEEDS = (("break_types", "armour_break"), ("break", "armour_break"), ("sunder", "armour_break"), ("demolish", "demolished"),
          ("exposure", "exposure"), ("intimidate", "intimidated"), ("blind", "blind"), ("maim", "maim"), ("hinder", "hinder"),
          ("crush", "crushed"), ("negate", "negated_resistances"))


def used(inp, report):
    """(consumed, skipped): a stat whose debuff the build never applies changed nothing, so it is not counted read."""
    keep, drop = [], list(inp.skipped)
    broke = bool(report["armour_break"].get("uptime"))
    for role, rows in inp.rows.items():
        part = next((name for prefix, name in _FEEDS if role.startswith(prefix)), None)
        on = part is None or (broke if part == "armour_break" else any(k.startswith(part) for k in report))
        if role == "hinder_duration" or role == "hinder_chance":
            on = False
        for row in rows:
            if on:
                keep.append(row)
            else:
                drop.append((*row, "slows movement only: no score reads it" if part == "hinder" else f"the build never applies: {part}"))
    return keep, drop


READER = "enemy debuff model (opt-in, score_debuffs)"
ROUND3 = "combat/round3.py (penetration of the hit, opt-in round3)"
TAKEN = "combat/defence_taken.py (damage taken, opt-in defence_stats)"
# The stats with which a hit's own rows change the resistance it meets. A scorer with the conversion model (#376) reads them there.
HIT_RULES = tuple(s for s, (role, _) in VOCAB.items() if role.startswith(("treat_", "ignore_", "negate_")))
# Penetration rows of nodes and items: `round3.take` applies them to the hit.
PENETRATION = ("base_reduce_enemy_fire_resistance_%", "base_reduce_enemy_cold_resistance_%", "base_reduce_enemy_lightning_resistance_%",
               "reduce_enemy_elemental_resistance_%", "reduce_enemy_chaos_resistance_with_weapons_%")
# Damage taken rows of this family the defence model applies to the survival (#316).
DAMAGE_TAKEN = ("physical_damage_taken_+%", "physical_damage_taken_%_as_fire", "physical_damage_taken_%_as_cold",
                "physical_damage_taken_%_as_lightning", "physical_damage_taken_%_as_chaos")
PARTIAL = {
    "spells_chance_to_hinder_on_hit_%": "Hinder slows movement, which no score reads; its uptime weights 'against Hindered Enemies' rows only",
    "hinder_duration_+%": "Hinder slows movement, which no score reads; its uptime weights 'against Hindered Enemies' rows only",
    "reduce_enemy_chaos_resistance_with_weapons_%": "scoped to one skill kind: attacks with weapons",
    "physical_damage_taken_+%_while_moving": "read by the defence model only when the build declares 'while moving'",
    "physical_damage_taken_+%_per_rage": "read by the defence model only with a declared Rage count",
}
PARTIAL.update({s: "needs the player's block chance: the opt-in defence stats or a block scenario (`score_block`)" for s, (role, _) in VOCAB.items()
                if role.startswith("intimidate_block")})
PARTIAL.update({s: "damage taken needs two opt-ins (round3 and defence_stats), and from_client cannot build a scorer with both (#378 notes)" for s in DAMAGE_TAKEN})
PARTIAL.update({s: {"attack": "scoped to one skill kind: attacks", "spell": "scoped to one skill kind: spells",
                    "local": "scoped to one skill kind: attacks with this weapon"}[scope]
                for s, (_, scope) in VOCAB.items() if scope in ("attack", "spell", "local") and s not in PARTIAL})
# Supports whose skills the scorer cannot score.
SUPPORT_PARTIAL = {"SupportExposingCryPlayer": "supports Warcries only, and no Warcry is scored as a hit",
                   "SupportStyrnsFerocity": "supports shield attacks only, and the hit model scores no shield skill"}
# The skills holding these stats that the hit model scores with some weapon (scripts/check_debuffs_score.py). It refuses the others.
SCORED_SKILLS = ("ArmourBreakerPlayer", "RedirectionPlayer")
SKILL_REFUSED = "the hit model refuses this skill with every weapon tried (docs/evidence/enemy-debuffs/real-score.json)"
# Vocabulary only a scenario input turns on.
DECLARED = tuple(CONDITION)
# Support effects are scored from the vocabulary when every one of their stats is in it (`catalog.debuffs` snapshot `supports`).


def claims():
    """{stat id: reader} of the mod and passive stats `score_debuffs` consumes as a number (the coverage map imports it)."""
    out = {s: READER for s, (_, scope) in VOCAB.items() if s not in PARTIAL and s not in DECLARED and scope != "support"}
    out.update({s: READER for s in STATE_STATS})
    return dict(sorted(out.items()))


def round3_claims():
    """{stat id: reader} of the penetration stats of nodes and items. Not read here: round 3 (`score` with round3=True) applies them, this
    model only names them for the coverage map."""
    return {s: ROUND3 for s in sorted(PENETRATION) if s not in PARTIAL}


def declared_claims():
    """{stat id: reader} of the stats that count only with a scenario input."""
    return {s: READER for s in sorted(DECLARED)}


def partial_claims():
    """{stat id: (reader, reason)} of the stats read but consumed only in a case."""
    def reader(s):
        return TAKEN if s.startswith("physical_damage_taken") else ROUND3 if s in PENETRATION else READER
    return {s: (reader(s), why) for s, why in sorted(PARTIAL.items())}


def held(snapshot):
    """What the coverage map keeps of the snapshot: {"skills": {effect id: its stats}, "supports": {support effect id: its stats}}."""
    skills = {}
    for r in snapshot["skills"]:
        skills.setdefault(r["effect_id"], set()).update(r["stats"])
    return {"skills": {e: sorted(v) for e, v in sorted(skills.items())},
            "supports": {e: sorted(row["stats"]) for e, row in snapshot["supports"].items()}}


def _status(stat):
    return ("partial", READER, PARTIAL[stat]) if stat in PARTIAL else ("modeled", READER, "")


def skill_claims(kept):
    """{(effect id, stat id): (status, reader, reason)} of the vocabulary stats of skills. A stat that needs a scenario input is not claimed."""
    return {(e, s): _status(s) if e in SCORED_SKILLS else ("partial", READER, SKILL_REFUSED)
            for e, stats in (kept or {}).get("skills", {}).items() for s in stats if s in VOCAB and s not in DECLARED}


def support_claims(kept):
    """{(support effect id, stat id): (status, reader, reason)} of the supports `score_debuffs` reads."""
    return {(e, s): ("partial", READER, SUPPORT_PARTIAL[e]) if e in SUPPORT_PARTIAL else _status(s)
            for e, stats in (kept or {}).get("supports", {}).items() for s in stats}
