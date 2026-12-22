"""Route score of a build (#370, opt-in): its damage over a declared route, with the time it takes to move. See docs/specs/movement.md.

`ClientScorer.score_movement(build, enemy, scenario)`: the community dps of the build kills the target of a stop, the build travels to
the next one. Walking speed comes from the build's own stats, worn armour and the uptime of each condition (`combat.uptime`), the
travel from `combat.movement`. `score()` and every digest are unchanged."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..catalog import armour_bases
from ..catalog import movement as catalog
from ..combat import movement as model
from ..combat import skill_timing_mods as timing
from ..domain.identity import content_hash

NOT_MODELLED = ("slows, Hinder and Chill on the player: not read", "action speed: not read",
                "acceleration to and from standing still, and the turn time: not read",
                "movement speed of buffs, forms and mounts: declare the stats (Scenario.uptime.stats)",
                "the way into a sprint (a dodge roll) and Unwavering Stance's halved sprint bonus: not modelled",
                "cooldowns the travel skills share: one travel skill per route")


@dataclass(frozen=True)
class MovementScore:
    """community: the `Score` as before. dps: the damage per second over the route. speed: the walking speed (units and metres per
    second) and how it is made up. travel: how the leg is covered. route: the seconds of a stop. action: moving while using the skill.
    conditions: the uptimes used. consumed, skipped, moved, coverage: as in `DeliveryScore`."""

    community: object
    status: str = "scored"
    dps: float | None = None
    speed: dict = field(default_factory=dict)
    travel: dict = field(default_factory=dict)
    route: dict = field(default_factory=dict)
    action: dict = field(default_factory=dict)
    conditions: tuple = ()
    consumed: tuple = ()
    skipped: tuple = ()
    moved: tuple = ()
    coverage: Fraction = Fraction(0)
    ranked: bool = False
    not_modelled: tuple = ()
    reasons: tuple = ()
    rule: str = ""
    digest: str = ""

    def as_dict(self):
        def plain(x):
            if isinstance(x, bool) or x is None:
                return x
            if isinstance(x, Fraction):
                return str(x)
            if isinstance(x, float):
                return str(x) if x != x or x in (float("inf"), float("-inf")) else float(f"{x:.12g}")
            if isinstance(x, dict):
                return {str(k): plain(v) for k, v in x.items()}
            if isinstance(x, (tuple, list, set)):
                return [plain(i) for i in x]
            return x
        out = {k: plain(getattr(self, k)) for k in self.__dataclass_fields__ if k != "community"}
        return {"schema": "evaluation.movement_score/1", **out, "community_digest": self.community.digest}


def armour_permyriad(scorer, build):
    """[(slot, base id, value)] of the worn pieces with a movement penalty."""
    out = []
    for item in build.items:
        if scorer.armour and item.get("slot") in armour_bases.SLOT_CLASSES:
            row = armour_bases.find(scorer.armour, item.get("base_id"))
            value = scorer.movement["armour_permyriad"].get(row["id"], 0) if row else 0
            if value:
                out.append((item["slot"], row["id"], value))
    return out


def socketed_rows(scorer, build):
    """[(source, stat, value)] of the movement stats of socketed runes, idols and soul cores (a gear index with a socketables snapshot), with
    the item's "increased effect" of that type and the Bonded stats when a gate node is allocated. A fractional value is left out."""
    soc = getattr(scorer.gear, "socketables", None)
    out = []
    for item in build.items if soc is not None else ():
        cls = soc.bases.get(item.get("base_id"))
        own = [(st, v) for mod in item["mods"] if mod["mod_id"] in scorer.gear
               for (st, _), v in zip(scorer.gear[mod["mod_id"]]["stats"], mod.get("values") or ())]
        for n, core in enumerate(item.get("soul_cores", ()) if cls else ()):
            kind = soc.cores[core]["type"]
            percent = 100 + sum(v for st, v in own if st == soc.effect.get(kind))
            for row in soc.rows_for(core, cls):
                for st, v in (*row["stats"], *(row["bonded"] if soc.gate_nodes & set(build.nodes) else ())):
                    if st in catalog.VOCAB and v * percent % 100 == 0:
                        out.append((f"item:{item['slot']}:socket{n}:{core}", st, v * percent // 100))
    return out


def uptimes(scorer, build, enemy, scenario, base, probe, phrases):
    """({phrase: uptime or average count}, [report]) from the uptime model. "Killed Recently" is left out unless declared."""
    from ..combat import uptime as up
    if not phrases:
        return {}, []
    snap = scorer.uptime
    worn = tuple({**i, "soul_cores": tuple(c for c in i.get("soul_cores", ()) if c in snap["soul_cores"])} for i in build.items)
    stats, missing = scorer._uptime_stats(replace(build, items=worn), scenario, snap)
    if missing:
        raise ValueError("; ".join(missing))
    if scenario.derive_kills:
        scenario = scorer._derive_kills(build, scenario, base)
    facts = scorer._condition_facts(build, enemy, scenario, base, probe, stats)
    weapon = next((w for w in scorer.weapons if any(i.get("base_id") == w["base_id"] and i.get("slot") == "Weapon 1" for i in build.items)), None)
    rates = up.trigger_rates(float(base.rate), base.hit_pct, probe["crit_pct"], probe["melee"], scenario, enemy.hit.hit_rate,
                             weapon is not None and weapon["class_id"] == "Bow", up.enabled_triggers(stats, snap), facts=facts)
    counted = any((up.classify(p, snap["recently_seconds"]) or ("",))[0] == "count" for p in phrases)
    charges = {t: up.charge_state(t, stats, snap, rates, scenario) for t in up.TYPES} if counted else {}
    declared = {k.lower(): v for k, v in scenario.declared.items()}
    weights, report = {}, []
    for phrase in sorted(phrases):
        info = up.classify(phrase, snap["recently_seconds"])
        if phrase.lower() in declared:
            weights[phrase] = float(declared[phrase.lower()][0])
            report.append({"condition": phrase, "uptime": weights[phrase], "basis": "declared"})
        elif phrase == model.KILLED and not scenario.kill_rate:
            report.append({"condition": phrase, "basis": "route", "note": "the first seconds of each leg, which starts with a kill"})
        elif info is None:
            weights[phrase] = 0.0
            report.append({"condition": phrase, "uptime": 0.0, "basis": "no source", "note": "declare its uptime (Scenario.uptime.declared)"})
        else:
            c = up.evaluate_condition(phrase, info, charges, rates, scenario, enemy.hit.hit_rate, enemy.window_s, snap["recently_seconds"], facts)
            weights[phrase] = c.uptime if c.uptime is not None else charges[info[1]].average if info[0] == "count" else c.detail["count"]
            report.append(c.as_dict())
    return weights, report


def _travel_damage(scorer, build, enemy, sc):
    """(damage the charge deals on arrival, report). A use of the charge skill by this build, without supports."""
    if not sc.charge_hits and sc.charge_delivery is None:
        return Fraction(0), {"charge_hits": 0}
    other = replace(build, skill=sc.skill[0], skill_level=sc.skill[1], supports=(), part=1)
    if sc.charge_delivery is not None:
        got = scorer.score_delivery(other, enemy, sc.charge_delivery)
        if got.status != "scored":
            raise ValueError("the charge skill is not scored: " + "; ".join(got.reasons))
        hits, one = got.hits["primary"], got.community
    else:
        hits, one = sc.charge_hits, scorer._score(other, enemy)
        if one.status != "scored":
            raise ValueError("the charge skill is not scored: " + "; ".join(one.reasons))
    return one.damage * hits, {"charge_hits": hits, "damage_per_hit": one.damage, "charge_digest": one.digest}


class _Run:
    """The inputs of one scored route that do not depend on the build's speed stats, and the route computed from a set of rows."""

    def __init__(self, scorer, build, sc, community, probe, life, worn, weights, by_leg, damage, landed):
        self.snap, self.build, self.sc, self.community, self.probe, self.life = scorer.movement, build, sc, community, probe, life
        self.penalty, self.weights, self.by_leg = sum(v for _, _, v in worn), weights, by_leg
        self.damage, self.landed = damage, landed
        self.recently = float(scorer.uptime["recently_seconds"])
        self.window = self.recently if by_leg else 0.0
        self.tags = scorer.replay.skill_tags(build.skill)
        self.travel_tags = scorer.replay.skill_tags(sc.skill[0]) if sc.skill else frozenset()

    def total(self, got, kill, sprint=False):
        weights = {**self.weights, model.KILLED: kill} if self.by_leg else self.weights
        return model.total_percent(got, weights, self.probe["totals"], self.penalty, self.snap["sprint_pct"] if sprint else None)

    def pace(self, got, base, sprint=False):
        fast, slow = (float(base * (1 + self.total(got, k, sprint)[0] / 100)) for k in (1, 0))
        return model.Pace(fast, slow, self.window)

    def action(self, got):
        """Moving while using the skill: the average speed multiplier over a use."""
        build, snap = self.build, self.snap
        own, moves = catalog.stats_at(snap, build.skill, build.skill_level, build.part)
        if not moves:
            return {"usable_while_moving": False, "average_multiplier": 0.0}
        period = 1 / float(self.community.rate)
        bound = self.probe.get("bound")
        action_s = min(period, bound.duration_us / 1e6) if bound is not None else period
        declared = [(e, 1) for e in self.sc.uptime.supports if e not in {e for e, _ in build.supports}]
        support = [v for effect, level in (*build.supports, *declared) for s, v in catalog.stats_at(snap, effect, level)[0].items()
                   if s in catalog.SUPPORT_PENALTY]
        target, pct = model.action_multiplier(own.get(catalog.ACTION, 0), got, support, self.tags)
        return {"usable_while_moving": True, "skill_percent": own.get(catalog.ACTION, 0), "penalty_change_percent": pct,
                "target_multiplier": target, "use_s": action_s, "period_s": period,
                "average_multiplier": model.average_multiplier(target, own.get(catalog.RAMP), own.get(catalog.LOCK), action_s, period)}

    def leg(self, rows, got, fight_s):
        """(seconds, report) of the leg."""
        sc, snap = self.sc, self.snap
        base = snap["base_speed"]
        if sc.mode in ("run", "sprint"):
            return self.pace(got, base, sc.mode == "sprint").time(0.0, sc.leg_units), {}
        if sc.mode == "roll":
            units = snap["effects"][catalog.DODGE_ROLL]["parts"]["1"]["constants"][catalog.ROLL]
            leg, more = model.roll_time(sc.leg_units, got, units, sc.roll_ms, self.total(got, 1)[0], fight_s >= self.recently,
                                        self.total(got, 0)[0] if self.by_leg else None)
            return leg, {**more, "base_units": units, "roll_ms": sc.roll_ms}
        effect, level = sc.skill
        entry, stats = snap["effects"].get(effect), catalog.stats_at(snap, effect, level)[0]
        key = next((s for s in ((catalog.BLINK,) if sc.mode == "blink" else catalog.CHARGE) if stats.get(s)), None)
        if entry is None or key is None or str(level) not in entry["uses"]:
            raise ValueError(f"{effect} at level {level} is no {sc.mode} skill of the snapshot")
        if sc.mode == "charge":
            least = stats.get(catalog.CHANNEL, 0) / 1000
            return max(least, self.pace(got, stats[key]).time(0.0, sc.leg_units)), {"base_units_per_s": stats[key], "minimum_channel_s": least}
        cooldown, stored = entry["uses"][str(level)]
        mods = timing.read(rows, self.travel_tags, "Attack" in self.travel_tags, self.probe.get("flags", ()))
        cd = cooldown / 1000 / (timing.recovery_pct(mods) / 100)
        stored, cast = max(1, stored) + mods["uses_added"], entry["cast_ms"] / 1000
        leg, uses = model.blink_time(sc.leg_units, self.pace(got, base), stats[key], cast, cd, stored, fight_s / cd if cd else stored,
                                     entry["cooldown_while_active"])
        return leg, {"blink_units": stats[key], "cast_s": cast, "cooldown_s": cd, "stored_uses": stored, "uses_per_leg": uses}

    def __call__(self, rows):
        got = model.collect(rows)
        pct, parts = self.total(got, 0)
        base = self.snap["base_speed"]
        walk = float(base * (1 + pct / 100))
        action = self.action(got)
        fight_s = model.route(self.life, self.community.dps, 0.0, 0, 0.0, 1.0, self.damage)["fight_s"]
        leg, travel = self.leg(rows, got, fight_s)
        if leg == float("inf"):
            raise ValueError("the build cannot move")
        during = walk * action["average_multiplier"]
        numbers = model.route(self.life, self.community.dps, leg, self.sc.fight_units, during, walk, self.damage)
        speed = {"units_per_s": walk, "metres_per_s": walk / self.snap["units_per_metre"], "total_percent": pct, "base_units_per_s": base, **parts}
        if self.by_leg:
            speed["after_a_kill_units_per_s"] = self.pace(got, base).fast
        travel = {"mode": self.sc.mode, "leg_units": self.sc.leg_units, "average_units_per_s": self.sc.leg_units / leg if leg else None,
                  **travel, **self.landed}
        return {**numbers, "life": self.life}, speed, travel, {**action, "units_per_s": during}


def score_movement(scorer, build, enemy, sc) -> MovementScore:
    if scorer.movement is None or scorer.uptime is None or scorer.conditions is None:
        raise ValueError("score_movement needs the movement, uptime and conditions snapshots (hashes 'movement', 'uptime', 'conditions')")
    if not isinstance(sc, model.Scenario):
        raise TypeError("expected a combat.movement.Scenario")
    rule = scorer.rule + "+movement"
    probe = {}
    community = scorer._score(build, enemy, probe)

    def refuse(*why):
        return MovementScore(community, "refused", reasons=tuple(why), rule=rule)

    if community.status != "scored":
        return refuse("community score refused", *community.reasons)
    if build.hands:  # the hands share the defences; the use time is the first hand's
        first = {}
        scorer._score_one(build, enemy, first, hand=build.hands[0])
        probe = {**first, **probe}
    life = sc.life
    if life is None:
        if not scorer.monsters or build.enemy_level not in scorer.monsters:
            return refuse("movement: no life declared and no monster of Build.enemy_level")
        life = int(scorer.monsters[build.enemy_level].life)
    rows = list(scorer.raw_stats(build)) + socketed_rows(scorer, build) + [(f"declared:{label}", st, v) for st, v, label in sc.uptime.stats]
    if sc.mode == "sprint" and any(st == "cannot_sprint" and v for _, st, v in rows):
        return refuse("movement: the build cannot sprint")
    worn = armour_permyriad(scorer, build)
    phrases = model.conditions(model.collect(rows))
    try:
        weights, report = uptimes(scorer, build, enemy, sc.uptime, community, probe, phrases)
        by_leg = model.KILLED in phrases and model.KILLED not in weights
        damage, landed = _travel_damage(scorer, build, enemy, sc) if sc.mode == "charge" else (Fraction(0), {})
        run = _Run(scorer, build, sc, community, probe, life, worn, weights, by_leg, damage, landed)
        numbers, speed, travel, action = run(rows)
    except ValueError as exc:
        return refuse("movement: " + str(exc))

    # a stat counts as read when the route without it has another score
    consumed, skipped = [], []
    for stat in dict.fromkeys(st for _, st, v in rows if v and (st in catalog.VOCAB or timing.VOCAB.get(st) in timing.SCORED_KINDS)):
        try:
            changed = run([r for r in rows if r[1] != stat])[0]["route_dps"] != numbers["route_dps"]
        except ValueError:  # without it the build cannot move
            changed = True
        found = [r for r in rows if r[1] == stat and r[2]]
        if changed:
            consumed += found
        elif stat in catalog.VOCAB:
            skipped += [(*r, "changes nothing in this scenario") for r in found]
    cov, moved = scorer._count_consumed(community, consumed, {**timing.ROW_NAMES, **model.ROW_NAMES})
    out = MovementScore(community, "scored", numbers["route_dps"], {**speed, "armour": worn}, travel, numbers, action, tuple(report),
                        tuple(consumed), tuple(skipped), moved, cov, cov >= scorer.threshold, NOT_MODELLED, (), rule)
    return replace(out, digest=content_hash(out.as_dict()))
