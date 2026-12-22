"""Movement speed, travel and moving while using a skill (#370). Opt-in: `ClientScorer.score_movement`.

The rules are the client's (docs/specs/movement.md lists each with its RVA); distances are in units, ten per metre.
* Walking speed = base_speed x (1 + total / 100). total = the sum of the increases (sprinting adds its bonus to that sum) times the
  final multipliers, each step in 32-bit floats and rounded half away from zero to a whole percent.
* The armour penalties of the worn pieces add up and make one final multiplier; "Ignore all Movement Penalties from Armour" drops it.
* Moving while using a skill: the speed is multiplied by 1 + F / 100 x (1 + P / 100), F the skill's own stat, P the build's penalty
  modifiers. The multiplier moves toward its target at the skill's rate per second and back to 1 once the locked share of the
  action has passed.
* Dodge roll distance = trunc(distance x sqrt(1 + total / 100)); its time is the length of its animation
  divided by sqrt((1 + total / 100) x (1 + roll speed / 100)). Another action can replace it once its lock has ended.
* A charge (Shield Charge, Stampede, Rampage) starts with one attack time, then moves at its own base speed x (1 + total / 100).
* A blink covers its distance in its cast time.

Model choices:
1. The score is a route: a stop's target is killed, the next one is `leg_units` away. Route dps = the target's life / (time to travel
   the leg + time to kill it + time spent moving without attacking).
2. `fight_units` is a distance that has to be covered during each fight. What the skill lets the player cover while using it counts;
   the rest is walked without dealing damage.
3. A condition with an uptime below 1: the whole percent speed of each state counts for its share of the time, conditions independent of
   each other. "Killed Recently" holds for the first four seconds of a leg, which starts with a kill, and not in the fight, unless the
   scenario declares a kill rate or an uptime. Charges are those of the damage score.
4. Blink when ready and faster than walking the same distance, walking between uses at the average speed of walking the whole leg.
   Uses regained during the fight are ready at the start of the leg, at most the stored uses. Its cast time is the client's, with no
   cast speed.
5. Rolls follow each other at full length. The last one is cut when the leg ends, but not before its lock ends; the rest of a leg is
   walked when that is faster.
6. The first use of a skill starts from full speed; the average is taken once the cycle repeats.
7. A charge lands its first hit on arrival and each further one after another attack time.
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from fractions import Fraction

from ..catalog import movement as catalog
from . import uptime as uptime_module

SCHEMA = "combat.movement/1"
MODES = ("run", "sprint", "roll", "blink", "charge")
KILLED = "if you've Killed Recently"
EVASION_CAP = 75
ONLY_BASE = 25
SPIRIT_STEP, SPIRIT_CAP = 15, 40
MAX_EVENTS = 100_000


@dataclass(frozen=True)
class Scenario:
    """The declared route.

    leg_units: distance between two targets. fight_units: distance that has to be covered during each fight. life: the life of a stop's
    target; None takes the monster life of `Build.enemy_level` (monsters snapshot). mode: how the leg is travelled, "run", "sprint",
    "roll", "blink" or "charge" (the last two need skill, (effect id, level)).
    charge_hits: hits the charge lands on the target, each a use of the skill scored for this build without supports: the first when it
    arrives, each further one after another use; 0 counts the travel only. charge_delivery: a `combat.delivery.Scenario`; the hits on its primary target then replace charge_hits.
    uptime: the `combat.uptime.Scenario` of the conditions; its `stats` and `supports` (those the hit model refuses) are read here too."""

    leg_units: int
    fight_units: int = 0
    life: int | None = None
    mode: str = "run"
    skill: tuple | None = None
    charge_hits: int = 0
    charge_delivery: object = None
    uptime: uptime_module.Scenario = field(default_factory=uptime_module.Scenario)

    def __post_init__(self):
        for name, low in (("leg_units", 1), ("fight_units", 0), ("charge_hits", 0)):
            v = getattr(self, name)
            if type(v) is not int or v < low:
                raise ValueError(f"{name}: expected a whole number of at least {low}")
        if self.life is not None and (type(self.life) is not int or self.life < 1):
            raise ValueError("life: expected a positive whole number")
        if self.mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        if (self.mode in ("blink", "charge")) != (self.skill is not None):
            raise ValueError("skill, (effect id, level), goes with the modes blink and charge")
        if self.skill is not None and (len(self.skill) != 2 or type(self.skill[0]) is not str or type(self.skill[1]) is not int):
            raise ValueError("skill: (effect id, level)")
        if self.mode != "charge" and (self.charge_hits or self.charge_delivery is not None):
            raise ValueError("charge_hits and charge_delivery go with the mode charge")
        if not isinstance(self.uptime, uptime_module.Scenario):
            raise ValueError("uptime: a combat.uptime.Scenario")


def _f32(x):
    """x as a 32-bit float. A sum, product, quotient or root of 32-bit floats taken in 64 bits and rounded here is the 32-bit result."""
    return struct.unpack("<f", struct.pack("<f", x))[0]


def _whole(x):
    """The client's rounding of a 32-bit float: half a unit added away from zero, then cut."""
    return int(_f32(x + (0.5 if x >= 0 else -0.5)))


def final_percent(factors):
    """The product of the final multipliers as a whole percent change. factors: (value, unit), 1 + value / unit each, in the client's order."""
    out = 100.0
    for value, unit in factors:
        out = _f32(out * max(0.0, _f32(_f32(value + unit) / unit)))
    return _whole(_f32(out - 100))


def combine(increased, final):
    """The whole percent change of a sum of increases and the final percent."""
    return _whole(_f32(_f32(_f32(increased + 100) * max(0.0, _f32(_f32(final + 100) / 100))) - 100))


def collect(rows):
    """{role: [(source, stat, value)]} of the vocabulary stats among the raw rows (source, stat, value)."""
    out = {}
    for source, stat, value in rows:
        entry = catalog.VOCAB.get(stat)
        if entry and value:
            out.setdefault(entry[0], []).append((source, stat, value))
    return out


def conditions(got):
    """The condition phrases the build's speed stats ask for."""
    return {catalog.VOCAB[stat][1] for role in ("increased", "declared", "count") for _, stat, _ in got.get(role, ())} - {""}


def _by_stat(rows):
    """{stat: summed value}: the sources of one stat add."""
    out = {}
    for _, stat, value in rows:
        out[stat] = out.get(stat, 0) + value
    return out


def total_percent(got, weights, pools, armour_permyriad=0, sprint_pct=None):
    """(total percent, parts): the change of walking speed, averaged over the states of the conditions that hold part of the time.
    weights: {condition phrase: uptime 0..1, or the whole charge count}. pools: {"Evasion", "Spirit"}. armour_permyriad: the sum over the
    worn pieces. sprint_pct: the base sprint bonus when sprinting."""
    parts = {}
    sprint = 0 if sprint_pct is None else sprint_pct + sum(v for _, _, v in got.get("sprint", ()))
    floor = 0 if got.get("base_floor") else -100
    only = sum(v for _, _, v in got.get("only_base", ()))
    spirit = sum(v for _, _, v in got.get("spirit_only", ()))
    if only > 0 or spirit > 0:
        # Other modifiers do not apply, sprinting excepted. With both stats the client counts neither.
        own = 0
        if only > 0 and spirit <= 0:
            own = ONLY_BASE + min(EVASION_CAP - ONLY_BASE, int(pools.get("Evasion", 0) // only))
        elif spirit > 0 and only <= 0:
            own = min(SPIRIT_CAP, int(pools.get("Spirit", 0) // SPIRIT_STEP) * spirit)
        parts.update(single_modifier=own, sprint=sprint)
        return Fraction(max(floor, own + sprint)), parts
    always, sometimes = sprint, {}
    for role in ("increased", "declared", "count"):
        for _, stat, value in got.get(role, ()):
            phrase = catalog.VOCAB[stat][1]
            if not phrase:
                always += value
            elif role == "count":
                always += value * weights.get(phrase, 0)
            else:
                sometimes[phrase] = sometimes.get(phrase, 0) + value
    step = sum(v for _, _, v in got.get("evasion_step", ()))
    if step > 0:
        parts["evasion_step"] = min(EVASION_CAP, int(pools.get("Evasion", 0) // step))
        always += parts["evasion_step"]
    states = {always: Fraction(1)}  # sum of increases: share of the time
    for phrase, value in sometimes.items():
        on, new = Fraction(weights.get(phrase, 0)).limit_denominator(10 ** 9), {}
        for inc, share in states.items():
            for total, part in ((inc + value, share * on), (inc, share * (1 - on))):
                if part:
                    new[total] = new.get(total, 0) + part
        states = new
    factors = [(v, 100) for v in _by_stat(got.get("more", ())).values()]
    if armour_permyriad and not got.get("ignore_armour"):
        factors.append((armour_permyriad, 10_000))
        parts["armour_permyriad"] = armour_permyriad
    final = final_percent(factors)
    parts.update(increased=sum(inc * share for inc, share in states.items()), final=final, sprint=sprint, states=len(states))
    return sum(max(floor, combine(inc, final)) * share for inc, share in states.items()), parts


def action_multiplier(own, got, support_values, tags):
    """The target speed multiplier of a skill used while moving, clamped to 0..1. own: the skill's F. support_values: the final penalty
    percents of the supports, in the client's order (`catalog.SUPPORT_PENALTY`). tags: the skill's client types, for the penalties of Fire and Cold skills."""
    inc = sum(v for _, stat, v in got.get("penalty", ()) if catalog.VOCAB[stat][1] in ("", *tags))
    pct = combine(inc, final_percent([(v, 100) for v in (*_by_stat(got.get("penalty_more", ())).values(), *support_values)]))
    return min(Fraction(1), max(Fraction(0), 1 + Fraction(own, 100) * (1 + Fraction(pct, 100)))), pct


def average_multiplier(target, ramp_pct, lock_pct, action_s, period_s):
    """The average speed multiplier over one use once the cycle repeats. ramp_pct: change per second in percent (0: at once).
    lock_pct: the share of the action the slow lasts (None: all of it). period_s: the time between two uses."""
    target, rate = float(target), abs(ramp_pct or 0) / 100
    hold = action_s * (1.0 if lock_pct is None else min(100, max(0, lock_pct)) / 100)
    if period_s <= 0:
        raise ValueError("a use takes time")
    hold = min(hold, period_s)
    if not rate:
        return (target * hold + (period_s - hold)) / period_s

    def segment(start, goal, seconds):
        """(end value, integral) of a linear move toward goal."""
        reach = abs(goal - start) / rate
        if reach >= seconds:
            end = start + math.copysign(rate * seconds, goal - start)
            return end, (start + end) / 2 * seconds
        return goal, (start + goal) / 2 * reach + goal * (seconds - reach)

    value, area = 1.0, 0.0
    for _ in range(MAX_EVENTS):
        low, a = segment(value, target, hold)
        end, b = segment(low, 1.0, period_s - hold)
        area = a + b
        if abs(end - value) < 1e-12:
            break
        value = end
    return area / period_s


class Pace:
    """Walking speed along a leg: `fast` units per second for the first `window` seconds (a kill started the leg), `slow` after."""

    def __init__(self, fast, slow, window=0.0):
        self.fast, self.slow, self.window = float(fast), float(slow), float(window)

    def distance(self, start, seconds):
        early = max(0.0, min(self.window, start + seconds) - start)
        return self.fast * early + self.slow * (seconds - early)

    def time(self, start, units):
        early = max(0.0, self.window - start)
        if units <= self.fast * early:
            return units / self.fast
        if self.slow <= 0:
            return math.inf
        return early + (units - self.fast * early) / self.slow


def roll_time(leg, got, base_units, roll, pace, total, fresh_first, slow_total=None):
    """(seconds, detail) to cover `leg` by rolling. A roll moves at one speed for the length of its animation, and another action can
    replace it only once its lock has ended (roll: the snapshot's "dodge_roll"), so the last one takes at least that long; the rest of
    the leg is walked when that is faster. fresh_first: no roll in the last four seconds before the first one. total: the speed change
    in percent at the start of the leg; slow_total after "recently" ends (None: the same)."""
    window = 4.0 if slow_total is not None else math.inf
    flat = base_units + sum(v for _, _, v in got.get("roll_distance", ()))
    recent = sum(v for _, _, v in got.get("roll_distance_recent", ()))
    fresh = sum(v for _, _, v in got.get("roll_distance_fresh", ()))
    faster = max(0.0, 1 + sum(v for _, _, v in got.get("roll_speed", ())) / 100)
    t, left, rolls, first, walked = 0.0, float(leg), 0, None, 0.0
    while left > 0:
        v = 1 + float(total if t < window else slow_total) / 100
        root = _f32(math.sqrt(max(0.0, _f32(_f32(_f32((v - 1) * 10_000) / 10_000) + 1))))  # from the permyriad, as the client
        units = int(_f32(root * (flat + (fresh if rolls == 0 and fresh_first else recent))))
        if units <= 0 or faster <= 0 or rolls >= MAX_EVENTS:
            return math.inf, {"rolls": rolls}
        scale = 1 / 1000 / math.sqrt(v * faster)
        seconds = roll["animation_ms"] * scale
        first = first or {"units": units, "seconds": seconds}
        if left <= units:
            seconds, walk = max(roll["lock_end_ms"] * scale, seconds * left / units), pace.time(t, left)
            if walk <= seconds:
                t, walked = t + walk, left
                break
        t += seconds
        left -= units
        rolls += 1
    return t, {"rolls": rolls, "first_roll": first, "walked_units": walked}


def blink_time(leg, pace, units, cast_s, cooldown_s, stored, ready, while_active):
    """(seconds, uses) to cover `leg` with blinks, walking in between at the average speed of walking the whole leg. A blink is used when
    ready and faster than walking the distance it covers. ready: the uses regained before the leg, a fraction being the progress of the
    next. Uses come back one at a time. while_active: the cooldown also runs during the blink itself."""
    if units <= 0:
        raise ValueError("a blink covers a distance")
    speed = leg / pace.time(0.0, leg)
    stock = min(float(stored), ready)
    t, left, uses = 0.0, float(leg), 0

    def regain(seconds):
        return min(float(stored), stock + (seconds / cooldown_s if cooldown_s > 0 else stored))

    def walk(distance):
        return distance / speed if speed else math.inf

    while left > 1e-9:
        if cast_s >= walk(min(units, left)):  # walking the distance is as fast, now and for any shorter rest
            return t + walk(left), uses
        if stock >= 1 - 1e-9:
            stock -= 1
            if while_active:
                stock = regain(cast_s)
            t += cast_s
            left -= units
            uses += 1
            if uses >= MAX_EVENTS:
                raise ValueError("too many blinks in one leg")
            continue
        wait = (1 - stock) * cooldown_s
        if walk(left) <= wait:
            return t + walk(left), uses
        left -= speed * wait
        t += wait
        stock = 1.0
    return t, uses


def route(life, dps, leg_s, fight_units, fight_speed, walk_speed, arrival_damage=0):
    """The route numbers of one stop (floats). fight_speed: units per second while using the skill. walk_speed: while not using it."""
    remaining = max(0.0, float(life) - float(arrival_damage))
    if remaining and dps <= 0:
        raise ValueError("the skill deals no damage")
    fight_s = remaining / float(dps) if remaining else 0.0
    moved = min(float(fight_units), fight_speed * fight_s)
    short = fight_units - moved
    if short > 1e-12 and walk_speed <= 0:
        raise ValueError("the build cannot move")
    apart_s = short / walk_speed if short > 1e-12 else 0.0
    total = leg_s + fight_s + apart_s
    return {"route_dps": float(life) / total if total else math.inf, "stop_s": total, "leg_s": leg_s, "fight_s": fight_s,
            "moving_apart_s": apart_s, "moved_while_attacking_units": moved, "contact_share": fight_s / total if total else 1.0}


# ----- coverage -----
READER = "movement model (opt-in, score_movement)"
_BUILD = {"", "when on Low Life", "when on Full Life", KILLED, "while you have Energy Shield", "while on Full Energy Shield",
          "while Dual Wielding"}
_ACTION = ("changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving")
_ROLL = "changes the score only when the scenario travels by dodge rolls"
_SPRINT = "changes the score only when the scenario travels by sprinting"
# lexicon row names a stat gives, for the coverage count of the hit rows it leaves unapplied
ROW_NAMES = {stat: ("MovementSpeed",) for stat, (role, _, _) in catalog.VOCAB.items()
             if role in ("increased", "declared", "count", "more", "sprint", "evasion_step", "spirit_only")}
ROW_NAMES.update({"ignore_armour_movement_penalties": ("ignore_armour_movement_penalties",),
                  "movement_speed_cannot_be_reduced_below_base": ("movement_speed_cannot_be_reduced_below_base",),
                  "movement_speed_penalty_+%_while_performing_action": ("MovementSpeedPenalty",),
                  "deadeye_movement_speed_penalty_+%_final_while_performing_action": ("MovementSpeedPenalty",),
                  "movement_speed_penalty_+%_while_performing_fire_skills": ("text:movement_speed_penalty_from_using_fire_skills",),
                  "movement_speed_penalty_+%_while_performing_cold_skills": ("text:movement_speed_penalty_from_using_cold_skills",),
                  "dodge_roll_speed_+%": ("text:percent:faster_dodge_roll",)})


def claims():
    """{stat: (status, reader, reason)} of the mod and passive stats."""
    out = {}
    for stat, (role, scope, _) in catalog.VOCAB.items():
        if role == "increased" and scope in _BUILD or role in ("evasion_step", "only_base", "spirit_only", "more", "ignore_armour",
                                                                         "base_floor"):
            out[stat] = ("modeled", READER, "")
        elif scope == "while Ignited":
            out[stat] = ("partial", READER, "its uptime needs the elemental ailments snapshot, a second opt-in")
        elif role in ("increased", "declared"):
            out[stat] = ("modeled_declared", READER, "the uptime of its condition is declared by the scenario")
        elif role == "count":
            out[stat] = ("modeled_declared", READER, "the charges are Build.counts, those of the damage score")
        elif role == "sprint":
            out[stat] = ("partial", READER, _SPRINT)
        elif role.startswith("penalty"):
            out[stat] = ("partial", READER, _ACTION)
        else:
            out[stat] = ("partial", READER, _ROLL)
    return out


def travel_claims():
    """{stat: (reader, reason)} of the travel distance and speed of a travel skill, which may deal no damage itself."""
    why = "changes the score only when the scenario travels by this skill"
    return {s: (READER, why) for s in (*catalog.CHARGE, catalog.BLINK)}


def skill_claims():
    """{stat: (reader, reason)} of the stats of a skill that hits: read only in a case."""
    return {**{s: (READER, _ACTION) for s in (catalog.ACTION, catalog.RAMP, catalog.LOCK)}, **travel_claims()}


def support_claims():
    """{stat: (reader, reason)} of the support stats."""
    return {s: (READER, _ACTION) for s in catalog.SUPPORT_PENALTY}
