"""Score a totem, ballista or trap skill (#333, opt-in). Rule `deployables/5`.

`build.skill` is the deployer's client effect id (for example `SiegeBallistaPlayer`). The skill it deploys (its child) is scored
through the ordinary hit and timed models at the same level (with the gem levels the build adds to totem or trap skills), with the
weapon of the deployer, the damage, crit and speed rows of the build and of the deployable supports, and the deployer's own placement
or throw timing, limits and duration around it (`combat.deployables`). See docs/specs/deployables.md.

A totem that uses a socketed skill (Spell Totem, Mortar Cannon, Ancestral Warrior Totem) takes it as `socketed`, a
`combat.deployables.Socketed`. `build.supports` are the supports in the same gem: each one applies to the totem, to the socketed skill or to
both, as the client's skill types say. Izaro's Prototype takes the trap skill whose traps it sets off the same way (`_score_detonator`). When a placement costs any mix of charges, the mix with the most dps is taken, and
totems are placed only as often as the character has the charges (`_supply`).
"""
from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass, replace
from fractions import Fraction
from types import SimpleNamespace

from ..catalog import deployables as catalog
from ..combat import deployables
from ..domain.identity import content_hash
from . import blast_score, combo_score, refusals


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
    not_covered: dict | None = None  # standard mode: `Score.not_covered` of the deployed skill; left out of as_dict when None

    def as_dict(self):
        def plain(x):
            if isinstance(x, Fraction):
                return str(x)
            if isinstance(x, dict):
                return {k: plain(v) for k, v in x.items()}
            if isinstance(x, (tuple, list)):
                return [plain(i) for i in x]
            return x
        return {k: plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "not_covered" or self.not_covered is not None}


def _finish(score):
    return replace(score, digest=content_hash(replace(score, digest="").as_dict()))


def _refused(reasons, **kw):
    return _finish(DeployedScore("refused", tuple(reasons), **kw))


def score_deployed(scorer, build, enemy, scenario=None, socketed=None):
    """socketed: the `combat.deployables.Socketed` skill of a totem that uses one."""
    snap = getattr(scorer, "deployables", None)
    if snap is None or build.skill not in snap["deployers"]:
        return _score(scorer, build, enemy, scenario, socketed)
    if deployables.DETONATOR in snap["deployers"][build.skill]["implicit"]:
        return _score_detonator(scorer, build, enemy, scenario or deployables.Scenario(), socketed)
    if socketed is not None and socketed.supports:
        return _refused(["the supports of a socketed skill are the ones in the totem's gem: list them in build.supports"], deployer=build.skill)
    scenario = scenario or deployables.Scenario()
    mixes = deployables.charge_mixes(snap, build.skill, scorer.raw_stats(build))
    if mixes == [()]:
        return _score(scorer, build, enemy, scenario, socketed)
    basis, rates = _supply(scorer, build, enemy, scenario)
    scores = []
    for mix in mixes:
        have = rates(mix)
        s = _score(scorer, build, enemy, replace(scenario, charges_per_s=have), socketed, mix)
        if s.status == "scored":
            why = () if s.dps else ("no totem: the character has no charges for it (Scenario.charges_per_s)",)
            s = _finish(replace(s, reasons=why, deployed={**s.deployed, "charge_supply": {"basis": basis, "per_s": have}}))
        scores.append(s)
    return max(scores, key=lambda s: -1 if s.dps is None else s.dps)


def _supply(scorer, build, enemy, scenario):
    """(where the charges come from, {charge: per second} of a mix as a function). The scenario's, else the charge model's: the charges
    the build gains over time, spent a placement at a time. Charges from hits, kills or hits taken depend on what else the character does: declare them."""
    from ..combat import uptime
    if scenario.charges_per_s is not None:
        return "declared", lambda mix: {c: scenario.charges_per_s.get(c, 0) for c, _ in mix}
    snap = scorer.uptime
    if snap is None:
        return "none: not declared, and the scorer has no charge sources snapshot", lambda mix: {c: 0 for c, _ in mix}
    try:
        given = uptime.Scenario(enemy_hits=False, stats=tuple((st, v, src) for src, st, v in build.extra_stats))
        stats, missing = scorer._uptime_stats(build, given, snap)
    except ValueError as exc:
        missing = [str(exc)]
    if missing:
        return "none: the charge model refuses: " + missing[0], lambda mix: {c: 0 for c, _ in mix}
    rates = uptime.trigger_rates(0.0, 0, 0, False, given, enemy.hit.hit_rate, False, uptime.enabled_triggers(stats, snap))

    def per_s(charge, n):
        state = uptime.charge_state(charge, stats, snap, rates, given)
        gains = [stream.events for stream, *_ in state.streams if stream.kind == "periodic"]
        got = deployables.batches_per_s(n, sum(gains), state.more_pct, state.duration_s, state.maximum, len(gains) == 1)
        return Fraction(got).limit_denominator(10 ** 6)
    return "charge model (charges gained over time)", lambda mix: {c: per_s(c, n) for c, n in mix}


def _score_detonator(scorer, build, enemy, scenario, trap):
    """The traps of the character while Izaro's Prototype stands. It deals no damage: the dps is the traps', set off by its pulses while a
    totem stands and by enemies while none does. When the pulses give less, the totem is not placed (report `deployed["placed"]`)."""
    snap, kind = scorer.deployables, "totem"
    d = snap["deployers"][build.skill]
    if trap is None or snap["deployers"].get(trap.skill, {}).get("kind") != "trap":
        return _refused([f"{build.skill} sets off the character's traps: name the trap skill (socketed)"], deployer=build.skill, kind=kind)
    wrong = deployables.refused_supports(snap, build.skill, [s for s in build.supports if s[0] in snap["supports"]])
    unknown = [s[0] for s in build.supports if s[0] not in snap["supports"]]
    if wrong or unknown:
        return _refused(["support: " + w for w in wrong] + [f"support: {u} is not read for {build.skill}" for u in unknown],
                        deployer=build.skill, kind=kind)
    raw = scorer.raw_stats(build)
    bonus, levels = (0, ()) if build.level_final else deployables.level_bonus(snap, build.skill, raw)
    level = build.skill_level + bonus
    row = scorer.replay._timed.timing_row(build.skill, level)
    if row is None:
        return _refused([f"{build.skill}: no level {level}"], deployer=build.skill, kind=kind)
    try:
        plan = deployables.plan(snap, build.skill, level, row, 0, raw, tuple(build.supports), build.speed_pct, counts=scenario.counts)
        every, less = deployables.pulses(snap, build.skill, level, raw + deployables.support_stats(snap, build.supports), build.recovery_pct)
        hit = tuple((t, v * (1 + enemy.hit.crit_chance / 100 * enemy.hit.crit_bonus / 100)) for t, v in enemy.hit.damage)
        out = deployables.deployed(plan, scenario, hit if scenario.hits_per_second else (), scorer.rules.monster_max_resist)
    except ValueError as exc:
        return _refused(["plan: " + str(exc)], deployer=build.skill, kind=kind, child=trap.skill)
    thrown = replace(build, skill=trap.skill, skill_level=trap.level, part=trap.part, supports=trap.supports, speed_pct=100, level_final=False)
    alone = _score(scorer, thrown, enemy, replace(scenario, totems=None), None)
    pulse = _row(deployables.PULSE_DAMAGE, less)
    held = _score(scorer, replace(thrown, extra_rows=tuple(build.extra_rows) + (pulse,)), enemy, replace(scenario, totems=None), None)
    for s in (alone, held):
        if s.status != "scored":
            return _refused(["trap: " + r for r in s.reasons], deployer=build.skill, kind=kind, child=trap.skill)
    totems = out["totems"]
    rate = deployables.pulsed(SimpleNamespace(**{k: held.plan[k] for k in ("rearm_us", "arming_us", "limit")}), every, max(totems, 1))
    up = min(totems, Fraction(1))
    with_it = up * held.damage * rate + (1 - up) * alone.dps
    placed = with_it > alone.dps
    shown = _shown(plan, levels)
    shown["trap"] = held.plan
    out = {**out, "pulse_every_s": every, "triggers_per_s": rate, "placed": placed, "dps_without": alone.dps, "dps_with": with_it}
    return _finish(DeployedScore("scored", () if placed else ("placing it costs more dps than it gives",), kind, build.skill, trap.skill, shown,
                                 out, held.damage if placed else alone.damage, rate if placed else alone.rate, max(with_it, alone.dps), None,
                                 held.coverage, held.applied, held.unapplied, held.child_digest))


def _row(stat, value):
    return deployables._row("deployed:detonator", stat, "MORE", value)


def _shown(plan, levels):
    out = {k: plan.__dict__[k] for k in ("level", "place_us", "cooldown_us", "stored_uses", "limit", "duration_us", "arming_us", "rearm_pct",
                                         "rearm_us", "manual", "throws", "life", "guard", "idle_pct", "child_recovery_pct")}
    return {**out, "charges": dict(plan.charges), "applied": [list(a) for a in levels + plan.applied],
            "unapplied": [list(u) for u in plan.unapplied]}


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
        needs = scorer.replay.required_classes(socketed.skill)
        wrong = deployables.refused_socketed(snap, build.skill, socketed.skill, types, needs and needs[1])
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
    # a resolved level (`score_gems`, #373) already holds the totem and trap level stats
    bonus, levels = (0, ()) if build.level_final else deployables.level_bonus(snap, build.skill, raw)
    level = build.skill_level + bonus
    row = scorer.replay._timed.timing_row(build.skill, level)
    if row is None:
        return _refused([f"{build.skill}: no level {level}"], deployer=build.skill, kind=d["kind"], child=child)
    weapon = next((i["base_id"] for i in build.items if i["slot"] == "Weapon 1"), None)
    needs = scorer.replay.required_classes(build.skill)
    if needs and scorer.replay.weapon_class(weapon) not in needs[1]:
        return _refused([f"{build.skill} needs another weapon ({needs[0]})"], deployer=build.skill, kind=d["kind"], child=child)
    implicit = scorer.replay.weapon_implicit_stats(weapon) if weapon else []
    # the trap tool's rearm and limit implicits are read by the plan; the hit does not need them
    neutral = frozenset(st for st, _ in implicit if st in deployables.TRAP_IMPLICIT)
    first = replace(build, skill=child, skill_level=level, supports=kept, speed_pct=100, extra_rows=(), neutral_weapon_stats=neutral)
    if socketed is not None:
        first = replace(first, skill_level=socketed.level, part=socketed.part, level_final=False)  # the gem's own level, declared
    hit = tuple(enemy.hit.damage) if scenario.hits_per_second else ()
    if hit:  # an enemy hit is worth its crits on average
        hit = tuple((t, v * (1 + enemy.hit.crit_chance / 100 * enemy.hit.crit_bonus / 100)) for t, v in hit)
    maximum = scorer.rules.monster_max_resist if scenario.hits_per_second else 75
    def used():  # in the totem the skill has the types the totem adds; a grenade is an attack with the crossbow, which only the cannon opens
        return nullcontext() if socketed is None else scorer.replay.deploying(child, types, "Grenade" in types)
    try:
        with used():
            treq, _ = scorer.replay.resolve(scorer._request(first, enemy, dict(build.counts)))
        stats = raw + [(f"weapon:{weapon}", st, v) for st, v in implicit if st in neutral]
        plan = deployables.plan(snap, build.skill, level, row, treq.weapon_us, stats, own, build.speed_pct, build.recovery_pct, weapon=weapon,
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
    first = replace(first, conditions=conditions, extra_rows=rows, recovery_pct=plan.child_recovery_pct)
    with used():
        first, blast = blast_score.in_totem(scorer, first) if plan.kind != "trap" else (first, None)
        sc = scorer._score_one(first, enemy)
    if sc.status != "scored":
        return _refused(["child " + child + ": " + r for r in sc.reasons], deployer=build.skill, kind=d["kind"], child=child)
    if plan.kind == "trap":
        rate = out["rate"]
        dps, unit = sc.damage * rate, None
    else:
        rate = sc.rate * 100 / (100 + plan.idle_pct)
        unit = sc.damage * rate
        if blast is not None:  # the blasts the uses leave behind (#333, open skills)
            with used():
                shown_blast, more, after = blast_score.deployed(scorer, first, enemy, blast, rate, out["totems"])
            out, unit = {**out, "blast": shown_blast}, unit + more
            if after is not None:
                sc = scorer._finish(replace(sc, damage=unit / rate, **combo_score.merged(scorer, [sc, after]), digest=""))
        dps = unit * out["totems"]
    gap = refusals.with_open(sc.not_covered, (out.get("blast") or {}).get("open")) if getattr(scorer, "mode", "") else sc.not_covered
    shown = _shown(plan, levels)
    return _finish(DeployedScore("scored", (), plan.kind, build.skill, child, shown, out, sc.damage, rate, dps, unit, sc.coverage,
                                 sc.applied, sc.unapplied, sc.digest, not_covered=gap))
