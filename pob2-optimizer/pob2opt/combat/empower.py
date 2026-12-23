"""Skills other than warcries that Empower the next uses of another skill (#329, opt-in): how many uses, what they gain, how often it can be
done. The warcries are in `combat.warcries` (#368); both take their whole uses from `combat.empowered_uses`.

Read by `evaluation.empower_score`. The numbers are the client's (`catalog.empowering`); client sources and searches are in
docs/specs/empowering.md. Executable rules (static analysis, build 27491293, RVAs of the function starts, no code kept):

* Barrage and Unleash cooldown (0x1cade50, 0x15f9820): percent x the attack or cast time of the Empowered skill in ms / 100, cut, is added. The
  time is the skill's own (stats `attack_time_ms_for_stat_scaling_effects`, `spell_cast_duration_ms`), not the time between two uses.
* An Empowered Attack does not count with a chance of chance_for_exerted_attacks_to_not_reduce_count_% (0x1dd7980).
* An Empowered Attack gets empowered_attack_damage_+% as increased damage (0x26b0100).
* The time the Empowerment lasts (0x15f9370): base_osm_duration in ms.

**Model choices**: the empowering skill is used as soon as it can be and its Empowered uses follow it, all of them, before it is used again
(the cycle is as long as that takes); the source skill fills the rest. A use that loses damage is not made
(`empower_score`). The added time of Barrage and Unleash is part of the cooldown that recovery shortens. Charges spent to bypass a cooldown are not modelled.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from . import empowered_uses, triggered as trd
from .warcries import KEEP

READER = "empowering skill model (opt-in, score_empowered)"
SKILL_SPEED, CAST_SPEED = "skill_speed_+%", "base_cast_speed_+%"
LASTS = "base_osm_duration"


@dataclass(frozen=True)
class Rule:
    """needs: client types of the Empowered skill (all of them). without: types it must not have. count: the stat with the number of
    uses, "" for one. The rest are the stats of what an Empowered use gets. added: (percent of the use time, cap in ms) stats of a
    cooldown the Empowered use lengthens. combo: the stat with the Combo it costs. sustained: every use inside the effect. weapon: part of the
    client base path of the weapon the Empowered Attack must use."""

    needs: tuple
    without: tuple = ()
    count: str = ""
    gain: tuple | None = None  # (stat, damage type)
    convert: tuple | None = None  # (stat, from, to)
    repeats: str | None = None
    repeats_less: str | None = None
    added: tuple | None = None
    combo: str | None = None
    sustained: bool = False
    weapon: str | None = None


RULES = {
    "MantraOfDestructionPlayer": Rule(("Attack", "Strike"), count="skill_empowers_next_x_melee_attacks", weapon="Quarterstaff",
                                      gain=("mantra_of_destruction_grant_all_damage_%_to_gain_as_chaos_with_attacks", "chaos"),
                                      combo="active_skill_required_number_of_combo_stacks"),
    "BarragePlayer": Rule(("Attack", "Barrageable"), repeats="empower_barrage_base_number_of_barrage_repeats",
                          repeats_less="empower_barrage_damage_-%_final_with_repeated_projectiles",
                          added=("empower_barrage_cooldown_%_of_attack_time", "empowered_barrage_maximum_cooldown_ms")),
    "UnleashPlayer": Rule(("Spell", "Unleashable"), without=("Cooldown",), repeats="staff_unleash_number_of_seals_for_next_skill",
                          added=("staff_unleash_cooldown_%_of_cast_time", None)),
    "IceTippedArrowsPlayer": Rule(("Attack", "Barrageable"), without=("Sustained",), count="shearing_bolts_number_of_empowered_attacks",
                                  convert=("shearing_bolts_non_skill_base_physical_damage_%_to_convert_to_cold", "physical", "cold")),
    "ManaTempestPlayer": Rule(("Spell",), sustained=True, gain=("non_skill_base_all_damage_%_to_gain_as_lightning_with_spells_from_buff", "lightning")),
    "EternalManaTempestPlayer": Rule(("Spell",), sustained=True, gain=("non_skill_base_all_damage_%_to_gain_as_lightning_with_spells_from_buff", "lightning")),
}
REFUSED = {
    "EchoingStrikesPlayer": "its afterimages strike other locations, not the target",
    "EmergencyReloadPlayer": "the bolts a reload Empowers are not in the snapshots",
    "DarkTempestPlayer": "the client marks it as unused", "MechanicalLimitsPlayer": "the client marks it as unused",
    "ImbuedAttacksPlayer": "the client marks it as unused",
    "PrimalBountyPlayer": "the Owl Feathers that trigger it are not modelled",
    "TemperWeaponPlayer": "Combust is a separate skill (TemperWeaponCombustionPlayer), not scored here, and the hammer hits are not counted",
    "ViperStrikePlayer": "Stealth, which it needs, is not modelled",
    "AlignFatePlayer": "which Spell its visages cast is not in the build",
    "RainOfBladesPlayer": "its falling blades are a separate skill (RainOfBladesTriggeredPlayer), not scored here",
    "SlicingWindsPlayer": "its wind wave and the Frenzy Charges that scale it are not modelled",
    "SpiritOfTheFoxPlayer": "the client marks it as unused",
    "TriggeredOverchannelPlayer": "the bonus is on its support and grows with the time channelled, which the build does not state",
    "TriskelionCascadePlayer": "its Cascades fall around the caster: how many reach the target depends on a position the build does not state",
}


@dataclass(frozen=True)
class Plan:
    """use_ms: time of one use. count: Empowered uses it gives, None for all inside a sustained effect. keep: percent chance that one does not
    count. lasts_ms: the time the Empowerment lasts. gain, convert: conversion rows. repeats: extra repeats of an Empowered use, repeat_pct:
    damage of each in percent. combo: Strikes needed."""

    skill: str
    level: int
    use_ms: Fraction
    cooldown_ms: int
    added_pct: int
    cooldown_cap_ms: int | None
    recovery: int
    count: int | None
    keep: int
    lasts_ms: int | None
    gain: tuple = ()
    convert: tuple = ()
    repeats: int = 0
    repeat_pct: int = 100
    combo: int = 0


def _value(entry, stat, level, quality):
    got = trd.stat_value(entry["parts"], stat, level)
    extra = int(Fraction(entry["quality"].get(stat, 0) * quality, 1000))
    return None if got is None and not extra else (got or 0) + extra


def rule_of(snapshot, skill):
    """(client entry, `Rule`) of an empowering skill, or a ValueError that says why there is none."""
    entry, rule = snapshot["effects"].get(skill), RULES.get(skill)
    if entry is not None and "Warcry" in entry["types"]:
        raise ValueError(f"{skill}: a warcry is scored by ClientScorer.score_warcry")
    if entry is None or rule is None:
        raise ValueError(f"{skill}: {REFUSED.get(skill, 'no rule for how it Empowers')}")
    return entry, rule


def plan(snapshot, skill, level, *, quality=0, stats=(), recovery_increase=0):
    """The `Plan` of an empowering skill. stats: raw (source, stat, value) rows of the build. recovery_increase: its increased cooldown recovery."""
    entry, rule = rule_of(snapshot, skill)
    if level not in entry["levels"]:
        raise ValueError(f"{skill}: no gem level {level}")
    if type(quality) is not int or quality < 0:
        raise ValueError(f"{skill}: gem quality must be a whole percent, zero or more")
    get = lambda stat: sum(v for _, st, v in stats if st == stat)  # noqa: E731
    value = lambda stat: _value(entry, stat, level, quality) if stat else None  # noqa: E731
    speed = 100 + get(SKILL_SPEED) + (get(CAST_SPEED) if "Spell" in entry["types"] else 0)
    recovery = 100 + recovery_increase + trd.quality_value(entry, trd.RECOVERY_QUALITY, quality)
    if speed <= 0 or recovery <= 0:
        raise ValueError(f"{skill}: speed and cooldown recovery must stay above zero")
    count = None if rule.sustained else value(rule.count) if rule.count else 1
    keep = min(max(get(KEEP), 0), 100) if count is not None and "Attack" in rule.needs else 0
    gain = ((f"DamageGainAs{rule.gain[1].capitalize()}", value(rule.gain[0])),) if rule.gain else ()
    convert = ((f"Skill{rule.convert[1].capitalize()}DamageConvertTo{rule.convert[2].capitalize()}", value(rule.convert[0])),) if rule.convert else ()
    ms, _ = entry["cooldown"].get(str(level), (0, 0))
    return Plan(skill, level, Fraction(entry["cast_ms"] * 100, speed), ms, value(rule.added[0]) if rule.added else 0,
                value(rule.added[1]) if rule.added and rule.added[1] else None, recovery, count, keep, None if rule.sustained else value(LASTS), gain,
                convert, value(rule.repeats) or 0, 100 - (value(rule.repeats_less) or 0), value(rule.combo) or 0)


@dataclass(frozen=True)
class Cycle:
    seconds: Fraction  # between two uses of the empowering skill
    empowered: Fraction  # Empowered source uses per cycle
    plain: Fraction  # other source uses per cycle


def cycle(p, use_s, hit_p, repeat_time_percent, window_s, action_ms):
    """The steady cycle of a plan, averaged over its whole Empowered uses. use_s: time between two uses of the source, which hits with chance
    `hit_p`. window_s: the fight, which bounds uses that never count. action_ms: the source's attack or cast time."""
    use_s, busy = Fraction(use_s), p.use_ms / 1000
    each = use_s * (100 + repeat_time_percent * p.repeats) / 100  # a Repeat makes the use longer (client text)
    ms = p.cooldown_ms + int(Fraction(int(action_ms) * p.added_pct, 100))
    if p.cooldown_cap_ms:
        ms = min(ms, p.cooldown_cap_ms)
    wait = Fraction(trd._tick(ms, p.recovery), 10 ** 6) if ms else Fraction(0)
    most = empowered_uses.room(window_s, busy, each)
    if p.lasts_ms is not None:  # the uses that start before it ends
        most = min(most, max(math.ceil(Fraction(p.lasts_ms, 1000) / each), 0))
    strikes = Fraction(0)
    if p.combo:  # one Combo per Strike that hits; the Empowered Strike builds it too
        if not hit_p:
            raise ValueError(f"{p.skill}: the source never hits, so it builds no Combo")
        strikes = Fraction(p.combo) / Fraction(hit_p)
    uses = empowered_uses.attacks(((p.count, Fraction(1)),), p.keep, most)
    count = empowered_uses.mean(uses)
    seconds = empowered_uses.mean(uses, lambda n: max(wait, busy + n * each + max(strikes - n, 0) * use_s))
    return Cycle(seconds, count, (seconds - busy - count * each) / use_s)
