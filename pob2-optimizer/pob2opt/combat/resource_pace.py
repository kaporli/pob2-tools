"""How much of the fight a skill can be paid for (#316, opt-in: `ClientScorer.score_mana`). Spec: docs/specs/mana-pace.md.

The client refuses a use whose Mana cost is above the current Mana, or whose Life cost is above the current Life (0xe08a30); with
`skill_usable_with_insufficient_mana` (0x27cec30) the use goes on and pays what is left (0x21ef6f0). So a skill that spends more than it
recovers is used at full rate until the pool is empty and at the recovery's rate from then on. Over a fight of W seconds the share of the
full use rate that can be paid is

    share = min(1, (pool + passive x W) / ((cost - gained) x W))

cost and gained: per second at the full rate (gained: leech and gain on hit, which exist only while the skill is used); passive: per second
whatever the player does (regeneration, flasks, declared kills). The share is the limit over whole uses, at most one use away from them.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

# Stats that let a skill be used without enough Mana (0x27cec30): stat -> what the skill must be (None: any skill).
FREE_USE = {"melee_attacks_usable_without_mana_cost": "melee", "spells_usable_without_mana_cost": "spell"}
# Mana cost removed (0x2764f70).
NO_COST = {"no_mana_cost": None, "movement_skills_cost_no_mana": "movement"}
READER = "resource pace model (opt-in, score_mana)"


@dataclass(frozen=True)
class Resource:
    """One pool a skill pays from. pool: what may be spent; per_use: whole units of one use; drain: per second while the skill is used;
    passive, gained: recovery per second (see the module text)."""

    pool: float
    per_use: float = 0
    drain: float = 0.0
    passive: float = 0.0
    gained: float = 0.0

    def __post_init__(self):
        for f in self.__dataclass_fields__:
            v = getattr(self, f)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or (v < 0 and f != "passive"):
                raise ValueError(f"{f} must be a finite number, at least 0")


def share(resource, rate, window_s, free=False):
    """The share (0 to 1) of `rate` uses per second the pool pays for over `window_s` seconds. free: usable without enough of it."""
    if not (rate > 0 and window_s > 0):
        raise ValueError("rate and window must be positive")
    if free or not (resource.per_use or resource.drain):
        return 1.0
    if resource.per_use > resource.pool:  # not even one use can be paid
        return 0.0
    net = resource.per_use * rate + resource.drain - resource.gained
    if net <= 0:
        return 1.0
    return min(1.0, max(0.0, resource.pool + resource.passive * window_s) / (net * window_s))


def seconds_to_empty(resource, rate):
    """Seconds at the full rate until the pool is empty, None when it never is."""
    net = resource.per_use * rate + resource.drain - resource.gained - resource.passive
    return resource.pool / net if net > 0 else None


def free_use(raw, *, spell, melee):
    """The stats of the build that let this skill be used without enough Mana."""
    is_a = {"spell": spell, "melee": melee}
    return tuple(sorted({s for _, s, v in raw if v and s in FREE_USE and is_a[FREE_USE[s]]}))


def kinds():
    """{stat id: the kind of skill it names ("attack", "spell", "melee" or a client skill type; None: every skill)} of the mod and passive
    stats `score_mana` turns into dps."""
    from . import skill_timing_mods as tm
    out = {"base_maximum_mana": None, "maximum_mana_+%": None, **FREE_USE, **{s: k and k.capitalize() for s, k in NO_COST.items()}}
    out.update({s: k for s, (_, k) in (*tm.MANA_INCREASE.items(), *tm.LIFE_INCREASE.items())})
    out.update({**tm.MANA_EFFICIENCY, **tm.LIFE_EFFICIENCY, **tm.ALL_EFFICIENCY, **tm.CONVERT, tm.BASE_LIFE: None, tm.NO_ATTACK_MANA: "attack"})
    return out


TYPE = {"attack": "Attack", "spell": "Spell", "melee": "Melee"}


def claims(skills, scored, opened=(), left=()):
    """{stat id: (status, reader, reason)}. skills: {player skill id: its client types}; scored: the ids the community score takes, which are
    the ones `score_mana` paces; opened: those it takes only with the open skills snapshot, a second opt-in that never makes a stat modeled.
    partial while it leaves out a skill the stat applies to; persistent skills reserve and are not counted. left: skills that are not
    counted either (`skill_kinds.left_out`: no player can get them, they only load a shot, or the client gives them no cost)."""
    out = {}
    for stat, kind in kinds().items():
        need = TYPE.get(kind, kind)
        mine = [k for k, types in skills.items() if "Persistent" not in types and k not in left and (need is None or need in types)]
        n, more = sum(k in scored for k in mine), sum(k in opened and k not in scored for k in mine)
        what = "skills that cost something and are not persistent" if need is None else f"{need} skills"
        out[stat] = ("modeled", READER, "") if mine and n == len(mine) else ("partial", READER, f"scored for {n + more} of {len(mine)} {what}"
                                                                                      + (f", {more} of them only with the open skills snapshot (open_skills)" if more else ""))
    return out
