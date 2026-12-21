"""Spirit pool, reservation, reservation efficiency and legality (#351, opt-in; scoring side only).

`pool` reads the Spirit a build has from the stats of its passives and items, the campaign rewards and the Spirit of its base items.
`resolve` reads the persistent skills a build keeps up (`Reserve`) against a `catalog.spirit_reservation` snapshot and gives what each
reserves, the total, and whether the total fits the pool. A build that reserves more Spirit than it has is not legal.

The order of the steps, the truncation of the integer steps and the rounding of the float steps are the client's (read from the
executable, `catalog.client_executable.RESERVATION`):

    base      = trunc((base reservation + additional) x support multiplier / 100)        (a skill, its level and its supports)
    base     += trunc(base x reservation_+% / 100);  base += trunc(base x reservation_+%_final / 100)
    divisor   = (100 + reservation efficiency + Spirit reservation efficiency) x (100 + combined final efficiency) / 100
    reserved  = max(0, round half away from zero (base x 100 / divisor))
    pool      = round half away from zero (base Spirit x (100 + increases) / 100)

Model choices (also in docs/specs/spirit-reservation.md), each where the client text or code does not settle it:
1. The product of the supports' reservation multipliers is kept in permyriad (the client stat is permyriad) and cut after the fourth
   decimal of the product (the stat is an integer).
2. A stat named `..._final` is a multiplier: several sources multiply, and the combined percent is cut toward zero to a whole number
   (the client passes one integer).
3. The flag stats of the efficiency kinds (`skill_is_aura_skill`, ...) are set by the client code, not by data: a skill has the flag of
   the skill type of the same name (`catalog.spirit_reservation.FLAG_TYPES`).
4. The local Spirit increase of a base item (a sceptre) rounds half away from zero per item; the client function that does it is not in
   the code read.
5. One weapon set: all worn items count (the client lets sets differ; a build declares one loadout).
6. A pool below 0 is 0.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ..catalog.hit_supports import _matches
from ..catalog.spirit_reservation import FLAG_TYPES, half_away

SCHEMA = "combat.spirit/1"
SUFFIX = "+spirit"
HUGE = 2 ** 31 - 1  # what the client reserves when the divisor is not positive
PER_SOCKETED = {"blasphemy_base_spirit_reservation_per_socketed_curse": "curse", "enduring_legacy_base_spirit_reservation_per_socketed_banner": "banner"}


@dataclass(frozen=True)
class Reserve:
    """A persistent skill the build keeps up.

    effect, level: the client granted effect id and gem level. supports: ((support effect id, level), ...) socketed in it.
    socketed: how many Curses (Blasphemy) or Banners (Enduring Legacy) are socketed in it, declared; needed by those two skills only."""

    effect: str
    level: int
    supports: tuple = ()
    socketed: int = 0

    def __post_init__(self):
        if not isinstance(self.effect, str) or type(self.level) is not int or self.level < 1:
            raise ValueError("a reservation needs an effect id and a level of at least 1")
        if not isinstance(self.supports, tuple) or not all(isinstance(s, tuple) and len(s) == 2 and isinstance(s[0], str)
                                                           and type(s[1]) is int and s[1] >= 1 for s in self.supports):
            raise ValueError("supports: ((effect id, level), ...)")
        if type(self.socketed) is not int or self.socketed < 0:
            raise ValueError("socketed must be a nonnegative int")


def _trunc(x):
    return int(x)  # Fraction and int truncate toward zero, the client's integer divide


def _sum(raw, *stats):
    return sum(v for _, s, v in raw if s in stats)


def _stat(entry, name, level):
    """The value of a reservation stat of a skill or support at `level`, or None when it has none."""
    got = entry["stats"].get(name)
    if got is None:
        return None
    if "levels" in got and str(level) in got["levels"]:
        return got["levels"][str(level)]
    return got.get("constant", 1 if got.get("implicit") else None)


def pool(snap, raw, rewards=(), items=(), attributes=None, no_spirit=False):
    """{"pool": int, "base": ..., "increase": ..., "terms": [...], "unread": [...]} the Spirit of a build.

    raw: [(source, stat id, value)] of the passives and worn items. rewards: modifier rows of the campaign rewards (name "Spirit", kind
    BASE). items: the worn items (`base_id`, `slot`). attributes: {"Str": n, "Dex": n, "Int": n} for the attribute terms."""
    terms = []
    base = Fraction(0)
    for src, s, v in raw:
        if s == "base_spirit":
            base += v
            terms.append([src, s, v])
    for r in rewards:
        if r["name"] == "Spirit" and r["kind"] == "BASE":
            base += r["value"]
            terms.append([r["source"], "base_spirit", r["value"]])
    gear = not any(s == "cannot_gain_spirit_from_equipment" and v for _, s, v in raw)
    if gear:
        for src, s, v in raw:
            if s == "base_spirit_from_equipment":
                base += v
                terms.append([src, s, v])
        for it in items:
            own = snap["item_spirit"].get(str(it.get("base_id", "")).rsplit("/", 1)[-1])
            if own:
                local = sum(v for src, s, v in raw if s == "local_spirit_+%" and src.startswith(f"item:{it['slot']}:"))
                got = half_away(Fraction(own) * (100 + local) / 100)
                base += got
                terms.append([f"item:{it['slot']}:{it.get('base_id')}", "item_spirit", got])
    elif any(s == "base_spirit_from_equipment" for _, s, _ in raw):
        terms.append(["equipment", "cannot_gain_spirit_from_equipment", 0])
    attrs = attributes or {}
    for stat, attr in (("spirit_+_if_at_least_200_strength", "Str"), ("spirit_+_if_at_least_200_intelligence", "Int"),
                       ("spirit_+_if_at_least_200_dexterity", "Dex")):
        for src, s, v in raw:
            if s == stat and attrs.get(attr, 0) >= 200:
                base += v
                terms.append([src, s, v])
    inc = Fraction(_sum(raw, "spirit_+%"))
    read = {"base_spirit", "base_spirit_from_equipment", "cannot_gain_spirit_from_equipment", "spirit_+%", "local_spirit_+%",
            "spirit_+_if_at_least_200_strength", "spirit_+_if_at_least_200_intelligence", "spirit_+_if_at_least_200_dexterity"}
    unread = sorted({s for _, s, _ in raw if s in snap["terms"]["spirit"] and s not in read})
    total = 0 if no_spirit else max(half_away(base * (100 + inc) / 100), 0)
    return {"pool": total, "base": base, "increase_percent": inc, "terms": terms, "unread": unread,
            "no_spirit": bool(no_spirit)}


def _flags(types):
    return {flag for flag, kind in FLAG_TYPES.items() if kind in types}


def efficiency(snap, raw, types):
    """(percent of reservation efficiency, [(stat, value)]) of a skill with these skill types: the base stat plus the stats of its kinds."""
    flags = _flags(set(types))
    kinds = snap["terms"]["efficiency_kinds"]
    used = []
    for stat in ("base_reservation_efficiency_+%", "reservation_efficiency_+%", "base_spirit_reservation_efficiency_+%",
                 "spirit_reservation_efficiency_+%"):
        v = _sum(raw, stat)
        if v:
            used.append((stat, v))
    for stat, flag in kinds.items():
        v = _sum(raw, stat)
        if v and flag in flags:
            used.append((stat, v))
    if "skill_creates_minions" not in flags:
        v = _sum(raw, snap["terms"]["non_minion"])
        if v:
            used.append((snap["terms"]["non_minion"], v))
    return sum(v for _, v in used), used


def _final(raw, stat):
    """A `_final` stat as one whole percent: the sources multiply (model choice 2)."""
    f = Fraction(1)
    for _, s, v in raw:
        if s == stat:
            f *= Fraction(100 + v, 100)
    return _trunc((f - 1) * 100)


def reserve_one(snap, r, raw):
    """(entry, reserved Spirit) of one persistent skill."""
    effects = snap["effects"]
    eff = effects.get(r.effect)
    if eff is None or eff["support"]:
        raise ValueError(f"{r.effect}: not a reserving skill in the client snapshot")
    levels = eff["levels"]
    if levels and str(r.level) not in levels:
        raise ValueError(f"{r.effect} has no level {r.level}")
    own = levels.get(str(r.level), [0, 100])
    types = set(eff["types"])
    entry = {"effect": r.effect, "name": eff["name"], "level": r.level, "types": sorted(types), "steps": [], "supports": []}
    notes = entry["steps"]
    for flag in ("skill_no_cost_or_reservation", "skill_no_spirit_reservation", "base_skill_no_spirit_reservation"):
        if _stat(eff, flag, r.level):
            entry["reserved"] = 0
            notes.append([flag, "reserves nothing"])
            return entry, 0
    if _stat(eff, "skill_reserves_life_instead_of_spirit", r.level):
        raise ValueError(f"{r.effect} reserves Life, not Spirit: not modelled")
    base = own[0] + (_stat(eff, "base_spirit_reservation", r.level) or 0) + (_stat(eff, "additional_base_spirit_reservation", r.level) or 0)
    notes.append(["skill", own[0]])
    for stat, kind in PER_SOCKETED.items():
        per = _stat(eff, stat, r.level)
        if per is not None:
            if r.socketed < 1:
                raise ValueError(f"{r.effect} reserves {per} per socketed {kind}: declare `socketed`")
            base += per * r.socketed
            notes.append([stat, per, r.socketed])
    if _stat(eff, "first_X_minions_have_0_base_spirit_reservation", r.level) is not None:
        entry["note"] = "first minions free (client stat first_X_minions_have_0_base_spirit_reservation): the count is not declared, not read"
    mult = Fraction(1)
    seen = set()
    for sid, lv in r.supports:
        sup = effects.get(sid)
        if sid in seen:
            raise ValueError(f"{sid}: a support is socketed once")
        seen.add(sid)
        if sup is None or not sup["support"]:
            entry["supports"].append({"effect": sid, "level": lv, "reservation": 0, "multiplier_percent": 100,
                                      "note": "no reservation or multiplier in the client"})
            continue
        if not _matches(sup["allowed"], sup["excluded"], types, sid):
            raise ValueError(f"{sid} does not support {r.effect} (client skill types)")
        row = sup["levels"].get(str(lv))
        if row is None and sup["levels"]:
            raise ValueError(f"{sid} has no level {lv}")
        add, m = row or (0, 100)
        add += (_stat(sup, "base_spirit_reservation", lv) or 0) + (_stat(sup, "additional_base_spirit_reservation", lv) or 0)
        if _stat(sup, "skill_reserves_life_instead_of_spirit", lv) or _stat(sup, "skill_reserves_X_life_permyriad_per_spirit_instead_of_spirit", lv):
            raise ValueError(f"{sid} reserves Life instead of Spirit: not modelled")
        base += add
        mult *= Fraction(m, 100)
        entry["supports"].append({"effect": sid, "level": lv, "reservation": add, "multiplier_percent": m})
    permyriad = _trunc(mult * 10000)  # model choice 1
    base = _trunc(Fraction(base * permyriad, 10000))
    notes.append(["multiplier_permyriad", permyriad])
    inc = _sum(raw, "reservation_+%")
    base += _trunc(Fraction(base * inc, 100))
    more = _final(raw, "reservation_+%_final")
    base += _trunc(Fraction(base * more, 100))
    notes.append(["increase_percent", inc])
    notes.append(["final_percent", more])
    eff_pct, used = efficiency(snap, raw, types)
    final_eff = _final(raw, "combined_reservation_efficiency_+%_final")
    divisor = Fraction(100 + eff_pct) * (100 + final_eff) / 100
    if divisor <= 0:
        reserved = HUGE if base else 0
    else:
        reserved = max(half_away(Fraction(base * 100) / divisor), 0)
    entry["efficiency_percent"] = eff_pct
    entry["efficiency_stats"] = [list(u) for u in used]
    entry["combined_final_efficiency_percent"] = final_eff
    entry["base_after_modifiers"] = base
    entry["reserved"] = reserved
    return entry, reserved


def resolve(snap, reserves, raw, pool_info):
    """The reservation of the build: {"reserved": total, "pool": Spirit, "free": pool - reserved, "legal": bool, "skills": [...]}."""
    skills, total = [], 0
    names = [r.effect for r in reserves]
    if len(set(names)) != len(names):
        raise ValueError("a persistent skill is kept up once: name each skill once")
    for r in reserves:
        entry, got = reserve_one(snap, r, raw)
        skills.append(entry)
        total += got
    have = pool_info["pool"]
    return {"schema": SCHEMA, "pool": have, "reserved": total, "free": have - total, "legal": total <= have, "skills": skills,
            "pool_terms": pool_info["terms"], "pool_base": pool_info["base"], "pool_increase_percent": pool_info["increase_percent"],
            "pool_unread": pool_info["unread"], "weapon_sets": "one loadout: every worn item counts"}


def reasons(report):
    """Why a build is not legal, else an empty list."""
    if report["legal"]:
        return []
    parts = ", ".join(f"{s['name']} {s['reserved']}" for s in report["skills"])
    return [f"reserved Spirit {report['reserved']} exceeds the Spirit pool {report['pool']} ({parts})"]


__all__ = ["Reserve", "pool", "efficiency", "reserve_one", "resolve", "reasons"]
