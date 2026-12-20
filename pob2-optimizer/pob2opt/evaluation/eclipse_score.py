"""Eclipse-weighted score of a build (#311, opt-in). See docs/specs/darkness.md.

`ClientScorer.score_eclipse(build, enemy, scenario)` scores the build as declared, scores it again with the Ambushing wordings
declared (every attack counts as used from Stealth while Eclipse lasts), runs the Eclipse trace (`combat.darkness`) and weights
the two by the uptime: dps = uptime x ambush dps + (1 - uptime) x ((1 - q) x plain dps + q x ambush dps), q the declared share of
uses that Ambush without Eclipse (0 unless declared). A dual wielded strike that Ambushes hits with both weapons, each for the
percent the client gives (`active_skill_damage_+%_final_while_dual_wielding_when_ambushing`): the ambush dps of a build with
`hands` is the alternating dps x the number of hands x (1 + that percent / 100). That is a model choice: the client gives the
percent and the wording "both weapons Hit separately", not the attack time of such a use.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ..combat import darkness as dark, mana_model, modifiers

DUAL_AMBUSH_STAT = "active_skill_damage_+%_final_while_dual_wielding_when_ambushing"


@dataclass(frozen=True)
class EclipseScenario:
    """eclipse_level: the level of the Eclipse gem. declared: the inputs the client lacks (`combat.darkness.Declared`).
    ambush_share_without_eclipse: q, the share of uses that Ambush outside Eclipse (declared, default 0).
    horizon_s, step_s: the trace length and the Darkness income step."""

    eclipse_level: int
    declared: dark.Declared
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


def ambush_words(score):
    """The Ambushing wordings the unconditioned score lists as required by an unapplied row."""
    words = set()
    for entry in score.unapplied:
        if entry[4].startswith("requires "):
            words.update(w for w in entry[4][len("requires "):].split(", ") if "Ambush" in w)
    return tuple(sorted(words))


def score_eclipse(scorer, build, enemy, scenario) -> EclipseScore:
    snap = scorer.darkness
    community = scorer.score(build, enemy)

    def refuse(*why):
        return EclipseScore(community, None, None, None, None, None, (), Fraction(1), tuple(why))

    if snap is None:
        raise ValueError("score_eclipse needs the darkness snapshot (hashes['darkness'], catalog.darkness)")
    if community.status != "scored":
        return refuse("community score refused: " + "; ".join(community.reasons))
    base = scorer.score(replace(build, conditions=frozenset(), counts={}), enemy)
    words = ambush_words(base if base.status == "scored" else community)
    ambush = scorer.score(replace(build, conditions=frozenset(build.conditions) | frozenset(words)), enemy)
    if ambush.status != "scored":
        return refuse("ambush score refused: " + "; ".join(ambush.reasons))
    opts = modifiers.options_of(scorer.passives, build.class_name, build.ascendancy)
    raw = mana_model.raw_stats(scorer.passives, scorer.gear, tuple(build.nodes), tuple(build.items), **opts)
    stats = dark.build_stats(raw)
    index = scorer.replay.jewel_index
    for jewel in build.jewels:  # raw_stats reads nodes and worn items; the jewels' stats are added here
        for mod in jewel["mods"]:
            for (stat, _), value in zip(index[mod["mod_id"]]["stats"], mod["values"]):
                stats[stat] = stats.get(stat, 0) + value
    try:
        model = dark.eclipse_uptime(snap, scenario.eclipse_level, scenario.declared, stats, scenario.horizon_s, scenario.step_s)
    except ValueError as exc:
        return refuse("eclipse: " + str(exc))
    factor = Fraction(1)
    if build.hands:
        pct = snap["effects"].get("MeleeDaggerDaggerPlayer", {}).get("constants", {}).get(DUAL_AMBUSH_STAT) \
            if build.skill == "MeleeDaggerDaggerPlayer" else None
        if pct is not None:
            factor = len(build.hands) * (1 + Fraction(pct, 100))
    plain, amb = community.dps, ambush.dps * factor
    q = Fraction(scenario.ambush_share_without_eclipse).limit_denominator(10 ** 6)
    u = Fraction(model.uptime).limit_denominator(10 ** 6)
    weighted = u * amb + (1 - u) * ((1 - q) * plain + q * amb)
    reasons = () if words else ("no Ambushing wording is asked by an unapplied row: the ambush score equals the plain one",)
    return EclipseScore(community, ambush, model, plain, amb, float(f"{float(weighted):.12g}"), words, factor, reasons)
