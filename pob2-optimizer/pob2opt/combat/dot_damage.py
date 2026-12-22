"""The hit model's conditional damage rows in skill damage over time (#315, opt-in, `ClientScorer.score_dot`).

The client puts most of the increased and more damage of a hit into skill damage over time as well (docs/specs/dot-rules.md). The stats without
a condition are in `catalog.dot_rules`. This module takes the others from the rows the hit model already has for the build, so one
declared condition or count (`Build.conditions`, `Build.counts`, or a state of `score_uptime`) moves the hit and the damage over time together.

`TERMS` names the stats by the client function that adds them, because that function decides the damage types, the flag of the skill
that lets them in, and the rounding. `GATED` names the stats a function reads behind a gate no model here has. A damage row in neither is one no damage over
time formula names (`scripts/check_dot_formulas.py` checks that against the executable's stat index), so it is for hits only.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from . import conditions, modifiers

# {term: (increased stats, more stats)}. "stable" and "all": every type; "spell" and "projectile": every type, when the skill's stat set
# lets those modifiers in; the others: their own type, "elemental" for fire, cold and lightning.
TERMS = {
    "stable": (
        ("attack_skills_damage_+%_while_holding_shield", "channelled_skill_damage_+%", "channelled_skill_damage_+%_per_10_devotion",
         "damage_+%_per_15_dex", "damage_+%_per_15_strength", "damage_+%_per_5_of_your_lowest_attribute", "damage_+%_per_equipped_magic_item",
         "damage_+%_while_affected_by_a_herald", "damage_+%_while_wielding_wand", "damage_+%_with_bow_skills", "damage_+%_with_herald_skills",
         "damage_+%_with_movement_skills", "damage_+%_with_shield_skills", "fissure_skill_damage_+%", "fragment_skill_damage_+%",
         "warcry_damage_+%"),
        ("vivisection_damage_+%_final", "support_additional_fissures_damage_+%_final", "support_ancestral_call_damage_+%_final",
         "support_auto_shotgun_damage_+%_final", "support_echoing_cry_damage_+%_final", "support_hourglass_damage_+%_final",
         "support_lingering_mirage_damage_+%_final", "support_meginord_damage_+%_final", "support_mobility_damage_+%_final",
         "support_multiple_damage_+%_final", "support_nova_projectiles_damage_+%_final", "support_overpower_damage_+%_final",
         "support_reduced_duration_damage_+%_final", "support_rigwald_damage_+%_final_in_weapon_set_one",
         "support_rigwald_damage_+%_final_in_weapon_set_two", "support_short_fuse_damage_+%_final", "support_spell_cascade_damage_+%_final",
         "support_spiral_projectiles_damage_+%_final", "support_unstable_earth_damage_+%_final", "support_zerphis_legacy_damage_+%_final")),
    "all": (
        ("attack_damage_+%_if_been_heavy_stunned_recently", "attack_damage_+%_if_youve_shapeshifted_to_animal_recently",
         "attack_damage_+%_while_moving", "damage_+%_if_applied_damage_ailment_past_8_seconds",
         "damage_+%_if_consumed_frenzy_charge_in_past_8_seconds", "damage_+%_if_enemy_killed_recently",
         "damage_+%_if_extracted_impale_past_8_seconds", "damage_+%_if_golem_summoned_in_past_8_seconds",
         "damage_+%_if_have_crit_in_past_8_seconds", "damage_+%_if_triggered_skill_recently", "damage_+%_if_used_life_flask_in_past_8_seconds",
         "damage_+%_if_you_have_consumed_a_corpse_recently", "damage_+%_if_you_have_frozen_enemy_recently",
         "damage_+%_if_you_have_shocked_recently", "damage_+%_if_you_have_used_a_skill_from_readied_stance_recently",
         "damage_+%_per_1%_block_chance", "damage_+%_per_active_curse_on_self", "damage_+%_per_combo_consumed",
         "damage_+%_per_endurance_charge", "damage_+%_per_frenzy_charge", "damage_+%_per_power_charge",
         "damage_+%_per_hazard_triggered_in_last_8_seconds_up_to_50%", "damage_+%_per_warcry_used_recently", "damage_+%_when_on_low_life",
         "damage_+%_while_5_blade_pillar_in_presence", "damage_+%_while_in_presence_of_companion", "damage_+%_while_leeching",
         "damage_+%_while_life_leeching", "damage_+%_while_on_low_mana", "damage_+%_while_shapeshifted", "damage_+%_while_using_charm",
         "damage_+%_with_invocated_spells", "damage_while_no_frenzy_charges_+%", "empowered_attack_damage_+%", "plant_skill_damage_+%"),
        ("knight_damage_+%_final_when_there_is_exactly_one_rare_or_unique_enemy_in_your_presence", "knight_damage_+%_final_while_surrounded",
         "unique_helmet_damage_+%_final_per_warcry_exerting_action", "support_deadly_heralds_damage_+%_final",
         "support_djinn_lineage_damage_+%_final_per_different_command_in_last_8_seconds",
         "support_charge_inhibitor_damage_+%_final_if_you_have_charge", "support_culmination_damage_+%_final_per_combo_stack",
         "support_executioner_damage_+%_final_while_on_low_life", "support_infusion_inhibitor_damage_+%_final_if_you_have_infusion",
         "support_uhtreds_chalice_damage_+%_final_if_used_life_flask_in_past_8_seconds")),
    "spell": (
        ("spell_damage_+%_during_mana_flask_effect", "spell_damage_+%_for_each_different_non_instant_attack_youve_used_in_the_past_8_seconds",
         "spell_damage_+%_if_have_consumed_infusion_recently", "spell_damage_+%_if_have_crit_in_past_8_seconds",
         "spell_damage_+%_if_have_crit_recently", "spell_damage_+%_if_minion_died_recently", "spell_damage_+%_if_used_mana_flask_in_past_8_seconds",
         "spell_damage_+%_per_100_maximum_mana", "spell_damage_+%_per_10_int", "spell_damage_+%_per_10_spirit", "spell_damage_+%_per_10_strength",
         "spell_damage_+%_per_10_unreserved_spirit", "spell_damage_+%_per_200_mana_spent_recently", "spell_damage_+%_per_5%_block_chance",
         "spell_damage_+%_per_level", "spell_damage_+%_per_power_charge", "spell_damage_+%_while_dual_wielding", "spell_damage_+%_while_es_full",
         "spell_damage_+%_while_holding_shield", "spell_damage_+%_while_no_mana_reserved", "spell_damage_+%_while_shocked",
         "spell_damage_+%_while_wielding_martial_weapon", "spell_damage_+%_while_you_have_arcane_surge",
         "spell_damage_+%_with_spells_that_cost_life", "spell_staff_damage_+%", "triggered_spell_spell_damage_+%"),
        ("support_spell_damage_+%_final_while_above_90%_maximum_mana", "ascendancy_shaman_spell_damage_+%_final_per_2_rage")),
    "projectile": (
        ("projectile_damage_+%_if_youve_dealt_melee_hit_recently", "projectile_damage_+%_per_power_charge",
         "projectile_damage_+%_with_spears_while_there_no_enemies_surrounding_you"),
        ("support_retreating_assault_projectile_damage_+%_final_if_melee_hit_in_past_4_seconds",
         "support_retreating_assault_projectile_damage_+%_final_if_melee_hit_in_past_8_seconds")),
    "physical": (
        ("physical_damage_+%_per_10_rage", "physical_damage_+%_per_blind_enemy_in_your_presence",
         "physical_damage_+%_while_affected_by_herald_of_blood", "physical_damage_+%_while_affected_by_herald_of_purity",
         "physical_damage_+%_while_frozen", "physical_damage_+%_while_shapeshifted"), ()),
    "elemental": (
        ("elemental_damage_+%_if_cursed_enemy_killed_recently", "elemental_damage_+%_if_enemy_chilled_recently",
         "elemental_damage_+%_if_enemy_ignited_recently", "elemental_damage_+%_if_enemy_shocked_recently", "elemental_damage_+%_per_10_devotion",
         "elemental_damage_+%_per_frenzy_charge", "elemental_damage_+%_per_level", "elemental_damage_+%_per_stackable_unique_jewel",
         "elemental_damage_+%_while_shapeshifted", "elemental_damage_with_attack_skills_+%",
         "elemental_damage_with_attack_skills_+%_if_used_flask_in_past_8_seconds", "elemental_damage_with_attack_skills_+%_while_using_flask"),
        ("support_elemental_damage_+%_final_per_different_elemental_skill_used_in_the_past_8_seconds",)),
    "fire": (
        ("fire_damage_+%_if_consumed_endurance_charge_in_past_8_seconds", "fire_damage_+%_if_fire_infusion_collected_last_8_seconds",
         "fire_damage_+%_if_you_have_used_a_cold_skill_recently", "fire_damage_+%_per_20_strength", "fire_damage_+%_per_rage",
         "fire_damage_+%_while_affected_by_herald_of_ash", "fire_damage_+%_while_ignited"), ()),
    "cold": (
        ("cold_damage_+%_cold_infusion_collected_last_8_seconds", "cold_damage_+%_if_you_have_used_a_fire_skill_recently",
         "cold_damage_+%_per_1%_block_chance", "cold_damage_+%_per_cold_resistance_above_75", "cold_damage_+%_per_frenzy_charge",
         "cold_damage_+%_while_affected_by_herald_of_ice", "cold_damage_+%_while_off_hand_is_empty", "cold_damage_with_attack_skills_+%"), ()),
    "lightning": (
        ("lightning_damage_+%_if_lightning_infusion_collected_last_8_seconds", "lightning_damage_+%_per_frenzy_charge",
         "lightning_damage_+%_per_lightning_resistance_above_75", "lightning_damage_+%_while_5_blade_pillar_in_presence",
         "lightning_damage_+%_while_affected_by_herald_of_thunder"), ()),
    "chaos": (
        ("chaos_damage_+%_per_equipped_corrupted_item", "chaos_damage_+%_per_level", "chaos_damage_+%_while_affected_by_herald_of_agony",
         "chaos_damage_+%_while_affected_by_herald_of_plague"), ()),
}
TERM = {s: (term, kind) for term, pair in TERMS.items() for kind, stats in zip(("INC", "MORE"), pair) for s in stats}
if len(TERM) != sum(len(x) for pair in TERMS.values() for x in pair):
    raise ValueError("a stat is in two terms")

THORNS = "Thorns damage: reaches spells only through a stat this model does not read"
MINION, COMPANION = "minion damage: reaches the player only through a stat this model does not read", \
    "companion damage: reaches the player only through a stat this model does not read"
TOTEM, NO_ROW = "only for a skill used by a Totem", "the game text gives no row the engine reads"
TAKEN = "damage the enemy takes: declare it in Scenario.dot_taken"
ENEMY = "damage the enemy deals"
GATED = {
    **dict.fromkeys(("minion_damage_+%", "minion_damage_+%_if_enemy_hit_recently", "minion_damage_+%_per_100_max_life", "minion_damage_+%_per_5_dex",
                     "minion_damage_+%_per_rage"), MINION),
    **dict.fromkeys(("companion_damage_+%", "companion_damage_+%_per_socketed_idol"), COMPANION),
    **dict.fromkeys(("totem_damage_+%", "totem_damage_+%_per_10_devotion", "totem_damage_+%_per_active_curse_on_self", "totem_damage_+%_per_rage"),
                    TOTEM),
    **dict.fromkeys(("thorns_damage_+%", "thorns_damage_+%_if_blocked_recently", "thorns_damage_+%_if_consumed_endurance_charge_recently"), THORNS),
    "ballista_damage_+%": "only for Ballista skills", "grenade_skill_damage_+%": "only for Grenade skills", "hazard_damage_+%": "only for Hazards",
    "trap_damage_+%": "only for a skill triggered by a Trap", "ambushing_skill_damage_+%": "the client marks it as known to the server only",
    "damage_with_shades_+%": "only for Shades", "detonator_skill_damage_+%": "only for Detonator skills",
    "ascendancy_infiltrator_damage_+%_final_if_detonated_by_detonator": "only for a skill set off by a Detonator",
    "damage_+%_with_shield_skills_per_2%_attack_block": "the client multiplies by the block chance before it halves: the count of the wording gives less",
    **dict.fromkeys(("minion_damage_increases_and_reductions_also_affects_you", "additive_minion_damage_modifiers_apply_to_you_at_150%_value",
                     "companion_damage_increases_and_reductions_also_affects_you", "thorns_damage_modifiers_apply_to_spell_damage",
                     "rage_grants_spell_damage_instead", "projectile_speed_additive_modifiers_also_apply_to_projectile_damage"),
                    "other modifiers that apply to this damage: not read"),
    **dict.fromkeys(("attack_damage_+%_per_active_totem_in_presence", "boosted_skills_damage_+%", "damage_+%_per_1%_increased_item_found_quantity",
                     "damage_+%_per_active_minion", "damage_+%_per_different_companion_in_presence", "damage_+%_per_different_warcry_used_recently",
                     "damage_+%_per_poison_up_to_75%", "on_weapon_global_damage_+%", "physical_damage_per_endurance_charge_+%",
                     "chaos_damage_+%_per_darkness_spent_in_the_past_8_seconds_up_to_30%", "spell_damage_+%_if_youve_reverted_recently",
                     "spell_damage_+%_per_100_max_life_with_non_channelling_skills", "spell_damage_+%_per_100_max_mana_with_non_channelling_skills",
                     "spell_damage_+%_while_companion_in_presence", "spell_damage_+%_per_rage",
                     "bleeding_effect_+%_also_applies_to_blood_ground_physical_damage_over_time",
                     "chaos_damage_over_time_+%_per_x_capped_chaos_damage_resistance_for_growing_peril"), NO_ROW),
    **dict.fromkeys(("base_deal_no_damage", "spell_skills_deal_no_damage", "base_deal_no_spell_damage", "deal_no_elemental_damage",
                     "deal_no_non_physical_damage", "base_deal_no_physical_damage", "deal_no_non_elemental_damage", "deal_no_non_lightning_damage",
                     "movement_skills_deal_no_physical_damage", "base_deal_no_chaos_damage", "local_can_only_deal_damage_with_this_weapon"),
                    "a stat that stops damage: not read, the damage over time may be zero"),
    # effects that give another stat, and damage the enemy takes or deals
    "damage_+%_for_4_seconds_when_you_kill_a_bleeding_enemy": "a buff on kill gives the damage: not read",
    "gain_spell_damage_+%_for_each_second_shapeshifted_capped_when_reverting_for_duration": "a buff on reverting gives the damage: not read",
    "skills_gain_damage_+%_per_sockted_or_adjacent_red_support_gem": "given to each skill by its supports' colours: not read",
    "ascendancy_lich_spells_consume_power_charges_for_spell_damage_+%_final": "given by the Power Charge the spell consumes: not read",
    **dict.fromkeys(("marked_enemy_damage_taken_+%", "jagged_ground_enemy_damage_taken_+%", "enemies_in_chilled_ground_take_+%_fire_damage",
                     "enemies_in_ignited_ground_take_+%_cold_damage", "elemental_ailment_types_apply_damage_taken_+%",
                     "enemies_damage_taken_+%_while_cursed", "unique_crowd_controlled_enemy_damage_taken_-%_final"), TAKEN),
    "pinned_enemies_have_damage_+%": ENEMY,
}
HIT_ONLY = "hits only: no damage over time formula of the client names it"
OTHER_TERM = "not for this damage over time: "
# Stats of a skill's own stat set that change its damage over time and are not read, by effect id.
OWN_UNREAD = {
    "IncineratePlayer": (("incinerate_damage_+%_final_per_stage", "damage per stage"),),
    "CandlemakersIncineratePlayer": (("incinerate_damage_+%_final_per_stage", "damage per stage"),),
    "ContagionPlayer": (("contagion_spread_magnitude_+%_final", "damage of an instance that has spread"),),
    "BladePlungePlayer": (("active_skill_damage_+%_final_while_dual_wielding", "damage while dual wielding"),),
    "VineArrowPlayer": (("plant_skill_damage_+%_final_when_wet", "damage while wet"),),
    "TornadoPlayer": (("active_skill_base_elemental_damage_to_deal_per_minute", "elemental damage of the ground it crosses"),),
    "WorldcutterPlayer": (("world_cutter_damage_+%_final_per_additional_stage", "damage per stage"),),
    "ApplyTangmazuSwarmAuraPlayer": (("flock_damage_over_time_+%_final_per_tangmazu_raven_in_owners_flock", "damage per raven"),),
}


@dataclass(frozen=True)
class Line:
    """A row that holds. source, stat, value: as the stat rows of `combat.dot_rules`; amount: the percent it gives here."""

    source: str
    stat: str
    value: int
    amount: Fraction
    term: str
    kind: str


@dataclass(frozen=True)
class Lines:
    held: tuple = ()
    skipped: tuple = ()  # (source, stat, value, reason)

    def find(self, damage_type, flags):
        """The lines of one damage type. flags: {"spell": bool, "projectile": bool}."""
        names = {"stable", "all", damage_type} | ({"elemental"} if damage_type in ("fire", "cold", "lightning") else set())
        names |= {n for n in ("spell", "projectile") if flags.get(n)}
        return [x for x in self.held if x.term in names]


def _own_kind(entry, types):
    """True or False for a wording that names a kind of skill, None for any other: the skill's own types settle it."""
    info = conditions.classify(entry)
    if info is None or info[1] != "skill" or len(info) != 3:
        return None
    return all(any(t in types for t in conditions.SKILL_VOCAB[w]) for w in info[2])


def _amount(row, conds, counts, types, main):
    """(percent, "") of a row, or (0, reason). A counted entry gives value x count, stopped at the cap its text states (the client: the smaller
    of the cap and the product). A kind of skill is settled by the skill's types, or declared for the main skill."""
    plain = [c for c in row.get("requires") or () if not modifiers.is_counted(c)]
    counted = [c for c in row.get("requires") or () if modifiers.is_counted(c)]
    for entry in plain:
        kind = _own_kind(entry, types)
        if kind is False and not (main and entry in conds):
            return Fraction(0), "needs: " + entry
        if kind is None and entry not in conds:
            return Fraction(0), "condition not declared: " + entry
    if len(counted) > 1:
        return Fraction(0), "several counts not modelled: " + ", ".join(counted)
    if not counted:
        return Fraction(row["value"]), ""
    if counted[0] not in counts:
        return Fraction(0), "count not declared: " + counted[0]
    total, cap = Fraction(row["value"]) * counts[counted[0]], modifiers.CAP.search(counted[0])
    if not total:
        return total, "the count is 0: " + counted[0]
    return (min(total, Fraction(int(cap.group(1)))) if cap and total > 0 else total), ""


def read(rows, vocab, types, weapon_flags, conds, counts, main=True):
    """`Lines` of the hit model's rows for one skill. vocab: the stats read elsewhere (`catalog.dot_rules.VOCAB`), left out here. types: the skill's
    client types; weapon_flags: the flags of the main hand weapon; conds, counts: what holds, in the wordings of the rows."""
    held, skipped, attack = [], [], "Attack" in types
    for row in rows:
        stat, name = row["stat"], row["name"]
        if stat in vocab or not row["value"]:
            continue
        key = (row["source"], stat, row["value"])
        if stat not in TERM:
            if stat in GATED:
                skipped.append((*key, GATED[stat]))
            elif name in modifiers._DAMAGE_NAMES and row["kind"] in ("INC", "MORE"):
                skipped.append((*key, HIT_ONLY))
            continue
        term, kind = TERM[stat]
        why = ""
        if name not in modifiers._DAMAGE_NAMES or row["kind"] != kind or row.get("scale") or row.get("unapplied"):
            why = "the row is not the damage modifier the client reads: " + (row.get("unapplied") or f"{row['kind']} {name}")
        elif not attack and "Attack" in (*row["tags_required"], *row["keywords_required"]):
            why = "needs: attack"
        elif row.get("weapon_class") and not set(row["weapon_class"]) <= set(weapon_flags):
            why = "needs the weapon class: " + "+".join(row["weapon_class"])
        amount = Fraction(0)
        if not why:
            amount, why = _amount(row, conds, counts, types, main)
        if why:
            skipped.append((*key, why))
        else:
            held.append(Line(*key, amount, term, kind))
    return Lines(tuple(held), tuple(skipped))


def raw_unread(stats, seen):
    """[(source, stat, value, reason)] of raw stat rows this module knows but the hit model has no row for. seen: {(source, stat)} already told."""
    return [(s, st, v, GATED.get(st) or NO_ROW) for s, st, v in stats if v and (st in GATED or st in TERM) and (s, st) not in seen]


def asked(rows, vocab, types):
    """The wordings the rows ask for that a condition or a count could settle, for `modifiers.record_requires` (`score_uptime`)."""
    out = set()
    for row in rows:
        if row["stat"] in TERM and row["stat"] not in vocab and not row.get("unapplied"):
            if "Attack" in types or "Attack" not in (*row["tags_required"], *row["keywords_required"]):
                out |= {c for c in row.get("requires") or () if _own_kind(c, types) is None}
    return out


def whole(factor):
    """A factor as the client holds it between two functions: a whole percent, half away from zero."""
    percent = max(Fraction(factor), Fraction(0)) * 100 - 100
    n = int(abs(percent) + Fraction(1, 2))
    return Fraction(100 + (n if percent >= 0 else -n), 100)


def product(factors):
    out = Fraction(1)
    for percent in factors:
        out *= max(Fraction(100) + percent, Fraction(0)) / 100
    return out


def more(parts, flags):
    """The more factor of skill damage over time. parts: {term: [percent, ...]}, with "dot" for more damage over time. Each function of the client
    returns a whole percent, and the inner ones feed the outer: stable into all, spell and projectile into the skill's own term."""
    def term(name, *inner):
        out = product(parts.get(name, ()))
        for factor in inner:
            out *= factor
        return whole(out)
    skill = [term(n) for n in ("projectile", "spell") if flags.get(n)]
    total = term("dot") * term("all", term("stable")) * term("skill", *skill)
    for name in ("elemental", "physical", "fire", "cold", "lightning", "chaos"):
        total *= term(name)
    return total
