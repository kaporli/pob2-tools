"""Unique and radius jewels in the score (#380, opt-in: `from_client(hashes={"jewels": ..., "unique_jewels": ...})`).

`apply` turns the build's jewels into a changed passive index: every passive in a jewel's radius gets its new stats, and the
stats a jewel gives land on the socket it sits in. Every reader of the allocated passives then sees them, so a stat scores on
a jewel exactly where it scores on a passive. The rules are read in the executable (build 27491293; RVAs next to each one).

Order (RVA 0x22bc990, then 0x22bce20): first every jewel changes the passives in its radius, always from the passive's
original stats; then every jewel counts the changed passives in its radius.
"""
from __future__ import annotations

import copy
import inspect
import struct
from dataclasses import dataclass, field, replace
from functools import wraps

from ..catalog import jewels as jewel_catalog, passives as passive_catalog
from ..catalog.unique_jewels import NOTABLE, SMALL

SUFFIX = "+unique-jewels"
ANY_ATTRIBUTE = "display_passive_attribute_text"
BASE_RADIUS, RING, INNER_GAP = ("local_jewel_effect_base_radius", "local_jewel_variable_ring_radius_value",
                                "local_jewel_minimum_radius_difference")
DISCONNECTED = "local_unique_jewel_nearby_disconnected_passives_can_be_allocated"
AROUND_KEYSTONE = "local_unique_jewel_disconnected_passives_can_be_allocated_around_keystone_hash"
VOICES, STACKS = "unique_jewel_grants_x_voices_jewel_sockets", "number_of_stackable_unique_jewels"
NO_UNIQUE = "phylactery_can_only_contain_non_unique_jewel"  # on a socket's own passive (0xb15880)
SKILL, SKILL_LEVEL = "unique_jewel_specific_skill_level_+_skill", "unique_jewel_specific_skill_level_+_level"
NOTABLES = tuple(f"unique_jewel_grants_notable_hash_{n}" for n in (1, 2, 3))
RADIUS_INCREASE = "ascendancy_non_unique_jewel_radius_+%"
TO_MINIONS, MINIONS_MARK = "local_unique_jewel_passives_in_radius_applied_to_minions_instead", "passive_applies_to_minions"
CONQUERED, CONQUEROR, REVISION = (f"local_unique_jewel_alternate_tree_{k}" for k in ("version", "keystone", "internal_revision"))
# The random generator of a conquered passive takes the passive's id and the second of these (RVA 0x22cf25f, 0x22c8e23). Its roll is
# 0 in Mods, so the value comes from the server. The seed in the jewel's text only has readers for that text (RVA 0x9ae894).
SEED, HIDDEN_SEED = "local_unique_jewel_alternate_tree_seed", "local_unique_jewel_break_timeless_jewel_calculators"
TIMELESS = "local_is_alternate_tree_jewel"
# Stats whose value is a client row or graph id the item rolls: Mods lists 0..0 for them.
FREE_VALUE = frozenset(NOTABLES) | {AROUND_KEYSTONE, SKILL}
ADORNED = {"Magic": "local_unique_jewel_passive_jewel_socket_mod_effect_+%_with_corrupted_magic_jewel_socketed",
           "Rare": "local_unique_jewel_passive_jewel_socket_mod_effect_+%_with_corrupted_rare_jewel_socketed"}
STARTS = {f"local_jewel_can_allocate_passives_from_{k}_start": attrs for k, attrs in (
    ("str", ("Str",)), ("dex", ("Dex",)), ("int", ("Int",)), ("strdex", ("Str", "Dex")), ("strint", ("Str", "Int")),
    ("dexint", ("Dex", "Int")))}

# Attribute stats: the attributes each one gives (RVA 0x22c5580 and 0x22c7568).
_ATTR = {"base_strength": ("Str",), "base_dexterity": ("Dex",), "base_intelligence": ("Int",),
         "base_strength_and_dexterity": ("Str", "Dex"), "base_strength_and_intelligence": ("Str", "Int"),
         "base_dexterity_and_intelligence": ("Dex", "Int")}
_ATTR_STAT = {frozenset(v): k for k, v in _ATTR.items()}
ATTRIBUTE_SWAPS = {f"local_jewel_nearby_passives_{a}_to_{b}": (a.capitalize(), b.capitalize())
                   for a in ("str", "dex", "int") for b in ("str", "dex", "int") if a != b}


def _pairs(table):
    return tuple((src, dst, mult) for (dst, mult), srcs in table.items() for src in srcs.split())


# guard stat: (from, to, multiplier). The passive loses the first stat and gains the second.
TRANSFORMS = {
    # RVA 0x22bf535 to 0x22c28e3. The client maps sword accuracy to the bow critical damage bonus.
    "local_unique_jewel_melee_applies_to_bow": _pairs({
        ("bow_damage_+%", 1): "melee_damage_+% axe_damage_+% claw_damage_+% dagger_damage_+% mace_damage_+% quarterstaff_damage_+% "
                              "sword_damage_+%",
        ("physical_bow_damage_+%", 1): "melee_physical_damage_+% one_handed_melee_physical_damage_+% two_handed_melee_physical_damage_+% "
                                       "physical_axe_damage_+% physical_claw_damage_+% physical_dagger_damage_+% physical_mace_damage_+% "
                                       "physical_staff_damage_+% physical_sword_damage_+%",
        ("bow_physical_damage_+%_while_holding_shield", 1): "melee_physical_damage_+%_while_holding_shield",
        ("bow_attack_speed_+%", 1): "melee_attack_speed_+% one_handed_melee_attack_speed_+% two_handed_melee_attack_speed_+% "
                                    "axe_attack_speed_+% claw_attack_speed_+% dagger_attack_speed_+% mace_attack_speed_+% "
                                    "quarterstaff_attack_speed_+% sword_attack_speed_+%",
        ("display_bow_range_+", 1): "melee_range_+ melee_range_+_with_sword",
        ("bleed_on_bow_attack_chance_%", 1): "bleed_on_melee_attack_chance_%",
        ("bow_critical_strike_chance_+%", 1): "melee_critical_strike_chance_+% one_handed_melee_critical_strike_chance_+% "
                                              "two_handed_melee_critical_strike_chance_+% axe_critical_strike_chance_+% "
                                              "claw_critical_strike_chance_+% dagger_critical_strike_chance_+% "
                                              "mace_critical_strike_chance_+% quarterstaff_critical_strike_chance_+% "
                                              "sword_critical_strike_chance_+%",
        ("bow_critical_strike_multiplier_+", 1): "melee_weapon_critical_strike_multiplier_+ two_handed_melee_critical_strike_multiplier_+ "
                                                 "axe_critical_strike_multiplier_+ claw_critical_strike_multiplier_+ "
                                                 "critical_strike_multiplier_with_dagger_+ mace_critical_strike_multiplier_+ "
                                                 "quarterstaff_critical_strike_multiplier_+ sword_accuracy_rating_+% "
                                                 "sword_critical_strike_multiplier_+",
        ("chance_to_gain_endurance_charge_on_bow_crit_%", 1): "chance_to_gain_endurance_charge_on_melee_crit_%",
        ("bow_accuracy_rating_+%", 1): "melee_accuracy_rating_+% one_handed_melee_accuracy_rating_+% two_handed_melee_accuracy_rating_+% "
                                       "axe_accuracy_rating_+% claw_accuracy_rating_+% dagger_accuracy_rating_+% mace_accuracy_rating_+% "
                                       "quarterstaff_accuracy_rating_+%",
        ("bow_stun_duration_+%", 1): "two_handed_melee_stun_duration_+% staff_stun_duration_+%",
        ("bow_accuracy_rating", 1): "axe_accuracy_rating mace_accuracy_rating staff_accuracy_rating sword_accuracy_rating",
        ("bow_steal_power_frenzy_endurance_charges_on_hit_%", 1): "claw_steal_power_frenzy_endurance_charges_on_hit_%",
        ("poison_on_critical_strike_with_bow", 1): "poison_on_critical_strike_with_dagger",
        ("chance_to_poison_on_critical_strike_with_bow_%", 1): "chance_to_poison_on_critical_strike_with_dagger_%",
        ("bow_elemental_damage_+%", 1): "mace_elemental_damage_+% staff_elemental_damage_+%",
        ("bow_stun_threshold_reduction_+%", 1): "while_using_mace_stun_threshold_reduction_+%",
        ("knockback_on_crit_with_bow", 1): "knockback_on_crit_with_quarterstaff",
        ("with_bow_additional_block_%", 1): "staff_block_%",
        ("global_critical_strike_chance_+%_while_holding_bow", 1): "global_critical_strike_chance_+%_while_holding_staff",
        ("global_critical_strike_multiplier_+_while_holding_bow", 1): "global_critical_strike_multiplier_+_while_holding_staff",
        ("spell_bow_damage_+%", 1): "spell_staff_damage_+%",
        ("area_of_effect_+%_while_wielding_bow", 1): "area_of_effect_+%_while_wielding_staff",
        ("cast_speed_+%_while_holding_bow", 1): "cast_speed_+%_while_holding_staff"}),
    # RVA 0x22c28f1, 0x22c2ada, 0x22c2cc3.
    "local_unique_jewel_cold_and_lightning_resistance_to_melee_damage": _pairs({
        ("melee_damage_+%", 1): "base_cold_damage_resistance_% base_lightning_damage_resistance_%"}),
    "local_unique_jewel_fire_and_lightning_resistance_to_projectile_attack_damage": _pairs({
        ("projectile_attack_damage_+%", 1): "base_fire_damage_resistance_% base_lightning_damage_resistance_%"}),
    "local_unique_jewel_fire_and_cold_resistance_to_spell_damage": _pairs({
        ("spell_damage_+%", 1): "base_fire_damage_resistance_% base_cold_damage_resistance_%"}),
    # RVA 0x22c3997, 0x22c3b88, 0x22c3e58.
    "local_unique_jewel_energy_shield_increases_applies_to_armour_doubled": _pairs({
        ("physical_damage_reduction_rating_+%", 2): "maximum_energy_shield_+%",
        ("shield_physical_damage_reduction_rating_+%", 2): "shield_maximum_energy_shield_+%"}),
    "local_unique_jewel_life_increases_applies_to_energy_shield": _pairs({
        ("maximum_energy_shield_+%", 1): "maximum_life_+%", ("totem_energy_shield_+%", 1): "totem_life_+%",
        ("minion_maximum_energy_shield_+%", 1): "minion_maximum_life_+%"}),
    "local_unique_jewel_life_increases_applies_to_mana_doubled": _pairs({
        ("maximum_mana_+%", 2): "maximum_life_+%", ("totem_mana_+%", 2): "totem_life_+%",
        ("minion_maximum_mana_+%", 2): "minion_maximum_life_+%", ("golem_maximum_mana_+%", 2): "golem_maximum_life_+%"}),
    # RVA 0x22c5bd0.
    "local_unique_jewel_damage_increases_applies_to_fire_damage": _pairs({
        **{(f"fire_{w}_damage_+%", 1): f"physical_{w}_damage_+%" for w in ("sword", "claw", "dagger", "bow", "axe", "staff")},
        ("fire_wand_damage_+%", 1): "physical_wand_damage_+% wand_elemental_damage_+%",
        ("fire_mace_damage_+%", 1): "physical_mace_damage_+% mace_elemental_damage_+%",
        ("fire_attack_damage_+%", 1): "physical_attack_damage_+%",
        ("fire_attack_damage_+%_while_holding_a_shield", 1): "physical_attack_damage_+%_while_holding_a_shield",
        ("weapon_fire_damage_+%", 1): "weapon_lightning_damage_+% weapon_elemental_damage_+% weapon_cold_damage_+%",
        ("two_handed_melee_fire_damage_+%", 1): "two_handed_melee_physical_damage_+%",
        ("one_handed_melee_fire_damage_+%", 1): "one_handed_melee_physical_damage_+%",
        ("melee_fire_damage_+%", 1): "melee_physical_damage_+%", ("spell_fire_damage_+%", 1): "spell_elemental_damage_+%",
        ("melee_fire_damage_+%_while_holding_shield", 1): "melee_physical_damage_+%_while_holding_shield",
        ("fire_damage_while_dual_wielding_+%", 1): "physical_damage_while_dual_wielding_+%",
        ("fire_damage_over_time_+%", 1): "physical_damage_over_time_+%",
        ("fire_damage_+%", 1): "lightning_damage_+% physical_damage_+% cold_damage_+% elemental_damage_+% chaos_damage_+%",
        ("fire_damage_with_attack_skills_+%", 1): " ".join(f"{t}_damage_with_attack_skills_+%" for t in (
            "physical", "elemental", "cold", "lightning", "chaos"))}),
    # RVA 0x22c424c, 0x22c49d7.
    "local_unique_jewel_physical_damage_increases_applies_to_cold_damage": _pairs({
        **{(f"cold_{w}_damage_+%", 1): f"physical_{w}_damage_+%" for w in (
            "sword", "claw", "dagger", "bow", "axe", "staff", "wand", "mace", "attack")},
        ("cold_attack_damage_+%_while_holding_a_shield", 1): "physical_attack_damage_+%_while_holding_a_shield",
        ("two_handed_melee_cold_damage_+%", 1): "two_handed_melee_physical_damage_+%",
        ("one_handed_melee_cold_damage_+%", 1): "one_handed_melee_physical_damage_+%",
        ("melee_cold_damage_+%", 1): "melee_physical_damage_+%",
        ("melee_cold_damage_+%_while_holding_shield", 1): "melee_physical_damage_+%_while_holding_shield",
        ("melee_cold_damage_+%_while_fortify_is_active", 1): "melee_physical_damage_+%_while_fortify_is_active",
        ("cold_damage_while_dual_wielding_+%", 1): "physical_damage_while_dual_wielding_+%",
        ("cold_damage_over_time_+%", 1): "physical_damage_over_time_+%", ("cold_damage_+%", 1): "physical_damage_+%",
        ("cold_damage_with_attack_skills_+%", 1): "physical_damage_with_attack_skills_+%"}),
    "local_unique_jewel_cold_damage_increases_applies_to_physical_damage": _pairs({
        ("weapon_physical_damage_+%", 1): "weapon_cold_damage_+%", ("physical_damage_+%", 1): "cold_damage_+%",
        ("physical_damage_with_attack_skills_+%", 1): "cold_damage_with_attack_skills_+%"}),
}
# guard stat: (read stat, added stat). The passive keeps the read stat. The block one adds the guard's percent of it (RVA 0x22c2ebe),
# the others are flags and add all of it (RVA 0x22c34ed).
SCALED = "local_unique_jewel_fire_resistance_also_grants_block_chance_scaled_%"
_ALL_RES, _SHIELD_RES = "base_resist_all_elements_%", "resist_all_elements_+%_while_holding_shield"
ALSO = {
    SCALED: (
        ("base_fire_damage_resistance_%", "monster_base_block_%"), (_ALL_RES, "monster_base_block_%"),
        (_SHIELD_RES, "block_chance_%_while_holding_shield")),
    "local_unique_jewel_fire_resistance_also_grants_endurance_charge_on_kill_chance": (
        ("base_fire_damage_resistance_%", "endurance_charge_on_kill_%"), (_ALL_RES, "endurance_charge_on_kill_%"),
        (_SHIELD_RES, "endurance_charge_on_kill_percent_chance_while_holding_shield")),
    "local_unique_jewel_cold_resistance_also_grants_frenzy_charge_on_kill_chance": (
        ("base_cold_damage_resistance_%", "add_frenzy_charge_on_kill_%_chance"), (_ALL_RES, "add_frenzy_charge_on_kill_%_chance"),
        (_SHIELD_RES, "frenzy_charge_on_kill_percent_chance_while_holding_shield")),
    "local_unique_jewel_lightning_resistance_also_grants_power_charge_on_kill_chance": (
        ("base_lightning_damage_resistance_%", "add_power_charge_on_kill_%_chance"), (_ALL_RES, "add_power_charge_on_kill_%_chance"),
        (_SHIELD_RES, "power_charge_on_kill_percent_chance_while_holding_shield")),
}
EFFECT_ANY = "local_unique_jewel_non_keystone_passive_in_radius_effect_+%"
EFFECT_KIND = {"small": "local_jewel_small_passive_in_radius_effect_+%", "notable": "local_jewel_notable_passive_in_radius_effect_+%"}
EFFECT_BOTH = "local_jewel_small_and_notable_passive_in_radius_effect_+%"
NOTHING_SMALL = "local_jewel_allocated_non_notable_passives_in_radius_grant_nothing"
# The executable has no reader of this one and no client table names it but Mods and ModType: the rule is its stat description.
NOTHING_NOTABLE = "local_unique_jewel_notable_passive_in_radius_does_nothing"
COPY = "local_jewel_copy_stats_from_unallocated_non_notable_passives_in_radius"
UNARMED_SPEED = "local_unique_jewel_skills_in_radius_grant_%_unarmed_melee_attack_speed"
# guard stat: (granted stat, sign); the notable's own stats are removed (RVA 0x22c515d).
INSTEAD = {
    "local_unique_jewel_notable_passives_in_radius_instead_grant_minion_damage_taken_+%": ("minion_damage_taken_+%", 1),
    "local_unique_jewel_notable_passives_in_radius_instead_grant_minion_movement_speed_+%": ("minion_movement_speed_+%", 1),
    "local_unique_jewel_notable_passives_in_radius_instead_grant_mana_cost_+%": ("base_mana_cost_-%", -1),
    "local_unique_jewel_notable_passives_in_radius_instead_grant_spell_damage_+%": ("spell_damage_+%", 1),
}
# Per attribute from allocated or unallocated passives in radius: guard stat -> (attribute, allocated, rule, stat given).
# "per X": attribute // value. "per 10": value * attribute // 10. "tens": value * (attribute // 10). RVA 0x22c82e8 to 0x22c8800.
LIGHTNING = "attack_maximum_added_lightning_damage"
PER_ATTRIBUTE = {
    "local_unique_jewel_chaos_damage_+%_per_10_int_in_radius": ("Int", True, "per 10", "chaos_damage_+%"),
    "local_unique_jewel_evasion_rating_+%_per_X_dex_in_radius": ("Dex", True, "per X", "evasion_rating_+%"),
    "local_unique_jewel_claw_physical_damage_+%_per_X_dex_in_radius": ("Dex", True, "per X", "physical_claw_damage_+%"),
    "local_unique_jewel_one_additional_maximum_lightning_damage_per_X_dex": ("Dex", True, "per X", LIGHTNING),
    "local_unique_jewel_additional_life_per_X_int_in_radius": ("Int", True, "per X", "base_maximum_life"),
    "local_unique_jewel_totem_life_+X%_per_10_str_in_radius": ("Str", True, "tens", "totem_life_+%"),
    "local_unique_jewel_unarmed_damage_+%_per_X_dex_in_radius": ("Dex", True, "per X", "unarmed_melee_physical_damage_+%"),
}
# With at least 40 of the summed attributes from every passive in radius, allocated or not: guard stat -> (attributes, stat given).
# RVA 0x22c774a to 0x22c82e8 (the texts and ids that say 50 use 40 too).
THRESHOLD = 40
THRESHOLDS = {
    "local_unique_jewel_ground_slam_angle_+%_with_50_str_in_radius": (("Str",), "ground_slam_angle_+%"),
    "local_unique_jewel_ground_slam_chance_to_gain_endurance_charge_%_on_stun_with_50_str_in_radius":
        (("Str",), "ground_slam_chance_to_gain_endurance_charge_%_on_stun"),
    "local_jewel_disable_combust_with_40_strength_in_radius": (("Str",), "combust_is_disabled"),
    "local_unique_jewel_with_50_int_in_radius_summon_X_melee_skeletons_as_mage_skeletons":
        (("Int",), "number_of_melee_skeletons_to_summon_as_mage_skeletons"),
    "local_unique_jewel_spectres_gain_soul_eater_on_kill_%_chance_with_50_int_in_radius":
        (("Int",), "spectres_gain_soul_eater_for_20_seconds_on_kill_%_chance"),
    "local_unique_jewel_elemental_hit_cannot_roll_fire_damage_with_40_int_+_dex_in_radius":
        (("Int", "Dex"), "elemental_hit_cannot_roll_fire_damage"),
    "local_unique_jewel_elemental_hit_50%_less_fire_damage_per_40_int_and_dex": (("Int", "Dex"), "elemental_hit_deals_50%_less_fire_damage"),
    "local_unique_jewel_elemental_hit_cannot_roll_cold_damage_with_40_int_+_str_in_radius":
        (("Str", "Int"), "elemental_hit_cannot_roll_cold_damage"),
    "local_unique_jewel_elemental_hit_50%_less_cold_damage_per_40_str_and_int": (("Str", "Int"), "elemental_hit_deals_50%_less_cold_damage"),
    "local_unique_jewel_elemental_hit_cannot_roll_lightning_damage_with_40_dex_+_str_in_radius":
        (("Dex", "Str"), "elemental_hit_cannot_roll_lightning_damage"),
    "local_unique_jewel_elemental_hit_50%_less_lightning_damage_per_40_str_and_dex":
        (("Str", "Dex"), "elemental_hit_deals_50%_less_lightning_damage"),
}
# Every stat the rules can put on a passive or a socket: the snapshot captures their text.
STATS = frozenset({d for t in TRANSFORMS.values() for _, d, _ in t} | {d for t in ALSO.values() for _, d in t} | set(_ATTR)
                  | {d for d, _ in INSTEAD.values()} | {r[3] for r in PER_ATTRIBUTE.values()} | {d for _, d in THRESHOLDS.values()}
                  | {"unarmed_melee_attack_speed_+%", "all_skill_gem_level_+", MINIONS_MARK})
# Local stats the rules read; any other local stat stays on the socket and is refused by the stat lexicon.
READ = (frozenset(TRANSFORMS) | set(ALSO) | set(ATTRIBUTE_SWAPS) | set(INSTEAD) | set(PER_ATTRIBUTE) | set(THRESHOLDS) | set(STARTS)
        | set(EFFECT_KIND.values()) | set(ADORNED.values()) | set(NOTABLES)
        | {BASE_RADIUS, RING, INNER_GAP, DISCONNECTED, AROUND_KEYSTONE, VOICES, STACKS, SKILL, SKILL_LEVEL, TO_MINIONS, EFFECT_ANY,
           EFFECT_BOTH, NOTHING_SMALL, NOTHING_NOTABLE, COPY, UNARMED_SPEED, CONQUERED, CONQUEROR, REVISION, SEED, HIDDEN_SEED,
           TIMELESS})


def _f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def _trunc(n, d):
    """n / d toward zero, exact."""
    return abs(n) // d * (1 if n >= 0 else -1)


def scaled(value, percent):
    """A passive's stat value under an effect percent: single precision (percent / 100 + 1) * value, cut (RVA 0x22b9635)."""
    return int(_f32(_f32(_f32(percent / 100) + 1) * value)) if percent else value


def radius(index, stats, increase=0):
    """(inner, outer) distance of a jewel with these stats, or None without a radius (RVA 0x2b73260, 0x2b735e0). Both ends are in.

    A base radius sums over the mods and the implicit; without one the ring row's inner and outer radius are used. increase: the
    percent of `RADIUS_INCREASE`, which reaches the base radius of a jewel that is not unique (RVA 0x22bafc0)."""
    num, den = index.multiplier
    cut = lambda v: int(_f32(v * _f32(num / den)))
    base, ring = stats.get(BASE_RADIUS, 0), stats.get(RING, 0)
    if ring and not 1 <= ring <= len(index.radii):
        raise ValueError(f"unknown jewel ring {ring}")
    row = index.radii[ring - 1] if ring else None
    if not base and row is None:
        return None
    outer = cut(_trunc(base * (100 + increase), 100)) if base else cut(row[1])
    gap = stats.get(INNER_GAP, 0)
    inner = max(outer - cut(gap), 0) if gap > 0 else cut(row[2]) if row else 0
    return inner, outer


@dataclass
class Report:
    """What `apply` did: per jewel its radius and what it gave, per changed passive its stats before and after."""

    jewels: list = field(default_factory=list)
    passives: dict = field(default_factory=dict)
    counts: dict = field(default_factory=dict)


class _Node:
    def __init__(self, stats):
        self.original = stats
        self.stats, self.effect, self.nothing, self.minions = dict(stats), 0, False, False

    def add(self, stat, value):
        self.stats[stat] = self.stats.get(stat, 0) + value

    def final(self, fixed):
        if self.nothing:
            return {}
        out = {s: v if s in fixed else scaled(v, self.effect) for s, v in self.stats.items()}
        return {s: v for s, v in out.items() if v}


def _swap(stat, frm, to):
    """(attribute stat, multiplier) after `frm` becomes `to`: a stat of both gives twice the single one (RVA 0x22c5580)."""
    after = [to if a == frm else a for a in _ATTR[stat]]
    return _ATTR_STAT[frozenset(after)], len(after) // len(set(after))


def _change(node, kind, allocated, jewel, index):
    """One jewel's change of one passive in its radius (RVA 0x22be720)."""
    own, stats = node.original, jewel["stats"]
    moves = [(src, dst, m) for guard, rows in TRANSFORMS.items() if stats.get(guard) for src, dst, m in rows]
    moves += [(src, dst, 1) for guard, src, dst in index.transforms if stats.get(guard)]
    for guard, (frm, to) in ATTRIBUTE_SWAPS.items():
        if stats.get(guard):
            moves += [(s, *_swap(s, frm, to)) for s in _ATTR if frm in _ATTR[s]]
    for src, dst, m in moves:
        if own.get(src):  # of the passive's own stats: a second jewel with the same change takes them again and leaves a negative one
            node.add(src, -own[src])
            node.add(dst, own[src] * m)
    for guard, rows in ALSO.items():
        if stats.get(guard):
            for src, dst in rows:
                if own.get(src):
                    node.add(dst, _trunc(own[src] * stats[guard], 100) if guard == SCALED else own[src])
    if stats.get(TO_MINIONS):
        node.minions = True
    if stats.get(UNARMED_SPEED):
        node.add("unarmed_melee_attack_speed_+%", stats[UNARMED_SPEED])
    up = lambda stat: jewel["scale"](stat, stats.get(stat, 0))
    if kind != "keystone":
        node.effect += up(EFFECT_ANY)
    if kind in EFFECT_KIND:
        node.effect += up(EFFECT_KIND[kind]) + up(EFFECT_BOTH)
        for stat, value in jewel["granted"][SMALL if kind == "small" else NOTABLE]:
            node.add(stat, value)
    for g in index.grants:
        # The small flag also covers attribute passives here (RVA 0x22c4e20).
        if g[kind if kind in ("notable", "keystone") else "small"] and up(g["stat"]):
            if g["replaces"]:
                for s, v in own.items():
                    node.add(s, -v)
            node.add(g["grants"], up(g["stat"]))
    if stats.get(NOTHING_SMALL) and allocated and kind in ("small", "attribute"):
        node.nothing = True
    if kind == "notable":
        if stats.get(NOTHING_NOTABLE):
            node.nothing = True
        instead = [(dst, sign * stats[g]) for g, (dst, sign) in INSTEAD.items() if stats.get(g)]
        if instead:
            for s, v in own.items():
                node.add(s, -v)
            for s, v in instead:
                node.add(s, v)


def _rolled(row, values, where, why):
    """{stat: value} of an alternate passive or addition; a value may be left out when the client has one value for it."""
    fixed = [lo for _, (lo, hi) in row["stats"] if lo == hi]
    values = fixed if values is None and len(fixed) == len(row["stats"]) else values
    if values is None or len(values) != len(row["stats"]) or not all(
            type(v) is int and lo <= v <= hi for v, (_, (lo, hi)) in zip(values, row["stats"])):
        why.append(f"{where}: {row['id']} needs its values within {[r for _, r in row['stats']]}")
        return {}
    out = {}
    for (stat, _), value in zip(row["stats"], values):
        out[stat] = out.get(stat, 0) + value
    return out


def _conquer(graph, kind, original, jewel, index, why):
    """The stats of a passive a timeless jewel conquers (RVA 0x22c8dc0), or None when the build has to declare the draw.

    The conqueror decides per kind whether the passive is replaced and how many stats are added. Which alternate passive and which
    addition it is, and their rolls, are drawn; with one candidate there is nothing to draw. Otherwise the jewel's `conquered` row
    of the passive says what the game shows. Extra stats per conquered passive come from the jewel's own mods (RVA 0x22c9d55)."""
    stats, version = jewel["stats"], jewel["stats"][CONQUERED]
    weight, (least, most) = index.conquest["versions"][version][1][kind]
    fits = lambda r: (r["version"] == version and kind in r["kinds"] and r["conqueror"] in (0, stats.get(CONQUEROR, 0))
                      and r["revisions"][0] <= stats.get(REVISION, 0) <= r["revisions"][1])
    into = {r["id"]: r for r in index.conquest["passives"] if fits(r)}
    extra = {r["id"]: r for r in index.conquest["additions"] if fits(r)}
    said, where = jewel["conquered"].get(graph), f"conquered passive {graph}"
    name = (said or {}).get("passive")
    if name is None and weight >= 100 and len(into) == 1:
        name = next(iter(into))
    if name is None and 0 < weight:
        return None
    if name and name not in into or bool(name) < (weight >= 100) or bool(name) > (weight > 0):
        why.append(f"{where}: cannot become {name!r}")
        return {}
    out = dict(original)
    if name:
        row = into[name]
        out = _rolled(row, (said or {}).get("values"), where, why)
        least, most = least + row["additions"][0], most + row["additions"][1]
    added = (said or {}).get("additions")
    if added is None:
        if most and (least < most or len(extra) > 1):
            return None
        added = [[i, None] for i in extra] * most
    if not least <= len(added) <= most or any(i not in extra for i, _ in added):
        why.append(f"{where}: needs {least} to {most} additions out of its conqueror's")
        return {}
    rows = [_rolled(extra[i], v, where, why) for i, v in added]
    rows += [{stat: stats[guard]} for guard, stat, k, v in index.conquest["extra"] if v == version and k == kind and stats.get(guard)]
    for row in rows:
        for s, v in row.items():
            out[s] = out.get(s, 0) + v
    return {s: v for s, v in out.items() if v}


def _count(jewel, final, allocated, kinds, fixed):
    """The stats one jewel gives for the passives in its radius (RVA 0x22c62a0). final: {node: stats after every jewel}."""
    total = {True: dict.fromkeys(("Str", "Dex", "Int"), 0), False: dict.fromkeys(("Str", "Dex", "Int"), 0)}
    out, stats = {}, jewel["stats"]
    give = lambda s, v: out.__setitem__(s, out.get(s, 0) + v)
    for s, v in stats.items():
        if s not in READ:
            give(s, jewel["scale"](s, v))
    for g in jewel["nodes"]:
        for s, v in final[g].items():
            for a in _ATTR.get(s, ()):
                total[g in allocated][a] += v
        if stats.get(COPY) and g not in allocated and kinds[g] in ("small", "attribute"):
            for s, v in final[g].items():
                if s != ANY_ATTRIBUTE:  # an unallocated attribute passive has no attribute chosen
                    give(s, v)
    for guard, (attr, mine, rule, stat) in PER_ATTRIBUTE.items():
        x, n = stats.get(guard, 0), total[mine][attr]
        if x and stat == LIGHTNING:
            give(stat, out.get(stat, 0))  # the client adds what the jewel holds of the stat a second time (RVA 0x22c8385)
        if x:
            give(stat, _trunc(n, x) if rule == "per X" else _trunc(n * x, 10) if rule == "per 10" else x * _trunc(n, 10))
    for guard, (attrs, stat) in THRESHOLDS.items():
        if stats.get(guard) and sum(total[m][a] for a in attrs for m in total) >= THRESHOLD:
            give(stat, stats[guard])
    return {s: v for s, v in out.items() if v}, total


def _voices(base_index, node):
    """A sinister socket the Voices jewel adds. The one other sinister socket is an anointment (Zarokh's Gift)."""
    socket = base_index.sockets[node]
    return socket["sinister"] and socket["id"].startswith("voices_")


def _check(n, jewel, index, base_index, build_nodes, no_unique=()):
    """Reasons one jewel is refused, and its resolved form."""
    why = []
    if not isinstance(jewel, dict) or not {"node", "base_id", "rarity", "mods"} <= set(jewel):
        raise ValueError(f"jewels[{n}]: expected {{node, base_id, rarity, mods}}")
    extra = set(jewel) - {"node", "base_id", "rarity", "mods", "name", "corrupted", "conquered"}
    if extra:
        raise ValueError(f"jewels[{n}]: unknown fields {sorted(extra)}")
    node, base, rarity, unique = jewel["node"], base_index.bases.get(jewel["base_id"]), jewel["rarity"], jewel["rarity"] == "Unique"
    if type(node) is not int:
        raise ValueError(f"jewels[{n}]: node must be an int graph id")
    if base is None:
        why.append(f"unknown jewel base {jewel['base_id']!r}")
    if rarity not in base_index.rarity:
        why.append(f"unknown rarity {rarity!r}")
    if unique and jewel.get("name") not in index.names:
        why.append(f"unknown unique jewel name {jewel.get('name')!r}")
    if not unique and "name" in jewel:
        why.append("only a unique jewel has a name")
    if node not in build_nodes:
        why.append(f"socket {node} is not allocated")
    if node not in base_index.sockets or node not in index.sockets:
        why.append(f"node {node} is not a jewel socket")
    elif base_index.sockets[node]["anointment_only"] and not _voices(base_index, node):
        why.append(f"socket {node} comes from an anointment, out of scope")
    elif jewel.get("rarity") == "Unique" and node in no_unique:
        why.append(f"socket {node} holds no unique jewel")
    stats, granted, seen, affixes = {}, {SMALL: [], NOTABLE: []}, set(), []
    if why:
        return why, None
    implicits = [{"mod_id": i, "values": [v[0] for _, v in base_index[i]["stats"]]} for i in base["implicits"]]
    for m in implicits + list(jewel["mods"]):
        mod_id, values = m["mod_id"], m["values"]
        mod = base_index.get(mod_id) or index.mods.get(mod_id)
        if mod is None:
            why.append(f"unknown jewel mod {mod_id}")
            continue
        if mod_id in seen:
            why.append(f"{mod_id} repeats")
            continue
        seen.add(mod_id)
        if m not in implicits:
            generation = mod.get("generation", "UNIQUE")
            if unique and generation != "UNIQUE":
                why.append(f"{mod_id}: {generation.lower()} mod on a unique jewel")
            elif not unique:
                affixes.append(mod)
        if mod.get("granted"):
            why.append(f"{mod_id}: grants effects, out of scope")
        if len(values) != len(mod["stats"]):
            why.append(f"{mod_id} takes {len(mod['stats'])} values")
            continue
        for (stat, (lo, hi)), value in zip(mod["stats"], values):
            if type(value) is not int or not (lo <= value <= hi or stat in FREE_VALUE):
                why.append(f"{mod_id}: {stat} value {value} outside {lo}..{hi}")
            elif mod["radius"] in granted:
                granted[mod["radius"]].append((stat, value))
            else:
                stats[stat] = stats.get(stat, 0) + value
    if not unique:
        why += _affix_reasons(affixes, base, rarity, base_index)
    version, declared = stats.get(CONQUERED, 0), {}
    if version and not 1 <= version < len(index.conquest["versions"]):
        why.append(f"unknown conqueror {version}")
    for row in jewel.get("conquered", ()):
        if not isinstance(row, dict) or not {"node"} <= set(row) <= {"node", "passive", "values", "additions"} or row["node"] in declared:
            raise ValueError(f"jewels[{n}]: conquered rows are {{node, passive, values, additions}}, one per passive")
        declared[row["node"]] = row
    if declared and not version:
        why.append("conquered passives declared on a jewel that conquers none")
    return why, {"node": node, "rarity": rarity, "name": jewel.get("name", ""), "corrupted": bool(jewel.get("corrupted", False)),
                 "stats": stats, "granted": granted, "conquered": declared}


def _affix_reasons(mods, base, rarity, index):
    """The magic and rare rules of `catalog.jewels.resolve`, with radius bases and radius affixes allowed."""
    why, families, count = [], set(), {"PREFIX": 0, "SUFFIX": 0}
    radius = sum(t.endswith("_radius_jewel") for t in base["tags"])  # Time-Lost bases carry not_for_sale all, and take their own affixes
    if radius > 1 or "not_for_sale" in base["tags"] and not radius:  # one attribute each; a base with all three is refused like the Diamond (a choice)
        why.append(f"{base['name']}: not a regular drop base")
    for m in mods:
        if m.get("generation") not in count:
            why.append(f"{m['id']}: not a prefix or suffix")
            continue
        count[m["generation"]] += 1
        if not jewel_catalog._weight(m, base["tags"]) > 0:
            why.append(f"{m['id']}: cannot roll on {base['name']}")
        if families & set(m["families"]):
            why.append(f"{m['id']}: family already on the jewel")
        families |= set(m["families"])
    limit = index.rarity[rarity]
    if len(mods) > limit["max_mods"] or count["PREFIX"] > limit["max_prefix"] or count["SUFFIX"] > limit["max_suffix"]:
        why.append(f"{rarity} allows {limit['max_prefix']} prefixes and {limit['max_suffix']} suffixes")
    return why


def apply(index, base_index, passives, build, options=None):
    """(passive index, build, Report): the passives as the build's jewels leave them, and the build without its jewels.

    index: `catalog.unique_jewels.UniqueJewels`; base_index: the catalog.jewels index. A jewel is {node, base_id, rarity, mods};
    a unique jewel also has its client `name` (the client has no link from a name to its mods, so both are declared) and any
    jewel may be `corrupted`. Raises ValueError with every reason a jewel is refused."""
    options = options or {}
    allocated, reasons, jewels = set(build.nodes), [], []
    no_unique = {g for g in allocated if g in passives and any(s == NO_UNIQUE for s, _ in passives[g]["stats"])}
    for n, jewel in enumerate(build.jewels):
        why, got = _check(n, jewel, index, base_index, allocated, no_unique)
        if got and any(j["node"] == got["node"] for j in jewels):
            why.append(f"socket {got['node']} holds more than one jewel")
        reasons += [f"jewels[{n}] (node {jewel['node']}): {w}" for w in why]
        if got:
            jewels.append(got)
    for name, limit in index.names.items():
        held = sum(j["name"] == name for j in jewels)
        if limit is not None and held > limit:
            reasons.append(f"{name}: limited to {limit}, got {held}")
    voices = sum(j["stats"].get(VOICES, 0) for j in jewels)
    sinister = [j["node"] for j in jewels if _voices(base_index, j["node"])]
    if len(sinister) > voices:
        reasons.append(f"{len(sinister)} sinister sockets used, the build's jewels grant {voices}")
    if reasons:
        raise ValueError("jewel refused: " + " | ".join(reasons))

    # The Adorned: corrupted magic (or rare) jewels give more, cut per stat; flags and unscalable stats stay (RVA 0x22bc4d0, 0x22d54c0).
    adorned = {r: sum(j["stats"].get(s, 0) for j in jewels) for r, s in ADORNED.items()}
    for j in jewels:
        pct = adorned.get(j["rarity"], 0) if j["corrupted"] else 0
        j["scale"] = lambda stat, value, pct=pct: value if stat in index.fixed else _trunc(value * (100 + pct), 100)
        j["granted"] = {k: [(s, j["scale"](s, v)) for s, v in rows] for k, rows in j["granted"].items()}

    chosen = dict(build.choices)
    reading = lambda g: passive_catalog.resolve_node(passives, g, **options)
    nodes, touched = {}, set()

    def node(g):
        if g not in nodes:
            own = {}
            for s, v in passives[reading(g)]["stats"]:
                if s == ANY_ATTRIBUTE and g in chosen and g in allocated:
                    s, v = index.attributes[chosen[g]]
                own[s] = own.get(s, 0) + v
            nodes[g] = _Node(own)
        return nodes[g]

    loose = set()
    wider = sum(v for g in allocated for s, v in passives[reading(g)]["stats"]
                if s == RADIUS_INCREASE)
    for j in jewels:
        stats = j["stats"]
        centre = stats.get(AROUND_KEYSTONE, 0)
        if centre and centre not in index.keystones:
            raise ValueError(f"jewel refused: (node {j['node']}): {centre} is not a keystone with a distance list")
        j["reach"] = radius(index, stats, 0 if j["rarity"] == "Unique" else wider)
        rows = (index.keystones[centre] if centre else index.sockets[j["node"]]) if j["reach"] else ()
        inside = [n for d, n in rows if j["reach"][0] <= d <= j["reach"][1] and n not in (j["node"], centre)]
        # Jewel sockets and class starts are never changed (RVA 0x22becd6).
        j["nodes"] = [n for n in inside if index.kinds[n] not in ("socket", "start")]
        if centre or stats.get(DISCONNECTED):
            loose |= set(j["nodes"])
        for n in j["nodes"]:
            _change(node(n), index.kinds[n], n in allocated, j, index)
    # A conquered passive keeps nothing of the other jewels, before or after (RVA 0x22c9001, 0x22bf026).
    conquered, drawn, why = {}, set(), []
    for j in jewels:
        if not j["stats"].get(CONQUERED):
            continue
        where = f"jewel refused: (node {j['node']}): "
        if set(j["conquered"]) - set(j["nodes"]):
            raise ValueError(where + f"{min(set(j['conquered']) - set(j['nodes']))} is not in its radius")
        for n in j["nodes"]:
            if n in conquered:
                raise ValueError(where + f"passive {n} is in the radius of two timeless jewels")
            conquered[n] = _conquer(n, index.kinds[n], node(n).original, j, index, why)
            if conquered[n] is None:
                drawn.add(n)
    if why:
        raise ValueError("jewel refused: " + " | ".join(why))
    unknown = sorted(drawn & allocated)
    if unknown:
        raise ValueError(f"jewel refused: declare in the jewel's `conquered` what passives {unknown} became; the draw uses a value only "
                         "the server has")
    final = {g: conquered[g] or {} if g in conquered else n.final(index.fixed) for g, n in nodes.items()}
    for j in jewels:
        if drawn & set(j["nodes"]) and (j["stats"].get(COPY) or any(j["stats"].get(g) for g in THRESHOLDS)):
            raise ValueError(f"jewel refused: (node {j['node']}): reads the unallocated conquered passives "
                             f"{sorted(drawn & set(j['nodes']))}, which the build does not declare")

    report, socket_stats, has = Report(), {}, set(allocated)
    starts, stacks = [], sum(j["stats"].get(STACKS, 0) for j in jewels)
    for j in jewels:
        given, total = _count(j, final, allocated, index.kinds, index.fixed)
        for s in NOTABLES:
            g = j["stats"].get(s, 0)
            if g and (g not in passives or index.kinds.get(g, "notable") != "notable"):
                raise ValueError(f"jewel refused: (node {j['node']}): {g} is not a notable passive")
            if g and g not in has:
                has.add(g)
                for t, v in passives[reading(g)]["stats"]:
                    given[t] = given.get(t, 0) + v
        level, row = j["stats"].get(SKILL_LEVEL, 0), j["stats"].get(SKILL, 0)
        if level:
            if str(row) not in index.skills:
                raise ValueError(f"jewel refused: (node {j['node']}): unknown skill number {row}")
            given[SKILL], given[SKILL_LEVEL] = row, level  # kept as a pair: the gem level rule (RVA 0x290d420) reads both of one source
        starts += [STARTS[s] for s in STARTS if j["stats"].get(s)]
        socket_stats[j["node"]] = given
        report.jewels.append({"node": j["node"], "name": j["name"], "radius": j["reach"], "nodes": tuple(j["nodes"]),
                              "allocated": tuple(n for n in j["nodes"] if n in allocated), "gives": dict(given), "attributes": total})

    out = passive_catalog.PassiveIndex(passives)
    out.overrides, out.tree = passives.overrides, passives.tree
    out.derived = {**base_index.derived, **index.derived, **passives.derived}
    settled = set()
    for g in sorted(set(nodes) & allocated):
        n = nodes[g]
        after = {MINIONS_MARK: 1} if n.minions and final[g] and g not in conquered else final[g]
        if after == n.original:
            continue  # also an attribute passive that was only counted: the build's own choice keeps scoring it
        if reading(g) in touched:
            raise ValueError(f"jewel refused: passive {g} shares its stats with another allocated passive")
        touched.add(reading(g))
        settled.add(g)
        out[reading(g)] = {**passives[reading(g)], "stats": [[s, v] for s, v in after.items()]}
        report.passives[g] = (dict(n.original), dict(after))
    for g, stats in socket_stats.items():
        out[reading(g)] = {**passives[reading(g)], "stats": passives[reading(g)]["stats"] + [[s, v] for s, v in stats.items()]}
    if out.tree is not None and (loose or starts or sinister):
        out.tree = copy.copy(passives.tree)
        out.tree.loose = frozenset(loose | set(sinister))
        out.tree.extra_starts = tuple(_start(passives, out.tree, attrs) for attrs in starts)

    counts = dict(build.counts)
    for g, stats in socket_stats.items():
        for s in stats:
            if s.endswith("_per_stackable_unique_jewel"):
                for t in (out.derived.get(s) or {}).get("requires", ()):
                    if counts.get(t, stacks) != stacks:
                        raise ValueError(f"jewel refused: the build declares {counts[t]} for {t!r}, its jewels are {stacks}")
                    counts[t] = report.counts[t] = stacks
    declared = dict(build.spirit_inputs)
    if stacks and declared.setdefault("unique_jewels", stacks) != stacks:
        raise ValueError(f"jewel refused: the build declares {declared['unique_jewels']} unique_jewels, its jewels are {stacks}")
    new = replace(build, jewels=(), choices=tuple((g, a) for g, a in build.choices if g not in settled),
                  counts=counts,
                  spirit_inputs=tuple(sorted(declared.items())) if stacks else build.spirit_inputs)
    return out, new, report


# The class start each Split Personality stat names, from the client texts of the stats ("the Warrior's starting point").
START_CLASS = {("Str",): "Warrior", ("Dex",): "Ranger", ("Int",): "Sorceress", ("Str", "Dex"): "Mercenary",
               ("Str", "Int"): "Templar", ("Dex", "Int"): "Shadow"}


def _start(passives, tree, attrs):
    name = START_CLASS[attrs]
    if name not in tree.start:
        raise ValueError(f"jewel refused: the passive tree has no {name} start")
    return tree.start[name]


def view(scorer, build):
    """(scorer, build) with the build's jewels folded into the passives; the scorer's own indexes stay as they are."""
    from . import modifiers
    base_index = scorer.replay.jewel_index
    out = copy.copy(scorer)
    out.unique_jewels, out.rule, out.jewel_refusal = None, scorer.rule + SUFFIX, ""
    try:
        options = modifiers.options_of(scorer.passives, build.class_name, build.ascendancy)
        index, build, out.jewel_report = apply(scorer.unique_jewels, base_index, scorer.passives, build, options)
    except ValueError as exc:
        out.jewel_refusal = str(exc)
        return out, replace(build, jewels=())
    out.passives = index
    out.replay = copy.copy(scorer.replay)
    out.replay._passives = index
    return out, build


def _refused(out):
    """Whether a score is a refusal, by its own status, else (an uptime score) by having no number."""
    status = getattr(out, "status", None)
    return status == "refused" if status is not None else getattr(out, "weighted_dps", 0) is None


def folded(fn):
    """`fn(scorer, ..., build or source, ...)` reading the build through `view`. A jewel the build cannot hold refuses the build: a result
    that is not a refusal itself, or an error, becomes a ValueError with the jewel's reason, whatever `fn` does. Without the snapshot the
    jewels are checked by the rules of the default jewel model."""
    signature = inspect.signature(fn)
    first, name = next(iter(signature.parameters)), next(n for n in signature.parameters if n in BUILD)

    @wraps(fn)
    def wrapped(*args, **kwargs):
        call = signature.bind(*args, **kwargs)
        scorer, build = call.arguments[first], call.arguments[name]
        if not getattr(build, "jewels", ()):
            return fn(*args, **kwargs)
        if getattr(scorer, "unique_jewels", None) is None:
            why = _plain_refusal(scorer, build)
        else:
            if "spells" in call.arguments:  # builds of the same character with another skill, scored on the source's passives
                call.arguments["spells"] = tuple(_same_jewels(scorer, build, b) for b in call.arguments["spells"])
            call.arguments[first], call.arguments[name] = scorer, _ = view(scorer, build)
            why = scorer.jewel_refusal
        if not why:
            return fn(*call.args, **call.kwargs)
        try:
            out = fn(*call.args, **call.kwargs)
        except Exception:  # what a method makes of a refused build is not the reason
            raise ValueError(why) from None
        if not _refused(out):
            raise ValueError(why)
        return out
    wrapped.folds_jewels = True
    return wrapped


BUILD = ("build", "source")  # the parameter of a score that is the build


def _same_jewels(scorer, source, other):
    if tuple(other.jewels) != tuple(source.jewels) or set(other.nodes) != set(source.nodes) or dict(other.choices) != dict(source.choices):
        raise ValueError(f"{other.skill}: a skill of the same build needs the source's passives and jewels")
    return view(scorer, other)[1]


def _plain_refusal(scorer, build):
    index = getattr(getattr(scorer, "replay", None), "jewel_index", None)
    if index is None:
        return ""
    try:
        jewel_catalog.resolve(tuple(build.jewels), index, scorer.passives, build.nodes)
    except ValueError as exc:
        return str(exc)
    return ""


def install(cls):
    """Every public method of the scorer that takes a build is `folded`. A build without jewels goes straight through."""
    for name, method in list(vars(cls).items()):
        if not name.startswith("_") and inspect.isfunction(method) and set(BUILD) & set(inspect.signature(method).parameters):
            setattr(cls, name, folded(method))
    return cls


# ---------------------------------------------------------------------------------------------------------------------
# Coverage claims (scripts/coverage_map.py)
# ---------------------------------------------------------------------------------------------------------------------

READER = "combat/unique_jewels.py (opt-in unique jewel model)"
ALLOCATION = frozenset(STARTS) | {DISCONNECTED, AROUND_KEYSTONE, VOICES}
SCALES = frozenset({EFFECT_ANY, EFFECT_BOTH, NOTHING_SMALL, NOTHING_NOTABLE, COPY, RING, INNER_GAP}
                   | set(EFFECT_KIND.values()) | set(ADORNED.values()) | set(NOTABLES))
_RANK = ("non_scoring", "server_side", "ignored", "neutral", "gate", "missing", "conditional", "partial", "modeled_declared", "modeled")
_NEVER = {SEED: "the client reads it for the jewel's text only; the draw uses another value",
          HIDDEN_SEED: "seeds the draw of the conquered passives; 0 in Mods, only the server has the value",
          TIMELESS: "marks the item, no number",
          REVISION: "separates old and new alternate passives; every mod has the same value"}

# Stats the map names a reader for that no build satisfies, or only some of the kind the stat names (scripts/check_unique_jewels.py tries
# every weapon class and score method).
_NO_WAND = ("partial", "the weapon catalog has no Wand base, so a worn Wand does not count as one")
_NO_BUILD = {**dict.fromkeys(("wand_damage_+%", "wand_attack_speed_+%", "wand_critical_strike_chance_+%", "wand_critical_strike_multiplier_+"), _NO_WAND),
             "unarmed_melee_physical_damage_+%": ("partial", "the hit model refuses an attack without a weapon"),
             **dict.fromkeys(("cast_speed_+%_while_holding_staff", "spell_staff_damage_+%"),
                             ("modeled_declared", ""))}  # the weapon catalog has no Staff base either; the condition can be declared
_NO_EFFECT = {"JewelRadiusNotableEffect": "spawn weight 0 on every base, so no build carries it",
              "MaximumMinionCountUnique__1__": "the client's range of this stat is 0 to 0 on this mod"}


def _combine(stats, status, found="modeled"):
    """The claim of a jewel stat from the claims of the stats it gives."""
    got = {s: status(s)[0] for s in sorted(stats)}
    scored = [s for s, k in got.items() if k in ("modeled", "modeled_declared")]
    if not got:
        return "missing", "", "no passive has a stat it changes"
    if len(scored) == len(got):
        return ("modeled_declared" if "modeled_declared" in got.values() else found), READER, ""
    rest = [s for s in got if s not in scored]
    names = ", ".join(rest[:3]) + (f" and {len(rest) - 3} more" if len(rest) > 3 else "")
    if scored or "partial" in got.values():
        return "partial", READER, f"applied; no full score reads the {names} it gives"
    return "missing", "", f"applied; no score reads the {names} it gives"


def claims(tables, mods, node_stats, status):
    """{(mod id, stat): (status, reader, reason)}: every stat of a unique mod of the jewel domain, and the jewel-only stats of any
    other mod.

    tables: `catalog.unique_jewels.claim_tables`. mods: the coverage map's mod rows. node_stats: every stat a passive has. status:
    a stat's claim on a passive, which is where the model puts it."""
    def on_passive(stat):
        got = status(stat)
        if stat in _NO_BUILD and got[0] == "modeled":
            return _NO_BUILD[stat][0], got[1], _NO_BUILD[stat][1]
        if got[0] == "conditional" and stat.endswith("_per_stackable_unique_jewel") and ";" not in got[2]:
            return "modeled", READER, ""  # the count is the number of Grand Spectrum jewels in the build
        return got

    gives = {}
    for guard, rows in TRANSFORMS.items():
        gives[guard] = {dst for src, dst, _ in rows if src in node_stats}
    for guard, src, dst in tables["transforms"]:
        if src in node_stats:
            gives.setdefault(guard, set()).add(dst)
    for guard, (frm, to) in ATTRIBUTE_SWAPS.items():
        gives[guard] = {_swap(s, frm, to)[0] for s in _ATTR if frm in _ATTR[s] and s in node_stats | {t for t in _ATTR if len(_ATTR[t]) == 1}}
    gives.update({g: {dst for src, dst in rows if src in node_stats} for g, rows in ALSO.items()})
    gives.update({g: {s} for g, (s, _) in INSTEAD.items()})
    gives.update({g: {r[3]} for g, r in PER_ATTRIBUTE.items()})
    gives.update({g: {s} for g, (_, s) in THRESHOLDS.items()})
    gives.update({g: {s} for g, s in tables["grants"]})
    gives.update({g: {s} for g, s, _, _ in tables["conquest"]["extra"]})
    gives.update({UNARMED_SPEED: {"unarmed_melee_attack_speed_+%"}})

    def conquered(mod, stat):
        rows = [r for k in ("passives", "additions") for r in tables["conquest"][k] if r["version"] == tables["conquerors"].get(mod)]
        keys = [r for r in rows if "keystone" in r["kinds"]]
        if stat == CONQUEROR:
            return _combine({s for r in keys for s, _ in r["stats"]}, on_passive)
        return _combine({s for r in rows if r not in keys for s, _ in r["stats"]}, on_passive, "modeled_declared")

    def one(mod, stat):
        if stat in _NEVER:
            return "missing", "", _NEVER[stat]
        if stat in (CONQUERED, CONQUEROR):
            return conquered(mod, stat)
        if stat in ALLOCATION:
            return "partial", READER, "decides what the build may allocate or socket, no number"
        if stat in (SKILL, SKILL_LEVEL):
            return on_passive(stat)  # the gem level model reads the pair
        if stat == TO_MINIONS:
            return "partial", READER, "the passives stop counting for the player; what the minions gain is not scored"
        if stat in SCALES:
            return "modeled", READER, ""
        return _combine(gives[stat], on_passive) if stat in gives else None

    known, out = set(gives) | ALLOCATION | SCALES | set(_NEVER) | {CONQUERED, CONQUEROR, TO_MINIONS, SKILL, SKILL_LEVEL}, {}
    for m in mods:
        unique = m["domain"] == "jewel" and m["kind"] == "unique"
        if not unique and not known & set(m["stats"]):
            continue
        got = {s: one(m["id"], s) for s in m["stats"]}
        if unique:
            got = {s: c or on_passive(s) for s, c in got.items()}
        def worst(stats):
            """The worst claim of the stats, but partial while one of them is scored."""
            held = sorted((got[s] for s in stats if got[s]), key=lambda c: _RANK.index(c[0]))
            if not held or held[0][0] not in ("missing", "conditional") or not held[-1][0].startswith("modeled"):
                return held[0] if held else None
            return "partial", held[-1][1], held[0][2]
        if STACKS in got:  # counted for the per Grand Spectrum stat it comes with
            c = worst(s for s in got if s.endswith("_per_stackable_unique_jewel"))
            got[STACKS] = (c[0], READER, c[2] and "the stat it counts for: " + c[2]) if c else ("missing", "", "nothing counts it")
        if BASE_RADIUS in got:  # the radius of the mod's own radius stats; on its own the radius of the jewel's other mods
            others = [s for s in got if s != BASE_RADIUS]
            c = worst(s for s in others if s in known and s not in _NEVER) if others else ("modeled", READER, "")
            got[BASE_RADIUS] = ((c[0], READER if c[0] != "missing" else "", c[2] and "the stat it is the radius of: " + c[2]) if c
                                else ("missing", "", "the stat it is the radius of is not read"))
        if m["id"] in _NO_EFFECT:
            got = {s: ("partial", c[1], _NO_EFFECT[m["id"]]) if c and c[0] == "modeled" else c for s, c in got.items()}
        out.update({(m["id"], s): c for s, c in got.items() if c})
    return out
