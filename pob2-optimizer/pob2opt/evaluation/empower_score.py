"""Score a skill whose uses another skill of the build Empowers (#329, opt-in).

`score_empowered(scorer, snapshot, source, skill, enemy, scenario)` leaves `scorer.score` untouched. The source is scored twice: as it
is, and Empowered (what the empowering skill gives, with the wording "for Empowered Attacks" holding). `combat.empower` gives the
cycle: how many uses are Empowered between two uses of the empowering skill, and the time that use takes from the source. See
docs/specs/empowering.md.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ..combat import empower as emp, skill_timing_mods as timing_mods
from .client_score import Build, EnemyProfile


@dataclass(frozen=True)
class EmpoweringSkill:
    skill: str  # client effect id
    level: int
    quality: int = 0


@dataclass(frozen=True)
class EmpowerScenario:
    """rarity: "Normal", "Magic", "Rare" or "Unique", gives the Power of the one enemy counted. power: total monster Power in range, in its
    place. state_holds: the rule's state holds (`combat.empower.Rule.state`). inside_share: the share of the source's uses inside a
    sustained effect (Mana Tempest)."""

    rarity: str = "Normal"
    power: object = None
    state_holds: bool = False
    inside_share: object = None


@dataclass(frozen=True)
class EmpowerScore:
    community: object  # the plain Score of the source
    status: str
    dps: Fraction | None = None
    empowered_damage: Fraction | None = None  # one Empowered use, its repeats and aftershocks included
    empowered_share: Fraction | None = None  # of the source's uses
    plan: object = None
    cycle: object = None
    declared: bool = False
    notes: tuple = ()
    reasons: tuple = ()

    def as_dict(self):
        def plain(x):
            return None if x is None else str(x)
        return {"schema": "evaluation.empower_score/1", "status": self.status, "community_dps": plain(self.community.dps),
                "community_digest": self.community.digest, "dps": plain(self.dps), "empowered_damage": plain(self.empowered_damage),
                "empowered_share": plain(self.empowered_share),
                "plan": self.plan and {k: v if isinstance(v, (int, str, tuple)) or v is None else str(v) for k, v in self.plan.__dict__.items()},
                "cycle": self.cycle and {k: str(v) for k, v in self.cycle.__dict__.items()}, "declared": self.declared,
                "notes": list(self.notes), "reasons": list(self.reasons)}


def _check(rule, spec, source, types, scenario):
    missing = [t for t in rule.needs if t not in types]
    if missing or any(t in types for t in rule.without):
        raise ValueError(f"{spec.skill} cannot Empower {source.skill} (needs {' '.join(rule.needs)}"
                         + (f", not {' '.join(rule.without)})" if rule.without else ")"))
    if rule.weapon and not any(it["slot"] == "Weapon 1" and rule.weapon in it.get("base_id", "") for it in source.items):
        raise ValueError(f"{spec.skill} Empowers {rule.weapon} Attacks only")
    if rule.state and not scenario.state_holds:
        raise ValueError(f"{spec.skill} Empowers only when {rule.state}: declare it (EmpowerScenario.state_holds)")
    if rule.sustained and scenario.inside_share is None:
        raise ValueError(f"{spec.skill}: declare the share of uses made inside it (EmpowerScenario.inside_share)")


def score_empowered(scorer, snapshot, source: Build, spec: EmpoweringSkill, enemy: EnemyProfile, scenario=EmpowerScenario()) -> EmpowerScore:
    """snapshot: `catalog.empowering`. source: the Build whose skill is Empowered."""
    community = scorer.score(source, enemy)
    if community.status != "scored":
        return EmpowerScore(community, "refused", reasons=("community score refused",) + tuple(community.reasons))
    try:
        rule = emp.RULES.get(spec.skill)
        types = set(scorer.replay.skill_tags(source.skill))
        entry = snapshot["effects"].get(spec.skill)
        if rule is None or entry is None:
            raise ValueError(f"{spec.skill}: {emp.REFUSED.get(spec.skill, 'no rule for how it Empowers')}")
        _check(rule, spec, source, types, scenario)
        stats = [tuple(r) for r in scorer.raw_stats(source)]
        mods = timing_mods.read(stats, frozenset(entry["types"]), "Spell" not in entry["types"])
        power = snapshot["power"][scenario.rarity] * snapshot["power"]["average"] if scenario.power is None else scenario.power
        if scenario.rarity == "Unique" and scenario.power is None:
            power = snapshot["power"]["Unique"]
        plan = emp.plan(snapshot, spec.skill, spec.level, quality=spec.quality, stats=stats, power=power,
                        recovery_increase=mods["recovery_increase"])
        words = {emp.EMPOWERED_WORDS} if "Attack" in types else set()
        out = scorer._score(replace(source, conditions=frozenset(source.conditions) | words, extra_gain=tuple(source.extra_gain) + plan.gain + plan.convert),
                            enemy)
        if out.status != "scored":
            raise ValueError("Empowered use refused: " + "; ".join(out.reasons))
        notes = []
        if plan.aftershocks:
            own = snapshot["aftershock_final"].get(source.skill, 0)
            after = plan.aftershock_pct * (100 + own) / 100
        else:
            after = Fraction(0)
        damage = out.damage * (1 + Fraction(plan.repeats * plan.repeat_pct, 100) + plan.aftershocks * after / 100)
        if rule.sustained:
            share = Fraction(str(scenario.inside_share))
            if not 0 <= share <= 1:
                raise ValueError("inside_share is a share of 0 to 1")
            notes.append("the Mana the effect drains and the uses that renew it are not charged")
            dps = community.rate * (community.damage * (1 - share) + damage * share)
            return EmpowerScore(community, "scored", dps, damage, share, plan, None, True, tuple(notes))
        got = emp.cycle(plan, 1 / Fraction(community.rate), Fraction(community.hit_pct) / 100, snapshot["repeat_time_percent"])
    except ValueError as exc:
        return EmpowerScore(community, "refused", reasons=(str(exc),))
    dps = (got.empowered * damage + got.plain * community.damage) / got.seconds
    uses = got.empowered + got.plain
    declared = bool(rule.state) or (scenario.power is not None and plan.power is not None)
    return EmpowerScore(community, "scored", dps, damage, got.empowered / uses if uses else Fraction(0), plan, got, declared, tuple(notes))
