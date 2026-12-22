"""Score a totem, ballista or trap skill (#333, opt-in). Rule `deployables/4`.

`build.skill` is the deployer's client effect id (for example `SiegeBallistaPlayer`). The skill it deploys (its child) is scored
through the ordinary hit and timed models at the same level (with the gem levels the build adds to totem or trap skills), with the
weapon of the deployer, the damage, crit and speed rows of the build and of the deployable supports, and the deployer's own placement
or throw timing, limits and duration around it (`combat.deployables`). See docs/specs/deployables.md.

A totem that uses a socketed skill (Spell Totem, Mortar Cannon, Ancestral Warrior Totem) takes it as `socketed`, a
`combat.deployables.Socketed`. `build.supports` are the supports in the same gem: each one applies to the totem, to the socketed skill or to
both, as the client's skill types say. When a placement costs any mix of charges, the mix with the most dps is taken.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ..catalog import deployables as catalog
from ..combat import deployables
from ..domain.identity import content_hash


@dataclass(frozen=True)
class DeployedScore:
    status: str  # "scored" or "refused"
    reasons: tuple
    kind: str = ""
    deployer: str = ""
    child: str = ""
    plan: dict | None = None
    deployed: dict | None = None  # totems or traps kept up, and for a trap the trigger rate
    damage: Fraction | None = None  # expected damage of one use of the deployed skill (hit chance and crit included)
    rate: Fraction | None = None  # uses per second of one deployed skill (a totem's), or triggers per second (a trap)
    dps: Fraction | None = None
    dps_per_unit: Fraction | None = None  # one totem's dps (None for a trap)
    coverage: Fraction = Fraction(0)
    applied: tuple = ()
    unapplied: tuple = ()
    child_digest: str = ""
    rule: str = deployables.RULE
    digest: str = ""

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction):
                return str(x)
            if isinstance(x, dict):
                return {k: plain(v) for k, v in x.items()}
            if isinstance(x, (tuple, list)):
                return [plain(i) for i in x]
            return x
        return {k: plain(getattr(self, k)) for k in self.__dataclass_fields__}


def _finish(score):
    return replace(score, digest=content_hash(replace(score, digest="").as_dict()))


def _refused(reasons, **kw):
    return _finish(DeployedScore("refused", tuple(reasons), **kw))


def score_deployed(scorer, build, enemy, scenario=None, socketed=None):
    """socketed: the `combat.deployables.Socketed` skill of a totem that uses one."""
    snap = getattr(scorer, "deployables", None)
    if snap is None or build.skill not in snap["deployers"]:
        return _score(scorer, build, enemy, scenario, socketed)
    mixes = deployables.charge_mixes(snap, build.skill, scorer.raw_stats(build))
    scores = [_score(scorer, build, enemy, scenario, socketed, m) for m in mixes]
    return max(scores, key=lambda s: -1 if s.dps is None else s.dps)


def _score(scorer, build, enemy, scenario, socketed, charges=()):
    scenario = scenario or deployables.Scenario()
    snap = getattr(scorer, "deployables", None)
    if snap is None:
        return _refused(["the scorer was built without the deployables snapshot"])
    d = snap["deployers"].get(build.skill)
    if d is None:
        return _refused([f"{build.skill} is not a deployer (a totem, ballista or trap skill) in the client"], deployer=build.skill)
    meta = deployables.meta_support(snap, build.skill) if d["kind"] != "trap" else None
    inner, types = None, frozenset()
    if meta and socketed is None:
        return _refused([f"{build.skill} uses a socketed skill: name it (socketed)"], deployer=build.skill, kind=d["kind"])
    if socketed is not None:
        if not meta:
            return _refused([f"{build.skill} has a skill of its own, not a socketed one"], deployer=build.skill, kind=d["kind"])
        types = scorer.replay.skill_tags(socketed.skill)
        wrong = deployables.refused_socketed(snap, build.skill, socketed.skill, types)
        timing = scorer.replay._timed.timing_row(socketed.skill, socketed.level)
        if wrong or timing is None:
            return _refused(wrong or [f"{socketed.skill}: no level {socketed.level}"], deployer=build.skill, kind=d["kind"])
        types = deployables.socketed_types(snap, build.skill, types)
        inner = {"skill": socketed.skill, "types": types, "cooldown_us": timing["cooldown_us"]}
    child = catalog.scored_child(d) if socketed is None else socketed.skill
    if child is None:
        return _refused([f"{build.skill} deploys no skill with a direct hit (its effect is not damage)"], deployer=build.skill,
                        kind=d["kind"])
    own = tuple(s for s in build.supports if s[0] in snap["supports"])
    kept = tuple(s for s in build.supports if s[0] not in snap["supports"])
    wrong = deployables.refused_supports(snap, build.skill, own, types)
    if wrong:
        return _refused(["support: " + w for w in wrong], deployer=build.skill, kind=d["kind"], child=child)
    raw = scorer.raw_stats(build)
    bonus, levels = deployables.level_bonus(snap, build.skill, raw)
    level = build.skill_level + bonus
    row = scorer.replay._timed.timing_row(build.skill, level)
    if row is None:
        return _refused([f"{build.skill}: no level {level}"], deployer=build.skill, kind=d["kind"], child=child)
    weapon = next((i["base_id"] for i in build.items if i["slot"] == "Weapon 1"), None)
    implicit = scorer.replay.weapon_implicit_stats(weapon) if weapon else []
    # the trap tool's rearm and limit implicits are read by the plan; the hit does not need them
    neutral = frozenset(st for st, _ in implicit if st in deployables.TRAP_IMPLICIT)
    first = replace(build, skill=child, skill_level=level, supports=kept, speed_pct=100, extra_rows=(), neutral_weapon_stats=neutral)
    if socketed is not None:
        first = replace(first, skill_level=socketed.level, part=socketed.part)
    hit = tuple(enemy.hit.damage) if scenario.hits_per_second else ()
    if hit:  # an enemy hit is worth its crits on average
        hit = tuple((t, v * (1 + enemy.hit.crit_chance / 100 * enemy.hit.crit_bonus / 100)) for t, v in hit)
    maximum = scorer.rules.monster_max_resist if scenario.hits_per_second else 75
    try:
        treq, _ = scorer.replay.resolve(scorer._request(first, enemy, dict(build.counts)))
        stats = raw + [(f"weapon:{weapon}", st, v) for st, v in implicit if st in neutral]
        plan = deployables.plan(snap, build.skill, level, row, treq.weapon_us, stats, own, build.speed_pct, weapon=weapon,
                                counts=scenario.counts, socketed=inner, charges=charges)
    except ValueError as exc:
        return _refused(["plan: " + str(exc)], deployer=build.skill, kind=d["kind"], child=child)
    try:
        out = deployables.deployed(plan, scenario, hit, maximum)
    except ValueError as exc:
        return _refused(["scenario: " + str(exc)], deployer=build.skill, kind=d["kind"], child=child)
    conditions = build.conditions
    if plan.kind != "trap" and out["totems"] >= 1:  # a totem is up whenever its skill is used
        conditions = frozenset(conditions) | {deployables.TOTEM_CONDITION}
    rows = tuple(plan.rows) + deployables.standing_rows(plan, out, scenario) + tuple(build.extra_rows)
    sc = scorer._score_one(replace(first, conditions=conditions, extra_rows=rows, recovery_pct=plan.child_recovery_pct), enemy)
    if sc.status != "scored":
        return _refused(["child " + child + ": " + r for r in sc.reasons], deployer=build.skill, kind=d["kind"], child=child)
    if plan.kind == "trap":
        rate = out["rate"]
        dps, unit = sc.damage * rate, None
    else:
        rate = sc.rate * 100 / (100 + plan.idle_pct)
        unit = sc.damage * rate
        dps = unit * out["totems"]
    shown = {k: plan.__dict__[k] for k in ("level", "place_us", "cooldown_us", "stored_uses", "limit", "duration_us", "arming_us",
                                           "rearm_pct", "rearm_us", "manual", "throws", "life", "guard", "idle_pct", "child_recovery_pct")}
    shown["charges"] = dict(plan.charges)
    shown["applied"] = [list(a) for a in levels + plan.applied]
    shown["unapplied"] = [list(u) for u in plan.unapplied]
    return _finish(DeployedScore("scored", (), plan.kind, build.skill, child, shown, out, sc.damage, rate, dps, unit, sc.coverage,
                                 sc.applied, sc.unapplied, sc.digest))
