"""The own stats of a minion's monster in its survival (#330): what the monster has by itself, the modifiers a captured rare monster keeps, and
the equipment of a companion that has some. `evaluation.minion_score` adds them to the parent's modifiers for the pools and the recovery
of the minion; `minion_reach` asks `refusal` for every monster a skill can have, so the coverage claims follow what the score does.

Rules, all read in the client (docs/specs/minion-score.md): maximum life 0x26440a0 and 0x26452d0, attribute bonus 0x281da90, armour and evasion
ratios 0x282b440 and 0x282b0f0, damage taken 0x276fb00, block 0x263a070, 0x263c8c0 and 0x27c8aa0, tankiness 0x28278f0 and 0x2639ea0."""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from . import incoming
from .modifiers import rnd

ELEMENTS = ("fire", "cold", "lightning")
STRENGTH_LIFE = 2  # life per point of strength (0x281da90)
BLOCK_CAP = 50  # object_inherent_base_maximum_block_%_from_ot of every monster (Metadata/Monsters/Monster.ot)
TANKINESS = "combined_life_+%_instead_applies_%_to_monster_difficulty_tankiness_+%"
TOTEM_LIFE = "display_modifiers_to_totem_life_effect_these_minions"
LEVEL_OF_PLAYER, LEVEL = "mercenary_companion_level_equals_player_level_minus_1", "mercenary_companion_level"
# Stats of the skill that say something about the minion's life or level. Each is read by `evaluation.minion_score`.
SKILL_STATS = {TANKINESS: "tankiness", TOTEM_LIFE: "totem_life", LEVEL_OF_PLAYER: "level", LEVEL: "level", "base_strength": "life_base",
               "additional_all_attributes": "life_base"}
TOTEM_LIFE_STATS = {"totem_life_+%": "life_inc", "support_totem_life_+%_final": "life_final"}  # as `combat.deployables` reads them for a totem
READS = {
    "base_maximum_life": ("life_base",), "maximum_life_+%": ("life_inc",), "base_strength": ("strength",), "additional_strength": ("strength",),
    "additional_all_attributes": ("strength",), "base_maximum_life_is_one": ("life_is_one",), "unaffected_by_life_modifiers": ("life_fixed",),
    "base_maximum_life_%_to_gain_as_total_energy_shield": ("es_from_life",), "base_maximum_energy_shield": ("es_flat",),
    # recharge is not modeled, so a shield that starts empty stays empty
    "start_at_zero_energy_shield": ("no_es",), "no_energy_shield": ("no_es",),
    "armour_evasion_energy_shield_are_zero": ("no_es", "no_armour", "no_evasion"), "no_physical_damage_reduction_rating": ("no_armour",),
    "base_cannot_evade": ("no_evasion",), "base_physical_damage_reduction_rating": ("armour_flat",), "base_evasion_rating": ("evasion_own",),
    "monster_additional_strength_ratio_%_for_armour": ("armour_ratio",), "monster_additional_dexterity_ratio_%_for_evasion": ("evasion_ratio",),
    "base_resist_all_elements_%": ("resist_elemental",), "base_chaos_damage_resistance_%": ("resist_chaos",),
    **{f"base_{e}_damage_resistance_%": (f"resist_{e}",) for e in ELEMENTS}, **{f"base_maximum_{e}_damage_resistance_%": (f"max_resist_{e}",) for e in ELEMENTS},
    "base_damage_taken_+%": ("taken_inc",), "monster_inherent_damage_taken_+%_final": ("taken_final",), "additional_physical_damage_reduction_%": ("reduction",),
    "monster_base_block_%": ("block",), "additional_block_%": ("block",), "additional_maximum_block_%": ("block_max",), "base_block_%_damage_taken": ("block_taken",),
    "life_regeneration_rate_per_minute_%": ("regen_pct_minute",), "cannot_recover_life": ("no_recovery",), "cannot_die": ("cannot_die",),
    "base_cannot_be_damaged": ("cannot_be_damaged",), "base_self_critical_strike_multiplier_-%": ("crit_taken_less",),
}
FLAGS = frozenset({"life_is_one", "life_fixed", "no_es", "no_armour", "no_evasion", "no_recovery", "cannot_die", "cannot_be_damaged"})
# Recovery or protection the score leaves out: the real minion lasts longer. Named in the notes.
LEFT_OUT = {
    "base_life_leech_from_physical_attack_damage_permyriad": "leech", "base_life_leech_from_physical_attack_damage_permyriad_vs_bleeding_enemies": "leech",
    "base_chaos_damage_does_not_damage_energy_shield_extra_hard": "chaos damage against Energy Shield",
}


def refusal(own):
    """Why the survival of a monster with these own stats is not scored, or ""."""
    unknown = sorted(st for st, _ in own if st not in READS and st not in LEFT_OUT)
    return "its own stat is not read: " + ", ".join(unknown) if unknown else ""


def add(m, rows):
    """The parent's modifiers `m` (`minion_mods.Mods`) with the minion's own (stat, value) rows, for its pools and recovery only."""
    sums, lists = dict(m.sums), {k: list(v) for k, v in m.lists.items()}
    for stat, value in rows:
        for field in READS.get(stat, ()):
            if type(value) is not int:
                raise ValueError(f"{stat}: {value!r} is not a whole number")
            if field == "taken_final":
                lists.setdefault(field, []).append(value)
            elif field in FLAGS:
                sums[field] = max(sums.get(field, 0), int(bool(value)))
            else:
                sums[field] = sums.get(field, 0) + value
    sums["life_base"] = sums.get("life_base", 0) + STRENGTH_LIFE * sums.pop("strength", 0)
    return replace(m, sums=sums, lists=lists)


def totem_life(m, rows):
    """`m` with the build's totem life rows (source, stat, value), for a minion the client's text gives them to."""
    found = [(src, st, v) for src, st, v in rows if st in TOTEM_LIFE_STATS]
    increased = sum(v for _, st, v in found if TOTEM_LIFE_STATS[st] == "life_inc")
    finals = [v for _, st, v in found if TOTEM_LIFE_STATS[st] == "life_final"]
    return replace(m, sums={**m.sums, "life_inc": m.get("life_inc") + increased},
                   lists={**m.lists, "life_final": list(m.lists.get("life_final", ())) + finals}, consumed=m.consumed + tuple(found))


def tankiness(increased_life, share):
    """Percent of the damage taken when `share` percent of the increased life makes the minion tankier instead of adding life."""
    more = int(rnd(Fraction(increased_life * share, 100)))
    return Fraction(100 * 100, 100 + more) if more > 0 else Fraction(100 - more)


def taken(m, share=0):
    """The minion's damage taken as a multiplier: the finals and the tankiness, rounded together to a whole percent, times the increases."""
    total = Fraction(100)
    for x in m.lists.get("taken_final", ()):
        total = total * (100 + x) / 100
    if share:
        total = total * tankiness(m.get("life_inc"), share) / 100
    return Fraction(max(int(rnd(total)), 0), 100) * Fraction(max(100 + m.get("taken_inc"), 0), 100)


def block(m):
    """`incoming.MitigatedDefences` fields of the minion's block; {} without one."""
    chance = min(m.get("block"), BLOCK_CAP + m.get("block_max"))
    if chance <= 0:
        return {}
    return {"block": tuple((s, chance) for s in incoming.BLOCK_SOURCES), "block_effect": min(max(100 - m.get("block_taken"), 0), 100)}


def on_minion(m, hit):
    """The enemy's hit on a minion that takes less extra damage from critical hits."""
    less = m.get("crit_taken_less")
    return replace(hit, crit_bonus=hit.crit_bonus * max(100 - less, 0) / 100) if less and hit.crit_bonus else hit
