"""Buffs that grow while the player holds them (#351, opt-in): Sigil of Power, Rite of Restoration (client id SacredGroundPlayer) and Virtuous
Barrier.

Pure rules; `evaluation.gathered_buffs_score` turns them into axes of `score_held_buffs`. The numbers are the skills' own stats
(`catalog.held_buffs`).

Model choices (docs/specs/held-buffs.md, "Buffs that grow"):
1. A Sigil starts without a Stage. It gains one each time a share of the maximum Mana has been spent (0x27dc830), at most one a second and at
   most the client's maximum (less what a support takes off, at least 1: 0x27cd6a0), and keeps them until it ends. A support's minimum
   holds from the start. The player stands in it and makes the next one when it ends.
2. What a Sigil gives the damage is averaged over its Stages; what it gives the defences enters at the mean Stage.
3. The two Sigils have the same type of Limit (the stat `ONE`), so placing one removes the other: Sigil of Power stands when it raises the damage per
   second, else Rite of Restoration. A Rite in the build is made each time it can be, whatever that costs in damage:
   no rate weighs damage against survival, and a build that does not want it leaves it out.
4. Virtuous Barrier: a Mote of a random type comes every interval and is lost when the build already holds the most of that type; an enemy hit
   that is not evaded removes one held Mote, each as likely. The mean count of a type in the steady state enters the defences.
"""
from __future__ import annotations

from fractions import Fraction
from itertools import product
from math import exp, fsum, lgamma, log

SIGIL, RITE, BARRIER = "SigilOfPowerPlayer", "SacredGroundPlayer", "VirtuousBarrierPlayer"
PLACED = (SIGIL, RITE)  # without the client's Buff type
DURATION, STAGES, SPEND = "base_skill_effect_duration", "circle_of_power_max_stages", "base_circle_of_power_mana_%_spend_per_upgrade"
MOTES = "base_maximum_number_of_gemling_barrier_stacks"  # on the passive that grants the skill: the most Motes of each type
SKILL_READ = {
    SIGIL: (DURATION, STAGES, SPEND, "circle_of_power_spell_damage_+%_final_per_stage"),
    RITE: (DURATION, STAGES, SPEND, "circle_of_power_minimum_time_between_stage_increases_ms",
           "sacred_ground_armour_evasion_energy_shield_+%_final_per_stage", "sacred_ground_life_regeneration_for_allies_per_minute_per_stage"),
    BARRIER: ("base_active_skill_buff_stack_gain_frequency_ms", "gem_barrier_red_grants_maximum_life_+%",
              "gem_barrier_green_grants_physical_damage_reduction_rating_+%", "gem_barrier_green_grants_evasion_rating_+%",
              "gem_barrier_green_grants_energy_shield_delay_-%"),
}
ONE = "base_number_of_sigil_of_power_allowed"  # the Limit both Sigils share (keyword text Limit)
FEWER_STAGES, LEAST_STAGES = "skill_X_fewer_maximum_stages", "skill_X_minimum_stages"  # of a support
SIGIL_GAP_MS = 1000  # Sigil of Power states its second between two Stages in the text of a flag stat only
MOTES_MOST = 40  # the chain has (n + 1) ** 3 states


def stage_shares(lasts_s, step_s, most, least=0):
    """[(Stages, share of the Sigil's time)] when one more comes every `step_s` (choice 1). step_s None: none ever comes. least: the Stages
    it counts as having at any time, no more than `most`."""
    if lasts_s <= 0:
        return []
    least = max(min(least, most), 0)
    if step_s is None or most <= 0:
        return [(least, Fraction(1))]
    if step_s <= 0:
        raise ValueError("the time between two Stages must be positive")
    out, at = [], Fraction(0)
    for k in range(least, most + 1):
        end = lasts_s if k == most else min((k + 1) * step_s, lasts_s)
        if end > at:
            out.append((k, (end - at) / lasts_s))
        at = end
    return out


def mean_stages(shares):
    return sum((k * p for k, p in shares), Fraction(0))


def most_motes(base, percents):
    """The most Motes of each type (Strength, Dexterity, Intelligence): the passive's number and twice the attribute percents of the skill
    gems over 100, rounded half up (0x272df10, 0x272dfd0, 0x272e090). So a gem with one attribute adds 2 and one with two adds 1 of each, as
    the skill's text says. base 0: the build has no Motes."""
    if base <= 0:
        return (0, 0, 0)
    return tuple(base + int(Fraction(2 * sum(p[i] for p in percents), 100) + Fraction(1, 2)) for i in range(3))


def mean_motes(most, every_s, hits_per_s):
    """Mean Motes held of each type (choice 4). The chain is reversible, so its steady state has the closed form
    N! / (a! b! c!) x (gain rate of a type / hit rate) ^ N with N = a + b + c."""
    if every_s <= 0:
        raise ValueError("the client states no interval for the Motes")
    if max(most) > MOTES_MOST:
        raise ValueError(f"more than {MOTES_MOST} Motes of a type are not modeled")
    if hits_per_s <= 0 or not any(most):
        return tuple(Fraction(n) for n in most)
    ratio = -log(3 * float(every_s) * float(hits_per_s))
    states = list(product(*(range(n + 1) for n in most)))
    logs = [lgamma(sum(s) + 1) - sum(lgamma(n + 1) for n in s) + sum(s) * ratio for s in states]
    top = max(logs)
    weights = [exp(x - top) for x in logs]
    whole = fsum(weights)
    return tuple(Fraction(str(round(min(fsum(w * s[i] for w, s in zip(weights, states)) / whole, n), 9))) for i, n in enumerate(most))


# ---------------------------------------------------------------------------------------------------------------- coverage claims

GEMS = "the skill gems the build does not hold itself come from Scenario.skill_gems; scenario input declared"
STANDS = "the player stands in the Sigil; scenario input declared"
LEFT = {
    BARRIER: {**{f"gem_barrier_blue_grants_{p}_regeneration_rate_+%": f"scales the {p} regeneration, which only the leech model holds" for p in ("life", "mana")}},
    SIGIL: {"display_sigil_of_power_stage_gain_delay": "a flag: its text states the second between two Stages, which the model takes as a constant"},
    RITE: {"display_sigil_of_power_stage_gain_delay": "a flag beside the stat that holds the time between two Stages"},
}


def skill_claims(reader):
    """{effect id: {stat id: (status, reader, reason)}}."""
    out = {e: {s: ("modeled_declared", f"{reader}; {GEMS if e == BARRIER else STANDS}", "") for s in names}
           for e, names in SKILL_READ.items()}
    for e, stats in LEFT.items():
        out[e].update({s: ("missing", "", why) for s, why in stats.items()})
    return out
