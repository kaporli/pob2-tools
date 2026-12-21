"""Dreamer's Wrath: the explosion of the Herald of Chayula and the Decay it consumes (#338, opt-in).

The client gives the pieces (`catalog.dreamers_wrath`): the explosion deals `skill_deal_X_chaos_damage_per_decay_consumed` chaos damage per
Decay consumed, Dreamer's Wrath "Causes Herald of Chayula to Explode on Decayed target", Decay is a Debuff, and a Consumed Debuff is
removed and the enemy is immune to it for 1 second (Consume popup). No stat states an amount of Decay per explosion: the amount is what the
Consume rule says, the whole Decay on the target.

Engine model choices (the client does not state them; for #135):

1. The explosion consumes all the Decay of its target. Several targets are not modelled (explosions that proliferate, up to
   `herald_of_chayula_active_maximum_proliferation_depth` times, need a target layout).
2. The explosion lands when Dreamer's Wrath ends its use (as the diagnostic `combat.dreamer` does). Decay is consumed in that instant.
3. A main attack lands at the end of its use. The target is immune to Decay for `immune_seconds` after the consumption, so an attack that
   lands inside that window adds nothing. Decay per second (a skill that inflicts it over time) accrues from the end of the window.
4. The rotation is declared: `attacks_per_use` main attacks, then one Dreamer's Wrath. The period is their use times.
5. Decay inflicted per hit is what the Decay layer (`combat.ailments.decay`) computes: per-hit amount of the Herald level x increased and more
   Decay inflicted x hit chance, not rounded.
6. The explosion is a Hit of the Herald's types (Attack, Chaos, Area, NonWeaponAttack): the hit modifiers of those types apply to the base
   damage, the weapon, its local stats and flat added damage do not, it always hits (`global_always_hit`), crits at the stat set's own crit
   chance, and meets the enemy as a hit (resistance and penetration, not the damage over time rules).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

# Stats the path reads, with the reader that reads each (the coverage map counts exactly these).
CLAIMS = {
    "HeraldOfChayulaPlayer": {
        "skill_grants_apply_X_decay_on_hit_with_non_herald_attacks": "combat.dreamers_wrath: Decay per main attack hit (Decay layer)",
        "skill_deal_X_chaos_damage_per_decay_consumed": "combat.dreamers_wrath: chaos damage per Decay consumed (explosion base damage)",
        "global_always_hit": "combat.dreamers_wrath: the explosion always hits",
        "cannot_inflict_decay": "combat.dreamers_wrath: the explosion inflicts no Decay",
        "base_deal_no_damage": "combat.dreamers_wrath: the Herald itself deals no damage",
    },
    "HeraldOfChayulaActivePlayer": {
        "base_deal_no_damage": "combat.dreamers_wrath: Dreamer's Wrath itself deals no damage",
    },
}


@dataclass(frozen=True)
class Scenario:
    """What the client does not state. Every entry is declared.

    attacks_per_use: main attacks between two Dreamer's Wrath uses (the rotation). enemy_level: monster level (the Decay layer reads it).
    source: the grant of the Herald ("node/34817", `combat.granted`); source_level / supports / item_gate as `granted.resolve` takes them
    (the gem level of the Herald). stats, conditions, dot_skills: as `combat.ailments.Scenario` (extra stat rows, conditions that hold,
    skills that inflict Decay over time: `((effect id, level[, part]), ...)`)."""

    attacks_per_use: int
    enemy_level: int | None = None
    source: str = "node/34817"
    supports: tuple = ()
    source_level: int | None = None
    item_gate: bool = False
    stats: tuple = ()
    conditions: frozenset = frozenset()
    dot_skills: tuple = ()


def check(scenario):
    if (not isinstance(scenario.attacks_per_use, int) or isinstance(scenario.attacks_per_use, bool) or scenario.attacks_per_use < 1):
        raise ValueError("attacks_per_use must be a whole number of at least 1")


def cycle(*, attacks, attack_s, use_s, decay_per_attack, decay_per_second, immune_s):
    """One steady-state rotation of `attacks` main attacks (each `attack_s` seconds, landing at the end of its use) and one Dreamer's
    Wrath (`use_s`, exploding at the end of its use). Fractions in, Fractions out.

    decay_per_attack: expected Decay one main attack adds. decay_per_second: Decay added per second by skills that inflict it over
    time. immune_s: seconds after a consumption in which the target takes no Decay. Returns the Decay consumed by the explosion, the
    attacks that counted and the ones that landed in the immunity window, the period and the share of it spent on the main attack."""
    attack_s, use_s, immune_s = Fraction(attack_s), Fraction(use_s), Fraction(immune_s)
    if attacks < 1 or attack_s <= 0 or use_s < 0 or immune_s < 0:
        raise ValueError("a rotation needs at least one attack, a positive attack time and no negative time")
    # Attack k lands at k x attack_s after the explosion; it counts when that is not before the end of the immunity.
    first = max(math.ceil(immune_s / attack_s), 1)
    counted = max(attacks - first + 1, 0)
    period = attacks * attack_s + use_s
    accrual = max(period - immune_s, Fraction(0))
    consumed = counted * Fraction(decay_per_attack) + Fraction(decay_per_second) * accrual
    return {"consumed": consumed, "attacks_counted": counted, "attacks_in_immunity": attacks - counted, "period_s": period,
            "accrual_s": accrual, "attack_share": attacks * attack_s / period}
