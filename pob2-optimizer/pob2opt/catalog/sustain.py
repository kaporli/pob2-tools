"""Recoup, conditional recovery and the flask stats beside `catalog.flasks`, read from the client (#332, #352, #354). Opt-in.

What the snapshot holds:
* `rules`: the numbers of the KeywordPopups texts Recoup, Overflow, Guard, LifeRecharge, LowLife, EternalYouth, Oasis, ScarredFaith and
  Recently. A text that no longer states its rule is refused at capture;
* `stats`: the client wording of every stat id of `VOCAB`, `FLASK_GLOBAL` and `FLASK_LOCAL` (each must exist in the Stats table);
* `flask_mods`: the unique flask and charm lines the client keeps in the item domain (`catalog.flasks` reads the flask domain only);
* `leech` and `flasks`: the bodies of `catalog.leech` and `catalog.flasks`, so that one snapshot runs the whole recovery model.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from . import flasks as flask_catalog
from . import leech as leech_catalog
from .charge_sources import wording

SCHEMA = "catalog.sustain/1"
CSD = leech_catalog.CSD
ITEM_DOMAIN = 1  # client ModDomains.ITEM
POPUPS = ("Recoup", "Overflow", "Guard", "LifeRecharge", "LowLife", "EternalYouth", "Oasis", "ScarredFaith", "ZealotsOath", "Recently")
TABLES = (("KeywordPopups", ("Id", "Definition")), ("Stats", ("Id",)),
          ("Mods", ("Id", "Domain", "GenerationType", "Level", "Stat1", "Stat2", "Stat3", "Stat4", "Stat5", "Stat6", "Stat7", "Stat8",
                    "Stat1Value", "Stat2Value", "Stat3Value", "Stat4Value", "Stat5Value", "Stat6Value", "Stat7Value", "Stat8Value")))

TYPES = ("physical", "fire", "cold", "lightning", "chaos")
_EL = ("fire", "cold", "lightning")
_LIFE, _MANA, _ES = ("life",), ("mana",), ("energy_shield",)
_EVERY = ("life", "mana", "energy_shield")

SHAPE, LOW, FULL, NOT_FULL = "while Shapeshifted", "while on Low Life", "while on Full Life", "when not on Full Life"
NOT_LOW_MANA, CRIT, NO_CRIT = "while not on Low Mana", "if you've dealt a Critical Hit Recently", "if you haven't dealt a Critical Hit Recently"
LIFE_FLASK, LIFE_FLASK_10 = "if you've used a Life Flask in the past 8 seconds", "if you've used a Life Flask in the past 10 seconds"
MANA_FLASK, FLASK, CHARM = "if you've used a Mana Flask in the past 8 seconds", "during any Flask Effect", "while you have an active Charm"
STILL, MOVING, SURROUNDED = "while stationary", "while moving", "while Surrounded"
IGNITED, BLEEDING, ATE_FRENZY = "against Ignited Enemies", "against Bleeding Enemies", "if you've consumed a Frenzy Charge Recently"
# A wording the condition model does not classify, and the one it is the complement of.
COMPLEMENT = {NOT_FULL: FULL}
# Counts the build itself fixes: no condition model is asked.
SOCKETS, NONE_CORRUPTED, ALL_CORRUPTED, PER_4_STR = "per Socket filled", "if no Equipped Items are Corrupted", "if all Equipped Items are Corrupted", "per 4 Strength"
CHANNELLING = "while Channelling"  # the scored skill is used all the time: held when it is a Channelling skill
STATIC = (SOCKETS, NONE_CORRUPTED, ALL_CORRUPTED, PER_4_STR, CHANNELLING)

# stat id: (role, arguments, wording it needs). Roles (combat.sustain reads them):
#   recoup (basis, damage types, resources): percent of the damage a hit did (basis "taken") or of the damage prevented ("prevented",
#     "deflected", "blocked") recovered over the client's recoup time; recoup_speed: increased speed; recoup_chance, recoup_chance_speed: a pair;
#   regen_inc, regen_more, regen_flat, regen_percent (resources; flat and percent per minute); recharge_inc; delay_faster; delay_override;
#   recovery_inc; leech_inc, leech_off, leech_no_crit, leech_chaos: the leech model's inputs; leech_when (types): Life leech of an attack's
#     physical damage (permyriad) against some enemies, `types` maps a damage type to the stats that let it leech too; leech_cast: percent of
#     maximum Life leeched per spell cast; vampiric (milliseconds between boosted strikes, 0 for every strike);
#   block_over (resource, seconds): percent of Armour recovered over that time after a block; block_guard: percent of blocked damage as Guard;
#   event (event, resource, unit): recovery per event, unit "flat", "percent" of the maximum, or "-percent" for a loss;
#   recharge_start (event): percent chance that Energy Shield Recharge starts; mana_first (types): percent of damage taken from Mana first;
#   missing_life: percent of missing Life before a hit; low_life_heal: percent of Life over 10 s on reaching Low Life, every 30 s; flag.
VOCAB = {
    "damage_taken_goes_to_life_over_4_seconds_%": ("recoup", ("taken", TYPES, _LIFE), ""),
    "damage_taken_goes_to_mana_%": ("recoup", ("taken", TYPES, _MANA), ""),
    "damage_taken_goes_to_life_mana_es_over_4_seconds_%": ("recoup", ("taken", TYPES, _EVERY), ""),
    "physical_damage_taken_recouped_as_life_%": ("recoup", ("taken", ("physical",), _LIFE), ""),
    "fire_damage_taken_goes_to_life_over_4_seconds_%": ("recoup", ("taken", ("fire",), _LIFE), ""),
    "cold_damage_taken_goes_to_life_over_4_seconds_%": ("recoup", ("taken", ("cold",), _LIFE), ""),
    "lightning_damage_taken_goes_to_life_over_4_seconds_%": ("recoup", ("taken", ("lightning",), _LIFE), ""),
    "elemental_damage_taken_%_recouped_as_life": ("recoup", ("taken", _EL, _LIFE), ""),
    "recoup_%_elemental_damage_as_energy_shield": ("recoup", ("taken", _EL, _ES), ""),
    "physical_damage_prevented_recouped_as_life_%": ("recoup", ("prevented", ("physical",), _LIFE), ""),
    "fire_damage_prevented_recouped_as_life_%": ("recoup", ("prevented", ("fire",), _LIFE), ""),
    "deflected_hit_damage_taken_%_recouped_as_life": ("recoup", ("deflected", TYPES, _LIFE), ""),
    "x%_of_damage_taken_while_channelling_recouped_as_life": ("recoup", ("taken", TYPES, _LIFE), CHANNELLING),
    "damage_blocked_%_recouped_as_mana": ("recoup", ("blocked", TYPES, _MANA), ""),
    "x%_damage_taken_recouped_as_life_per_5_rage": ("recoup", ("taken", TYPES, _LIFE), "for Every 5 Rage"),
    "recoup_speed_+%": ("recoup_speed", (_EVERY,), ""),
    "chance_%_for_life_mana_recoup_speed_+%_from_stat": ("recoup_chance", (), ""),
    "life_mana_recoup_speed_+%_from_chance": ("recoup_chance_speed", (), ""),
    "life_recoup_also_applies_to_energy_shield": ("flag", ("recoup_also_es",), ""),
    # on kill
    "recover_maximum_life_on_enemy_killed_chance_%": ("event", ("kill", "life", "percent"), ""),
    "recover_%_maximum_life_on_kill_if_used_life_flask_in_past_8_seconds": ("event", ("kill", "life", "percent"), LIFE_FLASK),
    "life_recovered_on_kill_per_rage": ("event", ("kill", "life", "flat"), "for Every Rage"),
    "maximum_life_%_lost_on_kill": ("event", ("kill", "life", "-percent"), ""),
    "maximum_energy_shield_%_lost_on_kill": ("event", ("kill", "energy_shield", "-percent"), ""),
    "recover_X_mana_on_killing_blows_which_are_critical_hits": ("event", ("crit_kill", "mana", "flat"), ""),
    "consume_nearby_corpse_every_3_seconds_to_recover_%_maximum_life": ("event", ("corpse_3s", "life", "percent"), ""),
    "on_kill_effects_occur_twice": ("flag", ("kill_twice",), ""),
    "energy_shield_recharges_on_kill_%": ("recharge_start", ("kill",), ""),
    # on skill use
    "recover_10%_of_maximum_mana_on_skill_use_%": ("event", ("use", "mana", "tenth"), ""),
    "regenerate_X_life_over_1_second_on_cast": ("event", ("cast", "life", "flat"), ""),
    "energy_shield_recharge_starts_after_spending_2000_mana_every_2_seconds": ("recharge_start", ("mana_2000",), ""),
    # on flask or charm use
    "recover_%_maximum_life_on_mana_flask_use": ("event", ("use_mana_flask", "life", "percent"), ""),
    "recover_%_maximum_mana_on_charm_use": ("event", ("use_charm", "mana", "percent"), ""),
    "start_energy_shield_recharge_when_you_use_a_mana_flask": ("recharge_start", ("use_mana_flask", 100), ""),
    # leech
    "life_leech_amount_+%_while_shapeshifted": ("leech_inc", _LIFE, SHAPE),
    "mana_leech_amount_+%_if_crit_recently": ("leech_inc", _MANA, CRIT),
    "leech_amount_+%_if_used_life_flask_in_past_8_seconds": ("leech_inc", _EVERY, LIFE_FLASK),  # joins the sum of every leech (0x27191d0)
    "life_leech_amount_+%_if_consumed_frenzy_charge_recently": ("leech_inc", _LIFE, ATE_FRENZY),
    "base_life_leech_from_physical_attack_damage_permyriad_vs_ignited_enemies": ("leech_when", ("fire",), IGNITED),
    "base_life_leech_from_physical_attack_damage_permyriad_vs_bleeding_enemies": ("leech_when", (), BLEEDING),
    "life_leech_%_maximum_life_on_spell_cast": ("leech_cast", (), ""),
    "base_life_leech_does_not_stop_at_full_life": ("flag", ("leech_stays",), ""),
    "your_strikes_are_vampirically_boosted": ("vampiric", (), ""),
    "local_weapon_implicit_strikes_are_vampirically_boosted_once_every_x_ms": ("vampiric", (), ""),
    "ascendancy_master_at_arms_strikes_are_vampirically_boosted_once_every_x_ms": ("vampiric", (), ""),
    "leech_also_recovers_based_on_chaos_damage_as_well": ("leech_chaos", (), ""),
    "cannot_leech_life_from_critical_strikes": ("leech_no_crit", _LIFE, ""),
    "cannot_leech_when_on_low_life": ("leech_off", _EVERY, LOW),
    "life_leech_can_overcap_life": ("flag", ("leech_overflow",), ""),
    "life_leech_excess_goes_to_energy_shield": ("flag", ("leech_excess_es",), ""),
    "mana_leech_applies_recovery_to_energy_shield_also": ("flag", ("mana_leech_also_es",), ""),
    # regeneration
    "life_regeneration_rate_+%_while_stationary": ("regen_inc", _LIFE, STILL),
    "life_regeneration_rate_+%_while_moving": ("regen_inc", _LIFE, MOVING),
    "life_regeneration_rate_+%_while_surrounded": ("regen_inc", _LIFE, SURROUNDED),
    "life_regeneration_rate_+%_while_shapeshifted": ("regen_inc", _LIFE, SHAPE),
    "life_regeneration_rate_+%_while_on_low_life": ("regen_inc", _LIFE, LOW),
    "life_regeneration_rate_+%_if_used_life_flask_in_past_8_seconds": ("regen_inc", _LIFE, LIFE_FLASK),
    "life_regeneration_rate_+%_final_from_zerips_serape": ("regen_more", _LIFE, ""),
    "life_regeneration_rate_per_minute_%_if_used_life_flask_in_past_10_seconds": ("regen_percent", _LIFE, LIFE_FLASK_10),
    "life_regeneration_per_minute_with_no_corrupted_equipped_items": ("regen_flat", _LIFE, NONE_CORRUPTED),
    "local_base_life_regeneration_rate_per_minute_+_per_rune_or_soul_core": ("regen_flat", _LIFE, SOCKETS),
    "life_recovery_from_regeneration_is_not_applied": ("regen_more", ("life", -100), ""),
    "life_regeneration_can_overcap_life": ("flag", ("regen_overflow",), ""),
    "regenerate_energy_shield_instead_of_life": ("flag", ("regen_to_es",), ""),
    "additive_modifiers_to_life_regeneration_also_apply_to_mana_regeneration_rate": ("flag", ("life_regen_inc_to_mana",), ""),
    "additive_modifiers_to_mana_regeneration_also_apply_to_energy_shield_recharge_rate": ("flag", ("mana_regen_inc_to_recharge",), ""),
    "mana_regeneration_rate_+%_while_stationary": ("regen_inc", _MANA, STILL),
    "mana_regeneration_rate_+%_while_moving": ("regen_inc", _MANA, MOVING),
    "mana_regeneration_rate_+%_while_surrounded": ("regen_inc", _MANA, SURROUNDED),
    "mana_regeneration_rate_+%_while_shapeshifted": ("regen_inc", _MANA, SHAPE),
    "mana_regeneration_rate_+%_while_not_on_low_mana": ("regen_inc", _MANA, NOT_LOW_MANA),
    "mana_regeneration_rate_+%_if_crit_recently": ("regen_inc", _MANA, CRIT),
    "mana_regeneration_rate_+%_on_full_life": ("regen_inc", _MANA, FULL),
    "mana_regeneration_rate_+%_final_from_caster_weapon_runic_ward_socketable": ("regen_more", _MANA, ""),
    "no_mana_regeneration_if_not_crit_recently": ("regen_more", ("mana", -100), NO_CRIT),
    "no_inherent_mana_regeneration": ("flag", ("no_inherent_mana",), ""),
    "mana_recharge_rate_per_minute_with_all_corrupted_equipped_items": ("regen_flat", _MANA, ALL_CORRUPTED),
    "mana_recovery_rate_+%_if_used_mana_flask_in_past_8_seconds": ("recovery_inc", _MANA, MANA_FLASK),
    "energy_shield_recharge_rate_per_minute_with_all_corrupted_equipped_items": ("regen_flat", _ES, ALL_CORRUPTED),
    # Energy Shield Recharge
    "energy_shield_recharge_rate_+%_while_shapeshifted": ("recharge_inc", (), SHAPE),
    "energy_shield_recharge_rate_during_flask_effect_+%": ("recharge_inc", (), FLASK),
    "energy_shield_recharge_rate_+%_per_4_strength": ("recharge_inc", (), PER_4_STR),
    "energy_shield_delay_-%_while_shapeshifted": ("delay_faster", (), SHAPE),
    "energy_shield_delay_-%_when_not_on_full_life": ("delay_faster", (), NOT_FULL),
    "energy_shield_delay_during_flask_effect_-%": ("delay_faster", (), FLASK),
    "energy_shield_recharge_delay_override_ms": ("delay_override", (), ""),
    "energy_shield_recharge_is_not_interrupted_if_recharge_begaen_recently": ("flag", ("recharge_holds",), ""),
    "base_life_recharges_like_energy_shield": ("flag", ("life_recharge",), ""),
    "keystone_eternal_youth": ("flag", ("life_recharge_instead",), ""),
    "keystone_zealots_oath": ("flag", ("zealots_oath",), ""),
    "keystone_alternate_es_recovery": ("flag", ("scarred_faith",), ""),
    # on block
    "recover_energy_shield_equal_to_%_of_armour_rating_over_4_seconds_on_block": ("block_over", ("energy_shield", 4), ""),
    "regenerate_%_armour_as_life_over_1_second_on_block": ("block_over", ("life", 1), ""),
    "energy_shield_recharges_on_block_%": ("recharge_start", ("block",), ""),
    "energy_shield_%_to_lose_on_block": ("event", ("block", "energy_shield", "-percent"), ""),
    "gain_guard_equal_to_%_of_damage_blocked_on_block": ("block_guard", (), ""),
    # the hit
    "missing_life_%_gained_as_life_before_hit": ("missing_life", (), ""),
    "recover_%_maximum_life_over_10_seconds_on_reaching_low_life_once_per_30_seconds": ("low_life_heal", (), ""),
    "base_damage_removed_from_mana_before_life_%": ("mana_first", TYPES, ""),
    "elemental_damage_removed_from_mana_before_life_%": ("mana_first", _EL, ""),
    "lightning_damage_%_taken_from_mana_before_life": ("mana_first", ("lightning",), ""),
    "base_damage_removed_from_mana_before_life_%_when_not_on_low_mana": ("mana_first", TYPES, NOT_LOW_MANA),
    "damage_removed_from_mana_before_life_%_if_used_mana_flask_in_past_8_seconds": ("mana_first", TYPES, MANA_FLASK),
}

# Flask stats of the rest of the build: (role, argument, wording). Roles:
#   sum: added to a sum of combat.flasks (its GLOBAL keys); more: a multiplier on "life" or "mana" recovery, "used" or "charm_gained";
#   instant: percent of the recovery applied instantly; charge (event, kinds): charges per event; transfer (from, to): percent of the
#   charges used; also (from, resource, share): recovery of one flask kind also given to another resource; guard: percent of the
#   recovery as Guard for 4 s; reduction: additional physical damage reduction; flag.
FLASK_GLOBAL = {
    "life_recovery_+%_from_flasks_while_on_low_life": ("sum", "life_recovery_inc", LOW),
    "flask_life_and_mana_recovery_+%_while_using_charm": ("sum", "recovery_inc", CHARM),
    "charm_effect_+%_per_empty_charm_slot": ("per_empty_slot", "charm_effect_inc", ""),
    "additive_modifiers_to_mana_regeneration_also_apply_to_mana_flask_recovery_amount": ("flag", "mana_regen_inc_to_flask", ""),
    "unique_body_armour_life_flask_life_recovery_+%_final": ("more", "life", ""),
    "the_eternal_spark_flask_mana_to_recover_+%_final": ("more", "mana", ""),
    "husk_of_dreams_flask_charges_used_-%_final": ("less", "used", ""),
    "primalist_charm_charges_gained_+%_final": ("more", "charm_gained", ""),
    "life_flask_recovery_is_instant": ("instant_all", ("life",), ""),
    "life_flask_recovery_is_instant_while_on_low_life": ("instant_all", ("life",), LOW),
    "life_flask_recovery_amount_%_to_recover_instantly_while_on_low_life": ("instant", ("life",), LOW),
    "flask_recovery_amount_%_to_recover_instantly": ("instant", ("life", "mana"), ""),
    "mana_flask_recovery_is_instant_while_on_low_mana": ("instant_all", ("mana",), "while on Low Mana"),
    "recharge_flasks_on_crit": ("charge", ("crit", ("life", "mana"), 1), ""),
    "gain_flask_charge_on_crit_chance_%_while_at_maximum_frenzy_charges": ("charge", ("crit", ("life", "mana"), 100), "while at maximum Frenzy Charges"),
    "gain_X_life_flask_charges_on_using_corpse": ("charge", ("corpse", ("life",), 1), ""),
    "gain_X_mana_flask_charges_on_using_corpse": ("charge", ("corpse", ("mana",), 1), ""),
    "charm_charges_used_%_granted_to_life_flasks": ("transfer", ("charm", "life"), ""),
    "life_flask_charges_used_%_granted_to_charms": ("transfer", ("life", "charm"), ""),
    "charms_%_chance_on_use_to_use_another_charm_without_consuming_charges": ("another_charm", None, ""),
    "life_mana_flasks_restore_mana_life": ("also_both", None, ""),
    "mana_recovery_from_flasks_also_recovers_life_%": ("also", ("mana", "life"), ""),
    "life_recovery_from_flasks_also_recovers_mana_%": ("also", ("life", "mana"), ""),
    "life_recovery_from_flasks_also_recovers_energy_shield": ("also_all", ("life", "energy_shield"), ""),
    "non_instant_mana_recovery_from_flasks_also_recovers_life": ("also_gradual", ("mana", "life"), ""),
    "using_mana_flask_grants_%_recovery_amount_as_guard_for_4s": ("guard", "mana", ""),
    "gain_%_of_total_life_recovery_as_guard_for_4_seconds_on_life_flask_use": ("guard", "life", ""),
    "additional_physical_damage_reduction_%_during_flask_effect": ("reduction", None, ""),
    "life_flask_recovery_can_overcap_life": ("flag", "flask_overflow", ""),
    "base_life_flasks_do_not_recover_life": ("flag", "no_life", ""),
    "cannot_use_charms": ("flag", "no_charms", ""),
    "keystone_oasis": ("flag", "oasis", ""),
}
# Flask stats of the flask or charm that carries them: (role, argument).
FLASK_LOCAL = {
    "local_flask_always_drinking": ("always", None),
    "unique_local_flask_recovers_no_mana": ("no_mana", None),
    "charm_gain_X_guard_for_duration": ("guard", None),
    "charm_recover_life_equal_to_x%_of_mana_flask_recovery_amount": ("copy", ("mana", "life")),
    "charm_recover_mana_equal_to_x%_of_life_flask_recovery_amount": ("copy", ("life", "mana")),
    "charm_energy_shield_recharge_starts_when_used": ("recharge_start", None),
    "charm_defend_with_double_armour_during_effect": ("double_armour", None),
    "charm_x%_of_chaos_damage_from_hits_prevented_recouped_as_life_and_mana_during_effect": ("recoup", ("prevented", ("chaos",), ("life", "mana"))),
    "local_flask_damage_taken_goes_to_life_over_4_seconds_%_during_effect": ("recoup", ("taken", TYPES, _LIFE)),
    "local_flask_removes_%_of_mana_recovery_from_life_on_use": ("removes", ("mana", "life")),
    "local_flask_removes_%_of_life_recovery_from_mana_on_use": ("removes", ("life", "mana")),
    "local_unique_flask_instantly_recovers_%_maximum_life": ("percent", ("life", 1)),
    "local_unique_flask_recover_all_mana_on_use": ("percent", ("mana", 100)),
    "local_flask_life_recovery_from_flasks_also_recovers_energy_shield": ("also_es", None),
    "local_flask_gain_power_charges_on_use": ("charge", "power"),
    "local_flask_gain_frenzy_charges_on_use": ("charge", "frenzy"),
    "local_flask_gain_endurance_charges_on_use": ("charge", "endurance"),
    "charm_grants_power_charge_when_used": ("charge", "power"),
    "charm_grants_frenzy_charge_when_used": ("charge", "frenzy"),
}
STATS = tuple(sorted(set(VOCAB) | set(FLASK_GLOBAL) | set(FLASK_LOCAL)))
# The item-domain mod lines that belong to a flask or a charm, by stat id.
_FLASK_LINE = re.compile(r"^(local_flask_|local_unique_flask_|unique_local_flask_|local_charm_)|^charm_.*(when_used|during_effect|for_duration|on_use)$"
                         r"|^charm_(possesed|recover|grants)_")


def is_flask_line(stat):
    """True when a stat of an item-domain mod acts on the flask or charm carrying it."""
    return stat not in flask_catalog_global() and (_FLASK_LINE.search(stat) is not None or stat in FLASK_LOCAL)


def flask_catalog_global():
    from ..combat.flasks import GLOBAL
    return GLOBAL


def _grab(pattern, text, what):
    m = re.search(pattern, text or "", re.S)
    if not m:
        raise ValueError(f"popup text lacks {what}")
    return m


def rules_from_text(popups):
    """The numbers the glossary texts state."""
    p = popups
    recharge = _grab(r"rate of ([\d.]+)% per second after a base delay of (\d+) seconds.*loss of Life resets", p["LifeRecharge"], "Life Recharge")
    _grab(r"will also apply to Life Recharge", p["LifeRecharge"], "the shared recharge modifiers")
    _grab(r"instead of", p["EternalYouth"], "Eternal Youth's recharge")
    _grab(r"Cannot use", p["Oasis"], "Oasis' charm rule")
    _grab(r"Excess Life.*does not Recharge", p["ZealotsOath"], "Zealot's Oath")
    _grab(r"single Guard buff at a time.*higher magnitude will be kept", p["Guard"], "the Guard stacking rule")
    _grab(r"does not \[ESRecharge\|Recharge\].*from Regeneration.*to above \[Armour\]", p["ScarredFaith"], "Scarred Faith's limits")
    return {"recoup_s": int(_grab(r"over (\d+) seconds", p["Recoup"], "recoup time").group(1)),
            "overflow": float(_grab(r"up to ([\d.]+) times", p["Overflow"], "overflow limit").group(1)),
            "guard_max_life_percent": int(_grab(r"equal to (\d+)% of your maximum Life", p["Guard"], "Guard limit").group(1)),
            "life_recharge_percent_per_s": float(recharge.group(1)), "life_recharge_delay_s": int(recharge.group(2)),
            "low_life_percent": int(_grab(r"(\d+)% of its Maximum Life or less", p["LowLife"], "Low Life").group(1)),
            "eternal_youth_less_flask_percent": int(_grab(r"(\d+)% less Life Recovery", p["EternalYouth"], "Eternal Youth").group(1)),
            "oasis_more_flask_percent": int(_grab(r"(\d+)% more Recovery", p["Oasis"], "Oasis").group(1)),
            "scarred_faith_percent_per_power": int(_grab(r"(\d+)% of Physical Damage prevented", p["ScarredFaith"], "Scarred Faith").group(1)),
            "recently_s": int(_grab(r"past (\d+) seconds", p["Recently"], "Recently").group(1))}


def flask_mods(mods, stat_ids):
    """[{"id", "generation", "level", "stats"}] of the item-domain mods with a flask or charm line. mods: `Mods` rows; stat_ids: by index."""
    out = []
    for r in mods:
        if r["Domain"] != ITEM_DOMAIN:
            continue
        stats = [[stat_ids[r[f"Stat{n}"]], r[f"Stat{n}Value"]] for n in range(1, 9) if r[f"Stat{n}"] is not None]
        if any(is_flask_line(s) for s, _ in stats):
            for s, rng in stats:
                if not isinstance(rng, list) or len(rng) != 2 or not all(type(x) is int for x in rng):
                    raise ValueError(f"Mods {r['Id']}: {s}: expected [min, max]")
            out.append({"id": r["Id"], "generation": flask_catalog.GENERATIONS.get(r["GenerationType"], str(r["GenerationType"])),
                        "level": r["Level"], "stats": stats})
    return sorted(out, key=lambda m: m["id"])


def build(popups, stat_ids, mods, csd_text, leech, flasks):
    """The snapshot body (pure; `capture` reads the tables)."""
    missing = [s for s in STATS if s not in set(stat_ids)]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    return {"schema": SCHEMA, "rules": rules_from_text(popups), "popups": {k: popups[k] for k in sorted(popups)},
            "stats": {s: wording(csd_text, s) for s in STATS}, "flask_mods": flask_mods(mods, stat_ids), "leech": leech, "flasks": flasks}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (CSD,), TABLES)
    if raw["contents"].get(CSD) is None:
        raise ValueError(f"{CSD} not found in the client")
    t = raw["tables"]
    popups = {x["Id"]: x["Definition"] for x in t["KeywordPopups"] if x["Id"] in POPUPS}
    lost = [p for p in POPUPS if p not in popups]
    if lost:
        raise ValueError("KeywordPopups lacks " + ", ".join(lost))
    body = build(popups, [x["Id"] for x in t["Stats"]], t["Mods"], raw["contents"][CSD], leech_catalog.capture(install, tools),
                 flask_catalog.capture(install, tools))
    return {**body, "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                                "bundles": raw["bundles"]}}


class Sustain:
    """A validated snapshot: `rules`, `leech` (a catalog.leech body) and `flasks` (a `catalog.flasks.Flasks` that also resolves the
    item-domain flask lines)."""

    def __init__(self, body):
        self.rules = body["rules"]
        self.stats = body["stats"]
        self.leech = leech_catalog.load(body["leech"], content_hash(body["leech"]))
        self.flasks = flask_catalog.load(body["flasks"], content_hash(body["flasks"]))
        for m in body["flask_mods"]:
            self.flasks.mods.setdefault(m["id"], m)


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("rules"), dict) or set(snapshot.get("stats", ())) != set(STATS)):
        raise ValueError("invalid or stale sustain snapshot")
    return Sustain(snapshot)


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(snap["sources"]["steam_build"], len(snap["stats"]), len(snap["flask_mods"]), content_hash(snap))


if __name__ == "__main__":
    main()
