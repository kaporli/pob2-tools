"""Skills that detonate after a delay (#333, opt-in with the open skills snapshot, #391). See docs/specs/open-skills.md, "Delayed blasts".

The delay is the client's calculated detonation time. It changes a rate only where the client limits how many blasts wait at once:
a use at the limit leaves no new one (Earthquake), or a new one removes the oldest before it goes off (Frost Bomb).
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ..catalog import open_skills as catalog
from . import hit_kind
from .deployables import ANY_LIMIT, DOUBLE_LIMIT, TYPE_LIMITS
from .open_skills import TOTEM, _round

# The increases of the detonation time, by the client type they ask for (0x28221e0), and the support's own factor (0x2822330).
INCREASES = {"skill_detonation_time_+%": None, "melee_skill_detonation_time_+%": "Melee", "fragment_skill_detonation_time_+%": "Fragment",
             "grenade_fuse_duration_+%": "Grenade"}
FINAL = "support_fast_forward_detonation_time_+%_final"
ORBS = ("orb_skill_limit_+", "maximum_number_of_orbs_+")  # of the limit of Frost Bomb alone (0x27fbc60)
MODS = frozenset(INCREASES) | {FINAL, ANY_LIMIT, *TYPE_LIMITS, *DOUBLE_LIMIT, *ORBS}
# A use at the limit makes no new blast and leaves the ones that wait (0x1f07830). For the others no reader of the limit was found, or a new one
# removes the oldest: the player then makes no more than the limit allows.
KEEPS_OLD = frozenset({"EarthquakePlayer"})
# The one hit of a use is that of the later set: the knife changes to it as it lands (0x1f9ad20) and only its explosion was found to hit (0x1f9b000).
ONE_HIT = frozenset({"PestilentVolleyPlayer"})
INFUSED = {"ExplosiveSpearPlayer": 3}  # the set that explodes at once in place of the delayed one, for a Frenzy Charge consumed (its text)


@dataclass(frozen=True)
class Blast:
    """What the uses of a skill leave behind. part: the stat set that detonates; most: how many wait at once, None without a limit."""

    part: int
    fuse_ms: int
    most: int | None
    keeps_old: bool
    read: tuple = ()  # the (source, stat, value) rows of the build in the two numbers


def fuse_ms(base, rows, types):
    """(the detonation time in ms, rows read): the base times the summed increases, times the support's factor, rounded half away from zero. No
    factor goes below 0, that of a grenade not below 1%."""
    used = [r for r in rows if r[2] and (r[1] == FINAL or r[1] in INCREASES and INCREASES[r[1]] in (None, *types))]
    increase = sum(v for _, st, v in used if st != FINAL)
    increase = max(increase, -99 if "Grenade" in types else -100)
    return _round(base * Fraction(100 + increase, 100) * Fraction(max(100 + sum(v for _, st, v in used if st == FINAL), 0), 100)), used


def limit(base, rows, types):
    """(how many wait at once, rows read): the skill's own number, the points for its kinds, doubled (0x2761f10, 0x275d7c0)."""
    kinds = {ANY_LIMIT: types, **{s: types & set(k) for s, k in TYPE_LIMITS.items()}, **{s: types & {"Orb"} for s in ORBS}}
    used = [r for r in rows if r[2] and (kinds.get(r[1]) or r[1] in DOUBLE_LIMIT)]
    total = base + sum(v for _, st, v in used if st not in DOUBLE_LIMIT)
    return max(total * (2 if any(st in DOUBLE_LIMIT for _, st, _ in used) else 1), 0), used


def of(opened, skill, level, rows, types, charges=None, deployed=False):
    """The `Blast` of a skill of `catalog.FUSES`, else None. deployed: whether a totem uses it (`evaluation.blast_score.deployed`)."""
    if skill not in catalog.FUSES or (TOTEM in types) is not deployed:
        return None
    stat, part = catalog.FUSES[skill]
    if charges is not None and charges.charges and skill in INFUSED:
        return Blast(INFUSED[skill], 0, None, False)
    ms, used = fuse_ms(opened.value(skill, catalog.FUSE, level), rows, types)
    most = None
    if stat is not None:
        most, more = limit(opened.value(skill, stat, level), rows, types)
        used = used + more
    return Blast(part, ms, most, skill in KEEPS_OLD, tuple(tuple(r) for r in used))


def between_uses_ms(blast):
    """Milliseconds from one use to the next that let every blast go off, for a skill whose uses are nothing but their blast. -1 when none can wait."""
    if blast.most is None or blast.most < 1:
        return 0 if blast.most is None else -1
    return -(-blast.fuse_ms // blast.most)


def pace(use_s, blast, hit, after):
    """(uses per second, blasts per second) of the best way to use the skill. use_s: seconds of one use. hit, after: damage of the use's own hit and
    of its blast.

    Below the limit every use gives a blast. Above it the player either goes on, and a use at the limit gives its own hit alone, or waits, so that
    the uses fit in the time until the first blast goes off. Which is better depends on the two damages. Faster uses never lose by it."""
    fuse, most = Fraction(blast.fuse_ms, 1000), blast.most
    if most is None or fuse <= use_s * most:
        return 1 / use_s, 1 / use_s
    if blast.keeps_old:
        fits = fuse // use_s  # the uses until the first blast goes off; one more starts the next round late
        ways = [(fits / fuse, most / fuse), (1 / use_s, most / ((fits + 1) * use_s))]
    else:
        ways = [(1 / use_s, Fraction(0)), (most / fuse, most / fuse)]
    return max(ways, key=lambda w: (w[0] * hit + w[1] * after, w[0]))


def unwaited(use_s, blast):
    """Blasts per second of uses that never wait and leave nothing at the limit, as a totem's. A place that is free again is taken at most one use
    later, so this is a lower bound; it never falls with faster uses, a shorter fuse or a higher limit."""
    return min(1 / use_s, blast.most / (Fraction(blast.fuse_ms, 1000) + use_s)) if blast.most is not None else 1 / use_s


# --- what the coverage map may claim -------------------------------------------------------------------------------------------------

FAMILY = "traps and mines"  # where the map files the client types DetonatesAfterTime and Detonator
READER = "delayed blasts (opt-in open_skills)"
SECOND = "only with open_skills on"  # goes when the full mode is the default
SAME = "read, but the score of this skill does not change with it"
REPORTED = "reported (Score.gaps): it delays the first blast; no limit depends on it, so no rate changes"
GEOMETRY = "skill geometry"  # the map's reader for what `score_delivery` reads
UNPLACED = "the delivery score refuses this skill, so no score changes with it"
DEFAULT_ONLY = "moves only a stat set the open skills snapshot refuses: not covered yet when its hits land"
CORPSE = "scored by default without the corpse the skill needs; the open skills snapshot refuses it"


def scored(row):
    """Whether a row of the recorded census has a stat set that scores, by default or with the open skills snapshot."""
    after = row["before"] if row["after"] == "as before" else row["after"]
    return any("scored" in p for parts in (row["before"], after) for p in parts.values())


def refusal(row):
    """Why the hit model refuses the first stat set, for the reason of its units."""
    after = row["before"] if row["after"] == "as before" else row["after"]
    why = min(after["1"]).removeprefix("hit: ")
    return ("no hit to score: " if "deals no damage" in why else "not covered yet: ") + why


def gate(record, stat, status, reader, reason):
    """The (status, reader, reason) of a skill's own stat, by what `scripts/check_fused_skills.py` measured. record: the skill's row there. A stat of the
    hit or of the delivery model is modeled when changing it changed the score. What another opt-in reads of a skill that itself needs the
    open skills snapshot is partial."""
    if reader.startswith(hit_kind.READER) and not record.get("corpse"):  # its own run holds for these skills too (`scripts/check_hit_kind.py`)
        return status, reader, reason
    if stat in record["hit"]:
        got = "modeled", READER if status == "missing" else reader, ""
    elif stat in record.get("default_only", ()):
        got = "partial", reader, DEFAULT_ONLY
    elif stat == catalog.FUSE:
        got = "partial", READER, REPORTED
    elif status not in ("modeled", "modeled_declared", "partial"):
        return status, reader, reason
    elif record["opened"] and stat not in record["tried_hit"]:
        got = "partial", reader, "; ".join(x for x in (SECOND, "" if reason == SECOND else reason) if x)
    elif status == "modeled" and stat in {*record["tried_hit"], *record["tried_delivery"]} - set(record["delivery"]):
        got = "partial", reader, SAME
    elif status == "modeled" and reader == GEOMETRY and stat not in record["delivery"]:
        got = "partial", reader, UNPLACED
    else:
        got = status, reader, reason
    return ("partial", got[1], CORPSE) if record.get("corpse") else got


def claims(records, skills):
    """({mod stat id: (status, reader, reason)}, {support stat id: (reader, reason)}) of the stats that change the detonation time. skills: [(effect
    id, client types, stat ids)] a player can get. A stat is modeled when the score of every skill it applies to depends on the time."""
    fused = {i: set(types) for i, types, stats in skills if catalog.FUSE in stats}
    moved = {i for i in fused if catalog.FUSE in records.get(i, {}).get("hit", ())}
    melee = {i for i, types in fused.items() if "Melee" in types}
    out = {"grenade_fuse_duration_+%": ("partial", READER, REPORTED)}
    if melee & moved:
        out["melee_skill_detonation_time_+%"] = ("modeled", READER, "") if melee <= moved else (
            "partial", READER, f"changes the score of {len(melee & moved)} of {len(melee)} such skills")
    why = f"changes the score of {len(moved)} of {len(fused)} skills with a detonation time, only with open_skills on"
    return out, {FINAL: (READER, why)}
