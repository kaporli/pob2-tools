"""Eclipse-weighted score of a build (#311, opt-in). See docs/specs/darkness.md.

`ClientScorer.score_eclipse(build, enemy, scenario)` scores the build as the caller declared it (its conditions and counts), scores it
again with the Ambushing wordings added (every attack counts as used from Stealth while Eclipse lasts), runs the Eclipse trace
(`combat.darkness`) and weights the two by the uptime: dps = uptime x ambush dps + (1 - uptime) x ((1 - q) x plain dps + q x
ambush dps), q the scenario's share of uses that Ambush without Eclipse (0 unless given). The Ambushing wordings are the
`requires` the client stat lexicon gives to every stat whose id names Ambush. A skill's own Ambush damage stats are constants of its
stat set, which the hit does not read (they are not in `stat_sets.DAMAGE_STATS`), so `ambush_factor` applies them once: a skill
with `active_skill_damage_+%_final_when_ambushing` gets (1 + percent / 100); one that hits with both weapons when dual wielding
(`..._while_dual_wielding_when_ambushing`) gets the number of hands x (1 + percent / 100). The client gives the percent and "both
weapons Hit separately", not the attack time of such a use: that is a model choice.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ..combat import darkness as dark

SINGLE_AMBUSH_STAT = "active_skill_damage_+%_final_when_ambushing"
DUAL_AMBUSH_STAT = "active_skill_damage_+%_final_while_dual_wielding_when_ambushing"


@dataclass(frozen=True)
class EclipseScenario:
    """eclipse_level: the level of the Eclipse gem. declared: the inputs the client lacks (`combat.darkness.Declared`).
    ambush_share_without_eclipse: q, the share of uses that Ambush outside Eclipse (declared, default 0).
    impale_events, impale_cap: `combat.impale.eclipse_events(result)` and `eclipse_cap(rules)` of the Impale model (#314).
    extra_stats: client stat ids and values the caller read from client mods the gear snapshot cannot hold (an item's trigger).
    horizon_s, step_s: the trace length and the Darkness income step."""

    eclipse_level: int
    declared: dark.Declared
    extra_stats: tuple = ()
    impale_events: tuple = ()
    impale_cap: int | None = None
    ambush_share_without_eclipse: float = 0.0
    horizon_s: float = 600.0
    step_s: float = 0.25


@dataclass(frozen=True)
class EclipseScore:
    community: object  # the Score of the build as declared
    ambush: object | None  # the Score with the Ambushing wordings declared
    model: dark.EclipseModel | None
    plain_dps: Fraction | None
    ambush_dps: Fraction | None
    weighted_dps: float | None
    ambush_words: tuple
    dual_ambush_factor: Fraction
    reasons: tuple

    def as_dict(self):
        def num(x):
            return None if x is None else float(f"{float(x):.12g}")
        return {"schema": "evaluation.eclipse_score/1", "community_dps": num(self.plain_dps),
                "ambush_dps": num(self.ambush_dps), "weighted_dps": self.weighted_dps,
                "dual_ambush_factor": str(self.dual_ambush_factor), "ambush_words": list(self.ambush_words),
                "eclipse": None if self.model is None else self.model.as_dict(), "reasons": list(self.reasons),
                "community_digest": self.community.digest}


def ambush_words(scorer):
    """The wordings the client stat lexicon requires of a stat whose id names Ambush (gear, passives and jewels)."""
    words = set()
    for index in (scorer.gear, scorer.passives, scorer.replay.jewel_index):
        for stat, result in (getattr(index, "derived", None) or {}).items():
            if "ambush" in stat:
                words.update(result.get("requires") or ())
    return tuple(sorted(words))


def ambush_factor(snapshot, build):
    """The Ambush damage the skill's own stat set gives and the hit does not read, as a factor on the ambush dps."""
    stats = snapshot["ambush_damage"].get(build.skill, {})
    factor = Fraction(1)
    if DUAL_AMBUSH_STAT in stats and build.hands:
        factor *= len(build.hands) * (1 + Fraction(stats[DUAL_AMBUSH_STAT], 100))
    elif SINGLE_AMBUSH_STAT in stats:
        factor *= 1 + Fraction(stats[SINGLE_AMBUSH_STAT], 100)
    return factor


def score_eclipse(scorer, build, enemy, scenario) -> EclipseScore:
    snap = scorer.darkness
    community = scorer.score(build, enemy)

    def refuse(*why):
        return EclipseScore(community, None, None, None, None, None, (), Fraction(1), tuple(why))

    if snap is None:
        raise ValueError("score_eclipse needs the darkness snapshot (hashes['darkness'], catalog.darkness)")
    if community.status != "scored":
        return refuse("community score refused: " + "; ".join(community.reasons))
    words = ambush_words(scorer)
    ambush = scorer.score(replace(build, conditions=frozenset(build.conditions) | frozenset(words)), enemy)
    if ambush.status != "scored":
        return refuse("ambush score refused: " + "; ".join(ambush.reasons))
    stats = dark.build_stats(list(scorer.raw_stats(build)) + [("extra", st, v) for st, v in scenario.extra_stats])
    try:
        model = dark.eclipse_uptime(snap, scenario.eclipse_level, scenario.declared, stats, scenario.horizon_s, scenario.step_s,
                                  scenario.impale_events, scenario.impale_cap)
    except ValueError as exc:
        return refuse("eclipse: " + str(exc))
    factor = ambush_factor(snap, build)
    plain, amb = community.dps, ambush.dps * factor
    q = Fraction(scenario.ambush_share_without_eclipse).limit_denominator(10 ** 6)
    u = Fraction(model.uptime).limit_denominator(10 ** 6)
    weighted = u * amb + (1 - u) * ((1 - q) * plain + q * amb)
    reasons = () if words else ("the lexicon has no Ambushing wording: the ambush score equals the plain one",)
    return EclipseScore(community, ambush, model, plain, amb, float(f"{float(weighted):.12g}"), words, factor, reasons)
