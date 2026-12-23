"""Curse duration, activation delay, uptime and the enemy effects of curses (#368, opt-in; `ClientScorer.score_curses`).

The curses are the build's `Build.buffs` of the client type AppliesCurse (#320): `combat.buffs` already scales them (curse effect, the
Blasphemy support, the less effect on rarer enemies), applies the curse limit and the level cap, and takes the per-type resistance off the
enemy. This module adds what a curse does over time and the effects `combat.buffs` leaves unread:

* duration and activation delay of each curse, by the client's own arithmetic (executable rules below);
* the time spent casting the curses and their uptime over the fight window (engine model choice 1);
* the curse effects on the enemy that are not a per-type resistance: all elemental resistances (Elemental Weakness), Total Armour
  (Vulnerability), damage dealt (Enfeeble) and action speed (Temporal Chains), each scaled by the curse's effect.

Client data: the curse skills' stats per level (`catalog.curse_warcry`, `catalog.skill_buffs`), the stat texts of the four enemy effects, the Slow
keyword text (less slow on rarer monsters, the 25 percent floor), the cast time (`GrantedEffects.CastTime`).

Executable rules (static analysis of the client at build 27491293; RVAs of function starts; stats by Stats row + 1; no code kept):
* Curse activation delay, `virtual_curse_delay_duration_ms` (registered at 0x10f820, computed at 0x27ddb40): 0 with `unique_no_curse_delay`,
  or with `no_curse_delay_while_on_low_mana` while on Low Mana; else round half away from zero, in single precision, of
  `curse_delay_duration_ms` x max(0, (100 + I) / 100) x max(0, (100 + `support_focus_curse_curse_delay_+%_final`) / 100)
  x max(0, (100 + `support_ritual_curse_curse_delay_+%_final`) / 100) x max(0, (100 + F) / 100). I = `virtual_curse_delay_+%` (0x27dde90):
  `base_curse_delay_+%` + `curse_delay_+%` + trunc(tribute / 20) x `curse_delay_+%_per_20_tribute`. F = `virtual_curse_delay_+%_final`
  (registered at 0x10f8f0, computed at 0x27ddff0): 100 with `keystone_hex_master`, else 0.
* Curse duration, `curse_effect_duration` (registered at 0xde280, computed at 0x2733e60): 0 when `curse_apply_as_aura` (the curse lasts
  while the aura holds it); the largest int with `virtual_hexes_infinite_duration` (0x27db510: `curses_never_expire`); else B =
  `base_skill_effect_duration` + `virtual_additional_skill_effect_duration` (0x2732b30: trunc(intelligence / 100) x
  `skill_effect_duration_per_100_int` + the Blood Sacrament term), and with `fixed_skill_effect_duration` B itself; else round half away from
  zero of B x max(0, (100 + C) / 100) x max(0, (100 + Cf) / 100).
* C = `combined_curse_duration_+%` (0x2734130) = V + `virtual_skill_buff_duration_+%` + `base_curse_duration_+%` + trunc(tribute / 10) x
  `curse_duration_+%_per_10_tribute` + `curse_duration_+%_if_you_have_at_least_100_tribute` at 100 tribute or more.
* V = `virtual_skill_effect_duration_+%` (0x27313e0) = max(-99, the sum of all its terms): `skill_effect_duration_+%`,
  `skill_effect_and_damaging_ailment_duration_+%`, `malevolence_skill_effect_duration_+%`, `curse_skill_effect_duration_+%` for a curse,
  `chaos_skill_effect_duration_+%` for a Chaos skill, and the terms per tribute (10), strength (10), intelligence (100), frenzy charge and
  enemy frozen in the last 8 seconds (that product at most 40). The floor of -99 holds for V alone: C can go below -100, and the duration
  is then 0. The other terms are of other skill kinds or states; the ones a curse could meet are in NOT_READ.
* Buff duration (0x27b0800) = `buff_duration_+%` + the two terms per endurance charge, one of them counting at most 5 charges.
* Cf = `combined_curse_duration_+%_final` (0x2734380) = round half away of 100 x the product of max(0, (100 + x) / 100) - 100, over
  `skill_has_consumed_power_charge_for_curse_duration_+%_final` (0x1d79e40 sets it to the support's
  `support_consume_power_charge_to_gain_curse_duration_+%_final` when the use consumed a Power Charge), F,
  `support_impending_doom_curse_duration_+%_final` and `unique_jewel_curse_duration_+%_final`.
* F = `virtual_skill_effect_duration_pluspercent_final` (0x2732510): the same product and rounding over SKILL_FINAL.

Model choices (also in docs/specs/curses-warcries.md):
1. Plan: the curses are cast one after the other at the start of the fight window, in the order of `Build.buffs`; each lands its delay after
   its cast ends, and is recast so that the new curse lands as the old one ends, or as soon as the player is free. No cast starts that would
   land after the window, except the first of each curse. A curse is up from a landing until its duration ends or it lands again. A curse whose
   duration is not longer than its cast is cast once: keeping it up would take all of the player's time. The client states no recast policy.
   A curse held by an aura (`curse_apply_as_aura`, the Blasphemy support) is never cast and is up all the window.
2. Casting time: every cast of a curse takes its cast time over (100 + cast speed increases) / 100, during which the main skill is not
   used: the main skill's damage per second is scaled by (1 - casting time / window). Cast speed: `base_cast_speed_+%`, `skill_speed_+%`
   and `curse_cast_speed_+%` add (the SkillSpeed keyword text says skill speed adds with cast speed; `curse_cast_speed_+%` is read by the
   calculator of `intermediary_combined_cast_speed_+%`, 0x2712150, registered at 0xd5a00; its sum was not followed to the end).
3. Enemy effects of one curse are scaled by the curse's effect as `combat.buffs` computes it (the enemy's rarity included) and rounded half away from 0 to a whole
   number, the client's rule for curse magnitudes (0x2817b80 to 0x2818b70). Total Armour does not go below 0. A slow is also lessened by the enemy's rarity (Slow keyword
   text) and never takes the enemy below the floor of its speed. Less damage dealt joins the enemy hit's `reduced_pct` (less multiplies).
4. Damage: the score is the time average over the states of the curses (each state scored with the curses that are up in it); the
   survival is run once with the enemy's hit rate and damage scaled by the time average of the slow and the less damage (the curses' uptimes
   weight them), not state by state.
5. A curse applied on hit: every landing hit of the main skill applies it with its chance (`on_hit_uptime`), at the level its stat states, with the curse's own delay and
   duration and no cast. No function of the client reads these stats, so the rule is a reading. A curse the build also casts is the cast one. Several sources of one curse
   roll one by one (`combined`). With more curses than the limit, the one that landed last stays (`landed_last_states`).
6. A curse zone (`curse_apply_as_curse_zone`) is a curse whose target stays in the zone: the same delay and duration.
7. A cursed target: the more damage it takes (and Intimidate's, once) multiplies the hit; chaos resistance is taken off before penetration; a spell's gain per curse
   and the damage per curse on the enemy count the curses up in each state.
8. A player does not cast a curse when that costs dps: each curse is cast as often as gives the most dps, down to never, unless `Scenario.forced` names it (`best_casts`).
   Enfeeble and Temporal Chains help survival only, so they are cast when forced; from an aura or a hit they cost nothing and always act.
"""
from __future__ import annotations

import itertools
import struct
from dataclasses import dataclass, field
from fractions import Fraction
from math import prod

from . import geometry_model
from .modifiers import rnd

SCHEMA = "combat.curses/1"
SUFFIX = "+curses"
DELAY_BASE = "curse_delay_duration_ms"
DELAY_INC = ("base_curse_delay_+%", "curse_delay_+%")
DELAY_FINAL = ("support_focus_curse_curse_delay_+%_final", "support_ritual_curse_curse_delay_+%_final")
NO_DELAY = "unique_no_curse_delay"
HEX_MASTER = "keystone_hex_master"
LOW_MANA_DELAY = "no_curse_delay_while_on_low_mana"
DURATION_BASE = "base_skill_effect_duration"
CHAOS_DURATION = "chaos_skill_effect_duration_+%"
SKILL_INC = ("skill_effect_duration_+%", "skill_effect_and_damaging_ailment_duration_+%", "malevolence_skill_effect_duration_+%",
             "curse_skill_effect_duration_+%")          # V, floored at V_FLOOR
OTHER_INC = SKILL_INC[:-1]  # the same sum for a skill that is not a curse
SECOND_DURATION = "secondary_skill_effect_duration_+%"
CURSE_INC = ("buff_duration_+%", "base_curse_duration_+%")  # added to V in C
V_FLOOR = -99
SKILL_FINAL = ("support_reduced_duration_skill_effect_duration_+%_final", "active_skill_quality_duration_+%_final",
               "support_swift_affliction_skill_effect_and_damaging_ailment_duration_+%_final",
               "passive_mastery_more_skill_effect_duration_+%_final", "passive_mastery_less_skill_effect_duration_+%_final",
               "unique_ebb_and_flow_support_duration_+%_final", "support_more_duration_skill_effect_duration_+%_final",
               "support_limit_skill_effect_duration_+%_final", "support_chaotic_assassination_skill_effect_duration_+%_final")
CONSUME = "support_consume_power_charge_to_gain_curse_duration_+%_final"
CONSUMED = "skill_has_consumed_power_charge_for_curse_duration_+%_final"
CURSE_FINAL = ("support_impending_doom_curse_duration_+%_final", "unique_jewel_curse_duration_+%_final")
FIXED = "fixed_skill_effect_duration"
# Terms per a count of the player: stat -> (where it adds, count, divisor, most of the count, most of the product).
PER = {"skill_effect_duration_+%_per_10_tribute": ("V", "tribute", 10, None, None),
       "skill_effect_duration_+%_per_10_strength": ("V", "strength", 10, None, None),
       "skill_effect_duration_per_100_int_+%": ("V", "intelligence", 100, None, None),
       "skill_effect_duration_+%_per_removable_frenzy_charge": ("V", "frenzy_charges", 1, None, None),
       "skill_effect_duration_+%_per_enemy_frozen_last_8_seconds": ("V", "enemies_frozen_last_8_seconds", 1, None, 40),
       "curse_duration_+%_per_10_tribute": ("C", "tribute", 10, None, None),
       "curse_duration_+%_if_you_have_at_least_100_tribute": ("C", "tribute", 100, 1, None),
       "buff_effect_duration_+%_per_removable_endurance_charge": ("C", "endurance_charges", 1, None, None),
       "buff_effect_duration_+%_per_removable_endurance_charge_limited_to_5": ("C", "endurance_charges", 1, 5, None),
       "skill_effect_duration_per_100_int": ("B", "intelligence", 100, None, None),
       "curse_delay_+%_per_20_tribute": ("I", "tribute", 20, None, None)}
COUNTS = ("tribute", "strength", "intelligence", "frenzy_charges", "endurance_charges", "enemies_frozen_last_8_seconds")
# What `skill_duration` reads
DURATION_READ = (*(s for s in SKILL_INC if s != "curse_skill_effect_duration_+%"), CHAOS_DURATION, *SKILL_FINAL, FIXED,
                 *(s for s, (where, *_) in PER.items() if where in "BV"))
# Stats the calculators read for a state or a kind this model does not decide: reported, never dropped in silence.
NOT_READ = {"hex_skill_duration_+%": "the client asks whether the skill is a Hex; no curse skill of the snapshot has that type",
            "skill_effect_duration_+%_if_killed_maimed_enemy_recently": "a kill of a Maimed enemy is not modelled",
            "skill_effect_duration_+%_while_affected_by_malevolence": "the state is not modelled",
            "skill_effect_duration_+%_while_dead": "the state is not modelled",
            "blood_sacrament_duration_ms_+_per_100_life_sacrificed": "Blood Sacrifice is no curse; score_held_buffs reads its duration",
            "totemified_skill_effect_duration_+%": "a curse cast by a totem is not modelled",
            "from_stealth_batswarm_duration_+%_final": "use from stealth is not modelled"}
AURA = "curse_apply_as_aura"
NEVER_EXPIRE = "curses_never_expire"
ZONE = "curse_apply_as_curse_zone"
INT_MAX = 2 ** 31 - 1
CAST_SPEED = ("base_cast_speed_+%", "skill_speed_+%", "curse_cast_speed_+%")
# Enemy effects of curses that `combat.buffs` does not read: stat -> (effect, sign). The client texts: "Curse inflicts {0}% to all Elemental
# Resistances" (negative value: resistance taken off), "Curse inflicts -{0} to Total Armour", "Curse makes targets deal {0}% less Damage"
# (negative value), "Curse Slows targets by {0}%" (negative value: action speed).
EFFECTS = {"base_skill_buff_all_elements_resistance_%_to_apply": "elemental_resistance",
           "base_skill_buff_total_armour_-_to_grant": "armour",
           "base_skill_buff_damage_+%_final_to_apply": "damage_dealt",
           "base_skill_debuff_action_speed_+%_final_to_inflict": "action_speed"}
ELEMENTS = ("fire", "cold", "lightning")
# The per-type resistance stats `combat.buffs` applies; read here only to name them in the report.
BUFFS_READ = ("base_skill_buff_fire_damage_resistance_%_to_apply", "base_skill_buff_cold_damage_resistance_%_to_apply",
              "base_skill_buff_lightning_damage_resistance_%_to_apply", "base_skill_buff_chaos_damage_resistance_%_to_apply")
LEVEL_CAP = "skill_curses_cannot_apply_to_targets_above_level"


def f32(x):
    return struct.unpack("<f", struct.pack("<f", float(x)))[0]


def half_away(x):
    x = f32(x)
    return int(f32(x + (-0.5 if x < 0 else 0.5)))


def factor(pct):
    """max(0, (100 + pct) / 100) in single precision, as the client's clamp helper does (0x1c1b70)."""
    return max(f32(f32(100 + pct) / f32(100.0)), 0.0)


# Curses the build applies by hitting: stat -> (curse, gem level or None when the value is the level, chance percent or None when the value is the chance).
ON_HIT = {"curse_on_hit_level_10_vulnerability_%": ("VulnerabilityPlayer", 10, None), "curse_on_hit_level_flammability": ("FlammabilityPlayer", None, 100)}
# The same with no level anywhere in the client: declared in Scenario.on_hit.
ON_HIT_NO_LEVEL = ("curse_on_hit_%_temporal_chains", "curse_on_hit_%_flammability", "curse_with_enfeeble_on_hit_%_against_uncursed_enemies")
RADIUS = "active_skill_base_area_of_effect_radius"
AREA_INC = ("curse_area_of_effect_+%", "base_skill_area_of_effect_+%")
# What the build does to a cursed target.
CURSED_TAKEN = "enemies_damage_taken_+%_while_cursed"
CURSED_CHAOS = "enemies_chaos_resistance_%_while_cursed"
CURSED_INTIMIDATED = "enemies_you_curse_are_intimidated"
PER_ENEMY_CURSE = "damage_vs_cursed_enemies_per_enemy_curse_+%"
SPELL_GAIN = {"spells_gain_%_of_damage_as_extra_chaos_per_curse_on_target": "DamageGainAsChaos",
              "spells_gain_%_of_damage_as_extra_phys_per_curse_on_target": "DamageGainAsPhysical"}
PER_CURSE_WORDS = "per Curse on Enemy"
MAGNITUDE_FINAL = "coil_of_undoing_curse_magnitude_+%_final"
STATE_FLOOR = 1e-12  # a chain of landings less likely than this is left out
STATES_MOST = 20000


@dataclass(frozen=True)
class Scenario:
    """What the build does not state. on_hit: ((curse, gem level, chance percent), ...) curses each hit applies, for the stats that name no level. layout,
    centre, target: declared places (`combat.geometry.Layout`, radius units), where the curses are cast, and the name of the scored target: a curse whose radius
    does not reach it does not act. forced: True (every curse) or the effect ids to cast even when that costs dps. stats: extra (source, stat id, value) rows. on_low_mana: the player is on Low Mana (for
    `no_curse_delay_while_on_low_mana`; the condition is declared). cast_speed: extra cast speed increase of the curse casts, declared.
    counts: {count of COUNTS: whole number} for the terms per tribute, attribute or charge; the build's declared tribute and its attributes are
    used when not given. power_charge: each cast of a curse with `support_consume_power_charge_to_gain_curse_duration_+%_final` consumes one."""

    stats: tuple = ()
    on_low_mana: bool = False
    cast_speed: int = 0
    counts: dict | None = None
    power_charge: bool = False
    on_hit: tuple = ()
    layout: object = None
    centre: tuple = (0, 0)
    target: str | None = None
    forced: object = ()

    def __post_init__(self):
        if self.forced is not True and (type(self.forced) is not tuple or any(type(x) is not str for x in self.forced)):
            raise ValueError("forced must be True or a tuple of curse effect ids")
        if self.target is not None and (self.layout is None or self.target not in {p.name for p in self.layout.places}):
            raise ValueError("target must be a place of the layout")
        for k, v in (self.counts or {}).items():
            if k not in COUNTS or type(v) is not int or v < 0:
                raise ValueError(f"counts must hold whole numbers of {COUNTS}, got {k!r}: {v!r}")


@dataclass
class Curse:
    effect: str
    level: int
    cast_ms: int
    delay_ms: int
    duration_ms: int
    aura: bool
    scale: Fraction
    effects: dict = field(default_factory=dict)   # effect -> magnitude after scale
    consumed: list = field(default_factory=list)  # (source, stat, value)


def total(rows, names):
    """Sum of the named stats over [(source, stat, value)] and the rows that gave it."""
    got = [(s, st, v) for s, st, v in rows if st in names]
    return sum(v for _, _, v in got), got


def per_count(rows, where, counts):
    """(sum, rows) of the terms per a count that add at `where`. A term whose count is not known is left to `unread`."""
    out, used = 0, []
    for name, (at, count, div, most, cap) in PER.items():
        v, got = total(rows, (name,))
        if at != where or not v or count not in counts:
            continue
        n = counts[count] // div
        x = v * (n if most is None else min(n, most))
        out += x if cap is None else min(x, cap)
        used += got
    return out, used


def product(rows, names, used):
    """The client's final percent: round half away of 100 x the product of the factors, minus 100."""
    x = f32(1.0)
    for name in names:
        v, got = total(rows, (name,))
        used += got
        x = f32(x * factor(v))
    return half_away(f32(x * f32(100.0)) - 100)


_per, _product, _f32, _factor, _half_away = per_count, product, f32, factor, half_away  # the names other models import them by


def delay_ms(base, rows, on_low_mana=False, counts=None):
    """The client's curse activation delay in milliseconds (0x27ddb40) and the rows read."""
    flags = {st for _, st, v in rows if v}
    if NO_DELAY in flags:
        return 0, [r for r in rows if r[1] == NO_DELAY]
    if LOW_MANA_DELAY in flags and on_low_mana:
        return 0, [r for r in rows if r[1] == LOW_MANA_DELAY]
    inc, used = total(rows, DELAY_INC)
    more, got = per_count(rows, "I", counts or {})
    used += got
    x = f32(base) * factor(inc + more)
    for name in DELAY_FINAL:
        v, got = total(rows, (name,))
        used += got
        x = f32(x * factor(v))
    hex_master = HEX_MASTER in flags
    if hex_master:
        used += [r for r in rows if r[1] == HEX_MASTER]
    x = f32(x * factor(100 if hex_master else 0))
    return half_away(x), used


def skill_duration(rows, types=(), counts=None):
    """(flat ms, fixed, increase, final percent, rows read) of the general skill effect duration (0x27313e0, 0x2732510, 0x2732b30) for a skill
    that is not a curse; `duration_ms` has the curse's own order. fixed: the flat part alone applies."""
    counts = counts or {}
    extra, used = per_count(rows, "B", counts)
    fixed = [r for r in rows if r[1] == FIXED and r[2]]
    if fixed:
        return extra, True, 0, 0, used + fixed
    increase, got = total(rows, tuple(s for s in SKILL_INC if s in DURATION_READ) + ((CHAOS_DURATION,) if "Chaos" in types else ()))
    more, per = per_count(rows, "V", counts)
    used += got + per
    return extra, False, max(increase + more, V_FLOOR), product(rows, SKILL_FINAL, used), used


def duration_ms(base, rows, aura=False, types=(), counts=None, power_charge=False):
    """The client's curse duration in milliseconds (0x2733e60); 0 for a curse an aura holds. The rows read are returned too. types: the skill's
    client types. counts, power_charge: see `Scenario`."""
    if aura:
        return 0, []
    forever = [r for r in rows if r[1] == NEVER_EXPIRE and r[2]]
    if forever:
        return INT_MAX, forever
    counts = counts or {}
    extra, used = per_count(rows, "B", counts)
    base += extra
    fixed = [r for r in rows if r[1] == FIXED and r[2]]
    if fixed:
        return base, used + fixed
    v, got = total(rows, SKILL_INC + ((CHAOS_DURATION,) if "Chaos" in types else ()))
    used += got
    more, got = per_count(rows, "V", counts)
    used += got
    c, got = total(rows, CURSE_INC)
    used += got
    more_c, got = per_count(rows, "C", counts)
    used += got
    c += max(v + more, V_FLOOR) + more_c
    charge = product(rows, (CONSUMED, *((CONSUME,) if power_charge else ())), used)
    skill = product(rows, SKILL_FINAL, used)
    x = f32(factor(charge) * factor(skill))
    for name in CURSE_FINAL:
        f, got = total(rows, (name,))
        used += got
        x = f32(x * factor(f))
    final = half_away(f32(x * f32(100.0)) - 100)
    return half_away(f32(f32(base) * factor(c)) * factor(final)), used


def skill_duration_ms(base, rows, own=(), counts=None, types=()):
    """The client's duration of a skill's effect in milliseconds (0x272e9a0, 0x272ef40) and the rows read. own: the stats of the skill's kind that join
    the general increases (`mark_skill_duration_+%`), floored together at -99."""
    counts = counts or {}
    extra, used = per_count(rows, "B", counts)
    base += extra
    fixed = [r for r in rows if r[1] == FIXED and r[2]]
    if fixed:
        return base, used + fixed
    second = tuple(s for s in own if s == SECOND_DURATION)
    v, got = total(rows, OTHER_INC + tuple(s for s in own if s not in second) + ((CHAOS_DURATION,) if "Chaos" in types else ()))
    more, got2 = per_count(rows, "V", counts)
    late, got3 = total(rows, second)
    used = used + got + got2 + got3
    final = product(rows, SKILL_FINAL, used)
    x = f32(f32(base) * factor(max(v + more, V_FLOOR) + late))
    return half_away(f32(x * factor(final))), used


def unread(rows, types=(), counts=None, power_charge=False, on_low_mana=False):
    """[(source, stat, value, why)] of the rows the client's delay and duration calculators read and this call does not."""
    counts, out = counts or {}, []
    for source, stat, value in rows:
        why = NOT_READ.get(stat)
        if stat in PER and PER[stat][1] not in counts:
            why = f"needs the count {PER[stat][1]!r} (Scenario.counts)"
        elif stat == CHAOS_DURATION and "Chaos" not in types:
            why = "read for Chaos skills only"
        elif stat == CONSUME and not power_charge:
            why = "no Power Charge consumption is declared (Scenario.power_charge)"
        elif stat == LOW_MANA_DELAY and not on_low_mana:
            why = "Low Mana is not declared (Scenario.on_low_mana)"
        if why and value:
            out.append((source, stat, value, why))
    return out


def known(stat):
    """Whether a declared row of this stat reaches the model or its unread list; another one is refused."""
    return stat in _KNOWN


def cast_us(cast_ms, increase):
    """Microseconds of one cast: the client cast time over (100 + increase) / 100, rounded up (`combat.timing`'s rule for casts)."""
    pct = 100 + increase
    if pct <= 0:
        raise ValueError("cast speed leaves no positive rate")
    return -(-cast_ms * 1000 * 100 // pct)


def enemy_effects(stats, scale, rarity, slow_rules):
    """{effect: magnitude} of the curse stats `combat.buffs` leaves unread, scaled by the curse effect `scale` (choice 3), and the stats read."""
    out, read = {}, []
    for stat, what in EFFECTS.items():
        if stat not in stats:
            continue
        v = Fraction(stats[stat])
        read.append(stat)
        if what == "elemental_resistance":
            out[what] = rnd(-v * scale)
        elif what == "armour":
            out[what] = rnd(v * scale)
        elif what == "damage_dealt":
            out[what] = min(Fraction(rnd(-v * scale)), Fraction(100))
        else:
            keep = Fraction(100 - (0 if rarity == "Normal" else slow_rules[f"less_{rarity.lower()}_percent"]), 100)
            out[what] = min(rnd(-v * scale) * keep, Fraction(100 - slow_rules["floor_percent_of_base_speed"]))
    return out, read


def on_hit(rows, declared=()):
    """([(curse, level, chance percent)], rows read) of the curses the build's hits apply, one per source."""
    out, used = [], []
    for source, stat, value in rows:
        if stat in ON_HIT and value:
            effect, level, chance = ON_HIT[stat]
            out.append((effect, value if level is None else level, value if chance is None else chance))
            used.append((source, stat, value))
    return out + [tuple(d) for d in declared], used


def combined(sources):
    """{curse: (chance percent that a hit applies it, {level: share})} of the sources of curses on hit (choice 5): each source rolls on its own, and the level is
    that of a source in proportion to its chance. The order of the sources does not matter."""
    out = {}
    for effect in sorted({s[0] for s in sources}):
        rolls = [(level, min(max(Fraction(chance), Fraction(0)), Fraction(100))) for name, level, chance in sources if name == effect]
        missed = prod((1 - p / 100 for _, p in rolls), start=Fraction(1))
        whole, levels = sum(p for _, p in rolls), {}
        for level, p in rolls:
            if p:
                levels[level] = levels.get(level, Fraction(0)) + p / whole
        if levels:
            out[effect] = (100 * (1 - missed), dict(sorted(levels.items())))
    return out


def on_hit_uptime(chance, rate, delay_ms, duration_ms, window_s):
    """The share of the window a curse applied by hits is up (choice 5): hits land at `rate` per second from the start, each applies the curse with `chance` percent,
    it activates after its delay and lasts its duration. At a moment t it is up unless every hit in the duration before t less the delay failed."""
    window, p = Fraction(window_s).limit_denominator(10 ** 6), min(max(Fraction(chance, 100), Fraction(0)), Fraction(1))
    rate, delay, duration = Fraction(rate).limit_denominator(10 ** 6), Fraction(delay_ms, 1000), Fraction(duration_ms, 1000)
    end = window - delay
    if not p or rate <= 0 or duration <= 0 or end <= 0:
        return Fraction(0)
    duration = min(duration, end)
    first = [Fraction(k) / rate for k in range(int(end * rate) + 1)]
    marks = sorted({x for h in first for x in (h, h + duration) if x < end} | {end})
    up = 0.0 if p < 1 else Fraction(0)
    for a, b in zip(marks, marks[1:]):
        hits = int(a * rate) + 1 - (int((a - duration) * rate) + 1 if a >= duration else 0)
        up += (b - a) if p == 1 and hits else float(b - a) * (1 - float(1 - p) ** hits) if p < 1 else 0
    return Fraction(up).limit_denominator(10 ** 12) / window


def landed_last_states(planned, by_hits, rate, slots, window_s, exempt=()):
    """[(probability, effect ids up)] over the window when more curses land than the target holds (choice 5): the curse that landed last stays, over the limit the oldest
    goes, and a cast curse that went is gone until the plan casts it again.

    planned: the output of `plan`. by_hits: [(curse, chance percent)]; hits land at `rate` per second from the start. slots: the curses that fit beside the auras, which put
    theirs back all the time. exempt: curses that do not count. The state is the curses up in landing order with their ends, so the chances are exact but for states
    below STATE_FLOOR."""
    window, rate = Fraction(window_s).limit_denominator(10 ** 6), Fraction(rate).limit_denominator(10 ** 6)
    auras = tuple(c.effect for c, *_ in planned if c.aura)
    lands = {}  # moment -> ([(cast curse, end)], [(curse on hit, end, chance)])
    for c, land, *_, landed in planned:
        for land in () if c.aura or not c.duration_ms else landed:
            if land < window:
                lands.setdefault(land, ([], []))[0].append((c.effect, land + Fraction(c.duration_ms, 1000)))
    for c, chance in by_hits:
        p, delay = float(min(max(Fraction(chance, 100), Fraction(0)), Fraction(1))), Fraction(c.delay_ms, 1000)
        k = 0
        while p and rate > 0 and c.duration_ms and k / rate + delay < window:
            at = k / rate + delay
            lands.setdefault(at, ([], []))[1].append((c.effect, at + Fraction(c.duration_ms, 1000), p))
            k += 1
    marks = sorted({Fraction(0), window} | set(lands) | {end for cast, hits in lands.values() for _, end, *_ in (*cast, *hits) if end < window})
    index = {m: i for i, m in enumerate(marks)}
    now, merged = {(): 1.0}, {}

    def landed_on(state, effect, end):
        state = (*(x for x in state if x[0] != effect), (effect, end))
        counted = [x for x in state if x[0] not in exempt]
        gone = counted[:max(len(counted) - max(slots, 0), 0)]
        return tuple(x for x in state if x not in gone) if gone else state

    for i, (a, b) in enumerate(zip(marks, marks[1:])):
        after = {}
        cast, hits = lands.get(a, ((), ()))
        for state, p in now.items():
            state = tuple(x for x in state if x[1] > i)
            for effect, end in cast:
                state = landed_on(state, effect, index.get(end, len(marks)))
            for on in itertools.product((False, True), repeat=len(hits)):  # which curses this hit applies, each order of them as likely
                q = p
                for (_, _, chance), x in zip(hits, on):
                    q *= chance if x else 1 - chance
                if q <= STATE_FLOOR:
                    continue
                orders = list(itertools.permutations([h for h, x in zip(hits, on) if x]))
                for order in orders:
                    new = state
                    for effect, end, _ in order:
                        new = landed_on(new, effect, index.get(end, len(marks)))
                    after[new] = after.get(new, 0.0) + q / len(orders)
        now = after
        if len(now) > STATES_MOST:
            raise ValueError(f"curses on hit: more than {STATES_MOST} states over the curse limit")
        for state, p in now.items():
            up = auras + tuple(sorted(e for e, _ in state))
            merged[up] = merged.get(up, 0.0) + p * float(b - a)
    whole = sum(merged.values())
    shares = {up: Fraction(p / whole).limit_denominator(10 ** 12) for up, p in merged.items()}
    rest = max(shares, key=shares.get)
    shares[rest] += 1 - sum(shares.values())
    return [(p, up) for up, p in sorted(shares.items(), key=lambda kv: (len(kv[0]), kv[0])) if p]


def with_on_hit(states_, uptimes):
    """The states of the plan split by the curses hits apply, each up on its own share of the time, independent of the plan and of each other."""
    for effect, u in uptimes:
        states_ = [(p * q, up + extra) for p, up in states_ for q, extra in ((1 - u, ()), (u, (effect,))) if q]
    return states_


def radius(stats, rows):
    """(radius units or None, rows read): the curse's base radius after the area increases (`geometry_model.scale_radius`)."""
    base = stats.get(RADIUS)
    inc, used = total(rows, AREA_INC)
    if base is None:
        return None, []
    return geometry_model.scale_radius(base, [("build", geometry_model.AREA, "INC", inc)] if inc else []), used


def reached(layout, centre, r_units):
    """The names of the declared places within the radius of the curse."""
    return tuple(p.name for p in layout.places if (p.x - centre[0]) ** 2 + (p.y - centre[1]) ** 2 <= r_units ** 2)


def plan(curses, window_s, most=None):
    """([(curse, first landing seconds or None, casts, uptime, ((from, to), ...), (landing, ...))], casting seconds) of the plan of choice 1 over the window.
    most: {curse: the most casts of it}; a curse not in it is cast as often as the plan keeps it up."""
    most = most or {}
    window = Fraction(window_s).limit_denominator(10 ** 6)
    cast = [(c, Fraction(us, 10 ** 6), Fraction(c.delay_ms, 1000), Fraction(c.duration_ms, 1000)) for c, us in curses]
    lands = [[] for _ in cast]
    t, casting = Fraction(0), Fraction(0)
    due = [(Fraction(0), i) for i, (c, *_) in enumerate(cast) if not c.aura]  # (earliest start, curse)
    while due:
        start, i = min(due)
        due.remove((start, i))
        c, use, delay, duration = cast[i]
        if len(lands[i]) >= most.get(c.effect, INT_MAX):
            continue
        start = max(start, t)
        land = start + use + delay
        if lands[i] and land >= window:
            continue
        casting += max(min(start + use, window) - min(start, window), Fraction(0))
        t = start + use
        lands[i].append(land)
        if duration > use:
            due.append((land + duration - delay - use, i))
    out = []
    for (c, _, _, duration), landed in zip(cast, lands):
        if c.aura:
            out.append((c, Fraction(0), 0, Fraction(1), ((Fraction(0), window),), ()))
            continue
        spans = []
        for land in landed:
            a, b = land, min(land + duration, window)
            if b <= a:
                continue
            if spans and a <= spans[-1][1]:
                spans[-1] = (spans[-1][0], b)
            else:
                spans.append((a, b))
        out.append((c, landed[0] if landed else None, len(landed), sum((b - a for a, b in spans), Fraction(0)) / window, tuple(spans), tuple(landed)))
    return out, casting


def best_casts(curses, window_s, value, forced=()):
    """{curse: casts} that gives the largest value(most) (choice 8): from the plan that casts none and from the one that keeps every curse up, the casts of one curse
    at a time are set to their best count until nothing improves; a tie takes fewer casts. forced: curses that stay as the plan keeps them up."""
    free = [(c, us) for c, us in curses if not c.aura and c.effect not in forced]
    options = {c.effect: range(plan([(c, us)], window_s)[0][0][2] + 1) for c, us in free}
    memo = {}

    def worth(most):
        key = tuple(sorted(most.items()))
        if key not in memo:
            memo[key] = value(most)
        return memo[key]

    best = None
    for start in (dict.fromkeys(options, 0), {n: r[-1] for n, r in options.items()}):
        now, better = start, True
        while better:
            better = False
            for name, counts in options.items():
                n = max(counts, key=lambda k, m=now, e=name: (worth({**m, e: k}), -k))
                if worth({**now, name: n}) > worth(now):
                    now, better = {**now, name: n}, True
        if best is None or worth(now) > worth(best):
            best = now
    return best


def states(planned, window_s):
    """[(probability, effect ids up)]: the shares of the window the plan spends with each set of curses up."""
    window = Fraction(window_s).limit_denominator(10 ** 6)
    marks = sorted({Fraction(0), window} | {x for *_, spans, _ in planned for span in spans for x in span})
    merged = {}
    for a, b in zip(marks, marks[1:]):
        up = tuple(c.effect for c, *_, spans, _ in planned if any(x <= a < y for x, y in spans))
        merged[up] = merged.get(up, Fraction(0)) + (b - a) / window
    return [(p, up) for up, p in sorted(merged.items(), key=lambda kv: (len(kv[0]), kv[0]))]


_KNOWN = {NO_DELAY, LOW_MANA_DELAY, HEX_MASTER, NEVER_EXPIRE, FIXED, CHAOS_DURATION, CONSUME, CONSUMED, *DELAY_INC, *DELAY_FINAL, *SKILL_INC, *CURSE_INC,
          *SKILL_FINAL, *CURSE_FINAL, *PER, *NOT_READ, *CAST_SPEED, *ON_HIT, *AREA_INC, CURSED_TAKEN, CURSED_CHAOS, CURSED_INTIMIDATED, PER_ENEMY_CURSE,
          *SPELL_GAIN, MAGNITUDE_FINAL}


# ---------------------------------------------------------------------------------------------------------------- coverage claims

READER = "curse model (opt-in, score_curses)"
LOW_LEVEL = "a level cap the client states only below gem level 18; from there on it is 0, no cap"
SOUL_CORE = "the client gives it only on a bonded soul core, which this model does not read; read when declared in Scenario.stats"
LOW_MANA = "read only with the declared Low Mana state of the scenario"
CHARGE = "read only when each cast is declared to consume a Power Charge (Scenario.power_charge)"
OTHER_USE = "the support uses the curse through another skill; the plan casts it by hand"
IN_RANGE = "changes the score only through a declared layout: whether the radius reaches the target"
NO_LEVEL = "the client states no level for the curse: read when declared in Scenario.on_hit"


def claims():
    """{stat id: reader} of the mod and passive stats `score_curses` consumes for every curse the model casts: each text names curses only."""
    return {s: READER for s in ("curse_effect_+%", "number_of_additional_curses_allowed", "curse_ignores_curse_limit", NEVER_EXPIRE, NO_DELAY, "curse_delay_+%",
                                "curse_skill_effect_duration_+%", "base_curse_duration_+%", CURSED_TAKEN, CURSED_CHAOS, CURSED_INTIMIDATED, PER_ENEMY_CURSE,
                                *SPELL_GAIN, *ON_HIT)}


def partial_claims():
    return {LOW_MANA_DELAY: (READER, LOW_MANA), "base_curse_delay_+%": (READER, SOUL_CORE), AREA_INC[0]: (READER, IN_RANGE),
            **{s: (READER, NO_LEVEL) for s in ON_HIT_NO_LEVEL}}


def support_claims():
    """({stat id: reader}, {stat id: (reader, reason)}) of the stats of the supports socketed in a curse."""
    return ({s: READER for s in ("curse_effect_+%", "support_blasphemy_curse_effect_+%_final", "curse_ignores_curse_limit", AURA,
                                 "support_impending_doom_curse_duration_+%_final", *DELAY_FINAL)},
            {"base_curse_duration_+%": (READER, OTHER_USE), CONSUME: (READER, CHARGE), AREA_INC[0]: (READER, IN_RANGE)})


def skill_claims(types, stats):
    """({stat id: reader}, {stat id: (reader, reason)}) of a curse skill's own stats; empty when it has no enemy effect the model reads."""
    if "AppliesCurse" not in types or not set(stats) & {*EFFECTS, *BUFFS_READ}:
        return {}, {}
    return ({s: READER for s in (*EFFECTS, *BUFFS_READ, DELAY_BASE, DURATION_BASE) if s in stats},
            {**({LEVEL_CAP: (READER, LOW_LEVEL)} if LEVEL_CAP in stats else {}), **({RADIUS: (READER, IN_RANGE)} if RADIUS in stats else {})})
