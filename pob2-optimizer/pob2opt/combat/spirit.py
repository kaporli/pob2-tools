"""Spirit pool, reservation, reservation efficiency and legality (#351, opt-in; scoring side only).

`pool` reads the Spirit a build has from the stats of its passives and items, the campaign rewards, the Spirit of its base items and the
terms the client names (levels, life, body armour, charm slots, attributes). `resolve` reads the persistent skills a build keeps up
(`Reserve`) against a `catalog.spirit_reservation` snapshot and gives what each reserves, the total, and whether it fits the pool.

The order of the steps, the truncation of the integer steps and the float32 rounding of the last steps are the client's (read from the
executable, `catalog.client_executable.RESERVATION`):

    base      = trunc((base reservation + additional) x support multiplier / 10000)      (a skill, its level and its supports)
                with keystone_ancestral_bond on a totem skill: round(7500 / (100 + totem efficiency)) in place of the base reservation
    base     += trunc(base x reservation_+% / 100);  base += trunc(base x reservation_+%_final / 100)
    divisor   = f32(100 + Spirit efficiency + efficiency) x max((100 + combined final efficiency) / 100, 0)
    reserved  = max(0, round half away from zero (f32(base) x 100 / divisor))
    pool      = round half away from zero (f32(base Spirit) x max((100 + increases) / 100, 0) x ...), the base clamped at 0

Model choices (also in docs/specs/spirit-reservation.md), each where the client text or code does not settle it:
1. The product of the supports' reservation multipliers is kept in permyriad (the client stat is permyriad) and cut after the fourth
   decimal of the product (the stat is an integer).
2. A stat named `..._final` is a multiplier: several sources multiply, and the combined percent is cut toward zero to a whole number.
3. The flag stats of the efficiency kinds (`skill_is_aura_skill`, ...) and `skill_summons_totems` are set by the client code, not by data:
   a skill has the flag of the skill type of the same name (`catalog.spirit_reservation.FLAG_TYPES`, `TOTEM_TYPE`).
4. The local Spirit increase of a base item rounds half away from zero per item; the function that applies it is not in the code read.
   Body Armour grants X% increased Spirit scales the Spirit of the worn body armour (its base and its Spirit mods), rounded the same way.
5. One weapon set: all worn items count.
6. A skill that reserves Life instead of Spirit reserves no Spirit (client); its Life reservation is the client's function 0x27d5550
   (`catalog.client_executable.LIFE_RESERVATION`): the permyriad per Spirit times the base after the support multiplier, one truncation of
   the Life and generic increases, the Life final then the generic final, and the generic and Life efficiency only (no Spirit efficiency).
   `base_spirit_reservation_permyriad`, an unscaled term of that function, is held by no skill or support in the client data.
7. Minion skills reserve per minion beyond the first `first_X_minions_have_0_base_spirit_reservation`; the minion count is the minion model's
   (`combat.minions.summon`: minions per use) unless declared.
8. Maximum Life for the conversion and the Life terms is the build's maximum Life; Energy Shield and Evasion on body armour are the base item's.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from fractions import Fraction

from ..catalog import armour_bases
from ..catalog.hit_supports import _matches
from ..catalog.spirit_reservation import FLAG_TYPES, MULTIPLE_TYPE, TOTEM_TYPE, half_away
from ..catalog.client_executable import RESERVATION as EXE
from . import client_build

SCHEMA = "combat.spirit/2"
SUFFIX = "+spirit"
HUGE = 2 ** 31 - 1  # what the client reserves when the divisor is not positive
PER_SOCKETED = {"blasphemy_base_spirit_reservation_per_socketed_curse": "curse", "enduring_legacy_base_spirit_reservation_per_socketed_banner": "banner"}
LIFE_PER_SPIRIT = "skill_reserves_X_life_permyriad_per_spirit_instead_of_spirit"
POOL_READ = {"base_spirit", "base_spirit_from_equipment", "cannot_gain_spirit_from_equipment", "spirit_+%", "local_spirit_+%", "local_spirit",
             "local_cannot_give_spirit", "local_spirit_+_per_rune_or_soul_core", "body_armour_grants_spirit_+%", "max_life_%_as_spirit",
             "spirit_+_per_2_levels", "+1_spirit_per_X_energy_shield_on_body_armour", "+1_spirit_per_X_evasion_rating_on_body_armour",
             "ascendancy_beidats_will_spirit_+_per_X_maximum_life", "unique_prism_guardian_spirit_+_per_X_maximum_life",
             "spirit_+_per_empty_charm_slot", "spirit_+%_per_equipped_corrupted_item", "vivisection_spirit_+%_final",
             "keystone_lord_of_the_wilds", "spirit_does_not_exist", "spirit_+_if_at_least_200_strength", "spirit_+_if_at_least_200_intelligence",
             "spirit_+_if_at_least_200_dexterity", "spirit_+%_if_you_have_at_least_100_tribute", "spirit_+%_per_stackable_unique_jewel",
             "base_spirit_per_socketed_idol"}
DECLARED = ("tribute", "idols", "unique_jewels")
TACTICIAN = "tactician_spirit_reservation_+%_final_for_permanent_buffs"
HALVED = "unique_spirit_reservations_are_halved"
# The Kalguuran skills an Infiltrator steals that reserve Spirit, and the stat of the notable that frees them.
STOLEN = frozenset(("AscendancyLeylinesPlayer", "AscendancyMetaRemnantsOfKalguurPlayer"))
STOLEN_FREE = "infilitrator_stolen_kalguuran_skill_no_reservation"


def f32(x):
    """The nearest 32 bit float (the client's SSE arithmetic)."""
    return struct.unpack("<f", struct.pack("<f", x))[0]


def round_f32(x):
    """Round half away from zero as the client does: add 0.5 (or -0.5 below zero) in float32, then truncate."""
    return int(f32(f32(x) + (0.5 if x >= 0 else -0.5)))


@dataclass(frozen=True)
class Reserve:
    """A persistent skill the build keeps up.

    effect, level: the client granted effect id and gem level. supports: ((support effect id, level), ...) socketed in it.
    socketed: how many Curses (Blasphemy) or Banners (Enduring Legacy) are socketed in it, declared; needed by those two skills only.
    minions: minions of a minion skill that reserve, declared; else the minion model's count (minions per use).
    quality: the gem's quality. Its reservation stats (`GrantedEffectQualityStats`, permille per point) need the quality table
    (`catalog.aura_effects`, ClientScorer auras=)."""

    effect: str
    level: int
    supports: tuple = ()
    socketed: int = 0
    minions: int | None = None
    quality: int = 0

    def __post_init__(self):
        if not isinstance(self.effect, str) or type(self.level) is not int or self.level < 1:
            raise ValueError("a reservation needs an effect id and a level of at least 1")
        if not isinstance(self.supports, tuple) or not all(isinstance(s, tuple) and len(s) == 2 and isinstance(s[0], str)
                                                           and type(s[1]) is int and s[1] >= 1 for s in self.supports):
            raise ValueError("supports: ((effect id, level), ...)")
        if type(self.socketed) is not int or self.socketed < 0:
            raise ValueError("socketed must be a nonnegative int")
        if self.minions is not None and (type(self.minions) is not int or self.minions < 0):
            raise ValueError("minions must be a nonnegative int")
        if type(self.quality) is not int or self.quality < 0:
            raise ValueError("quality must be a nonnegative int")


def from_plan(snap, plan):
    """The `Reserve` of a meta gem from its `combat.triggers.Plan`: the meta skill at its level with the energy supports the plan read
    and its hidden support (those the Spirit snapshot knows)."""
    sup = [(e, lv) for e, lv, _, _ in plan.supports]
    if plan.support in snap["effects"]:
        sup.append((plan.support, plan.meta_level))
    return Reserve(plan.meta, plan.meta_level, tuple(dict.fromkeys(sup)))


def _trunc(x):
    return int(x)  # Fraction and int truncate toward zero, the client's integer divide


def _sum(raw, *stats):
    return sum(v for _, s, v in raw if s in stats)


def _final(raw, stat):
    """A `_final` stat as one whole percent: the sources multiply (model choice 2)."""
    f = Fraction(1)
    for _, s, v in raw:
        if s == stat:
            f *= Fraction(100 + v, 100)
    return _trunc((f - 1) * 100)


def _stat(entry, name, level):
    got = entry["stats"].get(name)
    if got is None:
        return None
    if "levels" in got and str(level) in got["levels"]:
        return got["levels"][str(level)]
    return got.get("constant", 1 if got.get("implicit") else None)


def _factor(percent):
    """max((100 + percent) / 100, 0) in float32 (the client's clamp, function 0x1c1b70)."""
    return max(f32(f32(100 + percent) / f32(100.0)), 0.0)


def pool(snap, raw, rewards=(), items=(), attributes=None, no_spirit=False, *, level=None, life=None, armour=None, empty_charm_slots=None,
         declared=None):
    """{"pool": int, "base": ..., "increase_percent": ..., "terms": [...], "unread": [...]} the Spirit of a build.

    raw: [(source, stat id, value)] of the passives and worn items. rewards: modifier rows of the campaign rewards (name "Spirit", kind
    BASE). items: the worn items (`slot`, `base_id`, `soul_cores`, `corrupted`). attributes: {"Str", "Dex", "Int"}. level: the character
    level; life: maximum Life; armour: the armour bases index (body armour Energy Shield and Evasion); empty_charm_slots: the number of
    empty charm slots. declared: {"tribute", "idols", "unique_jewels"} counts the build does not hold."""
    declared = declared or {}
    bad = [k for k in declared if k not in DECLARED]
    if bad:
        raise ValueError(f"declared spirit inputs are {DECLARED}, not {bad}")
    terms, unread = [], set()
    base = Fraction(0)

    def add(src, stat, v):
        nonlocal base
        base += v
        terms.append([src, stat, v])

    for src, s, v in raw:
        if s == "base_spirit":
            add(src, s, v)
    for r in rewards:
        if r["name"] == "Spirit" and r["kind"] == "BASE":
            add(r["source"], "base_spirit", r["value"])
    if any(s == "cannot_gain_spirit_from_equipment" and v for _, s, v in raw):
        if any(s in ("base_spirit_from_equipment", "local_spirit") for _, s, _ in raw) or items:
            terms.append(["equipment", "cannot_gain_spirit_from_equipment", 0])
    else:
        grants = _sum(raw, "body_armour_grants_spirit_+%")
        for it in items:
            slot = it["slot"]
            mine = f"item:{slot}:"
            flat = sum(v for src, s, v in raw if s == "base_spirit_from_equipment" and src.startswith(mine))
            own = snap["item_spirit"].get(str(it.get("base_id", "")).rsplit("/", 1)[-1], 0)
            own += sum(v for src, s, v in raw if s == "local_spirit" and src.startswith(mine))
            sockets = len(it.get("soul_cores", ())) + len(it.get("runes", ()))
            own += sockets * sum(v for src, s, v in raw if s == "local_spirit_+_per_rune_or_soul_core" and src.startswith(mine))
            if any(s == "local_cannot_give_spirit" and v and src.startswith(mine) for src, s, v in raw):
                if own:
                    terms.append([f"item:{slot}", "local_cannot_give_spirit", -own])
                own = 0
            local = sum(v for src, s, v in raw if s == "local_spirit_+%" and src.startswith(mine))
            got = half_away(Fraction(own) * (100 + local) / 100) + flat
            if slot == "Body Armour" and grants and got:
                got = half_away(Fraction(got) * (100 + grants) / 100)
            if got:
                add(f"item:{slot}:{it.get('base_id')}", "item_spirit", got)
        for src, s, v in raw:
            if s == "base_spirit_from_equipment" and not any(src.startswith(f"item:{it['slot']}:") for it in items):
                add(src, s, v)  # a source that is not a worn item of the build (a test row, a soul core): counted as given
        for src, s, v in raw:
            if s == "base_spirit_per_socketed_idol":
                if "idols" in declared:
                    add(src, s, v * declared["idols"])
                else:
                    unread.add(s)
    for stat in ("ascendancy_beidats_will_spirit_+_per_X_maximum_life", "unique_prism_guardian_spirit_+_per_X_maximum_life"):
        for src, s, v in raw:
            if s == stat and v > 0:
                if life is None:
                    unread.add(s)
                else:
                    add(src, s, _trunc(Fraction(life) / v))
    body = next((it for it in items if it["slot"] == "Body Armour"), None)
    for stat, field in (("+1_spirit_per_X_energy_shield_on_body_armour", "energy_shield"), ("+1_spirit_per_X_evasion_rating_on_body_armour", "evasion")):
        for src, s, v in raw:
            if s == stat and v > 0:
                found = None if body is None or armour is None else armour_bases.find(armour, body["base_id"])
                if found is None:
                    unread.add(s)
                else:
                    add(src, s, _trunc(Fraction(found[field]) / v))
    attrs = attributes or {}
    for stat, attr in (("spirit_+_if_at_least_200_strength", "Str"), ("spirit_+_if_at_least_200_intelligence", "Int"),
                       ("spirit_+_if_at_least_200_dexterity", "Dex")):
        for src, s, v in raw:
            if s == stat and attrs.get(attr, 0) >= 200:
                add(src, s, v)
    for src, s, v in raw:
        if s == "spirit_+_per_empty_charm_slot":
            if empty_charm_slots is None:
                unread.add(s)
            else:
                add(src, s, v * empty_charm_slots)
        elif s == "spirit_+_per_2_levels":
            if level is None:
                unread.add(s)
            else:
                add(src, s, _trunc(Fraction(v * level, 2)))
    base = max(base, 0)  # the client clamps the base at 0 before the conversion and the increases
    conv = _sum(raw, "max_life_%_as_spirit")
    if conv and life is not None:
        before = base
        base = Fraction(round_f32(f32(float(before)) + f32(float(life)) * max(f32(conv / 100.0), 0.0)))
        terms.append(["conversion", "max_life_%_as_spirit", base - before])
    elif conv:
        unread.add("max_life_%_as_spirit")
    inc = Fraction(_sum(raw, "spirit_+%"))
    corrupted = sum(1 for it in items if it.get("corrupted"))
    inc += _sum(raw, "spirit_+%_per_equipped_corrupted_item") * corrupted
    for stat, key, mult in (("spirit_+%_per_stackable_unique_jewel", "unique_jewels", 1), ("spirit_+%_if_you_have_at_least_100_tribute", "tribute", None)):
        for src, s, v in raw:
            if s != stat:
                continue
            if key not in declared:
                unread.add(s)
            elif mult is None:
                inc += v if declared[key] >= 100 else 0
            else:
                inc += v * declared[key]
    viv = _final(raw, "vivisection_spirit_+%_final")
    lord = any(s == "keystone_lord_of_the_wilds" and v for _, s, v in raw)
    spirit_gone = no_spirit or any(s == "spirit_does_not_exist" and v for _, s, v in raw)
    if spirit_gone:
        total = 0
    else:
        x = f32(float(base)) * _factor(float(inc)) * _factor(viv) * (EXE["lord_of_the_wilds"] if lord else 1.0)
        total = round_f32(x)
    unread |= {s for _, s, _ in raw if s in snap["terms"]["spirit"] and s not in POOL_READ}
    return {"pool": total, "base": base, "increase_percent": inc, "terms": terms, "unread": sorted(unread),
            "no_spirit": bool(spirit_gone), "lord_of_the_wilds": lord, "vivisection_final_percent": viv}


def _flags(types):
    return {flag for flag, kind in FLAG_TYPES.items() if kind in types}


SPIRIT_EFFICIENCY = ("base_spirit_reservation_efficiency_+%", "spirit_reservation_efficiency_+%")
PER_100_LIFE = "buff_skills_spirit_reservation_efficiency_+%_per_100_maximum_life"
MINUS_2 = "reservation_efficiency_-2%_per_1"


def efficiency(snap, raw, types, life=None, spirit=True):
    """(percent of reservation efficiency, [(stat, value)]) of a skill with these skill types: the base stat plus the stats of its kinds.

    The generic part is `reservation_efficiency_+%` of the client (function 0x27691b0): the base stats, the kinds, less twice
    `reservation_efficiency_-2%_per_1` (instruction 0x276975c). spirit: add the Spirit part (`spirit_reservation_efficiency_+%`, function
    0x2768fe0): its base stats and, for a Buff skill, trunc(maximum Life / 100) x `buff_skills_spirit_reservation_efficiency_+%_per_100_maximum_life`
    (`life`, the build's maximum Life). The Life chain reads the generic part only (function 0x27d5550)."""
    flags = _flags(set(types))
    kinds = snap["terms"]["efficiency_kinds"]
    used = []
    for stat in ("base_reservation_efficiency_+%", "reservation_efficiency_+%") + (SPIRIT_EFFICIENCY if spirit else ()):
        v = _sum(raw, stat)
        if v:
            used.append((stat, v))
    minus = _sum(raw, MINUS_2)
    if minus:
        used.append((MINUS_2, -2 * minus))
    per_life = _sum(raw, PER_100_LIFE)
    if spirit and per_life and "Buff" in set(types):
        if life is None:
            raise ValueError(f"{PER_100_LIFE} needs the build's maximum Life")
        used.append((PER_100_LIFE, _trunc(Fraction(life, 100)) * per_life))
    for stat, flag in kinds.items():
        v = _sum(raw, stat)
        if v and flag in flags:
            used.append((stat, v))
    if "skill_creates_minions" not in flags:
        v = _sum(raw, snap["terms"]["non_minion"])
        if v:
            used.append((snap["terms"]["non_minion"], v))
    return sum(v for _, v in used), used


def _divide(base, eff_pct, final_eff):
    """round half away (f32(base) x 100 / divisor), clamped at 0; a divisor of 0 or less reserves everything (the client's last step)."""
    divisor = f32(f32(100 + eff_pct) * _factor(final_eff))
    if not divisor > 0:
        return HUGE if base else 0
    return max(round_f32(f32(f32(float(base)) * 100.0) / divisor), 0)


def quality_stats(quality_table, r):
    """[(stat, value)] the gem quality of `r` gives the skill: trunc(permille x quality / 1000) of each reservation stat of
    `GrantedEffectQualityStats` (the main stats; the alternative ones need a Thaumaturgy stat and are not read)."""
    if not r.quality:
        return []
    if quality_table is None:
        raise ValueError(f"{r.effect}: gem quality needs the quality table (ClientScorer auras=, catalog.aura_effects)")
    return [(stat, _trunc(Fraction(permille * r.quality, 1000))) for stat, permille in quality_table.get(r.effect, ())]


def reserve_one(snap, r, raw, *, minions=None, max_life=None, quality=None):
    """(entry, Spirit reserved, Life reserved in percent) of one persistent skill. max_life: the build's maximum Life (a per 100 maximum Life
    efficiency). quality: {effect: [(stat, permille per quality point)]} (`catalog.aura_effects` "quality")."""
    effects = snap["effects"]
    eff = effects.get(r.effect)
    if eff is None or eff["support"]:
        raise ValueError(f"{r.effect}: not a reserving skill in the client snapshot")
    q = quality_stats(quality, r)
    raw = list(raw) + [(f"quality:{r.effect}", st, v) for st, v in q if v]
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
            return entry, 0, 0
    stolen = r.effect in STOLEN and any(st == STOLEN_FREE and v for _, st, v in raw)
    if stolen and not client_build.is_new(snap.get("sources")):  # 0x27699b0: no reservation at all
        entry["reserved"] = 0
        notes.append([STOLEN_FREE, "reserves nothing"])
        return entry, 0, 0
    added = _stat(eff, "additional_base_spirit_reservation", r.level) or 0
    base = own[0] + (_stat(eff, "base_spirit_reservation", r.level) or 0) + added
    notes.append(["skill", own[0]])
    for stat, kind in PER_SOCKETED.items():
        per = _stat(eff, stat, r.level)
        if per is not None:
            if r.socketed < 1:
                raise ValueError(f"{r.effect} reserves {per} per socketed {kind}: declare `socketed`")
            base += per * r.socketed
            notes.append([stat, per, r.socketed])
    mult = Fraction(1)
    life_per = _stat(eff, LIFE_PER_SPIRIT, r.level) or 0
    life_instead = bool(_stat(eff, "skill_reserves_life_instead_of_spirit", r.level))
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
        extra = _stat(sup, "additional_base_spirit_reservation", lv) or 0
        add += (_stat(sup, "base_spirit_reservation", lv) or 0) + extra
        added += extra
        life_per = life_per or (_stat(sup, LIFE_PER_SPIRIT, lv) or 0)
        life_instead = life_instead or bool(_stat(sup, "skill_reserves_life_instead_of_spirit", lv))
        base += add
        mult *= Fraction(m, 100)
        entry["supports"].append({"effect": sid, "level": lv, "reservation": add, "multiplier_percent": m})
    if stolen:  # from build 27615557 on (0x27e5a20) only the additional reservation is left
        base = added
        notes.append([STOLEN_FREE, "base reservation taken off"])
    totem = TOTEM_TYPE in types and any(s == "keystone_ancestral_bond" and v for _, s, v in raw)
    if totem:
        t_eff = _sum(raw, "totem_reservation_efficiency_+%")
        x = f32(100 + t_eff)
        base = HUGE if not x > 0 else round_f32(f32(float(EXE["totem_base"])) / x)
        notes.append(["keystone_ancestral_bond", "totem base", base])
        entry["note"] = "keystone_ancestral_bond: a totem reserves round(7500 / (100 + totem efficiency)) in place of its base reservation"
    permyriad = _trunc(mult * 10000)  # model choice 1
    base = _trunc(Fraction(base * permyriad, 10000))
    notes.append(["multiplier_permyriad", permyriad])
    life_base = base
    inc = _sum(raw, "reservation_+%")
    base += _trunc(Fraction(base * inc, 100))
    more = _final(raw, "reservation_+%_final")
    # reservation_+%_final (function 0x27680c0): x max(0, (100 + tactician) / 100) for a persistent buff skill, x 0.5 with
    # unique_spirit_reservations_are_halved, then round half away from zero.
    tactician = _sum(raw, TACTICIAN) if {"Buff", "Persistent"} <= types else 0
    halved = any(s == HALVED and v for _, s, v in raw)
    if tactician or halved:
        f = Fraction(100 + more) * max(Fraction(100 + tactician, 100), Fraction(0)) * (Fraction(1, 2) if halved else 1)
        more = half_away(f - 100)
        notes.append(["final_terms", {"tactician": tactician, "halved": halved}])
    base += _trunc(Fraction(base * more, 100))
    notes.append(["increase_percent", inc])
    notes.append(["final_percent", more])
    eff_pct, used = efficiency(snap, raw, types, max_life)
    if q:
        entry["quality"] = {"quality": r.quality, "stats": [list(x) for x in q]}
    final_eff = _final(raw, "combined_reservation_efficiency_+%_final")
    entry["efficiency_percent"] = eff_pct
    entry["efficiency_stats"] = [list(u) for u in used]
    entry["combined_final_efficiency_percent"] = final_eff
    entry["base_after_modifiers"] = base
    life = 0
    if life_instead:
        notes.append(["skill_reserves_life_instead_of_spirit", "no Spirit reserved"])
        if life_per:
            # Function 0x27d5550 (life_reservation_permyriad): X x the base after the support multiplier, one truncation of the summed
            # increases, the Life final then the generic final, and the generic and Life efficiency only (no Spirit efficiency).
            lb = life_per * life_base
            lb += _trunc(Fraction(lb * (inc + _sum(raw, "life_reservation_+%")), 100))
            lb += _trunc(Fraction(lb * _final(raw, "life_reservation_+%_final"), 100))
            lb += _trunc(Fraction(lb * more, 100))
            generic, _ = efficiency(snap, raw, types, max_life, spirit=False)
            life = Fraction(_divide(lb, generic + _sum(raw, "base_life_reservation_efficiency_+%"), final_eff), 100)
        entry["reserved_life_percent"] = life
        reserved = 0
    else:
        reserved = _divide(base, eff_pct, final_eff)
    if MULTIPLE_TYPE in types:
        free = _stat(eff, "first_X_minions_have_0_base_spirit_reservation", r.level) or 0
        count = r.minions
        basis = "declared"
        if count is None:
            if minions is None:
                raise ValueError(f"{r.effect} reserves per minion: declare `minions` or give the minion model (minions=)")
            from . import minions as minion_model
            try:
                count = minion_model.summon(minions, r.effect, r.level).initial
            except (KeyError, ValueError) as exc:
                raise ValueError(f"{r.effect}: the minion model has no summon count ({exc}): declare `minions`") from None
            basis = "minion model: minions per use"
        paid = max(count - free, 0)
        entry["minions"] = {"count": count, "free": free, "paid": paid, "basis": basis}
        reserved, life = reserved * paid, life * paid
        entry["reserved_life_percent"] = life if life_instead else 0
    entry["reserved"] = reserved
    return entry, reserved, life


def resolve(snap, reserves, raw, pool_info, minions=None, *, max_life=None, quality=None):
    """The reservation of the build: {"reserved": total, "pool": Spirit, "free": pool - reserved, "legal": bool, "skills": [...]}.
    minions: a `catalog.minion_stats.Data` for the count of minions of minion skills. max_life: the build's maximum Life (efficiency per
    100 maximum Life). quality: the gem quality table of `catalog.aura_effects` (a `Reserve.quality` needs it)."""
    skills, total, life_total = [], 0, 0
    names = [r.effect for r in reserves]
    if len(set(names)) != len(names):
        raise ValueError("a persistent skill is kept up once: name each skill once")
    for r in reserves:
        entry, got, life = reserve_one(snap, r, raw, minions=minions, max_life=max_life, quality=quality)
        skills.append(entry)
        total += got
        life_total += life
    have = pool_info["pool"]
    legal = total <= have and life_total <= 100
    return {"schema": SCHEMA, "pool": have, "reserved": total, "free": have - total, "legal": legal, "skills": skills,
            "life_reserved_percent": life_total, "pool_terms": pool_info["terms"], "pool_base": pool_info["base"],
            "pool_increase_percent": pool_info["increase_percent"], "pool_unread": pool_info["unread"],
            "weapon_sets": "one loadout: every worn item counts"}


def reasons(report):
    """Why a build is not legal, else an empty list."""
    if report["legal"]:
        return []
    parts = ", ".join(f"{s['name']} {s['reserved']}" for s in report["skills"])
    if report["reserved"] > report["pool"]:
        return [f"reserved Spirit {report['reserved']} exceeds the Spirit pool {report['pool']} ({parts})"]
    return [f"reserved Life {report['life_reserved_percent']}% exceeds 100% ({parts})"]


__all__ = ["Reserve", "from_plan", "pool", "efficiency", "reserve_one", "resolve", "reasons"]
