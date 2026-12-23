"""Damage over time taken by the player (#392). Opt-in: nothing calls it unless `ClientScorer.score_dot_taken` is asked.

The caller declares what others put on the character (`Source`: kind, type, amount per second before the character's defences). What the
build does to itself (degeneration, self damage) is read from its stats. The module answers what is taken per second after conversion,
resistance, reduction and increased or more damage taken, how it is split over Energy Shield, Mana and Life, and how the pools move
with a given recovery. Rules, constants and the functions of the client they come from: docs/specs/damage-over-time-taken.md.

Amounts are whole numbers per minute, as the client keeps them. Three routes stay apart:
* damage: converted, mitigated and split over the pools;
* Bleeding and Poison: the same, but around Energy Shield unless a worn body armour says otherwise;
* loss of Life, Mana or Energy Shield: no mitigation and no split.
"""
from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass, field, fields, replace
from fractions import Fraction

SCHEMA = "dot_taken/1"
TYPES = ("physical", "fire", "cold", "lightning", "chaos")
KINDS = {"bleeding": "physical", "poison": "chaos", "ignite": "fire", "burning_ground": "fire", "caustic_ground": "chaos",
         "skill": None, "other": None}
AILMENTS = ("bleeding", "poison", "ignite")
GROUNDS = ("burning_ground", "caustic_ground")
INT32 = 2 ** 31 - 1
MIN_RESISTANCE = -200
EXTRA_HARD = 2  # Energy Shield lost per point of chaos damage
RESPITE_S, RESPITE_PERCENT, HEARTSTOPPER_PERCENT = 1, -50, 50  # Heartstopper: the client's keyword text
MAX_CHANGES, MAX_ROUNDS = 50_000, 2_000  # how far a pattern of renewed sources is followed
LOW_LIFE = ("while on Low Life", "on Low Life")
LOW_MANA = ("while on Low Mana", "on Low Mana")

# stat id -> (role, argument, condition). A condition is the client's wording (declared in Build.conditions or Scenario.conditions), or
# "per X" (a declared count), or a fact of the build: see `Facts.holds`. A stat with two effects has two entries.
VOCAB = {
    # taken over time, on top of the "damage taken" sums of combat.defence_taken
    "base_physical_damage_over_time_taken_+%": (("inc", "physical", None),),
    "chronomancer_damage_taken_+%_final": (("more", None, None),),
    "keystone_heartstopper": (("heartstopper", None, None),),
    # damage taken as another type: the stats that name Hits and damage over time (a "from Hits" stat does not act here)
    "all_damage_taken_%_as_fire_damage": (("as_fire", None, None),),
    "physical_hit_and_dot_damage_%_taken_as_fire": (("as", ("physical", "fire"), None),),
    "physical_hit_and_dot_damage_%_taken_as_cold": (("as", ("physical", "cold"), None),),
    "physical_hit_and_dot_damage_%_taken_as_lightning": (("as", ("physical", "lightning"), None),),
    "physical_hit_and_dot_damage_%_taken_as_chaos": (("as", ("physical", "chaos"), None),),
    "fire_hit_and_dot_damage_%_taken_as_cold": (("as", ("fire", "cold"), None),),
    "cold_hit_and_dot_damage_%_taken_as_fire": (("as", ("cold", "fire"), None),),
    "lightning_hit_and_dot_damage_%_taken_as_fire": (("as", ("lightning", "fire"), None),),
    "lightning_hit_and_dot_damage_%_taken_as_cold": (("as", ("lightning", "cold"), None),),
    "bleeding_damage_on_self_taken_as_fire_instead": (("bleed_as_fire", None, None),),
    "additional_elemental_damage_reduction_as_half_of_chaos_resistance": (("half_chaos", None, None),),
    # Energy Shield
    "base_all_damage_bypass_energy_shield_%": (("bypass", None, None),),
    "base_chaos_damage_bypass_energy_shield_%": (("bypass", "chaos", None),),
    "unique_body_armour_shavronnes_wrappings_damage_cannot_bypass_energy_shield": (("no_bypass", None, None),),
    "unique_body_armour_unfaltering_faith_damage_over_time_does_not_bypass_energy_shield": (("no_bypass", None, None),),
    "unique_body_armour_black_doubt_drain_%_mana_to_recover_life_until_full_and_dot_bypasses_es": (("all_bypass", None, None),),
    "base_chaos_damage_does_not_damage_energy_shield_extra_hard": (("not_extra_hard", None, None),),
    "chaos_damage_does_not_damage_energy_shield_extra_hard_while_not_low_life": (("not_extra_hard", None, "not low life"),),
    # Mana before Life
    "base_damage_removed_from_mana_before_life_%": (("mana_first", None, None),),
    "elemental_damage_removed_from_mana_before_life_%": (("mana_first", "elemental", None),),
    "base_damage_removed_from_mana_before_life_%_when_not_on_low_mana": (("mana_first", None, "not low mana"),),
    "damage_removed_from_mana_before_life_%_if_used_mana_flask_in_past_8_seconds":
        (("mana_first", None, "if you've used a Mana Flask in the past 8 seconds"),),
    # immunity (never inflicted) and unaffected (inflicted without effect): the source deals nothing either way
    "keystone_chaos_inoculation": (("immune_type", "chaos", None), ("immune", "bleeding", None)),
    "immune_to_bleeding": (("immune", "bleeding", None),),
    "immune_to_bleeding_if_helmet_grants_higher_armour_than_evasion":
        (("immune", "bleeding", "if Equipped Helmet has higher Armour than Evasion Rating"),),
    "immune_to_bleeding_while_archon": (("immune", "bleeding", "while affected by an Archon Buff"),),
    "immune_to_bleeding_while_shapeshifted": (("immune", "bleeding", "while Shapeshifted"),),
    "base_unaffected_by_bleeding": (("immune", "bleeding", None),),
    "immune_to_poison": (("immune", "poison", None),),
    "immune_to_poison_if_helmet_grants_higher_evasion_than_armour":
        (("immune", "poison", "if Equipped Helmet has higher Evasion Rating than Armour"),),
    "cannot_be_poisoned": (("immune", "poison", None),),
    "base_cannot_be_ignited": (("immune", "ignite", None),),
    "cannot_be_ignited_with_strength_higher_than_dex": (("immune", "ignite", "strength above dexterity"),),
    "immune_to_ignite_if_majority_red_supports_socketed": (("immune", "ignite", "if most socketed Support Gems are Red"),),
    "unaffected_by_ignite": (("immune", "ignite", None),),
    "unaffected_by_ignite_and_shock_while_max_life_mana_within_500": (("immune", "ignite", "life and mana within 500"),),
    "body_armour_grants_unaffected_by_damaging_ailments": tuple(("immune", k, "body armour worn") for k in AILMENTS),
    "immune_to_burning_shocks_and_chilled_ground": (("immune", "burning_ground", None),),
    # duration, expiry, magnitude and avoidance of ailments on you
    "base_all_ailment_duration_on_self_+%": tuple(("duration", k, None) for k in AILMENTS),
    "self_bleed_duration_+%": (("duration", "bleeding", None),),
    "self_poison_duration_+%": (("duration", "poison", None),),
    "base_self_ignite_duration_-%": (("duration_less", "ignite", None),),
    "self_elemental_status_duration_-%": (("duration_less", "ignite", None),),
    "self_elemental_status_duration_-%_per_10_devotion": (("duration_less", "ignite", "per 10 Devotion"),),
    "ignite_duration_on_self_+%_while_totem_active": (("duration", "ignite", "while you have a Totem"),),
    "debuff_time_passed_+%": (("expiry", None, None),),
    "ignite_effect_on_self_+%": (("magnitude", "ignite", None),),
    "base_avoid_ignite_%": (("avoid", "ignite", None),),
    "avoid_ignite_%_when_on_low_life": (("avoid", "ignite", "low life"),),
    # what the build does to itself: damage (mitigated) and loss (not damage)
    "self_chaos_damage_taken_per_minute_per_endurance_charge": (("self_damage", "chaos", "per Endurance Charge"),),
    "base_chaos_damage_taken_per_minute_per_entropic_wasting_stack_while_not_on_low_life":
        (("self_damage", "chaos", "per Entropic Wasting while not low life"),),
    "life_degeneration_%_per_minute_not_in_grace": (("loss_percent", "life", None),),
    "life_loss_%_per_minute_while_sprinting": (("loss_percent", "life", "while Sprinting"),),
    "life_loss_%_per_minute_while_you_have_soul_eater": (("loss_percent", "life", "while you have a Soul"),),
    "energy_shield_lost_per_minute_%": (("loss_percent", "energy_shield", None),),
    "mana_degeneration_per_minute_%": (("loss_percent", "mana", None),),
    "mana_degeneration_%_per_minute_not_in_grace": (("loss_percent", "mana", None),),
    # skill stats (catalog.skill_buffs rows of the skills the build keeps up)
    "skill_base_life_loss_%_per_minute_per_rage_while_not_losing_rage_to_apply": (("loss_percent", "life", "per Rage"),),
    "demon_form_life_loss_per_minute_per_stack": (("loss_flat", "life", "per Demonflame"),),
    "skill_mana_degeneration_per_minute": (("loss_flat", "mana", None),),
}
SKILL_STATS = ("skill_base_life_loss_%_per_minute_per_rage_while_not_losing_rage_to_apply", "demon_form_life_loss_per_minute_per_stack",
               "skill_mana_degeneration_per_minute")
_CONDITIONS = {c for entries in VOCAB.values() for _, _, c in entries if c}
COUNTS = frozenset(c.partition(" while ")[0] for c in _CONDITIONS if c.startswith("per "))
# The wordings a caller can declare: the rest of the conditions are facts of the build.
DECLARED = frozenset({c for c in _CONDITIONS if c[:3] in ("if ", "whi")} | {*LOW_LIFE, *LOW_MANA})


def rhaz(x):
    """Round half away from zero to a whole number, at most the largest 32 bit integer: the client's rounding."""
    x = Fraction(x)
    n = int(abs(x) + Fraction(1, 2))
    return min(n, INT32) if x >= 0 else -n


def _pct(value, less=False):
    """A factor of the client: (100 +- value) / 100, never below 0."""
    return max(Fraction(100 - value if less else 100 + value) / 100, Fraction(0))


def _number(x, what, low=0, positive=False):
    if isinstance(x, bool) or not isinstance(x, (int, float, Fraction)) or x != x or x in (float("inf"), float("-inf")):
        raise ValueError(f"{what} must be a number")
    if x < low or (positive and x == 0):
        raise ValueError(f"{what} must be {'above' if positive else 'at least'} {low}")


@dataclass(frozen=True)
class Source:
    """One declared damage over time. kind: a key of KINDS; type: needed for "skill" and "other", fixed for the rest. per_second: the
    amount before the character's defences. nonlethal: the client's self damage that cannot kill. duration_s: how long one application
    lasts before the character's own modifiers (None: it does not end). every_s: seconds between applications (needs duration_s), the first
    at the start of the window; a new one renews the source and does not add to it. Without it there is one application, at the start."""

    kind: str
    per_second: float
    type: str | None = None
    nonlethal: bool = False
    duration_s: float | None = None
    every_s: float | None = None

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"unknown damage over time kind {self.kind!r}")
        fixed = KINDS[self.kind]
        if fixed is not None and self.type not in (None, fixed):
            raise ValueError(f"{self.kind} is {fixed} damage")
        if (self.type or fixed) not in TYPES:
            raise ValueError(f"{self.kind} needs a damage type")
        _number(self.per_second, "per_second")
        for name in ("duration_s", "every_s"):
            if getattr(self, name) is not None:
                _number(getattr(self, name), name, positive=True)
        if self.every_s is not None and self.duration_s is None:
            raise ValueError("every_s needs duration_s")
        if self.kind in GROUNDS and self.duration_s is not None:
            raise ValueError("ground lasts while you stand in it: declare no duration")
        if self.nonlethal and self.kind in AILMENTS:
            raise ValueError("an ailment is not nonlethal damage")

    @property
    def damage_type(self):
        return KINDS[self.kind] or self.type


@dataclass(frozen=True)
class Scenario:
    """sources: the declared `Source`s. conditions: client wordings that hold ("while Sprinting"), beside those of the build. counts:
    {"per Endurance Charge": 3, "per Rage": 20, ...}, beside those of the build. stats: extra (source, stat id, value) client rows. skills:
    (effect id, level) of buff skills the build keeps up beside `Build.buffs` (needs the skill buffs snapshot). window_s: default the
    enemy profile's window."""

    sources: tuple = ()
    conditions: frozenset = frozenset()
    counts: tuple = ()
    stats: tuple = ()
    skills: tuple = ()
    window_s: float | None = None

    def __post_init__(self):
        for name, kind in (("sources", tuple), ("conditions", frozenset), ("stats", tuple), ("skills", tuple)):
            object.__setattr__(self, name, kind(getattr(self, name)))
        object.__setattr__(self, "counts", tuple(sorted(dict(self.counts).items())))
        if not all(isinstance(s, Source) for s in self.sources):
            raise TypeError("sources must be combat.dot_taken.Source values")
        for name, n in self.counts:
            _number(n, name)
        for what, unknown in (("condition", self.conditions - DECLARED), ("count", {n for n, _ in self.counts} - COUNTS),
                              ("stat", {r[1] for r in self.stats} - set(VOCAB))):
            if unknown:
                raise ValueError(f"{what} not read by this model: {sorted(unknown)}")
        if len({e for e, _ in self.skills}) < len(set(self.skills)):
            raise ValueError("a buff skill is listed with two levels")
        if self.window_s is not None:
            _number(self.window_s, "window_s", positive=True)


@dataclass(frozen=True)
class Facts:
    """What the conditions of VOCAB are checked against."""

    conditions: frozenset = frozenset()
    counts: dict = field(default_factory=dict)
    life: int = 0
    mana: int = 0
    energy_shield: int = 0
    strength: int = 0
    dexterity: int = 0
    body_armour: bool = False

    def holds(self, condition):
        """(factor, reason): the factor a row counts with, 0 with the reason when its condition does not hold."""
        low_life = any(w in self.conditions for w in LOW_LIFE)
        if condition is None:
            return 1, ""
        if condition.startswith("per "):
            name, _, rest = condition.partition(" while ")
            if rest and low_life:
                return 0, "on Low Life"
            n = self.counts.get(name, 0)
            return n, "" if n else f"no count given: {name}"
        known = {"low life": low_life, "not low life": not low_life, "not low mana": not any(w in self.conditions for w in LOW_MANA),
                 "strength above dexterity": self.strength > self.dexterity, "body armour worn": self.body_armour,
                 "life and mana within 500": abs(self.life - self.mana) <= 500}
        ok = known[condition] if condition in known else condition in self.conditions
        return (1, "") if ok else (0, f"condition not met: {condition}")


class Inputs:
    """The sums of the rows read, and which rows changed a number (`used`)."""

    def __init__(self, raw, facts):
        self.rows, self.skipped, self.used = {}, [], set()
        for source, stat, value in raw:
            for role, arg, condition in VOCAB.get(stat, ()):
                factor, why = facts.holds(condition)
                if why:
                    self.skipped.append((source, stat, value, why))
                elif value:
                    self.rows.setdefault((role, arg), []).append((source, stat, value, Fraction(value) * factor))

    def total(self, role, *args, use=True):
        """The sum of a role over `args` (default None). use: the rows count as read by a number."""
        rows = [r for a in (args or (None,)) for r in self.rows.get((role, a), ())]
        if use:
            self.used.update(r[:3] for r in rows)
        return sum((r[3] for r in rows), Fraction(0))

    def left(self):
        """Rows whose condition holds but that no number used."""
        every = {r[:3] for rows in self.rows.values() for r in rows}
        return sorted(((*r, "changed no number here") for r in every - self.used), key=str)


@dataclass(frozen=True)
class Defence:
    """The character's totals, from the scorer: resistances (capped, percent), reduction (additional physical damage reduction), increased
    (summed) and more (product) damage taken per type, and the share of damage Mind Over Matter takes from Mana."""

    resistances: dict = field(default_factory=dict)
    reduction: float = 0
    increased: dict = field(default_factory=dict)
    more: dict = field(default_factory=dict)
    mana_share: float = 0


@dataclass(frozen=True)
class Flow:
    """What reaches the pools, per minute. `life_*` and `mana_*`: aimed at Life, or at Mana before Life; `bypass` goes there directly,
    `normal` and `extra` (chaos, twice the Energy Shield) meet Energy Shield first. The trailing n is the nonlethal part."""

    life_bypass: int = 0
    mana_bypass: int = 0
    life_normal: int = 0
    mana_normal: int = 0
    life_extra: int = 0
    mana_extra: int = 0
    life_bypass_n: int = 0
    mana_bypass_n: int = 0
    life_normal_n: int = 0
    mana_normal_n: int = 0
    life_extra_n: int = 0
    mana_extra_n: int = 0
    life_loss: int = 0
    mana_loss: int = 0
    energy_shield_loss: int = 0


def convert(amounts, inp):
    """{type: per minute} after "damage taken as": a type keeps 100 minus its shares (at most 100 together), a target gains each share."""
    shares = {}
    as_fire = inp.total("as_fire", use=any(v and t != "fire" for t, v in amounts.items()))
    for t in TYPES:
        for other in TYPES:
            share = inp.total("as", (t, other), use=bool(amounts.get(t))) + (as_fire if other == "fire" and t != "fire" else 0)
            if share:
                shares[t, other] = share
    out = {}
    for t in TYPES:
        gone = min(max(sum(v for (a, _), v in shares.items() if a == t), 0), 100)
        value = amounts.get(t, 0) * _pct(gone, less=True)
        value += sum(amounts.get(a, 0) * max(v / 100, Fraction(0)) for (a, b), v in shares.items() if b == t)
        if value:
            out[t] = rhaz(value)
    return out


def reduction_against_dot(damage_type, defence, inp):
    """The client's additional reduction of elemental damage over time: half of the chaos resistance (truncated, at least 0) with its stat."""
    if damage_type in ("physical", "chaos") or not inp.total("half_chaos"):
        return 0
    return max(int(max(defence.resistances.get("chaos", 0), 0)) // 2, 0)


def taken(damage_type, amount, defence, inp, nonlethal=False, final=0):
    """Damage per minute of one type after the character's defences. final: a further more or less taken over time (Heartstopper), percent.
    The client adds the elemental reduction of nonlethal fire and cold instead of subtracting it, and has none for nonlethal lightning."""
    if not amount or inp.total("immune_type", damage_type):
        return 0
    if damage_type == "physical":
        less = max(Fraction(defence.reduction), Fraction(0))
        cut = _pct(less, less=True)
    else:
        cut = _pct(max(defence.resistances.get(damage_type, 0), MIN_RESISTANCE), less=True)
        extra = reduction_against_dot(damage_type, defence, inp)
        if nonlethal:
            cut *= _pct(extra) if damage_type in ("fire", "cold") else 1
        else:
            cut *= _pct(extra, less=True)
    increased = Fraction(defence.increased.get(damage_type, 0)) + inp.total("inc", damage_type)
    chrono = Fraction(1)
    if inp.rows.get(("more", None)):
        chrono = _pct(inp.total("more"))
    whole = rhaz(Fraction(defence.more.get(damage_type, 1)).limit_denominator(10 ** 8) * chrono * 100 - 100)
    permyriad = rhaz(_pct(whole) * _pct(final) * 10000 - 10000)
    return max(rhaz(amount * cut * _pct(increased) * max(Fraction(10000 + permyriad, 10000), Fraction(0))), 0)


def bypass_percent(damage_type, inp):
    """Share of a type that goes around Energy Shield, 0 to 100."""
    if inp.total("all_bypass"):
        return 100
    if inp.total("no_bypass"):
        return 0
    return min(max(inp.total("bypass", None, damage_type), 0), 100)


def mana_percent(damage_type, defence, inp):
    """Share of a type taken from Mana before Life, 0 to 100."""
    names = (None, "elemental") if damage_type in ("fire", "cold", "lightning") else (None,)
    return min(max(Fraction(defence.mana_share) + inp.total("mana_first", *names), 0), 100)


def _split(amount, percent):
    return min(amount, rhaz(amount * Fraction(percent) / 100))


def pools_of(channels, defence, inp, final=0):
    """(Flow of the damage, {channel: {type: taken per minute}}). channels: {"damage" | "around" | "poison" | "nonlethal": {type: per
    minute}} and "self" (damage the build does to itself). "around" is Bleeding, which goes around Energy Shield; so does Poison, unless
    damage cannot bypass it."""
    flow = {f.name: 0 for f in fields(Flow)}
    report = {}
    hard = None
    for channel, amounts in channels.items():
        for t, base in convert(amounts, inp).items():
            total = taken(t, base, defence, inp, channel == "nonlethal", final)
            if not total:
                continue
            report.setdefault(channel, {})[t] = total
            if channel == "poison":
                around = 0 if inp.total("no_bypass") else 100
            else:
                around = 100 if channel == "around" else bypass_percent(t, inp)
            shielded = _split(total, 100 - around)
            aim = "normal"
            if t == "chaos" and shielded:
                hard = not inp.total("not_extra_hard") if hard is None else hard
                aim = "extra" if hard else "normal"
            share = mana_percent(t, defence, inp)
            tail = "_n" if channel == "nonlethal" else ""
            for part, name in ((shielded, aim), (total - shielded, "bypass")):
                to_mana = _split(part, share)
                flow[f"mana_{name}{tail}"] += to_mana
                flow[f"life_{name}{tail}"] += part - to_mana
    return Flow(**flow), report


def losses(inp, facts):
    """{"life", "mana", "energy_shield"} lost per minute without being damage. Life truncates, the other two round half away from zero."""
    out = {}
    for pool in ("life", "mana", "energy_shield"):
        maximum = getattr(facts, pool)
        percent = maximum * inp.total("loss_percent", pool, use=bool(maximum)) / 100
        out[pool] = max((int(percent) if pool == "life" else rhaz(percent)) + rhaz(inp.total("loss_flat", pool)), 0)
    return out


def effective(source, inp):
    """What the character's own modifiers make of a declared source: {"immune", "per_minute" (of an application that lands), "duration_s",
    "every_s", "avoid_percent", "uptime", "average_per_minute"}. duration = declared x (100 + duration on you) / 100 / ((100 + faster expiry)
    / 100). uptime: the chance that a source that is applied once is there while it lasts, the share of time a renewed one is on; the
    average is for the report, the pools follow `share`."""
    out = {"kind": source.kind, "type": source.damage_type, "nonlethal": source.nonlethal, "declared_per_second": float(source.per_second),
           "immune": False, "duration_s": None, "every_s": None, "uptime": Fraction(1), "avoid_percent": Fraction(0)}
    per_minute = Fraction(source.per_second).limit_denominator(10 ** 6) * 60
    if per_minute and inp.total("immune", source.kind):
        return {**out, "immune": True, "uptime": Fraction(0), "per_minute": 0, "average_per_minute": 0}
    if source.kind == "ignite":
        per_minute *= _pct(inp.total("magnitude", "ignite"))
    avoid = min(max(inp.total("avoid", source.kind), 0), 100) / 100
    out["avoid_percent"], uptime = avoid * 100, 1 - avoid
    if source.duration_s is not None:
        time = Fraction(source.duration_s).limit_denominator(10 ** 6)
        time *= _pct(inp.total("duration", source.kind) - inp.total("duration_less", source.kind))
        speed = _pct(inp.total("expiry"))
        out["duration_s"] = time / speed if speed else None  # expiry stopped: it does not end
        if source.every_s is not None:
            out["every_s"] = every = Fraction(source.every_s).limit_denominator(10 ** 6)
            if out["duration_s"] is None:
                uptime = Fraction(int(avoid < 1))  # one that lands stays
            else:
                whole, part = divmod(out["duration_s"] / every, 1)
                uptime = (1 - part) * _landed(avoid, int(whole)) + part * _landed(avoid, int(whole) + 1)
        elif out["duration_s"] == 0:
            uptime = Fraction(0)
    return {**out, "per_minute": rhaz(per_minute), "uptime": uptime, "average_per_minute": rhaz(per_minute * uptime)}


def _landed(avoid, n):
    """The chance that at least one of n applications lands."""
    return Fraction(1) if n > 1000 and avoid < 1 else 1 - avoid ** n


def _constant(row):
    """Whether an `effective` row is the same all the time."""
    return (row["duration_s"] is None or not row["average_per_minute"]
            or (row["every_s"] is not None and row["duration_s"] >= row["every_s"] and not row["avoid_percent"]))


def share(row, t):
    """The chance that the source of an `effective` row is on from t seconds on: 1 or 0 without avoidance."""
    if _constant(row):
        return row["uptime"]
    avoid, duration, every = row["avoid_percent"] / 100, row["duration_s"], row["every_s"]
    if every is None:
        return 1 - avoid if t < duration else Fraction(0)
    ended = (t - duration) // every if t >= duration else -1
    return _landed(avoid, int(t // every - ended))


def _changes(row, end):
    """The times before `end` at which `share` can change."""
    if _constant(row):
        return set()
    if row["every_s"] is None:
        return {row["duration_s"]} if row["duration_s"] < end else set()
    n = int(end / row["every_s"]) + 1
    return {t for k in range(n) for t in (k * row["every_s"], k * row["every_s"] + row["duration_s"]) if t < end}


def _channel(row, inp):
    """(channel, type) a source enters the client's sums by. Bleeding that cannot bypass Energy Shield is plain damage."""
    if row["kind"] == "bleeding":
        return "damage" if inp.total("no_bypass") else "around", "fire" if inp.total("bleed_as_fire") else "physical"
    if row["kind"] == "poison":
        return "poison", "chaos"
    return "nonlethal" if row["nonlethal"] else "damage", row["type"]


def _cycle(rows, heart):
    """(settled, period): from `settled` seconds on the damage repeats every `period` seconds. period None: it repeats too late to follow."""
    moving = [r for r in rows if not _constant(r)]
    settled = max([r["duration_s"] for r in moving], default=Fraction(0))
    period = Fraction(1)
    every = [r["every_s"] for r in moving if r["every_s"] is not None]
    if every:
        period = Fraction(math.lcm(*(e.numerator for e in every)), math.gcd(*(e.denominator for e in every)))
    if heart:  # the last start of the damage has to repeat too
        settled = max(settled, Fraction(RESPITE_S)) + period
    if sum(2 * (settled + period) / e for e in every) > MAX_CHANGES:
        return settled, None
    return settled, period


def plan(sources, defence, inp, facts, window_s=None, avoidance=True):
    """{"sources", "self_damage", "losses", "phases", "settled_s", "period_s", "cycle"}. phases: [(until_s or None, Flow, taken by channel and
    type)] up to window_s (default: until the pattern has repeated once), each constant: a renewed source is on for its duration after each
    application. An application that can be avoided counts with the chance that one is on. cycle: the phases of the first settled_s +
    period_s seconds, after which the pattern repeats. avoidance False: nothing is avoided."""
    rows = [effective(s, inp) for s in sources]
    if not avoidance:
        bare = Inputs((), facts)
        bare.rows = {k: v for k, v in inp.rows.items() if k[0] != "avoid"}
        rows = [effective(s, bare) for s in sources]
    own = rhaz(inp.total("self_damage", "chaos"))
    lost = losses(inp, facts)
    known = {}

    def flow(on, final):
        if (on, final) not in known:
            channels = {}
            for r, chance in zip(rows, on):
                amount = rhaz(r["per_minute"] * chance)
                if amount:
                    channel, t = _channel(r, inp)
                    amounts = channels.setdefault(channel, {})
                    amounts[t] = amounts.get(t, 0) + amount
            if own:
                channels["self"] = {"chaos": own}
            flow, report = pools_of(channels, defence, inp, final)
            known[on, final] = (replace(flow, life_loss=lost["life"], mana_loss=lost["mana"], energy_shield_loss=lost["energy_shield"]), report)
        return known[on, final]
    heart = bool((own or any(r["average_per_minute"] for r in rows)) and inp.total("heartstopper"))
    settled, period = _cycle(rows, heart)

    def phases(end):
        if sum(2 * end / r["every_s"] for r in rows if r["every_s"] and not _constant(r)) > MAX_CHANGES:
            raise ValueError("a source is renewed too often to follow")
        times = sorted(set().union({Fraction(0)}, *(_changes(r, end) for r in rows)))
        out, started = [], None
        for t, until in zip(times, [*times[1:], None]):
            on = tuple(share(r, t) for r in rows)
            parts = [(until, 0)]
            if heart:
                started = (t if started is None else started) if flow(on, 0)[1] else None
                if started is not None:
                    calm = started + RESPITE_S
                    parts = [(until, HEARTSTOPPER_PERCENT)]
                    if t < calm:
                        parts = [(calm, RESPITE_PERCENT), *parts] if until is None or calm < until else [(until, RESPITE_PERCENT)]
            for stop, final in parts:
                now = (None if stop is None else float(stop), *flow(on, final))
                if out and out[-1][1:] == now[1:]:
                    out.pop()
                out.append(now)
        return out
    cycle = None if period is None else phases(settled + period)
    window = settled + (period or 1) if window_s is None else Fraction(window_s).limit_denominator(10 ** 6)
    return {"sources": rows, "self_damage": {"chaos": own}, "losses": lost, "phases": phases(window), "settled_s": float(settled),
            "period_s": None if period is None else float(period), "cycle": cycle}


@dataclass(frozen=True)
class Recovery:
    """Per second. recharge starts `delay_s` after the last time Energy Shield was damaged."""

    life: float = 0.0
    mana: float = 0.0
    energy_shield: float = 0.0
    recharge: float = 0.0
    delay_s: float = 0.0


@dataclass
class Pools:
    """The state of the three pools and their maxima. last: when the recharge delay last started."""

    max_life: float
    max_mana: float = 0.0
    max_energy_shield: float = 0.0
    life: float | None = None
    mana: float | None = None
    energy_shield: float | None = None
    last: float = 0.0
    low: list | None = None  # the lowest and highest Life, Mana and Energy Shield `advance` met
    high: list | None = None

    def __post_init__(self):
        for name in ("life", "mana", "energy_shield"):
            if getattr(self, name) is None:
                setattr(self, name, float(getattr(self, "max_" + name)))
        self.low, self.high = [self.life, self.mana, self.energy_shield], [self.life, self.mana, self.energy_shield]


def aimed(flow):
    """Damage per minute aimed at Energy Shield: (extra hard, normal)."""
    return (flow.life_extra + flow.mana_extra + flow.life_extra_n + flow.mana_extra_n,
            flow.life_normal + flow.mana_normal + flow.life_normal_n + flow.mana_normal_n)


def rates(flow, rec, *, energy_shield, mana, life, recharging):
    """(Life, Mana, Energy Shield) change per second. The flags say whether a pool holds anything; life "low" is a Life of 1 or less, where
    nonlethal damage stops. Chaos goes to Energy Shield first; what Energy Shield or Mana cannot hold goes on, Mana's part to Life."""
    extra, normal = aimed(flow)
    gain = rec.energy_shield + (rec.recharge if recharging else 0.0)
    drain = (EXTRA_HARD * extra + normal) / 60
    lost = flow.energy_shield_loss / 60
    through_x = through_n = 0.0
    if energy_shield:
        d_shield = gain - drain - lost
    else:
        free = max(gain - lost, 0.0)
        if free >= drain:
            d_shield = free - drain
        else:
            d_shield = 0.0
            held = min(extra / 60, free / EXTRA_HARD)
            free -= EXTRA_HARD * held
            through_x = 1 - held * 60 / extra if extra else 0.0
            through_n = 1 - min(normal / 60, free) * 60 / normal if normal else 0.0

    def onward(pool, tail):
        return (getattr(flow, f"{pool}_bypass{tail}") + through_x * getattr(flow, f"{pool}_extra{tail}")
                + through_n * getattr(flow, f"{pool}_normal{tail}")) / 60
    to_mana, to_mana_n = onward("mana", ""), onward("mana", "_n")
    wanted = to_mana + to_mana_n
    spill = 0.0
    if mana:
        d_mana = rec.mana - flow.mana_loss / 60 - wanted
    else:
        free = max(rec.mana - flow.mana_loss / 60, 0.0)
        d_mana = max(free - wanted, 0.0)
        spill = max(wanted - free, 0.0) / wanted if wanted else 0.0
    lethal = onward("life", "") + spill * to_mana + flow.life_loss / 60
    nonlethal = onward("life", "_n") + spill * to_mana_n
    d_life = rec.life - lethal - nonlethal
    if life == "low" and nonlethal and d_life < 0:
        d_life = min(rec.life - lethal, 0.0)
    return d_life, d_mana, d_shield


def _usable(rec, pools):
    """The recovery without that of a pool the character does not have."""
    if not pools.max_mana:
        rec = replace(rec, mana=0.0)
    return rec if pools.max_energy_shield else replace(rec, energy_shield=0.0, recharge=0.0)


def advance(pools, phases, rec, start, end):
    """Move `pools` from `start` to `end` seconds under the phases of `plan` and the recovery. Returns the time of death, or None."""
    rec = _usable(rec, pools)
    t = float(start)
    for _ in range(20 * MAX_CHANGES):
        if t >= end:
            return None
        until, flow, _ = phases[bisect_right(phases, t, key=lambda p: math.inf if p[0] is None else p[0])]
        stop = end if until is None else min(end, until)
        blocked = any(aimed(flow)) or flow.energy_shield_loss > 0
        ready = pools.last + rec.delay_s
        recharging = bool(rec.recharge) and not blocked and t >= ready
        d_life, d_mana, d_shield = rates(flow, rec, energy_shield=pools.energy_shield > 0, mana=pools.mana > 0,
                                         life="low" if pools.life <= 1 else "", recharging=recharging)
        moves = []
        for name, d in (("life", d_life), ("mana", d_mana), ("energy_shield", d_shield)):
            now, top = getattr(pools, name), getattr(pools, "max_" + name)
            if d > 0 and now >= top:
                d = 0.0
            floors = (1.0, 0.0) if name == "life" else (0.0,)
            target = top if d > 0 else next((f for f in floors if f < now), 0.0)
            moves.append((name, d, now, target))
        step, hit = stop - t, None
        if rec.recharge and not blocked and t < ready < t + step:
            step = ready - t
        for name, d, now, target in moves:
            if d and abs(target - now) / abs(d) <= step:
                step, hit = abs(target - now) / abs(d), name
        whole = step >= stop - t
        t = stop if whole and hit is None else (ready if hit is None else t + step)
        for name, d, now, target in moves:
            setattr(pools, name, target if d and abs(now + d * step - target) <= 1e-9 * max(target, 1.0) else now + d * step)
        now = (pools.life, pools.mana, pools.energy_shield)
        pools.low, pools.high = list(map(min, pools.low, now)), list(map(max, pools.high, now))
        if blocked:
            pools.last = t
        if pools.life <= 0:
            pools.life = 0.0
            return t
    raise ValueError("the damage over time timeline did not settle")


def _average(plan, rec, **state):
    """(Life, Mana, Energy Shield) per second over one round of the pattern, with the pools in the given state. The recharge counts after its
    delay in the stretches without damage aimed at Energy Shield."""
    begin, length = plan["settled_s"], plan["period_s"]
    parts, start = [], 0.0
    for until, flow, _ in plan["cycle"]:
        stop = begin + length if until is None else min(until, begin + length)
        if stop > max(start, begin):
            parts.append((stop - max(start, begin), flow, any(aimed(flow)) or flow.energy_shield_loss > 0))
        start = stop
    total, quiet = [0.0, 0.0, 0.0], 0.0 if any(p[2] for p in parts) else rec.delay_s
    for lap in (0, 1):  # the first lap only finds how long the stretch at the start of a round has been quiet
        for time, flow, blocked in parts:
            wait = 0.0 if blocked else min(max(rec.delay_s - quiet, 0.0), time)
            for on, seconds in ((False, wait), (not blocked and rec.recharge > 0, time - wait)):
                if lap:
                    total = [a + r * seconds for a, r in zip(total, rates(flow, rec, recharging=on, **state))]
            quiet = 0.0 if blocked else quiet + time
    return dict(zip(("life", "mana", "energy_shield"), (x / length for x in total)))


def _settle(plan, rec, pools):
    """(holds or None, pools): whether Life lasts for good, followed from full pools until death or until a round leaves the pools as it
    found them; and the pools with the lowest values of the last round. Rounds that take the same from each pool are skipped together,
    as long as no pool can reach its end within them. None: neither came."""
    p = Pools(pools.max_life, pools.max_mana, pools.max_energy_shield)
    if plan["cycle"] is None:
        return None, p
    begin, end = plan["settled_s"], plan["settled_s"] + plan["period_s"]
    if advance(p, plan["cycle"], rec, 0.0, begin) is not None:
        return False, p
    names, change = ("life", "mana", "energy_shield"), None
    for _ in range(MAX_ROUNDS):
        before = [getattr(p, n) for n in names]
        waited = min(begin - p.last, rec.delay_s)
        p.low, p.high = list(before), list(before)
        if advance(p, plan["cycle"], rec, begin, end) is not None:
            return False, p
        p.last -= end - begin
        now = [getattr(p, n) for n in names]
        same = abs(min(begin - p.last, rec.delay_s) - waited) < 1e-9
        old, change = change, [b - a for a, b in zip(before, now)]
        if same and all(abs(c) <= 1e-9 * max(getattr(p, "max_" + n), 1.0) for c, n in zip(change, names)):
            return True, p
        if same and old is not None and all(abs(a - b) <= 1e-9 for a, b in zip(old, change)):
            room = [(x - (a - low) - 1) / -c if c < 0 else (getattr(p, "max_" + n) - (high - a) - x) / c
                    for x, a, low, high, c, n in zip(now, before, p.low, p.high, change, names) if abs(c) > 1e-12]
            skip = int(min(room, default=0)) - 2
            if skip > 0:
                for n, x, c in zip(names, now, change):
                    setattr(p, n, x + skip * c)
    return None, p


def balance(plan, rec, pools):
    """Net per second of the pools once the sources that end have ended, over one round of the pattern: with Energy Shield up, and with the
    pools empty that do not hold. sustained: Life lasts for good from full pools, every burst and the sources that end included (nonlethal
    damage never kills); None when the pattern takes too long to repeat."""
    rec = _usable(rec, pools)
    sustained, p = _settle(plan, rec, pools)
    shield, mana = (top > 0 and low > 0 for top, low in ((pools.max_energy_shield, p.low[2]), (pools.max_mana, p.low[1])))
    out = {"with_energy_shield": None, "at_the_end": None, "energy_shield_holds": shield, "mana_holds": mana, "sustained": sustained}
    if plan["cycle"] is None:
        return {**out, "energy_shield_holds": None, "mana_holds": None}
    if pools.max_energy_shield:
        out["with_energy_shield"] = _average(plan, rec, energy_shield=True, mana=pools.max_mana > 0, life="")
    return {**out, "at_the_end": _average(plan, rec, energy_shield=shield, mana=mana, life="")}


READER = "combat/dot_taken.py (opt-in damage over time taken, ClientScorer.score_dot_taken)"
RANK = {"missing": 0, "conditional": 1, "partial": 2, "modeled_declared": 3, "modeled": 4}
_OWN = ("life_degeneration_%_per_minute_not_in_grace", "energy_shield_lost_per_minute_%")
_MANA_LOSS = ("mana_degeneration_per_minute_%", "mana_degeneration_%_per_minute_not_in_grace")
# No mod or node carries it: named for the client's formula only.
_NO_CARRIER = ("additional_elemental_damage_reduction_as_half_of_chaos_resistance",)
# Read through the sums of combat.defence_taken, so only with ClientScorer(defence_stats=True).
SUMMED = ("base_damage_taken_+%", "fire_damage_taken_+%", "lightning_damage_taken_+%", "physical_damage_taken_+%",
          "physical_damage_taken_+%_per_rage", "physical_damage_taken_+%_while_moving", "damage_taken_+%_per_frenzy_charge",
          "damage_taken_+%_if_you_have_taken_a_savage_hit_recently", "damage_taken_+%_while_es_full",
          "damage_taken_+%_if_not_hit_recently_final", "hand_wraps_damage_taken_+%_final_on_low_life",
          "hand_wraps_damage_taken_+%_final_while_cursed", "ascendancy_shaman_reactive_growth_elemental_damage_taken_+%_final")
_ENEMY = "the damage over time on the character is an input: "
# Read for all the stat says, once the enemy's damage over time is given: {stat: that input}. No state of the player is asked for.
_BY_SOURCE = {
    "Bleeding": ("self_bleed_duration_+%", "immune_to_bleeding", "base_unaffected_by_bleeding", "bleeding_damage_on_self_taken_as_fire_instead",
                 "keystone_chaos_inoculation"),
    "Poison": ("self_poison_duration_+%", "immune_to_poison", "cannot_be_poisoned"),
    "Ignite": ("base_self_ignite_duration_-%", "ignite_effect_on_self_+%", "base_avoid_ignite_%", "base_cannot_be_ignited",
               "unaffected_by_ignite", "cannot_be_ignited_with_strength_higher_than_dex"),
    "Bleeding, Poison or Ignite": ("body_armour_grants_unaffected_by_damaging_ailments",),
    "physical damage over time": ("base_physical_damage_over_time_taken_+%",),
    "any damage over time": ("keystone_heartstopper", "unique_body_armour_unfaltering_faith_damage_over_time_does_not_bypass_energy_shield"),
}
_HITS = "read for damage over time; the hits it also names are not"
_OTHERS = "read for Ignite, Bleeding and Poison; the other ailments it names are not"
_PART = {
    "debuff_time_passed_+%": "read for damage over time; the other debuffs on the character are not",
    "base_all_ailment_duration_on_self_+%": _OTHERS,
    "self_elemental_status_duration_-%": "read for Ignite; Chill, Freeze and Shock are not",
    "self_elemental_status_duration_-%_per_10_devotion": "read for Ignite; Chill, Freeze and Shock are not",
    "immune_to_burning_shocks_and_chilled_ground": "read for burning ground; shocked and chilled ground are not",
    "unaffected_by_ignite_and_shock_while_max_life_mana_within_500": "read for Ignite; Shock is not",
    **{s: _HITS for s in VOCAB if VOCAB[s][0][0] in ("as", "as_fire", "bypass", "all_bypass", "not_extra_hard", "more")},
    "unique_body_armour_shavronnes_wrappings_damage_cannot_bypass_energy_shield": _HITS,
    **{s: "Mana lost changes the survival only when damage is taken from Mana before Life" for s in _MANA_LOSS},
}


def claims():
    """{stat id: (status, reader, reason)} for the coverage map, for the nodes and the item and jewel mods the scorer reads. modeled: the
    build alone gives the amount, or the enemy's damage over time is the only input. modeled_declared: it needs a state or count of the
    player. partial: with what is missing. The share of damage taken from Mana before Life is read here and claimed by the model of that
    stat (hits), not by this one."""
    source = {s: name for name, stats in _BY_SOURCE.items() for s in stats}
    out = {}
    for stat, entries in VOCAB.items():
        if stat in SKILL_STATS or stat in _NO_CARRIER or entries[0][0] == "mana_first":
            continue
        if stat in _OWN:
            out[stat] = ("modeled", READER, "")
        elif stat in source:
            out[stat] = ("modeled", READER, _ENEMY + source[stat])
        elif stat in _PART:
            out[stat] = ("partial", READER, _PART[stat])
        else:
            out[stat] = ("modeled_declared", READER, "")
    out.update({s: ("partial", READER, "read for damage over time, and only with defence_stats=True") for s in SUMMED})
    return out


def skill_claims():
    """The same for the stats of buff skills: read for the skills of `Build.buffs`, which need the skill buffs snapshot."""
    return {s: ("partial", READER, "read only for a buff skill the build lists, with the skill buffs snapshot") for s in SKILL_STATS}


def better(found, claim):
    """The higher of a unit's (status, reader, reason) and a claim: a claim never lowers a status, and never touches one it does not rank."""
    return claim if claim and found[0] in RANK and RANK[claim[0]] > RANK[found[0]] else found
