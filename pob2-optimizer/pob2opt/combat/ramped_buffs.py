"""Buff skills that hold for a part of the time the player decides or the ground gives (#351): Demon Form, Leylines, Oaksworn Flame, Jagged
Edge, Bastion of Light, Feast of Flesh. See docs/specs/granted-buffs.md.

Client rules (texts, buff rows, executable 27491293):
* Demon Form: one Demonflame a second, at most ten (`FLAMES_MAX`, no maximum with `FLAMES_FREE`); each gives more Spell damage (0x26c1790) and takes Life every second. Its cooldown does not run while
  it holds; it ends at 1 Life, and on a skill that is not a Spell. The Cast Speed is an increase.
* Leylines: more damage (0x26b76a0) while on one, which takes Runic Ward per second (0x282c750) and lets none recover. Without Ward it goes, and
  is back after its respawn time.
* Oaksworn Flame: damage gained as Fire while on a path, which goes after its lifetime and is back after its respawn time.
* Jagged Edge: Physical damage of Melee Attacks per shard, one shard per Impale extracted, each for the duration, up to the maximum.
* Bastion of Light: charges while stationary (permyriad per second), then gives Life regeneration for its duration.
* Feast of Flesh: Life and Mana regeneration for its duration per corpse, up to a number of corpses a use.
"""
from __future__ import annotations

from fractions import Fraction

FLAMES_MAX, FLAMES_FREE = "max_demon_form_stacks", "demon_form_has_no_max_stacks"
SKILL_READ = {
    "DemonFormPlayer": ("demon_form_grants_cast_speed_+%", "demon_form_spell_damage_+%_final_per_stack", "demon_form_life_loss_per_minute_per_stack",
                        "demon_transformation_cooldown_does_not_tick"),
    "LeylinesPlayer": ("skill_leylines_damage_+%_final", "skill_leylines_ward_degeneration_per_minute", "skill_leylines_respawn_time_ms"),
    "OakswornFlamePlayer": ("skill_leylines_all_damage_%_to_gain_as_fire", "skill_leylines_lifetime_ms", "skill_leylines_respawn_time_ms"),
    "JaggedEdgePlayer": ("skill_buff_grants_jagged_edge_melee_attack_minimum_added_physical_damage",
                         "skill_buff_grants_jagged_edge_melee_attack_maximum_added_physical_damage", "skill_buff_grants_maximum_jagged_edges_+",
                         "skill_buff_grants_jagged_edge_base_buff_duration_ms"),
    "BastionOfLightPlayer": ("base_skill_buff_life_regeneration_rate_per_minute_to_apply", "base_bastion_of_light_buildup_permyriad_per_second",
                             "base_skill_effect_duration"),
    "FeastOfFleshPlayer": ("feast_of_flesh_recover_X_life_per_corpse_consumed", "feast_of_flesh_recover_X_mana_per_corpse_consumed",
                           "feast_of_flesh_number_of_corpses", "feast_of_flesh_recovery_duration"),
}


def flames(seconds, most):
    """(stack-seconds, mean stacks) of a form held for `seconds` whole seconds: none in the first, one more every second."""
    total = sum(min(k, most) for k in range(seconds))
    return total, Fraction(total, seconds) if seconds else Fraction(0)


def steps(first, last, unit, part):
    """`first` and what follows in whole `unit`s up to `last`, each step at least a `part` of the time where that is more than one unit."""
    out, x = [], Fraction(first)
    while x <= last:
        out.append(x)
        x += max(Fraction(int(x / part / unit)) * unit, unit)
    return out


LONGEST_USE = 10  # seconds a cast that starts in the fight may reach past its end


def demon_times(life, gain_per_s, loss_per_s, most, wait_s, use_s, window_s, speed, more, waits=True):
    """[(whole seconds held, seconds from one cast to the next)] worth casting, the one with the most damage per second first. life: what can be
    lost, all but 1; gain_per_s: Life recovered per second; loss_per_s: Life one Demonflame takes per second; wait_s: the cooldown, which starts when
    the form ends (waits) or begins; use_s: to cast it; speed, more: percent of a form and of one Demonflame. The Life never reaches the end within
    one form, and over the fight the forms take no more than the Life at its start and what comes back. The player casts on half seconds, so a
    shorter cooldown adds times and takes none away."""
    window = max(int(window_s), 1)
    budget = Fraction(life) / window + gain_per_s
    out, left, holds = [], Fraction(life), set(steps(1, window, 1, 10)) | {window}
    cycles = sorted({*steps(Fraction(1, 2), window + LONGEST_USE, Fraction(1, 2), 20), Fraction(window)})
    for t in range(1, window + 1):
        left = min(left - loss_per_s * min(t - 1, most) + gain_per_s, Fraction(life))
        if left < 0:
            break
        if t not in holds:
            continue
        taken, mean = flames(t, most)
        # one form of a fight that ends before the next is averaged over the fight, whatever is left of the cooldown
        least = min(t + use_s + (wait_s if waits else max(wait_s - t, Fraction(0))), max(t + use_s, Fraction(window)))
        gives = t * Fraction(100 + speed, 100) * (100 + more * mean) / 100 - t - use_s
        if gives > 0:
            out += [(gives / x, -t, x) for x in cycles
                    if x >= least and (x <= window or t + use_s > window) and loss_per_s * taken <= budget * x]
    return [(-t, x) for _, t, x in sorted(out, reverse=True)]


def ley_share(ward, regen_per_s, drain_per_s, respawn_s):
    """(share of time on a Leyline, seconds on one): the Ward the respawn time brings back, at most all of it, is spent on the next one."""
    if drain_per_s <= 0:
        return Fraction(1), None
    seconds = min(Fraction(ward), Fraction(regen_per_s) * respawn_s) / drain_per_s
    return (seconds / (seconds + respawn_s) if seconds else Fraction(0)), seconds


def bastion_share(buildup_permyriad, duration_s, stationary):
    """Share of time the Bastion buff holds: it charges while stationary, the buff running or not."""
    if buildup_permyriad <= 0 or not stationary:
        return Fraction(0)
    return min(Fraction(duration_s) * buildup_permyriad * Fraction(stationary) / 10000, Fraction(1))


READER = "ramped buffs (combat.ramped_buffs, standard mode, score_held_buffs)"
DECLARED = {"LeylinesPlayer": "that the player stands on a Leyline is a named default (Scenario.on_path)",
            "OakswornFlamePlayer": "that the player walks on a path is a named default (Scenario.on_path)",
            "JaggedEdgePlayer": "the Impales extracted per second are declared (Scenario.events)",
            "BastionOfLightPlayer": "that the player stands still is a named default (Scenario.stationary)",
            "FeastOfFleshPlayer": "the corpses per second are declared (Scenario.events)"}


DEMON_WHY = "the Life a form takes is spread evenly over the time from one form to the next"


def skill_claims():
    """{effect id: {stat id: (status, reader, reason)}} of the skills' own stats."""
    return {e: {s: (("modeled_declared", f"{READER}; {DECLARED[e]}", "") if e in DECLARED else ("partial", READER, DEMON_WHY)) for s in stats}
            for e, stats in SKILL_READ.items()}
