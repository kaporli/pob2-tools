"""Curses on the player: magnitude, duration, uptime and limit (#368, opt-in; `ClientScorer.score_cursed`).

Client data: the curse skills with their stats per level (`catalog.curse_warcry`: the map modifier, monster and player curses), the texts of the stats below,
and the Curse keyword text (one curse on a target by default).

Executable (static analysis, build 27491293): the client registers the sums `virtual_curse_effect_on_self_+%` (0x27d9150), `virtual_self_curse_duration_+%`
(0x2734600, with `self_curse_duration_+%_per_10_devotion` per 10 devotion), `virtual_unaffected_by_curses` (0x27f2800) and `virtual_immune_to_curses` (0x27cca70), and
no function of the client reads them: a curse is applied to the player by the server. What the sums do to a curse is therefore an engine choice.

Model choices (docs/specs/curses-warcries.md):
1. The curses are declared: effect, level and how often each is applied (None: it never runs out). The build makes one itself only when its own curses are reflected.
2. Magnitude = the curse's stat x (100 + effect on self) / 100, at least 0, rounded half away to a whole number, the form of the client's curse magnitudes.
3. Duration = the curse's x (100 + duration on self) / 100, at least 0. Uptime = min(1, duration / time between applications); curses are up independently.
4. Unaffected: the curses count, without effect. Immune: there is no curse.
5. The curses are a scenario input. Read of a curse: the stats of `READ` (resistances, armour, damage dealt, action speed, physical damage taken, accuracy); its other
   stats (Punishment's, the bleed chance, the slower expiry under Temporal Chains) are reported as unread.
6. Over the limit (the keyword text's one plus the additional ones) the curse that landed last stays. One that never runs out is put back all the time, so it keeps its
   place (of too many of those the last declared stay); the timed ones share the places left (`limited_states`).
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations, product
from math import prod

from . import curses

SCHEMA = "combat.self_curses/1"
SUFFIX = "+cursed"
EFFECT = "curse_effect_on_self_+%"
DURATION = "self_curse_duration_+%"
DURATION_DEVOTION = "self_curse_duration_+%_per_10_devotion"
UNAFFECTED = "unaffected_by_curses"
IMMUNE = "immune_to_curses"
ADDITIONAL = "number_of_additional_curses_allowed_on_self"
REFLECTED = "curses_reflected_to_self"
PER_CURSE = "damage_+%_per_active_curse_on_self"
TAKEN_FINAL = "hand_wraps_damage_taken_+%_final_while_cursed"
WORDS = "per Curse on you"
ELEMENTS = ("fire", "cold", "lightning")
RESISTS = {**{f"base_skill_buff_{t}_damage_resistance_%_to_apply": (t,) for t in (*ELEMENTS, "chaos")},
           "base_skill_buff_all_elements_resistance_%_to_apply": ELEMENTS, "base_chaos_damage_resistance_%": ("chaos",)}
ARMOUR = "base_skill_buff_total_armour_-_to_grant"
DEALT = "base_skill_buff_damage_+%_final_to_apply"
SPEED = "base_skill_debuff_action_speed_+%_final_to_inflict"
PHYSICAL = "physical_damage_taken_+%"
ACCURACY = "accuracy_rating_+%"
READ = (*RESISTS, ARMOUR, DEALT, SPEED, PHYSICAL, ACCURACY)
STATES_MAX = 6  # curses that are up only part of the time: two states each


@dataclass(frozen=True)
class Scenario:
    """curses: ((effect id, level, seconds between applications or None), ...) an enemy or a map keeps on the player. stats: extra (source, stat id, value) rows.
    counts: {"devotion": n} for the duration term per 10 devotion."""

    curses: tuple = ()
    stats: tuple = ()
    counts: dict | None = None


def magnitude(value, effect_on_self):
    x = Fraction(value) * max(Fraction(100 + effect_on_self, 100), Fraction(0))
    return int(x + Fraction(1, 2)) if x >= 0 else -int(-x + Fraction(1, 2))


def duration_on_self(rows, counts):
    """(percent, rows read, rows left for a missing count)."""
    inc, used = curses.total(rows, (DURATION,))
    per, got = curses.total(rows, (DURATION_DEVOTION,))
    if got and "devotion" not in (counts or {}):
        return inc, used, got
    return inc + per * ((counts or {}).get("devotion", 0) // 10), used + got, []


def uptime(duration_ms, on_self, every_s):
    if every_s is None:
        return Fraction(1)
    if every_s <= 0:
        raise ValueError("the time between two applications of a curse must be positive")
    kept = Fraction(duration_ms, 1000) * max(Fraction(100 + on_self, 100), Fraction(0))
    return min(Fraction(1), kept / Fraction(every_s).limit_denominator(10 ** 6))


def effects(stats, effect_on_self, scale=Fraction(1)):
    """({"resist": {type: points lost}, "armour", "dealt", "speed", "physical", "accuracy"}, stats read) of one curse on the player."""
    out, read = {"resist": {}, "armour": 0, "dealt": 0, "speed": 0, "physical": 0, "accuracy": 0}, []
    for stat, value in stats.items():
        if stat not in READ:
            continue
        read.append(stat)
        got = magnitude(Fraction(value) * scale, effect_on_self)
        if stat in RESISTS:
            for t in RESISTS[stat]:
                out["resist"][t] = out["resist"].get(t, 0) - got
        elif stat == ARMOUR:
            out["armour"] += got
        elif stat == DEALT:
            out["dealt"] = min(100, -got)
        elif stat == PHYSICAL:
            out["physical"] += got
        elif stat == ACCURACY:
            out["accuracy"] += got
        else:
            out["speed"] = min(100, -got)
    return out, read


def limited_states(timed, slots):
    """[(probability, indexes up)] of curses put on again every so often when only `slots` of them fit (choice 6): the one that landed last stays, over the limit the
    oldest goes until it lands again. timed: [(seconds it lasts, seconds between two landings)].

    How long ago each landed is even between 0 and its interval, independent of the others. A curse is up while it lasts and fewer than `slots` landed after it; within one
    cell of the ages every order is as likely. A curse that landed later and already ran out counts as landed later."""
    if len(timed) > STATES_MAX:
        raise ValueError(f"more than {STATES_MAX} timed curses over the curse limit")
    ends = sorted({Fraction(0)} | {x for lasts, every in timed for x in (min(lasts, every), every)})
    now = {((), ()): Fraction(1)}  # (landed so far, up) from the youngest age on
    for a, b in zip(ends, ends[1:]):
        here = {i: (b - a) / every for i, (_, every) in enumerate(timed) if b <= every}
        after = {}
        for (landed, up), p in now.items():
            left = [i for i in here if i not in landed]
            for n in range(len(left) + 1):
                for new in combinations(left, n):
                    q = p * prod((here[i] for i in new), start=Fraction(1))
                    kept = list(combinations(new, min(n, max(slots - len(landed), 0))))
                    for stay in kept:
                        key = tuple(sorted((*landed, *new))), tuple(sorted((*up, *(i for i in stay if b <= timed[i][0]))))
                        after[key] = after.get(key, Fraction(0)) + q / len(kept)
        now = after
    merged = {}
    for (landed, up), p in now.items():
        if len(landed) == len(timed):
            merged[up] = merged.get(up, Fraction(0)) + p
    return sorted(((p, up) for up, p in merged.items()), key=lambda x: (len(x[1]), x[1]))


def states(uptimes):
    """[(probability, indexes up)] of independent curses."""
    if sum(0 < u < 1 for u in uptimes) > STATES_MAX:
        raise ValueError(f"more than {STATES_MAX} curses are up only part of the time")
    out = []
    for on in product((False, True), repeat=len(uptimes)):
        p = Fraction(1)
        for u, x in zip(uptimes, on):
            p *= u if x else 1 - u
        if p:
            out.append((p, tuple(i for i, x in enumerate(on) if x)))
    return out


# ---------------------------------------------------------------------------------------------------------------- coverage claims

READER = "curses on the player (opt-in, score_cursed)"
INPUT = "scenario input: the curses the enemy or the map keeps on the player (Scenario.curses); the build's own when they are reflected"


def scenario_claims():
    """{stat id: (reader, the scenario input it needs)} of the stats that change what a curse on the player does (status modeled)."""
    return {s: (READER, INPUT) for s in (EFFECT, DURATION, UNAFFECTED, IMMUNE, ADDITIONAL, TAKEN_FINAL, PER_CURSE)}


def support_claims():
    """({}, {stat id: (reader, reason)}): the support that reflects a curse also changes its magnitude, by a final the model does not read."""
    return {}, {REFLECTED: (READER, "the support's own curse magnitude final is not read")}


def claims():
    """`curses_reflected_to_self` puts the build's own curses on the player: nothing is declared."""
    return {REFLECTED: READER}


def partial_claims():
    return {DURATION_DEVOTION: (READER, "read only with a declared devotion (Scenario.counts)")}
