"""Warcries: Power counted in the declared layout, empowered attacks, warcry speed and cooldown, and the rotation (#368, opt-in;
`ClientScorer.score_warcry`).

Client data: the warcry skills' stats per level, cast time, cooldown and stored uses (`catalog.curse_warcry`); the Warcry keyword text
("count enemy Power within their area and Empower your subsequent Melee Attacks"); the kind of skill a warcry empowers (the skill's own
text of `warcry_empowers_per_X_monster_power`: "Empowers one [Attack] per ..." or "one [Slam]"); monster Power by rarity (Power keyword
text: normal 1, magic 2, rare 5, unique 20). The positions of the enemies and their rarities are declared (`combat.geometry.Layout`).

Executable rules (static analysis of the client at build 27491293; RVAs of function starts; stats by Stats row + 1; no code kept):
* Power counted (0x1d985d0): P100, a hundred times the Power of the enemies counted, becomes trunc(P100 x (100 + `warcry_monster_power_+%`) / 100
  x (100 + `support_echoing_cry_warcry_monster_power_+%_final`) / 100) in single precision; then a minimum from a virtual call (not
  traced) and 999999 with `warcries_have_infinite_power`.
* Empowered attacks of one use (0x1d9a290): `virtual_skill_empowers_next_x_melee_attacks` + 3 when a roll under
  `chance_to_gain_3_additional_exerted_attacks_%` succeeds + a count read from the action (not traced) + the Power term + the endurance
  charge term (`warcry_exerts_x_additional_attacks_per_endurance_charge_consumed`) + the ice crystal term +
  `support_empowers_x_additional_other_skills`. Power term, with X = `warcry_empowers_per_X_monster_power` (none when X is 0): P = P100, raised
  to X x 100 when `warcry_minimum_benefit_if_monster_power_present` is set and P100 is above 0 (0x1d9a6f0); capped at
  `warcry_empowers_per_X_monster_power_mp_cap` x 100 when the cap is set; then trunc(trunc(P / 100) / X).
* `virtual_skill_empowers_next_x_melee_attacks` (0x27ed8d0): `skill_empowers_next_x_melee_attacks` + for a warcry
  `warcry_empowers_next_x_melee_attacks` (+ a tribute term).
* Warcry speed `virtual_warcry_speed_+%` (0x28037d0): round half away from zero of 100 x max(0, (100 + `warcry_speed_+%` + tribute term +
  `virtual_skill_speed_+%`) / 100) x the final skill speed and Ready Stance factors - 100; a warcry's use speed is 1 + it / 100 in place of
  cast speed (0x275a911).
* Warcry cooldown: `warcry_cooldown_speed_+%` is added to `virtual_cooldown_speed_+%` for a warcry (0x2793f50, beside `base_cooldown_speed_+%`);
  the cooldown time is then the skill timing rule of #362 (`combat.skill_timing_mods`, the tick rule of `combat.timing`).

Model choices (also in docs/specs/curses-warcries.md):
1. Rotation: the warcry is used again as soon as it is off cooldown and the attacks it empowered are used. One cycle is the warcry's use time,
   then the main skill at its rate; the first E uses of the cycle are empowered. Cycle = max(cooldown, use time + E / rate). The client
   states no use policy.
2. The Power counted is the Power of the declared enemies within the warcry's radius of the player (distance squared at most radius
   squared, radius units). The radius is the skill's `active_skill_base_area_of_effect_radius` scaled by the area increases as
   `combat.geometry_model.scale_radius` does.
3. The chance of three more empowered attacks is taken as its expected value (3 x chance).
4. Empowered attacks: `empowered_attack_damage_+%` is increased damage of the empowered uses; the warcry's own "Empowered Attacks Gain X% of
   damage as extra Fire / Chaos damage" is a gain-as row of those uses. Other effects of a warcry (buffs, debuffs, explosions, guard,
   rage, endurance charges) are not read and are listed.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from fractions import Fraction

from . import geometry_model
from .timing import _TICK_US

SCHEMA = "combat.warcries/1"
SUFFIX = "+warcry"
RADIUS = "active_skill_base_area_of_effect_radius"
AREA_INC = ("warcry_skill_area_of_effect_+%", "base_skill_area_of_effect_+%")
POWER_INC = "warcry_monster_power_+%"
POWER_FINAL = "support_echoing_cry_warcry_monster_power_+%_final"
PER_X = "warcry_empowers_per_X_monster_power"
CAP = "warcry_empowers_per_X_monster_power_mp_cap"
MINIMUM = "warcry_minimum_benefit_if_monster_power_present"
SKILL_EMPOWERS = "skill_empowers_next_x_melee_attacks"
WARCRY_EMPOWERS = "warcry_empowers_next_x_melee_attacks"
CHANCE_3 = "chance_to_gain_3_additional_exerted_attacks_%"
SPEED = ("warcry_speed_+%", "skill_speed_+%")
COOLDOWN = "warcry_cooldown_speed_+%"
GLOBAL_COOLDOWN = "base_cooldown_speed_+%"
EMPOWERED_INC = "empowered_attack_damage_+%"
# The warcry's own gain-as of its empowered uses ("Empowered Attacks Gain {0}% of damage as extra Fire damage") -> conversion row name.
GAIN = {"infernal_cry_exerted_attack_all_damage_%_to_gain_as_fire_%": "DamageGainAsFire",
        "dark_whispers_cry_gain_all_damage_%_as_chaos": "DamageGainAsChaos"}
# The build's stats this model reads (mods, passives, jewels, declared rows) and the claim of each.
READ = (POWER_INC, WARCRY_EMPOWERS, CHANCE_3, "warcry_speed_+%", COOLDOWN, "warcry_skill_area_of_effect_+%", EMPOWERED_INC)
# Skill stats the model reads as numbers.
SKILL_READ = (RADIUS, PER_X, CAP, MINIMUM, SKILL_EMPOWERS, *GAIN)


def _f32(x):
    return struct.unpack("<f", struct.pack("<f", float(x)))[0]


def _half_away(x):
    x = _f32(x)
    return int(_f32(x + (-0.5 if x < 0 else 0.5)))


def _trunc(x):
    return int(x) if x >= 0 else -int(-x)


@dataclass(frozen=True)
class Scenario:
    """warcry: (effect id, gem level) of the warcry the build uses. layout: the declared enemies (`combat.geometry.Layout`), positions in radius
    units (ten per metre) with the player at `origin`. rarities: {place name: "normal" | "magic" | "rare" | "unique"} (an unnamed place is
    normal). stats: extra (source, stat id, value) rows the build has (supports on the warcry, declared)."""

    warcry: tuple
    layout: object = None
    rarities: dict = None
    origin: tuple = (0, 0)
    stats: tuple = ()


def _sum(rows, name):
    got = [r for r in rows if r[1] == name]
    return sum(v for _, _, v in got), got


def radius(stats, rows):
    """(radius units, rows read): the skill's base radius after the area increases (`geometry_model.scale_radius`)."""
    base = stats.get(RADIUS)
    if base is None:
        raise ValueError("the warcry has no radius in the client")
    used, area = [], []
    for name in AREA_INC:
        v, got = _sum(rows, name)
        used += got
        if v:
            area.append(("build", geometry_model.AREA, "INC", v))
    return geometry_model.scale_radius(base, area), used


def power_hundred(layout, rarities, origin, r_units, power):
    """(P100, the places counted): a hundred times the Power of the declared enemies within the radius."""
    if layout is None:
        return 0, ()
    ox, oy = origin
    rarities = rarities or {}
    got, names = 0, []
    for p in layout.places:
        if (p.x - ox) ** 2 + (p.y - oy) ** 2 <= r_units ** 2:
            rarity = rarities.get(p.name, "normal")
            if rarity not in power:
                raise ValueError(f"rarity of {p.name} must be one of {tuple(power)}")
            got += 100 * power[rarity]
            names.append(p.name)
    return got, tuple(names)


def scaled_power(p100, rows):
    """P100 after `warcry_monster_power_+%` (0x1d985d0), single precision, truncated."""
    inc, used = _sum(rows, POWER_INC)
    final, got = _sum(rows, POWER_FINAL)
    x = _f32(_f32(_f32(100 + inc) / _f32(100.0)) * _f32(p100))
    x = _f32(x * _f32(_f32(100 + final) / _f32(100.0)))
    return _trunc(x), used + got


def empowered(stats, rows, p100):
    """(expected empowered uses of one warcry, its parts, rows read) by the client's count (0x1d9a290)."""
    own = stats.get(SKILL_EMPOWERS, 0)
    extra, used = _sum(rows, WARCRY_EMPOWERS)
    chance, got = _sum(rows, CHANCE_3)
    used += got
    x = stats.get(PER_X, 0)
    term = 0
    if x:
        p = p100
        if stats.get(MINIMUM) and p > 0:
            p = max(p, x * 100)
        cap = stats.get(CAP, 0)
        if cap:
            p = min(p, cap * 100)
        term = (p // 100) // x
    lucky = Fraction(3 * min(max(chance, 0), 100), 100)
    parts = {"skill": own, "warcry_empowers": extra, "power_term": term, "chance_of_3_expected": lucky}
    return own + extra + term + lucky, parts, used


def use_us(cast_ms, rows):
    """(microseconds of one use, warcry speed percent, rows read): cast time over 1 + `virtual_warcry_speed_+%` / 100 (0x28037d0, 0x275a911),
    rounded up to the microsecond as `combat.timing` does for casts."""
    inc, used = 0, []
    for name in SPEED:
        v, got = _sum(rows, name)
        inc += v
        used += got
    speed = _half_away(_f32(_f32(100.0) * max(_f32(_f32(100 + inc) / _f32(100.0)), 0.0)) - 100)
    pct = 100 + speed
    if pct <= 0:
        raise ValueError("warcry speed leaves no positive rate")
    return -(-cast_ms * 1000 * 100 // pct), speed, used


def cooldown_us(cooldown_ms, stored, rows):
    """(microseconds of the cooldown, recovery percent, rows read): the recovery is 100 + `base_cooldown_speed_+%` + `warcry_cooldown_speed_+%`
    (0x2793f50); the time is the tick rule of `combat.timing` (rounded up to the tick for one stored use)."""
    inc, used = 0, []
    for name in (GLOBAL_COOLDOWN, COOLDOWN):
        v, got = _sum(rows, name)
        inc += v
        used += got
    rec = 100 + inc
    if rec <= 0:
        raise ValueError("cooldown recovery leaves no positive rate")
    if not cooldown_ms:
        return 0, rec, used
    cd = cooldown_ms * 1000
    if stored <= 1:
        return -(-cd * 100 // (rec * _TICK_US)) * _TICK_US, rec, used
    return -(-cd * 100 // rec), rec, used


def rotation(use_s, cooldown_s, count, rate):
    """{cycle, empowered share, time share of the warcry}: choice 1. rate: main skill uses per second."""
    if rate <= 0:
        raise ValueError("the main skill has no use rate")
    attack_time = Fraction(count) / rate
    cycle = max(Fraction(cooldown_s), Fraction(use_s) + attack_time)
    if cycle <= 0:
        raise ValueError("a warcry with no use time and no cooldown has no cycle")
    uses = rate * (cycle - use_s)
    share = Fraction(count) / uses if uses else Fraction(0)
    return {"cycle_s": cycle, "empowered_share": min(share, Fraction(1)), "warcry_time_share": Fraction(use_s) / cycle,
            "uses_per_cycle": uses}
