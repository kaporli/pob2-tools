"""The axes of the skills of `combat.gathered_buffs` for `score_held_buffs` (#351, opt-in)."""
from __future__ import annotations

import copy
from fractions import Fraction

from ..catalog.hit_supports import _matches
from ..combat import gathered_buffs as gb, held_buffs as hb, incoming

TYPES = ("strength", "dexterity", "intelligence")
SLOWER = "cheaper skills and more maximum Mana slow its Stages: the client counts the Mana spent, as a share of the maximum"


def supported(m, effect, skill, supports):
    """(the `_Model` whose rows include the stats of the supports, those stats)."""
    rows = []
    for sid, level in supports:
        s = m.snap["sigil_supports"].get(sid)
        if s is None:
            raise ValueError(f"{sid}: not a support of the client")
        if not _matches(s["allowed"], s["excluded"], set(skill["types"]), sid):
            raise ValueError(f"{sid} does not support {effect}: not possible in the game")
        if str(level) not in s["levels"]:
            raise ValueError(f"{sid} has no level {level}")
        rows += [(f"support:{sid}", st, v) for st, v in s["levels"][str(level)].items()]
    if len({sid for sid, _ in supports}) != len(supports):
        raise ValueError(f"{effect}: the same support twice")
    own = copy.copy(m)
    own.raw, own.consumed = m.raw + rows, []
    return own, rows


def _sigil(m, effect, skill, lv, v, gap_ms, supports):
    """(uptime, share of time using it, stage shares, report) of a Sigil."""
    whole = m
    m, rows = supported(m, effect, skill, supports)
    lasts = hb.debuff_s(v[0], m.raw, skill["types"], m.counts, m.consumed)  # a thing on the ground, so no buff duration and no expiry speed
    event, why = m.event("mana")
    step = None if event is None or not event.rate else max(Fraction(v[2], 100) / event.rate, Fraction(gap_ms, 1000))
    use = m.use_s(skill)
    uptime, share = hb.use_cycle(lasts, m.cooldown_s(lv, skill["types"]), use)
    fewer, least = (sum(x for _, st, x in rows if st == name) for name in (gb.FEWER_STAGES, gb.LEAST_STAGES))
    most = max(v[1] - fewer, 1) if v[1] else 0
    shares = gb.stage_shares(lasts, step, most, least)
    mean = gb.mean_stages(shares)
    report = {"uptime": uptime, "duration_s": lasts, "use_s": use, "stage_every_s": step, "mean_stages": mean, "maximum_stages": most, "note": SLOWER}
    read = {(src, st) for src, st, *_ in m.consumed}
    ours = {src for src, *_ in rows}
    whole.consumed += [r for r in m.consumed if r[0] not in ours]
    whole.skill_stats += sorted({(src[8:], st) for src, st in read if src in ours} | {(src[8:], st) for src, st, _ in rows if st in (gb.FEWER_STAGES, gb.LEAST_STAGES)})
    gaps = [f"{src[8:]}: {st}" for src, st, _ in rows if (src, st) not in read and st not in (gb.FEWER_STAGES, gb.LEAST_STAGES)]
    if gaps:
        report["not_covered_yet"] = gaps
    if not uptime or not mean:
        report["left_out"] = why if step is None and why else "it gathers no Stage" if uptime else "it has no duration"
    return uptime, share, shares, report


def skill_gems(m):
    """The effect ids of the skill gems the build is known to hold: its skill, its buffs, its reservations and those of the scenario."""
    gems, b = m.snap["gems"], m.whole_build
    unknown = sorted(set(m.scenario.skill_gems) - set(gems))
    if unknown:
        raise ValueError(f"Scenario.skill_gems: not a skill gem of the client: {unknown}")
    known = {*(() if b.level_granted else (b.skill,)), *(x.effect for x in (*b.buffs, *b.reservations)), *m.scenario.skill_gems}
    return sorted(e for e in known if e in gems)


def axis(m, effect, skill, lv, v, supports=()):
    """The `Axis` of one skill of `combat.gathered_buffs.SKILL_READ`; v: its stats in that order; supports: those of a Sigil."""
    src, names = f"buff:{effect}", gb.SKILL_READ[effect]
    if effect == gb.BARRIER:
        gems = skill_gems(m)
        most = gb.most_motes(hb.total(m.raw, gb.MOTES, m.consumed), [m.snap["gems"][e] for e in gems])
        ehit = m.probe["enemy_hit"]
        landing = incoming.taken_per_hit(m.probe["pools"], ehit, rules=m.scorer.rules)
        hits = hb.exact(ehit.hit_rate * (1 - landing.evade_chance / 100))
        mean = gb.mean_motes(most, Fraction(v[0], 1000), hits)
        rows = [(names[i], name, hb.scaled(mean[k] * v[i], m.self_effect)) for i, k, name in ((1, 0, "Life"), (2, 1, "Armour"), (3, 1, "Evasion"), (4, 1, "EnergyShield"))]
        return hb.Axis(effect, defence=[hb.row(src, st, name, "INC", x) for st, name, x in rows if x],
                       report={"mean_motes": dict(zip(TYPES, mean)), "maximum_motes": dict(zip(TYPES, most)), "skill_gems": gems, **{f"increased_{name}": x for _, name, x in rows},
                               **({} if any(most) else {"left_out": f"the build holds no Motes: no passive with {gb.MOTES}"})})
    uptime, share, shares, report = _sigil(m, effect, skill, lv, v, gb.SIGIL_GAP_MS if effect == gb.SIGIL else v[3], supports)
    if "left_out" in report:
        return hb.Axis(effect, optional=True, report=report)
    if effect == gb.SIGIL:
        if not m.spell:
            return hb.Axis(effect, optional=True, report={**report, "left_out": "the skill is not a Spell"})
        states = [(uptime * p, [hb.row(src, names[3], "Damage", "MORE", m.mag(k * v[3]), ("Spell",))] if k else [], []) for k, p in shares]
        return hb.Axis(effect, states, [], share, True, report=report)
    mean = report["mean_stages"] * uptime
    more, life = hb.scaled(mean * v[4], m.self_effect), mean * Fraction(m.mag(v[5]), 60)
    return hb.Axis(effect, [], [hb.row(src, names[4], n, "MORE", more) for n in ("Armour", "Evasion", "EnergyShield")] if more else [], share, True,
                   life_per_s=life, report={**report, "more_defences": more, "life_per_s": life})


def rite(b, axes, axis_of):
    """(the axes, whether Rite of Restoration was added, its report when left out) after choice 3. b: its `BuffSkill`."""
    a = axis_of(b)
    why = a.report.get("left_out") or (
        "it shares its Limit with Sigil of Power, which raises the damage per second: leave that out of the build to score this one"
        if any(x.name == gb.SIGIL and x.states for x in axes) else None)
    if why:
        return axes, False, {"buff": a.name, **a.report, "left_out": why}
    return [*axes, a], True, None
