"""Minions whose damage has a rule of its own (#330): beetles that explode, the raven flock, Wardbound casters. `evaluation.minion_score.Plan` reads a `Kind`.

* Beetle Swarm makes one beetle per repeat interval of its skill, without a corpse, and each explodes once. The interval is the skill's own over the player's
  cooldown recovery, in whole milliseconds (0x27952e0). The further beetles that corpses give are left out.
* Corpse Beetles (Kelari's Malediction) needs corpses: one beetle per interval at most and one per corpse. A command makes all of them explode, up to the skill's limit.
* The flock of Spiralling Conspiracy deals its damage over time around the player. Each raven in it adds 5% more (0x26c81d0), and it holds 30 at most: the limit of the buff
  that counts them, which no stat of the client raises. Mad Flight needs ten ravens and takes them out of the flock; one joins per interval while a rare or unique enemy is
  in the player's presence and one per Power of enemies killed. So the command is bounded by the ravens that join, and costs the flock those that are away.
* Foul Eyes are made by hits on an enemy under the Lightless Stalker's gaze, so their number follows from the hits a second, their duration and their limit (`eyes`).
* A Wardbound caster goes after a number of casts, whatever is left of its duration.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import ceil

from . import ailments, skill_timing_mods
from .modifiers import rnd
from ..catalog.minion_skills import over_time

INTERVAL = "base_cooldown_modifiable_repeat_interval_ms"
SWARM, KELARI = "maximum_beetle_swarm_beetles_allowed", "maximum_corpse_beetles_allowed"
FLOCK, PER_RAVEN = "tangmazu_raven_added_to_your_flock_every_x_msec_a_rare_or_unique_enemy_is_in_your_presence", "flock_damage_over_time_+%_final_per_tangmazu_raven_in_owners_flock"
AURA, SPENT = "ApplyTangmazuSwarmAuraPlayer", "display_commanded_skill_ravens_expended"
BY_POWER, POWER = "tangmazu_raven_added_to_your_flock_every_x_power_of_enemies_killed", "power_killed_per_minute"
USES = "effect_uses_per_minute"  # of one minion, for a monster whose only effect nothing in the client sets off
EYES, STALKER = "triggered_by_lightless_eye", "LightlessStalkerPlayer"
EYE_ON_HIT, EYE_ON_KILL = "phantasmal_eye_spawn_chance_on_hit_%_against_rare_unique", "phantasmal_eye_spawn_surpassing_chance_on_kill_%_per_monster_power"
CASTS, WARD = "wardbound_minion_maximum_number_of_casts", "wardbound_minions_summon_minion_for_every_X_runic_ward_spent"


@dataclass(frozen=True)
class Kind:
    """effect, made: an effect every minion uses once and the minions made a second. over_time: damage a second of an area. supply: uses a second of a
    command that uses something up, at_once: the minions one command uses. casts: the uses after which a minion goes. per_raven: what of over_time each of the `ravens`
    adds; a use of the command keeps away_s raven seconds out of the flock."""

    effect: str | None = None
    made: Fraction | None = None
    over_time: Fraction | None = None
    supply: Fraction | None = None
    at_once: int = 1
    casts: int | None = None
    notes: tuple = ()
    ravens: int = 0
    per_raven: Fraction = Fraction(0)
    away_s: Fraction = Fraction(0)

    def area(self, rate):
        """The damage over time a second while the command is used `rate` times a second."""
        return None if self.over_time is None else self.over_time + self.per_raven * max(self.ravens - self.away_s * rate, 0)


PLAIN = Kind()


class Refused(ValueError):
    """A count the build cannot have: the whole score is refused."""


def interval_ms(stats, rows, types):
    """The repeat interval of the summon skill with the player's cooldown recovery."""
    pct = 100 + skill_timing_mods.read(rows, set(types), False)["recovery_increase"]
    if pct <= 0:
        raise ValueError("cooldown recovery must leave a positive percent")
    return max(int(rnd(Fraction(stats[INTERVAL] * 100, pct))), 1)


def area_dps(model, effect, level, enemy, rules, pools):
    """Damage a second of an effect that deals damage over time around the minion."""
    inc, more = pools
    out = Fraction(0)
    for t, per_minute in over_time(model, effect, level).items():
        typed = lambda rows: [x if isinstance(x, tuple) else (x, None) for x in rows]  # noqa: E731
        scale = Fraction(max(100 + sum(v for v, types in typed(inc) if types is None or t in types), 0), 100)
        for v, types in typed(more):
            scale *= Fraction(max(100 + v, 0), 100) if types is None or t in types else 1
        out += Fraction(per_minute, 60) * scale * ailments.enemy_multiplier(t, enemy, rules, 0)[0]
    return out


def eyes(stats, duration_s, limit, others, own, power):
    """The average number of Foul Eyes. stats: the Stalker's; others: hits a second on the target by the player and the Stalker, own: by one Eye; power: of the enemies
    killed a minute. The client's text counts every hit of the player and of the player's minions, the Eyes too: n = made(n) x duration, at most the limit."""
    chance = Fraction(stats[EYE_ON_HIT], 100)
    first = (others * chance + Fraction(power, 60) * Fraction(stats[EYE_ON_KILL], 100)) * duration_s
    again = own * chance * duration_s
    return Fraction(0) if not first else Fraction(limit) if again >= 1 else min(first / (1 - again), Fraction(limit))


def between(n, share):
    """share(count) of a whole number of minions, for an average number n that lies between two."""
    low = int(n)
    return share(max(ceil(n), 1)) if n == low or not low else (low * share(low) * (low + 1 - n) + (low + 1) * share(low + 1) * (n - low)) / n


def of(data, model, skill, level, stats, rows, scenario, enemy, rules, pools, count, flock_limit):
    """The `Kind` of a summon skill's minions. rows: the raw stats of the player; pools: the minion's increases and multipliers. flock_limit: the most ravens."""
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
        ravens, every = scenario.counts.get("ravens"), Fraction(stats[FLOCK], 1000)
        if ravens is None:
            raise ValueError(f"the ravens of its flock are not known: declare the count 'ravens', 0 to {flock_limit}")
        if type(ravens) is not int or not 0 <= ravens <= flock_limit:
            raise Refused(f"ravens: the flock holds 0 to {flock_limit}, and no stat raises that, not {ravens!r}")
        spent = max((v for e in data.effects.values() for v in [dict(e.constants).get(SPENT, 0)] if v), default=1)
        joins = 1 / every + Fraction(scenario.counts.get(POWER, 0), 60 * stats[BY_POWER])
        area = area_dps(model, AURA, level, enemy.enemy, rules, pools) * bool(count)
        away = Fraction(spent * (spent + 1), 2) / joins
        ready = ravens >= spent
        return Kind(over_time=area, supply=joins / spent * ready, ravens=ravens, per_raven=area * Fraction(dict(data.effects[AURA].constants)[PER_RAVEN], 100), away_s=away, notes=(
            f"the flock is scored with {ravens} ravens, the target in its area",
            f"a rare or unique enemy is in your presence (assumption): a raven joins per {stats[FLOCK]} ms",
            f"a command takes {spent} ravens out of the flock until as many have joined again; it is used when that gives more" if ready else
            f"no command is used: it takes {spent} ravens"))
    if CASTS in stats:
        return Kind(casts=stats[CASTS], notes=(f"{count} casters take {count * stats[WARD]} spent Runic Ward, which is not checked",))
    return PLAIN
