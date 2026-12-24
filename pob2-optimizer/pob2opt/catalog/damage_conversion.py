"""Damage conversion, gain as extra damage and resistance penetration stats, read by stat id (#376, opt-in).

`VOCAB` maps a client stat id to its leaves. A leaf says what the stat adds to (`role`), for which damage types, and what must hold:
skill types (`tags`), the weapon class a skill needs (`weapon_skill`), the weapon the stat is on (`hand`) and conditions in the
client's own words (`requires`, the words `combat.uptime` classifies). `combat.damage_matrix` uses them.

Where the rules come from: the client registers one function per derived stat; the stat ids each of them adds up are the table here
(RVAs in docs/specs/damage-conversion.md, checked by scripts/check_damage_conversion_exe.py). A stat no client function reads has
its rule from its description text (docs/specs/damage-conversion.md lists them).

`capture` gives `catalog.damage_conversion/1`: the vocabulary stats of every skill level and part, and the supports that only these stats
kept out of the support catalog.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..domain.identity import content_hash

SCHEMA = "catalog.damage_conversion/2"
READER = "combat/damage_matrix.py (opt-in damage conversion and penetration model)"
TYPES = ("physical", "lightning", "cold", "fire", "chaos")
ELEMENTS = ("fire", "cold", "lightning")
SKILL, OTHER = "skill", "non_skill"
PENETRATION_FLOOR = -50  # the client's constant behind `elemental_penetration_can_go_down_to_override`
UNBOUNDED = 10 ** 6  # "Penetrate infinite Resistance": every resistance above the floor


@dataclass(frozen=True)
class Leaf:
    """role: "convert" and "gain" (cells `sources` x `dests` of a stage), "gain_random" (one element at random), "instead_cold", "pen",
    "crit_pen", "plain_pen", "floor", "ignore", "ignore_positive", "crit_ignore", "crit_ignore_positive", "resisted_as", "negate",
    "no_pen" (types in `dests`). amount: a fixed value in place of the stat's. cap: the most the counted total can be. once: the client only asks
    whether the count is above 0. per_value: the stat's value divides the count (1% per N Intelligence). divide: the total is divided by it. Both
    drop the rest. lacks: skill types the hit must not have."""

    role: str
    dests: tuple = ()
    sources: tuple = ()
    stage: str = OTHER
    tags: tuple = ()
    weapon_skill: tuple = ()
    hand: bool = False
    weapon: bool = False
    requires: tuple = ()
    amount: int | None = None
    cap: int | None = None
    once: bool = False
    per_value: bool = False
    divide: int = 1
    lacks: tuple = ()


_FROZEN, _CHILLED, _SHOCKED = "against Frozen Enemies", "against Chilled Enemies", "against Shocked Enemies"
_ATTACK, _SPELL = {"tags": ("Attack",)}, {"tags": ("Spell",)}
_SHAPESHIFTED = "while Shapeshifted"
_SOURCES = {"all": TYPES, "elemental": ELEMENTS, "non_chaos": tuple(t for t in TYPES if t != "chaos"), **{t: (t,) for t in TYPES}}


def _needs(*words):
    return {"requires": words}


# What the suffix of an id (all that follows the damage type) asks for.
_SUFFIX = {
    "": {},
    "_with_attacks": _ATTACK,
    "_with_spells": _SPELL,
    "_with_strike_skills": {"tags": ("Attack", "Strike")},
    "_with_empowered_attacks": {"tags": ("Attack",), "requires": ("for Empowered Attacks",)},
    "_while_shapeshifted": _needs(_SHAPESHIFTED),
    "_while_missing_ward": _needs("while missing Runic Ward"),
    "_while_totem_active": _needs("while you have a Totem"),
    "_while_on_ground_fire_burn": _needs("while on Ignited Ground"),
    "_while_on_ground_ice_chill": _needs("while on Chilled Ground"),
    "_while_on_ground_lightning_shock": _needs("while on Shocked Ground"),
    "_with_skills_that_have_consumed_frenzy_charges": _needs("for Skills that have consumed a Frenzy Charge"),
    "_if_consumed_endurance_charge_in_past_8_seconds": _needs("if you've consumed an Endurance Charge in the past 8 seconds"),
    "_if_used_from_readied": _needs("for Skills used while Readied"),
    "_if_revived_recently": _needs("if one of your Minions has Revived Recently"),
    "_against_pinned_enemies": _needs("against Pinned Enemies"),
    "_while_at_maximum_power_charges": _needs("while at maximum Power Charges"),
    "_vs_dazed_enemies": _needs("against Dazed Enemies"),
    "_vs_shocked_enemies": _needs(_SHOCKED),
    "_vs_chilled_enemies": _needs(_CHILLED),
    "_vs_frozen_enemies": _needs(_FROZEN),
    "_vs_heavy_stunned": _needs("against Heavy Stunned Enemies"),
    "_vs_electrocuted": _needs("against Electrocuted Enemies"),
    "_with_attacks_vs_burning_enemies": {"tags": ("Attack",), "requires": ("against Ignited Enemies",)},
    "_per_active_undead_minion": _needs("per Undead Minion"),
    "_per_frenzy_charge": _needs("per Frenzy Charge"),
    "_per_power_charge": _needs("per Power Charge"),
    "_per_endurance_charge": _needs("per Endurance Charge"),
    "_per_rage": _needs("per Rage"),
    "_per_sacrificial_flame": _needs("per Sacrificial Flame"),
    "_per_3_life_cost": _needs("per 3 Life Cost"),
    "_per_50_ward_cost": _needs("per 50 Runic Ward Cost"),
    "_per_shaper_item_equipped": _needs("per Shaper Item Equipped"),
    "_per_1%_chill_effect_on_enemy": _needs("per 1% Chill Magnitude on enemy"),
    "_per_level": _needs("per Level"),
    "_with_bear_skills": {"tags": ("Bear",)},
    "_per_different_grenade_type_fired_in_past_8_seconds": _needs("for every different Grenade fired in the past 8 seconds"),
}
_RANDOM_SUFFIX = {"": {}, "_with_attacks": _ATTACK, "_while_shapeshifted": _needs(_SHAPESHIFTED),
                  "_per_socketed_rune": _needs("per Rune Socketed in Equipped Items")}


# The ids of the shape `<prefix>_<source>_damage_%_to_convert_to_<type><suffix>` and `..._to_gain_as_<type><suffix>` that exist in the
# client: (prefix, source, suffix) -> types. The ids without a suffix that the client computes itself (its totals) are left out.
_CONVERT = {
    ("active_skill_base", "physical", ""): "lightning cold fire chaos",
    ("active_skill_base", "lightning", ""): "cold fire chaos",
    ("active_skill_base", "cold", ""): "lightning fire chaos",
    ("active_skill_base", "fire", ""): "chaos",
    ("non_skill_base", "physical", ""): "lightning cold fire chaos",
    ("non_skill_base", "lightning", ""): "cold fire chaos",
    ("non_skill_base", "cold", ""): "lightning fire chaos",
    ("non_skill_base", "fire", ""): "lightning cold chaos",
    ("non_skill_base", "chaos", ""): "lightning",
    ("non_skill_base", "elemental", ""): "lightning cold fire chaos",
    ("non_skill_base", "physical", "_per_level"): "chaos",
    ("non_skill", "physical", "_with_bear_skills"): "fire",
    ("non_skill", "lightning", "_with_attacks"): "chaos",
}
_GAIN = {
    ("active_skill_base", "all", ""): "physical lightning cold fire chaos",
    ("active_skill_base", "physical", ""): "lightning cold fire chaos",
    ("non_skill_base", "all", ""): "physical lightning cold fire chaos",
    ("non_skill_base", "non_chaos", ""): "chaos",
    ("non_skill_base", "elemental", ""): "lightning cold fire chaos",
    ("non_skill_base", "physical", ""): "physical lightning cold fire chaos",
    ("non_skill_base", "lightning", ""): "physical cold fire chaos",
    ("non_skill_base", "cold", ""): "physical lightning fire chaos",
    ("non_skill_base", "fire", ""): "physical lightning cold chaos",
    ("non_skill_base", "all", "_with_attacks"): "physical lightning cold fire chaos",
    ("non_skill_base", "all", "_with_strike_skills"): "physical lightning cold fire chaos",
    ("non_skill_base", "all", "_with_spells"): "lightning cold fire chaos",
    ("non_skill_base", "all", "_with_empowered_attacks"): "physical cold fire",
    ("non_skill_base", "all", "_with_skills_that_have_consumed_frenzy_charges"): "lightning cold fire",
    ("non_skill_base", "all", "_with_attacks_vs_burning_enemies"): "fire",
    ("non_skill_base", "all", "_if_used_from_readied"): "physical",
    ("non_skill_base", "all", "_if_revived_recently"): "cold",
    ("non_skill_base", "all", "_if_consumed_endurance_charge_in_past_8_seconds"): "fire",
    ("non_skill_base", "all", "_against_pinned_enemies"): "physical",
    ("non_skill_base", "all", "_while_shapeshifted"): "lightning cold fire",
    ("non_skill_base", "all", "_while_missing_ward"): "lightning cold fire chaos",
    ("non_skill_base", "all", "_while_totem_active"): "lightning cold fire",
    ("non_skill_base", "all", "_while_on_ground_lightning_shock"): "lightning",
    ("non_skill_base", "all", "_while_on_ground_ice_chill"): "cold",
    ("non_skill_base", "all", "_while_on_ground_fire_burn"): "fire",
    ("non_skill_base", "all", "_per_50_ward_cost"): "lightning",
    ("non_skill_base", "all", "_per_sacrificial_flame"): "fire",
    ("non_skill_base", "all", "_per_different_grenade_type_fired_in_past_8_seconds"): "fire",
    ("non_skill_base", "all", "_per_active_undead_minion"): "chaos",
    ("non_skill_base", "physical", "_with_attacks"): "chaos",
    ("non_skill_base", "physical", "_with_empowered_attacks"): "fire",
    ("non_skill_base", "physical", "_vs_dazed_enemies"): "lightning cold",
    ("non_skill_base", "physical", "_vs_chilled_enemies"): "lightning",
    ("non_skill_base", "physical", "_vs_shocked_enemies"): "cold",
    ("non_skill_base", "physical", "_while_at_maximum_power_charges"): "chaos",
    ("non_skill", "all", "_vs_frozen_enemies"): "lightning cold",
    ("non_skill", "all", "_per_3_life_cost"): "chaos",
    ("non_skill", "physical", "_with_attacks"): "lightning cold fire",
    ("non_skill", "physical", "_per_rage"): "fire",
    ("non_skill", "elemental", "_per_shaper_item_equipped"): "chaos",
    ("non_skill", "lightning", "_vs_chilled_enemies"): "cold",
    ("non_skill", "lightning", "_per_power_charge"): "chaos",
    ("non_skill", "cold", "_vs_frozen_enemies"): "fire",
    ("non_skill", "cold", "_per_1%_chill_effect_on_enemy"): "fire",
    ("non_skill", "cold", "_per_frenzy_charge"): "chaos",
    ("non_skill", "fire", "_per_endurance_charge"): "chaos",
}


HULKING_FORM, HULKING_PHYSICAL = "has_hulking_form", 10
FIRE_PER_MANA = "non_skill_base_all_damage_%_to_gain_as_fire_with_non_channelling_spells_per_100_current_mana"


def _vocab():
    out = {}

    def put(stat, *leaves):
        if stat in out:
            raise ValueError(f"stat listed twice: {stat}")
        out[stat] = leaves

    # Conversion and gain. The skill's own percents are the first stage, every other source is the second.
    for role, verb, table in (("convert", "to_convert_to", _CONVERT), ("gain", "to_gain_as", _GAIN)):
        for (prefix, src, suffix), types in table.items():
            stage = SKILL if prefix.startswith("active_skill") else OTHER
            for dst in types.split():
                cells = tuple(t for t in _SOURCES[src] if role == "gain" or t != dst)
                put(f"{prefix}_{src}_damage_%_{verb}_{dst}{suffix}", Leaf(role, (dst,), cells, stage, **_SUFFIX[suffix]))
    put("unique_mace_fire_damage_with_mace_skills_%_to_convert_to_cold", Leaf("convert", ("cold",), ("fire",), weapon_skill=("Mace",)))
    put("unique_sword_physical_damage_with_sword_skills_%_to_convert_to_chaos",
        Leaf("convert", ("chaos",), ("physical",), weapon_skill=("Sword",)))
    put("wolf_and_ice_fragment_non_skill_base_all_damage_%_to_convert_to_lightning",
        *(Leaf("convert", ("lightning",), tuple(t for t in TYPES if t != "lightning"), tags=(tag,)) for tag in ("Wolf", "IceFragment")))
    put("physical_damage_%_to_gain_as_fire_vs_heavy_stunned", Leaf("gain", ("fire",), ("physical",), requires=("against Heavy Stunned Enemies",)))
    put("physical_damage_%_to_gain_as_lightning_vs_electrocuted",
        Leaf("gain", ("lightning",), ("physical",), requires=("against Electrocuted Enemies",)))
    put("non_skill_base_all_damage_%_to_gain_as_cold_fire_lightning", Leaf("gain", ELEMENTS, TYPES))
    put("non_skill_physical_damage_%_to_gain_as_each_element_per_spirit_charge",
        Leaf("gain", ELEMENTS, ("physical",), requires=("per Spirit Charge",)))
    put("local_non_skill_physical_damage_%_to_gain_as_each_element_with_attacks_while_have_this_two_handed_hand_weapon",
        Leaf("gain", ELEMENTS, ("physical",), tags=("Attack",), hand=True))
    put("non_skill_all_damage_%_as_fire_if_heat_is_consumed", Leaf("gain", ("fire",), TYPES, requires=("for Skills consuming Heat",)))
    put("active_skill_all_damage_%_as_fire_if_heat_is_consumed", Leaf("gain", ("fire",), TYPES, SKILL, requires=("for Skills consuming Heat",)))
    for n in (1, 2):
        put(f"non_skill_all_damage_%_to_gain_as_fire_+_per_{n}%_attack_block_chance",
            Leaf("gain", ("fire",), TYPES, requires=(f"per {n}% Chance to Block",)))
    put("gain_%_of_damage_as_physical_per_20_life_cost_up_to_40_%", Leaf("gain", ("physical",), TYPES, requires=("per 20 Life cost, up to 40%",), cap=40))
    put("non_skill_unarmed_damage_to_gain_as_fire_1%_per_X_intelligence",
        Leaf("gain", ("fire",), TYPES, tags=("Attack",), requires=("with Unarmed Attacks", "per 1 Intelligence"), per_value=True))
    put("non_skill_base_all_damage_%_to_gain_as_physical_per_10%_missing_mana_permyriad",
        Leaf("gain", ("physical",), TYPES, requires=("per ten percent missing Mana",), divide=100))
    # Stats of a coin, new in build 27615557. The client asks whether Hulking Form is there, so a second one adds nothing (0x2674060).
    put(HULKING_FORM, Leaf("physical_form", ("physical",), TYPES))
    put(FIRE_PER_MANA, Leaf("gain", ("fire",), TYPES, tags=("Spell",), lacks=("Channel",), requires=("per 100 current Mana",)))
    put("spells_gain_%_physical_damage_if_they_cost_life", Leaf("gain", ("physical",), TYPES, tags=("Spell",), requires=("for Spells which cost Life",)))
    for kind, dst in (("chaos", "chaos"), ("phys", "physical")):
        put(f"spells_gain_%_of_damage_as_extra_{kind}_per_curse_on_target",
            Leaf("gain", (dst,), TYPES, tags=("Spell",), requires=("per Curse on target",)))
    put("sacrificed_minion_bow_attacks_gain_%_of_damage_as_extra_physical",
        Leaf("gain", ("physical",), TYPES, tags=("Attack", "Bow"), requires=("for Bow Attacks that Sacrifice a Minion",)))
    put("walking_calamity_non_skill_base_all_damage_%_to_gain_as_fire", Leaf("gain", ("fire",), TYPES, requires=("while Walking Calamity is active",)))
    put("blade_vortex_spectral_blades_gain_damage_%_as_chaos", Leaf("gain", ("chaos",), TYPES, requires=("for Spectral blades",)))
    put("blade_vortex_electified_blades_gain_damage_%_as_lightning", Leaf("gain", ("lightning",), TYPES, requires=("for Electrified blades",)))
    put("windstorm_gain_all_damage_%_as_corresponding_element_if_empowered",
        *(Leaf("gain", (t,), TYPES, requires=(f"for {t.capitalize()} Whirlwinds",)) for t in ELEMENTS))
    put("sand_disk_non_skill_physical_damage_%_to_gain_as_lightning", Leaf("gain", ("lightning",), ("physical",), requires=("for Sand Disks",)))
    put("support_buried_blade_%_damage_to_gain_as_cold_when_consuming_frenzy_charges_for_chilled_ground",
        Leaf("gain", ("cold",), TYPES, requires=("for Skills that have consumed a Frenzy Charge",)))
    put("support_crazed_minions_non_skill_base_all_damage_%_to_gain_as_cold_if_revived_recently",
        Leaf("gain", ("cold",), TYPES, requires=("if one of your Minions has Revived Recently",)))
    put("all_damage_gained_as_cold_instead", Leaf("instead_cold"))
    for suffix, gate in _RANDOM_SUFFIX.items():
        put(f"non_skill_base_all_damage_%_to_gain_as_random_element{suffix}", Leaf("gain_random", ELEMENTS, TYPES, **gate))
    put("non_skill_base_physical_damage_%_to_gain_as_random_element", Leaf("gain_random", ELEMENTS, ("physical",)))
    # Penetration: every percent is added up per type.
    for t in ELEMENTS + ("chaos",):
        put(f"base_reduce_enemy_{t}_resistance_%" if t != "chaos" else "reduce_enemy_chaos_resistance_%", Leaf("pen", (t,)))
        put(f"reduce_enemy_{t}_resistance_with_weapons_%", Leaf("pen", (t,), tags=("Attack",), weapon=True))
        put(f"base_attack_damage_penetrates_{t}_resist_%", Leaf("pen", (t,), tags=("Attack",)))
        put(f"local_{t}_penetration_%", Leaf("pen", (t,), tags=("Attack",), hand=True))
    put("base_penetrate_elemental_resistances_%", Leaf("pen", ELEMENTS))
    put("reduce_enemy_elemental_resistance_%", Leaf("pen", ELEMENTS))
    put("reduce_enemy_elemental_resistance_with_weapons_%", Leaf("pen", ELEMENTS, tags=("Attack",), weapon=True))
    put("base_attack_damage_penetrates_elemental_resist_%", Leaf("pen", ELEMENTS, tags=("Attack",)))
    put("local_elemental_penetration_%", Leaf("pen", ELEMENTS, tags=("Attack",), hand=True))
    put("local_cold_penetration_%_vs_frozen_enemies", Leaf("pen", ("cold",), tags=("Attack",), hand=True, requires=(_FROZEN,)))
    put("local_hits_with_weapon_penetrate_infinite_cold_resistance_on_chilled_monsters",
        Leaf("pen", ("cold",), tags=("Attack",), hand=True, requires=(_CHILLED,), amount=UNBOUNDED))
    put("local_hits_with_this_weapon_penetrate_infinite_lightning_resistance_on_shocked_monsters",
        Leaf("pen", ("lightning",), tags=("Attack",), hand=True, requires=(_SHOCKED,), amount=UNBOUNDED))
    put("melee_damage_penetrates_%_cold_resistance", Leaf("pen", ("cold",), tags=("Melee",)))
    put("penetrate_elemental_resistance_per_frenzy_charge_%", Leaf("pen", ELEMENTS, requires=("per Frenzy Charge",)))
    put("penetrate_elemental_resistance_%_while_shapeshifted", Leaf("pen", ELEMENTS, requires=(_SHAPESHIFTED,)))
    put("elemental_penetration_%_during_flask_effect", Leaf("pen", ELEMENTS, requires=("during any Flask Effect",)))
    put("spells_penetrates_elemental_resist_%_while_on_low_ward", Leaf("pen", ELEMENTS, tags=("Spell",), requires=("while on Low Runic Ward",)))
    put("fire_penetration_%_if_you_have_blocked_recently", Leaf("pen", ("fire",), requires=("if you have Blocked Recently",)))
    put("lightning_penetration_%_while_on_low_mana", Leaf("pen", ("lightning",), requires=("while on Low Mana",)))
    put("cold_penetration_%_vs_chilled_enemies", Leaf("pen", ("cold",), requires=(_CHILLED,)))
    put("damage_penetrates_x%_of_elemental_resistances_per_glory_skill_used_in_last_6_seconds",
        Leaf("pen", ELEMENTS, requires=("for each time you've used a Skill that Requires Glory in the past 6 seconds",), once=True))
    put("critical_strikes_penetrates_%_elemental_resistances_while_affected_by_zealotry",
        Leaf("crit_pen", ELEMENTS, requires=("while affected by Zealotry",)))
    put("non_critical_strikes_penetrate_elemental_resistances_%", Leaf("plain_pen", ELEMENTS))
    put("elemental_penetration_can_go_down_to_override", Leaf("floor", ELEMENTS, amount=PENETRATION_FLOOR))
    # Ignored, replaced and inverted resistances.
    put("cannot_penetrate_or_ignore_elemental_resistances", Leaf("no_pen", ELEMENTS))
    for t in ELEMENTS:
        put(f"hits_ignore_enemy_{t}_resistance", Leaf("ignore", (t,)))
    for t in ELEMENTS + ("chaos",):
        put(f"hits_treat_enemy_{t}_resistance_as_x%", Leaf("resisted_as", (t,)))
    put("critical_strikes_ignore_lightning_resistance", Leaf("crit_ignore", ("lightning",)))
    put("hits_ignore_enemy_fire_resistance_while_you_are_ignited", Leaf("ignore", ("fire",), requires=("while you are Ignited",)))
    for kind in ("elder", "shaper"):
        put(f"hits_ignore_enemy_chaos_resistance_if_all_{kind}_items_equipped",
            Leaf("ignore", ("chaos",), requires=(f"if all Equipped Items are {kind.capitalize()} Items",)))
    put("hits_ignore_elemental_resistances_vs_frozen_enemies", Leaf("ignore_positive", ELEMENTS, requires=(_FROZEN,)))
    put("critical_strikes_ignore_elemental_resistances", Leaf("crit_ignore", ELEMENTS))
    put("critical_strikes_ignore_positive_elemental_resistances", Leaf("crit_ignore_positive", ELEMENTS))
    put("treat_enemy_resistances_as_negated_on_elemental_damage_hit_%_chance", Leaf("negate", ELEMENTS))
    put("empowered_skills_treat_enemy_resistances_as_negated_on_elemental_damage_hit_%_chance",
        Leaf("negate", ELEMENTS, requires=("for Empowered Skills",)))
    put("treat_frozen_enemy_monster_resistances_as_inverted", Leaf("negate", ELEMENTS, requires=(_FROZEN,), amount=100))
    return out


VOCAB = _vocab()
ROLES = frozenset(leaf.role for leaves in VOCAB.values() for leaf in leaves)

# Skill stats the conversion catalog refuses and that do not change the hit's own damage types.
NOT_CONVERSION = {
    "exploit_debuff_attack_damage_to_convert_to_magnitude_%":
        "turns attack damage into the magnitude of a debuff (Broken Stance): the hit's damage types do not change",
}
# Roles whose rule holds a model choice of this engine.
MODEL_CHOICES = {
    "gain_random": "the client does not compute which element is picked; a third of the percent to each is a model choice",
}
SKILL_KIND = "applies to one kind of skill only"
# No client function found computes with these (scripts/check_damage_conversion_exe.py). PRESENCE_ONLY: the client only asks whether the
# attacker has the stat; TEXT_ONLY: not even that. Their rule is the form of the description text.
PRESENCE_ONLY = frozenset((
    "cold_penetration_%_vs_chilled_enemies",
    "non_skill_all_damage_%_to_gain_as_lightning_vs_frozen_enemies",
    "non_skill_base_all_damage_%_to_gain_as_fire_with_attacks_vs_burning_enemies",
    "non_skill_base_all_damage_%_to_gain_as_physical_against_pinned_enemies",
    "non_skill_base_physical_damage_%_to_gain_as_cold_vs_dazed_enemies",
    "non_skill_base_physical_damage_%_to_gain_as_cold_vs_shocked_enemies",
    "non_skill_base_physical_damage_%_to_gain_as_lightning_vs_chilled_enemies",
    "non_skill_base_physical_damage_%_to_gain_as_lightning_vs_dazed_enemies",
    "non_skill_cold_damage_%_to_gain_as_fire_per_1%_chill_effect_on_enemy",
    "non_skill_cold_damage_%_to_gain_as_fire_vs_frozen_enemies",
    "non_skill_lightning_damage_%_to_gain_as_cold_vs_chilled_enemies",
    "physical_damage_%_to_gain_as_fire_vs_heavy_stunned",
    "physical_damage_%_to_gain_as_lightning_vs_electrocuted",
    "spells_gain_%_of_damage_as_extra_chaos_per_curse_on_target",
    "spells_gain_%_of_damage_as_extra_phys_per_curse_on_target",
    "support_crazed_minions_non_skill_base_all_damage_%_to_gain_as_cold_if_revived_recently",
))
TEXT_ONLY = frozenset((
    "blade_vortex_electified_blades_gain_damage_%_as_lightning",
    "blade_vortex_spectral_blades_gain_damage_%_as_chaos",
    "critical_strikes_ignore_elemental_resistances",
    "critical_strikes_ignore_lightning_resistance",
    "critical_strikes_ignore_positive_elemental_resistances",
    "hits_ignore_elemental_resistances_vs_frozen_enemies",
    "local_cold_penetration_%_vs_frozen_enemies",
    "local_hits_with_this_weapon_penetrate_infinite_lightning_resistance_on_shocked_monsters",
    "local_hits_with_weapon_penetrate_infinite_cold_resistance_on_chilled_monsters",
    "non_skill_all_damage_%_to_gain_as_cold_vs_frozen_enemies",
    "sacrificed_minion_bow_attacks_gain_%_of_damage_as_extra_physical",
    "support_buried_blade_%_damage_to_gain_as_cold_when_consuming_frenzy_charges_for_chilled_ground",
    "treat_frozen_enemy_monster_resistances_as_inverted",
    "walking_calamity_non_skill_base_all_damage_%_to_gain_as_fire",
    "windstorm_gain_all_damage_%_as_corresponding_element_if_empowered",
))
FROM_TEXT = "the form comes from the description text: no client function found computes this stat"
# Conditions that are answered for a part only.
IN_PART = {
    "with Unarmed Attacks": "read, but the hit model has no Unarmed attack: an Attack needs a worn weapon",
    "per 100 current Mana": "counted at full Mana",
    "per 50 Runic Ward Cost": "read from the skill's own Ward cost: modifiers of the cost are not read",
    "per 1% Chill Magnitude on enemy": "the average magnitude times the share of time Chilled is a model choice",
}


def settle(refused):
    """The refusals of `catalog.skill_conversions` left after this vocabulary: [(stat, reason)]."""
    return [(s, why) for s, why in refused if s not in VOCAB and s not in NOT_CONVERSION]


def _status(stat, evaluated, declared, needs_mana):
    """(status, reader, reason) of a vocabulary stat for the coverage record."""
    seen = []
    for leaf in VOCAB[stat]:
        words = [w for w in leaf.requires if w != "per Level"]
        open_ = [w for w in words if not evaluated(w)]
        if leaf.role in MODEL_CHOICES:
            seen.append(("partial", READER, MODEL_CHOICES[leaf.role]))
        elif open_:
            seen.append(("conditional", READER, "needs a condition nothing evaluates: " + "; ".join(open_)))
        elif any(w in IN_PART for w in words):
            seen.append(("partial", READER, next(IN_PART[w] for w in words if w in IN_PART)))
        elif leaf.weapon_skill or set(leaf.tags) & {"Bear", "Wolf", "IceFragment"}:
            seen.append(("partial", READER, SKILL_KIND))
        elif any(needs_mana(w) for w in words):
            seen.append(("partial", READER, "a condition is derived only with the opt-in mana model: " + "; ".join(words)))
        elif any(declared(w) for w in words):
            seen.append(("modeled_declared", READER + "; scenario input declared", ""))
        else:
            seen.append(("modeled", READER, ""))
    status, reader, reason = seen[0]
    if status in ("modeled", "modeled_declared") and stat in PRESENCE_ONLY | TEXT_ONLY:
        reason = FROM_TEXT
    return status, reader, reason


# Damage taken as another type: read by the opt-in defence stats (`defence_stats=True`, `incoming.converted`), whose rule is the client's:
# the source type keeps 100 less the sum (0 to 100), every target gets its own percent unscaled (RVA 0x26e8d90, 0x26e9c90).
TAKEN_AS_READER = "combat/defence_taken.py, combat/incoming.py (opt-in defence stats, survival)"
TAKEN_AS = tuple(f"{src}_hit_and_dot_damage_%_taken_as_{dst}" for src in ("physical", "fire", "cold", "lightning")
                 for dst in ("fire", "cold", "lightning", "chaos") if src != dst and (src == "physical" or dst != "chaos"))


def claims(evaluated, declared, needs_mana):
    """{stat: (status, reader, reason)} of every vocabulary stat and of the damage taken as stats. The three functions judge a condition
    wording as the coverage record does."""
    return {**{stat: _status(stat, evaluated, declared, needs_mana) for stat in VOCAB},
            **{stat: ("modeled", TAKEN_AS_READER, "") for stat in TAKEN_AS}}


# ---------------------------------------------------------------------------------------------------------------------
# Snapshot
# ---------------------------------------------------------------------------------------------------------------------
_PATTERN = re.compile("^(?:" + "|".join(re.escape(s) for s in sorted(VOCAB)) + ")$")
# Refusals of the support catalog this model lifts: the reasons that come from vocabulary stats.
_NO_ROW = "no modeled stat"
_PEN_ROW = "penetration not read by the hit"


def support_reasons(verdict, client=None):
    """Why a support of `hit_supports.survey_v3(catalog="v4")` stays out: its refusals that do not come from a vocabulary stat. An implicit
    stat the support grammar calls neutral or ignored (`chaos_damage_can_shock`: an ailment, not the hit) keeps nothing out."""
    rec, classes = verdict["rec"], verdict["classes"]
    if rec is None:
        return list(verdict["reasons"])
    from . import hit_supports
    own = {s for s in classes if s in VOCAB} | {s for s in rec["implicit"] if s in VOCAB}
    if not own:
        return list(verdict["reasons"])
    left, _, _ = hit_supports._scan({**rec, "implicit": [
        s for s in rec["implicit"] if s not in VOCAB
        and hit_supports.stat_class(s, client, rec.get("id"), "v4")["status"] not in ("neutral", "ignored")]}, "v4")
    left += [c["reason"] for s, c in classes.items() if c["status"] == "refused" and s not in VOCAB]
    lifted = {c["reason"] for s, c in classes.items() if c["status"] == "refused"} | {_NO_ROW, _PEN_ROW, "implicit stats"}
    left += [r for r in verdict["reasons"] if r not in lifted]
    return list(dict.fromkeys(left))


def admitted(survey, client):
    """The effect ids of a `hit_supports.survey_v3(catalog="v4")` that only vocabulary stats kept out."""
    out = []
    for eid, v in survey.items():
        if v["modeled"] or v["rec"] is None or support_reasons(v, client):
            continue
        if (any(s in VOCAB for s in list(v["classes"]) + list(v["rec"]["implicit"]))
                and not any(c["status"] == "gate" for c in v["classes"].values())):
            out.append(eid)
    return sorted(out)


def project_supports(tables, client):
    """[{effect_id, level, stats, mods, cost_pct, allowed, excluded}] of the supports the vocabulary admits. `mods` are the rows the
    support catalog reads (`hit_supports.v3_rows`), `stats` the vocabulary stats."""
    from . import hit_supports
    out, survey = [], hit_supports.survey_v3(tables, client, "v4")
    for eid in admitted(survey, client):
        rec, classes = survey[eid]["rec"], survey[eid]["classes"]
        for lv in rec["levels"]:
            pairs = [tuple(p) for p in rec["constants"]] + [tuple(p) for p in lv["float_stats"] + lv["additional_stats"]]
            stats = [[s, x] for s, x in pairs if s in VOCAB] + [[s, 1] for s in rec["implicit"] if s in VOCAB]
            mods = [{"stat": k, "name": classes[k]["name"], "kind": classes[k]["kind"], "value": x, "types": classes[k]["types"],
                     "tags": list(classes[k]["tags"]), "requires": list(classes[k]["requires"]), "part": classes[k]["part"],
                     "source": classes[k]["source"], **({"ramp": classes[k]["ramp"]} if "ramp" in classes[k] else {})}
                    for k, x in sorted(pairs) if k not in VOCAB and classes[k]["status"] == "modeled"]
            out.append({"effect_id": eid, "level": lv["level"], "stats": sorted(stats), "mods": mods, "cost_pct": lv["cost_pct"],
                        "allowed": rec["allowed"], "excluded": rec["excluded"]})
    return sorted(out, key=lambda r: (r["effect_id"], r["level"]))


def project_skills(tables, levels, parts):
    """[{effect_id, level, part, stats: [[stat, value], ...]}] of the skill levels and parts with a vocabulary stat. A later part also has
    the primary set's stats, as in `skill_conversions`."""
    from .skill_conversions import _hits, _stat_ids
    ids = _stat_ids(tables)
    primary, out = {}, []

    def add(row, part, found):
        totals = {}
        for stat, value in found:
            totals[stat] = totals.get(stat, 0) + value
        if totals:
            out.append({"effect_id": row["effect_id"], "level": row["level"], "part": part, "stats": sorted([s, v] for s, v in totals.items())})

    for lv in levels:
        found = _hits(tables, ids, lv["set_row"], lv["stat_level_row"], _PATTERN)
        primary[lv["effect_id"], lv["level"]] = found
        add(lv, 1, found)
    for p in parts:
        add(p, p["part"], _hits(tables, ids, p["set_row"], p["stat_level_row"], _PATTERN) + primary[p["effect_id"], p["level"]])
    return out


def capture(install, tools, links2=False):
    from ..chayula.client import read_tables
    from . import client_stats, debuffs
    from .stat_sets import project_parts
    from .typed_damage import build
    inputs = read_tables(install, tools, typed3=True, links2=links2)
    data = build(inputs, "catalog.typed_damage/4" if links2 else "catalog.typed_damage/3", links2=links2)
    tables = inputs[-1]["tables"]
    client = client_stats.load_support(client_stats.capture(install, tools), client_stats.capture_support(install, tools))
    supports = project_supports(tables, client)
    held = {s["effect_id"] for s in supports}
    return {"schema": SCHEMA, "sources": data["sources"], "skills": project_skills(tables, data["levels"], project_parts(tables, data["levels"])),
            "supports": supports, "families": debuffs.capture_families(install, tools, held)}


@dataclass(frozen=True)
class Snapshot:
    """skills: {(effect, level, part): ((stat, value), ...)}; supports: {(effect, level): entry}; families: {category: (support id, ...)} of
    the categories that hold one of the supports."""

    skills: dict
    supports: dict
    families: dict
    sources: dict = field(default_factory=dict)


def load(snapshot, digest):
    """The `Snapshot` of a captured snapshot; ValueError when it is not the pinned one or malformed."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or not isinstance(snapshot.get("skills"), list)
            or not isinstance(snapshot.get("supports"), list) or not isinstance(snapshot.get("families"), dict) or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale damage conversion snapshot")
    skills, supports = {}, {}
    for r in snapshot["skills"]:
        skills[r["effect_id"], r["level"], r["part"]] = _stats(r)
    for r in snapshot["supports"]:
        supports[r["effect_id"], r["level"]] = {**r, "stats": _stats(r)}
    if len(skills) != len(snapshot["skills"]) or len(supports) != len(snapshot["supports"]):
        raise ValueError("duplicate damage conversion row")
    return Snapshot(skills, supports, {f: tuple(ids) for f, ids in snapshot["families"].items()}, snapshot.get("sources") or {})


def _stats(row):
    stats = tuple((s, v) for s, v in row["stats"])
    if not stats or any(s not in VOCAB or type(v) is not int for s, v in stats):
        raise ValueError("malformed damage conversion stats")
    return stats


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    print(snap["sources"]["steam_build"], content_hash(snap), len(snap["skills"]), "skill rows,",
          len({r["effect_id"] for r in snap["supports"]}), "supports")
