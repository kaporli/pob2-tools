"""What the score adds for channels and repeating skills (#391, standard mode): the share of the window a channel hits, both weapons in one hit, and
the report. The rules are in `combat.repeats`; the hits and the time of a use come from the timed replay. See docs/specs/open-skills.md."""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from ..catalog import open_skills as catalog
from ..catalog.repeats import FIELDS
from ..combat import repeats
from . import refusals


def row_of(scorer, build):
    """The `catalog.repeats` row that decides the build's score, None for any other skill, a later stat set, a trigger and a deployed use."""
    if scorer.open_skills is None or build.triggered_us is not None or build.skill in scorer.replay.deployed_skills:
        return None
    return scorer.open_skills.repeat(build.skill, build.part)


def paced(scorer, build, enemy, bound, rate):
    """(uses per second, bound use) of a channel in the enemy profile's window (`combat.repeats.loops`). The cost per minute of the bound use becomes
    its mean over the whole time: the client takes it only while the action channels (0x1c15530), up to the release or the end of the loops."""
    row = row_of(scorer, build)
    if row is None:
        return rate, bound
    hits, channels = repeats.loops(row, bound.duration_us, Fraction(str(enemy.window_s)) * 10 ** 6, bool(build.hands))
    if bound.rate_per_minute:
        busy = rate * (bound.channel_us or bound.duration_us) * channels / 10 ** 6
        bound = replace(bound, rate_per_minute=int(bound.rate_per_minute * min(busy, 1)))
    return rate * hits, bound


def both(scorer, build):
    """The build, with one hit of each worn weapon in every hit of a skill that hits with both."""
    if row_of(scorer, build) is None or not scorer.open_skills.both_weapons(build.skill):
        return build
    return replace(build, hits_per_use=build.hits_per_use * len(build.hands))


def report(scorer, build, gaps):
    """`Score.gaps` with "repeats": the kind of rule, what it assumes, and what the number leaves out."""
    row = None if gaps is None else row_of(scorer, build)
    if row is None:
        return gaps
    note = repeats.OPEN.get(row["kind"])
    read = {*FIELDS[row["kind"]][0].values(), catalog.BOTH_WEAPONS} - repeats.LEFT.get(row["kind"], frozenset())
    out = {**gaps, "unread": [s for s in gaps["unread"] if s not in read],
           "repeats": {"kind": row["kind"], "assumes": repeats.ASSUMES[row["kind"]], **({"open": note} if note else {})}}
    gap = refusals.with_open(gaps.get("not_covered"), note, repeats.ERRS.get(row["kind"], refusals.LOW))
    return {**out, "not_covered": gap} if gap else out
