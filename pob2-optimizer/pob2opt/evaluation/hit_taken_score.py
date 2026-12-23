"""Hits to die with the defence stats that depend on the hit or the state, and Thorns (#316, opt-in): `ClientScorer.score_hit_taken`.
Spec: docs/specs/hit-taken.md. The community score gives the pools, the enemy hit and the dps; `combat.hit_taken` counts the hits again and
`combat.thorns` gives the damage dealt back. `score()` and every pinned digest are unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ..catalog import socket_rows
from ..combat import hit_taken, incoming, thorns
from ..domain.identity import content_hash
from .mana_score import _plain, _sig

SCHEMA = "evaluation.hit_taken_score/1"
SUFFIX = "+hit-taken"
NOT_MODELLED = (
    "recovery between the hits (regeneration, leech, recoup, recharge, flasks): the hits are counted without it",
    "Thorns: conditional and per count damage, conversion, gain as extra damage, ailments and leech of the generic hit stats are not read",
    "damage taken stats of a kind of hit the enemy does not declare",
    "a player who is dead deals no Thorns damage: the rate is the one while alive",
)
ROW_NAMES = {
    **{s: ("DamageTaken", "PhysicalDamageTaken", *(f"text:{k}_damage_taken" for k in ("fire", "cold", "lightning", "chaos", "elemental")))
       for s in (*hit_taken.INCREASED, *hit_taken.MORE)},
    **{s: ("ArmourAppliesToElemental",) for s in hit_taken.ARMOUR},
    **{s: ("PhysicalDamageReductionAdditional",) for s in hit_taken.REDUCTION},
    hit_taken.CRIT: ("CritMultiplier",),
    **{s: ("ThornsDamage",) for s in thorns.INCREASED if "thorns" in s},
    **{s: (f"Thorns{k.capitalize()}{('Min', 'Max')[i]}",) for s, (k, i) in thorns.BASE.items()},
}


@dataclass(frozen=True)
class HitTakenScore:
    """community: the `Score` this one starts from. survival: the community's with hits, total_hits, ehp, time_to_death and survives counted
    hit by hit. taken: damage per type of the first hit and of the one that kills. thorns: damage per Thorns hit, rates and dps. dps: the
    community dps plus the Thorns dps."""

    community: object
    status: str = "scored"
    dps: Fraction | None = None
    survival: dict | None = None
    taken: dict | None = None
    thorns: dict | None = None
    consumed: tuple = ()
    skipped: tuple = ()
    moved: tuple = ()
    coverage: Fraction = Fraction(0)
    ranked: bool = False
    reasons: tuple = ()
    not_modelled: tuple = ()
    rule: str = ""
    digest: str = ""

    def as_dict(self):
        out = {f: _plain(getattr(self, f)) for f in self.__dataclass_fields__ if f != "community"}
        return {"schema": SCHEMA, **out, "community_digest": self.community.digest}


def _pools(scorer, build, probe):
    """The pools without the defence stats this model reads itself (they are in them with `defence_stats=True`)."""
    pools = probe["pools"]
    if not getattr(scorer.replay, "defence_stats", False):
        return pools
    if "flasks" in probe["survival"]:
        raise ValueError("defence_stats with flasks: the physical reduction of the two cannot be told apart")
    return replace(pools, taken=(), taken_as=(), reduction=0) if isinstance(pools, incoming.MitigatedDefences) else pools


def score_hit_taken(scorer, build, enemy):
    rule = scorer.rule + SUFFIX
    probe = {}
    community = scorer._score(build, enemy, probe)

    def refused(*reasons):
        return HitTakenScore(community, "refused", reasons=reasons, rule=rule)
    if community.status != "scored":
        return refused("community score refused", *community.reasons)
    crit_pct = probe["crit_pct"]
    if build.hands:
        probe = {}
        scorer._score_one(build, enemy, probe, hand=build.hands[0])
    hit = probe["enemy_hit"]
    if hit.hit_rate is None:
        return refused("the enemy hit has no hit rate")
    try:
        pools = _pools(scorer, build, probe)
    except ValueError as exc:
        return refused(str(exc))
    raw, source = socket_rows.raw_stats(scorer.gear, build.items, scorer.raw_stats(build)), getattr(hit, "source", "")
    totals, survival = probe["totals"], probe["survival"]
    # taken
    terms = hit_taken.read(raw, source, build.conditions)
    if "chaos_immune" in probe["flags"]:
        terms.immune = ("chaos",)
    walked = hit_taken.walk(pools, hit, terms, rules=scorer.rules, max_life=survival["life"], totals={k.lower(): (v["total"], v["max"]) for k, v in probe["resistances"].items()})
    evade = incoming.evade_chance(pools.evasion, hit.accuracy, rules=scorer.rules)
    total = walked.hits / (1 - evade / 100)
    time = total / hit.hit_rate
    ehp = total * sum(v for _, v in hit.damage)
    new = {**survival, "hits": _sig(walked.hits), "total_hits": _sig(total), "ehp": _sig(ehp), "time_to_death": _sig(time),
           "survives": not time < enemy.window_s}
    # thorns
    got = thorns.read(raw, life=totals["Life"], mana=totals["Mana"], crit_bonus=scorer.rules.player_crit_bonus,
                      body_armour=any(i["slot"] == "Body Armour" for i in build.items), conditions=build.conditions)
    tags = scorer.replay.skill_tags(build.skill)
    dealt = float(community.rate) * probe["strikes"] * (community.hit_pct or 0) / 100
    rates = thorns.rates(got, source=source, hits_taken=Fraction(repr(hit.hit_rate)) * (100 - evade) / 100,
                         melee_attack="Attack" in tags and "Melee" in tags, hits_dealt=Fraction(repr(_sig(dealt))),
                         crit_pct=Fraction(repr(_sig(crit_pct))))
    one, back = thorns.per_hit(got, enemy.enemy, scorer.rules), thorns.returned_per_hit(got, enemy.enemy, scorer.rules)
    extra = (rates["retaliate"] + rates["on_hit"]) * one + rates["returned"] * back
    report = {"damage": got.damage, "crit_pct": got.crit, "crit_bonus": got.bonus, "per_hit": one, "returned_per_hit": back, "rates": rates,
              "dps": extra}
    used = list(terms.consumed)
    if rates["retaliate"] or rates["on_hit"]:
        used += [r for r in got.consumed if r[1] not in thorns.RETURN]
    if rates["returned"]:
        used += [r for r in got.consumed if r[1] in thorns.RETURN]
    cov, moved = scorer._count_consumed(community, used, ROW_NAMES)
    out = HitTakenScore(community, "scored", community.dps + extra, new,
                        {"first": {k: _sig(v) for k, v in walked.first.items()}, "last": {k: _sig(v) for k, v in walked.last.items()},
                         "low_life_at_hit": walked.low_life_at}, report, tuple(used), tuple(terms.skipped + got.skipped), moved, cov,
                        cov >= scorer.threshold, (), NOT_MODELLED, rule)
    return replace(out, digest=content_hash(out.as_dict()))
