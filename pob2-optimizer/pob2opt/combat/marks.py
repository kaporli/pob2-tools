"""Marks: use time, duration, cooldown, effect, activation and the cycle of a mark the build uses (#368, opt-in; `ClientScorer.score_mark`).

Client data: the mark skills' stats per level, `CastTime`, cooldown and stored uses (`catalog.curse_warcry`, client type Mark); the skill texts
(when a mark activates and what it gives); the buff definitions of the marks (`BuffDefinitions`); the CriticalWeakness, PrimedFreeze and
PrimedElectrocution keyword texts.

Executable rules (static analysis of the client at build 27491293; RVAs of function starts; no code kept):
* Mark use speed: a mark is a cast that is not a spell. `hundred_times_non_spell_casts_per_second` (0x275a890) is round half away of
  100 x 1000 / (base time / (1 + `mark_use_speed_+%` / 100)). For a mark skill that branch reads no other speed: the general skill
  speed (`virtual_skill_speed_+%`, 0x28024b0, which holds the mark's as well) is read only when the skill is not a mark.
* Mark duration, `skill_effect_duration` (0x272e9a0): round of (base + added time) x max(0, (100 + V) / 100) x max(0, (100 + F) / 100). V (0x27313e0) is the
  sum of `combat.curses` with `mark_skill_duration_+%` for a mark in place of the curse term, floored at -99; F (0x2732510) the general finals. The
  buff an activated mark gives lasts `secondary_skill_effect_duration` (0x272ef40): the same with `secondary_skill_effect_duration_+%` added to V.
* The critical damage bonus a target takes, `self_critical_strike_multiplier_+%` (0x2707fb0), holds the Sniper's Mark stat as a plain term.
* `mark_effect_+%`: no function of the client loads it (stat index: no reference), and no derived stat takes it. Its text names the effect of
  Mark skills; Assassin's Mark has a flag that lets it act on Critical Weakness too.

Model choices (docs/specs/curses-warcries.md):
1. The effect scales the stats a mark puts on its target, not the buff it gives when it activates: a mark that extends it further carries a flag for that.
   The result is rounded half away to a whole number, the form the client uses for curse magnitudes.
2. The mark is used again as soon as it is gone and its cooldown is over, cycle = the mean of max(cooldown, use time + time marked), or when the buff of its last
   activation ends, whichever gives more damage. Its use time comes off the main skill.
3. Sniper's Mark: the first hit that lands as a crit activates it (the skill text names the next crit). The stat is a
   term of the target's sum, which the client keeps apart from the attacker's own increases, so it multiplies the bonus (100 + X) / 100. Added to the attacker's
   increases it would give less to a build that has many.
4. Freezing, Voltaic and Assassin's Mark: the buildup bar starts empty when the mark lands and fills in whole hits (`combat.elemental`); at the Primed percent the next hit
   freezes or electrocutes (PrimedFreeze and PrimedElectrocution). Assassin's Mark activates on the first of the two; Heavy Stun and Pin are not counted.
5. A mark that is not consumed the first time it activates gives a second activation within its duration.
6. A mark that gives less dps than its use costs is not used, unless `Scenario.forced` asks for it.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from . import curses
from .curses import skill_duration_ms as duration_ms, total  # noqa: F401  (the scorer reads the rows with them)
from .timing import _TICK_US

SCHEMA = "combat.marks/1"
SUFFIX = "+mark"
USE_SPEED = "mark_use_speed_+%"
OWN_DURATION = "mark_skill_duration_+%"
SECOND_DURATION = curses.SECOND_DURATION
EFFECT = "mark_effect_+%"
DURATION_BASE = "base_skill_effect_duration"
BUFF_DURATION_BASE = "base_secondary_skill_effect_duration"
TWICE = "marks_avoid_consumption_when_first_activated"
TAKEN = "marked_enemy_damage_taken_+%"
NO_CRIT = "marked_enemies_cannot_deal_critical_strikes"
ACCURACY = "marked_enemy_accuracy_rating_+%"
CRIT_VS_MARKED = "critical_strike_chance_+%_vs_marked_enemies"
DAMAGE_VS_MARKED = "damage_+%_against_enemies_marked_by_you"
# The condition words of those two texts. The score adds the percents itself while the target is marked, so a build that declares the words is refused.
WORDS = {CRIT_VS_MARKED: "against Marked Enemies", DAMAGE_VS_MARKED: "against Marked Enemy"}
COOLDOWN = "base_cooldown_speed_+%"
CRIT_BONUS = "enemy_additional_critical_strike_multiplier_against_self"
FREEZE_MORE = "freezing_mark_hit_damage_freeze_multiplier_+%_final"
ELECTROCUTE_INC = "thaumaturgist_mark_hit_damage_electrocute_multiplier_+%"
IMMOBILISE_INC = "skill_buff_grants_enemy_immobilisation_buildup_+%"
GAIN = {"freezing_mark_damage_buff_damage_%_to_gain_as_cold": "DamageGainAsCold",
        "thaumaturgist_mark_damage_buff_damage_%_to_gain_as_lightning": "DamageGainAsLightning"}
WEAKNESS = "apply_X_critical_weakness_when_your_marks_activate"
WEAKNESS_INC = "critical_weakness_effect_+%"
WEAKNESS_FLAG = "modifiers_to_mark_effect_also_apply_to_critical_weakness"
# Skill stats the model reads, by what activates the mark.
SNIPER = (CRIT_BONUS, DURATION_BASE)
BUILDUP = (FREEZE_MORE, ELECTROCUTE_INC, IMMOBILISE_INC, *GAIN, WEAKNESS, WEAKNESS_INC, WEAKNESS_FLAG, DURATION_BASE, BUFF_DURATION_BASE)


@dataclass(frozen=True)
class Scenario:
    """mark: (effect id, gem level) of the mark the build keeps on the target. stats: extra (source, stat id, value) rows (supports socketed in the mark, declared).
    counts: as `combat.curses.Scenario` (tribute, attributes and charges for the general duration terms). forced: use the mark even when
    that costs dps."""

    mark: tuple
    stats: tuple = ()
    counts: dict | None = None
    forced: bool = False


def use_s(cast_ms, rows):
    """(seconds of one use, rows read) by the client's rate in hundredths of a cast per second (0x275a890)."""
    inc, used = curses.total(rows, (USE_SPEED,))
    if 100 + inc <= 0:
        raise ValueError("mark use speed leaves no positive rate")
    hundredths = curses.half_away(curses.f32(curses.f32(1000.0) / curses.f32(cast_ms / curses.f32(curses.f32(inc) / curses.f32(100.0) + 1.0)) * curses.f32(100.0)))
    if hundredths <= 0:
        raise ValueError("mark use speed leaves no positive rate")
    return Fraction(100, hundredths), used


def cooldown_us(cooldown_ms, stored, rows):
    """(microseconds, recovery percent, rows read) of the mark's cooldown: the general recovery only (0x2793f50), by the tick rule of `combat.timing`."""
    inc, used = curses.total(rows, (COOLDOWN,))
    if 100 + inc <= 0:
        raise ValueError("cooldown recovery leaves no positive rate")
    tick = _TICK_US if stored <= 1 else 1
    return -(-cooldown_ms * 1000 * 100 // ((100 + inc) * tick)) * tick, 100 + inc, used


def scaled(value, effect):
    """A stat the mark puts on its target after `mark_effect_+%`, rounded half away to a whole number (choice 1)."""
    x = Fraction(value) * max(Fraction(100 + effect, 100), Fraction(0))
    return int(x + Fraction(1, 2)) if x >= 0 else -int(-x + Fraction(1, 2))


def by_chance(q, rate, duration_s, most=1):
    """(expected activations, expected seconds marked) when each hit activates the mark with chance q (choice 3). most: activations before it is consumed.
    The powers are real numbers, kept to twelve decimals."""
    n = int(duration_s * rate)
    q_, up, i = float(q), 0.0, 0
    for i in range(n):
        gone = (1 - q_) ** i
        if most > 1 and i:
            gone += i * q_ * (1 - q_) ** (i - 1)
        up += gone
    left = (1 - q_) ** n + (n * q_ * (1 - q_) ** (n - 1) if most > 1 and n else 0.0)
    acts = Fraction(q_ * up).limit_denominator(10 ** 12)
    time = Fraction(up).limit_denominator(10 ** 12) / rate + Fraction(left).limit_denominator(10 ** 12) * (duration_s - n / Fraction(rate))
    return acts, time


def by_chance_or_wait(q, rate, duration_s, wait_s, most=1):
    """The mean of the longer of `wait_s` and the seconds marked (choice 3): a mark that activates soon still waits for its cooldown, so the mean of the longer is more
    than the longer of the means."""
    wait_s, duration_s, q_ = max(Fraction(wait_s), Fraction(0)), Fraction(duration_s), float(q)
    out = wait_s
    for i in range(int(duration_s * rate) + 1):
        a, b = max(Fraction(i) / rate, wait_s), min(Fraction(i + 1) / rate, duration_s)
        if b > a:  # the chance that it is still up between hit i and the next one
            out += (b - a) * Fraction((1 - q_) ** i + (i * q_ * (1 - q_) ** (i - 1) if most > 1 and i else 0.0)).limit_denominator(10 ** 12)
    return out


def by_hits(hits, rate, duration_s, most=1):
    """(activations, seconds marked, seconds to the first activation or None) when every `hits` hits activate the mark (choice 4)."""
    each = Fraction(hits) / rate
    done = min(most, int(duration_s / each)) if each > 0 else most
    return done, (done * each if done == most else Fraction(duration_s)), (each if done else None)


def hits_to_activate(mean, primed):
    """Whole hits that fill the bar when a hit at the Primed percent already does it: the hits to Primed plus one, at most those of the full bar."""
    if mean <= 0:
        return None
    up = lambda x: -(-Fraction(x) // mean)  # noqa: E731
    return min(up(100), up(primed) + 1)


def overlap(start, length, cycle, a, b):
    """Seconds of [a, b] in one cycle that an effect starting at `start` and lasting `length` covers, the previous cycles' effect included."""
    if length >= cycle:
        return b - a
    out = Fraction(0)
    for shift in (0, cycle):
        out += max(Fraction(0), min(b, start + length - shift) - max(a, start - shift))
    return out


# ---------------------------------------------------------------------------------------------------------------- coverage claims

READER = "mark model (opt-in, score_mark)"
ANY = "Sniper's Mark acts on any main skill that hits and crits"
FREEZES = "read only when the main skill freezes or electrocutes the target (it needs the elemental ailments snapshot)"
DECLARED = "a mark's support: read only when declared in Scenario.stats"


def claims(skills):
    """({stat id: reader}, {stat id: (reader, reason)}) of the mod and passive stats `score_mark` consumes for any main skill that hits. They act on every mark, so they are
    modeled when every mark is scored and partial until then. skills: the collection's skills ({"id", "types", "stats"}); one the client marks unused is not counted."""
    marks = [s for s in skills if "Mark" in s["types"] and not s.get("unused")]
    refused = sorted(s["id"].removesuffix("Player") for s in marks if not any(skill_claims(s["types"], s["stats"])))
    stats = (EFFECT, USE_SPEED, OWN_DURATION, TAKEN, NO_CRIT, ACCURACY, *WORDS)
    if marks and not refused:
        return {s: READER for s in stats}, {}
    why = f"scored for {len(marks) - len(refused)} of {len(marks)} marks" + (f" (not {', '.join(refused)})" if refused else "")
    return {}, {s: (READER, why) for s in stats}


def support_claims():
    return {}, {s: (READER, DECLARED) for s in (EFFECT, TWICE)}


def skill_claims(types, stats):
    """({stat id: reader}, {stat id: (reader, reason)}) of a mark's own stats."""
    if "Mark" not in types:
        return {}, {}
    if CRIT_BONUS in stats:
        return {s: READER for s in SNIPER if s in stats}, {}
    if any(s in stats for s in (FREEZE_MORE, ELECTROCUTE_INC, IMMOBILISE_INC)):
        return {}, {s: (READER, FREEZES) for s in BUILDUP if s in stats}
    return {}, {}
