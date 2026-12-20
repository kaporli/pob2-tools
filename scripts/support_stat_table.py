"""The retired v1/v2 support stat table, kept as a test reference (it was `catalog/hit_supports.py` `_STATS`, `_SPECS`, `_NEUTRAL`).

The engine reads support rows from the client stat text (support catalog v3). This table is the hand-written
list the v1/v2 catalogs used: `scripts/check_support_table.py` compares each of its 26 stats with the row the client text gives.
"""
ELEMENTAL = ("fire", "cold", "lightning")
# v1 catalog: effect id -> (required skill tags, stat id).
SPECS = {
    "SupportElementalFocusPlayer": (("Hit",), "support_gem_elemental_damage_+%_final"),
    "SupportControlledDestructionPlayer": (
        ("Hit", "Spell"), "support_controlled_destruction_spell_damage_+%_final"),
}
# v2 stat table: stat id -> (kind, damage types or None for all, required skill tags).
STATS = {
    "support_gem_elemental_damage_+%_final": ("MORE", ELEMENTAL, ()),
    "support_controlled_destruction_spell_damage_+%_final": ("MORE", None, ("Hit",)),
    "support_steel_infusion_elemental_damage_+%_final": ("MORE", ELEMENTAL, ()),
    "support_attack_skills_elemental_damage_+%_final": ("MORE", ELEMENTAL, ("Attack",)),
    "support_melee_physical_damage_+%_final": ("MORE", ("physical",), ("Melee",)),
    "support_cold_and_fire_damage_+%_final": ("MORE", ("cold", "fire"), ()),
    "support_cold_and_lightning_damage_+%_final": ("MORE", ("cold", "lightning"), ()),
    "support_fire_and_lightning_damage_+%_final": ("MORE", ("fire", "lightning"), ()),
    "support_area_concentrate_area_damage_+%_final": ("MORE", None, ("Area",)),
    "support_advancing_assault_projectile_damage_+%_final": ("MORE", None, ("Projectile",)),
    "support_retreating_assault_melee_damage_+%_final": ("MORE", None, ("Melee",)),
    "support_additional_fissures_damage_+%_final": ("MORE", None, ("Hit",)),
    "support_deadly_poison_hit_damage_+%_final": ("MORE", None, ("Hit",)),
    "support_deep_cuts_hit_damage_+%_final": ("MORE", None, ("Hit",)),
    "support_stronger_ignites_hit_damage_+%_final": ("MORE", None, ("Hit",)),
    "support_auto_shotgun_damage_+%_final": ("MORE", None, ()),
    "support_deliberation_damage_+%_final": ("MORE", None, ()),
    "support_hourglass_damage_+%_final": ("MORE", None, ()),
    "support_multiple_damage_+%_final": ("MORE", None, ()),
    "support_nova_projectiles_damage_+%_final": ("MORE", None, ()),
    "support_slow_cast_spell_damage_+%_final": ("MORE", None, ()),
    "support_spell_cascade_damage_+%_final": ("MORE", None, ()),
    "support_sunblast_hazard_hazard_damage_+%_final": ("MORE", None, ()),
    "support_wall_fortress_hit_damage_+%_final": ("MORE", None, ()),
    "trigger_meta_gem_damage_+%_final": ("MORE", None, ()),
    "damage_+%": ("INC", None, ()),
}
# Stats that did not change the damage of one hit.
NEUTRAL = frozenset({
    "support_melee_physical_damage_attack_speed_+%_final",
    "support_concentrated_effect_skill_area_of_effect_+%_final",
    "wall_maximum_length_+%",
})
