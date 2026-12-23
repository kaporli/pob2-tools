"""The score of a skill whose use leaves a blast that goes off after a delay (#333, opt-in open skills). See docs/specs/open-skills.md.

A use is its own hit and the hit of a later stat set, one each on one target. `combat.blasts` says how many of the uses get their blast.
"""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from ..catalog import open_skills as catalog
from ..combat import blasts
from . import combo_score

REPEATS = "not covered yet: whether a repeated hit leaves a blast of its own; the use counts one"


def rows_of(scorer, build):
    """The raw (source, stat, value) rows of the build and of its supports that set the delay or the limit."""
    return scorer.raw_stats(build) + list(build.support_effects.duration if build.support_effects is not None else ())


def blast_of(scorer, build):
    """`blasts.Blast` of the build's skill, None for a skill without one or a use that is not the player's own."""
    if scorer.open_skills is None or build.skill not in catalog.FUSES or build.triggered_us is not None or build.base_damage:
        return None
    return blasts.of(scorer.open_skills, build.skill, build.skill_level, rows_of(scorer, build), scorer.replay.skill_tags(build.skill), build.charges)


def parts_of(scorer, build, hand=None):
    """The `Blast` when the scorer adds the blast of a later stat set to the build's skill. Two weapons: which of them the blast uses is not traced,
    so the set the build names is scored alone."""
    blast = None if hand is not None or build.hands else blast_of(scorer, build)
    return blast if blast is not None and blast.part > 1 and build.part in (1, catalog.FUSES[build.skill][1], blast.part) else None


def wait_ms(scorer, build):
    """Milliseconds between two uses of a skill that is nothing but its blast (Frost Bomb), None for any other."""
    blast = blast_of(scorer, build) if catalog.FUSES.get(build.skill, (None, 0))[1] == 1 else None
    return None if blast is None else blasts.between_uses_ms(blast)


def report(scorer, build, gaps):
    """`Score.gaps` with what the detonation time does: "blast". "changes" says whether a limit can make the time change the rate."""
    base = 0 if gaps is None else scorer.open_skills.value(build.skill, catalog.FUSE, build.skill_level)
    if not base or build.triggered_us is not None:
        return gaps
    blast, types = blast_of(scorer, build), scorer.replay.skill_tags(build.skill)
    if blast is None:
        ms, read = blasts.fuse_ms(base, rows_of(scorer, build), types)
        return {**gaps, "blast": {"fuse_ms": ms, "limit": None, "changes": False, "read": [list(r) for r in read]}}
    unread = set(gaps["unread"]) - ({catalog.FUSE, catalog.FUSES[build.skill][0]} if blast.most is not None else set())
    return {**gaps, "unread": sorted(unread), "blast": {"part": blast.part, "fuse_ms": blast.fuse_ms, "limit": blast.most,
                                                        "changes": blast.most is not None, "read": [list(r) for r in blast.read]}}


def score(scorer, build, enemy, blast, probe=None, strikes=None):
    """The `Score` of the uses and their blasts: dps over both, rate the uses per second, damage their quotient. probe holds what the use's own hit
    found at that rate, so a report that reads one hit (stun, ailments, recovery) is a lower bound; "blast" holds the blasts per second."""
    if blast.most is not None and scorer.open_skills.value(build.skill, catalog.FUSES[build.skill][0], build.skill_level) < 1:
        return scorer._finish(scorer._refused(["blast: not covered yet: the client states no limit for the blasts that wait"]))
    given = {k: v for k, v in (probe or {}).items() if k in ("declared", "pace")}
    repeated, supports = scorer._hits(build) != 1, build.support_effects
    steps = {1: replace(build, part=1), blast.part: replace(build, part=blast.part, support_effects=replace(supports, hits=1) if repeated else supports)}
    probes = {p: dict(given) for p in steps}
    per = {p: scorer._score_one(b, enemy, probes[p], strikes=strikes, step=True) for p, b in steps.items()}
    bad = [f"blast, stat set {p}: " + "; ".join(s.reasons) for p, s in per.items() if s.status != "scored"]
    if bad:
        return scorer._finish(scorer._refused(bad))
    own, after = per[1], per[blast.part]
    try:
        uses, more = blasts.pace(1 / own.rate, blast, own.damage, after.damage)
    except ZeroDivisionError:
        return scorer._finish(scorer._refused(["blast: the skill has no use time"]))
    if strikes is None and uses != own.rate and (scorer.leech is not None or scorer.mana):  # recovery and cost at the pace the player keeps
        whole = dict(given)
        own = scorer._score_one(replace(build, part=1), enemy, whole, strikes=(((None, probes[1]["breakdown"], probes[1]["bound"]),), uses), step=True)
        if own.status != "scored":
            return scorer._finish(own)
        probes[1] = whole
    if probe is not None:
        probe.update(probes[1], rate=uses, blast={"part": blast.part, "per_second": more})
        probe["ailment_hit"] = (*probe["ailment_hit"][:4], uses * probe["strikes"] * scorer._hits(build))
    dps, merged = own.damage * uses + after.damage * more, combo_score.merged(scorer, list(per.values()))
    hits = uses + more
    gaps = scorer._gaps(replace(build, part=1)) or {}
    return scorer._finish(replace(
        own, dps=dps, damage=dps / uses, rate=uses, **merged,
        average_hit=((own.average_hit or 0) * uses + (after.average_hit or 0) * more) / hits,
        gaps={**gaps, "blast": {**gaps["blast"], "uses_per_second": uses, "blasts_per_second": more,
                                                **({"open": REPEATS} if repeated else {})}}, digest=""))
