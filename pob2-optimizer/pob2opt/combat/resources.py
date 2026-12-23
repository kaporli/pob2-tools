"""Glory, Combo, Infusions and Darkness: generation, maximum, decay, spending (#375). Pure; the numbers come from `catalog.resources`.

How often each is available is what the model gives: uses per second of a skill that spends Glory (`glory_uses`), uses of the main skill
it takes to build Combo (`combo_uses`), the share of uses that consume an Infusion (`infusion_chain`), the Darkness an Ambushing attack
expends (`darkness_spent`). `evaluation.resource_score` puts the damage on them. The formulas are the client's (executable, RVAs in
docs/specs/resources.md); a statement marked "model choice" there is the engine's.
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from fractions import Fraction

from . import curses, uptime

TYPES = ("fire", "cold", "lightning")
RESOURCES = ("glory", "combo", "infusion", "darkness")
READER = "evaluation/resource_score.py (opt-in resources score)"

# ---- the stats the model reads, by what they do

DIFFICULTY = "difficulty_of_meeting_conditional_requirement_+%"  # raises the Glory and the Combo a skill needs
# events that give Glory equal to a percent of the monster's Power, and flat Glory in hundredths, both per monster
POWER_EVENTS = {"active_skill_generates_mp_%_glory_per_attack_hit": "attack_hit",
                "active_skill_generates_mp_%_glory_per_chaos_hit": "chaos_hit",
                "active_skill_generates_mp_%_glory_per_elemental_hit": "elemental_hit",
                "active_skill_generates_mp_%_glory_per_freeze": "freeze",
                "active_skill_generates_mp_%_glory_per_heavy_stun": "heavy_stun",
                "active_skill_generates_mp_%_glory_per_ignite": "ignite",
                "active_skill_generates_mp_%_glory_per_armour_break": "armour_break"}
HUNDREDTH_EVENTS = {"active_skill_hundred_times_generates_glory_per_ignite": "ignite",
                    "active_skill_hundred_times_generates_glory_per_shock": "shock"}
FLAT_EVENTS = {"gain_X_glory_when_an_enemy_is_killed": "kill", "gain_X_glory_when_hit_by_an_enemy": "hit_taken",
               "active_skill_generates_X_glory_per_boosted_skill_use": "boosted_use", "gain_X_glory_when_a_shade_is_created": "shade",
               "glory_skills_generate_X_glory_when_you_warcry": "warcry"}
# percent of an amount per second the scenario gives (Scenario.events holds the amount: Life, Ward, Darkness or Rage per second)
AMOUNT_EVENTS = {"active_skill_generates_%_of_life_spent_as_glory": "life_spent", "active_skill_generates_%_of_ward_spent_as_glory": "ward_spent",
                 "active_skill_generates_%_of_darkness_gained_as_glory": "darkness_gained",
                 "active_skill_generates_%_of_excess_rage_gained_as_glory": "excess_rage"}
PER_2S = ("skill_glory_gain_per_2_seconds",)
PER_2S_PRESENCE = "gain_X_glory_every_2_seconds_per_rare_unique_monster_in_presence"
PER_S_FLASK = "glory_skills_generate_x_glory_per_second_if_you_have_used_a_life_flask_recently"
PER_S_BANNER = "banners_gain_X_glory_per_second"
GENERATION = ("glory_generation_+%",)
GENERATION_BODY = "body_armour_grants_glory_generation_+%"
GENERATION_BANNER = "glory_generation_+%_for_banners"
GENERATION_TRIBUTE, TRIBUTE = "glory_generation_+%_if_you_have_at_least_100_tribute", 100
UNIQUE_FINAL = "glory_generated_from_unique_monsters_+%_final"
KEEP_GLORY = "chance_to_not_consume_glory_%"
RETAIN_GLORY, RETAINED_PCT = "chance_to_retain_40%_of_glory_on_use_%", 40
DOUBLE_GLORY = "skills_maximum_glory_is_double_required_glory"
REQUIRED_GLORY, REQUIRED_FINAL = "active_skill_requires_X_glory", "support_glory_required_+%_final"
WHILE_ACTIVE = "active_skill_can_generate_glory_even_if_an_instance_of_this_skill_is_active"
EXPIRY_GLORY = "on_banner_expiry_recover_%_of_required_glory"
PEN_PER_GLORY = "damage_penetrates_x%_of_elemental_resistances_per_glory_skill_used_in_last_6_seconds"
ATTACK_PER_GLORY, ATTACK_PER_GLORY_CAP, ATTACK_PER_GLORY_S = "%_attack_damage_per_glory_consumed_for_6_seconds_up_to_100", 60, 6

REQUIRED_COMBO = ("active_skill_required_number_of_combo_stacks", "support_combo_finisher_required_number_of_combo_stacks")
MAX_COMBO = "skill_maximum_number_of_combo_stacks"
COMBO_CHANCE, COMBO_EXTRA = "additional_combo_gain_chance_%", "additional_combo_gain_on_hit"
COMBO_FALLOFF, COMBO_ANY_HIT = "combo_falloff_speed_+%", "can_gain_combo_from_any_attack_hit"
COMBO_SHARE = "share_combo_across_weapon_sets_and_weapon_types"
COMBO_INC, COMBO_INC_CAPPED, COMBO_INC_CAP = "damage_+%_per_combo_consumed", "combo_finisher_damage_+%_up_to_40%", 40
COMBO_MORE, COMBO_MORE_PER = "support_combo_finisher_damage_+%_final", "support_culmination_damage_+%_final_per_combo_stack"

# more damage of a support that only a skill paid by a resource can have (the hit model takes none of these supports)
SUPPORT_MORE = ("support_meginord_damage_+%_final", "support_zerphis_legacy_damage_+%_final")

CONSUMES = {t: f"active_skill_consumes_a_{t}_infusion" for t in TYPES}
CANNOT_CONSUME = {t: f"cannot_consume_{t}_infusions" for t in TYPES}
CANNOT_CONSUME_ANY = "cannot_consume_infusions"
MAX_INFUSION = {t: f"maximum_{t}_infusion_stacks" for t in TYPES}
MAX_INFUSION_ALL = "additional_maximum_infusion_stacks"
INFUSION_DURATION = "infusion_duration_+%"
KEEP_INFUSION, KEEP_INFUSION_ARCHON = "chance_to_not_consume_infusion_%", "chance_to_not_consume_infusion_%_if_lost_archon_in_past_6_seconds"
MORE_INFUSED = {"arc_damage_+%_final_from_infusion_consumption": "lightning", "firestorm_damage_+%_final_if_consumed_fire_infusion": "fire"}
SPELL_CONSUMED = "spell_damage_+%_if_have_consumed_infusion_recently"
COLLECTED = {"fire_damage_+%_if_fire_infusion_collected_last_8_seconds": "fire", "cold_damage_+%_cold_infusion_collected_last_8_seconds": "cold",
             "lightning_damage_+%_if_lightning_infusion_collected_last_8_seconds": "lightning"}
# more damage while an Infusion is held: {stat: (the held type or None for any, the damage types it raises or None for all)}
HELD_MORE = {"support_infusion_inhibitor_damage_+%_final_if_you_have_infusion": (None, None),
             "support_fire_inhibitor_cold_and_lightning_damage_+%_final_if_you_have_a_fire_infusion": ("fire", ("cold", "lightning")),
             "support_cold_inhibitor_fire_and_lightning_damage_+%_final_if_you_have_a_cold_infusion": ("cold", ("fire", "lightning")),
             "support_lightning_inhibitor_fire_and_cold_damage_+%_final_if_you_have_a_lightning_infusion": ("lightning", ("fire", "cold"))}
VERISIUM_EVERY = "gain_1_verisium_infusion_every_X_seconds"
VERISIUM_GRANT = "verisium_infusion_skill_number_of_verisium_infusion_to_grant"
MANA_FLASK_INFUSION = "gain_random_infusion_on_mana_flask_use_%_chance"
SIPHON = {"infusion_remnants_%_chance_to_spawn_fire_infusion_on_igniting_an_enemy": ("ignite", "fire"),
          "infusion_remnants_%_chance_to_spawn_cold_infusion_on_freezing_an_enemy": ("freeze", "cold"),
          "infusion_remnants_%_chance_to_spawn_lightning_infusion_on_shocking_an_enemy": ("shock", "lightning")}
# what multiplies the Infusions a Remnant gives
MORE_REMNANTS = "chance_%_to_create_additional_remnant"
DUPLICATE_REMNANT = "created_remnants_have_%_chance_to_duplicate_pick_up_results"
REAPPEAR_REMNANT = "remnants_you_create_reappear_X_ms_after_being_collected"
SAME_INFUSION, OTHER_INFUSION = "additional_infusion_gain_chance_%", "chance_%_for_extra_infusion_on_infused_remnant_pickup"

MAX_DARKNESS = "maximum_darkness"
DARKNESS_REGEN, DARKNESS_REGEN_CRIT = "base_darkness_regeneration_per_minute", "skill_buff_grants_base_darkness_regeneration_per_minute_if_have_crit_recently"
DARKNESS_GAINED, DARKNESS_ON_HIT = "darkness_gained_+%", "gain_X_darkness_on_hit_with_chaos_skills"
DARKNESS_ON_STEALTH = "support_enter_shadow_gain_darkness_on_entering_stealth"
DARKNESS_COUNT = ("skills_count_as_consuming_darkness_amount_+%", "skill_buff_grants_skills_count_as_consuming_darkness_amount_+%")
DARKNESS_COUNT_FINAL = "skill_count_as_consuming_darkness_amount_+%_final"
CHAOS_PER_DARKNESS, CHAOS_PER_DARKNESS_CAP, CHAOS_PER_DARKNESS_S = "chaos_damage_+%_per_darkness_spent_in_the_past_8_seconds_up_to_30%", 30, 8

# The stat sets one use triggers, where the first set deals no damage and the client's text says what the others do: {effect: {part: how}}.
# "use": hits once per use. "disk": hits every `sand_disk_hit_frequency_ms` while the use lasts, first after one interval (0x2026330).
# "bell": hits each time a skill hits the Bell, at most `bell_hit_limit` times and once per `bell_shockwave_cooldown_ms` (0x1db5920).
USE_SETS = {"TempestBellPlayer": {2: "use", 3: "bell"}, "SandblastPlayer": {2: "disk"}}
DISK_MS, BELL_LIMIT, BELL_MS = "sand_disk_hit_frequency_ms", "bell_hit_limit", "bell_shockwave_cooldown_ms"

GENERATORS = {**POWER_EVENTS, **HUNDREDTH_EVENTS, **FLAT_EVENTS, **AMOUNT_EVENTS}
GLORY_STATS = (DIFFICULTY, *GENERATORS, *PER_2S, PER_2S_PRESENCE, PER_S_FLASK, PER_S_BANNER, *GENERATION, GENERATION_BODY, GENERATION_BANNER,
               GENERATION_TRIBUTE,
               UNIQUE_FINAL, KEEP_GLORY, RETAIN_GLORY, DOUBLE_GLORY, REQUIRED_GLORY, REQUIRED_FINAL, WHILE_ACTIVE, EXPIRY_GLORY,
               PEN_PER_GLORY, ATTACK_PER_GLORY, *SUPPORT_MORE)
COMBO_STATS = (*REQUIRED_COMBO, MAX_COMBO, COMBO_CHANCE, COMBO_EXTRA, COMBO_FALLOFF, COMBO_ANY_HIT, COMBO_SHARE, COMBO_INC,
               COMBO_INC_CAPPED, COMBO_MORE, COMBO_MORE_PER)
INFUSION_STATS = (*CONSUMES.values(), *CANNOT_CONSUME.values(), CANNOT_CONSUME_ANY, *MAX_INFUSION.values(), MAX_INFUSION_ALL,
                  INFUSION_DURATION, KEEP_INFUSION, KEEP_INFUSION_ARCHON, *MORE_INFUSED, SPELL_CONSUMED, *COLLECTED, *HELD_MORE,
                  VERISIUM_EVERY, VERISIUM_GRANT, MANA_FLASK_INFUSION, *SIPHON, MORE_REMNANTS, DUPLICATE_REMNANT, REAPPEAR_REMNANT,
                  SAME_INFUSION, OTHER_INFUSION)
DARKNESS_STATS = (MAX_DARKNESS, DARKNESS_REGEN, DARKNESS_REGEN_CRIT, DARKNESS_GAINED, DARKNESS_ON_HIT, DARKNESS_ON_STEALTH,
                  *DARKNESS_COUNT, DARKNESS_COUNT_FINAL, CHAOS_PER_DARKNESS)
VOCAB = {**dict.fromkeys(GLORY_STATS, "glory"), **dict.fromkeys(COMBO_STATS, "combo"), **dict.fromkeys(INFUSION_STATS, "infusion"),
         **dict.fromkeys(DARKNESS_STATS, "darkness")}


@dataclass(frozen=True)
class Use:
    """A skill beside the build's own: a client effect id, its gem level, its supports ((effect id, level), ...) and the stat set part (None:
    the sets one use triggers).
    use_s: seconds one use takes when the hit model has no time for it (a banner); None reads the client's use time."""

    skill: str
    level: int
    supports: tuple = ()
    part: int | None = None
    use_s: float | None = None


@dataclass(frozen=True)
class Source:
    """A skill that gives Infusions. infusion: its type ("verisium" too). uses_per_s: None uses it as often as the client's cooldown (or,
    with none, its duration) allows. supports: ((effect id, level), ...) on it."""

    skill: str
    level: int
    infusion: str
    uses_per_s: float | None = None
    supports: tuple = ()


@dataclass(frozen=True)
class Scenario:
    """What the build and the client do not state. Every value given here is reported as declared.

    resource: "glory", "combo", "infusion" or "darkness". spender: the skill the resource pays for (glory, combo). supports: supports on
    the build's own skill that the hit model does not take. rarity: the target's (Monster Power). monsters: how many monsters each use of
    the main skill hits. events: {name: per second} for what no model derives (kill, hit_taken, warcry, ...; an amount per second for
    life_spent, ward_spent, excess_rage, darkness_gained; bell_hit: hits on your Tempest Bell), which replace a derived rate of the same name. stats: extra (source, stat,
    value) rows. persistent: ((effect id, level), ...) persistent skills whose resource stats hold (Grim Bargain).
    glory: rares_in_presence. combo: stacks spent per use (None: the best count), other_weapon_set: the spender is bound to the other set.
    infusion: sources (`Source` values), pickup: share of the Remnants collected, lost_archon_uptime: share of time within 6 seconds of
    losing an Archon. darkness: ambush_share: share of the uses that are Ambushing attacks.
    always_spend: use the spender whenever it can be used; without it a use that costs more dps than it gives is not made."""

    resource: str
    spender: Use | None = None
    supports: tuple = ()
    rarity: str = "Unique"
    monsters: int = 1
    events: dict = field(default_factory=dict)
    stats: tuple = ()
    persistent: tuple = ()
    enemy_level: int | None = None
    rares_in_presence: int = 0
    stacks: int | None = None
    other_weapon_set: bool = False
    sources: tuple = ()
    pickup: float = 1.0
    lost_archon_uptime: float = 0.0
    ambush_share: float = 1.0
    always_spend: bool = False


def _number(name, x, low=0.0, high=float("inf")):
    if isinstance(x, bool) or not isinstance(x, (int, float, Fraction)) or not low <= x <= high or x == float("inf"):
        raise ValueError(f"{name}: expected a number from {low:g} to {high:g}")


def check(scenario):
    """Refuse a scenario that names nothing the model can use."""
    if not isinstance(scenario, Scenario):
        raise TypeError("expected a combat.resources.Scenario")
    if scenario.resource not in RESOURCES:
        raise ValueError(f"resource: one of {', '.join(RESOURCES)}")
    if scenario.resource in ("glory", "combo") and not isinstance(scenario.spender, Use):
        raise ValueError(f"{scenario.resource}: name the skill that spends it (spender)")
    if scenario.spender is not None and scenario.spender.use_s is not None:
        _number("spender.use_s", scenario.spender.use_s)
        if not scenario.spender.use_s > 0:
            raise ValueError("spender.use_s: a use needs a time above 0 seconds")
    if scenario.rarity not in ("Normal", "Magic", "Rare", "Unique"):
        raise ValueError("rarity: Normal, Magic, Rare or Unique")
    if type(scenario.monsters) is not int or scenario.monsters < 1:
        raise ValueError("monsters: expected an integer from 1")
    for name, v in scenario.events.items():
        _number(f"events[{name!r}]", v)
    if type(scenario.rares_in_presence) is not int or scenario.rares_in_presence < 0:
        raise ValueError("rares_in_presence: expected an integer from 0")
    for name in ("pickup", "lost_archon_uptime", "ambush_share"):
        _number(name, getattr(scenario, name), 0.0, 1.0)
    if scenario.stacks is not None and (type(scenario.stacks) is not int or scenario.stacks < 1):
        raise ValueError("stacks: expected an integer from 1")


def set_hits(how, lasts_s, stats, every_s=None, bell_hits_per_s=0):
    """Hits of one stat set per use. lasts_s: how long the use lasts; every_s: time between two uses, when a new one replaces the last."""
    if how == "use":
        return Fraction(1)
    if how == "disk":
        return Fraction(math.floor(Fraction(lasts_s) * 1000 / stats[DISK_MS]))
    stands = Fraction(lasts_s) if every_s is None else min(Fraction(lasts_s), Fraction(every_s))
    return min(Fraction(stats[BELL_LIMIT]), stands * min(Fraction(bell_hits_per_s).limit_denominator(10 ** 6), Fraction(1000, stats[BELL_MS])))


def half_away(x):
    """Round half away from zero, as the client rounds these amounts."""
    x = Fraction(x)
    return int(x + Fraction(1, 2)) if x >= 0 else -int(-x + Fraction(1, 2))


def _pct(total):
    return Fraction(max(100 + total, 0), 100)


# ---------------------------------------------------------------- Glory

def glory_required(base, difficulty=0, final=()):
    """The Glory one use needs: truncated after the difficulty and the supports' final percents."""
    x = Fraction(base) * _pct(difficulty)
    for f in final:
        x *= _pct(f)
    return int(x)


def glory_gain(hundredths, generation):
    """Glory of one event: hundredths x (100 + generation) / 100, rounded to a hundredth."""
    return Fraction(half_away(Fraction(hundredths) * _pct(generation)), 100)


def gated_interval(trial_s, p, gate_s):
    """Mean seconds between counted events when a trial every `trial_s` seconds succeeds with chance p and an event within `gate_s` of the
    last counted one does not count: the first trial that is late enough, then a wait for a success. None: no event ever."""
    trial_s, p, gate_s = Fraction(trial_s), Fraction(p), Fraction(gate_s)
    if p <= 0:
        return None
    first = max(1, math.ceil(gate_s / trial_s))
    return trial_s * (first - 1 + 1 / min(p, Fraction(1)))


@dataclass(frozen=True)
class Income:
    """One source of Glory: `amount` every `every_s` seconds. clock: "main" only runs while the main skill is used, "wall" always."""

    name: str
    amount: Fraction
    every_s: Fraction
    clock: str = "main"
    basis: str = ""


def _poisson(mean):
    """[P(n events)] of a Poisson count, cut where less than 1e-12 is left."""
    p, out, left = math.exp(-mean), [], 1.0
    while left > 1e-12 and len(out) < 10000:
        out.append(p)
        left -= p
        p *= mean / len(out)
    return out


GLORY_STEPS = 100  # steps of the chain up to the cost; a gain between two steps is split over both


def glory_uses(required, incomes, use_s, *, idle_after_s, idle_loss_per_s, maximum=None, keep=0, retain=0, retained=Fraction(RETAINED_PCT, 100),
               active_s=0, gain_while_active=False, every_s=0, expiry_refund=0):
    """{"uses_per_s", "glory_per_s"} of a skill used as soon as it can be: a Markov chain over the Glory held at the start of a use.

    Gains come at random at the mean rate of their source; a "main" source stands still while the skill is used. A use costs `required`:
    with chance `keep` nothing, else with chance `retain` all but the `retained` share, else all of it. every_s: least time between two
    uses. active_s: how long a use lasts; a skill gains nothing until then, unless `gain_while_active`. expiry_refund: Glory given back
    when it ends. The loss after `idle_after_s` without a gain is taken while waiting for Glory, not inside a cooldown."""
    maximum = required if maximum is None else maximum
    if type(required) is not int or required <= 0:
        raise ValueError("the skill needs no Glory")
    use, active = float(use_s), float(active_s)
    if not 0 < use < math.inf:
        raise ValueError("a use needs a time above 0 seconds")
    lock = max(use, float(every_s), use + active if expiry_refund else 0.0)
    keep, retain = (min(1.0, max(0.0, float(x))) for x in (keep, retain))
    need = required * max(1, GLORY_STEPS // required) if required < GLORY_STEPS else GLORY_STEPS
    grid = need / required  # steps per point of Glory
    top = max(need, round(float(maximum) * grid))
    sources = [(i.clock == "main", 1 / float(i.every_s), *divmod(float(i.amount) * grid, 1)) for i in incomes if i.amount > 0]
    wall, both = [s for s in sources if not s[0]], sources
    total = sum(s[1] for s in both)
    out = {"glory_per_s": sum(float(i.amount) / float(i.every_s) for i in incomes)}
    if not total:
        return {**out, "uses_per_s": 1 / lock if keep >= 1 else 0.0}

    def gain(v, which):
        """The distribution after one gain of the sources `which`."""
        rate, new = sum(s[1] for s in which), [0.0] * (top + 1)
        for g, mass in enumerate(v):
            if mass:
                for _, r, whole, part in which:
                    new[min(top, g + int(whole))] += mass * r / rate * (1 - part)
                    if part:
                        new[min(top, g + int(whole) + 1)] += mass * r / rate * part
        return new

    def during(v, which, seconds):
        rate = sum(s[1] for s in which) * seconds
        if rate <= 0:
            return v
        new = [0.0] * (top + 1)
        for p in _poisson(rate):
            new = [a + p * b for a, b in zip(new, v)]
            v = gain(v, which)
        return new

    def losses(after):
        """[P(j steps lost)] while waiting for one gain, when the first `after` seconds lose nothing."""
        loss = float(idle_loss_per_s) * grid
        if not loss or total * after > 12:
            return [1.0]
        above = [1.0] + [math.exp(-total * (after + (j - 0.5) / loss)) for j in range(1, need + 1)] + [0.0]
        return [a - b for a, b in zip(above, above[1:])]

    def one_gain(table):
        """rows[g] = {steps held after waiting for one gain from g}: probability."""
        rows = []
        for g in range(need):
            row = {}
            for lost, p in enumerate(table):
                if p > 1e-13:
                    for _, r, whole, part in both:
                        for add, share in ((int(whole), 1 - part), (int(whole) + 1, part)):
                            if share:
                                to = min(top, max(0, g - lost) + add)
                                row[to] = row.get(to, 0.0) + p * r / total * share
            rows.append(row)
        return rows
    # From g steps: mean seconds until the cost is held, then the chance to hold need, need + 1, ... steps at that moment
    width, later = 2 + top - need, one_gain(losses(float(idle_after_s)))
    lines = []
    for g, row in enumerate(later):
        line = [0.0] * width
        line[0] = 1 / total
        for to, p in row.items():
            if to >= need:
                line[1 + to - need] += p
        lines.append(line)
    below = [{to: p for to, p in row.items() if to < need} for row in later]
    if all(to >= g for g, row in enumerate(below) for to in row):  # nothing is lost: from the top down
        for g in range(need - 1, -1, -1):
            stay = 1 - below[g].pop(g, 0.0)
            for to, p in below[g].items():
                lines[g] = [a + p * b for a, b in zip(lines[g], lines[to])]
            lines[g] = [x / stay for x in lines[g]]
    else:
        square = [[(n == g) - below[g].get(n, 0.0) for n in range(need)] for g in range(need)]
        for c in range(need - 1, -1, -1):  # diagonally dominant: no pivoting
            pivot = square[c][c]
            if pivot < 1e-12:
                return {**out, "uses_per_s": 0.0}
            for g in range(c):
                f = square[g][c] / pivot
                if f:
                    square[g] = [a - f * b for a, b in zip(square[g][:c], square[c])]
                    lines[g] = [a - f * b for a, b in zip(lines[g], lines[c])]
        for g in range(need):
            for n in range(g):
                f = square[g][n]
                if f:
                    lines[g] = [a - f * b for a, b in zip(lines[g], lines[n])]
            lines[g] = [x / square[g][g] for x in lines[g]]
    first = one_gain(losses(max(0.0, float(idle_after_s) - (use + active)))) if active and not gain_while_active else later

    def wait(v):
        """(mean seconds, distribution) from a distribution below the cost until the cost is held."""
        seconds, done = 0.0, [0.0] * (top + 1)
        for g, mass in enumerate(v):
            if mass:
                seconds += mass / total
                for to, p in first[g].items():
                    if to >= need:
                        done[to] += mass * p
                    else:
                        seconds += mass * p * lines[to][0]
                        for n, x in enumerate(lines[to][1:]):
                            done[need + n] += mass * p * x
        return seconds, done

    blocked = use + active if active and not gain_while_active else 0.0

    def step(start):
        """(mean seconds until the next use, distribution over its Glory) from a use at `start` steps."""
        v = [0.0] * (top + 1)
        v[start] += keep
        v[start - round(need * (1 - float(retained)))] += (1 - keep) * retain
        v[start - need] += (1 - keep) * (1 - retain)
        if not blocked:
            v = during(during(v, wall, use), both, lock - use)
        elif lock > blocked:
            v = during(v, both, lock - blocked)
        if expiry_refund:
            v = _shift(v, float(expiry_refund) * grid, top)
        ready, low = v[need:], v[:need]
        mass = sum(low)
        if mass < 1e-13:
            return lock, ready
        gone = max(0.0, blocked - float(idle_after_s)) * float(idle_loss_per_s) * grid
        seconds, done = wait(_shift(low, -gone, need - 1) if gone else low)
        return lock + (max(lock, blocked) - lock) * mass + seconds, [a + b for a, b in zip(ready, done[need:])]
    # Only what the first use, from no Glory, can lead to: gains of one size can keep apart states that never meet
    start = [0.0] * (width - 1)
    for to, p in later[0].items():
        for n, x in enumerate(lines[to][1:] if to < need else [float(to - need == n) for n in range(width - 1)]):
            start[n] += p * x
    chain, todo = {}, [n for n, p in enumerate(start) if p > 1e-12]
    while todo:
        n = todo.pop()
        if n not in chain:
            seconds, row = step(need + n)
            chain[n] = (seconds, [p / sum(row) for p in row])
            todo += [to for to, p in enumerate(row) if p > 1e-12 and to not in chain]
    states = sorted(chain)
    rows = [[chain[n][1][to] for to in states] for n in states]
    rows = [[p / sum(row) for p in row] for row in rows]
    try:
        at = _solve(rows)
    except ValueError:  # several ends: the long run from the first use, by a chain that stays put half the time
        at = [start[n] for n in states]
        for _ in range(4000):
            new = [0.0] * len(states)
            for mass, row in zip(at, rows):
                if mass > 1e-15:
                    new = [a + mass * p for a, p in zip(new, row)]
            at, old = [(a + b) / 2 for a, b in zip(at, new)], at
            if sum(abs(a - b) for a, b in zip(at, old)) < 1e-9:
                break
        at = [a / sum(at) for a in at]
    return {**out, "uses_per_s": 1 / sum(a * chain[n][0] for a, n in zip(at, states))}


def _shift(v, by, top):
    """A distribution moved by `by` steps, held between 0 and `top`; a part of a step is split over two."""
    low = math.floor(by)
    out = [0.0] * (top + 1)
    for add, share in ((low, 1 - (by - low)), (low + 1, by - low)):
        if share:
            for g, mass in enumerate(v):
                if mass:
                    out[min(top, max(0, g + add))] += mass * share
    return out


def best_rate(value, most, breaks=()):
    """(rate, value) of the best rate from 0 to `most` for a value that is a parabola between the breaks: a use that costs more than it
    gives is not made, and more Glory never lowers the score."""
    points = sorted({Fraction(0), Fraction(most), *(Fraction(b) for b in breaks if 0 < b < most)})
    tries = list(points)
    for a, b in zip(points, points[1:]):
        fa, fm, fb = (Fraction(value(x)) for x in (a, (a + b) / 2, b))
        curve = fa - 2 * fm + fb
        if curve < 0:
            x = (a + b) / 2 + (fa - fb) * (b - a) / (4 * curve)
            if a < x < b:
                tries.append(x)
    return max(((x, value(x)) for x in tries), key=lambda p: (p[1], -p[0]))


# ---------------------------------------------------------------- Combo

def effect_duration_ms(base_ms, rows=(), types=(), counts=None):
    """(milliseconds a use of a skill lasts, rows read) by the same general rule."""
    extra, fixed, increase, final, used = curses.skill_duration(rows, types, counts)
    base = base_ms + extra
    return (base if fixed else half_away(base * _pct(increase) * _pct(final))), used


def combo_delay_ms(base_ms, rows=(), types=(), counts=None):
    """Milliseconds without a gain until the Combo is lost (0x27c0570): the skill effect duration of the skill that holds the Combo (the
    rule of `combat.curses`) with the falloff speed taken off its increases. rows: [(source, stat, value)]; the rows read are returned too."""
    extra, fixed, increase, final, used = curses.skill_duration(rows, types, counts)
    base = max(1, base_ms + extra)
    if fixed:
        return base, used
    falloff, got = curses.total(rows, (COMBO_FALLOFF,))
    return half_away(base * _pct(increase - falloff) * _pct(final)), used + got


def combo_gain(chance, extra):
    """{Combo of one gain: probability}: 1, plus `extra`, plus 1 more with `chance` percent."""
    p = Fraction(min(max(chance, 0), 100), 100)
    return {n: q for n, q in ((1 + extra, 1 - p), (2 + extra, p)) if q}


def combo_uses(stacks, p, gain, use_s, delay_s):
    """Mean uses of the main skill until `stacks` Combo are held, from none. Each use lands with chance p; when no use lands for longer
    than `delay_s` the Combo is lost. None: never (a use takes longer than the delay)."""
    p = Fraction(p)
    if p <= 0:
        return None
    tries = int(Fraction(delay_s) / Fraction(use_s))  # uses that can still land in time after a gain
    reach = 1 - (1 - p) ** tries
    wait = reach / p  # mean uses until the next gain or the loss
    # E[s] = a[s] + b[s] * E[0]
    a, b = [Fraction(0)] * (stacks + 1), [Fraction(0)] * (stacks + 1)
    for s in range(stacks - 1, 0, -1):
        a[s] = wait + reach * sum(q * a[min(stacks, s + n)] for n, q in gain.items())
        b[s] = 1 - reach + reach * sum(q * b[min(stacks, s + n)] for n, q in gain.items())
    first = 1 / p + sum(q * a[min(stacks, n)] for n, q in gain.items())
    back = sum(q * b[min(stacks, n)] for n, q in gain.items())
    return None if back >= 1 else first / (1 - back)


# ---------------------------------------------------------------- Infusions

def infusion_maximum(base, extra, extra_all):
    return max(0, base + extra + extra_all)


def _pairs(stream, mean, count):
    """Generator pairs of `mean` gains of `count` per event of a stream: whole ones, and one more with the chance that is left."""
    whole, rest = divmod(Fraction(mean).limit_denominator(10 ** 6), 1)
    return [(stream, 1.0, count)] * int(whole) + ([(stream, float(rest), count)] if rest else [])


def _solve(rows):
    """The stationary distribution of a Markov chain (Gaussian elimination with pivoting)."""
    n = len(rows)
    a = [[rows[i][j] - (1.0 if i == j else 0.0) for i in range(n)] + [0.0] for j in range(n)]
    a[-1] = [1.0] * (n + 1)
    for c in range(n):
        piv = max(range(c, n), key=lambda q: abs(a[q][c]))
        if abs(a[piv][c]) < 1e-14:
            raise ValueError("the chain has no unique stationary distribution")
        a[c], a[piv] = a[piv], a[c]
        a[c] = [x / a[c][c] for x in a[c]]
        for q in range(n):
            if q != c and a[q][c]:
                f = a[q][c]
                a[q] = [x - f * y for x, y in zip(a[q], a[c])]
    return [min(1.0, max(0.0, a[i][n])) for i in range(n)]


def _served(held, spare):
    """[(probability, types served by a Verisium Infusion)]: each type without an Infusion of its own takes one Verisium Infusion, in
    random order while they last (0x1ce0070)."""
    missing = [n for n, k in enumerate(held) if not k]
    if spare >= len(missing):
        return [(1.0, tuple(missing))]
    picks = list(itertools.combinations(missing, spare))
    return [(1.0 / len(picks), p) for p in picks]


def infusion_chain(maxima, verisium_maximum, own, verisium, use_s, duration_s, keep):
    """What a use finds to consume. maxima, own: {type: maximum}, {type: generator pairs} (`combat.uptime` streams) of every type the skill
    consumes. A use takes one Infusion per type, its own or else a Verisium one, and each is left with chance `keep`. Then the use time
    passes: each Infusion ages (it lasts duration_s) and the sources add theirs, up to the maximum.

    A dict: uses ({types consumed: probability}), share ({type: uses that consume one}), mean, mean_verisium (held at a use)."""
    types, use_s, duration_s, keep = list(maxima), float(use_s), float(duration_s), float(keep)
    if use_s <= 0:
        raise ValueError("a use needs a time above 0 seconds")
    if duration_s <= 0 or not types:
        return {"uses": {(): 1.0}, "share": dict.fromkeys(types, 0.0), "mean": dict.fromkeys(types, 0.0), "mean_verisium": 0.0}
    survive, thin = max(0.0, 1.0 - use_s / duration_s), min(1.0, duration_s / use_s)
    caps = [*maxima.values(), verisium_maximum]
    moves = []  # per axis: moves[a][n] = distribution after the use time from n left
    for pairs, cap in zip((*(own[t] for t in types), verisium), caps):
        pmf = uptime.events_pmf(pairs, 1, use_s, cap) if pairs else [1.0] + [0.0] * cap
        aged = [0.0] * (cap + 1)
        for g, x in enumerate(pmf):
            for r, y in enumerate(uptime._binomial(g, thin)):
                aged[r] += x * y
        moves.append([uptime._convolve_capped(uptime._binomial(n, survive) + [0.0] * (cap - n), aged, cap) for n in range(cap + 1)])
    sizes = [c + 1 for c in caps]
    strides = [math.prod(sizes[a + 1:]) for a in range(len(sizes))]
    states = list(itertools.product(*(range(s) for s in sizes)))
    spent = []  # per state: [(probability, state left)], what it served
    for state in states:
        rows = []
        for p, by_verisium in _served(state[:-1], state[-1]):
            takes = [a for a in range(len(types)) if state[a]]
            options = [(p, state)]
            for a in (*takes, *([len(types)] * len(by_verisium))):
                options = [(q * w, tuple(k - (n == a and lose) for n, k in enumerate(s))) for q, s in options
                           for w, lose in ((keep, 0), (1.0 - keep, 1)) if w]
            rows.append((p, tuple(sorted(types[a] for a in (*takes, *by_verisium))), options))
        spent.append(rows)
    index = {s: n for n, s in enumerate(states)}
    flow = [[(index[s], q) for _, _, options in rows for q, s in options] for rows in spent]

    def after(pi):
        v = [0.0] * len(states)
        for n, mass in enumerate(pi):
            if mass:
                for to, q in flow[n]:
                    v[to] += mass * q
        for a, move in enumerate(moves):
            new = [0.0] * len(states)
            for n, mass in enumerate(v):
                if mass > 1e-18:
                    k = states[n][a]
                    base = n - k * strides[a]
                    for to, q in enumerate(move[k]):
                        if q:
                            new[base + to * strides[a]] += mass * q
            v = new
        return v
    if len(states) <= 64:
        rows = []
        for n in range(len(states)):
            unit = [0.0] * len(states)
            unit[n] = 1.0
            rows.append(after(unit))
        pi = _solve(rows)
    else:
        pi = [1.0] + [0.0] * (len(states) - 1)
        for _ in range(20000):
            new = after(pi)
            far = sum(abs(a - b) for a, b in zip(pi, new))
            pi = new
            if far < 1e-9:
                break
        else:
            raise ValueError("the Infusion chain does not settle")
    uses = {}
    for mass, rows in zip(pi, spent):
        for p, served, _ in rows:
            uses[served] = uses.get(served, 0.0) + mass * p
    return {"uses": uses, "share": {t: sum(p for s, p in uses.items() if t in s) for t in types},
            "mean": {t: sum(p * s[a] for s, p in zip(states, pi)) for a, t in enumerate(types)},
            "mean_verisium": sum(p * s[-1] for s, p in zip(states, pi))}


# ---------------------------------------------------------------- Darkness

def darkness_income(regen_per_minute, gains_per_s, gained_inc):
    """Darkness per second: the regeneration and the gains. The increase applies to the gains and the regeneration alike (model choice)."""
    return (Fraction(regen_per_minute) / 60 + Fraction(gains_per_s)) * _pct(gained_inc)


def darkness_spent(income, interval_s, maximum):
    """What an Ambushing attack expends when one is made every `interval_s` seconds."""
    return min(Fraction(maximum), Fraction(income) * Fraction(interval_s))


def spent_recently(per, expended, interval_s):
    """((percent, share) for the Ambushing attacks, (percent, share) for the other uses) of the chaos damage per Darkness spent in the past
    8 seconds. Ambushes further apart than that find nothing spent: only the uses after them have it, for 8 seconds."""
    interval, window = Fraction(interval_s), CHAOS_PER_DARKNESS_S
    near = interval <= window
    pct = int(min(CHAOS_PER_DARKNESS_CAP, per * Fraction(expended) * (window / interval if near else 1)))
    return ((pct, Fraction(1)), (pct, Fraction(1))) if near else ((0, Fraction(0)), (pct, window / interval))


def darkness_more(expended, per_darkness, count_inc=0, count_final=()):
    """Percent more damage of an attack that expends that Darkness."""
    x = Fraction(expended) * _pct(count_inc)
    for f in count_final:
        x *= _pct(f)
    return max(0, x) * per_darkness


# ---------------------------------------------------------------- coverage

_DECLARED = "read as a number, at a rate the scenario declares: {}"
# What is still missing for the whole of a resource. A stat goes to modeled when the last skill named here is scored.
_GLORY = ("read for the Glory skills whose own hit is scored; missing: Skyfall, Spear of Solaris, Starborn Onslaught, Mounted Charge and Nightmare "
          "(refused by the hit model), what Defiance and Dread Banner do, and what Eclipse, Ancestral Cry, Apocalypse, Archon of Chayula, "
          "Shock and Awe and Walking Calamity do")
_COMBO = "read for the finishers and Tempest Bell; missing: Mantra of Destruction, which spends Combo for a buff"
_INFUSION = ("read for the skills that consume Infusions and are scored; missing: Comet, Spark, Ball Lightning, Frost Wall, Frost Darts, Ember "
             "Fusillade, Incinerate and Skyfall (refused by the hit model)")
_DARKNESS = "read for the Darkness Ambushing attacks expend; missing: the other skills that spend Darkness (Cloak of Darkness, Nightmare)"
_BANNER = ("read for how often a banner can be placed (glory_rate, score_banner): changes the dps with 1 of 3 banners (War Banner), the buffs of "
           "Defiance and Dread Banner hold no dps")
_TIME_ONLY = "the score holds the time of its uses when the scenario asks for them, not what the skill does"
_CONSUMES_ONLY = "the consumption is scored for the bonuses that ask for it, not what the Infusion does to this skill"
_REMNANTS = "read for the Remnants that give Infusions only (Life, Mana and Ward Remnants are not modelled here)"
_PARTIAL = {
    **dict.fromkeys(GLORY_STATS, _GLORY), **dict.fromkeys(COMBO_STATS, _COMBO), **dict.fromkeys(INFUSION_STATS, _INFUSION),
    **dict.fromkeys(DARKNESS_STATS, _DARKNESS),
    **{s: _DECLARED.format(e.replace("_", " ")) for s, e in {**FLAT_EVENTS, **AMOUNT_EVENTS}.items() if e != "hit_taken"},
    "active_skill_generates_mp_%_glory_per_armour_break": _DECLARED.format("armour break"),
    PER_2S_PRESENCE: _DECLARED.format("rare and unique monsters in your Presence"), PER_S_FLASK: _DECLARED.format("Life Flask uses"),
    GENERATION_TRIBUTE: _DECLARED.format("tribute"),
    PER_S_BANNER: _BANNER, GENERATION_BANNER: _BANNER, EXPIRY_GLORY: _BANNER, WHILE_ACTIVE: _BANNER,
    COMBO_ANY_HIT: "a flag: it lets an attack that is not a Strike build Combo and holds no number",
    COMBO_SHARE: "a flag: it only matters for a spender the scenario puts in the other weapon set",
    SPELL_CONSUMED: "read when the main skill itself consumes the Infusions; missing: Infusions another skill consumes",
    KEEP_INFUSION_ARCHON: _DECLARED.format("share of time after losing an Archon"),
    MANA_FLASK_INFUSION: _DECLARED.format("Mana Flask uses"),
    MORE_REMNANTS: _REMNANTS, DUPLICATE_REMNANT: _REMNANTS, REAPPEAR_REMNANT: _REMNANTS,
    DARKNESS_COUNT_FINAL: "read, but not the Darkness cost of the support that has it",
    DARKNESS_ON_STEALTH: _DECLARED.format("times you enter Stealth"),
}
# Stats of a spender's or a consumer's own damage, or of the damage of any main skill: nothing they apply to is left out for the resource
_MODELED = (REQUIRED_COMBO[1], MAX_COMBO, COMBO_MORE, COMBO_MORE_PER, COMBO_INC, COMBO_INC_CAPPED, *SUPPORT_MORE, *MORE_INFUSED, *COLLECTED,
            *HELD_MORE)
for _s in _MODELED:
    del _PARTIAL[_s]
# Read when a scenario declares it, claimed nowhere: the one mod that has it is not in the gear catalog
UNCLAIMED = (DARKNESS_ON_HIT,)
# Skills the scorer was run with on the client (scripts/check_resources.py). Any other skill holding these stats stays open.
# The skill's own damage is in the score:
SPENDERS = ("HammerOfTheGodsPlayer", "RainOfSteelPlayer", "SandblastPlayer", "TempestBellPlayer")
BANNERS = ("DefianceBannerPlayer", "DreadBannerPlayer", "WarBannerPlayer")  # only how often one can be placed
# Scored, but the hit model reads nothing the skill does: the score holds only the time its uses take, when they are asked for
TIME_ONLY = ("AncestralCryPlayer", "ApocalypsePlayer", "ArchonOfChayulaPlayer", "EclipsePlayer", "ShockAndAwePlayer", "WalkingCalamityPlayer")
CONSUMERS = ("ArcPlayer", "FirestormPlayer", "LightningTendrilsPlayer")
# Consumption is scored for the bonuses that ask for it, not what the Infusion does to the skill itself
CONSUMES_ONLY = ("ArohonguiBloodMoonPlayer", "CandlemakersIncineratePlayer", "FireballPlayer", "FlameWallPlayer", "IceNovaPlayer",
                 "ShardOfWinterPlayer")
SOURCES = {"SiphonElementsPlayer": tuple(SIPHON), "PoweredByVerisiumPlayer": (VERISIUM_GRANT,)}
UNREACHED_SUPPORTS = ("SupportConcealPlayer",)  # supports a skill that grants Stealth: a scenario has no place for one
PERSISTENT = {"GrimBargainPlayer": (DARKNESS_REGEN_CRIT, DARKNESS_COUNT[1])}


def claims():
    """{stat id: reader} of the mod, passive and support stats a scoring path reads as a number that changes the dps."""
    return {s: READER for s in _MODELED}


def partial_claims():
    """{stat id: (reader, reason)}: read, but not for every build that has the stat."""
    return {s: (READER, why) for s, why in _PARTIAL.items() if s not in UNCLAIMED}


def skill_claims():
    """{effect id: {stat id: (status, reader, reason)}} of the skills whose own resource stats the score was run with."""
    spend = {REQUIRED_GLORY, REQUIRED_COMBO[0], UNIQUE_FINAL, WHILE_ACTIVE, *POWER_EVENTS, *HUNDREDTH_EVENTS, *AMOUNT_EVENTS}
    out = {}
    for skills, stats, why in ((SPENDERS, spend, ""), (TIME_ONLY, spend, _TIME_ONLY), (BANNERS, spend, _BANNER), (CONSUMERS, {*CONSUMES.values(), *MORE_INFUSED}, ""),
                               (CONSUMES_ONLY, CONSUMES.values(), _CONSUMES_ONLY)):
        for skill in skills:
            out.setdefault(skill, {}).update(dict.fromkeys(stats, why))
    for t in ("cold", "lightning"):  # the more damage of Firestorm asks for a Fire Infusion, the other two swap its stat set
        out["FirestormPlayer"][CONSUMES[t]] = _CONSUMES_ONLY
    for table in (SOURCES, PERSISTENT):  # what they give goes to other skills
        for skill, stats in table.items():
            out.setdefault(skill, {}).update({s: _PARTIAL[s] for s in stats})
    return {skill: {s: ("partial", READER, why) if why else ("modeled", READER, "") for s, why in stats.items()}
            for skill, stats in out.items()}
