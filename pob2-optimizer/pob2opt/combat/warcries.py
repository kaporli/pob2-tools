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
3. The chance of three more empowered attacks is taken as its expected value (3 x chance). A chance p not to count an empowered attack makes
   E uses of the count E / (1 - p) empowered uses, the mean of the per-attack roll. A chance of 100% and a warcry with no cooldown and no
   empowered use have no cycle and are refused.
4. Empowered attacks: `empowered_attack_damage_+%` is increased damage of the empowered uses; the warcry's own "Empowered Attacks Gain X% of
   damage as extra Fire / Chaos damage" is a gain-as row of those uses. Explosions, guard, rage and endurance charges are not read and are listed.
5. What any build gets from a use (`effects`): Intimidate, Lunar Blessing's gain as cold, Debilitate, Blind, the damage per warcry used recently and the Life and
   Mana recovered. A main skill the warcry does not empower is scored when one of them exists. Each starts as the use ends, on a target in range. When a use
   empowers nothing and recovers nothing, the next one waits for the longest of them to end: using it earlier would only cost time.
6. Intimidate and Debilitate are the numbers of their keyword texts; the target takes the percent more on top of its other increases. The duration of
   Intimidate is the skill's own: no function of the client scales `warcry_intimidate_for_ms` (reader 0x15e5430).
7. Lunar Blessing: the gain is round half away of the base x (100 + `warcry_buff_effect_+%`) / 100 (0x2828ce0); the duration is the client's skill effect duration with
   `warcry_duration_+%` in its sum (0x272e9a0, 0x27313e0), plus the declared Rage's. Life and Mana on warcry: trunc(maximum x percent / 100)
   per use (0x27f0360, 0x27f06e0), as a steady rate.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from fractions import Fraction

from . import curses, geometry_model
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
INTIMIDATE = "warcry_intimidate_for_ms"
LUNAR = "wolf_lunar_blessing_all_damage_%_to_gain_as_cold_damage"
LUNAR_RAGE = "skill_lunar_blessing_extend_buff_by_X_ms_per_rage"
DURATION_BASE = "base_skill_effect_duration"
DURATION_INC = "warcry_duration_+%"
BUFF_EFFECT = "warcry_buff_effect_+%"
DEBILITATE = "warcries_debilitate_enemies_for_1_second"
BLIND = "warcries_inflict_blind"
PER_WARCRY = "damage_+%_per_warcry_used_recently"
PER_DIFFERENT = "damage_+%_per_different_warcry_used_recently"
RECOVER = {"restore_life_on_warcry_%": ("Life",), "restore_life_and_mana_on_warcry_%": ("Life", "Mana")}
WORDS = "for each time you've Warcried Recently"  # the count of PER_WARCRY's own hit row; the model adds the percent itself
# The warcry's own gain-as of its empowered uses ("Empowered Attacks Gain {0}% of damage as extra Fire damage") -> conversion row name.
GAIN = {"infernal_cry_exerted_attack_all_damage_%_to_gain_as_fire_%": "DamageGainAsFire",
        "dark_whispers_cry_gain_all_damage_%_as_chaos": "DamageGainAsChaos"}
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
    normal). stats: extra (source, stat id, value) rows the build has (supports on the warcry, declared). rage: the Rage a use of Lunar Blessing
    spends on its duration. counts: as `combat.curses.Scenario`."""

    warcry: tuple
    layout: object = None
    rarities: dict = None
    origin: tuple = (0, 0)
    stats: tuple = ()
    rage: int = 0
    counts: dict | None = None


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
    """P100 after `warcry_monster_power_+%` (0x1d985d0), single precision, truncated, then at least the minimum Power (0x1d99c50)."""
    inc, used = _sum(rows, POWER_INC)
    final, got = _sum(rows, POWER_FINAL)
    x = _f32(_f32(_f32(100 + inc) / _f32(100.0)) * _f32(p100))
    x = _f32(x * _f32(_f32(100 + final) / _f32(100.0)))
    out = _trunc(x)
    least, flag = _sum(rows, MIN_POWER)
    return max(out, 1000 if least else 0), used + got + flag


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
    count = own + extra + term + lucky
    keep, got = _sum(rows, KEEP)
    if count and keep > 0:
        if keep >= 100:
            raise ValueError("no empowered attack is ever counted (chance of 100%): the rotation has no cycle")
        parts["kept_chance"] = keep
        count = count / Fraction(100 - keep, 100)
        used += got
    return count, parts, used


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
    return cooldown_of(cooldown_ms, stored, rows, (GLOBAL_COOLDOWN, COOLDOWN))


def cooldown_of(cooldown_ms, stored, rows, names):
    """(microseconds, recovery percent, rows read): the cooldown over 100 + the named recovery stats, by the tick rule of `combat.timing`."""
    inc, used = 0, []
    for name in names:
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
    if not count and not cooldown_s:
        raise ValueError("a warcry with no cooldown and no empowered use has no cycle")
    attack_time = Fraction(count) / rate
    cycle = max(Fraction(cooldown_s), Fraction(use_s) + attack_time)
    if cycle <= 0:
        raise ValueError("a warcry with no use time and no cooldown has no cycle")
    uses = rate * (cycle - use_s)
    share = Fraction(count) / uses if uses else Fraction(0)
    return {"cycle_s": cycle, "empowered_share": min(share, Fraction(1)), "warcry_time_share": Fraction(use_s) / cycle,
            "uses_per_cycle": uses}


def effects(stats, rows, debuffs, rage=0, types=(), counts=None):
    """({"timed": [{name, seconds, what it does}], "recover": {pool: percent of the maximum per use}, "read": skill stats}, rows read): what one use gives
    besides empowered attacks (choices 5 to 7). debuffs: the keyword texts of the snapshot."""
    timed, read, used = [], [], []
    if stats.get(INTIMIDATE):
        d = debuffs["Intimidate"]
        timed.append({"name": "Intimidate", "seconds": Fraction(int(stats[INTIMIDATE]), 1000), "taken": d["taken_percent"], "dealt_less": d["dealt_less_percent"]})
        read.append(INTIMIDATE)
    if stats.get(LUNAR):
        inc, got = _sum(rows, BUFF_EFFECT)
        used += got
        ms, got = curses.skill_duration_ms(stats[DURATION_BASE], rows, (DURATION_INC,), counts, types)
        used += got
        ms += rage * stats.get(LUNAR_RAGE, 0)
        value = _half_away(_f32(stats[LUNAR]) * _f32(_f32(100 + inc) / _f32(100.0)))
        timed.append({"name": "Lunar Blessing", "seconds": Fraction(ms, 1000), "gain": (("DamageGainAsCold", value),)})
        read += [LUNAR, DURATION_BASE, *((LUNAR_RAGE,) if rage else ())]
    for stat, name in ((DEBILITATE, "Debilitate"), (BLIND, "Blind")):
        on, got = _sum(rows, stat)
        if on:
            d = debuffs[name]
            what = {"dealt_less": d["dealt_less_percent"]} if name == "Debilitate" else {"accuracy_less": d["less_percent"], "evasion_less": d["less_percent"]}
            timed.append({"name": name, "seconds": Fraction(d["seconds"]), **what})
            used += got
    for stat, name in ((PER_WARCRY, "warcried recently"), (PER_DIFFERENT, "a different warcry used recently")):
        inc, got = _sum(rows, stat)
        if inc:
            timed.append({"name": name, "seconds": Fraction(debuffs["Recently"]["seconds"]), "increased": inc, "stacks": stat == PER_WARCRY})
            used += got
    recover = {}
    for stat, pools in RECOVER.items():
        v, got = _sum(rows, stat)
        for pool in pools if v else ():
            recover[pool] = recover.get(pool, 0) + v
        used += got
    return {"timed": timed, "recover": recover, "read": read}, used


def spans(timed, start, cycle, cuts=()):
    """[(from, to, indexes on)] of one steady cycle: every effect starts at `start` (the end of the warcry's use) and lasts its seconds. One that lasts longer
    than the cycle is refreshed, and one that `stacks` (counts the uses of the last seconds) is listed once per use that still counts."""
    marks = {Fraction(0), Fraction(start), Fraction(cycle), *(Fraction(c) for c in cuts)}
    for e in timed:
        marks.add((start + e["seconds"]) % cycle)
    marks = sorted(m for m in marks if 0 <= m <= cycle)
    out = []
    for a, b in zip(marks, marks[1:]):
        since = a - start if a >= start else a - start + cycle  # time since the last use ended
        on = []
        for i, e in enumerate(timed):
            left = e["seconds"] - since
            if left > 0:
                on += [i] * (-(-left // cycle) if e.get("stacks") else 1)
        out.append((a, b, tuple(on)))
    return out


# ---------------------------------------------------------------------------------------------------------------- coverage claims

READER = "warcry model (opt-in, score_warcry)"
MELEE_ONLY = "read only when the main skill is a Melee Attack or Slam, the kind the warcry empowers"
IN_RANGE = "read only through the declared enemies the radius takes in"
DECLARED = "a warcry's support: read only when declared in Scenario.stats"
LUNAR_ONLY = "read for Lunar Blessing only; Ancestral Cry, Fortifying Cry and Dark Whispers have durations the model does not read"
NO_CRY = "a build that carries it is refused by score_warcry; the default score has no warcry"
RAGE = "read only with the declared Rage of the scenario"


def claims():
    """{stat id: reader} of the mod and passive stats that change the score of any main skill beside a warcry with an effect of its own (choice 5)."""
    return {s: READER for s in ("warcry_speed_+%", COOLDOWN, DEBILITATE, BLIND, PER_WARCRY, PER_DIFFERENT, *RECOVER)}


def partial_claims():
    """{stat id: (reader, reason)} of the mod and passive stats `score_warcry` consumes. `empowered_attack_damage_+%` is consumed too but keeps
    its status in the coverage map: other skills also empower attacks."""
    return {**{s: (READER, MELEE_ONLY) for s in (POWER_INC, WARCRY_EMPOWERS, CHANCE_3, KEEP, MIN_POWER, BYPASS)},
            "warcry_skill_area_of_effect_+%": (READER, IN_RANGE), DURATION_INC: (READER, LUNAR_ONLY), UNUSABLE: (READER, NO_CRY)}


def support_claims():
    """({}, {stat id: (reader, reason)}): the client snapshot of the model holds no warcry supports."""
    return {}, {s: (READER, DECLARED) for s in (POWER_FINAL, KEEP)}


def skill_claims(types, stats):
    """({stat id: reader}, {stat id: (reader, reason)}) of a warcry's own stats; empty when its text states no empowered count of Power."""
    if "Warcry" not in types:
        return {}, {}
    if LUNAR in stats:
        return {s: READER for s in (LUNAR, DURATION_BASE) if s in stats}, {LUNAR_RAGE: (READER, RAGE)} if LUNAR_RAGE in stats else {}
    own = {INTIMIDATE: READER} if INTIMIDATE in stats else {}
    if PER_X not in stats:
        return own, {}
    return own, {s: (READER, IN_RANGE if s == RADIUS else MELEE_ONLY) for s in SKILL_READ if s in stats}
