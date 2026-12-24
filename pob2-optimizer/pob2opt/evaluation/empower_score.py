"""Score a skill whose uses another skill of the build Empowers (#329, opt-in).

`score_empowered(scorer, snapshot, source, skill, enemy, scenario)` leaves `scorer.score` untouched. The source is scored twice: as it
is, and Empowered (what the empowering skill gives, with the build's `empowered_attack_damage_+%`). `combat.empower` gives the
cycle: how many uses are Empowered between two uses of the empowering skill, and the time that use takes from the source. An empowering
skill that loses damage is not used, unless the scenario forces it. Warcries: `score_warcry`. See docs/specs/empowering.md.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from ..combat import empower as emp, skill_timing_mods as timing_mods
from ..combat.warcries import EMPOWERED_INC, EMPOWERED_WORDS
from ..combat.unique_jewels import folded
from .client_score import Build, EnemyProfile


@dataclass(frozen=True)
class EmpoweringSkill:
    skill: str  # client effect id
    level: int
    quality: int = 0


@dataclass(frozen=True)
class EmpowerScenario:
    """inside_share: the share of the source's uses inside a sustained effect (Mana Tempest). forced: score the cycle also when it loses
    damage."""

    inside_share: object = None
    forced: bool = False


@dataclass(frozen=True)
class EmpowerScore:
    """dps: the better of the cycle with the empowering skill (rotation_dps) and the source alone; used: whether it is the cycle (always
    when `EmpowerScenario.forced`)."""

    community: object  # the plain Score of the source
    status: str
    dps: Fraction | None = None
    rotation_dps: Fraction | None = None
    used: bool | None = None
    empowered_damage: Fraction | None = None  # one Empowered use, its repeats included
    empowered_share: Fraction | None = None  # of the source's uses, while the empowering skill is used
    plan: object = None
    cycle: object = None
    declared: bool = False
    notes: tuple = ()
    reasons: tuple = ()

    def as_dict(self):
        def plain(x):
            return None if x is None else str(x)
        return {"schema": "evaluation.empower_score/1", "status": self.status, "community_dps": plain(self.community.dps),
                "community_digest": self.community.digest, "dps": plain(self.dps), "rotation_dps": plain(self.rotation_dps), "used": self.used,
                "empowered_damage": plain(self.empowered_damage), "empowered_share": plain(self.empowered_share),
                "plan": self.plan and {k: v if isinstance(v, (int, str, tuple)) or v is None else str(v) for k, v in self.plan.__dict__.items()},
                "cycle": self.cycle and {k: str(v) for k, v in self.cycle.__dict__.items()}, "declared": self.declared,
                "notes": list(self.notes), "reasons": list(self.reasons)}


def _check(rule, spec, source, types, scenario):
    missing = [t for t in rule.needs if t not in types]
    if missing or any(t in types for t in rule.without):
        raise ValueError(f"{spec.skill} cannot Empower {source.skill} (needs {' '.join(rule.needs)}"
                         + (f", not {' '.join(rule.without)})" if rule.without else ")"))
    if EMPOWERED_WORDS in source.conditions:
        raise ValueError(f"the build declares {EMPOWERED_WORDS!r}: the model decides which uses are Empowered")
    if rule.weapon and not any(it["slot"] == "Weapon 1" and rule.weapon in it.get("base_id", "") for it in source.items):
        raise ValueError(f"{spec.skill} Empowers {rule.weapon} Attacks only")
    if rule.sustained and scenario.inside_share is None:
        raise ValueError(f"{spec.skill}: declare the share of uses made inside it (EmpowerScenario.inside_share)")


@folded
def score_empowered(scorer, snapshot, source: Build, spec: EmpoweringSkill, enemy: EnemyProfile, scenario=EmpowerScenario()) -> EmpowerScore:
    """snapshot: `catalog.empowering`. source: the Build whose skill is Empowered."""
    probe, notes = {}, []
    community = scorer._score(source, enemy, probe)
    if community.status != "scored":
        return EmpowerScore(community, "refused", reasons=("community score refused",) + tuple(community.reasons))
    try:
        entry, rule = emp.rule_of(snapshot, spec.skill)
        types = set(scorer.replay.skill_tags(source.skill))
        _check(rule, spec, source, types, scenario)
        if "bound" not in probe:
            raise ValueError("a build with several hands is not modelled")
        stats = [tuple(r) for r in scorer.raw_stats(source)]
        mods = timing_mods.read(stats, frozenset(entry["types"]), "Spell" not in entry["types"])
        plan = emp.plan(snapshot, spec.skill, spec.level, quality=spec.quality, stats=stats, recovery_increase=mods["recovery_increase"])
        inc = sum(v for _, st, v in stats if st == EMPOWERED_INC) if "Attack" in types else 0
        out = scorer._score(replace(source, extra_increased=tuple(source.extra_increased) + (((inc, None),) if inc else ()),
                                    extra_gain=tuple(source.extra_gain) + plan.gain + plan.convert), enemy)
        if out.status != "scored":
            raise ValueError("Empowered use refused: " + "; ".join(out.reasons))
        damage = out.damage * (1 + Fraction(plan.repeats * plan.repeat_pct, 100))
        if rule.sustained:
            share, got = Fraction(str(scenario.inside_share)), None
            if not 0 <= share <= 1:
                raise ValueError("inside_share is a share of 0 to 1")
            notes.append("the Mana the effect drains and the uses that renew it are not charged")
            dps = community.rate * (community.damage * (1 - share) + damage * share)
        else:
            bound = probe["bound"]
            action_ms = Fraction(bound.duration_us, (bound.strikes if bound.charge_use else 1) * 1000)
            got = emp.cycle(plan, 1 / Fraction(community.rate), Fraction(community.hit_pct) / 100, snapshot["repeat_time_percent"], enemy.window_s, action_ms)
            dps = (got.empowered * damage + got.plain * community.damage) / got.seconds
            uses = got.empowered + got.plain
            share = got.empowered / uses if uses else Fraction(0)
    except ValueError as exc:
        return EmpowerScore(community, "refused", reasons=(str(exc),))
    used = scenario.forced or dps > community.dps
    return EmpowerScore(community, "scored", dps if used else community.dps, dps, used, damage, share, plan, got, rule.sustained, tuple(notes))
