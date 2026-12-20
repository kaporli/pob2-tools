"""Score a meta gem build (#329, opt-in): the source skill that causes the events and the spells the meta gem triggers.

`score_trigger(scorer, snapshot, meta, source, spells, enemy, scenario)` leaves `scorer.score` untouched. The source skill is scored
as always and its timed rate gives the events per second (`combat.uptime.trigger_rates`); its landed hit gives the Energy per event.
Each socketed spell is scored by the existing hit model at its own gem level, with its rate replaced by the trigger rate
(`combat.triggers`, docs/specs/trigger-skills.md). The result is reported next to the community score of the source.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ..combat import triggers as trg, uptime as up
from .client_score import Build, EnemyProfile


@dataclass(frozen=True)
class TriggerScenario:
    """What the build does not give: the enemy that is hit, and recovery of cooldowns.

    rarity: "Normal", "Magic", "Rare" or "Unique" (Monster Power, client text). base_power: the enemy's base Power before the rarity
    coefficient (the client's average monster, 1, when None; not for Unique). enemy_level: the monster level of the Ailment
    Threshold. recovery_pct: cooldown recovery speed. events: the uptime scenario (`combat.uptime.Scenario`) that declares the
    event rates the build does not produce itself; None for the default."""

    rarity: str
    enemy_level: int
    base_power: object = None
    recovery_pct: int = 100
    events: object = None


@dataclass(frozen=True)
class SpellResult:
    effect: str
    level: int
    damage: Fraction  # one cast: expected damage with hit chance and crit, the hidden support's rows in the hit model
    rate: Fraction  # casts per second
    dps: Fraction
    cooldown_us: int
    held_by_cooldown: bool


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
                            "cooldown_us": s.cooldown_us, "held_by_cooldown": s.held_by_cooldown} for s in self.spells],
                "energy": self.energy, "reasons": list(self.reasons)}


def _refused(community, reason, energy=None):
    return TriggerScore(community, None, None, None, (), energy or {}, (reason,))


def landed_hit(breakdown):
    """(mean of the landed hit before crit, mean of a critical hit, mean of a hit with crit weighted), unmitigated."""
    plain = sum((Fraction(lo + hi) / 2 for _, lo, hi in breakdown.ranges), Fraction(0))
    crit = plain * breakdown.crit_multiplier
    chance = Fraction(breakdown.crit_pct) / 100
    return plain, crit, plain * (1 + chance * (breakdown.crit_multiplier - 1))


def score_trigger(scorer, snapshot, meta, source: Build, spells, enemy: EnemyProfile, scenario: TriggerScenario, *,
                  meta_level, supports=()) -> TriggerScore:
    """meta: the meta gem effect id at `meta_level`. source: the Build of the skill that causes the events. spells: Builds of the
    skills socketed in the meta gem (`Build.skill`, `Build.skill_level`, their own supports and items). supports: Energy supports
    ((effect id, level), ...) socketed in the meta gem."""
    community = scorer.score(source, enemy)
    if community.status != "scored":
        return _refused(community, "community score refused")
    try:
        plan = trg.plan(snapshot, meta, meta_level, tuple((s.skill, s.skill_level) for s in spells), supports, scenario.recovery_pct)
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
    rates = up.trigger_rates(float(base.rate), base.hit_pct, probe["crit_pct"], probe["melee"], scenario.events or up.Scenario(1.0),
                             enemy.hit.hit_rate, False, per_hit=float(base.rate) * probe["strikes"])
    events = Fraction(rates[plan.event].events)
    plain, crit, combined = landed_hit(probe["breakdown"])
    damage = crit if plan.event == "crit" else combined
    entry = snapshot["effects"].get(source.skill)
    more = 0 if entry is None else entry["constants"].get(trg.SOURCE_STAT, 0)
    per_event = trg.energy_per_event(plan, pw, ail, damage, more)
    rate, per_trigger = trg.trigger_rate(plan, per_event, events)
    info = {**plan.as_dict(), "power": str(pw), "ailment_threshold": str(ail), "enemy_level": scenario.enemy_level,
            "rarity": scenario.rarity, "event_rate": str(events), "event_basis": rates[plan.event].basis,
            "source_hit": {"plain": str(plain), "crit": str(crit), "combined": str(combined)},
            "source_energy_more_pct": more, "energy_per_event": str(per_event), "energy_per_second": str(per_event * events),
            "events_per_trigger": None if per_trigger is None else str(per_trigger)}
    if rate == 0:
        return TriggerScore(community, Fraction(0), community.dps, rate, (), info, ("no Energy is gained from the source skill",))
    results, reasons = [], []
    for spell, built in zip(plan.spells, spells):
        # The hidden support's rows join the spell's own increased and more damage (one pool), not a separate factor.
        built = replace(built, extra_increased=tuple(built.extra_increased) + (((plan.damage_inc_pct, None),) if plan.damage_inc_pct else ()),
                        extra_more=tuple(built.extra_more) + (((plan.damage_more_pct, None),) if plan.damage_more_pct else ()))
        out = scorer._score(built, enemy)
        if out.status != "scored":
            return _refused(community, f"{built.skill}: " + "; ".join(out.reasons), info)
        cast = rate if not spell.cooldown_us else trg.spell_rate(spell, rate)
        damage_one = out.damage
        results.append(SpellResult(spell.effect, spell.level, damage_one, cast, damage_one * cast, spell.cooldown_us, cast < rate))
    triggered = sum((r.dps for r in results), Fraction(0))
    return TriggerScore(community, triggered, community.dps + triggered, rate, tuple(results), info, tuple(reasons))
