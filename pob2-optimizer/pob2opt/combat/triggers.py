"""Energy trigger skills (meta gems and invocations), opt-in (#329): the rate at which a meta gem triggers its socketed spells.

A meta gem gains Energy from an event (a Critical Hit, a Melee Hit, a Shock, a Freeze, an Ignite) and, on reaching its maximum,
triggers every socketed spell and loses all its Energy (client text of `generic_ongoing_trigger_triggers_at_maximum_energy`). An
Invocation stores Energy up to its own maximum and, when used, triggers its socketed spells as many times as the Energy pays for
(`KeywordPopups` Invocation). Every value comes from the trigger skills snapshot (`catalog.trigger_skills`): the Energy per event of
the gem, its level's Energy modifier, the hidden support's cost per millisecond of cast time, the spells' base cast time and
cooldown, the Invocation's maximum Energy and cooldown, Monster Power by rarity, and the monster Ailment Threshold by level. The
Energy modifiers of the build (passives, items, jewels) are read from its raw stat rows. The caller states the scenario: the enemy's
rarity (power) and level, and the source skill that causes the events.

Model (see docs/specs/trigger-skills.md for the model choices):
  energy per event = base x (1 + increased Energy) x more Energy x source modifier, cut down to a whole centienergy (the client
    unit), where base is min(X / divisor x power x damage / threshold, power) for the Ailment Threshold rules and X / divisor x
    power for the per Power rules;
  meta gem: maximum Energy = sum over socketed spells of base cast time (ms) / milliseconds per Energy;
    events per trigger = ceil(maximum / energy per event), the excess being lost;
  Invocation: Energy is kept; triggers per second = Energy per second / mean Energy paid per trigger, held to the triggers one use
    can pay for over the Invocation's cooldown;
  each spell is held back by its own cooldown.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor

# Energy stat -> (event, melee only, rule). The event decides which rate of the source skill feeds the Energy. rule "threshold":
# the client text says the gain is per Power, modified by the share of the enemy's Ailment Threshold the hit (or the Ignite) deals;
# rule "power": per Power only. Each stat's text must state the unit divisor (100) and match its rule (`plan` checks the text).
EVENTS = {
    "cast_on_crit_gain_X_centienergy_per_monster_power_on_crit": ("crit", False, "threshold"),
    "cast_fire_spell_on_hit_gain_X_centienergy_per_monster_power_on_hit": ("hit", True, "threshold"),
    "cast_lightning_spell_on_hit_gain_X_centienergy_per_monster_power_on_hit": ("hit", True, "threshold"),
    "cast_on_shock_gain_X_centienergy_per_monster_power_on_shock": ("shock", False, "power"),
    "cast_on_freeze_gain_X_centienergy_per_monster_power_on_freeze": ("freeze", False, "power"),
    "cast_on_ignite_gain_X_centienergy_per_monster_power_on_ignite": ("ignite", False, "threshold"),
    "elemental_invocation_gain_X_centienergy_per_monster_power_on_shock": ("shock", False, "power"),
    "elemental_invocation_gain_X_centienergy_per_monster_power_on_freeze": ("freeze", False, "power"),
    "elemental_invocation_gain_X_centienergy_per_monster_power_on_ignite": ("ignite", False, "threshold"),
    "melee_kill_invocation_gain_X_centienergy_per_monster_power_on_melee_kill": ("kill", True, "power"),
    # rule "flat": the gain is per unit of the event (a Block, a Charm charge, 10 ms of cast time), whatever the enemy.
    # rule "steady": the same for an amount that comes in small steps (a metre, a second, a point of Energy Shield): no step is lost.
    "cast_on_block_gain_X_centienergy_on_block": ("block", False, "flat"),
    "cast_on_dodge_roll_gain_X_centienergy_per_unit_travelled_while_dodge_rolling": ("dodge_roll_metres", False, "steady"),
    "cast_on_using_charm_gain_X_centienergy_per_charm_charge_used_on_using_charm": ("charm_charges", False, "flat"),
    # The declared deaths are of Persistent Minions, each counted times its Power (inferred: "modified by" the Power is a product).
    "cast_on_minion_death_gain_1_energy_per_X_minion_relative_defensiveness_%": ("minion_deaths", False, "flat"),
    "cast_while_channelling_gain_X_energy_per_second_while_channelling": ("channelling", False, "steady"),
    "spellslinger_invocation_gain_X_centienergy_per_10ms_base_cast_time": ("cast", False, "flat"),
    "barrier_invocation_gain_1_energy_per_X_energy_shield_damage_taken_when_hit": ("energy_shield_lost", False, "steady"),
}
# How a "flat" or "steady" stat states its number: (words its text must hold, divisor of the text, Energy per unit from the value). Spellslinger's
# text divides by ten and is per 0.1 seconds: the same Energy as its id, value / 100 per 10 ms. Cast while Channelling is in
# whole Energy (id and text). A Barrier Invocation's number is the Energy Shield per Energy.
FLAT = {
    "cast_on_block_gain_X_centienergy_on_block": ("when you [Block", 100, lambda v: Fraction(v, 100)),
    "cast_on_dodge_roll_gain_X_centienergy_per_unit_travelled_while_dodge_rolling": ("per metre travelled", 100, lambda v: Fraction(v, 100)),
    "cast_on_using_charm_gain_X_centienergy_per_charm_charge_used_on_using_charm": ("per Charge used", 100, lambda v: Fraction(v, 100)),
    "cast_on_minion_death_gain_1_energy_per_X_minion_relative_defensiveness_%": ("Gains 50 base [Energy]", 1, lambda v: Fraction(100, v)),
    "cast_while_channelling_gain_X_energy_per_second_while_channelling": ("per second while you are Channelling", 1, lambda v: Fraction(v)),
    "spellslinger_invocation_gain_X_centienergy_per_10ms_base_cast_time": ("per 0.1 seconds of base", 1, lambda v: Fraction(v, 100)),
    "barrier_invocation_gain_1_energy_per_X_energy_shield_damage_taken_when_hit": ("gain 1 [Energy] for each {0}", 1, lambda v: Fraction(1, v)),
}
# Meta gems whose Energy rule is read but whose socketed skills this model cannot score.
REFUSED_GEMS = {"MetaCastCurseOnBlockPlayer": "it takes only Skills that apply a Curse (its hidden support); the model scores Spells that hit"}
# Events no model of the build gives: their rate per second is declared (`TriggerScenario.events`, a `combat.uptime.Scenario`).
DECLARED_EVENTS = ("block", "dodge_roll_metres", "charm_charges", "energy_shield_lost", "minion_deaths")
# Events whose rate the engine derives from the build (the source's timed replay, the elemental and ailment models). A kill needs
# a declared kill rate or one derived from the build's dps and a monster's life (`combat.uptime.Scenario`).
DERIVED_EVENTS = {"crit", "hit", "shock", "freeze", "ignite", "cast", "channelling"}
COST_STAT = "generic_ongoing_trigger_1_maximum_energy_per_Xms_total_cast_time"
MAX_STAT = "generic_ongoing_trigger_maximum_energy"  # an Invocation's own maximum Energy
GEN_STAT = "energy_generated_+%"
REFUND_STAT = "trigger_skills_refund_half_energy_spent_chance_%"
MAX_INC_STAT = "skill_maximum_energy_+%"  # Energy Capacitor: "Supported Meta Gems have X% increased Maximum Energy"
DAMAGE_STAT = "trigger_meta_gem_damage_+%_final"
INCREASED = "damage_+%"
SOURCE_STAT = "active_skill_energy_generated_+%_final"
AT_MAX = "generic_ongoing_trigger_triggers_at_maximum_energy"
TOTAL = "generic_ongoing_trigger_maximum_energy_is_total_of_socketed_skills"
TRIGGERED_BY = "triggered_by_generic_ongoing_trigger"
INVOCATION_FLAG = "generic_ongoing_triggerer_is_invocation_skill"
SUPPORT_STATS = {GEN_STAT, REFUND_STAT, MAX_INC_STAT}
# Energy modifiers of the build (stat_descriptions.csd): "Meta Skills gain X% increased Energy", "X% more Energy", "Energy
# Generation is doubled", the refund chance, "Invocated skills have X% increased Maximum Energy", "Invocated Spells have X% chance
# to consume half as much Energy".
GLOBAL = {
    GEN_STAT: "increased",
    "ascendancy_energy_generated_+%_final": "more",
    "energy_generation_is_doubled": "doubled",
    REFUND_STAT: "refund",
    "invocation_skill_maximum_energy_+%": "capacity",
    "invocation_spell_chance_to_cost_half_energy_%": "half_cost",
}
INVOCATION_ONLY = {"capacity", "half_cost"}
# Wordings of the hit model's condition rows that hold for every spell a meta gem or an Invocation triggers: the hidden support
# gives the socketed spells the Triggered type; an Invocation's spells are Invocated.
TRIGGERED_WORDS = frozenset({"for Triggered Spells"})
INVOCATED_WORDS = frozenset({"for Invocated Spells", "for Invocation Spells"})
# Mod and passive stats of the triggered spells the hit model applies once those wordings hold.
SPELL_STATS = {"triggered_spell_spell_damage_+%": TRIGGERED_WORDS, "damage_+%_with_invocated_spells": INVOCATED_WORDS,
               "invocation_spell_critical_strike_multiplier_+": INVOCATED_WORDS}
TICK_US = 33000  # the client server tick (timing.resolve): a cooldown of one stored use is rounded up to it
CENTI = 100


@dataclass(frozen=True)
class Spell:
    effect: str
    level: int
    cast_ms: int
    cooldown_us: int  # 0 when the spell has none


@dataclass(frozen=True)
class Gain:
    stat: str
    event: str
    melee_only: bool
    rule: str  # "threshold", "power", "flat" or "steady"
    per_power: Fraction  # Energy per Monster Power from the client constant and its text divisor


@dataclass(frozen=True)
class Plan:
    meta: str
    meta_level: int
    gains: tuple  # Gain, one per Energy stat of the gem
    support: str
    ms_per_energy: int
    generated_pct: int  # increased Energy: meta level, supports and the build, summed
    refund_pct: int
    damage_more_pct: int  # the hidden support's final damage modifier of triggered skills
    damage_inc_pct: int  # its increased damage at the meta gem level
    spells: tuple
    costs: tuple  # Energy of each spell
    max_energy: Fraction  # Energy one trigger of every socketed spell costs (the meta gem's maximum)
    supports: tuple  # (effect, level, stat, value) of the Energy supports read
    more: tuple = ()  # more Energy factors (Fraction) from the build
    invocation: bool = False
    capacity: Fraction | None = None  # Invocation: the Energy it can store
    invoke_cooldown_us: int = 0  # Invocation: its own cooldown, held to the server tick
    half_cost_pct: int = 0  # Invocation: chance a spell consumes half its Energy
    build: tuple = ()  # (source, stat, value) Energy modifiers read from the build

    @property
    def event(self):
        return self.gains[0].event

    @property
    def melee_only(self):
        return any(g.melee_only for g in self.gains)

    @property
    def per_power(self):
        return self.gains[0].per_power

    @property
    def conditions(self):
        """The hit model's condition wordings that hold for the triggered spells."""
        return TRIGGERED_WORDS | (INVOCATED_WORDS if self.invocation else frozenset())

    def as_dict(self):
        return {"meta": self.meta, "meta_level": self.meta_level, "event": "+".join(sorted({g.event for g in self.gains})),
                "melee_only": self.melee_only, "invocation": self.invocation,
                "gains": [{"stat": g.stat, "event": g.event, "rule": g.rule, "per_power": str(g.per_power)} for g in self.gains],
                "per_power": str(self.per_power), "support": self.support, "ms_per_energy": self.ms_per_energy,
                "generated_pct": self.generated_pct, "more": [str(m) for m in self.more], "refund_pct": self.refund_pct,
                "half_cost_pct": self.half_cost_pct, "damage_more_pct": self.damage_more_pct, "damage_inc_pct": self.damage_inc_pct,
                "spells": [{"effect": s.effect, "level": s.level, "cast_ms": s.cast_ms, "cooldown_us": s.cooldown_us,
                            "energy": str(c)} for s, c in zip(self.spells, self.costs)],
                "max_energy": str(self.max_energy), "capacity": None if self.capacity is None else str(self.capacity),
                "invoke_cooldown_us": self.invoke_cooldown_us, "supports": [list(x) for x in self.supports],
                "build": [list(x) for x in self.build]}


def level_value(entry, stat, level):
    """The value of `stat` of an effect at a gem level: the constant, else the per-level value, else None."""
    if stat in entry["constants"]:
        return entry["constants"][stat]
    return entry["levels"].get(stat, {}).get(str(level))


def power(snapshot, rarity, base=None):
    """Monster Power of an enemy of `rarity`: Unique is fixed by the client text; the others multiply a base power (the client's
    average monster, 1, unless the caller states one) by the rarity coefficient."""
    table = snapshot["monster_power"]
    if rarity not in ("Normal", "Magic", "Rare", "Unique"):
        raise ValueError(f"unknown rarity {rarity!r}")
    if rarity == "Unique":
        if base is not None:
            raise ValueError("Unique monsters always have the same Power: a base power does not apply")
        return Fraction(table["Unique"])
    base = Fraction(table["average"] if base is None else base)
    if base <= 0:
        raise ValueError("base power must be positive")
    return base * table[rarity]


def threshold(snapshot, level):
    """The monster Ailment Threshold at an enemy level (DefaultMonsterStats)."""
    values = snapshot["ailment_threshold"]
    if type(level) is not int or not 1 <= level <= len(values):
        raise ValueError(f"enemy level must be an integer in 1..{len(values)}")
    return Fraction(values[level - 1])


def _tick(ms, recovery_pct):
    if type(recovery_pct) is not int or recovery_pct <= 0:
        raise ValueError("cooldown recovery must be a positive integer percent")
    return -(-ms * 1000 * 100 // (recovery_pct * TICK_US)) * TICK_US


def cooldown_us(entry, level, recovery_pct):
    """The cooldown of a spell level in microseconds, held to the server tick as the timing model does; 0 when it has none."""
    got = entry.get("cooldown", {}).get(str(level))
    if not got or not got[0]:
        return 0
    ms, stored = got
    if stored != 1:
        raise ValueError(f"a spell with {stored} stored uses is not modelled under a trigger")
    return _tick(ms, recovery_pct)


def _gain(snapshot, stat, value):
    event, melee, rule = EVENTS[stat]
    text = snapshot["stat_text"].get(stat)
    if stat in FLAT:
        words, divisor, per = FLAT[stat]
        if text is None or words not in text["text"] or text["divisor"] != divisor or value <= 0:
            raise ValueError(f"{stat}: the client text does not state the {rule} rule")
        return Gain(stat, event, melee, rule, per(value))
    if text is None or text["divisor"] != CENTI:
        raise ValueError(f"{stat}: the client text does not state the unit divisor {CENTI}")
    words = text["text"]
    if "[Power]" not in words or (("AilmentThreshold" in words) != (rule == "threshold")):
        raise ValueError(f"{stat}: the client text does not state the {rule} rule")
    return Gain(stat, event, melee, rule, Fraction(value, CENTI))


def read_build(stats, invocation):
    """{kind: total} and the rows read of the build's Energy modifiers ((source, stat, value), ...). Invocation-only modifiers
    are read only for an Invocation."""
    out = {k: 0 for k in set(GLOBAL.values())}
    more, rows = [], []
    for source, stat, value in stats:
        kind = GLOBAL.get(stat)
        if kind is None or (kind in INVOCATION_ONLY and not invocation) or not value:
            continue
        rows.append((source, stat, value))
        if kind == "more":
            more.append(Fraction(100 + value, 100))
        elif kind == "doubled":
            more.append(Fraction(2))
        else:
            out[kind] += value
    return out, more, rows


def plan(snapshot, meta, meta_level, spells, supports=(), recovery_pct=100, stats=()):
    """The `Plan` of a meta gem or an Invocation at `meta_level` holding `spells` ((effect id, level), ...) and `supports`
    ((effect id, level), ...). stats: the build's raw stat rows ((source, stat id, value), ...) whose Energy modifiers are read.
    Raises ValueError with the reason when the gem, a spell or a support is not modelled."""
    effects = snapshot["effects"]
    entry = effects.get(meta)
    if entry is None or entry["support"] or "Meta" not in entry["types"]:
        raise ValueError(f"{meta}: not a meta gem in the trigger skills snapshot")
    if meta in REFUSED_GEMS:
        raise ValueError(f"{meta}: {REFUSED_GEMS[meta]}")
    stats_of = [s for s in entry["constants"] if s in EVENTS]
    unknown = [s for s in entry["constants"] if "_gain_" in s and s not in EVENTS]
    if not stats_of or unknown:
        raise ValueError(f"{meta}: its Energy rule is not modelled (modelled: " + ", ".join(sorted(EVENTS)) + ")")
    gains = tuple(_gain(snapshot, s, entry["constants"][s]) for s in sorted(stats_of))
    invocation = "Invocation" in entry["types"]
    hidden = entry.get("hidden_supports", [])
    if len(hidden) != 1 or hidden[0] not in effects:
        raise ValueError(f"{meta}: no hidden support found for the socketed skills")
    sup = effects[hidden[0]]
    if TRIGGERED_BY not in sup["implicit"]:
        raise ValueError(f"{hidden[0]}: its socketed skills are not triggered by the gem's Energy")
    if invocation:
        if INVOCATION_FLAG not in sup["implicit"] or type(entry["constants"].get(MAX_STAT)) is not int:
            raise ValueError(f"{meta}: an Invocation without its maximum Energy")
    elif not {AT_MAX, TOTAL} <= set(entry["implicit"]):
        raise ValueError(f"{meta}: it does not trigger at maximum Energy from its socketed spells")
    ms = sup["constants"].get(COST_STAT)
    if type(ms) is not int or ms <= 0:
        raise ValueError(f"{hidden[0]}: the client states no Energy cost per cast time")
    if not spells:
        raise ValueError("a meta gem needs a socketed spell to use Energy")
    generated = level_value(entry, GEN_STAT, meta_level)
    if generated is None:
        if entry["levels"].get(GEN_STAT):
            raise ValueError(f"{meta}: no Energy modifier at gem level {meta_level}")
        generated = 0  # the gem has no Energy modifier by level
    refund, max_inc, read = 0, 0, []
    for eid, lvl in supports:
        s = effects.get(eid)
        if s is None or not s["support"] or not s["constants"] and not s["levels"]:
            raise ValueError(f"{eid}: not an Energy support in the snapshot")
        extra = (set(s["constants"]) | set(s["levels"])) - SUPPORT_STATS
        if extra:
            raise ValueError(f"{eid}: its stat(s) {sorted(extra)} are not modelled")
        if level_value(s, MAX_INC_STAT, lvl) and not invocation:
            raise ValueError(f"{eid}: increased maximum Energy of a gem whose maximum is the total of its socketed skills is not "
                             "modelled (the client does not state how they combine)")
        for stat in sorted(SUPPORT_STATS):
            v = level_value(s, stat, lvl)
            if v is None:
                continue
            read.append((eid, lvl, stat, v))
            if stat == GEN_STAT:
                generated += v
            elif stat == REFUND_STAT:
                refund += v
            else:
                max_inc += v
    built, more, rows = read_build(stats, invocation)
    generated += built["increased"]
    refund += built["refund"]
    max_inc += built["capacity"]
    out, costs = [], []
    for eid, lvl in spells:
        s = effects.get(eid)
        if s is None or s["support"] or "Spell" not in s["types"]:
            raise ValueError(f"{eid}: not a spell in the snapshot")
        if "Channel" in s["types"]:
            raise ValueError(f"{eid}: Channelled Skills cannot be Triggered (client text)")
        if s["cast_ms"] <= 0:
            raise ValueError(f"{eid}: no base cast time, so no Energy cost")
        out.append(Spell(eid, lvl, s["cast_ms"], cooldown_us(s, lvl, recovery_pct)))
        # The client's Energy cost of a socketed skill (executable, function RVA 0x27c4be0): (base cast time + 2 x added total cast
        # time) in ms, integer-divided by the hidden support's ms per Energy. Added total cast time is not read (none here).
        costs.append(Fraction(s["cast_ms"] // ms))
    total = sum(costs, Fraction(0))
    capacity, invoke_cd = None, 0
    if invocation:
        capacity = stored_energy(entry["constants"][MAX_STAT], max_inc)
        if capacity < total:
            raise ValueError(f"{meta}: it cannot store enough Energy ({capacity}) to trigger its socketed spells ({total})")
        invoke_cd = cooldown_us(entry, meta_level, recovery_pct)
    return Plan(meta, meta_level, gains, hidden[0], ms, generated, min(refund, 100), sup["constants"].get(DAMAGE_STAT, 0),
                level_value(sup, INCREASED, meta_level) or 0, tuple(out), tuple(costs), total, tuple(read), tuple(more),
                invocation, capacity, invoke_cd, min(built["half_cost"], 100), tuple(rows))


def stored_energy(base, increased_pct):
    """An Invocation's maximum Energy as the client computes it (executable, function RVA 0x2816800): the base times
    max(0, (100 + increased) / 100), rounded half away from zero. `increased` sums `invocation_skill_maximum_energy_+%` (Invocations
    only) and `skill_maximum_energy_+%`."""
    x = Fraction(base) * max(Fraction(0), Fraction(100 + increased_pct, 100))
    return Fraction(floor(x + Fraction(1, 2)) if x >= 0 else -floor(-x + Fraction(1, 2)))


def energy_per_event(p, pw, ail_threshold, damage, source_more_pct=0, gain=None):
    """Energy gained per event of `gain` (the plan's first by default), in Energy, whole centienergy: the base of the rule (the
    Ailment Threshold rule capped at Power), then the modifiers. `damage` is not read by the per Power rule; for a "flat" or "steady"
    rule it is the units of one event."""
    g = gain or p.gains[0]
    if g.rule == "threshold":
        if ail_threshold <= 0:
            raise ValueError("Ailment Threshold must be positive")
        base = min(g.per_power * pw * Fraction(damage) / ail_threshold, pw)
    elif g.rule in ("flat", "steady"):
        base = g.per_power * Fraction(damage)
    else:
        base = g.per_power * pw
    gain_ = base * Fraction(100 + p.generated_pct, 100) * Fraction(100 + source_more_pct, 100)
    for m in p.more:
        gain_ *= m
    if g.rule == "steady":
        return gain_
    return Fraction(floor(gain_ * CENTI), CENTI)


def _spent(p):
    """{Energy saved on one trigger: chance}: each spell independently refunds half its cost with the refund chance and, for an
    Invocation, consumes half with the half cost chance (both: a quarter)."""
    r, h = Fraction(p.refund_pct, 100), Fraction(p.half_cost_pct, 100)
    spent = {Fraction(0): Fraction(1)}
    for cost in p.costs:
        outcomes = ((Fraction(0), (1 - h) * (1 - r)), (cost / 2, h * (1 - r) + (1 - h) * r), (cost * 3 / 4, h * r))
        nxt = {}
        for got, chance in spent.items():
            for add, pr in outcomes:
                if pr:
                    nxt[got + add] = nxt.get(got + add, 0) + chance * pr
        spent = nxt
    return spent


def events_per_trigger(p, energy):
    """Mean number of events one trigger takes. A meta gem loses the Energy beyond its maximum, so a trigger takes a whole number
    of events; an Invocation keeps it, so a trigger takes the mean Energy paid over the Energy of one event."""
    if energy <= 0:
        return None
    if p.invocation or all(g.rule == "steady" for g in p.gains):
        return mean_cost(p) / energy
    return sum(chance * ceil((p.max_energy - refund) / energy) for refund, chance in _spent(p).items())


def mean_cost(p):
    """Mean Energy one trigger of every socketed spell pays, after the refund and half cost chances."""
    return sum((chance * (p.max_energy - refund) for refund, chance in _spent(p).items()), Fraction(0))


def trigger_rate(p, energy, event_rate):
    """(triggers per second before the spells' cooldowns, events per trigger), or (0, None) when the event gives no Energy.
    An Invocation is held to the triggers one use can pay for (its stored Energy over the mean cost, whole) per cooldown."""
    events = events_per_trigger(p, energy)
    if events is None or not event_rate:
        return Fraction(0), events
    rate = Fraction(event_rate) / events
    cap = invocation_cap(p)
    return (rate if cap is None else min(rate, cap)), events


def invocation_cap(p):
    """Triggers per second one Invocation use per cooldown can pay for, or None (a meta gem, or no cooldown)."""
    if not p.invocation or not p.invoke_cooldown_us:
        return None
    per_use = floor(p.capacity / mean_cost(p))
    return Fraction(per_use * 10 ** 6, p.invoke_cooldown_us)


def mixed(p, per_event):
    """(mean Energy per event, events per second) over the gains of the plan: `per_event` is ((Energy per event, events per
    second), ...) in the order of `p.gains`. The mean is weighted by the rate of each event."""
    rate = sum((Fraction(r) for _, r in per_event), Fraction(0))
    if not rate:
        return Fraction(0), Fraction(0)
    return sum((e * Fraction(r) for e, r in per_event), Fraction(0)) / rate, rate


def spell_rate(spell, rate):
    """Casts per second of a spell: the trigger rate, held back by the spell's own cooldown."""
    if spell.cooldown_us:
        return min(rate, Fraction(10 ** 6, spell.cooldown_us))
    return rate


# What `score_trigger` consumes as a number that changes the triggered damage per second, for every build that uses the gem.
# A kill-fed gain is consumed too, but its event rate is not settled by the build alone (`PARTIAL`).
KILL_WHY = "the event rate is declared (a kill rate), not derived from the build"
DECLARED_WHY = "the event rate is declared, not derived from the build"
DECLARED_REASONS = (KILL_WHY, DECLARED_WHY)
CAPACITOR_WHY = ("read for Invocations only: refused on a gem whose maximum Energy is the total of its socketed skills (the client does "
                 "not state how they combine)")
EVENT_WHY = {"kill": KILL_WHY, **{e: DECLARED_WHY for e in DECLARED_EVENTS}}
SKILL_STATS = frozenset(s for s, (e, _, _) in EVENTS.items() if e not in EVENT_WHY) | {GEN_STAT, MAX_STAT}
SUPPORT_NUMBERS = frozenset({COST_STAT, DAMAGE_STAT, INCREASED} | SUPPORT_STATS) - {MAX_INC_STAT}
PARTIAL = {**{s: EVENT_WHY[e] for s, (e, _, _) in EVENTS.items() if e in EVENT_WHY}, MAX_INC_STAT: CAPACITOR_WHY}
# Read to recognise the rule, never as a number: they stay out of the modeled count (as the deployables model's kind flags).
FLAGS = frozenset({AT_MAX, TOTAL, TRIGGERED_BY, INVOCATION_FLAG, "skilltype:Triggered"})
CLAIMED = SKILL_STATS | SUPPORT_NUMBERS | frozenset(PARTIAL)
READER = "energy trigger model (opt-in, score_trigger)"


def modeled(snapshot):
    """What this model reads, for the coverage map: {"skills": meta gem effect ids it can plan, "supports": the hidden supports of
    those and the Energy supports (their stats are only Energy modifiers), "stats": every stat id it reads, "numbers": those it
    consumes as a number for every build, "partial": {stat: reason} of those it reads but whose number is not settled for every build,
    "flags": those that only recognise the rule, "partial_gems": {gem or hidden support: reason} of the gems whose every Energy event
    is partial (their numbers are consumed only through those events)}."""
    skills = []
    spell = next((e for e, x in snapshot["effects"].items() if not x["support"] and "Spell" in x["types"]
                  and "Channel" not in x["types"] and x["cast_ms"] > 0), None)
    for eid in snapshot["effects"]:
        try:
            plan(snapshot, eid, 1, [(spell, 1)])
        except (ValueError, StopIteration, TypeError):
            continue
        skills.append(eid)
    supports = {h for eid in skills for h in snapshot["effects"][eid]["hidden_supports"]}
    for eid, entry in snapshot["effects"].items():
        keys = set(entry["constants"]) | set(entry["levels"])
        if entry["support"] and keys and keys <= SUPPORT_STATS:
            supports.add(eid)
    partial_gems = {}
    for eid in skills:
        events = {EVENTS[s][0] for s in snapshot["effects"][eid]["constants"] if s in EVENTS}
        if events <= set(EVENT_WHY):
            why = "; ".join(EVENT_WHY[e] for e in sorted(events))
            partial_gems[eid] = why
            partial_gems.update({h: why for h in snapshot["effects"][eid]["hidden_supports"]})
    for eid in skills:  # a hidden support a settled gem also uses stays settled
        if eid not in partial_gems:
            for h in snapshot["effects"][eid]["hidden_supports"]:
                partial_gems.pop(h, None)
    return {"skills": sorted(skills), "supports": sorted(supports), "stats": sorted(CLAIMED),
            "numbers": sorted(SKILL_STATS | SUPPORT_NUMBERS), "partial": dict(sorted(PARTIAL.items())), "flags": sorted(FLAGS),
            "partial_gems": dict(sorted(partial_gems.items()))}


def claims():
    """{mod or passive stat id: reader} that `score_trigger` consumes from the build's nodes, items and jewels: the Energy
    modifiers (`GLOBAL`) and the triggered spells' stats the hit model applies under the trigger wordings (`SPELL_STATS`)."""
    out = {s: READER + ": Energy modifier of the build" for s in GLOBAL}
    out.update({s: READER + ": the triggered spells' condition holds" for s in SPELL_STATS})
    return out
