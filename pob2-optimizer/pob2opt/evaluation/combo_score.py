"""The score of a skill whose uses run through the steps of a combo (#391, opt-in open skills). See docs/specs/open-skills.md.

The client gives each step its stat set (`catalog.open_skills`, "combos"), so each has its own damage and attack speed. A player who keeps
attacking runs through all steps and starts again: the score is that whole chain. Every step is scored as one hit on one target, as any
skill with the open skills snapshot is, so a step that strikes more often is a lower bound.
"""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction


def steps_of(scorer, build):
    """The stat set of every step when the scorer takes the build's skill as a combo, else ()."""
    if scorer.open_skills is None or build.triggered_us is not None or build.base_damage:
        return ()  # a triggered use is one use, and a declared base damage has no stat set
    if build.hands and scorer.open_skills.keep_default:
        return ()  # the steps with two weapons are not traced: one stat set, and `Score.gaps` says so
    steps = scorer.open_skills.steps(build.skill)
    return steps if build.part in steps else ()


def merged(scorer, scores):
    """The fields of one `Score` over several stat sets of a skill: the rows any of them read, and the coverage of the worst."""
    applied = tuple(sorted({tuple(a) for s in scores for a in s.applied}))
    done = {a[:4] for a in applied}
    coverage = min(s.coverage for s in scores)
    ranked = coverage >= scorer.threshold
    return {"applied": applied, "unapplied": tuple(sorted({tuple(u) for s in scores for u in s.unapplied if tuple(u[:4]) not in done})),
            "refused": tuple(sorted({tuple(r) for s in scores for r in s.refused})),
            "partial": tuple(sorted({(src, tuple(st)) for s in scores for src, st in s.partial})), "coverage": coverage, "ranked": ranked,
            "reasons": () if ranked else (f"coverage {float(coverage):.4f} below threshold {float(scorer.threshold):.4f}",)}


def score(scorer, build, enemy, steps, probe=None, hand=None, strikes=None):
    """The `Score` of one run through `steps`: damage per use and hit chance are the mean of the steps, the rate the uses per second of the
    chain, dps their product. probe holds what the weakest step found, with the rate and the crit chance of the chain, so a report that
    reads the hit from it (stun, ailments) is a lower bound; "steps" is the chain.
    strikes: given when a caller has the hits of a cycle already."""
    if hand is not None or build.hands:
        return scorer._finish(scorer._refused(["combo: the steps of a combo with two weapons are not traced"]))
    given = {k: v for k, v in (probe or {}).items() if k in ("declared", "pace")}
    parts = sorted(set(steps))
    probes = {p: dict(given) for p in parts}
    per = {p: scorer._score_one(replace(build, part=p), enemy, probes[p], strikes=strikes, step=True) for p in parts}
    bad = [f"combo, stat set {p}: " + "; ".join(s.reasons) for p, s in per.items() if s.status != "scored"]
    if bad:
        return scorer._finish(scorer._refused(bad))
    chain = [per[p] for p in steps]
    n = len(steps)
    cycle = sum((1 / s.rate for s in chain), Fraction(0))
    weak = min(parts, key=lambda p: per[p].damage)
    first = per[weak]
    if strikes is None and (scorer.leech is not None or scorer.mana):  # one recovery and cost report for the chain (`_leech`)
        hits = tuple((None, probes[p]["breakdown"], probes[p]["bound"]) for p in steps)
        whole = dict(given)
        first = scorer._score_one(replace(build, part=weak), enemy, whole, strikes=(hits, n / cycle), step=True)
        if first.status != "scored":
            return scorer._finish(first)
        probes[weak] = whole
    if probe is not None:
        crits = [Fraction(str(probes[p]["crit_pct"])) for p in steps]
        probe.update(probes[weak], rate=n / cycle, crit_pct=float(sum(crits) / n), steps=steps)
        probe["ailment_hit"] = (*probe["ailment_hit"][:4], n / cycle * probe["strikes"] * scorer._hits(build))
    damage = sum((s.damage for s in chain), Fraction(0)) / n
    hit = [s.hit_pct for s in chain]
    return scorer._finish(replace(
        first, dps=damage * n / cycle, damage=damage, rate=n / cycle, **merged(scorer, list(per.values())),
        average_hit=sum((s.average_hit or 0 for s in chain), Fraction(0)) / n, hit_pct=round(sum(hit) / n) if None not in hit else None,
        gaps={**(scorer._gaps(replace(build, part=steps[0])) or {}), "steps": list(steps)}, digest=""))
