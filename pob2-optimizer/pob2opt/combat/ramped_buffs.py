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

import math
from fractions import Fraction

from .guard_buffs import PLAY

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


def flames(second, most):
    """Demonflames held in the `second` second of the form, counted from 0: none in the first, one more every second."""
    return min(second, most)


def steps(first, last, unit, part):
    """`first` and what follows in whole `unit`s up to `last`, each step at least a `part` of the time where that is more than one unit."""
    out, x = [], Fraction(first)
    while x <= last:
        out.append(x)
        x += max(Fraction(int(x / part / unit)) * unit, unit)
    return out


def demon_plans(wait_s, cast_s, window_s, waits=True):
    """[(whole seconds held, seconds from one cast to the next, uses in the fight)]: when the player can cast the form. wait_s: the cooldown, which
    starts when the form ends (waits) or begins. A second cast comes on a half second, so a shorter cooldown adds plans and takes none away."""
    window = max(int(window_s), 1)
    out = []
    for t in sorted({*steps(1, window, 1, 10), Fraction(window)}):
        out.append((int(t), Fraction(0), 1))
        least = t + cast_s + (wait_s if waits else max(wait_s - t - cast_s, Fraction(0)))
        for every in steps(Fraction(1, 2), window, Fraction(1, 2), 20):
            if every >= least:
                most = math.ceil(window / every)  # casts that begin in the fight
                out += [(int(t), every, n) for n in sorted({2, 3, most - 1, most}) if 2 <= n <= most]
    return out


def ley_spans(ward, regen_per_s, drain_per_s, respawn_s, window_s):
    """[(from, to)] on a Leyline: the Ward the build has when the fight begins, then what the respawn time brings back, at most all of it."""
    if ward <= 0:
        return []
    if drain_per_s <= 0:
        return [(Fraction(0), Fraction(window_s))]
    out, at, held = [], Fraction(0), Fraction(ward)
    while at < window_s and held > 0:
        out.append((at, at + held / drain_per_s))
        at = out[-1][1] + respawn_s
        held = min(Fraction(ward), Fraction(regen_per_s) * respawn_s)
    return out


def path_share(lifetime_s, respawn_s):
    """The share of the time a path is there. The fight can begin at any moment of its cycle, so this is the chance at every second of it."""
    return Fraction(lifetime_s) / (lifetime_s + respawn_s) if lifetime_s else Fraction(0)


def shard_spans(per_s, lasts_s, most, window_s):
    """[(from, to, shards)]: one shard every 1 / per_s seconds, each for its own time."""
    gap, edges = 1 / Fraction(per_s), {Fraction(0), Fraction(window_s)}
    if lasts_s >= most * gap:  # it reaches the maximum and stays there
        edges |= {n * gap for n in range(1, most + 1)}
    else:
        n = 1
        while n * gap < window_s:
            edges |= {n * gap, n * gap + lasts_s}
            n += 1
    edges = sorted(x for x in edges if x <= window_s)
    out = []
    for a, b in zip(edges, edges[1:]):
        held = min(math.floor(a / gap) - (math.floor((a - lasts_s) / gap) if a >= lasts_s else 0), most)
        if held > 0:
            out.append((a, b, held))
    return out


def bastion_every(buildup_permyriad, stationary):
    """Seconds to charge the Bastion while stationary for that share of the time, the buff running or not; None: never."""
    return 10000 / (Fraction(buildup_permyriad) * Fraction(stationary)) if buildup_permyriad > 0 and stationary else None


READER = "ramped buffs (combat.ramped_buffs, standard mode, score_held_buffs)"
DECLARED = {"LeylinesPlayer": "that the player stands on a Leyline is a named default (Scenario.on_path)",
            "OakswornFlamePlayer": "that the player walks on a path is a named default (Scenario.on_path)",
            "JaggedEdgePlayer": "the Impales extracted per second are declared (Scenario.events)",
            "BastionOfLightPlayer": "that the player stands still is a named default (Scenario.stationary)"}


FEAST_WHY = "the corpses per second are declared (Scenario.events), and two uses run side by side: their buff has the merge mode of Demonflame and the shards"


def skill_claims():
    """{effect id: {stat id: (status, reader, reason)}} of the skills' own stats."""
    out = {e: {s: (("modeled_declared", f"{READER}; {DECLARED[e]}", "") if e in DECLARED else ("modeled", READER, "")) for s in stats} for e, stats in SKILL_READ.items()}
    out["DemonFormPlayer"] = {s: ("partial", READER, PLAY) for s in SKILL_READ["DemonFormPlayer"]}
    out["FeastOfFleshPlayer"] = {s: ("partial", READER, FEAST_WHY) for s in SKILL_READ["FeastOfFleshPlayer"]}
    return out
