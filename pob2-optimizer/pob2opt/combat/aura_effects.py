"""What auras, heralds and persistent buffs do once reserved (#351, opt-in; scoring side only).

The buff layer (`combat.buffs`) reads the statements of a buff skill ("Aura grants +41% to Fire Resistance") into rows and feeds them to
the hit. This module takes the same result to the other models:

* `defence_rows`: the buff rows a defence total reads (resistances, maximum resistances, pools, armour, evasion, attributes); `ClientScorer`
  passes them to `combat.defences.defences(extra_rows=...)`.
* `granted`: a buff statement the grammar cannot read, whose stat the client names as granting a stat of a buff definition
  (`catalog.aura_effects` `granted`), becomes that stat with the scaled value: (source, stat id, value). Recovery stats go to the leech,
  regeneration and recovery model (`combat.leech`, by stat id); `base_total_maximum_energy_shield_+` ("Aura grants +X to Total Maximum
  Energy Shield") is added to the Energy Shield after its modifiers. Any other granted stat is listed with the reason.
* `presence`: the Presence radius of the build: the client's base radius (KeywordPopups Presence, 4 metres) scaled by `presence_area_+%`
  as any area (radius times the square root of the area multiplier, to the nearest tenth of a metre) and doubled by
  `unique_double_presence_radius`. The condition model's presence check then uses it.
* `effect_on_self`: "increased effect of Buffs on you" (`buff_effect_on_self_+%`). KeywordPopups BuffEffect: modifiers to the effect of a
  buff come from its target and are multiplicative with the modifiers to its magnitudes (BuffMagnitude), which come from its creator.

Model choices (docs/specs/aura-effects.md): the granted link is the client's stat naming checked against the buff definitions; a granted
value is scaled by the magnitude and the effect on self and rounded half up to a whole number (as the buff layer's rows); "Total" Energy
Shield is added after increases and more; Presence area scales the radius like any area; a doubled radius doubles the scaled radius.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from ..catalog import class_base
from ..catalog.passives import DEFENCE_NAMES
from .modifiers import rnd

SCHEMA = "combat.aura_effects/1"
SUFFIX = "+auras"
EFFECT_ON_SELF = "buff_effect_on_self_+%"
PRESENCE_PER_TRIBUTE = "presence_area_+%_per_10_tribute"
TOTAL_ES = "base_total_maximum_energy_shield_+"
NOT_STATEMENTS = ("not a buff statement", "no client text")
CURSE = "AppliesCurse"


@dataclass(frozen=True)
class Effects:
    """defence_rows: buff rows for `defences(extra_rows=)`. recovery: [(source, stat, value)] for the leech model's raw stats.
    total_energy_shield: added after the Energy Shield modifiers. report: what was routed where, and what was not, with the reason."""

    defence_rows: tuple = ()
    recovery: tuple = ()
    total_energy_shield: int = 0
    report: tuple = ()


def _sum(raw, stat):
    return sum(v for _, s, v in raw if s == stat)


def effect_on_self(raw):
    """(factor, increase percent) of "increased effect of Buffs on you": max(100 + increase, 0) / 100."""
    inc = _sum(raw, EFFECT_ON_SELF)
    return Fraction(max(100 + inc, 0), 100), inc


def presence(snap, raw, tribute=0):
    """{"metres", "base_metres", "increased", "doubled"}: the Presence radius of a build with raw stats `raw`. The client's rule (0x27f17f0):
    the base radius times the whole-hundredths square root of the area (whole tens of Tribute count for the stat per 10 Tribute), twice that
    for a doubled radius, rounded to the nearest unit (a tenth of a metre), at least one unit."""
    p = snap["presence"]
    inc = _sum(raw, p["area_stat"]) + _sum(raw, PRESENCE_PER_TRIBUTE) * (int(tribute) // 10)
    doubled = any(s == p["double_stat"] and v for _, s, v in raw)
    hundredths = math.isqrt(max(100 + inc, 0) * 100) * (2 if doubled else 1)
    units = max((p["metres"] * 10 * hundredths + 50) // 100, 1)
    return {"metres": units / 10, "base_metres": p["metres"], "increased": inc, "doubled": doubled, "units": units,
            "source": p["source"]}


def unreserved_life(life, percent):
    """Life the build can lose when `percent` of maximum Life is reserved. KeywordPopups Reservation: reserving does not change the maximum,
    it keeps that part from other use. The client reserves ceil(f32(permyriad) x f32(maximum Life) x 1e-4f) (function 0x280b10, the ceil
    helper 0x2118f0), the permyriad being the sum of the skills' `life_reservation_permyriad`."""
    from .spirit import f32
    permyriad = Fraction(percent) * 100
    reserved = math.ceil(f32(f32(f32(float(permyriad)) * f32(float(life))) * f32(1e-4)))
    return max(life - reserved, 0)


def _skill_of(source):
    """The buff skill of a row or statement source `buff:<skill>[:<support>]`, and whether it is a support's."""
    parts = source.split(":")
    return parts[1], len(parts) > 2


def defence_rows(applied, uptimes=None):
    """The rows of a `combat.buffs.Applied` a defence total reads (target self; the enemy's points are not rows), each value times the
    uptime of its buff skill (`uptimes`: {effect: share of time on}, 1 when absent)."""
    names = DEFENCE_NAMES | set(class_base.ATTRIBUTES)
    out = []
    for r in applied.rows:
        if r["name"] not in names or "unapplied" in r:
            continue
        u = (uptimes or {}).get(_skill_of(r["source"])[0], 1)
        out.append(r if u == 1 else {**r, "value": r["value"] * u, "uptime": u})
    return tuple(out)


def resolve(snap, buff_snap, applied, recovery_stats=(), uptimes=None):
    """The `Effects` of the build's buff skills. applied: the `combat.buffs.Applied` of `Build.buffs` (resolved with the effect on self).
    recovery_stats: stat ids the leech model reads (`catalog.leech.VOCAB`); a granted stat among them goes to `recovery`. uptimes: {effect:
    share of time the buff is on} (`combat.buffs.states` of each buff alone); the defence rows, the recovery and the Total Energy Shield
    of a buff are weighted by it (model choice: the expected value of the row, as the hit model's buff states weight the damage).

    A granted value is the skill's own statement (the link is per skill, `catalog.aura_effects` `granted`) scaled as the buff layer scales
    that skill's rows: magnitude times the effect on self. A support's statements have no own buff row and are not linked."""
    uptimes = uptimes or {}
    rows = defence_rows(applied, uptimes)
    recovery, report, total_es = [], [], Fraction(0)
    for r in rows:
        report.append({"source": r["source"], "stat": r["stat"], "route": "defences", "row": r["name"], "kind": r["kind"], "value": r["value"],
                       **({"uptime": r["uptime"]} if "uptime" in r else {})})
    for entry in applied.report:
        if CURSE in entry["types"]:
            continue
        links = snap["granted"].get(entry["skill"], {})
        scale = Fraction(entry.get("aura_effect", {}).get("scale", "1")) * Fraction(entry.get("effect_on_self", {}).get("scale", "1"))
        u = uptimes.get(entry["skill"], 1)
        for st in entry["statements"]:
            why = st.get("why", "")
            if st["read"] or any(why.startswith(n) for n in NOT_STATEMENTS) or _skill_of(st["source"])[1]:
                continue
            link = links.get(st["stat"])
            if link is None:
                continue
            got = link["granted"]
            value = int(rnd(Fraction(st["value"]) * scale))
            item = {"source": st["source"], "stat": st["stat"], "granted": got, "buff": link["buff"], "value": value,
                    **({"uptime": u} if u != 1 else {})}
            if got in recovery_stats:
                recovery.append((st["source"], got, value * u if u != 1 else value))
                report.append({**item, "route": "recovery (leech model)"})
            elif got == TOTAL_ES:
                total_es += Fraction(value) * Fraction(u)
                report.append({**item, "route": "Energy Shield after its modifiers"})
            else:
                report.append({**item, "route": None, "why": "no model reads the granted stat"})
    return Effects(rows, tuple(recovery), int(rnd(total_es)), tuple(report))


def granted_consumer(stat, recovery_stats=()):
    """The route of a granted stat, or None (for the coverage map)."""
    if stat in recovery_stats:
        return "recovery"
    if stat == TOTAL_ES:
        return "energy shield"
    return None


READER = "aura effects (opt-in, combat.aura_effects, ClientScorer auras=)"
# Mod and passive stats the opt-in reads as numbers that change a score.
MOD_CLAIMS = {
    "aura_effect_+%": "aura and banner magnitude of the buff rows (hit and defences)",
    EFFECT_ON_SELF: "effect of buffs on you (hit and defence rows of buff skills)",
}
# Partial. The radius decides whether the enemy at a declared distance stands in the Presence: the presence conditions of `score_uptime` and the
# buffs of the Presence in `score_held_buffs` (Malice, Blood Sacrifice, Attrition) and `score_dot` (Withering Presence).
# Not followed: the declared `enemy_in_presence` of `score_debuffs`, the declared count of `score_resources` and the allies of `score_minions`.
PRESENCE_READER = "whether the enemy at Build.distance stands in the Presence (score_uptime, score_held_buffs, score_dot)"
PRESENCE_PARTIAL = "score_debuffs, score_resources and score_minions take a declared presence instead of the radius"
MOD_PRESENCE = {s: PRESENCE_PARTIAL for s in ("presence_area_+%", "unique_double_presence_radius")}
RECOVERY_PARTIAL = "a granted recovery stat reaches the score only with the leech model as well (leech=)"


def claims():
    """{stat id: reader} of the mod and passive stats the opt-in consumes."""
    return {s: f"{READER}: {why}" for s, why in MOD_CLAIMS.items()}


def partial_claims():
    """{stat id: (reader, reason)} of the stats of the Presence radius."""
    return {s: (f"{READER}: {PRESENCE_READER}", why) for s, why in MOD_PRESENCE.items()}


def skill_routes(buff_snap, snap, recovery_stats=()):
    """{effect id: {skill stat: route}} of the buff skills (curses left out, they act on the enemy): for each stat a statement of the skill
    reads at some level of the skill, the row name it becomes (a row with no condition but the buff's own uptime), or "granted:<consumer>"
    when the stat grants a stat a model here reads. The coverage map keeps the routes whose row name has a scoring path."""
    from . import buffs
    out = {}
    for eff, sk in sorted(buff_snap["skills"].items()):
        if CURSE in sk["types"]:
            continue
        levels = sorted({int(x) for st in sk["sets"] for x in st["levels"]}) or [1]
        got = {}
        for lv in levels:
            try:
                applied = buffs.resolve(buff_snap, (buffs.BuffSkill(eff, lv),))
            except ValueError:
                continue
            for st in applied.report[0]["statements"]:
                if st["read"] and st.get("row") and not st.get("requires"):
                    got.setdefault(st["stat"], st["row"])
                elif not st["read"] and not any(st.get("why", "").startswith(n) for n in NOT_STATEMENTS):
                    link = snap["granted"].get(eff, {}).get(st["stat"])
                    route = granted_consumer(link["granted"], recovery_stats) if link and ":" not in st["source"][len("buff:"):] else None
                    if route:
                        got.setdefault(st["stat"], f"granted:{route}")
        if got:
            out[eff] = dict(sorted(got.items()))
    return out


__all__ = ["Effects", "presence", "effect_on_self", "defence_rows", "resolve", "claims", "partial_claims", "skill_routes", "MOD_CLAIMS", "MOD_PRESENCE", "READER", "RECOVERY_PARTIAL"]
