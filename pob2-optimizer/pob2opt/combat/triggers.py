"""Energy trigger skills (meta gems), opt-in (#329): the rate at which a meta gem triggers its socketed spells.

A meta gem gains Energy from an event (a Critical Hit, a Melee Hit) and, on reaching its maximum, triggers every socketed spell and
loses all its Energy (client text of `generic_ongoing_trigger_triggers_at_maximum_energy`). Every value comes from the trigger skills
snapshot (`catalog.trigger_skills`): the Energy per event of the meta gem, its level's Energy modifier, the hidden support's cost
per millisecond of cast time, the spells' base cast time and cooldown, Monster Power by rarity, and the monster Ailment Threshold by
level. The caller states the scenario: the enemy's rarity (power) and level, and the source skill that causes the events.

Model (see docs/specs/trigger-skills.md for the model choices):
  energy per event = min(X / divisor x power x damage / threshold, power) x (1 + Energy modifier) x source modifier,
    cut down to a whole centienergy (the client unit);
  maximum Energy = sum over socketed spells of base cast time (ms) / milliseconds per Energy;
  events per trigger = ceil(maximum / energy per event), the excess being lost;
  trigger rate = events per second / events per trigger, held back by each spell's own cooldown.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor

# Energy stat -> (event, melee only). The event decides which rate and which damage of the source skill feed the Energy.
# Only stats whose client text states the divisor (100) and the Power and Ailment Threshold rule are listed: the other
# Energy stats of the meta gems are refused (`UNMODELED`), see the spec.
EVENTS = {
    "cast_on_crit_gain_X_centienergy_per_monster_power_on_crit": ("crit", False),
    "cast_fire_spell_on_hit_gain_X_centienergy_per_monster_power_on_hit": ("hit", True),
    "cast_lightning_spell_on_hit_gain_X_centienergy_per_monster_power_on_hit": ("hit", True),
}
COST_STAT = "generic_ongoing_trigger_1_maximum_energy_per_Xms_total_cast_time"
GEN_STAT = "energy_generated_+%"
REFUND_STAT = "trigger_skills_refund_half_energy_spent_chance_%"
DAMAGE_STAT = "trigger_meta_gem_damage_+%_final"
INCREASED = "damage_+%"
SOURCE_STAT = "active_skill_energy_generated_+%_final"
AT_MAX = "generic_ongoing_trigger_triggers_at_maximum_energy"
TOTAL = "generic_ongoing_trigger_maximum_energy_is_total_of_socketed_skills"
SUPPORT_STATS = {GEN_STAT, REFUND_STAT}
TICK_US = 33000  # the client server tick (timing.resolve): a cooldown of one stored use is rounded up to it
CENTI = 100


@dataclass(frozen=True)
class Spell:
    effect: str
    level: int
    cast_ms: int
    cooldown_us: int  # 0 when the spell has none


@dataclass(frozen=True)
class Plan:
    meta: str
    meta_level: int
    event: str
    melee_only: bool
    per_power: Fraction  # Energy per Monster Power from the client constant and its text divisor
    support: str
    ms_per_energy: int
    generated_pct: int  # meta level and supports, summed
    refund_pct: int
    damage_more_pct: int  # the hidden support's final damage modifier of triggered skills
    damage_inc_pct: int  # its increased damage at the meta gem level
    spells: tuple
    costs: tuple  # Energy of each spell
    max_energy: Fraction
    supports: tuple  # (effect, level, stat, value) of the energy supports read

    def as_dict(self):
        return {"meta": self.meta, "meta_level": self.meta_level, "event": self.event, "melee_only": self.melee_only,
                "per_power": str(self.per_power), "support": self.support, "ms_per_energy": self.ms_per_energy,
                "generated_pct": self.generated_pct, "refund_pct": self.refund_pct, "damage_more_pct": self.damage_more_pct, "damage_inc_pct": self.damage_inc_pct,
                "spells": [{"effect": s.effect, "level": s.level, "cast_ms": s.cast_ms, "cooldown_us": s.cooldown_us,
                            "energy": str(c)} for s, c in zip(self.spells, self.costs)],
                "max_energy": str(self.max_energy), "supports": [list(x) for x in self.supports]}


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


def cooldown_us(entry, level, recovery_pct):
    """The cooldown of a spell level in microseconds, held to the server tick as the timing model does; 0 when it has none."""
    got = entry.get("cooldown", {}).get(str(level))
    if not got or not got[0]:
        return 0
    ms, stored = got
    if stored != 1:
        raise ValueError(f"a spell with {stored} stored uses is not modelled under a trigger")
    if type(recovery_pct) is not int or recovery_pct <= 0:
        raise ValueError("cooldown recovery must be a positive integer percent")
    return -(-ms * 1000 * 100 // (recovery_pct * TICK_US)) * TICK_US


def plan(snapshot, meta, meta_level, spells, supports=(), recovery_pct=100):
    """The `Plan` of a meta gem at `meta_level` holding `spells` ((effect id, level), ...) and `supports` ((effect id, level), ...).
    Raises ValueError with the reason when the gem, a spell or a support is not modelled."""
    effects = snapshot["effects"]
    entry = effects.get(meta)
    if entry is None or entry["support"] or "Meta" not in entry["types"]:
        raise ValueError(f"{meta}: not a meta gem in the trigger skills snapshot")
    events = [s for s in entry["constants"] if s in EVENTS]
    if len(events) != 1:
        raise ValueError(f"{meta}: its Energy rule is not modelled (modelled: " + ", ".join(sorted(EVENTS)) + ")")
    if not {AT_MAX, TOTAL} <= set(entry["implicit"]):
        raise ValueError(f"{meta}: it does not trigger at maximum Energy from its socketed spells")
    hidden = entry.get("hidden_supports", [])
    if len(hidden) != 1 or hidden[0] not in effects:
        raise ValueError(f"{meta}: no hidden support found for the socketed skills")
    sup = effects[hidden[0]]
    ms = sup["constants"].get(COST_STAT)
    if type(ms) is not int or ms <= 0:
        raise ValueError(f"{hidden[0]}: the client states no Energy cost per cast time")
    text = snapshot["stat_text"].get(events[0])
    if text is None or text["divisor"] != CENTI:
        raise ValueError(f"{events[0]}: the client text does not state the unit divisor {CENTI}")
    if not spells:
        raise ValueError("a meta gem needs a socketed spell to use Energy")
    generated = level_value(entry, GEN_STAT, meta_level)
    if generated is None:
        raise ValueError(f"{meta}: no Energy modifier at gem level {meta_level}")
    refund, read = 0, []
    for eid, lvl in supports:
        s = effects.get(eid)
        if s is None or not s["support"] or not s["constants"] and not s["levels"]:
            raise ValueError(f"{eid}: not an Energy support in the snapshot")
        extra = (set(s["constants"]) | set(s["levels"])) - SUPPORT_STATS
        if extra:
            raise ValueError(f"{eid}: its stat(s) {sorted(extra)} are not modelled")
        for stat in sorted(SUPPORT_STATS):
            v = level_value(s, stat, lvl)
            if v is None:
                continue
            read.append((eid, lvl, stat, v))
            if stat == GEN_STAT:
                generated += v
            else:
                refund += v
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
        costs.append(Fraction(s["cast_ms"], ms))
    return Plan(meta, meta_level, EVENTS[events[0]][0], EVENTS[events[0]][1], Fraction(entry["constants"][events[0]], CENTI),
                hidden[0], ms, generated, min(refund, 100), sup["constants"].get(DAMAGE_STAT, 0), level_value(sup, INCREASED, meta_level) or 0, tuple(out), tuple(costs),
                sum(costs, Fraction(0)), tuple(read))


def energy_per_event(p, pw, ail_threshold, damage, source_more_pct=0):
    """Energy gained per event, in Energy, whole centienergy: the Power rule capped at Power, then the modifiers."""
    if ail_threshold <= 0:
        raise ValueError("Ailment Threshold must be positive")
    base = min(p.per_power * pw * Fraction(damage) / ail_threshold, pw)
    gain = base * Fraction(100 + p.generated_pct, 100) * Fraction(100 + source_more_pct, 100)
    return Fraction(floor(gain * CENTI), CENTI)


def events_per_trigger(p, energy):
    """Mean number of events one trigger takes: each spell's Energy cost is refunded by half with the refund chance (an
    independent roll per spell), and the Energy beyond the maximum is lost."""
    if energy <= 0:
        return None
    r = Fraction(p.refund_pct, 100)
    spent = {Fraction(0): Fraction(1)}
    for cost in p.costs:
        nxt = {}
        for got, chance in spent.items():
            for add, pr in ((Fraction(0), 1 - r), (cost / 2, r)):
                if pr:
                    nxt[got + add] = nxt.get(got + add, 0) + chance * pr
        spent = nxt
    return sum(chance * ceil((p.max_energy - refund) / energy) for refund, chance in spent.items())


def trigger_rate(p, energy, event_rate):
    """(triggers per second before cooldowns, events per trigger), or (0, None) when the event gives no Energy."""
    events = events_per_trigger(p, energy)
    if events is None or not event_rate:
        return Fraction(0), events
    return Fraction(event_rate) / events, events


def spell_rate(spell, rate):
    """Casts per second of a spell: the trigger rate, held back by the spell's own cooldown."""
    if spell.cooldown_us:
        return min(rate, Fraction(10 ** 6, spell.cooldown_us))
    return rate


NO_DAMAGE = "base_deal_no_damage"  # a meta gem deals no damage itself: it is never scored as a hit
FLAG = "triggered_by_generic_ongoing_trigger"
CLAIMED = frozenset(EVENTS) | {INCREASED, AT_MAX, TOTAL, GEN_STAT, REFUND_STAT, DAMAGE_STAT, COST_STAT, NO_DAMAGE, FLAG}


def modeled(snapshot):
    """What this model reads, for the coverage map: {"skills": meta gem effect ids it can plan, "supports": the hidden supports of
    those and the Energy supports (their stats are only Energy modifiers), "stats": the stat ids it reads}."""
    skills = []
    for eid, entry in snapshot["effects"].items():
        try:
            spell = next(e for e, x in snapshot["effects"].items() if not x["support"] and "Spell" in x["types"])
            plan(snapshot, eid, 1, [(spell, 1)])
        except (ValueError, StopIteration):
            continue
        skills.append(eid)
    supports = {h for eid in skills for h in snapshot["effects"][eid]["hidden_supports"]}
    for eid, entry in snapshot["effects"].items():
        keys = set(entry["constants"]) | set(entry["levels"])
        if entry["support"] and keys and keys <= SUPPORT_STATS:
            supports.add(eid)
    return {"skills": sorted(skills), "supports": sorted(supports), "stats": sorted(CLAIMED)}
