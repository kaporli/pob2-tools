"""Curse duration, activation delay, uptime and the enemy effects of curses (#368, opt-in; `ClientScorer.score_curses`).

The curses are the build's `Build.buffs` of the client type AppliesCurse (#320): `combat.buffs` already scales them (curse effect, the
Blasphemy support, the less effect on rarer enemies), applies the curse limit and the level cap, and takes the per-type resistance off the
enemy. This module adds what a curse does over time and the effects `combat.buffs` leaves unread:

* duration and activation delay of each curse, by the client's own arithmetic (executable rules below);
* the time spent casting the curses and their uptime over the fight window (engine model choice 1);
* the curse effects on the enemy that are not a per-type resistance: all elemental resistances (Elemental Weakness), Total Armour
  (Vulnerability), damage dealt (Enfeeble) and action speed (Temporal Chains), each scaled by the curse's effect.

Client data: the curse skills' stats per level (`catalog.curse_warcry`, `catalog.skill_buffs`), the stat texts ("Curse inflicts {0}% to all
Elemental Resistances", "-{0} to Total Armour", "Curse makes targets deal {0}% less Damage", "Curse Slows targets by {0}%"), the Slow
keyword text (less slow on rarer monsters, the 25 percent floor), the cast time (`GrantedEffects.CastTime`).

Executable rules (static analysis of the client at build 27491293; RVAs of function starts; stats by Stats row + 1; no code kept):
* Curse activation delay, `virtual_curse_delay_duration_ms` (registered at 0x10f820, computed at 0x27ddb40): 0 with `unique_no_curse_delay`,
  or with `no_curse_delay_while_on_low_mana` while on Low Mana; else round half away from zero, in single precision, of
  `curse_delay_duration_ms` x max(0, (100 + I) / 100) x max(0, (100 + `support_focus_curse_curse_delay_+%_final`) / 100)
  x max(0, (100 + `support_ritual_curse_curse_delay_+%_final`) / 100) x max(0, (100 + F) / 100). I = `virtual_curse_delay_+%` (0x27dde90):
  `base_curse_delay_+%` + `curse_delay_+%` + trunc(tribute / 20) x `curse_delay_+%_per_20_tribute`. F = `virtual_curse_delay_+%_final`
  (registered at 0x10f8f0, computed at 0x27ddff0): 100 with `keystone_hex_master`, else 0.
* Curse duration, `curse_effect_duration` (registered at 0xde280, computed at 0x2733e60): 0 when `curse_apply_as_aura` (the curse lasts
  while the aura holds it); the largest int with `virtual_hexes_infinite_duration` (0x27db510: `curses_never_expire`); else B = `base_skill_effect_duration` +
  `virtual_additional_skill_effect_duration`, and with `fixed_skill_effect_duration` B itself; else round half away from zero of
  B x max(0, (100 + C) / 100) x max(0, (100 + Cf) / 100). C = `combined_curse_duration_+%` (0x2734130): `virtual_skill_effect_duration_+%`
  (0x27313e0: `skill_effect_duration_+%`, and `curse_skill_effect_duration_+%` for a curse skill, among others) + `virtual_skill_buff_duration_+%`
  + `base_curse_duration_+%` + the tribute terms. Cf = `combined_curse_duration_+%_final` (0x2734380): round half away of 100 x the product of
  max(0, (100 + x) / 100) over the power-charge final, `virtual_skill_effect_duration_pluspercent_final`,
  `support_impending_doom_curse_duration_+%_final` and `unique_jewel_curse_duration_+%_final`, minus 100.

Model choices (also in docs/specs/curses-warcries.md):
1. Plan: the curses are cast one after the other at the start of the fight window, in the order of `Build.buffs`; each lands its delay after
   its cast ends, and is recast so that the new curse lands as the old one ends. A curse is then up from its first landing to the end of the
   window: uptime = (window - landing) / window. The client states no recast policy. A curse held by an aura (`curse_apply_as_aura`, the
   Blasphemy support) is cast never and is up all the window.
2. Casting time: every cast of a curse takes its cast time over (100 + cast speed increases) / 100, during which the main skill is not
   used: the main skill's damage per second is scaled by (1 - casting time / window). Cast speed: `base_cast_speed_+%`, `skill_speed_+%`
   and `curse_cast_speed_+%` add (the SkillSpeed keyword text says skill speed adds with cast speed; `curse_cast_speed_+%` is read by the
   calculator of `intermediary_combined_cast_speed_+%`, 0x2712150, registered at 0xd5a00; its sum was not followed to the end).
3. Enemy effects of one curse are scaled by the curse's effect as `combat.buffs` computes it and rounded as it rounds (a resistance or an
   armour value to a whole point, half up). Total Armour does not go below 0. A slow is also lessened by the enemy's rarity (Slow keyword
   text) and never takes the enemy below the floor of its speed. Less damage dealt joins the enemy hit's `reduced_pct` (less multiplies).
4. Damage: the score is the time average over the states of the curses (each state scored with the curses that are up in it); the
   survival is run once with the enemy's hit rate and damage scaled by the time average of the slow and the less damage (the curses' uptimes
   weight them), not state by state.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from fractions import Fraction

from .modifiers import rnd

SCHEMA = "combat.curses/1"
SUFFIX = "+curses"
DELAY_BASE = "curse_delay_duration_ms"
DELAY_INC = ("base_curse_delay_+%", "curse_delay_+%")
DELAY_FINAL = ("support_focus_curse_curse_delay_+%_final", "support_ritual_curse_curse_delay_+%_final")
NO_DELAY = "unique_no_curse_delay"
HEX_MASTER = "keystone_hex_master"
DURATION_BASE = "base_skill_effect_duration"
DURATION_INC = ("skill_effect_duration_+%", "curse_skill_effect_duration_+%", "base_curse_duration_+%")
DURATION_FINAL = ("support_impending_doom_curse_duration_+%_final", "unique_jewel_curse_duration_+%_final")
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


def _f32(x):
    return struct.unpack("<f", struct.pack("<f", float(x)))[0]


def _half_away(x):
    x = _f32(x)
    return int(_f32(x + (-0.5 if x < 0 else 0.5)))


def _factor(pct):
    """max(0, (100 + pct) / 100) in single precision, as the client's clamp helper does (0x1c1b70)."""
    return max(_f32(_f32(100 + pct) / _f32(100.0)), 0.0)


@dataclass(frozen=True)
class Scenario:
    """What the build does not state. stats: extra (source, stat id, value) rows. on_low_mana: the player is on Low Mana (for
    `no_curse_delay_while_on_low_mana`; the condition is declared). cast_speed: extra cast speed increase of the curse casts, declared."""

    stats: tuple = ()
    on_low_mana: bool = False
    cast_speed: int = 0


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


def delay_ms(base, rows, on_low_mana=False):
    """The client's curse activation delay in milliseconds (0x27ddb40) and the rows read."""
    flags = {st for _, st, v in rows if v}
    if NO_DELAY in flags:
        return 0, [r for r in rows if r[1] == NO_DELAY]
    if "no_curse_delay_while_on_low_mana" in flags and on_low_mana:
        return 0, [r for r in rows if r[1] == "no_curse_delay_while_on_low_mana"]
    inc, used = total(rows, DELAY_INC)
    x = _f32(base) * _factor(inc)
    for name in DELAY_FINAL:
        v, got = total(rows, (name,))
        used += got
        x = _f32(x * _factor(v))
    hex_master = HEX_MASTER in flags
    if hex_master:
        used += [r for r in rows if r[1] == HEX_MASTER]
    x = _f32(x * _factor(100 if hex_master else 0))
    return _half_away(x), used


def duration_ms(base, rows, aura=False):
    """The client's curse duration in milliseconds (0x2733e60); 0 for a curse an aura holds. The rows read are returned too."""
    if aura:
        return 0, []
    forever = [r for r in rows if r[1] == NEVER_EXPIRE and r[2]]
    if forever:
        return INT_MAX, forever
    inc, used = total(rows, DURATION_INC)
    product = _f32(1.0)
    for name in DURATION_FINAL:
        v, got = total(rows, (name,))
        used += got
        product = _f32(product * _factor(v))
    final = _half_away(_f32(product * _f32(100.0)) - 100)
    return _half_away(_f32(_f32(base) * _factor(inc)) * _factor(final)), used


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
            out[what] = min(-v * scale, Fraction(100))
        else:
            keep = Fraction(100 - (0 if rarity == "Normal" else slow_rules[f"less_{rarity.lower()}_percent"]), 100)
            out[what] = min(-v * scale * keep, Fraction(100 - slow_rules["floor_percent_of_base_speed"]))
    return out, read


def plan(curses, window_s):
    """[(curse, landing seconds, casts, uptime)] of the plan of choice 1, and the casting seconds of the window."""
    t, out, casting = Fraction(0), [], Fraction(0)
    window = Fraction(window_s).limit_denominator(10 ** 6)
    for c, cast in curses:
        if c.aura:
            out.append((c, Fraction(0), 0, Fraction(1)))
            continue
        t += Fraction(cast, 10 ** 6)
        land = t + Fraction(c.delay_ms, 1000)
        if land >= window:
            n, up = 1, Fraction(0)
        else:
            dur = Fraction(c.duration_ms, 1000)
            n = 1 + (int(-(-(window - land) // dur)) - 1 if dur > 0 else 0)
            up = (window - land) / window
        casting += n * Fraction(cast, 10 ** 6)
        out.append((c, land, n, up))
    return out, min(casting, window)


def states(planned, window_s):
    """[(probability, effect ids up)]: the time shares of the plan, curses landing in order and staying up to the end of the window."""
    window = Fraction(window_s).limit_denominator(10 ** 6)
    marks = sorted({min(land, window) for c, land, _, up in planned if not c.aura} | {Fraction(0), window})
    out = []
    for a, b in zip(marks, marks[1:]):
        if b <= a:
            continue
        up = tuple(c.effect for c, land, _, u in planned if u > 0 and (c.aura or land <= a))
        out.append(((b - a) / window, up))
    merged = {}
    for p, up in out:
        merged[up] = merged.get(up, Fraction(0)) + p
    return [(p, up) for up, p in sorted(merged.items(), key=lambda kv: (len(kv[0]), kv[0]))]


# ---------------------------------------------------------------------------------------------------------------- coverage claims

READER = "curse model (opt-in, score_curses)"
LOW_LEVEL = "a level cap the client states only below gem level 18; from there on it is 0, no cap"
SOUL_CORE = "the client gives it only on a bonded soul core, which this model does not read; read when declared in Scenario.stats"
LOW_MANA = "read only with the declared Low Mana state of the scenario"
OTHER_USE = "the support uses the curse through another skill; the plan casts it by hand"


def claims():
    """{stat id: reader} of the mod and passive stats `score_curses` consumes for every curse the model casts: each text names curses only."""
    return {s: READER for s in ("curse_effect_+%", "number_of_additional_curses_allowed", "curse_ignores_curse_limit", NEVER_EXPIRE, NO_DELAY, "curse_delay_+%",
                                "curse_skill_effect_duration_+%", "base_curse_duration_+%")}


def partial_claims():
    return {"no_curse_delay_while_on_low_mana": (READER, LOW_MANA), "base_curse_delay_+%": (READER, SOUL_CORE)}


def support_claims():
    """({stat id: reader}, {stat id: (reader, reason)}) of the stats of the supports socketed in a curse."""
    return ({s: READER for s in ("curse_effect_+%", "support_blasphemy_curse_effect_+%_final", "curse_ignores_curse_limit", AURA,
                                 "support_impending_doom_curse_duration_+%_final", *DELAY_FINAL)},
            {"base_curse_duration_+%": (READER, OTHER_USE)})


def skill_claims(types, stats):
    """({stat id: reader}, {stat id: (reader, reason)}) of a curse skill's own stats; empty when it has no enemy effect the model reads."""
    if "AppliesCurse" not in types or not set(stats) & {*EFFECTS, *BUFFS_READ}:
        return {}, {}
    return ({s: READER for s in (*EFFECTS, *BUFFS_READ, DELAY_BASE, DURATION_BASE) if s in stats},
            {LEVEL_CAP: (READER, LOW_LEVEL)} if LEVEL_CAP in stats else {})
