# Defensive stat families (client build, stat lexicon 4)

Passive nodes and mods that carry each stat id; a stat counts once per node or mod (a stat on both counts in both columns).

## Summary

| family | outcome | stats | nodes | mods |
|---|---|---:|---:|---:|
| damage taken as another type | read by the survival model (opt-in) | 15 | 8 | 24 |
| damage taken as another type | refused by the lexicon | 2 | 1 | 1 |
| damage taken as another type | row, no defence or survival consumer | 6 | 1 | 7 |
| recoup | read by the survival model (opt-in) | 10 | 45 | 72 |
| recoup | refused by the lexicon | 7 | 3 | 5 |
| recoup | refused with a reason | 1 | 13 | 1 |
| recoup | row, no defence or survival consumer | 8 | 3 | 11 |
| damage taken modifiers | read by the defence totals | 8 | 178 | 38 |
| damage taken modifiers | read by the survival model (opt-in) | 22 | 5 | 51 |
| damage taken modifiers | refused by the lexicon | 33 | 24 | 176 |
| damage taken modifiers | row, no defence or survival consumer | 34 | 16 | 32 |
| block chance and effect | read by the survival model (opt-in) | 13 | 95 | 46 |
| block chance and effect | refused by the lexicon | 29 | 2 | 95 |
| block chance and effect | refused with a reason | 8 | 0 | 13 |
| block chance and effect | row, no defence or survival consumer | 49 | 12 | 45 |
| deflection | read by the survival model (opt-in) | 6 | 68 | 30 |
| deflection | refused by the lexicon | 6 | 4 | 3 |
| deflection | row, no defence or survival consumer | 14 | 6 | 8 |
| on block, on hit, on kill recovery | refused by the lexicon | 120 | 44 | 278 |
| on block, on hit, on kill recovery | refused with a reason | 19 | 22 | 10 |
| on block, on hit, on kill recovery | row, no defence or survival consumer | 143 | 116 | 213 |
| stun and ailment threshold | refused by the lexicon | 16 | 12 | 12 |
| stun and ailment threshold | refused with a reason | 15 | 202 | 87 |
| stun and ailment threshold | row, no defence or survival consumer | 16 | 16 | 14 |
| ailment and stun avoidance | read by the defence totals | 8 | 29 | 1 |
| ailment and stun avoidance | read by the recovery model | 1 | 2 | 0 |
| ailment and stun avoidance | refused by the lexicon | 39 | 18 | 21 |
| ailment and stun avoidance | refused with a reason | 10 | 1 | 55 |
| ailment and stun avoidance | row, no defence or survival consumer | 183 | 173 | 200 |
| leech | read by the defence totals | 2 | 4 | 1 |
| leech | refused by the lexicon | 11 | 0 | 74 |
| leech | refused with a reason | 7 | 52 | 6 |
| leech | row, no defence or survival consumer | 36 | 23 | 64 |
| regeneration, recharge, recovery rate | read by the defence totals | 5 | 3 | 3 |
| regeneration, recharge, recovery rate | read by the recovery model | 23 | 74 | 40 |
| regeneration, recharge, recovery rate | refused by the lexicon | 94 | 65 | 182 |
| regeneration, recharge, recovery rate | row, no defence or survival consumer | 163 | 311 | 279 |
| maximum resistances and resistances | read by the defence totals | 66 | 145 | 454 |
| maximum resistances and resistances | refused by the lexicon | 30 | 15 | 19 |
| maximum resistances and resistances | row, no defence or survival consumer | 56 | 137 | 99 |
| pools and conversion | read by the defence totals | 87 | 572 | 588 |
| pools and conversion | refused by the lexicon | 244 | 337 | 810 |
| pools and conversion | refused with a reason | 4 | 1 | 5 |
| pools and conversion | row, no defence or survival consumer | 407 | 603 | 320 |

## damage taken as another type

The 8 largest groups of each outcome; the rest are counted in one row.

| outcome | detail | stats | nodes | mods | examples |
|---|---|---:|---:|---:|---|
| read by the survival model (opt-in) | text:percent:physical_damage_from_hits_taken_as_cold_damage | 1 | 0 | 5 | physical_damage_taken_%_as_cold |
| read by the survival model (opt-in) | text:percent:physical_damage_from_hits_taken_as_fire_damage | 1 | 0 | 4 | physical_damage_taken_%_as_fire |
| read by the survival model (opt-in) | text:percent:physical_damage_from_hits_taken_as_lightning_damage | 1 | 0 | 4 | physical_damage_taken_%_as_lightning |
| read by the survival model (opt-in) | text:percent:physical_damage_taken_as_fire_damage | 1 | 3 | 1 | physical_hit_and_dot_damage_%_taken_as_fire |
| read by the survival model (opt-in) | text:percent:physical_damage_from_hits_taken_as_chaos_damage | 1 | 0 | 3 | physical_damage_taken_%_as_chaos |
| read by the survival model (opt-in) | text:percent:fire_damage_from_hits_taken_as_physical_damage | 1 | 0 | 2 | base_fire_hit_damage_taken_%_as_physical |
| read by the survival model (opt-in) | text:percent:elemental_damage_from_hits_taken_as_chaos_damage | 1 | 0 | 2 | elemental_damage_taken_%_as_chaos |
| read by the survival model (opt-in) | text:percent:cold_damage_taken_as_fire_damage | 1 | 1 | 0 | cold_hit_and_dot_damage_%_taken_as_fire |
| read by the survival model (opt-in) | (other groups) | 7 | 4 | 3 | |
| refused by the lexicon | text is not a sentence shape the grammar reads | 2 | 1 | 1 | base_fire_hit_damage_taken_%_as_physical_value_negated, body_armour_grants_x_physical_damage_taken_%_as_fire |
| row, no defence or survival consumer | bleeding_damage_on_self_taken_as_fire_instead | 1 | 0 | 2 | bleeding_damage_on_self_taken_as_fire_instead |
| row, no defence or survival consumer | text:percent:physical_damage_from_hits_taken_as_damage_of_a_random_ele | 1 | 1 | 1 | physical_damage_from_hits_%_taken_as_random_element |
| row, no defence or survival consumer | text:percent:non_fire_damage_is_taken_as_fire_damage | 1 | 0 | 1 | all_damage_taken_%_as_fire_damage |
| row, no defence or survival consumer | text:percent:chaos_damage_from_hits_taken_as_damage_of_a_random_elemen | 1 | 0 | 1 | chaos_damage_from_hits_%_taken_as_random_element |
| row, no defence or survival consumer | text:percent:maximum_energy_shield_taken_as_physical_damage_on_minion_ | 1 | 0 | 1 | maximum_es_taken_as_physical_damage_on_minion_death_% |
| row, no defence or survival consumer | text:percent:volatility_physical_damage_taken_as_cold_damage | 1 | 0 | 1 | volatility_physical_damage_taken_%_as_cold |

## recoup

The 8 largest groups of each outcome; the rest are counted in one row.

| outcome | detail | stats | nodes | mods | examples |
|---|---|---:|---:|---:|---|
| read by the survival model (opt-in) | LifeRecoup | 1 | 26 | 14 | damage_taken_goes_to_life_over_4_seconds_% |
| read by the survival model (opt-in) | DamageTakenRecoupedAsLifeManaEnergyShield | 1 | 1 | 38 | damage_taken_goes_to_life_mana_es_over_4_seconds_% |
| read by the survival model (opt-in) | ManaRecoup | 1 | 4 | 17 | damage_taken_goes_to_mana_% |
| read by the survival model (opt-in) | text:percent:physical_damage_taken_recouped_as_life | 1 | 6 | 0 | physical_damage_taken_recouped_as_life_% |
| read by the survival model (opt-in) | text:percent:elemental_damage_taken_recouped_as_energy_shield | 1 | 4 | 0 | recoup_%_elemental_damage_as_energy_shield |
| read by the survival model (opt-in) | text:percent:damage_taken_recouped_as_life | 1 | 3 | 0 | x%_of_damage_taken_while_channelling_recouped_as_life |
| read by the survival model (opt-in) | text:percent:cold_damage_taken_recouped_as_life | 1 | 0 | 1 | cold_damage_taken_goes_to_life_over_4_seconds_% |
| read by the survival model (opt-in) | text:percent:elemental_damage_taken_recouped_as_life | 1 | 1 | 0 | elemental_damage_taken_%_recouped_as_life |
| read by the survival model (opt-in) | (other groups) | 2 | 0 | 2 | |
| refused by the lexicon | text is not a sentence shape the grammar reads | 3 | 3 | 1 | minion_damage_taken_%_recouped_as_their_life, recoup_%_of_damage_taken_by_your_shades_as_life, x%_damage_taken |
| refused by the lexicon | description covers several stats | 2 | 0 | 2 | chance_%_for_life_mana_recoup_speed_+%_from_stat, life_mana_recoup_speed_+%_from_chance |
| refused by the lexicon | item-local stat | 2 | 0 | 2 | charm_x%_of_chaos_damage_from_hits_prevented_recouped_as_life_and_mana_during_effect, local_flask_damage_taken |
| refused with a reason | recoup speed: the client gives no duration to scale | 1 | 13 | 1 | recoup_speed_+% |
| row, no defence or survival consumer | text:percent:physical_damage_prevented_recouped_as_life | 2 | 2 | 3 | physical_damage_prevented_recouped_as_life_%, physical_damage_prevented_recouped_as_life_%_if_you_have_at_leas |
| row, no defence or survival consumer | text:percent:damage_taken_from_deflected_hits_recouped_as_life | 1 | 1 | 3 | deflected_hit_damage_taken_%_recouped_as_life |
| row, no defence or survival consumer | text:percent:damage_blocked_is_recouped_as_mana | 1 | 0 | 1 | damage_blocked_%_recouped_as_mana |
| row, no defence or survival consumer | text:percent:fire_damage_prevented_recouped_as_life | 1 | 0 | 1 | fire_damage_prevented_recouped_as_life_% |
| row, no defence or survival consumer | life_recoup_also_applies_to_energy_shield | 1 | 0 | 1 | life_recoup_also_applies_to_energy_shield |
| row, no defence or survival consumer | text:percent:damage_taken_from_enemies_with_an_open_weakness_recouped_ | 1 | 0 | 1 | recoup_%_of_damage_taken_from_enemies_with_open_weakness_as_life |
| row, no defence or survival consumer | text:percent:damage_taken_from_enemies_with_an_open_weakness_recouped_ | 1 | 0 | 1 | recoup_%_of_damage_taken_from_enemies_with_open_weakness_as_life_and_energy_shield |

## damage taken modifiers

The 8 largest groups of each outcome; the rest are counted in one row.

| outcome | detail | stats | nodes | mods | examples |
|---|---|---:|---:|---:|---|
| read by the defence totals | Armour | 7 | 118 | 38 | physical_damage_reduction_rating_+%, base_physical_damage_reduction_rating, physical_damage_reduction_rating_+ |
| read by the defence totals | ArmourAndEvasion | 1 | 60 | 0 | evasion_and_physical_damage_reduction_rating_+% |
| read by the survival model (opt-in) | DamageTaken | 10 | 3 | 27 | hand_wraps_damage_taken_+%_final_on_low_life, base_damage_taken_+%, damage_taken_+%_if_not_hit_recently_final |
| read by the survival model (opt-in) | PhysicalDamageReductionAdditional | 5 | 0 | 12 | base_additional_physical_damage_reduction_%, additional_physical_damage_reduction_%_during_flask_effect, physi |
| read by the survival model (opt-in) | PhysicalDamageTaken | 3 | 0 | 6 | physical_damage_taken_+%, physical_damage_taken_+%_per_rage, physical_damage_taken_+%_while_moving |
| read by the survival model (opt-in) | BlockEffect | 1 | 1 | 3 | base_block_%_damage_taken |
| read by the survival model (opt-in) | text:fire_damage_taken | 1 | 0 | 2 | fire_damage_taken_+% |
| read by the survival model (opt-in) | text:elemental_damage_taken | 1 | 1 | 0 | ascendancy_shaman_reactive_growth_elemental_damage_taken_+%_final |
| read by the survival model (opt-in) | text:lightning_damage_taken | 1 | 0 | 1 | lightning_damage_taken_+% |
| refused by the lexicon | item-local stat | 5 | 0 | 133 | local_physical_damage_reduction_rating_+%, local_base_physical_damage_reduction_rating, local_flask_during_eff |
| refused by the lexicon | text is not a sentence shape the grammar reads | 17 | 8 | 37 | physical_attack_damage_taken_+, base_chaos_damage_taken_per_minute, minion_additional_physical_damage_reductio |
| refused by the lexicon | no description text | 7 | 15 | 3 | base_physical_damage_reduction_rating_no_display, additional_physical_damage_reduction_%_per_jade, base_lightn |
| refused by the lexicon | variants differ in wording | 2 | 0 | 2 | has_trickster_alternating_damage_taken_+%_final, physical_damage_reduction_rating_%_while_not_moving |
| refused by the lexicon | several different descriptions | 1 | 0 | 1 | current_energy_shield_%_as_elemental_damage_reduction |
| refused by the lexicon | negative variant has no negate handler | 1 | 1 | 0 | freeze_applies_cold_damage_taken_+% |
| row, no defence or survival consumer | Damage | 5 | 3 | 8 | elemental_ailment_types_apply_damage_taken_+%, marked_enemy_damage_taken_+%, enemies_damage_taken_+%_while_cur |
| row, no defence or survival consumer | text:armour_break_taken | 1 | 3 | 0 | armour_break_taken_+% |
| row, no defence or survival consumer | all_damage_taken_chills_you_while_bleeding | 1 | 0 | 2 | all_damage_taken_chills_you_while_bleeding |
| row, no defence or survival consumer | all_damage_taken_chills_you_while_poisoned | 1 | 0 | 2 | all_damage_taken_chills_you_while_poisoned |
| row, no defence or survival consumer | base_all_damage_taken_can_chill | 1 | 0 | 2 | base_all_damage_taken_can_chill |
| row, no defence or survival consumer | text:chaos_damage_taken_over_time | 1 | 0 | 2 | chaos_damage_taken_over_time_+% |
| row, no defence or survival consumer | maximum_physical_damage_reduction_is_50% | 1 | 1 | 1 | maximum_physical_damage_reduction_is_50% |
| row, no defence or survival consumer | text:percent:melee_physical_damage_taken_reflected_to_attacker | 1 | 0 | 2 | melee_physical_damage_taken_%_to_deal_to_attacker |
| row, no defence or survival consumer | (other groups) | 22 | 9 | 13 | |

## block chance and effect

The 8 largest groups of each outcome; the rest are counted in one row.

| outcome | detail | stats | nodes | mods | examples |
|---|---|---:|---:|---:|---|
| read by the survival model (opt-in) | BlockChance | 6 | 83 | 15 | block_chance_+%, additional_block_%, additional_block_chance_%_while_holding_focus |
| read by the survival model (opt-in) | BlockChanceMax | 2 | 5 | 6 | additional_maximum_block_%, maximum_block_chance_override |
| read by the survival model (opt-in) | LifeOnBlock | 1 | 1 | 9 | life_gained_on_block |
| read by the survival model (opt-in) | ManaOnBlock | 1 | 1 | 8 | mana_gained_on_block |
| read by the survival model (opt-in) | BlockProjectileChance | 1 | 0 | 7 | additional_block_chance_against_projectiles_% |
| read by the survival model (opt-in) | LifeRecoverFlat | 1 | 3 | 1 | recover_X_life_on_block |
| read by the survival model (opt-in) | EnergyShieldOnBlock | 1 | 2 | 0 | energy_shield_gained_on_block |
| refused by the lexicon | item-local stat | 6 | 0 | 57 | local_additional_block_chance_%, local_block_chance_+%, cannot_block |
| refused by the lexicon | text is not a sentence shape the grammar reads | 9 | 0 | 13 | X_armour_if_you_have_blocked_recently, energy_shield_%_of_armour_rating_gained_on_block, intimidate_enemy_on_b |
| refused by the lexicon | description covers several stats | 2 | 0 | 10 | maximum_physical_damage_to_return_on_block, minimum_physical_damage_to_return_on_block |
| refused by the lexicon | no description text | 6 | 0 | 9 | desecrate_on_block_base_chaos_damage_to_deal_per_minute, desecrate_on_block_base_radius, desecrate_on_block_du |
| refused by the lexicon | variants differ in wording | 4 | 0 | 6 | mana_%_gained_on_block, recover_X_ward_on_block, additional_block_%_per_10%_current_mana |
| refused by the lexicon | negative variant has no negate handler | 2 | 2 | 0 | block_chance_+%_if_you_have_at_least_100_tribute, block_chance_+%_while_surrounded |
| refused with a reason | attack-only block: the reference has no separate attack block | 8 | 0 | 13 | block_while_dual_wielding_%, additional_attack_block_%_per_endurance_charge, additional_attack_block_%_per_fre |
| row, no defence or survival consumer | Damage | 4 | 2 | 2 | attack_damage_+%_if_blocked_with_active_block_recently, damage_+%_per_1%_block_chance, damage_+%_with_shield_s |
| row, no defence or survival consumer | text:chance:to_gain_an_endurance_charge | 1 | 0 | 3 | chance_to_gain_endurance_charge_on_block_% |
| row, no defence or survival consumer | text:parry_range | 1 | 2 | 0 | active_block_maximum_distance_+% |
| row, no defence or survival consumer | Speed | 2 | 0 | 2 | attack_speed_+%_if_have_blocked_recently, attack_speed_+%_per_1%_overcapped_block_chance |
| row, no defence or survival consumer | text:block_recovery | 1 | 2 | 0 | block_recovery_+% |
| row, no defence or survival consumer | text:chance:to_chill_attackers_for_4_seconds_on_block | 1 | 0 | 2 | chill_attackers_for_4_seconds_on_block_%_chance |
| row, no defence or survival consumer | text:chance:to_create_desecrated_ground | 1 | 0 | 2 | desecrate_on_block_%_chance_to_create |
| row, no defence or survival consumer | PhysicalMax | 2 | 0 | 2 | main_hand_attacks_with_this_weapon_maximum_added_physical_damage_per_1%_block_chance, quarterstaff_skills_maxi |
| row, no defence or survival consumer | (other groups) | 36 | 6 | 32 | |

## deflection

The 8 largest groups of each outcome; the rest are counted in one row.

| outcome | detail | stats | nodes | mods | examples |
|---|---|---:|---:|---:|---|
| read by the survival model (opt-in) | DeflectionFromEvasion | 1 | 59 | 15 | base_deflection_rating_%_of_evasion_rating |
| read by the survival model (opt-in) | DeflectEffect | 1 | 3 | 10 | base_damage_%_deflected |
| read by the survival model (opt-in) | text:deflection_rating | 3 | 5 | 4 | deflection_rating_+%, +_deflection_rating_per_50_missing_maximum_energy_shield, deflection_rating_+%_if_used_l |
| read by the survival model (opt-in) | DeflectionFromArmour | 1 | 1 | 1 | base_deflection_rating_%_of_armour |
| refused by the lexicon | text is not a sentence shape the grammar reads | 4 | 2 | 2 | base_damage_%_deflected_if_you_have_magic_barrier, base_damage_%_deflected_vs_crit, chance_to_reduce_cost_with |
| refused by the lexicon | negative variant has no negate handler | 2 | 2 | 1 | deflection_rating_+%_while_moving, deflection_rating_+%_while_surrounded |
| row, no defence or survival consumer | always_deflect_if_you_have_endurance_charges | 1 | 0 | 1 | always_deflect_if_you_have_endurance_charges |
| row, no defence or survival consumer | always_deflect_if_you_havent_been_hit_recently | 1 | 1 | 0 | always_deflect_if_you_havent_been_hit_recently |
| row, no defence or survival consumer | text:gain_from:deflection_rating_from_missing_armour | 1 | 0 | 1 | base_deflection_rating_%_of_missing_armour |
| row, no defence or survival consumer | cannot_be_light_stunned_by_deflected_hits | 1 | 0 | 1 | cannot_be_light_stunned_by_deflected_hits |
| row, no defence or survival consumer | text:percent:damage_from_deflected_hits_is_taken_from_damageable_compa | 1 | 0 | 1 | companion_takes_%_damage_from_deflected_hits_before_you |
| row, no defence or survival consumer | deflect_all_hits_while_in_stealth | 1 | 1 | 0 | deflect_all_hits_while_in_stealth |
| row, no defence or survival consumer | deflect_chance_is_lucky_if_stealth_has_broken_recently | 1 | 0 | 1 | deflect_chance_is_lucky_if_stealth_has_broken_recently |
| row, no defence or survival consumer | deflect_chance_is_lucky_while_on_low_life | 1 | 0 | 1 | deflect_chance_is_lucky_while_on_low_life |
| row, no defence or survival consumer | (other groups) | 6 | 4 | 2 | |

## on block, on hit, on kill recovery

The 8 largest groups of each outcome; the rest are counted in one row.

| outcome | detail | stats | nodes | mods | examples |
|---|---|---:|---:|---:|---|
| refused by the lexicon | variants differ in wording | 19 | 30 | 110 | recover_%_maximum_life_on_kill, base_life_gained_on_enemy_death, base_mana_gained_on_enemy_death |
| refused by the lexicon | item-local stat | 51 | 0 | 110 | local_chance_to_bleed_on_hit_%, local_apply_X_armour_break_on_hit, local_poison_on_hit_% |
| refused by the lexicon | text is not a sentence shape the grammar reads | 36 | 10 | 41 | onslaught_buff_duration_on_kill_ms, consume_nearby_corpse_every_3_seconds_to_recover_%_maximum_life, ghostflam |
| refused by the lexicon | description covers several stats | 7 | 4 | 7 | bleed_on_hit_with_attacks_%, allies_in_presence_have_explode_cursed_enemies_for_25%_life_as_chaos_on_kill_chan |
| refused by the lexicon | several different descriptions | 2 | 0 | 5 | global_chance_to_blind_on_hit_%, chance_to_grant_frenzy_charge_to_nearby_allies_on_hit_% |
| refused by the lexicon | no description text | 5 | 0 | 5 | ground_tar_when_hit_base_area_of_effect_radius, ground_tar_when_hit_duration_ms, ground_tar_when_hit_movement_ |
| refused with a reason | recovery on kill or hit: survival has no kill or hit model | 19 | 22 | 10 | recover_%_life_per_endurance_charge_consumed, recover_x%_of_maximum_mana_when_you_consume_a_power_charge, maxi |
| row, no defence or survival consumer | FlaskManaRecovery | 2 | 28 | 8 | flask_mana_to_recover_+%, the_eternal_spark_flask_mana_to_recover_+%_final |
| row, no defence or survival consumer | FlaskLifeRecovery | 1 | 27 | 7 | flask_life_to_recover_+% |
| row, no defence or survival consumer | RageGained | 5 | 14 | 5 | gain_x_rage_when_hit, gain_x_rage_on_hit_with_axes, base_gain_x_rage_on_hit |
| row, no defence or survival consumer | PoisonChance | 8 | 1 | 16 | chance_to_poison_on_hit_with_attacks_%, base_chance_to_poison_on_hit_%, cold_skills_chance_to_poison_on_hit_% |
| row, no defence or survival consumer | text:chance:to_gain_onslaught_for_4_seconds_on_hit | 2 | 0 | 13 | base_onlsaught_on_hit_%_chance, gain_onslaught_on_hit_chance_while_at_maximum_frenzy_charges_% |
| row, no defence or survival consumer | BlindChance | 1 | 0 | 12 | attacks_chance_to_blind_on_hit_% |
| row, no defence or survival consumer | FlaskLifeManaRecovery | 1 | 7 | 2 | flask_life_and_mana_to_recover_+% |
| row, no defence or survival consumer | FrenzyChargeOnKillChance | 1 | 0 | 7 | add_frenzy_charge_on_kill_%_chance |
| row, no defence or survival consumer | (other groups) | 122 | 39 | 143 | |

## stun and ailment threshold

The 8 largest groups of each outcome; the rest are counted in one row.

| outcome | detail | stats | nodes | mods | examples |
|---|---|---:|---:|---:|---|
| refused by the lexicon | text is not a sentence shape the grammar reads | 11 | 6 | 8 | crowd_control_effects_are_triggered_at_%_poise_threshold_instead, stun_threshold_+_per_dexterity, stun_thresho |
| refused by the lexicon | negative variant has no negate handler | 1 | 4 | 2 | stun_threshold_+%_while_channelling |
| refused by the lexicon | item-local stat | 1 | 0 | 1 | local_stun_threshold_+_per_rune_or_soul_core |
| refused by the lexicon | no description text | 1 | 1 | 0 | stone_skin_grants_stun_threshold_+%_final |
| refused by the lexicon | variants differ in wording | 1 | 1 | 0 | stun_and_ailment_threshold_+%_while_surrounded |
| refused by the lexicon | description covers several stats | 1 | 0 | 1 | unique_shield_redblade_banner_warcry_power_threshold |
| refused with a reason | no stun model in survival | 12 | 131 | 82 | stun_threshold_+%, stun_threshold_+, add_%_maximum_energy_shield_to_stun_threshold |
| refused with a reason | no ailment model in survival | 3 | 71 | 5 | ailment_threshold_+%, add_%_maximum_energy_shield_to_ailment_threshold, freeze_threshold_+% |
| row, no defence or survival consumer | text:culling_strike_threshold | 4 | 7 | 4 | base_culling_strike_threshold_+%, culling_strike_threshold_+%_vs_rare_or_unique_monsters, culling_strike_thres |
| row, no defence or survival consumer | text:ailment_threshold | 1 | 0 | 5 | ailment_threshold_+ |
| row, no defence or survival consumer | text:recover:maximum_energy_shield_to_your_freeze_threshold | 1 | 4 | 0 | add_%_maximum_energy_shield_to_freeze_threshold |
| row, no defence or survival consumer | text:gain_from:additional_stun_threshold_from_item_armour_on_equipped_ | 1 | 1 | 0 | add_%_base_armour_on_equipment_to_stun_threshold |
| row, no defence or survival consumer | ailment_threshold_+_from_lowest_of_base_boots_evasion_rating_and_armou | 1 | 1 | 0 | ailment_threshold_+_from_lowest_of_base_boots_evasion_rating_and_armour |
| row, no defence or survival consumer | ailment_threshold_increased_by_uncapped_chaos_resistance | 1 | 0 | 1 | ailment_threshold_increased_by_uncapped_chaos_resistance |
| row, no defence or survival consumer | text:opening_blow_threshold | 1 | 0 | 1 | base_opening_strike_threshold_+% |
| row, no defence or survival consumer | dispel_status_ailments_on_rampage_threshold | 1 | 0 | 1 | dispel_status_ailments_on_rampage_threshold |
| row, no defence or survival consumer | (other groups) | 5 | 3 | 2 | |

## ailment and stun avoidance

The 8 largest groups of each outcome; the rest are counted in one row.

| outcome | detail | stats | nodes | mods | examples |
|---|---|---:|---:|---:|---|
| read by the defence totals | Evasion | 3 | 21 | 1 | evasion_rating_+%_if_you_dodge_rolled_recently, evasion_rating_+%_if_you_have_hit_an_enemy_recently, evasion_r |
| read by the defence totals | Armour | 1 | 2 | 0 | armour_+%_if_you_havent_been_hit_recently |
| read by the defence totals | Life | 1 | 2 | 0 | maximum_life_+%_if_you_have_at_least_100_tribute |
| read by the defence totals | Mana | 1 | 2 | 0 | maximum_mana_+%_if_you_have_at_least_100_tribute |
| read by the defence totals | ChaosResistMax,ColdResistMax,FireResistMax,LightningResistMax | 1 | 1 | 0 | additional_maximum_all_resistances_%_if_you_have_at_least_100_tribute |
| read by the defence totals | Spirit | 1 | 1 | 0 | spirit_+%_if_you_have_at_least_100_tribute |
| read by the recovery model | LifeRegen | 1 | 2 | 0 | enemies_cursed_by_you_have_life_regeneration_rate_+% |
| refused by the lexicon | text is not a sentence shape the grammar reads | 26 | 15 | 11 | added_cooldown_count_if_not_instant_and_you_have_at_least_100_tribute, allies_in_presence_regenerate_X_rage_pe |
| refused by the lexicon | item-local stat | 8 | 0 | 8 | cannot_be_stunned_by_attacks_if_other_ring_is_elder_item, cannot_be_stunned_by_spells_if_other_ring_is_shaper_ |
| refused by the lexicon | no description text | 2 | 2 | 0 | map_incursion_reward_room_avoid_deletion_chance_%, stone_skin_grants_attack_damage_+%_final_you_use_yourself |
| refused by the lexicon | description covers several stats | 2 | 0 | 2 | skills_that_consume_coatings_maximum_added_physical_damage_per_10_blood_loss_you_have, skills_that_consume_coa |
| refused by the lexicon | variants differ in wording | 1 | 1 | 0 | thorns_proc_chance_%_against_non_melee_hits_if_you_have_at_least_200_tribute |
| refused with a reason | no ailment model in survival | 8 | 0 | 44 | avoid_all_elemental_status_%, base_avoid_chill_%, base_avoid_freeze_% |
| refused with a reason | no stun model in survival | 2 | 1 | 11 | base_avoid_stun_%, avoid_stun_%_while_channelling |
| row, no defence or survival consumer | Damage | 8 | 18 | 5 | damage_+%_if_you_have_used_a_skill_from_readied_stance_recently, damage_+%_if_you_have_consumed_a_corpse_recen |
| row, no defence or survival consumer | CurseEffectOnYou | 1 | 13 | 7 | curse_effect_on_self_+% |
| row, no defence or survival consumer | ArcaneSurgeEffect | 2 | 12 | 7 | arcane_surge_effect_on_self_+%, arcane_surge_effect_on_self_+%_per_10%_missing_mana |
| row, no defence or survival consumer | ArchonEffect | 2 | 18 | 1 | archon_effect_on_you_+%, archon_effect_on_you_+%_final_from_passive |
| row, no defence or survival consumer | ChillEffectOnYou | 1 | 11 | 3 | chill_effectiveness_on_self_+% |
| row, no defence or survival consumer | IgniteEffectOnYou | 2 | 9 | 2 | ignite_effect_on_self_+%, ignite_effect_on_self_+%_while_shapeshifted |
| row, no defence or survival consumer | FreezeDurationOnYou | 1 | 2 | 8 | base_self_freeze_duration_-% |
| row, no defence or survival consumer | StunRecovery | 1 | 9 | 1 | base_stun_recovery_+% |
| row, no defence or survival consumer | (other groups) | 165 | 81 | 166 | |

## leech

The 8 largest groups of each outcome; the rest are counted in one row.

| outcome | detail | stats | nodes | mods | examples |
|---|---|---:|---:|---:|---|
| read by the defence totals | ArmourAndEvasion | 1 | 4 | 0 | armour_evasion_+%_while_leeching |
| read by the defence totals | Evasion | 1 | 0 | 1 | evasion_rating_+%_while_leeching |
| refused by the lexicon | text is not a sentence shape the grammar reads | 5 | 0 | 36 | base_life_leech_from_physical_attack_damage_permyriad, base_mana_leech_from_physical_attack_damage_permyriad,  |
| refused by the lexicon | item-local stat | 5 | 0 | 36 | local_life_leech_from_physical_damage_permyriad, local_mana_leech_from_physical_damage_permyriad, local_displa |
| refused by the lexicon | no description text | 1 | 0 | 2 | base_life_leech_from_physical_attack_damage_permyriad_vs_bleeding_enemies |
| refused with a reason | leech needs the player's damage dealt: not part of survival | 7 | 52 | 6 | base_life_leech_amount_+%, base_mana_leech_amount_+%, life_leech_amount_+%_while_shapeshifted |
| row, no defence or survival consumer | LifeLeechSpeed | 1 | 6 | 14 | base_life_leech_rate_+% |
| row, no defence or survival consumer | ManaLeechSpeed | 1 | 2 | 6 | base_mana_leech_rate_+% |
| row, no defence or survival consumer | Damage | 2 | 3 | 4 | damage_+%_while_leeching, damage_+%_while_life_leeching |
| row, no defence or survival consumer | base_life_leech_does_not_stop_at_full_life | 1 | 1 | 3 | base_life_leech_does_not_stop_at_full_life |
| row, no defence or survival consumer | base_cannot_leech_mana | 1 | 0 | 3 | base_cannot_leech_mana |
| row, no defence or survival consumer | text:percent:spell_damage_leeched_as_life | 1 | 1 | 2 | base_life_leech_from_all_spell_damage_permyriad |
| row, no defence or survival consumer | convert_all_life_leech_to_energy_shield_leech | 1 | 1 | 2 | convert_all_life_leech_to_energy_shield_leech |
| row, no defence or survival consumer | life_leech_can_overcap_life | 1 | 1 | 2 | life_leech_can_overcap_life |
| row, no defence or survival consumer | (other groups) | 27 | 8 | 28 | |

## regeneration, recharge, recovery rate

The 8 largest groups of each outcome; the rest are counted in one row.

| outcome | detail | stats | nodes | mods | examples |
|---|---|---:|---:|---:|---|
| read by the defence totals | ChaosResist | 1 | 0 | 2 | chaos_resistance_+_while_using_flask |
| read by the defence totals | Evasion | 2 | 2 | 0 | evasion_rating_+%_if_energy_shield_recharge_started_in_past_2_seconds, evasion_rating_+%_if_used_life_flask_in |
| read by the defence totals | Life | 1 | 0 | 1 | maximum_life_+_per_charm |
| read by the defence totals | Spirit | 1 | 1 | 0 | spirit_+_per_empty_charm_slot |
| read by the recovery model | LifeRegen | 13 | 58 | 8 | life_regeneration_rate_+%, life_regeneration_rate_+%_while_stationary, life_regeneration_rate_+%_while_moving |
| read by the recovery model | EnergyShieldRecharge | 5 | 9 | 20 | energy_shield_recharge_rate_+%, energy_shield_recharge_rate_+%_while_shapeshifted, djinn_ascendancy_energy_shi |
| read by the recovery model | LifeRecoveryRate | 4 | 7 | 9 | life_recovery_rate_+%, life_recovery_rate_+%_per_5%_missing_life, life_recovery_rate_while_in_presence_of_comp |
| read by the recovery model | text:energy_shield_recovery_rate | 1 | 0 | 3 | energy_shield_recovery_rate_+% |
| refused by the lexicon | text is not a sentence shape the grammar reads | 31 | 32 | 88 | base_life_regeneration_rate_per_minute, generate_x_charges_for_mana_flasks_per_minute, generate_x_charges_for_ |
| refused by the lexicon | item-local stat | 57 | 0 | 73 | local_additional_charm_slots, local_flask_duration_+%, local_charm_slots |
| refused by the lexicon | variants differ in wording | 4 | 33 | 19 | life_regeneration_rate_per_minute_%, energy_shield_delay_during_flask_effect_-%, life_regenerate_rate_per_seco |
| refused by the lexicon | description covers several stats | 2 | 0 | 2 | bow_attacks_deal_added_physical_damage_equal_to_x%_of_life_flask_recovery_amount, consume_%_of_maximum_life_fl |
| row, no defence or survival consumer | ManaRegen | 14 | 115 | 58 | mana_regeneration_rate_+%, mana_regeneration_rate_+%_while_stationary, mana_regeneration_+%_while_in_stealth |
| row, no defence or survival consumer | FlaskChargesGained | 2 | 28 | 16 | flask_charges_gained_+%, flask_charges_gained_+%_from_enemy_on_high_alert_killed |
| row, no defence or survival consumer | FlaskLifeRecoveryRate | 1 | 3 | 23 | flask_life_recovery_rate_+% |
| row, no defence or survival consumer | LifeRegenPercent | 11 | 6 | 19 | life_regeneration_rate_per_minute_%_when_on_low_life, life_regeneration_rate_per_minute_%_per_endurance_charge |
| row, no defence or survival consumer | CharmChargesGained | 2 | 11 | 11 | charm_charges_gained_+%, primalist_charm_charges_gained_+%_final |
| row, no defence or survival consumer | FlaskDuration | 1 | 15 | 7 | flask_duration_+% |
| row, no defence or survival consumer | GuardFlaskEffect | 1 | 19 | 0 | guard_flask_effect_+% |
| row, no defence or survival consumer | LifeFlaskChargesGained | 1 | 15 | 1 | life_flask_charges_gained_+% |
| row, no defence or survival consumer | (other groups) | 130 | 99 | 144 | |

## maximum resistances and resistances

The 8 largest groups of each outcome; the rest are counted in one row.

| outcome | detail | stats | nodes | mods | examples |
|---|---|---:|---:|---:|---|
| read by the defence totals | ElementalResist | 13 | 46 | 72 | base_resist_all_elements_%, minion_elemental_resistance_%, allies_in_presence_resist_all_elements_% |
| read by the defence totals | ChaosResist | 9 | 21 | 73 | base_chaos_damage_resistance_%, minion_chaos_resistance_%, you_and_allies_in_presence_chaos_damage_resistance_ |
| read by the defence totals | ColdResist | 4 | 18 | 66 | base_cold_damage_resistance_%, minion_cold_damage_resistance_%, freeze_applies_cold_resistance_+ |
| read by the defence totals | FireResist | 6 | 18 | 63 | base_fire_damage_resistance_%, minion_fire_damage_resistance_%, body_armour_grants_x_base_fire_damage_resistan |
| read by the defence totals | LightningResist | 4 | 18 | 57 | base_lightning_damage_resistance_%, minion_lightning_damage_resistance_%, lightning_damage_resistance_%_while_ |
| read by the defence totals | ColdResistMax | 5 | 5 | 31 | base_maximum_cold_damage_resistance_%, maximum_cold_damage_resistance_%_while_affected_by_herald_of_ice, maxim |
| read by the defence totals | FireResistMax | 6 | 5 | 28 | base_maximum_fire_damage_resistance_%, base_maximum_fire_damage_resistance_%_while_ignited, maximum_fire_damag |
| read by the defence totals | LightningResistMax | 5 | 5 | 27 | base_maximum_lightning_damage_resistance_%, maximum_lightning_damage_resistance_%_while_affected_by_herald_of_ |
| read by the defence totals | (other groups) | 14 | 9 | 37 | |
| refused by the lexicon | text is not a sentence shape the grammar reads | 20 | 15 | 7 | brequel_reward_minimum_resistance_modifier_level, abyssal_wasting_cold_resistance_%, abyssal_wasting_fire_resi |
| refused by the lexicon | item-local stat | 9 | 0 | 10 | your_elemental_resistances_do_not_exist, heist_enchantment_resistance_mod_effect_+%, local_base_chaos_damage_r |
| refused by the lexicon | variants differ in wording | 1 | 0 | 2 | fire_damage_resistance_%_when_on_low_life |
| row, no defence or survival consumer | LightningPenetration | 1 | 32 | 15 | base_reduce_enemy_lightning_resistance_% |
| row, no defence or survival consumer | FirePenetration | 1 | 30 | 16 | base_reduce_enemy_fire_resistance_% |
| row, no defence or survival consumer | ColdPenetration | 1 | 28 | 16 | base_reduce_enemy_cold_resistance_% |
| row, no defence or survival consumer | ElementalPenetration | 5 | 30 | 6 | reduce_enemy_elemental_resistance_%, base_penetrate_elemental_resistances_%, penetrate_elemental_resistance_%_ |
| row, no defence or survival consumer | text:cold_and_lightning_resistances | 2 | 0 | 5 | cold_and_lightning_resist_+_per_equipped_item_with_a_fire_resistance_mod, cold_and_lightning_damage_resistance |
| row, no defence or survival consumer | text:fire_and_lightning_resistances | 2 | 0 | 5 | fire_and_lightning_resist_+_per_equipped_item_with_a_cold_resistance_mod, fire_and_lightning_damage_resistance |
| row, no defence or survival consumer | text:all_resistances | 2 | 0 | 2 | all_resistances_%_per_equipped_corrupted_item, zombie_chaos_elemental_damage_resistance_% |
| row, no defence or survival consumer | armour_increased_by_uncapped_fire_resistance | 1 | 0 | 2 | armour_increased_by_uncapped_fire_resistance |
| row, no defence or survival consumer | (other groups) | 41 | 17 | 32 | |

## pools and conversion

The 8 largest groups of each outcome; the rest are counted in one row.

| outcome | detail | stats | nodes | mods | examples |
|---|---|---:|---:|---:|---|
| read by the defence totals | Life | 17 | 105 | 182 | base_maximum_life, minion_maximum_life_+%, maximum_life_+% |
| read by the defence totals | Evasion | 23 | 175 | 41 | evasion_rating_+%, base_evasion_rating, evasion_+%_if_hit_recently |
| read by the defence totals | EnergyShield | 6 | 178 | 28 | maximum_energy_shield_+%, base_maximum_energy_shield, energy_shield_+%_if_consumed_power_charge_recently |
| read by the defence totals | Mana | 7 | 20 | 183 | base_maximum_mana, maximum_mana_+%, vivisection_maximum_mana_+%_final |
| read by the defence totals | Spirit | 11 | 37 | 58 | base_spirit_from_equipment, spirit_+%, base_spirit |
| read by the defence totals | EnergyShield,Evasion | 1 | 0 | 80 | hand_wraps_evasion_rating_and_energy_shield_+%_final |
| read by the defence totals | Armour | 11 | 35 | 1 | armour_+%_while_surrounded, armour_+%_if_consumed_endurance_charge_in_past_8_seconds, armour_+%_while_bleeding |
| read by the defence totals | Armour,EnergyShield,Evasion | 6 | 19 | 13 | global_armour_evasion_energy_shield_+%, global_armour_evasion_energy_shield_while_in_presence_of_companion_+%, |
| read by the defence totals | (other groups) | 5 | 3 | 2 | |
| refused by the lexicon | item-local stat | 46 | 0 | 672 | local_energy_shield, local_armour_and_evasion_+%, local_evasion_rating_+% |
| refused by the lexicon | text is not a sentence shape the grammar reads | 126 | 91 | 86 | attack_added_physical_damage_%_of_maximum_life, ward_+_per_armour_and_evasion_rating_on_body_armour, ward_+_pe |
| refused by the lexicon | variants differ in wording | 10 | 140 | 36 | energy_shield_delay_-%, armour_break_amount_+%, base_life_gain_per_target |
| refused by the lexicon | no description text | 43 | 86 | 2 | map_sacred_spirit_chance_+%_hidden, brequel_reward_additional_jewel_catalyst_same_type_chance_%, map_tormented |
| refused by the lexicon | description covers several stats | 12 | 15 | 7 | infilitrator_stolen_kalguuran_skill_ward_cost_efficiency_+%, brequel_reward_guarantee_x_caster_modifier, brequ |
| refused by the lexicon | negative variant has no negate handler | 6 | 5 | 6 | armour_evasion_energy_shield_+%_while_channelling, spell_critical_strike_chance_+%_per_100_max_life_with_non_c |
| refused by the lexicon | unknown value handler (headhunter_indexable_monster_mod_name) | 1 | 0 | 1 | headhunter_corruption_mod_index_X_into_random_azmerian_spirit |
| refused with a reason | recovery on kill or hit: survival has no kill or hit model | 4 | 1 | 5 | gain_%_life_when_spirit_charge_expires_or_consumed, restore_life_on_warcry_%, gain_%_es_when_spirit_charge_exp |
| row, no defence or survival consumer | ArmourAppliesToElemental | 3 | 49 | 12 | armour_%_applies_to_fire_cold_lightning_damage, x%_of_armour_applies_to_elemental_damage_while_shapeshifted, x |
| row, no defence or survival consumer | Damage | 23 | 28 | 29 | hand_wraps_attack_damage_+%_final_on_low_mana, damage_vs_enemies_on_low_life_+%, attack_damage_+%_when_on_low_ |
| row, no defence or survival consumer | BirthItemChance | 1 | 53 | 0 | brequel_reward_additional_item_chance_% |
| row, no defence or survival consumer | DamageTakenFromManaBeforeLife | 2 | 19 | 16 | base_damage_removed_from_mana_before_life_%, base_damage_removed_from_mana_before_life_%_when_not_on_low_mana |
| row, no defence or survival consumer | ManaCostEfficiency | 2 | 12 | 10 | base_mana_cost_efficiency_+%, base_mana_cost_efficiency_+%_while_on_low_mana |
| row, no defence or survival consumer | AzmeriSpiritChance | 1 | 21 | 0 | map_tormented_spirit_chance_+% |
| row, no defence or survival consumer | TotemLife | 1 | 15 | 5 | totem_life_+% |
| row, no defence or survival consumer | ManaCostConvertedToLife | 1 | 15 | 3 | base_skill_cost_life_instead_of_mana_% |
| row, no defence or survival consumer | (other groups) | 373 | 391 | 245 | |

