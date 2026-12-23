"""Score a build with Impale (#314, opt-in): the community score plus what later Hits extract from the build's Impales.

`score_impale(scorer, build, enemy, scenario, snapshot)` leaves `scorer.score` untouched: the plain `Score`, its digest and the
pins are returned as they are, and the Impale result is reported next to it (`combat.impale`, docs/specs/impale.md).
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ..combat import impale as imp, mana_model, modifiers
from ..combat.unique_jewels import folded
from .client_score import Build, EnemyProfile


@dataclass(frozen=True)
class ImpaleScore:
    """community: the plain Score. result: combat.impale.Result or None with reasons. total_dps: community dps plus the extra
    damage of the last half of the window (extraction and explosions of the build's own source and the declared ones)."""

    community: object
    result: object
    total_dps: Fraction | None
    source: dict
    reasons: tuple

    def as_dict(self):
        return {"schema": "evaluation.impale_score/1", "community_dps": str(self.community.dps),
                "total_dps": None if self.total_dps is None else str(self.total_dps),
                "source": self.source, "reasons": list(self.reasons),
                "result": None if self.result is None else self.result.as_dict(), "community_digest": self.community.digest}


def skill_rows(snapshot, stat_set, level):
    """[(source, stat, value)] of a skill stat set at a skill level: its constants and the per-level values."""
    row = snapshot["skills"].get(stat_set)
    if row is None:
        return []
    out = [(f"skill:{stat_set}", s, v) for s, v in row["constants"].items()]
    for stat, values in row["levels"].items():
        if str(level) in values:
            out.append((f"skill:{stat_set}", stat, values[str(level)]))
    return out


def source_from_breakdown(name, breakdown, rate, stats, *, attack, spell):
    """The Source of a hit breakdown (typed-hit): rate is swings per second, Physical is the landed Hit's before crit."""
    ranges = {k: (lo, hi) for k, lo, hi in breakdown.ranges}

    def mean(kind):
        lo, hi = ranges.get(kind, (0, 0))
        return Fraction(lo + hi) / 2

    physical = mean("physical") + (mean("cold") if stats.cold_as_physical else 0)
    return imp.Source(name, Fraction(rate), Fraction(breakdown.hit_pct), physical, stats, Fraction(breakdown.crit_pct),
                      Fraction(breakdown.crit_multiplier), attack, spell, hit_physical=mean("physical"))


@folded
def score_impale(scorer, build: Build, enemy: EnemyProfile, scenario: imp.Scenario, snapshot, *, hits_per_use=1,
                 stat_set=None, stats=(), two_handed=False, pinned=False) -> ImpaleScore:
    """stat_set: the skill stat set to read the impale stats of (default: the build's skill id). stats: declared extra
    [(source, stat, value)] rows (a support or a effect the build holds that is not read from nodes, items or the stat set)."""
    community = scorer.score(build, enemy)
    if community.status != "scored":
        return ImpaleScore(community, None, None, {}, ("community score refused",))
    probe = {}
    base = scorer._score(build, enemy, probe)
    if base.status != "scored" or "breakdown" not in probe:
        return ImpaleScore(community, None, None, {}, ("impale base score refused: " + "; ".join(base.reasons),))
    rules = imp.rules(snapshot)
    tags = scorer.replay.skill_tags(build.skill)
    opts = modifiers.options_of(scorer.passives, build.class_name, build.ascendancy)
    rows = mana_model.raw_stats(scorer.passives, scorer.gear, tuple(build.nodes), tuple(build.items), **opts)
    rows = list(rows) + skill_rows(snapshot, stat_set or build.skill, build.skill_level) + list(stats)
    st = imp.read_stats(rows, spell="Spell" in tags, two_handed=two_handed, pinned=pinned)
    rate = base.rate * hits_per_use
    src = source_from_breakdown(build.skill, probe["breakdown"], rate, st, attack="Attack" in tags, spell="Spell" in tags)
    try:
        result = imp.simulate((src,), rules, scenario, enemy.enemy, scorer.rules)
    except ValueError as exc:
        return ImpaleScore(community, None, None, {}, (str(exc),))
    info = {"stat_set": stat_set or build.skill, "can_impale": st.can_impale, "extracts": src.extracts,
            "kind": st.kind, "impales_per_swing": str(src.impales_per_swing()), "stored_per_impale": str(imp.magnitude(rules, src)),
            "hit_rate": str(rate), "unmodelled": list(st.unmodelled)}
    total = None if community.dps is None else community.dps + result.steady_dps
    return ImpaleScore(community, result, total, info, ())
