"""The score of a skill whose use leaves a blast that goes off after a delay (#333, opt-in open skills). See docs/specs/open-skills.md.

A use is its own hit and the hit of a later stat set, one each on one target. `combat.blasts` says how many of the uses get their blast. With two
weapons both hits are those of `ClientScorer._score_hands`, and all blasts share one limit. A totem's blasts are added by `deployed`.
"""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from ..catalog import open_skills as catalog
from ..combat import blasts, deployables
from . import combo_score, refusals

REPEATS = "not covered yet: whether a repeated hit leaves a blast of its own; the use counts one"
IN_TOTEM = "not covered yet: the blast when a totem uses the skill; a use counts its own hit"
IMPACT = "not covered yet: a hit of the projectile as it lands, none was found; the use counts its explosion alone"


def rows_of(scorer, build):
    """The raw (source, stat, value) rows of the build and of its supports that set the delay or the limit."""
    return scorer.raw_stats(build) + list(build.support_effects.duration if build.support_effects is not None else ())


def blast_of(scorer, build, deployed=False):
    """`blasts.Blast` of the build's skill, None for a skill without one or a use that is not the player's own (deployed: not a totem's)."""
    if scorer.open_skills is None or build.skill not in catalog.FUSES or build.triggered_us is not None or build.base_damage:
        return None
    return blasts.of(scorer.open_skills, build.skill, build.skill_level, rows_of(scorer, build), scorer.replay.skill_tags(build.skill), build.charges,
                     deployed)


def parts_of(scorer, build):
    """The `Blast` when the scorer adds the blast of a later stat set to the build's skill."""
    blast = blast_of(scorer, build)
    return blast if blast is not None and blast.part > 1 and build.part in (1, catalog.FUSES[build.skill][1], blast.part) else None


def wait_ms(scorer, build):
    """Milliseconds between two uses of a skill that is nothing but its blast (Frost Bomb), None for any other."""
    blast = blast_of(scorer, build) if catalog.FUSES.get(build.skill, (None, 0))[1] == 1 else None
    return None if blast is None else blasts.between_uses_ms(blast)


def _paced(gaps, skill):
    """The unread stats of the gaps without the two that set the pace."""
    return sorted(set(gaps["unread"]) - {catalog.FUSE, catalog.FUSES[skill][0]})


def report(scorer, build, gaps):
    """`Score.gaps` with what the detonation time does: "blast". "changes" says whether a limit can make the time change the rate."""
    base = 0 if gaps is None else scorer.open_skills.value(build.skill, catalog.FUSE, build.skill_level)
    if not base or build.triggered_us is not None:
        return gaps
    blast, types = blast_of(scorer, build), scorer.replay.skill_tags(build.skill)
    if blast is None:
        ms, read = blasts.fuse_ms(base, rows_of(scorer, build), types)
        return {**gaps, "blast": {"fuse_ms": ms, "limit": None, "changes": False, "read": [list(r) for r in read]}}
    paced = blast.most is not None and blast.part == 1  # its use time holds the wait already; `score` says so for the others
    return {**gaps, "unread": _paced(gaps, build.skill) if paced else gaps["unread"],
            "blast": {"part": blast.part, "fuse_ms": blast.fuse_ms, "limit": blast.most, "changes": blast.most is not None,
                      "read": [list(r) for r in blast.read]}}


def _both(scorer, build):
    """(the build, the percent) of a skill that hits with both weapons in one use: one hit of each, at the skill's factor for two weapons. The
    percent is None for any other skill and with one weapon."""
    opened = scorer.open_skills
    if not build.hands or catalog.BOTH_WEAPONS not in opened.stats(build.skill, 1):
        return build, None
    pct = opened.value(build.skill, catalog.DUAL_DAMAGE, build.skill_level)
    row = deployables._row(f"skill:{build.skill}", catalog.DUAL_DAMAGE, "MORE", pct)
    return replace(build, extra_rows=(*build.extra_rows, row), hits_per_use=build.hits_per_use * len(build.hands)), pct


def _set(scorer, build, enemy, probe, uses=None):
    """The `Score` of one stat set. uses: the uses per second of the recovery and cost reports, None for the skill's own rate."""
    if build.hands:
        return scorer._score_hands(build, enemy, probe, step=True, uses=uses)
    return scorer._score_one(build, enemy, probe, strikes=None if uses is None else (((None, probe["breakdown"], probe["bound"]),), uses), step=True)


def _at(probe, share):
    """The probe of a hit at `share` of the uses per second it was found with."""
    return {**probe, "rate": probe["rate"] * share, "ailment_hit": (*probe["ailment_hit"][:4], probe["ailment_hit"][4] * share)}


def score(scorer, build, enemy, blast, probe=None):
    """The `Score` of the uses and their blasts: dps over both, rate the uses per second, damage their quotient. probe holds what the use's own hit
    found at that rate, so a report that reads one hit (stun, ailments, recovery) is a lower bound; "blast" holds the blasts per second."""
    if blast.most is not None and scorer.open_skills.value(build.skill, catalog.FUSES[build.skill][0], build.skill_level) < 1:
        return scorer._finish(scorer._refused(["blast: not covered yet: the client states no limit for the blasts that wait"]))
    supports, one_hit = build.support_effects, build.skill in blasts.ONE_HIT
    repeated = supports is not None and supports.hits != 1 and not one_hit
    build, dual = _both(scorer, build)
    given = {k: v for k, v in (probe or {}).items() if k in ("declared", "pace")}
    steps = {} if one_hit else {1: replace(build, part=1)}
    steps[blast.part] = replace(build, part=blast.part, support_effects=replace(supports, hits=1) if repeated else supports)
    probes = {p: dict(given) for p in steps}
    per = {p: _set(scorer, b, enemy, probes[p]) for p, b in steps.items()}
    bad = [f"blast, stat set {p}: " + "; ".join(s.reasons) for p, s in per.items() if s.status != "scored"]
    if bad:
        return scorer._finish(scorer._refused(bad))
    first = min(steps)
    own, after = per[first], per[blast.part]
    try:
        uses, more = (own.rate, Fraction(0)) if one_hit else blasts.pace(1 / own.rate, blast, own.damage, after.damage)
    except ZeroDivisionError:
        return scorer._finish(scorer._refused(["blast: the skill has no use time"]))
    share = uses / own.rate
    if share != 1 and (scorer.leech is not None or scorer.mana):  # recovery and cost at the pace the player keeps
        whole = {**probes[first], **given} if not build.hands else dict(given)
        own = _set(scorer, steps[first], enemy, whole, uses)
        if own.status != "scored":
            return scorer._finish(own)
        probes[first] = whole
    if probe is not None:
        probe.update(probes[first], rate=uses, blast={"part": blast.part, "per_second": uses if one_hit else more})
        if build.hands:
            probe["hands"] = [(h, _at(p, share), part) for h, p, part in probe["hands"]]
        else:
            probe["ailment_hit"] = (*probe["ailment_hit"][:4], uses * probe["strikes"] * scorer._hits(build))
    dps, merged = own.damage * uses + after.damage * more, combo_score.merged(scorer, list(per.values()))
    hits, gaps = uses + more, scorer._gaps(steps[first]) or {}
    unread = gaps["unread"] if blast.most is None else _paced(gaps, build.skill)
    if dual is not None:
        unread = [s for s in unread if s not in (catalog.BOTH_WEAPONS, catalog.DUAL_DAMAGE)]
    said = {"uses_per_second": uses, "blasts_per_second": uses if one_hit else more, **({} if dual is None else {"both_weapons_more_pct": dual}),
            **({"open": IMPACT} if one_hit else {"open": REPEATS} if repeated else {})}
    gap = refusals.with_open(gaps.get("not_covered"), said.get("open")) if scorer.mode else None
    return scorer._finish(replace(
        own, dps=dps, damage=dps / uses, rate=uses, **merged,
        average_hit=((own.average_hit or 0) * uses + (after.average_hit or 0) * more) / hits,
        gaps={**gaps, "unread": unread, "blast": {**gaps["blast"], **said}, **({"not_covered": gap} if gap else {})}, digest=""))


def in_totem(scorer, build):
    """(the build of the use's own hit, its `Blast` or None) of a skill a totem uses."""
    blast = None if getattr(scorer, "open_skills", None) is None else blast_of(scorer, build, True)
    if blast is None or blast.part == 1 or build.part not in (1, blast.part):
        return build, None
    return replace(build, part=1), blast


def deployed(scorer, build, enemy, blast, rate, totems):
    """What the blasts add when totems use the skill: ("blast" of the report, damage per second of one totem, their `Score` or None). build, blast: of
    `in_totem`. rate: the uses per second of one totem. A totem does not wait. The totems share the character's limit (**model choice**, the lower
    reading: whose list the blasts of a totem are on was not found). Only the blast of Earthquake is scored; for another skill the report names the gap."""
    shown = {"part": blast.part, "fuse_ms": blast.fuse_ms, "limit": blast.most, "read": [list(r) for r in blast.read]}
    if not blast.keeps_old:
        return {**shown, "open": IMPACT if build.skill in blasts.ONE_HIT else IN_TOTEM}, Fraction(0), None
    after, many = scorer._score_one(replace(build, part=blast.part), enemy, step=True), max(totems, Fraction(1))
    if after.status != "scored":
        return {**shown, "blasts_per_second": Fraction(0), "open": "not covered yet: " + "; ".join(after.reasons)}, Fraction(0), None
    made = blasts.unwaited(1 / (rate * many), blast) / many
    return {**shown, "blasts_per_second": made}, made * after.damage, after
