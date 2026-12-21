"""Score a totem, ballista or trap skill (#333, opt-in). Rule `deployables/1`.

`build.skill` is the deployer's client effect id (for example `SiegeBallistaPlayer`). The skill it deploys (its child) is scored
through the ordinary hit and timed models at the same level, with the weapon of the deployer, the damage and speed rows of the
build and of the deployable supports, and the deployer's own placement or throw timing, limits and duration around it
(`combat.deployables`). See docs/specs/deployables.md.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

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
    child = next((c["effect"] for c in d["children"] if not c["support"] and "Hit" in c["types"]), None)
    if child is None:
        return _refused([f"{build.skill} deploys no skill with a direct hit (its effect is not damage)"], deployer=build.skill,
                        kind=d["kind"])
    timed = scorer.replay._timed
    row = timed.timing_row(build.skill, build.skill_level)
    if row is None:
        return _refused([f"{build.skill}: no level {build.skill_level}"], deployer=build.skill, kind=d["kind"], child=child)
    own = {s[0] for s in build.supports if s[0] in snap["supports"]}
    kept = tuple(s for s in build.supports if s[0] not in own)
    weapon = next((i["base_id"] for i in build.items if i["slot"] == "Weapon 1"), None)
    implicit = scorer.replay.weapon_implicit_stats(weapon) if weapon else []
    # the trap tool's rearm and limit implicits are read by the plan; the hit does not need them
    neutral = frozenset(st for st, _ in implicit if st in deployables.TRAP_IMPLICIT)
    first = replace(build, skill=child, supports=kept, speed_pct=100, extra_rows=(), neutral_weapon_stats=neutral)
    try:
        treq, _ = scorer.replay.resolve(scorer._request(first, enemy, dict(build.counts)))
        stats = scorer.raw_stats(build) + [(f"weapon:{weapon}", st, v) for st, v in implicit if st in neutral]
        plan = deployables.plan(snap, build.skill, build.skill_level, row, treq.weapon_us, stats,
                                tuple(s for s in build.supports if s[0] in own), build.speed_pct)
    except ValueError as exc:
        return _refused(["plan: " + str(exc)], deployer=build.skill, kind=d["kind"], child=child)
    sc = scorer._score_one(replace(first, speed_pct=plan.child_speed_pct if d["kind"] != "trap" else 100,
                                   extra_rows=tuple(plan.rows) + tuple(build.extra_rows)), enemy)
    if sc.status != "scored":
        return _refused(["child " + child + ": " + r for r in sc.reasons], deployer=build.skill, kind=d["kind"], child=child)
    try:
        out = deployables.deployed(plan, scenario)
    except ValueError as exc:
        return _refused(["scenario: " + str(exc)], deployer=build.skill, kind=d["kind"], child=child)
    if plan.kind == "trap":
        rate = out["rate"]
        dps, unit = sc.damage * rate, None
    else:
        rate = sc.rate
        unit = sc.damage * rate
        dps = unit * out["totems"]
    shown = {k: plan.__dict__[k] for k in ("place_us", "cooldown_us", "stored_uses", "limit", "duration_us", "arming_us", "rearm_pct",
                                           "rearm_us", "repeats", "manual", "throws", "child_speed_pct")}
    shown["applied"] = [list(a) for a in plan.applied]
    shown["unapplied"] = [list(u) for u in plan.unapplied]
    return _finish(DeployedScore("scored", (), plan.kind, build.skill, child, shown, out, sc.damage, rate, dps, unit, sc.coverage,
                                 sc.applied, sc.unapplied, sc.digest))
