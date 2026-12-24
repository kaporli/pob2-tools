"""Route score of a build (#370, opt-in): its damage over a declared route, with the time it takes to move. See docs/specs/movement.md.

`ClientScorer.score_movement(build, enemy, scenario)`: the community dps of the build kills the target of a stop, the build travels to
the next one. Walking speed comes from the build's own stats, worn armour and the uptime of each condition (`combat.uptime`), the
travel from `combat.movement`. `score()` and every digest are unchanged."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction

from ..catalog import armour_bases
from ..catalog import movement as catalog
from ..combat import action_speed, action_timing, client_build
from ..combat import movement as model
from ..combat import skill_timing_mods as timing
from ..domain.identity import content_hash

NOT_MODELLED = ("slows on the player: only those the scenario declares", "acceleration to and from standing still, and the turn time: not read",
                "the form a mount or a shapeshift other than the werewolf gives: not read", "Agility, which grants the sprint bonus on foot: not read",
                "the end of a charge (slowing down, its end animation): not counted")


@dataclass(frozen=True)
class MovementScore:
    """community: the `Score` as before. dps: the damage per second over the route. speed: the walking speed (units and metres per
    second) and how it is made up. travel: how the leg is covered. route: the seconds of a stop. action: moving while using the skill.
    conditions: the uptimes used. consumed, skipped, moved, coverage: as in `DeliveryScore`. slows: the action speed and what it does to the damage."""

    community: object
    status: str = "scored"
    dps: float | None = None
    speed: dict = field(default_factory=dict)
    travel: dict = field(default_factory=dict)
    route: dict = field(default_factory=dict)
    action: dict = field(default_factory=dict)
    slows: dict = field(default_factory=dict)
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


def charge_counts(build, community, scenario, phrases):
    """({phrase: count}, [report]) of the "per X Charge" phrases: the state of the damage score, so `Build.counts`. The charges a skill
    consumes (`Build.charges`) are gone once it is used: none are left while moving."""
    from ..combat import uptime as up
    consumed = community.charges["charge_type"].lower() if build.charges is not None else None
    counts, report = {}, []
    for phrase in sorted(phrases):
        info = up.classify(phrase, 0)
        if info is None or info[0] != "count":
            continue
        kind = info[1]
        n = build.charges.charges if kind == consumed else build.counts.get(phrase, 0)
        if any(k.lower() == phrase.lower() for k in scenario.declared):
            raise ValueError(f"{phrase!r}: a counted wording has no uptime; give the count in Build.counts")
        if scenario.charges.get(kind, n) != n:
            raise ValueError(f"the scenario declares {scenario.charges[kind]} {kind} charges, the damage score counts {n}")
        counts[phrase] = 0 if kind == consumed else n
        report.append({"condition": phrase, "count": counts[phrase], "basis": "consumed by the skill" if kind == consumed else "Build.counts"})
    return counts, report


def uptimes(scorer, build, enemy, scenario, base, probe, phrases):
    """({phrase: uptime or charge count}, [report]) from the uptime model. "Killed Recently" is left out unless declared."""
    from ..combat import uptime as up
    weights, report = charge_counts(build, base, scenario, phrases)
    phrases = set(phrases) - set(weights)
    if not phrases:
        return weights, report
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
    declared = {k.lower(): v for k, v in scenario.declared.items()}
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
            c = up.evaluate_condition(phrase, info, {}, rates, scenario, enemy.hit.hit_rate, enemy.window_s, snap["recently_seconds"], facts)
            weights[phrase] = c.uptime
            report.append(c.as_dict())
    return weights, report


def usable_weapons(scorer, build, effect):
    """[(slot, item class)] of the worn weapons and shield the skill can be used with, the main hand first (all of them when it asks for
    none). Raises ValueError when it asks for one and none is worn."""
    allowed = scorer.replay.weapon_classes(effect)
    weapons, worn = {w["base_id"]: w["class_id"] for w in scorer.weapons}, []
    for item in sorted((i for i in build.items if i.get("slot") in ("Weapon 1", "Weapon 2")), key=lambda i: i["slot"]):
        base = item.get("base_id")
        row = armour_bases.find(scorer.armour, base) if scorer.armour and base not in weapons else None
        worn.append((item["slot"], weapons.get(base) or (row["item_class"] if row else "item of an unknown class")))
    fits = [w for w in worn if not allowed or w[1] in allowed]
    if allowed and not fits:
        held = " and a ".join(sorted(c for _, c in worn)) or "bare hand"
        raise ValueError(f"{effect} cannot be used with a {held}: it needs one of {', '.join(sorted(allowed))}")
    return fits


def attack_use(scorer, build, enemy, sc):
    """(base seconds, attack speed, report) of one use of a charge or leap skill. The client's base time (the skill's override, its
    AttackTime or the worn weapon's, plus what the level and the stance add, by the rule of the hit model) and the attack speed: the
    modifiers of the build, times the skill's own.
    With two weapons the time is the mean of the hands: the client takes it for a use with both, and uses that alternate average to it."""
    effect, level = sc.skill
    entry = scorer.movement["effects"].get(effect, {})
    attack = entry.get("attack")
    if attack is None or str(level) not in attack["levels"] or ("leap" in entry) != (sc.mode == "leap"):
        raise ValueError(f"{effect} at level {level} is no {sc.mode} skill of the snapshot")
    own, more = attack["levels"][str(level)]
    base, source = (attack["override_ms"], "skill override") if attack["override_ms"] else (own, "skill AttackTime")
    worn = {i["slot"]: i.get("base_id") for i in build.items if i.get("slot") in ("Weapon 1", "Weapon 2")}
    held = {slot: w for slot, base_id in worn.items() for w in scorer.weapons if w["base_id"] == base_id}
    weapons = {slot: held[slot] for slot, _ in usable_weapons(scorer, build, effect) if slot in held}
    if not base and not weapons:
        raise ValueError(f"a use of {effect} lasts the attack time of the weapon, and no weapon is worn")
    speed, basis, local = 100, "cannot be modified", ()
    if not attack["fixed_speed"]:
        speed = 100 + more
        other = replace(build, skill=effect, skill_level=level, supports=(), part=1, charges=None, hands=(), level_final=False)
        try:
            read = [scorer.replay.attack_speed(scorer._request(other, enemy, dict(build.counts), hand if len(held) > 1 else None))
                    for hand in weapons or (None,)]
            slowest = min(percent for _, percent in read)
            speed = Fraction(speed, 100) * len(read) / sum(1 / Fraction(percent) for _, percent in read) if slowest > 0 else 0
            basis, local = "modifiers", [us for us, _ in read if us]
        except ValueError as exc:  # its own attack speed only, and the report says so
            basis = f"not read: {exc}"
    if not base:
        times = local or [w["speed_us"] for w in weapons.values()]
        base, source = sum(times) / len(times) / 1000, "weapon" if local else "weapon base"
    if speed <= 0:
        raise ValueError(f"{effect}: no attack speed")
    base = float(scorer.replay.attack_base_us(effect, level, Fraction(base) * 1000, 0, 1000 * attack["added_ms"]) / 1000)
    return base / 1000, float(speed / 100), {"base_time_ms": base, "base_time_source": source, "attack_speed_percent": speed,
                                             "attack_speed_basis": basis}


def leap_of(scorer, build, sc, base_s, speed):
    """(reach in units, seconds of a leap over a distance as a function) at action speed 1."""
    leap = scorer.movement["effects"][sc.skill[0]]["leap"]
    if leap["flat"] is not None:
        reach = leap["flat"]
    else:
        ranges = scorer.movement["weapon_range"]
        kind = next((c for _, c in usable_weapons(scorer, build, sc.skill[0]) if c in ranges), None)
        if kind is None:
            raise ValueError("no weapon whose reach is known")
        reach = ranges[kind] + leap["reach"]
    reach += int(leap["step"] / max(1.0, speed) + 0.5)
    return reach, lambda distance: max(leap["least_ms"] / 1000, (base_s + leap["added_ms"] / 1000 * int(distance) / reach) / speed)


def _travel_damage(scorer, build, enemy, sc, use_s):
    """(damage the charge or leap deals on the target, seconds after the arrival, report). A use of the skill by this build, without
    supports. The last use of a leg lands one: each hit after the first takes another one."""
    if not sc.charge_hits and sc.charge_delivery is None:
        return Fraction(0), 0.0, {"charge_hits": 0}
    other = replace(build, skill=sc.skill[0], skill_level=sc.skill[1], supports=(), part=1, charges=None, level_final=False)
    if sc.charge_delivery is not None:
        got = scorer.score_delivery(other, enemy, sc.charge_delivery)
        if got.status != "scored":
            raise ValueError(f"{sc.skill[0]} is not scored: " + "; ".join(got.reasons))
        hits, one, after = got.hits["primary"], got.community, 0.0  # the hits of one use
    else:
        hits, one = sc.charge_hits, scorer._score(other, enemy)
        if one.status != "scored":
            raise ValueError(f"{sc.skill[0]} is not scored: " + "; ".join(one.reasons))
        after = (hits - 1) * use_s
    return one.damage * hits, after, {"charge_hits": hits, "damage_per_hit": one.damage, "charge_digest": one.digest, "further_hits_s": after,
                                     **({"charge_not_covered": one.not_covered} if one.not_covered else {})}


class _Run:
    """The inputs of one scored route that do not depend on the build's speed stats, and the route computed from a set of rows."""

    def __init__(self, scorer, build, enemy, sc, community, probe, hands, life, worn, weights, by_leg, damage=Fraction(0), before=0.0,
                 after=0.0, landed=(), leap=None):
        self.snap, self.build, self.sc, self.community, self.probe, self.life = scorer.movement, build, sc, community, probe, life
        self.penalty, self.weights, self.by_leg = sum(v for _, _, v in worn), weights, by_leg
        self.hands = hands  # (seconds of the action, seconds until the next use) of each hand, unslowed
        self.places = getattr(probe.get("bound"), "wait_us", 0) > 0
        self.damage, self.before, self.after, self.landed = damage, before, after, dict(landed)
        self.leap, self.hit_rate, self.extras = leap, float(enemy.hit.hit_rate), tuple(self._extras())
        self.recently = float(scorer.uptime["recently_seconds"])
        self.window = self.recently if by_leg else 0.0
        self.tags = scorer.replay.skill_tags(build.skill)
        self.travel_tags = scorer.replay.skill_tags(sc.skill[0]) if sc.skill else frozenset()
        self.own_rows = ()  # the travel skill's own timing stats, with the action stats snapshot
        if scorer.actions is not None and sc.skill:
            self.own_rows = tuple(scorer._action_rows(replace(build, skill=sc.skill[0], skill_level=sc.skill[1], supports=(), part=1), ()))

    def _extras(self):
        """(increase, uptime) of the buff skills and the form."""
        for effect, level, on in self.sc.buffs:
            value = catalog.stats_at(self.snap, effect, level)[0].get(catalog.BUFF, 0)
            if not value:
                raise ValueError(f"{effect} at level {level} grants no movement speed")
            yield value, on

    def slows(self, got, sprint=False):
        """({percent: share} of the action speed, the same of the movement speed) under the declared slows."""
        pot = action_speed.potency(model.scoped(got), self.weights, sprint)
        return (action_speed.states(self.sc.slows, "action", pot, model.final_percent, bool(got.get("action_floor"))),
                action_speed.states(self.sc.slows, "movement", pot, model.final_percent))

    def rate(self, got, sprint=False):
        return float(action_speed.mean(self.slows(got, sprint)[0]))

    def total(self, got, kill, sprint=False, leg=True):
        weights = {**self.weights, model.KILLED: kill} if self.by_leg else self.weights
        form = ((self.snap["forms"][self.sc.form], 1),) if self.sc.form and leg and not sprint else ()
        return model.total_percent(got, weights, self.probe["totals"], self.penalty, self.snap["sprint_pct"] if sprint else None,
                                   (*self.extras, *form), self.slows(got, sprint)[1])

    def pace(self, got, base, sprint=False):
        rate = self.rate(got, sprint)
        fast, slow = (float(base * (1 + self.total(got, k, sprint)[0] / 100)) * rate for k in (1, 0))
        return model.Pace(fast, slow, self.window)

    def action(self, got):
        """Using the skill under the slows: its rate against the unslowed one, and the average speed multiplier while moving. The action
        of each hand plays at the action speed, its cooldown does not. A cycle is one use of each hand."""
        build, snap = self.build, self.snap
        own, moves = catalog.stats_at(snap, build.skill, build.skill_level, build.part)
        cycle = sum(period for _, period in self.hands)
        uses = []  # (share of the time, action speed, a cycle as (action seconds, seconds until the next use) per hand)
        for percent, part in self.slows(got)[0].items():
            speed = 1 + percent / 100
            uses.append((float(part), speed, [(lasts / speed, max(period, lasts / speed) if period > lasts * (1 + 1e-9) else period / speed)
                                              for lasts, period in self.hands]))
        out = {"rate_factor": sum(part * cycle / sum(every for _, every in used) for part, _, used in uses),
               "use_s": sum(lasts for lasts, _ in self.hands) / len(self.hands), "period_s": cycle / len(self.hands)}
        if not moves:  # between two uses that place an object (#391) the player walks. A cooldown still counts as standing
            free = sum(part * speed * sum(every - lasts for lasts, every in used) / sum(every for _, every in used) for part, speed, used in uses)
            return {**out, "usable_while_moving": False, "average_multiplier": free if self.places else 0.0}
        declared = [(e, 1) for e in self.sc.uptime.supports if e not in {e for e, _ in build.supports}]
        support = [v for _, v in sorted((catalog.SUPPORT_PENALTY.index(s), v) for effect, level in (*build.supports, *declared)
                                        for s, v in catalog.stats_at(snap, effect, level)[0].items() if s in catalog.SUPPORT_PENALTY)]
        target, pct = model.action_multiplier(own.get(catalog.ACTION, 0), got, support, self.tags)
        average = sum(part * speed * model.average_multiplier(target, own.get(catalog.RAMP), own.get(catalog.LOCK), used,
                                                              self.sc.contact_percent) for part, speed, used in uses)
        return {**out, "usable_while_moving": True, "skill_percent": own.get(catalog.ACTION, 0), "penalty_change_percent": pct,
                "target_multiplier": target, "average_multiplier": average}

    def rolls(self, got, fight_s, leg, most=None, gone=0.0):
        """`model.roll_time` for the build, when `gone` seconds of the leg are over. The first roll goes farther when none was made in the
        last four seconds: the player also may walk until then."""
        snap = self.snap
        units = snap["effects"][catalog.DODGE_ROLL]["parts"]["1"]["constants"][catalog.ROLL]
        args = units, snap["dodge_roll"], self.pace(got, snap["base_speed"]).after(gone), self.total(got, 1)[0]
        window = max(0.0, self.window - gone)
        slow = self.total(got, 0)[0] if self.by_leg else None
        wait = max(0.0, self.recently - fight_s - gone)
        tries = [model.roll_time(leg, got, *args, not wait, slow, self.rate(got), 0.0, most, window)]
        if wait and got.get("roll_distance_fresh"):
            tries.append(model.roll_time(leg, got, *args, True, slow, self.rate(got), wait, most, window))
        return [(t, {**more, "base_units": units, **snap["dodge_roll"]}) for t, more in tries]

    def way(self, mode, got, fight_s, leg, gone=0.0):
        """(seconds, report) to cover `leg` on foot, by rolls, or by a sprint, which one dodge roll starts, when `gone` seconds are over."""
        if mode == "run":
            return self.pace(got, self.snap["base_speed"]).time(gone, leg), {}
        if mode == "roll":
            return min(self.rolls(got, fight_s, leg, gone=gone), key=lambda x: x[0])
        if got.get("no_sprint"):
            raise ValueError("the build cannot sprint")
        fast = self.pace(got, self.snap["base_speed"], True)
        found = [(t + fast.time(gone + t, more["left"]) if more["left"] else t, {**more, "sprint_units": more["left"]})
                 for t, more in self.rolls(got, fight_s, leg, 1, gone)]
        return min(found, key=lambda x: x[0])

    def best(self, got, fight_s, leg, gone=0.0):
        """(seconds, report) of the fastest of the three. A form neither rolls nor sprints here."""
        ways = ["run"] if self.sc.form else ["run", "roll"] + ([] if got.get("no_sprint") else ["sprint"])
        seconds, more, name = min(((*self.way(m, got, fight_s, leg, gone), m) for m in ways), key=lambda x: x[0])
        return seconds, {"by": name, **more}

    def jumps(self, got, fight_s, *args, least=0):
        """`model.jump_time` for the blinks or leaps of the build. An active blink takes the place of the dodge roll and starts a sprint as
        the roll does: the player walks to the first blink and sprints after it. Leaps leave the roll, so the rest goes the fastest way on
        foot; between leaps with a cooldown the player walks."""
        base, cooldown_s = self.snap["base_speed"], args[2]
        paces = [self.pace(got, base)]
        if self.sc.mode == "blink":
            if not self.sc.form and not got.get("no_sprint"):
                paces.append(self.pace(got, base, True))
            return model.jump_time(self.sc.leg_units, lambda units, gone: min(p.time(gone, units) for p in paces), *args, before=paces[0])

        def foot(units, gone):
            return paces[0].time(gone, units) if gone and cooldown_s else self.best(got, fight_s, units, gone)[0]
        return model.jump_time(self.sc.leg_units, foot, *args, least=least)

    def leg(self, rows, got, fight_s):
        """(seconds, report) of the leg."""
        sc, snap = self.sc, self.snap
        if sc.mode == "best":
            return self.best(got, fight_s, sc.leg_units)
        if sc.mode in ("run", "sprint", "roll"):
            return self.way(sc.mode, got, fight_s, sc.leg_units)
        effect, level = sc.skill
        entry, stats, rate = snap["effects"].get(effect), catalog.stats_at(snap, effect, level)[0], self.rate(got)
        key = None if sc.mode == "leap" else next((s for s in ((catalog.BLINK,) if sc.mode == "blink" else catalog.CHARGE) if stats.get(s)), None)
        if entry is None or (key is None and sc.mode != "leap") or str(level) not in entry["uses"]:
            raise ValueError(f"{effect} at level {level} is no {sc.mode} skill of the snapshot")
        if sc.mode == "charge":
            least = stats.get(catalog.CHANNEL, 0) / 1000 / rate
            start = self.before / rate
            moving = self.pace(got, stats[key]).time(start, sc.leg_units)
            return max(least, start + moving) + self.after / rate, {"base_units_per_s": stats[key], "minimum_channel_s": least}
        cooldown, stored = entry["uses"][str(level)]
        mods = action_timing.read((*rows, *self.own_rows), self.travel_tags, "Attack" in self.travel_tags, action_timing.Scenario())
        if mods["recovery_percent"] <= 0:
            raise ValueError("cooldown recovery leaves no positive percent")
        timed = action_timing.Rules(mods["add_ms"], mods["unique_ms"], mods["added"], mods["multiply"]).row(
            {"cooldown_us": cooldown * 1000, "stored_uses": stored}, client_build.is_new(snap.get("sources")))
        cd, stored = timed["cooldown_us"] / 1e4 / mods["recovery_percent"], max(1, timed["stored_uses"])
        if sc.mode == "leap":
            units, lasts = self.leap

            def cast(distance):
                return lasts(distance) / rate
            report = {"leap_units": units, "leap_s": cast(units)}
        else:
            units, cast = stats[key], entry["cast_ms"] / 1000 / rate
            report = {"blink_units": units, "cast_s": cast}
        # the declared hits of a leap need one use, faster than walking or not
        leg, uses = self.jumps(got, fight_s, units, cast, cd, stored, fight_s / cd if cd else stored, entry["cooldown_while_active"],
                               least=1 if self.landed.get("charge_hits") else 0)
        after = self.after / rate
        if after and cd:  # each further hit is a use that waits for the cooldown
            use = self.before / rate
            after *= max(1.0, cd / use) if entry["cooldown_while_active"] else 1 + cd / use
            report["further_hits_s"] = after
        return leg + after, {**report, "cooldown_s": cd, "stored_uses": stored, "uses_per_leg": uses}

    def __call__(self, rows):
        got = model.collect(rows)
        pct, parts = self.total(got, 0, leg=False)
        base, rate = self.snap["base_speed"], self.rate(got)
        walk = float(base * (1 + pct / 100)) * rate
        action = self.action(got)
        dps = float(self.community.dps) * action["rate_factor"]
        fight_s = model.route(self.life, dps, 0.0, 0, 0.0, 1.0, self.damage)["fight_s"]
        leg, travel = self.leg(rows, got, fight_s)
        if leg == float("inf"):
            raise ValueError("the build cannot move")
        during = float(base * (1 + pct / 100)) * action["average_multiplier"]
        numbers = model.route(self.life, dps, leg, self.sc.fight_units, during, walk, self.damage)
        speed = {"units_per_s": walk, "metres_per_s": walk / self.snap["units_per_metre"], "total_percent": pct, "base_units_per_s": base, **parts}
        if self.by_leg:
            speed["after_a_kill_units_per_s"] = self.pace(got, base).fast
        travel = {"mode": self.sc.mode, "leg_units": self.sc.leg_units, "average_units_per_s": self.sc.leg_units / leg if leg else None,
                  **self.landed, **travel}
        slows = {"action_speed": rate, "damage_rate_factor": action["rate_factor"], "action_percent": self.slows(got)[0],
                 "movement_percent": {0: 1} if "single_modifier" in parts else self.slows(got)[1]} if self.sc.slows else {}
        return ({**numbers, "life": self.life, "enemy_hits_per_stop": numbers["stop_s"] * self.hit_rate}, speed, travel,
                {**action, "units_per_s": during}, slows)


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
    scored = [(community, probe)]
    if build.hands:  # the hands share the defences; each has its own use time
        own = [{} for _ in build.hands]
        scored = [(scorer._score_one(build, enemy, p, hand=h), p) for h, p in zip(build.hands, own)]
        probe = {**own[0], **probe}
    hands = []
    for one, seen in scored:
        period, bound = 1 / float(one.rate), None if "steps" in seen else seen.get("bound")  # the steps of a combo: their mean time
        hands.append((min(period, bound.duration_us / 1e6) if bound is not None else period, period))
    life = sc.life
    if life is None:
        if not scorer.monsters or build.enemy_level not in scorer.monsters:
            return refuse("movement: no life declared and no monster of Build.enemy_level")
        life = int(scorer.monsters[build.enemy_level].life)
    rows = list(scorer.raw_stats(build)) + socketed_rows(scorer, build) + [(f"declared:{label}", st, v) for st, v, label in sc.uptime.stats]
    worn = armour_permyriad(scorer, build)
    phrases = model.conditions(model.collect(rows))
    try:
        weights, report = uptimes(scorer, build, enemy, sc.uptime, community, probe, phrases)
        by_leg = model.KILLED in phrases and model.KILLED not in weights
        own = ()
        if sc.skill:
            usable_weapons(scorer, build, sc.skill[0])
        if sc.mode in ("charge", "leap"):
            base_s, attack, start = attack_use(scorer, build, enemy, sc)
            leap = leap_of(scorer, build, sc, base_s, attack) if sc.mode == "leap" else None
            use_s = leap[1](0) if leap else base_s / attack
            damage, after, landed = _travel_damage(scorer, build, enemy, sc, use_s)
            own = damage, use_s, after, {**start, **({} if leap else {"start_s": use_s}), **landed}, leap
        run = _Run(scorer, build, enemy, sc, community, probe, hands, life, worn, weights, by_leg, *own)
        numbers, speed, travel, action, slows = run(rows)
    except ValueError as exc:
        return refuse("movement: " + str(exc))

    # a stat counts as read when the route without it has another score
    consumed, skipped = [], []
    for stat in dict.fromkeys(st for _, st, v in rows if v and (st in catalog.VOCAB or st in action_timing.SCORED)):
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
    out = MovementScore(community, "scored", numbers["route_dps"], {**speed, "armour": worn}, travel, numbers, action, slows, tuple(report),
                        tuple(consumed), tuple(skipped), moved, cov, cov >= scorer.threshold, NOT_MODELLED, (), rule)
    return replace(out, digest=content_hash(out.as_dict()))
