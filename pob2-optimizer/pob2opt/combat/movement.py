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
* A leap lasts its attack time plus an added time that grows with the distance, over the attack speed, and at least its minimum use time.
* Action speed scales walking and the speed at which every action plays, not cooldowns (`combat.action_speed`).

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
   Leaps are used the same way, each as far as it goes.
5. Rolls follow each other at full length. The last one is cut when the leg ends, but not before its lock ends; the rest of a leg is
   walked when that is faster.
6. The first use of a skill starts from full speed; the average is taken once the cycle repeats.
7. A charge or a leap lands its first hit on arrival and each further one after another attack time.
8. The mode "best", the default, takes the fastest of walking, rolling and sprinting. A sprint starts with one dodge roll.
9. The contact point of an attack sets the speed multiplier to its goal at once; it is put at half of the use (`contact_percent`).
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass, field
from fractions import Fraction

from ..catalog import movement as catalog
from . import action_speed
from . import uptime as uptime_module

SCHEMA = "combat.movement/2"
MODES = ("best", "run", "sprint", "roll", "blink", "leap", "charge")
WITH_SKILL = ("blink", "leap", "charge")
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
    "roll", "best" (the fastest of those three), "blink", "leap" or "charge" (the last three need skill, (effect id, level)).
    charge_hits: hits the charge or the leap lands on the target, each a use of the skill scored for this build without supports: the first when it
    arrives, each further one after another use; 0 counts the travel only. charge_delivery: a `combat.delivery.Scenario`; the hits on its primary target then replace charge_hits.
    slows: the `combat.action_speed.Slow`s on the player. form: a shapeshift form with its own movement speed ("werewolf"), which cannot
    roll or sprint here. buffs: ((effect id, level, uptime), ...) buff skills that grant movement speed. contact_percent: the share of a
    use at which its contact point sets the speed multiplier to its goal; None for a skill without one.
    uptime: the `combat.uptime.Scenario` of the conditions; its `stats` and `supports` (those the hit model refuses) are read here too."""

    leg_units: int
    fight_units: int = 0
    life: int | None = None
    mode: str = "best"
    skill: tuple | None = None
    charge_hits: int = 0
    charge_delivery: object = None
    slows: tuple = ()
    form: str | None = None
    buffs: tuple = ()
    contact_percent: int | None = 50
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
        if (self.mode in WITH_SKILL) != (self.skill is not None):
            raise ValueError("skill, (effect id, level), goes with the modes blink, leap and charge")
        if self.skill is not None and (len(self.skill) != 2 or type(self.skill[0]) is not str or type(self.skill[1]) is not int):
            raise ValueError("skill: (effect id, level)")
        if self.mode not in ("charge", "leap") and (self.charge_hits or self.charge_delivery is not None):
            raise ValueError("charge_hits and charge_delivery go with the modes charge and leap")
        if (type(self.slows) is not tuple or len(self.slows) > action_speed.MAX_SLOWS
                or not all(isinstance(s, action_speed.Slow) for s in self.slows)):
            raise ValueError(f"slows: a tuple of at most {action_speed.MAX_SLOWS} combat.action_speed.Slow")
        if self.form is not None and (self.form not in catalog.FORMS or self.mode in ("sprint", "roll")):
            raise ValueError(f"form: one of {tuple(catalog.FORMS)}, which neither rolls nor sprints here")
        if type(self.buffs) is not tuple or not all(
                type(b) is tuple and len(b) == 3 and type(b[0]) is str and type(b[1]) is int and not isinstance(b[2], bool)
                and isinstance(b[2], (int, float, Fraction)) and 0 <= b[2] <= 1 for b in self.buffs):
            raise ValueError("buffs: ((effect id, level, uptime 0..1), ...)")
        if len({b[0] for b in self.buffs}) != len(self.buffs):
            raise ValueError("buffs: one entry per buff skill")
        if self.contact_percent is not None and (type(self.contact_percent) is not int or not 0 <= self.contact_percent <= 100):
            raise ValueError("contact_percent: a whole percent from 0 to 100, or None")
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
    """The condition phrases the build's stats ask for. Sprinting is a way to travel here, not a condition."""
    return {catalog.VOCAB[stat][1] for role in (*catalog.SPEED_ROLES, "slow_potency") for _, stat, _ in got.get(role, ())} - {""}


def scoped(got):
    """The Slowing Potency rows as `combat.action_speed.potency` takes them."""
    return {role: [(catalog.VOCAB[stat][1], v) for _, stat, v in got.get(role, ())] for role in ("slow_potency", "slow_immune")}


def _by_stat(rows):
    """{stat: summed value}: the sources of one stat add."""
    out = {}
    for _, stat, value in rows:
        out[stat] = out.get(stat, 0) + value
    return out


def total_percent(got, weights, pools, armour_permyriad=0, sprint_pct=None, extras=(), slowed=None):
    """(total percent, parts): the change of walking speed, averaged over the states of the conditions that hold part of the time.
    weights: {condition phrase: uptime 0..1, or the whole charge count}. pools: {"Evasion", "Spirit"}. armour_permyriad: the sum over the
    worn pieces. sprint_pct: the base sprint bonus when sprinting. extras: ((increase, uptime), ...) of forms and buffs. slowed: {percent:
    share of the time} of the slows of movement speed (`action_speed.states`)."""
    parts = {}
    sprint = 0 if sprint_pct is None else sprint_pct + sum(v for _, _, v in got.get("sprint", ()))
    if got.get("sprint_half"):
        sprint = int(Fraction(sprint, 2))
    floor = 0 if got.get("base_floor") else -100
    only = sum(v for _, _, v in got.get("only_base", ()))
    spirit = sum(v for _, _, v in got.get("spirit_only", ()))
    if only > 0 or spirit > 0:
        # The single modifier replaces the total (0x263d700): no other increase (a buff or a form neither) and no final multiplier (armour,
        # a slow of the movement speed) applies, sprinting excepted. A slow of the action speed is not part of this total. With both
        # stats the client counts neither.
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
    for value, on in (*((v, weights.get(phrase, 0)) for phrase, v in sometimes.items()), *extras):
        on, new = action_speed.share(on), {}
        for inc, share in states.items():
            for total, part in ((inc + value, share * on), (inc, share * (1 - on))):
                if part:
                    new[total] = new.get(total, 0) + part
        states = new
    factors = [(v, 100) for v in _by_stat(got.get("more", ())).values()]
    if armour_permyriad and not got.get("ignore_armour"):
        factors.append((armour_permyriad, 10_000))
        parts["armour_permyriad"] = armour_permyriad
    slowed = slowed or {0: Fraction(1)}
    finals = {slow: final_percent([*factors, (slow, 100)] if slow else factors) for slow in slowed}
    parts.update(increased=sum(inc * share for inc, share in states.items()), final=final_percent(factors), sprint=sprint, states=len(states))
    return sum(max(floor, combine(inc, finals[slow])) * share * part for inc, share in states.items() for slow, part in slowed.items()), parts


def action_multiplier(own, got, support_values, tags):
    """The target speed multiplier of a skill used while moving, clamped to 0..1. own: the skill's F. support_values: the final penalty
    percents of the supports, in the client's order (`catalog.SUPPORT_PENALTY`). tags: the skill's client types, for the penalties of Fire and Cold skills."""
    inc = sum(v for _, stat, v in got.get("penalty", ()) if catalog.VOCAB[stat][1] in ("", *tags))
    pct = combine(inc, final_percent([(v, 100) for v in (*_by_stat(got.get("penalty_more", ())).values(), *support_values)]))
    return min(Fraction(1), max(Fraction(0), 1 + Fraction(own, 100) * (1 + Fraction(pct, 100)))), pct


def average_multiplier(target, ramp_pct, lock_pct, uses, contact_pct=None):
    """The average speed multiplier over a cycle of uses once it repeats. ramp_pct: change per second in percent (0: at once).
    lock_pct: the share of the action the slow lasts (None: all of it). uses: ((seconds of the action, seconds until the next use), ...),
    one per hand. contact_pct: the share of the action at which the multiplier is set to its goal: the target before the release, 1 after it."""
    target, rate = float(target), abs(ramp_pct or 0) / 100
    share = 1.0 if lock_pct is None else min(100, max(0, lock_pct)) / 100
    cycle = sum(period for _, period in uses)
    if not uses or min(period for _, period in uses) <= 0:
        raise ValueError("a use takes time")
    if not rate:
        return sum(target * min(action * share, period) + period - min(action * share, period) for action, period in uses) / cycle

    def segment(start, goal, seconds):
        """(end value, integral) of a linear move toward goal."""
        reach = abs(goal - start) / rate
        if reach >= seconds:
            end = start + math.copysign(rate * seconds, goal - start)
            return end, (start + end) / 2 * seconds
        return goal, (start + goal) / 2 * reach + goal * (seconds - reach)

    value, area = 1.0, 0.0
    for _ in range(MAX_EVENTS):
        now, area = value, 0.0
        for action, period in uses:
            hold = min(action * share, period)
            contact = None if contact_pct is None else min(action * contact_pct / 100, period)
            for goal, begin, end in ((target, 0.0, hold), (1.0, hold, period)):
                if contact is not None and begin <= contact <= end and (goal != 1.0 or contact > hold):
                    now, part = segment(now, goal, contact - begin)
                    area += part + goal * (end - contact)
                    now = goal if end > begin else now
                else:
                    now, part = segment(now, goal, end - begin)
                    area += part
        if abs(now - value) < 1e-12:
            break
        value = now
    return area / cycle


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

    def after(self, seconds):
        """The pace once `seconds` of the leg are over."""
        return Pace(self.fast, self.slow, max(0.0, self.window - seconds))


def roll_time(leg, got, base_units, roll, pace, total, fresh_first, slow_total=None, rate=1.0, start=0.0, most=None,
              window=4.0):
    """(seconds, detail) to cover `leg` by rolling. A roll moves at one speed for the length of its animation, and another action can
    replace it only once its lock has ended (roll: the snapshot's "dodge_roll"), so the last one takes at least that long; the rest of
    the leg is walked when that is faster. fresh_first: no roll in the last four seconds before the first one. total: the speed change
    in percent at the start of the leg; slow_total once `window` seconds are over (None: the same). rate: the action speed. start: seconds walked
    before the first roll. most: no more than this many rolls, and the rest of the leg stays uncovered ("left")."""
    window = window if slow_total is not None else math.inf
    flat = base_units + sum(v for _, _, v in got.get("roll_distance", ()))
    recent = sum(v for _, _, v in got.get("roll_distance_recent", ()))
    fresh = sum(v for _, _, v in got.get("roll_distance_fresh", ()))
    faster = max(0.0, 1 + sum(v for _, _, v in got.get("roll_speed", ())) / 100)
    walked = min(float(leg), pace.distance(0.0, start))
    t, left, rolls, first = (start if walked < leg else pace.time(0.0, leg)), leg - walked, 0, None
    while left > 0 and rolls != most:
        v = 1 + float(total if t < window else slow_total) / 100
        root = _f32(math.sqrt(max(0.0, _f32(_f32(_f32((v - 1) * 10_000) / 10_000) + 1))))  # from the permyriad, as the client
        units = int(_f32(root * (flat + (fresh if rolls == 0 and fresh_first else recent))))
        if units <= 0 or faster <= 0 or rolls >= MAX_EVENTS:
            return math.inf, {"rolls": rolls}
        scale = 1 / 1000 / math.sqrt(v * faster) / rate
        seconds = roll["animation_ms"] * scale
        first = first or {"units": units, "seconds": seconds}
        if left <= units:
            seconds, walk = max(roll["lock_end_ms"] * scale, seconds * left / units), pace.time(t, left)
            if walk <= seconds:
                t, walked, left = t + walk, walked + left, 0.0
                break
        t += seconds
        left -= units
        rolls += 1
    return t, {"rolls": rolls, "first_roll": first, "walked_units": walked, "left": max(0.0, left)}


def _crossing(over, low, high):
    """Where over(x) changes sign between low and high."""
    side = over(low) > 0
    for _ in range(50):
        mid = (low + high) / 2
        low, high = (mid, high) if (over(mid) > 0) == side else (low, mid)
    return high


def jump_time(leg, foot, units, cast_s, cooldown_s, stored, ready, while_active, before=None, least=0):
    """(seconds, uses) to cover `leg` with blinks or leaps and the rest on foot, for the number of uses that is fastest (at least `least`,
    0 or 1). foot(distance, gone): seconds to cover a distance on foot when `gone` seconds of the leg are over. before: the `Pace` until
    the first use, when the uses change how the player travels (a blink starts a sprint); the player picks the moment of the first use.
    None: the same as `foot`. units: the distance of one use. cast_s: seconds, or a function of the distance. ready: the uses regained
    before the leg, a fraction being the progress of the next. Uses come back one at a time. while_active: the cooldown also runs during
    a use. A use that must be made (`least`) lands its hit where it ends, so the walk comes before the last one.

    With n uses the leg takes the uses and the walk, and no less than it takes to regain the last one. n = 0 is the leg on foot."""
    if units <= 0:
        raise ValueError("a jump covers a distance")
    lasts = cast_s if callable(cast_s) else lambda distance: cast_s
    ready, full = min(float(stored), ready), lasts(units)
    best = (math.inf, 0) if least else ((before.time(0.0, leg) if before is not None else foot(leg, 0.0)), 0)
    for n in range(1, MAX_EVENTS):
        rest = leg - (n - 1) * units
        regained = max(0.0, n - ready) * cooldown_s
        if regained and not while_active:
            regained += (n - 1) * full
        if rest <= 1e-9 or regained >= best[0]:
            return best
        if before is None:
            last, spent = min(units, rest), (n - 1) * full

            def on_foot(jumped):
                """Seconds until the last use, which covers `jumped`: the walk comes before the uses or after them."""
                left = rest - jumped
                late = spent + lasts(jumped)
                orders = (late,) if n > 1 and cooldown_s else (0.0,) if least else (0.0, late)
                return spent + (min(foot(left, gone) for gone in orders) if left > 1e-9 else 0.0)
            t = max(on_foot(last), regained) + lasts(last)
            if callable(cast_s) and on_foot(last) < regained:  # while it waits the player walks on, and the last use covers less
                jumped = _crossing(lambda x: on_foot(x) - regained, 0.0, last)
                t = min(t, max(on_foot(jumped), regained) + lasts(jumped))
        else:
            wait, casts = max(0.0, 1 - ready) * cooldown_s, n * full

            def walked(start):
                left = rest - before.distance(0.0, start) - units
                return start + casts + (foot(left, start + casts) if left > 1e-9 else 0.0)

            def recovered(start):
                return regained + start - wait + full
            # both are linear between these starts, so the best start is one of them or where the two cross
            whole = before.time(0.0, max(0.0, rest - units))
            starts = sorted({wait, *(x for x in (before.window - casts, before.window, whole) if wait < x < best[0])})
            starts += [_crossing(lambda x: walked(x) - recovered(x), a, b) for a, b in zip(starts, starts[1:])
                       if (walked(a) > recovered(a)) != (walked(b) > recovered(b))]
            t = min(max(walked(x), recovered(x)) for x in starts)
        best = min(best, (t, n), key=lambda x: x[0])
    raise ValueError("too many uses in one leg")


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
_ACTION = "changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving"
_BUFFED = "its uptime is declared (Scenario.buffs); the effect of buffs on the player is not applied to it"
_ROLLS = "scored for the roll on foot; the bear, wolf, demon and wyvern forms and mounts roll with the same skill, and their rolls are not scored"
_SLOWS = "the slows on the player are declared (Scenario.slows)"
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


def moving_skills(skills, scored, opened=frozenset()):
    """(how many of the skills with an action movement stat the hit model scores in every part, whether it is all of them). skills:
    [(effect id, its stats)]. scored: the ids of the skills it scores in every part, or None when no census is at hand.
    opened: those of them that need the open skills snapshot, a second opt-in, so they never complete the count."""
    mine = {i for i, stats in skills if {catalog.ACTION, catalog.RAMP, catalog.LOCK} & set(stats)}
    if scored is None:
        return f"the hit model refuses some of the {len(mine)} skills with these stats", False
    more = len(mine & set(scored) & set(opened))
    return (f"every part scored for {len(mine & set(scored))} of the {len(mine)} skills with these stats"
            + (f", {more} of them only with the open skills snapshot (open_skills)" if more else "")), mine <= set(scored) - set(opened)


def claims(moving=("", False)):
    """{stat: (status, reader, reason)} of the mod and passive stats. moving: what `moving_skills` gives. A stat for moving while using a
    skill is partial until every skill it applies to is scored; the distance to cover is then what the scenario declares."""
    why, complete = moving
    out = {}
    for stat, (role, scope, _) in catalog.VOCAB.items():
        if scope == "while Ignited":
            out[stat] = ("partial", READER, "its uptime needs the elemental ailments snapshot, a second opt-in")
        elif role == "increased" and scope not in _BUILD or role == "declared" or role == "slow_potency" and scope:
            out[stat] = ("modeled_declared", READER, "the uptime of its condition is declared by the scenario")
        elif role == "count":
            out[stat] = ("modeled_declared", READER, "the charges are Build.counts, those of the damage score")
        elif role.startswith("roll_"):
            out[stat] = ("partial", READER, _ROLLS)
        elif role == "sprint_half":
            out[stat] = ("partial", READER, "only its halved sprint bonus: no stun model reads the rest")
        elif role in ("slow_potency", "slow_immune", "action_floor"):
            out[stat] = ("modeled", READER, _SLOWS)
        elif role.startswith("penalty"):
            out[stat] = ("modeled_declared" if complete else "partial", READER, _ACTION if complete else f"{why}; {_ACTION}")
        else:
            out[stat] = ("modeled", READER, "")
    return out


def travel_claims():
    """{stat: (reader, reason)} of the travel distance and speed of a travel skill, which may deal no damage itself."""
    why = "changes the score only when the scenario travels by this skill"
    return {**{s: (READER, why) for s in (*catalog.CHARGE, catalog.BLINK)}, catalog.BUFF: (READER, _BUFFED)}


def leap_claims():
    """{effect id: {stat: (reader, reason)}} of the leaps the model travels with."""
    why = "changes the score only when the scenario travels by this leap"
    stats = (catalog.LEAP_LEAST, catalog.LEAP_ADDED, catalog.LEAP_STEP, catalog.LEAP_REACH)
    return {effect: {s: (READER, why) for s in stats} for effect in catalog.LEAPS}


def skill_claims():
    """{stat: (reader, reason)} of the stats of a skill that hits: read only in a case. A skill's own movement stats apply to that skill alone, so
    what counts for them is that skill (`own_claims`)."""
    why = "the hit model refuses this skill, or its route does not change with the stat"
    return {**{s: (READER, why) for s in (catalog.ACTION, catalog.RAMP, catalog.LOCK)}, **travel_claims()}


def own_claims(moves, opened=frozenset()):
    """{effect id: {stat: (status, reader, reason)}} of the skills' own movement stats that change the route number (`scripts/check_moving_skills.py`);
    the distance to cover is declared by the scenario. opened: the skills that score only with the open skills snapshot, a second
    opt-in, so their stats stay partial."""
    second = "the hit of this skill needs the open skills snapshot (open_skills), a second opt-in"
    return {effect: {s: ("partial", READER, second) if effect in opened else ("modeled_declared", READER, _ACTION) for s in stats} for effect, stats in moves.items()}


def support_claims():
    """{stat: (reader, reason)} of the support stats. The hit model refuses both supports."""
    return {s: (READER, "the hit model refuses the support, so the scenario declares it; " + _ACTION) for s in catalog.SUPPORT_PENALTY}
