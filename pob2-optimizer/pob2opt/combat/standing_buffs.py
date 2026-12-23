"""Six reserved or used buff skills whose effect is not a row of the buff layer (#351, opt-in): Malice, Withering Presence, Life Remnants,
Ghost Dance, Scavenged Plating and Blood Sacrifice.

Pure rules; `evaluation.standing_buffs_score` turns them into axes of `score_held_buffs`, and `score_dot` reads Withering Presence. The numbers are
the skills' own stats and the keyword texts CriticalWeakness, CorruptedBlood and Recently (`catalog.held_buffs`).

Model choices (docs/specs/held-buffs.md, "Reserved buffs"):
1. An aura that applies a debuff every `t` holds duration / t instances, at most the debuff's limit: each instance runs out on its own.
2. The enemy stands in the Presence unless `Build.distance` puts it outside the build's Presence radius (`in_presence`).
3. Life Remnants: the next one comes with the first hit after the interval, so one per interval + mean time between hits. The share picked up is
   declared (`Scenario.remnants`, by default all). Remnants of kills are not counted.
4. Ghost Dance: a Shroud is lost to a hit as fast as Shrouds come or hits land, whichever is slower; each loss gives 4 seconds of regeneration.
   The Shrouds held when the fight starts are not counted.
5. Scavenged Plating: every time the enemy's armour is Fully Broken the stacks of its rarity are added, each with its own time.
6. Blood Sacrifice: Corrupted Blood comes as a steady rate; damage takes Life, and as much again as there is Corrupted Blood, so the buff adds
   the smaller of the damage per second and the rate. Only the hit damage counts. The Life sacrificed is a loss per second in the survival.
"""
from __future__ import annotations

import math
from fractions import Fraction

MALICE, REMNANTS, GHOST, PLATING, SACRIFICE = "MalicePlayer", "LifeRemnantsPlayer", "GhostDancePlayer", "ScavengedPlatingPlayer", "BloodSacrificePlayer"
WITHERING = ("WitheringPresencePlayer", "UniqueWitheringPresencePlayer")
DURATION = "base_skill_effect_duration"
WITHER_EVERY = "skill_withering_presence_frequency_ms"
REPEAT = "base_cooldown_modifiable_repeat_interval_ms"
REPEAT_RECOVERY = "cooldown_recovery_modifiers_also_apply_to_repeat_interval"
SKILL_READ = {
    MALICE: (DURATION, "critical_chance_against_aura_apply_brittle_every_x_ms"),
    REMNANTS: ("life_remnants_spawn_remnant_on_hit_vs_enemy_every_X_ms", "life_remnants_gain_per_globe"),
    GHOST: (REPEAT, "skill_base_ghost_dance_grants_%_evasion_as_es_regeneration_per_minute_if_have_lost_ghost_dance_shroud_recently",
            REPEAT_RECOVERY),
    PLATING: (DURATION, "scavenged_plating_armour_+%_final_per_stack", "scavenged_plating_maximum_stacks_display"),
    SACRIFICE: (DURATION, "blood_sacrament_life_%_to_sacrifice", "blood_sacrament_duration_ms_+_per_100_life_sacrificed",
                "blood_sacrament_enemies_in_presence_gain_%_of_your_maximum_life_as_corrupted_blood_per_second"),
}


def held(duration_s, every_s, limit):
    """Mean instances of a debuff applied every `every_s` seconds (choice 1)."""
    if every_s <= 0:
        raise ValueError("the client states no interval for the aura")
    return min(Fraction(duration_s) / Fraction(every_s), Fraction(limit)) if duration_s > 0 else Fraction(0)


def in_presence(distance, metres):
    """Whether the enemy stands in the Presence (choice 2)."""
    return distance is None or distance <= metres


def remnants_per_s(every_s, hits_per_s):
    """Life Remnants a second (choice 3)."""
    return 1 / (every_s + 1 / hits_per_s) if hits_per_s > 0 else Fraction(0)


def shroud_uptime(every_s, hits_taken_per_s, recently_s):
    """Share of time a Ghost Shroud was lost Recently (choice 4)."""
    if every_s <= 0 or hits_taken_per_s <= 0:
        return Fraction(0)
    return min(recently_s * min(1 / every_s, hits_taken_per_s), Fraction(1))


def plating(stacks, duration_s, period_s, limit):
    """Mean stacks when `stacks` more come every `period_s`, at most `limit` at a time (choice 5)."""
    if period_s is None or period_s <= 0 or duration_s <= 0 or limit <= 0:
        return Fraction(0)
    alive = Fraction(duration_s) / period_s
    low = math.floor(alive)
    part = alive - low
    return (1 - part) * min(low * stacks, limit) + part * min((low + 1) * stacks, limit)


def sacrifice(maximum_life, percent, duration_ms, per_100_ms):
    """(Life sacrificed, base duration in ms) of one use: the duration grows for every whole 100 Life."""
    life = int(maximum_life) * percent // 100
    return life, duration_ms + per_100_ms * (life // 100)


def doubled(dps, per_s):
    """Damage per second Corrupted Blood adds to `dps` when it comes at `per_s` (choice 6)."""
    return min(dps, per_s)


# ---------------------------------------------------------------------------------------------------------------- coverage claims

REMNANTS_DECLARED = "the share of the Remnants picked up is declared, by default all (Scenario.remnants)"
PLATING_EVENT = "needs the debuffs snapshot or a declared rate of Fully Broken Armour (Scenario.events)"
NEAR = "the enemy stands in the Presence unless Build.distance says otherwise"
WITHER_READER = f"damage over time rules (opt-in, score_dot): Withered stacks of the aura; {NEAR}"


BLOOD_LIMITS = ("doubles the hit damage only, not the Life lost to ailments and damage over time, and the limit of half the enemy's maximum "
                "Life on the Corrupted Blood it carries is not applied")


def skill_claims(reader):
    """{effect id: {stat id: (status, reader, reason)}}."""
    out = {e: {s: ("modeled", reader, "") for s in names} for e, names in SKILL_READ.items()}
    out.update({e: {s: ("modeled", f"{reader}; {NEAR}", "") for s in SKILL_READ[e]} for e in (MALICE,)})
    out[SACRIFICE] = {s: ("partial", f"{reader}; {NEAR}", BLOOD_LIMITS) for s in SKILL_READ[SACRIFICE]}
    out[REMNANTS] = {s: ("modeled_declared", f"{reader}; {REMNANTS_DECLARED}; scenario input declared", "") for s in SKILL_READ[REMNANTS]}
    out[PLATING] = {s: ("partial", reader, PLATING_EVENT) for s in SKILL_READ[PLATING]}
    out.update({e: {s: ("modeled", WITHER_READER, "") for s in (DURATION, WITHER_EVERY)} for e in WITHERING})
    return out
