"""Minions whose damage has a rule of its own (#330): beetles that explode, the raven flock, Wardbound casters. `evaluation.minion_score.Plan` reads a `Kind`.

* Beetle Swarm makes one beetle per repeat interval of its skill, without a corpse, and each explodes once. The interval is the skill's own over the player's
  cooldown recovery, in whole milliseconds (0x27952e0). The more beetles corpses give are left out, so the number is a lower bound.
* Corpse Beetles (Kelari's Malediction) needs corpses: one beetle per interval at most and one per corpse. A command makes all of them explode, up to the skill's limit.
* The flock of Spiralling Conspiracy deals its damage over time around the player. Each raven in it adds 5% more (0x26c81d0). Mad Flight uses up ten ravens; one joins
  per interval while a rare or unique enemy is in the player's presence, so that bounds the command.
* A Wardbound caster goes after a number of casts, whatever is left of its duration.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from . import ailments, skill_timing_mods
from .modifiers import rnd
from ..catalog.minion_skills import over_time

INTERVAL = "base_cooldown_modifiable_repeat_interval_ms"
SWARM, KELARI = "maximum_beetle_swarm_beetles_allowed", "maximum_corpse_beetles_allowed"
FLOCK, PER_RAVEN = "tangmazu_raven_added_to_your_flock_every_x_msec_a_rare_or_unique_enemy_is_in_your_presence", "flock_damage_over_time_+%_final_per_tangmazu_raven_in_owners_flock"
AURA, SPENT = "ApplyTangmazuSwarmAuraPlayer", "display_commanded_skill_ravens_expended"
CASTS, WARD = "wardbound_minion_maximum_number_of_casts", "wardbound_minions_summon_minion_for_every_X_runic_ward_spent"


@dataclass(frozen=True)
class Kind:
    """effect, made: an effect every minion uses once and the minions made a second. over_time: damage a second of an area. supply: uses a second of a
    command that uses something up, at_once: the minions one command uses. casts: the uses after which a minion goes."""

    effect: str | None = None
    made: Fraction | None = None
    over_time: Fraction | None = None
    supply: Fraction | None = None
    at_once: int = 1
    casts: int | None = None
    notes: tuple = ()


PLAIN = Kind()


def interval_ms(stats, rows, types):
    """The repeat interval of the summon skill with the player's cooldown recovery."""
    pct = 100 + skill_timing_mods.read(rows, set(types), False)["recovery_increase"]
    if pct <= 0:
        raise ValueError("cooldown recovery must leave a positive percent")
    return max(int(rnd(Fraction(stats[INTERVAL] * 100, pct))), 1)


def area_dps(data, model, effect, level, enemy, rules, pools, ravens):
    """Damage a second of an effect that deals damage over time around the minion."""
    inc, more = pools
    out = Fraction(0)
    for t, per_minute in over_time(model, effect, level).items():
        typed = lambda rows: [x if isinstance(x, tuple) else (x, None) for x in rows]  # noqa: E731
        scale = Fraction(max(100 + sum(v for v, types in typed(inc) if types is None or t in types), 0), 100)
        for v, types in typed(more):
            scale *= Fraction(max(100 + v, 0), 100) if types is None or t in types else 1
        out += Fraction(per_minute, 60) * scale * ailments.enemy_multiplier(t, enemy, rules, 0)[0]
    return out * Fraction(100 + dict(data.effects[effect].constants).get(PER_RAVEN, 0) * ravens, 100)


def of(data, model, skill, level, stats, rows, scenario, enemy, rules, pools, count):
    """The `Kind` of a summon skill's minions. rows: the raw stats of the player; pools: the minion's increases and multipliers."""
    if SWARM in stats:
        ms = interval_ms(stats, rows, skill.types)
        return Kind("BeetleSwarmExplode", Fraction(1000, ms) * bool(count), notes=(
            f"one beetle per {ms} ms, each explodes on the target once; the beetles that corpses give are left out",))
    if KELARI in stats:
        corpses = scenario.counts.get("corpses_per_minute")
        if corpses is None:
            raise ValueError("its beetles come from corpses: declare the count 'corpses_per_minute'")
        ms = interval_ms(stats, rows, skill.types)
        return Kind(supply=min(Fraction(1000, ms), Fraction(corpses, 60)) * bool(count), at_once=min(stats[KELARI], max(count, 1)), notes=(
            f"one beetle per corpse and per {ms} ms at most; a command makes up to {stats[KELARI]} of them explode on the target",))
    if FLOCK in stats:
        ravens = scenario.counts.get("ravens", 0)
        spent = max((v for e in data.effects.values() for v in [dict(e.constants).get(SPENT, 0)] if v), default=1)
        return Kind(over_time=area_dps(data, model, AURA, level, enemy.enemy, rules, pools, ravens) * bool(count), supply=Fraction(1000, stats[FLOCK] * spent), notes=(
            ("" if "ravens" in scenario.counts else "the count 'ravens' is not declared: ") + f"the flock is scored with {ravens} ravens, the target in its area",
            f"a rare or unique enemy is in your presence (assumption): a raven joins per {stats[FLOCK]} ms, and a command uses up {spent}"))
    if CASTS in stats:
        return Kind(casts=stats[CASTS], notes=(f"{count} casters take {count * stats[WARD]} spent Runic Ward, which is not checked",))
    return PLAIN
