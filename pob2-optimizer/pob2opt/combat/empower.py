"""Skills that Empower the next uses of another skill (#329, opt-in): how many uses, what they gain, how often it can be done.

Read by `evaluation.empower_score`. The numbers are the client's (`catalog.empowering`); client sources and searches are in
docs/specs/empowering.md. Executable rules (static analysis, build 27491293, RVAs of the function starts, no code kept):

* Warcry Power (0x1d985d0): the counted Power, in hundredths, times (100 + warcry_monster_power_+%) / 100, cut to a whole hundredth.
* Uses a warcry Empowers (0x1d9a290, 0x1d9a6f0): the Power, at least the Power of one use when any is counted, at most the cap, cut to a
  whole number, integer-divided by the Power per use; plus warcry_empowers_next_x_melee_attacks (0x27ed8d0) and 3 at a chance of
  chance_to_gain_3_additional_exerted_attacks_%, both whatever the Power (0x1d9a290).
* Warcry speed (0x28037d0): 100 + warcry_speed_+% + skill speed. Warcry cooldown recovery joins the other increases (0x2793f50).
* Barrage and Unleash cooldown (0x1cade50, 0x15f9820): percent x the use time of the Empowered skill in ms / 100, cut, is added.
* An Empowered Attack does not count with a chance of chance_for_exerted_attacks_to_not_reduce_count_% (0x1dd7980).

**Model choices**: the empowering skill is used as soon as it can be and the source skill the rest of the time; the Empowered uses follow
the empowering use; the added time of Barrage and Unleash is part of the cooldown that recovery shortens; a chance not to count, or
of 3 more, is taken as its mean; charges spent to bypass a cooldown are not modelled.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from . import triggered as trd

EMPOWERED_WORDS = "for Empowered Attacks"
READER = "empowering skill model (opt-in, score_empowered)"
PER_POWER, POWER_CAP = "warcry_empowers_per_X_monster_power", "warcry_empowers_per_X_monster_power_mp_cap"
MINIMUM = "warcry_minimum_benefit_if_monster_power_present"
MORE_POWER, MORE_ATTACKS = "warcry_monster_power_+%", "warcry_empowers_next_x_melee_attacks"
THREE_MORE = "chance_to_gain_3_additional_exerted_attacks_%"
KEEP_COUNT = "chance_for_exerted_attacks_to_not_reduce_count_%"
WARCRY_SPEED, WARCRY_RECOVERY = "warcry_speed_+%", "warcry_cooldown_speed_+%"
SKILL_SPEED, CAST_SPEED = "skill_speed_+%", "base_cast_speed_+%"
LASTS = "base_osm_duration"
MODS = (MORE_POWER, MORE_ATTACKS, THREE_MORE, KEEP_COUNT, WARCRY_SPEED, WARCRY_RECOVERY)


@dataclass(frozen=True)
class Rule:
    """needs: client types of the Empowered skill (all of them). without: types it must not have. count: the stat with the number of
    uses, None for a warcry's Power rule. The rest are the stats of what an Empowered use gets. added: (percent of the use time, cap in
    ms) stats of a cooldown the Empowered use lengthens. combo: the stat with the Combo it costs. sustained: every use while a declared
    state holds. weapon: part of the client base path of the weapon the Empowered Attack must use. state: what must hold for it to
    Empower anything, declared by the caller."""

    needs: tuple
    without: tuple = ()
    count: str | None = None
    gain: tuple | None = None  # (stat, damage type)
    convert: tuple | None = None  # (stat, from, to)
    repeats: str | None = None
    repeats_less: str | None = None
    aftershocks: str | None = None
    aftershock_final: str | None = None
    added: tuple | None = None
    combo: str | None = None
    sustained: bool = False
    weapon: str | None = None
    state: str | None = None


RULES = {
    "InfernalCryPlayer": Rule(("Attack", "Melee"), gain=("infernal_cry_exerted_attack_all_damage_%_to_gain_as_fire_%", "fire")),
    "WhispersOfTheDamnedPlayer": Rule(("Attack",), gain=("dark_whispers_cry_gain_all_damage_%_as_chaos", "chaos")),
    "SeismicCryPlayer": Rule(("Attack", "Slam"), aftershocks="seismic_cry_slam_skill_additional_aftershocks",
                             aftershock_final="seismic_cry_slam_skill_aftershock_damage_+%_final", state="an enemy in range is Heavy Stunned"),
    "MantraOfDestructionPlayer": Rule(("Attack", "Strike"), count="skill_empowers_next_x_melee_attacks", weapon="Quarterstaff",
                                      gain=("mantra_of_destruction_grant_all_damage_%_to_gain_as_chaos_with_attacks", "chaos"),
                                      combo="active_skill_required_number_of_combo_stacks"),
    "BarragePlayer": Rule(("Attack", "Barrageable"), count="", repeats="empower_barrage_base_number_of_barrage_repeats",
                          repeats_less="empower_barrage_damage_-%_final_with_repeated_projectiles",
                          added=("empower_barrage_cooldown_%_of_attack_time", "empowered_barrage_maximum_cooldown_ms")),
    "UnleashPlayer": Rule(("Spell", "Unleashable"), without=("Cooldown",), count="", repeats="staff_unleash_number_of_seals_for_next_skill",
                          added=("staff_unleash_cooldown_%_of_cast_time", None)),
    "IceTippedArrowsPlayer": Rule(("Attack", "Barrageable"), without=("Sustained",), count="shearing_bolts_number_of_empowered_attacks",
                                  convert=("shearing_bolts_non_skill_base_physical_damage_%_to_convert_to_cold", "physical", "cold")),
    "ManaTempestPlayer": Rule(("Spell",), sustained=True, gain=("non_skill_base_all_damage_%_to_gain_as_lightning_with_spells_from_buff", "lightning")),
    "EternalManaTempestPlayer": Rule(("Spell",), sustained=True, gain=("non_skill_base_all_damage_%_to_gain_as_lightning_with_spells_from_buff", "lightning")),
}
REFUSED = {
    "AncestralCryPlayer": "Ancestral Boost (echoes, more damage) and the Glory that pays for it are not modelled",
    "FortifyingCryPlayer": "its Shield Wave and Guard are not modelled",
    "IntimidatePlayer": "the shockwave an Empowered hit triggers is a separate skill (TriggeredIntimidateShockwavePlayer), not scored here",
    "WolfArcticHowlPlayer": "the Cold damage it adds to Empowered Attacks is not built into the hit, and its Shapeshift is not modelled",
    "EchoingStrikesPlayer": "its afterimages strike other locations, not the target",
    "EmergencyReloadPlayer": "the bolts a reload Empowers are not in the snapshots",
    "DarkTempestPlayer": "the client marks it as unused", "MechanicalLimitsPlayer": "the client marks it as unused",
    "ImbuedAttacksPlayer": "the client marks it as unused",
    "PrimalBountyPlayer": "the Owl Feathers that trigger it are not modelled",
    "TemperWeaponPlayer": "Combust is a separate skill (TemperWeaponCombustionPlayer), not scored here, and the hammer hits are not counted",
    "ViperStrikePlayer": "Stealth, which it needs, is not modelled",
    "AlignFatePlayer": "which Spell its visages cast is not in the build",
    "FerociousRoarMetaPlayer": "its Empowered Attacks break Armour, which the hit against this enemy does not track",
    "RainOfBladesPlayer": "its falling blades are a separate skill (RainOfBladesTriggeredPlayer), not scored here",
    "SlicingWindsPlayer": "its wind wave and the Frenzy Charges that scale it are not modelled",
    "SpiritOfTheFoxPlayer": "the client marks it as unused",
    "TriggeredOverchannelPlayer": "the bonus is on its support and grows with the time channelled, which the build does not state",
    "TriskelionCascadePlayer": "its Cascades fall around the caster: how many reach the target depends on a position the build does not state",
}


@dataclass(frozen=True)
class Plan:
    """use_ms: time of one use. count: Empowered uses per use, None for all while the state holds. gain, convert: conversion rows. repeats:
    extra repeats of an Empowered use, repeat_pct: damage of each in percent. aftershocks, aftershock_pct: likewise. combo: Strikes needed."""

    skill: str
    level: int
    use_ms: Fraction
    cooldown_ms: int
    added_pct: int
    cooldown_cap_ms: int | None
    recovery: int
    count: Fraction | None
    lasts_ms: int | None
    gain: tuple = ()
    convert: tuple = ()
    repeats: int = 0
    repeat_pct: int = 100
    aftershocks: int = 0
    aftershock_pct: Fraction = Fraction(100)
    combo: int = 0
    power: Fraction | None = None


def _value(entry, stat, level, quality):
    got = trd.stat_value(entry["parts"], stat, level)
    extra = int(Fraction(entry["quality"].get(stat, 0) * quality, 1000))
    return None if got is None and not extra else (got or 0) + extra


def counted(per, cap, power, minimum, increase=0):
    """Uses a warcry Empowers for the Power it counts."""
    hundredths = int(Fraction(power) * 100 * (100 + increase) / 100)
    if hundredths <= 0:
        return 0
    if minimum:
        hundredths = max(hundredths, per * 100)
    return min(hundredths, cap * 100 if cap else hundredths) // 100 // per


def plan(snapshot, skill, level, *, quality=0, stats=(), power=1, recovery_increase=0):
    """The `Plan` of an empowering skill. stats: raw (source, stat, value) rows of the build. power: the total monster Power counted."""
    if skill in REFUSED:
        raise ValueError(f"{skill}: {REFUSED[skill]}")
    entry, rule = snapshot["effects"].get(skill), RULES.get(skill)
    if entry is None or rule is None:
        raise ValueError(f"{skill}: no rule for how it Empowers")
    if level not in entry["levels"]:
        raise ValueError(f"{skill}: no gem level {level}")
    total = {}
    for _, stat, value in stats:
        total[stat] = total.get(stat, 0) + value
    get = lambda stat: total.get(stat, 0)  # noqa: E731
    value = lambda stat: _value(entry, stat, level, quality) if stat else None  # noqa: E731
    warcry = "Warcry" in entry["types"]
    speed = 100 + get(SKILL_SPEED) + (get(WARCRY_SPEED) if warcry else get(CAST_SPEED) if "Spell" in entry["types"] else 0)
    recovery = 100 + recovery_increase + (get(WARCRY_RECOVERY) if warcry else 0) + trd.quality_value(entry, trd.RECOVERY_QUALITY, quality)
    if speed <= 0 or recovery <= 0:
        raise ValueError(f"{skill}: speed and cooldown recovery must stay above zero")
    count, counted_power = Fraction(1), None
    if rule.sustained:
        count = None
    elif rule.count is None:
        counted_power = Fraction(str(power))
        count = Fraction(counted(value(PER_POWER), value(POWER_CAP), counted_power, bool(value(MINIMUM)), get(MORE_POWER)))
        count += get(MORE_ATTACKS) + Fraction(3 * min(max(get(THREE_MORE), 0), 100), 100)
    elif rule.count:
        count = Fraction(value(rule.count))
    if count is not None and "Attack" in rule.needs:
        keep = min(max(get(KEEP_COUNT), 0), 100)
        count = None if keep == 100 and count else count / (1 - Fraction(keep, 100)) if count else count
    gain = ((f"DamageGainAs{rule.gain[1].capitalize()}", value(rule.gain[0])),) if rule.gain else ()
    convert = ((f"Skill{rule.convert[1].capitalize()}DamageConvertTo{rule.convert[2].capitalize()}", value(rule.convert[0])),) if rule.convert else ()
    ms, _ = entry["cooldown"].get(str(level), (0, 0))
    return Plan(skill, level, Fraction(entry["cast_ms"] * 100, speed), ms, value(rule.added[0]) if rule.added else 0,
                value(rule.added[1]) if rule.added and rule.added[1] else None, recovery, count, None if rule.sustained else value(LASTS), gain, convert,
                value(rule.repeats) or 0, 100 - (value(rule.repeats_less) or 0), value(rule.aftershocks) or 0,
                Fraction(100 + (value(rule.aftershock_final) or 0)), value(rule.combo) or 0, counted_power)


@dataclass(frozen=True)
class Cycle:
    seconds: Fraction  # between two uses of the empowering skill
    empowered: Fraction  # Empowered source uses per cycle
    plain: Fraction  # other source uses per cycle


def cycle(p, use_s, hit_p, repeat_time_percent):
    """The steady cycle of a plan with a source that takes `use_s` seconds a use and hits with chance `hit_p`."""
    use_s, busy = Fraction(use_s), p.use_ms / 1000
    each = use_s * (100 + repeat_time_percent * p.repeats) / 100  # a Repeat makes the use longer (client text)
    ms = p.cooldown_ms + int(Fraction(int(use_s * 1000) * p.added_pct, 100))
    if p.cooldown_cap_ms:
        ms = min(ms, p.cooldown_cap_ms)
    seconds = max(Fraction(trd._tick(ms, p.recovery), 10 ** 6) if ms else Fraction(0), busy + each)
    count = p.count
    if p.combo:  # one Combo per Strike that hits; the Empowered Strike builds it too
        if not hit_p:
            raise ValueError(f"{p.skill}: the source never hits, so it builds no Combo")
        strikes = max(Fraction(p.combo) / Fraction(hit_p), count)
        seconds = max(seconds, busy + count * each + (strikes - count) * use_s)
    room = (seconds - busy) / each
    count = room if count is None else min(count, room)
    if p.lasts_ms:
        count = min(count, max(Fraction(p.lasts_ms, 1000) / each, Fraction(1)))
    return Cycle(seconds, count, (seconds - busy - count * each) / use_s)
