"""The axes of the skills of `combat.gathered_buffs` for `score_held_buffs` (#351, opt-in)."""
from __future__ import annotations

from fractions import Fraction

from ..combat import gathered_buffs as gb, held_buffs as hb, incoming


def _sigil(m, effect, skill, lv, v, gap_ms):
    """(uptime, share of time using it, stage shares, report) of a Sigil."""
    lasts = hb.debuff_s(v[0], m.raw, skill["types"], m.counts, m.consumed)  # a thing on the ground, so no buff duration and no expiry speed
    event, why = m.event("mana")
    step = None if event is None or not event.rate else max(Fraction(v[2], 100) / event.rate, Fraction(gap_ms, 1000))
    use = m.use_s(skill)
    uptime, share = hb.use_cycle(lasts, m.cooldown_s(lv, skill["types"]), use)
    shares = gb.stage_shares(lasts, step, v[1])
    mean = gb.mean_stages(shares)
    report = {"uptime": uptime, "duration_s": lasts, "use_s": use, "stage_every_s": step, "mean_stages": mean}
    if not uptime or not mean:
        report["left_out"] = why if step is None and why else "it gathers no Stage" if uptime else "it has no duration"
    return uptime, share, shares, report


def axis(m, effect, skill, lv, v):
    """The `Axis` of one skill of `combat.gathered_buffs.SKILL_READ`; v: its stats in that order."""
    src, names = f"buff:{effect}", gb.SKILL_READ[effect]
    if effect == gb.BARRIER:
        most = hb.total(m.raw, gb.MOTES, m.consumed)
        ehit = m.probe["enemy_hit"]
        landing = incoming.taken_per_hit(m.probe["pools"], ehit, rules=m.scorer.rules)
        hits = hb.exact(ehit.hit_rate * (1 - landing.evade_chance / 100))
        mean = gb.mean_motes(most, Fraction(v[0], 1000), hits)
        rows = [(names[i], name, hb.scaled(mean * v[i], m.self_effect)) for i, name in ((1, "Life"), (2, "Armour"), (3, "Evasion"), (4, "EnergyShield"))]
        return hb.Axis(effect, defence=[hb.row(src, st, name, "INC", x) for st, name, x in rows if x],
                       report={"mean_motes_per_type": mean, "maximum_per_type": most, **{f"increased_{name}": x for _, name, x in rows},
                               **({} if most > 0 else {"left_out": f"the build holds no Motes: no passive with {gb.MOTES}"})})
    uptime, share, shares, report = _sigil(m, effect, skill, lv, v, gb.SIGIL_GAP_MS if effect == gb.SIGIL else v[3])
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


def rites(skills, axes, left, survival_of, axis_of):
    """(axes, whether a Rite of Restoration was added) after choice 3. survival_of(axes): the `Score` with what the axes give the defences."""
    added = False
    for b in skills:
        a = axis_of(b)
        if "left_out" in a.report:
            left.append({"buff": a.name, **a.report})
            continue
        without, with_it = (survival_of(x).survival for x in (axes, [*axes, a]))
        if without["survives"]:
            left.append({"buff": a.name, **a.report, "left_out": "the build survives without it, and using it costs damage"})
        elif not with_it["survives"] and with_it["time_to_death"] <= without["time_to_death"]:
            left.append({"buff": a.name, **a.report, "left_out": "the build does not last longer with it (its Life regeneration counts only when it makes the build survive)"})
        else:
            axes, added = [*axes, a], True
    return axes, added
