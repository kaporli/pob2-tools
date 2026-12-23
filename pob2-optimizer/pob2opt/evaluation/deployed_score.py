"""Score a totem, ballista or trap skill (#333, opt-in). Rule `deployables/3`.

`build.skill` is the deployer's client effect id (for example `SiegeBallistaPlayer`). The skill it deploys (its child) is scored
through the ordinary hit and timed models at the same level (with the gem levels the build adds to totem or trap skills), with the
weapon of the deployer, the damage, crit and speed rows of the build and of the deployable supports, and the deployer's own placement
or throw timing, limits and duration around it (`combat.deployables`). See docs/specs/deployables.md.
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


def score_deployed(scorer, build, enemy, scenario=None):
    scenario = scenario or deployables.Scenario()
    snap = getattr(scorer, "deployables", None)
    if snap is None:
        return _refused(["the scorer was built without the deployables snapshot"])
    d = snap["deployers"].get(build.skill)
    if d is None:
        return _refused([f"{build.skill} is not a deployer (a totem, ballista or trap skill) in the client"], deployer=build.skill)
    child = catalog.scored_child(d)
    if child is None:
        return _refused([f"{build.skill} deploys no skill with a direct hit (its effect is not damage)"], deployer=build.skill,
                        kind=d["kind"])
    own = tuple(s for s in build.supports if s[0] in snap["supports"])
    kept = tuple(s for s in build.supports if s[0] not in snap["supports"])
    wrong = deployables.refused_supports(snap, build.skill, own)
    if wrong:
        return _refused(["support: " + w for w in wrong], deployer=build.skill, kind=d["kind"], child=child)
    raw = scorer.raw_stats(build)
    # a resolved level (`score_gems`, #373) already holds the totem and trap level stats
    bonus, levels = (0, ()) if build.level_final else deployables.level_bonus(snap, build.skill, raw)
    level = build.skill_level + bonus
    row = scorer.replay._timed.timing_row(build.skill, level)
    if row is None:
        return _refused([f"{build.skill}: no level {level}"], deployer=build.skill, kind=d["kind"], child=child)
    weapon = next((i["base_id"] for i in build.items if i["slot"] == "Weapon 1"), None)
    implicit = scorer.replay.weapon_implicit_stats(weapon) if weapon else []
    # the trap tool's rearm and limit implicits are read by the plan; the hit does not need them
    neutral = frozenset(st for st, _ in implicit if st in deployables.TRAP_IMPLICIT)
    first = replace(build, skill=child, skill_level=level, supports=kept, speed_pct=100, extra_rows=(), neutral_weapon_stats=neutral)
    hit = tuple(enemy.hit.damage) if scenario.hits_per_second else ()
    if hit:  # an enemy hit is worth its crits on average
        hit = tuple((t, v * (1 + enemy.hit.crit_chance / 100 * enemy.hit.crit_bonus / 100)) for t, v in hit)
    maximum = scorer.rules.monster_max_resist if scenario.hits_per_second else 75
    try:
        treq, _ = scorer.replay.resolve(scorer._request(first, enemy, dict(build.counts)))
        stats = raw + [(f"weapon:{weapon}", st, v) for st, v in implicit if st in neutral]
        plan = deployables.plan(snap, build.skill, level, row, treq.weapon_us, stats, own, build.speed_pct, weapon=weapon,
                                counts=scenario.counts)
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
    sc = scorer._score_one(replace(first, conditions=conditions, extra_rows=rows), enemy)
    if sc.status != "scored":
        return _refused(["child " + child + ": " + r for r in sc.reasons], deployer=build.skill, kind=d["kind"], child=child)
    if plan.kind == "trap":
        rate = out["rate"]
        dps, unit = sc.damage * rate, None
    else:
        rate = sc.rate
        unit = sc.damage * rate
        dps = unit * out["totems"]
    shown = {k: plan.__dict__[k] for k in ("level", "place_us", "cooldown_us", "stored_uses", "limit", "duration_us", "arming_us",
                                           "rearm_pct", "rearm_us", "manual", "throws", "life", "guard")}
    shown["applied"] = [list(a) for a in levels + plan.applied]
    shown["unapplied"] = [list(u) for u in plan.unapplied]
    return _finish(DeployedScore("scored", (), plan.kind, build.skill, child, shown, out, sc.damage, rate, dps, unit, sc.coverage,
                                 sc.applied, sc.unapplied, sc.digest))
