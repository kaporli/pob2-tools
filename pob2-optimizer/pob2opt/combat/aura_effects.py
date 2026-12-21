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
  as any area (`geometry_model.scale_radius`: radius times the square root of the area multiplier) and doubled by
  `unique_double_presence_radius`. The condition model's presence check then uses it.
* `effect_on_self`: "increased effect of Buffs on you" (`buff_effect_on_self_+%`). KeywordPopups BuffEffect: modifiers to the effect of a
  buff come from its target and are multiplicative with the modifiers to its magnitudes (BuffMagnitude), which come from its creator.

Model choices (docs/specs/aura-effects.md): the granted link is the client's stat naming checked against the buff definitions; a granted
value is scaled by the magnitude and the effect on self and rounded half up to a whole number (as the buff layer's rows); "Total" Energy
Shield is added after increases and more; Presence area scales the radius like any area; a doubled radius doubles the scaled radius.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ..catalog import class_base
from ..catalog.passives import DEFENCE_NAMES
from . import geometry_model
from .modifiers import rnd

SCHEMA = "combat.aura_effects/1"
SUFFIX = "+auras"
EFFECT_ON_SELF = "buff_effect_on_self_+%"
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


def presence(snap, raw):
    """{"metres", "base_metres", "increased", "doubled"}: the Presence radius of a build with raw stats `raw`."""
    p = snap["presence"]
    inc = _sum(raw, p["area_stat"])
    doubled = any(s == p["double_stat"] and v for _, s, v in raw)
    units = geometry_model.scale_radius(p["metres"] * 10, [("presence", geometry_model.AREA, "INC", inc)] if inc else [],
                                        [100] if doubled else ())
    return {"metres": units / 10, "base_metres": p["metres"], "increased": inc, "doubled": doubled, "units": units,
            "source": p["source"]}


def unreserved_life(life, percent):
    """Life the build can lose when `percent` of maximum Life is reserved. KeywordPopups Reservation: reserving does not change the maximum,
    it keeps that part from other use. The client reserves ceil(f32(permyriad) x f32(maximum Life) x 1e-4f) (function 0x280b10, the ceil
    helper 0x2118f0), the permyriad being the sum of the skills' `life_reservation_permyriad`."""
    import math
    from .spirit import f32
    permyriad = Fraction(percent) * 100
    reserved = math.ceil(f32(f32(f32(float(permyriad)) * f32(float(life))) * f32(1e-4)))
    return max(life - reserved, 0)


def defence_rows(applied):
    """The rows of a `combat.buffs.Applied` a defence total reads (target self; the enemy's points are not rows)."""
    names = DEFENCE_NAMES | set(class_base.ATTRIBUTES)
    return tuple(r for r in applied.rows if r["name"] in names and "unapplied" not in r)


def resolve(snap, buff_snap, applied, recovery_stats=()):
    """The `Effects` of the build's buff skills. applied: the `combat.buffs.Applied` of `Build.buffs` (resolved with the effect on self).
    recovery_stats: stat ids the leech model reads (`catalog.leech.VOCAB`); a granted stat among them goes to `recovery`."""
    rows = defence_rows(applied)
    recovery, report, total_es = [], [], 0
    for r in rows:
        report.append({"source": r["source"], "stat": r["stat"], "route": "defences", "row": r["name"], "kind": r["kind"], "value": r["value"]})
    for entry in applied.report:
        if CURSE in entry["types"]:
            continue
        scale = Fraction(entry.get("aura_effect", {}).get("scale", "1")) * Fraction(entry.get("effect_on_self", {}).get("scale", "1"))
        for st in entry["statements"]:
            why = st.get("why", "")
            if st["read"] or any(why.startswith(n) for n in NOT_STATEMENTS):
                continue
            got = snap["granted"].get(st["stat"])
            if got is None:
                continue
            value = int(rnd(Fraction(st["value"]) * scale))
            item = {"source": st["source"], "stat": st["stat"], "granted": got, "value": value}
            if got in recovery_stats:
                recovery.append((st["source"], got, value))
                report.append({**item, "route": "recovery (leech model)"})
            elif got == TOTAL_ES:
                total_es += value
                report.append({**item, "route": "Energy Shield after its modifiers"})
            else:
                report.append({**item, "route": None, "why": "no model reads the granted stat"})
    return Effects(rows, tuple(recovery), total_es, tuple(report))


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
    "presence_area_+%": "Presence radius of the presence condition (score_uptime)",
    "unique_double_presence_radius": "Presence radius of the presence condition (score_uptime)",
}


def claims():
    """{stat id: reader} of the mod and passive stats the opt-in consumes."""
    return {s: f"{READER}: {why}" for s, why in MOD_CLAIMS.items()}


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
                    route = granted_consumer(snap["granted"].get(st["stat"], ""), recovery_stats)
                    if route:
                        got.setdefault(st["stat"], f"granted:{route}")
        if got:
            out[eff] = dict(sorted(got.items()))
    return out


__all__ = ["Effects", "presence", "effect_on_self", "defence_rows", "resolve", "claims", "skill_routes", "MOD_CLAIMS", "READER"]
