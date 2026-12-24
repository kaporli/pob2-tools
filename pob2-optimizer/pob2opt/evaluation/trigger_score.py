"""Score a meta gem or Invocation build (#329, opt-in): the source skill that causes the events and the spells the gem triggers.

`score_trigger(scorer, snapshot, meta, source, spells, enemy, scenario)` leaves `scorer.score` untouched. The source skill is scored
as always and its timed rate gives the events per second (`combat.uptime.trigger_rates`); its landed hit gives the Energy per event.
Shocks and Freezes come from the elemental ailment model (`ClientScorer.score_elemental`, needs its snapshot), Ignites from the
ailment model (`ClientScorer.score_ailments`), kills from the uptime scenario (declared, or derived from the dps). The build's
Energy modifiers are read from the source build's nodes, items and jewels. Each socketed spell is scored by the existing hit model at
its own gem level, with the trigger wordings holding ("for Triggered Spells", and for an Invocation "for Invocated Spells") and its
rate replaced by the trigger rate (`combat.triggers`, docs/specs/trigger-skills.md). The result is reported next to the community
score of the source.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ..combat import ailments as ailments_module, elemental as elemental_module, triggers as trg, uptime as up
from ..combat.unique_jewels import folded
from .client_score import Build, EnemyProfile


@dataclass(frozen=True)
class TriggerScenario:
    """What the build does not give: the enemy that is hit, and recovery of cooldowns.

    rarity: "Normal", "Magic", "Rare" or "Unique" (Monster Power, client text). base_power: the enemy's base Power before the rarity
    coefficient (the client's average monster, 1, when None; not for Unique). enemy_level: the monster level of the Ailment
    Threshold. recovery_pct: cooldown recovery speed. events: the uptime scenario (`combat.uptime.Scenario`) that declares the
    event rates the build does not produce itself (the kill rate, or `derive_kills`); None for the default. elemental: the
    `combat.elemental.Scenario` of Shock and Freeze events (None: the enemy level and rarity above); ailments: the
    `combat.ailments.Scenario` of Ignite events (None: the enemy level above)."""

    rarity: str
    enemy_level: int
    base_power: object = None
    recovery_pct: int = 100
    events: object = None
    elemental: object = None
    ailments: object = None


@dataclass(frozen=True)
class SpellResult:
    effect: str
    level: int
    damage: Fraction  # one cast: expected damage with hit chance and crit, the hidden support's rows in the hit model
    rate: Fraction  # casts per second
    dps: Fraction
    cooldown_us: int
    held_by_cooldown: bool
    not_covered: dict | None = None  # standard mode: `Score.not_covered` of the spell


@dataclass(frozen=True)
class TriggerScore:
    community: object  # the plain Score of the source skill
    triggered_dps: Fraction | None
    total_dps: Fraction | None  # community dps plus triggered dps
    trigger_rate: Fraction | None  # triggers per second before cooldowns
    spells: tuple
    energy: dict
    reasons: tuple

    def as_dict(self):
        return {"schema": "evaluation.trigger_score/1", "community_dps": str(self.community.dps),
                "community_digest": self.community.digest,
                "triggered_dps": None if self.triggered_dps is None else str(self.triggered_dps),
                "total_dps": None if self.total_dps is None else str(self.total_dps),
                "trigger_rate": None if self.trigger_rate is None else str(self.trigger_rate),
                "spells": [{"effect": s.effect, "level": s.level, "damage": str(s.damage), "rate": str(s.rate), "dps": str(s.dps),
                            "cooldown_us": s.cooldown_us, "held_by_cooldown": s.held_by_cooldown,
                            **({"not_covered": s.not_covered} if s.not_covered else {})} for s in self.spells],
                "energy": self.energy, "reasons": list(self.reasons)}


def _refused(community, reason, energy=None):
    return TriggerScore(community, None, None, None, (), energy or {}, (reason,))


def landed_hit(breakdown):
    """(mean of the landed hit before crit, mean of a critical hit, mean of a hit with crit weighted), unmitigated."""
    plain = sum((Fraction(lo + hi) / 2 for _, lo, hi in breakdown.ranges), Fraction(0))
    crit = plain * breakdown.crit_multiplier
    chance = Fraction(breakdown.crit_pct) / 100
    return plain, crit, plain * (1 + chance * (breakdown.crit_multiplier - 1))


def _elemental(scorer, source, enemy, scenario, plan):
    """{"shock": (events per second, basis), "freeze": ...} from the elemental ailment model."""
    if scorer.elemental is None:
        raise ValueError(f"{plan.meta}: Shock and Freeze events need the elemental ailments snapshot (hashes['elemental'])")
    esc = scenario.elemental or elemental_module.Scenario(enemy_level=scenario.enemy_level, rarity=scenario.rarity.lower())
    out = scorer.score_elemental(source, enemy, esc)
    if out.status != "scored":
        raise ValueError("elemental ailment score refused: " + "; ".join(out.reasons))
    got = {}
    sh, fr = out.ailments["shock"], out.ailments["freeze"]
    probe = {}
    scorer._score(source, enemy, probe)
    _, _, _, hit_pct, rate = probe["ailment_hit"]
    landing = Fraction(hit_pct, 100) * Fraction(rate)
    got["shock"] = (landing * sh["applied_per_hit"] if sh.get("applies") else Fraction(0),
                    "landed hits per second x Shocks per hit (elemental ailment model)")
    got["freeze"] = (fr["events_per_s"],
                     "Freezes per second in the steady state of the freeze bar: rarity, the harder bar after each Freeze (elemental "
                     "ailment model)")
    return got


def _ignite(scorer, source, enemy, scenario, plan):
    """(Ignites per second, unmitigated damage one Ignite deals, basis) from the ailment model."""
    if scorer.ailments is None:
        raise ValueError(f"{plan.meta}: Ignite events need the ailments snapshot (ailments=)")
    asc = scenario.ailments or ailments_module.Scenario(enemy_level=scenario.enemy_level)
    out = scorer.score_ailments(source, enemy, asc)
    if out.status != "scored":
        raise ValueError("ailment score refused: " + "; ".join(out.reasons))
    ig = out.ailments.get("ignite")
    if not ig:
        return Fraction(0), Fraction(0), "no Ignite"
    probe = {}
    scorer._score(source, enemy, probe)
    _, _, _, hit_pct, rate = probe["ailment_hit"]
    per = Fraction(hit_pct, 100) * Fraction(rate) * ig["chance_per_hit"]
    eff = ig["enemy_multiplier"]
    damage = ig["per_instance_damage"] / eff if eff else Fraction(0)
    return per, damage, "landed hits per second x chance to Ignite per hit; the Ignite's damage before the enemy's mitigation (ailment model)"


@folded
def score_trigger(scorer, snapshot, meta, source: Build, spells, enemy: EnemyProfile, scenario: TriggerScenario, *,
                  meta_level, supports=()) -> TriggerScore:
    """meta: the meta gem effect id at `meta_level`. source: the Build of the skill that causes the events (its nodes, items and
    jewels give the Energy modifiers). spells: Builds of the skills socketed in the meta gem (`Build.skill`, `Build.skill_level`,
    their own supports and items). supports: Energy supports ((effect id, level), ...) socketed in the meta gem."""
    community = scorer.score(source, enemy)
    if community.status != "scored":
        return _refused(community, "community score refused")
    try:
        plan = trg.plan(snapshot, meta, meta_level, tuple((s.skill, s.skill_level) for s in spells), supports, scenario.recovery_pct,
                        stats=tuple(scorer.raw_stats(source)))
        pw = trg.power(snapshot, scenario.rarity, scenario.base_power)
        ail = trg.threshold(snapshot, scenario.enemy_level)
    except ValueError as exc:
        return _refused(community, str(exc))
    tags = scorer.replay.skill_tags(source.skill)
    probe = {}
    base = scorer._score(source, enemy, probe)
    if base.status != "scored" or "breakdown" not in probe:
        return _refused(community, "source base score refused: " + "; ".join(base.reasons))
    melee = "Attack" in tags and probe["melee"]
    if plan.melee_only and not melee:
        return _refused(community, f"{source.skill} is not a Melee Attack: {plan.meta} gains no Energy from it", plan.as_dict())
    if source.charges is not None:
        return _refused(community, "a charge-consuming source skill is not modelled as an Energy source", plan.as_dict())
    events_scenario = scenario.events or up.Scenario(1.0)
    events_of = {g.event for g in plan.gains}
    if "kill" in events_of and events_scenario.derive_kills:
        try:
            events_scenario = scorer._derive_kills(source, events_scenario, base)
        except ValueError as exc:
            return _refused(community, str(exc), plan.as_dict())
    rates = up.trigger_rates(float(base.rate), base.hit_pct, probe["crit_pct"], probe["melee"], events_scenario,
                             enemy.hit.hit_rate, False, per_hit=float(base.rate) * probe["strikes"])
    plain, crit, combined = landed_hit(probe["breakdown"])
    entry = snapshot["effects"].get(source.skill)
    more = 0 if entry is None else entry["constants"].get(trg.SOURCE_STAT, 0)
    try:
        elem = _elemental(scorer, source, enemy, scenario, plan) if events_of & {"shock", "freeze"} else {}
        ignite = _ignite(scorer, source, enemy, scenario, plan) if "ignite" in events_of else None
    except ValueError as exc:
        return _refused(community, str(exc), plan.as_dict())
    per_gain, rows = [], []
    for g in plan.gains:
        if g.event in ("crit", "hit"):
            n, basis, dmg = Fraction(rates[g.event].events), rates[g.event].basis, (crit if g.event == "crit" else combined)
        elif g.event in elem:
            (n, basis), dmg = elem[g.event], Fraction(0)
        elif g.event == "ignite":
            n, dmg, basis = ignite
        elif g.event == "cast":
            if "Spell" not in tags or entry is None:
                return _refused(community, f"{source.skill} is not a Spell: {plan.meta} gains no Energy from it", plan.as_dict())
            n, basis, dmg = Fraction(base.rate), "use rate of the source, one gain per 10 ms of its base cast time", Fraction(entry["cast_ms"], 10)
        elif g.event == "channelling":
            if "Channel" not in tags:
                return _refused(community, f"{source.skill} is not Channelled: {plan.meta} gains no Energy from it", plan.as_dict())
            n, basis, dmg = Fraction(1), "seconds of Channelling: the source is Channelled all the time", Fraction(1)
        elif g.event in trg.DECLARED_EVENTS:
            if g.event not in events_scenario.events:
                return _refused(community, f"{plan.meta}: the rate of {g.event!r} is not known: declare it (TriggerScenario.events)", plan.as_dict())
            n, basis, dmg = Fraction(str(events_scenario.events[g.event])), "declared", Fraction(1)
        else:  # kill
            n, basis, dmg = Fraction(rates["kill"].events), rates["kill"].basis, Fraction(0)
        e = trg.energy_per_event(plan, pw, ail, dmg, more, gain=g)
        per_gain.append((e, n))
        rows.append({"stat": g.stat, "event": g.event, "event_rate": str(n), "event_basis": basis, "damage": str(dmg),
                     "energy_per_event": str(e)})
    per_event, events = trg.mixed(plan, per_gain)
    rate, per_trigger = trg.trigger_rate(plan, per_event, events)
    cap = trg.invocation_cap(plan)
    info = {**plan.as_dict(), "power": str(pw), "ailment_threshold": str(ail), "enemy_level": scenario.enemy_level,
            "rarity": scenario.rarity, "event_rate": str(events), "event_basis": "; ".join(r["event_basis"] for r in rows),
            "events": rows, "source_hit": {"plain": str(plain), "crit": str(crit), "combined": str(combined)},
            "source_energy_more_pct": more, "energy_per_event": str(per_event), "energy_per_second": str(per_event * events),
            "events_per_trigger": None if per_trigger is None else str(per_trigger),
            "mean_cost": str(trg.mean_cost(plan)), "invocation_cap": None if cap is None else str(cap)}
    if rate == 0:
        return TriggerScore(community, Fraction(0), community.dps, rate, (), info, ("no Energy is gained from the source skill",))
    results, reasons = [], []
    for spell, built in zip(plan.spells, spells):
        # The hidden support's rows join the spell's own increased and more damage (one pool), not a separate factor.
        built = replace(built, extra_increased=tuple(built.extra_increased) + (((plan.damage_inc_pct, None),) if plan.damage_inc_pct else ()),
                        extra_more=tuple(built.extra_more) + (((plan.damage_more_pct, None),) if plan.damage_more_pct else ()),
                        conditions=frozenset(built.conditions) | plan.conditions)
        out = scorer._score(built, enemy)
        if out.status != "scored":
            return _refused(community, f"{built.skill}: " + "; ".join(out.reasons), info)
        cast = rate if not spell.cooldown_us else trg.spell_rate(spell, rate)
        damage_one = out.damage
        results.append(SpellResult(spell.effect, spell.level, damage_one, cast, damage_one * cast, spell.cooldown_us, cast < rate, out.not_covered))
    triggered = sum((r.dps for r in results), Fraction(0))
    return TriggerScore(community, triggered, community.dps + triggered, rate, tuple(results), info, tuple(reasons))
