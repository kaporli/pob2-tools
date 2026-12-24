"""Hits to die with the defence stats that depend on the hit or the state, and Thorns (#316, opt-in): `ClientScorer.score_hit_taken`.
Spec: docs/specs/hit-taken.md. The community score gives the pools, the enemy hit and the dps; `combat.hit_taken` counts the hits again and
`combat.thorns` gives the damage dealt back. `score()` and every pinned digest are unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ..combat import ascendancy, granted_buffs, hit_taken, incoming, thorns
from ..domain.identity import content_hash
from .mana_score import _plain, _sig, raw_rows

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


# Rows of the defence totals that this model reads from the stats: a row of another source (an aura) is not in the stats.
_READ_ROWS = frozenset(n for s, names in ROW_NAMES.items() if s not in thorns.INCREASED and s not in thorns.BASE and s != hit_taken.CRIT
                       for n in names)


def _pools(probe, raw, terms):
    """(pools, terms): each damage taken rule once. What the opt-in defence stats put in the pools from the stats of `terms` is taken out again;
    what the ascendancy rules, flasks and charms add stays, or moves to the terms where the two must add up."""
    pools, own, asc = probe["pools"], probe["mitigation"], probe["ascendancy"]
    held = {source for source, _, _ in raw}
    for source, name, _, value in probe["defence_applied"]:
        if value and source not in held and not source.startswith(ascendancy.MARK) and (name in _READ_ROWS or "_taken_as_" in name):
            raise ValueError(f"{name} of {source}: a damage taken row that no stat of the build gives is not read")
    if asc is not None:
        if asc.elemental_taken(probe["defence_applied"]):
            hit_taken.drop(terms, hit_taken.SHAMAN)  # in the pools
        # The stats of these grants name the granted stat, so they add to it.
        terms.shift.setdefault("physical", {})["fire"] = terms.shift.get("physical", {}).get("fire", 0) + asc.grant(ascendancy.GRANT_AS_FIRE)
        for k in ascendancy.ELEMENTS:
            terms.armour[k] = terms.armour.get(k, 0) + asc.grant(ascendancy.GRANT_ELEMENTAL)
        granted = asc.grant(ascendancy.GRANT_CRIT)
        if 0 < granted < 100:  # the hit's bonus has the granted part already
            terms.crit /= 1 - granted / 100
    if not isinstance(pools, incoming.MitigatedDefences):
        return pools, terms
    mine, change = dict(own.get("taken", ())), {"taken_as": ()}
    if mine:
        change["taken"] = tuple((k, v / mine[k] if mine.get(k) else 1.0 if k in mine else v) for k, v in pools.taken)
    if own.get("reduction"):
        change["reduction"] = max(pools.reduction - own["reduction"], 0)
    return replace(pools, **change), terms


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
    raw, source = raw_rows(scorer, build), getattr(hit, "source", "")
    totals, survival = probe["totals"], probe["survival"]
    # taken
    asc = probe["ascendancy"]
    terms = hit_taken.read(raw, source, build.conditions, dict(build.counts) if asc is None else asc.counts)
    if "chaos_immune" in probe["flags"]:
        terms.immune = ("chaos",)
    try:
        pools, terms = _pools(probe, raw, terms)
    except ValueError as exc:
        return refused(str(exc))
    resist = {k.lower(): (v["total"], v["max"]) for k, v in probe["resistances"].items()}
    walked = hit_taken.walk(pools, hit, terms, rules=scorer.rules, max_life=survival["life"], totals=resist)
    # The community's count, hit by hit: its pools without these stats.
    held = probe["pools"]
    around = dict(getattr(held, "bypass", ()))  # #388, opt-in: per type; the pool order then holds none
    every = getattr(getattr(held, "order", None), "bypass", 0) + around.get("physical", 0)
    plain = hit_taken.Terms(armour=dict.fromkeys(ascendancy.ELEMENTS, held.armour_elemental), immune=terms.immune,
                            bypass=every, bypass_chaos=around.get("chaos", 0) - around.get("physical", 0))
    before = hit_taken.walk(held, hit, plain, rules=scorer.rules, max_life=survival["life"], totals=resist)
    evade = hit_taken.evade_chance(pools, hit, scorer.rules)
    total = walked.hits / (1 - evade / 100)
    time = total / hit.hit_rate
    counted = incoming.Survival(walked.hits, total, total * sum(v for _, v in hit.damage), time, time < enemy.window_s)
    if getattr(pools, "order", None) is not None:
        counted = pools.order.delayed(counted, pools.life / (pools.life + pools.energy_shield), enemy.window_s)
    # The community's timeline knows the recovery but not these stats: its answer stands when a hit does no more than there.
    lasts = not counted.dies_before or (survival["survives"] and walked.hits >= before.hits - 1e-9)
    new = {**survival, "hits": _sig(counted.hits), "total_hits": _sig(counted.total_hits), "ehp": _sig(counted.ehp),
           "time_to_death": _sig(counted.time_to_death), "survives": lasts}
    # thorns
    got = thorns.read(raw, life=totals["Life"], mana=totals["Mana"], crit_bonus=scorer.rules.player_crit_bonus,
                      body_armour=any(i["slot"] == "Body Armour" for i in build.items), conditions=build.conditions)
    tags = scorer.replay.skill_tags(build.skill)
    dealt = float(community.rate) * probe["strikes"] * scorer._hits(build) * (community.hit_pct or 0) / 100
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
                        cov >= scorer.threshold, (), NOT_MODELLED + granted_buffs.assumed(build), rule)
    return replace(out, digest=content_hash(out.as_dict()))
