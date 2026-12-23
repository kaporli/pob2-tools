"""Buffs that grow while the player holds them (#351, opt-in): Sigil of Power, Rite of Restoration (client id SacredGroundPlayer) and Virtuous
Barrier.

Pure rules; `evaluation.gathered_buffs_score` turns them into axes of `score_held_buffs`. The numbers are the skills' own stats
(`catalog.held_buffs`).

Model choices (docs/specs/held-buffs.md, "Buffs that grow"):
1. A Sigil starts without a Stage. It gains one each time a share of the maximum Mana has been spent (0x27dc830), at most one a second and at
   most the client's maximum (0x27cd6a0), and keeps them until it ends. The player stands in it and makes the next one when it ends.
2. What a Sigil gives the damage is averaged over its Stages; what it gives the defences enters at the mean Stage.
3. Rite of Restoration raises no damage, so its use only costs some: the player makes it when the build does not survive the fight without it and
   lasts longer with it.
4. Virtuous Barrier: a Mote of a random type comes every interval and is lost when the build already holds the most of that type; an enemy hit
   that is not evaded removes one held Mote, each as likely. The mean count of a type in the steady state enters the defences.
"""
from __future__ import annotations

from fractions import Fraction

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
SIGIL_GAP_MS = 1000  # Sigil of Power states its second between two Stages in the text of a flag stat only
MOTES_MOST = 8  # the chain has (n + 1) ** 3 states


def stage_shares(lasts_s, step_s, most):
    """[(Stages, share of the Sigil's time)] when one more comes every `step_s` (choice 1). step_s None: none ever comes."""
    if lasts_s <= 0:
        return []
    if step_s is None or most <= 0:
        return [(0, Fraction(1))]
    if step_s <= 0:
        raise ValueError("the time between two Stages must be positive")
    out, at = [], Fraction(0)
    for k in range(most + 1):
        end = lasts_s if k == most else min(at + step_s, lasts_s)
        if end > at:
            out.append((k, (end - at) / lasts_s))
        at = end
    return out


def mean_stages(shares):
    return sum((k * p for k, p in shares), Fraction(0))


def mean_motes(most, every_s, hits_per_s):
    """Mean Motes held of one type (choice 4): the steady state of the chain over the three counts."""
    if most <= 0:
        return Fraction(0)
    if every_s <= 0:
        raise ValueError("the client states no interval for the Motes")
    if most > MOTES_MOST:
        raise ValueError(f"more than {MOTES_MOST} Motes of a type are not modeled")
    if hits_per_s <= 0:
        return Fraction(most)
    gain = float(1 / (1 + Fraction(hits_per_s) * Fraction(every_s)))  # the chance that the next event is a Mote and not a hit
    # by total and symmetry: only the sorted counts matter, which leaves few states
    states = [(a, b, c) for a in range(most + 1) for b in range(a, most + 1) for c in range(b, most + 1)]
    index, moves = {s: i for i, s in enumerate(states)}, []
    for s in states:
        row, held = {}, sum(s)
        for i in range(3):
            up = tuple(sorted((*s[:i], min(s[i] + 1, most), *s[i + 1:])))
            row[index[up]] = row.get(index[up], 0.0) + gain / 3
            if held:
                down = tuple(sorted((*s[:i], max(s[i] - 1, 0), *s[i + 1:])))
                row[index[down]] = row.get(index[down], 0.0) + (1 - gain) * s[i] / held
        if not held:
            row[index[s]] = row.get(index[s], 0.0) + 1 - gain
        moves.append(row)
    n = len(states)  # solve p = p P with the sum of p at 1
    rows = [[moves[j].get(i, 0.0) - (i == j) for j in range(n)] + [0.0] for i in range(n - 1)] + [[1.0] * (n + 1)]
    for i in range(n):
        p = max(range(i, n), key=lambda k: abs(rows[k][i]))
        rows[i], rows[p] = rows[p], rows[i]
        for k in range(n):
            if k != i and rows[k][i]:
                f = rows[k][i] / rows[i][i]
                rows[k] = [x - f * y for x, y in zip(rows[k], rows[i])]
    mean = sum(sum(s) * rows[i][n] / rows[i][i] for i, s in enumerate(states)) / 3
    return Fraction(str(round(min(max(mean, 0.0), most), 9)))


# ---------------------------------------------------------------------------------------------------------------- coverage claims

FEWER = "the most Motes of a type leave out what the attributes of the socketed gems add: a lower bound"
STANDS = "the player stands in the Sigil; scenario input declared"
LEFT = {
    BARRIER: {**{f"gem_barrier_blue_grants_{p}_regeneration_rate_+%": f"scales the {p} regeneration, which only the leech model holds" for p in ("life", "mana")}},
    SIGIL: {"display_sigil_of_power_stage_gain_delay": "a flag: its text states the second between two Stages, which the model takes as a constant"},
    RITE: {"display_sigil_of_power_stage_gain_delay": "a flag beside the stat that holds the time between two Stages"},
}


def skill_claims(reader):
    """{effect id: {stat id: (status, reader, reason)}}."""
    out = {e: {s: ("partial", reader, FEWER) if e == BARRIER else ("modeled_declared", f"{reader}; {STANDS}", "") for s in names}
           for e, names in SKILL_READ.items()}
    for e, stats in LEFT.items():
        out[e].update({s: ("missing", "", why) for s, why in stats.items()})
    return out
