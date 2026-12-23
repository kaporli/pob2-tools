"""Warcries: Power counted in the declared layout, empowered attacks, warcry speed and cooldown, and the rotation (#368, opt-in;
`ClientScorer.score_warcry`).

Client data: the warcry skills' stats per level, cast time, cooldown and stored uses (`catalog.curse_warcry`); the Warcry keyword text
("count enemy Power within their area and Empower your subsequent Melee Attacks"); the kind of skill a warcry empowers (the skill's own
text of `warcry_empowers_per_X_monster_power`: "Empowers one [Attack] per ..." or "one [Slam]"); monster Power by rarity (Power keyword
text: normal 1, magic 2, rare 5, unique 20). The positions of the enemies and their rarities are declared (`combat.geometry.Layout`).

Executable rules (static analysis of the client at build 27491293; RVAs of function starts; stats by Stats row + 1; no code kept):
* Power counted (0x1d985d0): P100, a hundred times the Power of the enemies counted, becomes trunc(P100 x (100 + `warcry_monster_power_+%`) / 100
  x (100 + `support_echoing_cry_warcry_monster_power_+%_final`) / 100) in single precision; then a minimum from a virtual call and
  999999 with `warcries_have_infinite_power`. The minimum Power is the largest of 10 with `warcries_have_minimum_10_power`,
  `minimum_power_from_skill_specific_stat` and `minimum_power_from_quality` (0x1d99c50, slot 0x940 of the action
  classes' virtual tables, for example the one at 0x36b6598; the slot the Power function calls).
* Empowered attacks of one use (0x1d9a290): `virtual_skill_empowers_next_x_melee_attacks` + 3 when a roll under
  `chance_to_gain_3_additional_exerted_attacks_%` succeeds + a count read from the action (not traced) + the Power term + the endurance
  charge term (`warcry_exerts_x_additional_attacks_per_endurance_charge_consumed`) + the ice crystal term +
  `support_empowers_x_additional_other_skills`. Power term, with X = `warcry_empowers_per_X_monster_power` (none when X is 0): P = P100, raised
  to X x 100 when `warcry_minimum_benefit_if_monster_power_present` is set and P100 is above 0 (0x1d9a6f0); capped at
  `warcry_empowers_per_X_monster_power_mp_cap` x 100 when the cap is set; then trunc(trunc(P / 100) / X).
* An empowered attack leaves the count unchanged when a roll of 0 to 99 is under `chance_for_exerted_attacks_to_not_reduce_count_%` (0x1dd79b0,
  rolled per attack; always at 100 or more).
* `warcries_bypass_cooldown` with `is_warcry`: the use does not spend the cooldown (0x2795940).
* `virtual_skill_empowers_next_x_melee_attacks` (0x27ed8d0): `skill_empowers_next_x_melee_attacks` + for a warcry
  `warcry_empowers_next_x_melee_attacks` (+ a tribute term).
* Warcry speed `virtual_warcry_speed_+%` (0x28037d0): round half away from zero of 100 x max(0, (100 + `warcry_speed_+%` + tribute term +
  `virtual_skill_speed_+%`) / 100) x the final skill speed and Ready Stance factors - 100; a warcry's use speed is 1 + it / 100 in place of
  cast speed (0x275a911).
* Warcry cooldown: `warcry_cooldown_speed_+%` is read for a warcry (registrar 0xf8140) by the calculator of `virtual_cooldown_speed_+%`
  (0x2793f50, registered at 0xf8230), beside `base_cooldown_speed_+%`.
  This module sums the two itself (`combat.skill_timing_mods` has no warcry stats) and applies the tick rule of `combat.timing`.

Model choices (also in docs/specs/curses-warcries.md):
1. Rotation: the warcry is used again as soon as it is off cooldown and the attacks it empowered are used. One cycle is the warcry's use time,
   then the main skill at its rate; the first E uses of the cycle are empowered. Cycle = max(cooldown, use time + E / rate). The client
   states no use policy.
2. The Power counted is the Power of the declared enemies within the warcry's radius of the player (distance squared at most radius
   squared, radius units). The radius is the skill's `active_skill_base_area_of_effect_radius` scaled by the area increases as
   `combat.geometry_model.scale_radius` does.
3. The three more attacks and the attacks that do not count are rolls: the cycle and its empowered uses are averaged over whole uses
   (`combat.empowered_uses`). A count lasts at most for the whole uses the fight window has room for, which is what bounds one that is never spent (a
   chance of 100%). A warcry with no cooldown that empowers nothing leaves no time for a use, so it is not used.
4. Empowered attacks: `empowered_attack_damage_+%` is increased damage of the empowered uses; the warcry's own "Empowered Attacks Gain X% of
   damage as extra Fire / Chaos damage" is a gain-as row of those uses. Other effects of a warcry (buffs, debuffs, explosions, guard,
   rage, endurance charges) are not read and are listed.
5. A warcry whose rotation scores below never using it is not used (`WarcryScore.used`), unless `Scenario.forced`. With E fixed the score is c + k / cycle, so the
   shortest cycle that spends the empowered uses, or no use at all, is the best plan.
6. Seismic Cry empowers slams only when an enemy in range is Heavy Stunned: declared (`Scenario.heavy_stunned`). Its aftershock hits the target.

The empowered uses have no duration of their own in the client data: `base_skill_effect_duration` is the destabilise time of Infernal Cry and the link time of
Whispers of the Damned by their texts, Seismic Cry has none, and no warcry has `base_osm_duration`, the time other empowering skills state (0x15f9370).
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from fractions import Fraction

from . import empowered_uses, geometry_model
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
KEEP = "chance_for_exerted_attacks_to_not_reduce_count_%"
MIN_POWER = "warcries_have_minimum_10_power"
BYPASS = "warcries_bypass_cooldown"
UNUSABLE = "cannot_use_warcries"
SPEED = ("warcry_speed_+%", "skill_speed_+%")
COOLDOWN = "warcry_cooldown_speed_+%"
GLOBAL_COOLDOWN = "base_cooldown_speed_+%"
EMPOWERED_INC = "empowered_attack_damage_+%"
# The warcry's own gain-as of its empowered uses ("Empowered Attacks Gain {0}% of damage as extra Fire damage") -> conversion row name.
GAIN = {"infernal_cry_exerted_attack_all_damage_%_to_gain_as_fire_%": "DamageGainAsFire",
        "dark_whispers_cry_gain_all_damage_%_as_chaos": "DamageGainAsChaos"}
AFTERSHOCKS, AFTERSHOCK_FINAL = "seismic_cry_slam_skill_additional_aftershocks", "seismic_cry_slam_skill_aftershock_damage_+%_final"
EMPOWERED_WORDS = "for Empowered Attacks"  # the wording of EMPOWERED_INC: the model adds the increase itself
# Skill stats the model reads as numbers.
SKILL_READ = (RADIUS, PER_X, CAP, MINIMUM, SKILL_EMPOWERS, *GAIN, AFTERSHOCKS, AFTERSHOCK_FINAL)


def _f32(x):
    return struct.unpack("<f", struct.pack("<f", float(x)))[0]


def _half_away(x):
    x = _f32(x)
    return int(_f32(x + (-0.5 if x < 0 else 0.5)))


def _trunc(x):
    return int(x) if x >= 0 else -int(-x)


@dataclass(frozen=True)
class Scenario:
    """warcry: (effect id, gem level) or (effect id, gem level, gem quality) of the warcry the build uses.
    layout: the declared enemies (`combat.geometry.Layout`), positions in radius units (ten per metre) with the player at `origin`. rarities: {place name: "normal" | "magic" | "rare" | "unique"} (an unnamed place is
    normal). stats: extra (source, stat id, value) rows the build has (supports on the warcry, declared).
    heavy_stunned: an enemy in range is Heavy Stunned at each use. forced: score the rotation also when it loses damage."""

    warcry: tuple
    layout: object = None
    rarities: dict = None
    origin: tuple = (0, 0)
    stats: tuple = ()
    heavy_stunned: bool = False
    forced: bool = False


def _sum(rows, name):
    got = [r for r in rows if r[1] == name]
    return sum(v for _, _, v in got), got


def with_quality(stats, per_quality, quality):
    """The skill's stats with those of its gem quality: thousandths of the value per percent of quality, cut to whole."""
    if type(quality) is not int or quality < 0:
        raise ValueError("gem quality must be a whole percent, zero or more")
    return {**stats, **{s: stats.get(s, 0) + int(Fraction(v * quality, 1000)) for s, v in per_quality.items() if int(Fraction(v * quality, 1000))}}


def aftershocks(stats, own_final=0):
    """The damage the additional aftershocks of an empowered slam add, as a share of the slam's (`own_final`: the slam's own final aftershock damage)."""
    n = stats.get(AFTERSHOCKS, 0)
    return n * Fraction(100 + stats.get(AFTERSHOCK_FINAL, 0), 100) * Fraction(100 + own_final, 100)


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
    """P100 after `warcry_monster_power_+%` (0x1d985d0), single precision, truncated, then at least the minimum Power (0x1d99c50)."""
    inc, used = _sum(rows, POWER_INC)
    final, got = _sum(rows, POWER_FINAL)
    x = _f32(_f32(_f32(100 + inc) / _f32(100.0)) * _f32(p100))
    x = _f32(x * _f32(_f32(100 + final) / _f32(100.0)))
    out = _trunc(x)
    least, flag = _sum(rows, MIN_POWER)
    return max(out, 1000 if least else 0), used + got + flag


def empowered(stats, rows, p100):
    """(((attacks the count holds, probability), ...), its parts, rows read) by the client's count (0x1d9a290); see `combat.empowered_uses` for
    the attacks that do not count (`parts["kept_chance"]`)."""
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
    lucky = Fraction(min(max(chance, 0), 100), 100)
    parts = {"skill": own, "warcry_empowers": extra, "power_term": term, "chance_of_3_expected": 3 * lucky}
    count = max(own + extra + term, 0)
    counts = tuple((n, p) for n, p in ((count, 1 - lucky), (count + 3, lucky)) if p)
    keep, got = _sum(rows, KEEP)
    if keep > 0 and any(n for n, _ in counts):
        parts["kept_chance"] = min(keep, 100)
        used += got
    return counts, parts, used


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
    flag, got = _sum(rows, BYPASS)
    if flag:
        return 0, 100, got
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


def rotation(use_s, cooldown_s, uses, rate):
    """{cycle, empowered uses and share, time share of the warcry}: choice 1, averaged over `uses`, a distribution of `empowered_uses.attacks`
    (or one certain number of uses). rate: main skill uses per second."""
    if rate <= 0:
        raise ValueError("the main skill has no use rate")
    uses = uses if isinstance(uses, tuple) else ((uses, Fraction(1)),)
    count = empowered_uses.mean(uses)
    cycle = empowered_uses.mean(uses, lambda n: max(Fraction(cooldown_s), Fraction(use_s) + Fraction(n) / rate))
    if cycle <= 0:
        raise ValueError("a warcry with no use time and no cooldown has no cycle")
    total = rate * (cycle - use_s)
    share = count / total if total else Fraction(0)
    return {"cycle_s": cycle, "empowered_uses": count, "empowered_share": min(share, Fraction(1)), "warcry_time_share": Fraction(use_s) / cycle,
            "uses_per_cycle": total}


# ---------------------------------------------------------------------------------------------------------------- coverage claims

READER = "warcry model (opt-in, score_warcry)"
SOME = "read for the count of Empowered attacks; what this warcry gives them is not scored"
IN_RANGE = "declared: the enemies in range of the warcry and their rarity"
STUNNED = "declared: the enemies in range of the warcry, their rarity, and that one is Heavy Stunned"
DECLARED_REASONS = (IN_RANGE, STUNNED)
AREA = "read for the enemies counted in range; what the warcry itself does to them (its hit, Destabilise, linked fates) is not scored"
DECLARED = "a warcry's support: read only when declared in Scenario.stats"


def claims(skills):
    """({stat id: reader}, {stat id: (reader, reason)}) of the mod and passive stats `score_warcry` consumes. They act on every warcry, so they are modeled when
    what every warcry gives its Empowered attacks is scored and partial until then. skills: the collection's skills ({"id", "types", "stats"}); one the client
    marks unused is not counted. The chance to keep the count also acts on the attacks other skills empower, some of which are refused (`combat.empower`).
    `empowered_attack_damage_+%` is consumed too but keeps its status in the coverage map: other skills also empower attacks."""
    cries = [s for s in skills if "Warcry" in s["types"] and not s.get("unused")]
    refused = sorted(s["id"].removesuffix("Player") for s in cries if not any(x in s["stats"] for x in (*GAIN, AFTERSHOCKS)))
    stats = (POWER_INC, WARCRY_EMPOWERS, CHANCE_3, MIN_POWER, BYPASS, "warcry_speed_+%", COOLDOWN, "warcry_skill_area_of_effect_+%")
    why = f"scored for {len(cries) - len(refused)} of {len(cries)} warcries" + (f" (not {', '.join(refused)})" if refused else "")
    if cries and not refused:
        return {s: READER for s in stats}, {KEEP: (READER, "read for the warcries, not for every other skill that empowers attacks")}
    return {}, {s: (READER, why) for s in (*stats, KEEP)}


def support_claims():
    """({}, {stat id: (reader, reason)}): the client snapshot of the model holds no warcry supports."""
    return {}, {s: (READER, DECLARED) for s in (POWER_FINAL, KEEP)}


def skill_claims(types, stats):
    """({stat id: reader}, {stat id: (reader, reason)}) of a warcry's own stats; empty when its text states no empowered count of Power. A
    warcry whose empowered uses are scored (a gain, an aftershock) rests on declared enemies only (DECLARED_REASONS)."""
    if "Warcry" not in types or PER_X not in stats:
        return {}, {}
    why = STUNNED if AFTERSHOCKS in stats else IN_RANGE if any(s in stats for s in GAIN) else SOME
    return {}, {s: (READER, AREA if s == RADIUS and why != SOME else why) for s in SKILL_READ if s in stats}
