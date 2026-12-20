"""Hand table of stat id to row templates: the frozen gear_mods/1 reference, kept as a test reference only.

It was the engine's stat table before the client stat lexicon (`pob2opt.catalog.client_stats`) replaced it. The stat
lexicon reproduces 66 of its 97 stats exactly; 27 differ only by the `Hit` tag on weapon-class rows. The audits
(`check_client_stats.py`, `check_passives.py`, `check_gear.py`, `check_typed_v6.py`) and unit tests compare the lexicon with it.
Nothing under `pob2-optimizer/pob2opt` imports it.
"""
from __future__ import annotations

import re

from pob2opt.catalog.passives import _DAMAGE, _RESISTS, _ELEMENTAL


def _t(name, tags=(), kind="INC", keywords=(), weapons=()):
    """Template (name, kind, damage_types, tags_required, keywords_required[, weapon_class])."""
    t = (name, kind, _DAMAGE.get(name), tuple(sorted(tags)), tuple(sorted(keywords)))
    return t + (tuple(sorted(weapons)),) if weapons else t


_DAMAGE_STATS = {
    "damage_+%": ("Damage", ()),
    "physical_damage_+%": ("PhysicalDamage", ()),
    "fire_damage_+%": ("FireDamage", ()),
    "cold_damage_+%": ("ColdDamage", ()),
    "lightning_damage_+%": ("LightningDamage", ()),
    "chaos_damage_+%": ("ChaosDamage", ()),
    "elemental_damage_+%": ("ElementalDamage", ()),
    "attack_damage_+%": ("Damage", ("Attack",)),
    "spell_damage_+%": ("Damage", ("Spell",)),
    "melee_damage_+%": ("Damage", ("Melee",)),
    "projectile_damage_+%": ("Damage", ("Projectile",)),
    "area_damage_+%": ("Damage", ("Area",)),
    "attack_area_damage_+%": ("Damage", ("Attack", "Area")),
    "spell_area_damage_+%": ("Damage", ("Spell", "Area")),
    "physical_attack_damage_+%": ("PhysicalDamage", ("Attack",)),
    "cold_attack_damage_+%": ("ColdDamage", ("Attack",)),
}
# Hand table, used by gear and as the audit reference: client stat id -> templates (name, kind, damage_types,
# tags_required, keywords_required).
_STATS = {k: (_t(n, tags),) for k, (n, tags) in _DAMAGE_STATS.items()}
_STATS.update({
    # KeywordFlag Attack: the skill has the Attack keyword (the others are ModFlag: the hit is one).
    "elemental_damage_with_attack_skills_+%": (_t("ElementalDamage", keywords=("Attack",)),),
    "critical_strike_chance_+%": (_t("CritChance"),),
    "spell_critical_strike_chance_+%": (_t("CritChance", ("Spell",)),),
    "base_critical_strike_multiplier_+": (_t("CritMultiplier"),),
    "attack_critical_strike_multiplier_+": (_t("CritMultiplier", ("Attack",)),),
    "base_spell_critical_strike_multiplier_+": (_t("CritMultiplier", ("Spell",)),),
    "accuracy_rating_+%": (_t("Accuracy"),),
    "accuracy_rating": (_t("Accuracy", kind="BASE"),),
    "attack_speed_+%": (_t("Speed", ("Attack",)),),
    "base_cast_speed_+%": (_t("Speed", ("Cast",)),),
    "skill_speed_+%": (_t("Speed"),),
    "base_strength": (_t("Str", kind="BASE"),),
    "base_dexterity": (_t("Dex", kind="BASE"),),
    "base_intelligence": (_t("Int", kind="BASE"),),
    "base_strength_and_dexterity": (_t("Str", kind="BASE"), _t("Dex", kind="BASE")),
    "base_strength_and_intelligence": (_t("Str", kind="BASE"), _t("Int", kind="BASE")),
    "base_dexterity_and_intelligence": (_t("Dex", kind="BASE"), _t("Int", kind="BASE")),
    "base_all_attributes": tuple(_t(a, kind="BASE") for a in ("Str", "Dex", "Int")),
    "additional_all_attributes": tuple(_t(a, kind="BASE") for a in ("Str", "Dex", "Int")),
    "additional_strength": (_t("Str", kind="BASE"),),
    "additional_dexterity": (_t("Dex", kind="BASE"),),
    "additional_intelligence": (_t("Int", kind="BASE"),),
    "strength_+%": (_t("Str"),),
    "dexterity_+%": (_t("Dex"),),
    "intelligence_+%": (_t("Int"),),
})

# Defence stats (#251): name and kind with no condition. The hit model does not read them (scope "hit").
_DEFENCE_STATS = {
    "base_maximum_life": (_t("Life", kind="BASE"),),
    "maximum_life_+%": (_t("Life"),),
    "base_maximum_mana": (_t("Mana", kind="BASE"),),
    "maximum_mana_+%": (_t("Mana"),),
    "base_maximum_energy_shield": (_t("EnergyShield", kind="BASE"),),
    "maximum_energy_shield_+%": (_t("EnergyShield"),),
    "base_evasion_rating": (_t("Evasion", kind="BASE"),),
    "evasion_rating_+%": (_t("Evasion"),),
    "base_physical_damage_reduction_rating": (_t("Armour", kind="BASE"),),
    "physical_damage_reduction_rating_+%": (_t("Armour"),),
    "evasion_and_physical_damage_reduction_rating_+%": (_t("ArmourAndEvasion"),),
    "global_armour_evasion_energy_shield_+%": tuple(_t(n) for n in ("Armour", "Evasion", "EnergyShield")),
    "base_resist_all_elements_%": (_t("ElementalResist", kind="BASE"),),
    "fire_and_chaos_damage_resistance_%": (_t("FireResist", kind="BASE"), _t("ChaosResist", kind="BASE")),
    "cold_and_chaos_damage_resistance_%": (_t("ColdResist", kind="BASE"), _t("ChaosResist", kind="BASE")),
    "lightning_and_chaos_damage_resistance_%": (_t("LightningResist", kind="BASE"),
                                                _t("ChaosResist", kind="BASE")),
    "additional_maximum_all_elemental_resistances_%": (_t("ElementalResistMax", kind="BASE"),),
    "base_spirit": (_t("Spirit", kind="BASE"),),
    "base_spirit_from_equipment": (_t("Spirit", kind="BASE"),),
    "spirit_+%": (_t("Spirit"),),
}
for _r in _RESISTS:
    _DEFENCE_STATS[f"base_{_r.lower()}_damage_resistance_%"] = (_t(f"{_r}Resist", kind="BASE"),)
    _DEFENCE_STATS[f"base_maximum_{_r.lower()}_damage_resistance_%"] = (_t(f"{_r}ResistMax", kind="BASE"),)

# Weapon-class stats (#251): the row carries weapon_class, all of whose classes must match the equipped
# weapon. The hit model keeps refusing them (scope "hit"); they apply later, when the weapon class matches.
_WEAPON_STATS = {}
for _w, _a in (("axe", "Axe"), ("dagger", "Dagger"), ("spear", "Spear"), ("sword", "Sword"),
               ("bow", "Bow"), ("quarterstaff", "Staff")):
    _WEAPON_STATS[f"{_w}_attack_speed_+%"] = (_t("Speed", ("Attack", "Hit"), weapons=(_a,)),)
for _w, _a in (("axe", "Axe"), ("dagger", "Dagger"), ("spear", "Spear"), ("sword", "Sword"), ("bow", "Bow"),
               ("crossbow", "Crossbow"), ("flail", "Flail")):
    _WEAPON_STATS[f"{_w}_damage_+%"] = (_t("Damage", ("Hit",), weapons=(_a,)),)
for _w, _a in (("bow", "Bow"), ("crossbow", "Crossbow"), ("spear", "Spear"), ("quarterstaff", "Staff")):
    _WEAPON_STATS[f"{_w}_critical_strike_multiplier_+"] = (_t("CritMultiplier", ("Hit",), weapons=(_a,)),)
_WEAPON_STATS.update({
    "critical_strike_multiplier_with_dagger_+": (_t("CritMultiplier", ("Hit",), weapons=("Dagger",)),),
    "bow_accuracy_rating_+%": (_t("Accuracy", ("Hit",), weapons=("Bow",)),),
    "damage_+%_with_one_handed_weapons": (_t("Damage", ("Hit",), weapons=("Weapon1H",)),),
    "damage_+%_with_two_handed_weapons": (_t("Damage", ("Hit",), weapons=("Weapon2H",)),),
    "damage_+%_with_one_handed_melee_weapons": (_t("Damage", ("Hit",), weapons=("Weapon1H", "WeaponMelee")),),
    "damage_+%_with_two_handed_melee_weapons": (_t("Damage", ("Hit",), weapons=("Weapon2H", "WeaponMelee")),),
    "one_handed_attack_speed_+%": (_t("Speed", ("Attack", "Hit"), weapons=("Weapon1H",)),),
    "one_handed_melee_attack_speed_+%": (_t("Speed", ("Attack", "Hit"), weapons=("Weapon1H", "WeaponMelee")),),
    "one_handed_melee_accuracy_rating_+%": (_t("Accuracy", ("Hit",), weapons=("Weapon1H", "WeaponMelee")),),
    "two_handed_melee_accuracy_rating_+%": (_t("Accuracy", ("Hit",), weapons=("Weapon2H", "WeaponMelee")),),
    "melee_accuracy_rating_+%": (_t("Accuracy", weapons=("WeaponMelee",)),),
})
_EXTRA = {**_DEFENCE_STATS, **_WEAPON_STATS}
SCOPES = ("all", "hit")


def _scope(scope):
    if scope not in SCOPES:
        raise ValueError(f"unknown scope {scope!r}")
    return scope


def all_templates():
    """Every modeled stat id with its templates: hit, defence and weapon-class stats."""
    return {**_EXTRA, **_STATS}


def _templates(stat, scope):
    """Templates of a stat. Scope "hit" is the typed-hit/4 table: no defence and no weapon-class stats."""
    t = _STATS.get(stat)
    return t if t is not None or _scope(scope) == "hit" else _EXTRA.get(stat)


def make_rows(stat, value, source, scope="all"):
    """Rows of one stat line, or None when the stat is not modeled in this scope."""
    templates = _templates(stat, scope)
    if templates is None:
        return None
    out = []
    for name, kind, types, tags, keywords, *weapons in templates:
        row = {"source": source, "stat": stat, "name": name, "kind": kind, "value": value,
               "damage_types": types, "tags_required": tags, "keywords_required": keywords}
        if weapons:
            row["weapon_class"] = weapons[0]
        out.append(row)
    return out


# Reason for a stat that is not in the table, by stat id. First match wins.
_REASONS = (
    ("display only", r"^(display_|dummy_)"),
    ("map or league mechanic", r"^(map_|brequel_)"),
    ("condition or enemy state",
     r"_(while|if|when|vs|against|after|during|to_rare)_|recently|_vs_|against_|_while$|_if$"),
    ("scaled per count or stat", r"_per_|for_each|up_to_"),
    ("weapon specific", r"^(axe|bow|claw|crossbow|dagger|flail|mace|quarterstaff|spear|sword|"
                        r"one_handed|two_handed)_|_with_(one|two)_handed|_with_(wand|dagger|bow)"),
    ("minion, companion or ally", r"minion|companion|ally|allies|spectre|shade|ballista|totem|"
                                  r"banner|hazard|trap|mine|brand|offering|warcry|herald"),
    ("conversion, extra or added damage", r"gain_as|to_gain|gained_as|added_|_added|convert"),
    ("ailment, buildup or status", r"ignite|shock|freeze|chill|poison|bleed|stun|daze|pin|"
                                   r"immobilis|electrocute|ailment|buildup|blind|armour_break"),
    ("defence, resource or recovery", r"life|mana|energy_shield|armour|evasion|resist|block|flask|"
                                      r"charm|regen|leech|recoup|recover|rage|spirit|deflect|thorns"),
    ("penetration", r"penetrat|reduce_enemy"),
    ("area, duration, cooldown or movement", r"area_of_effect|radius|duration|cooldown|movement|"
                                             r"projectile_speed|presence|knockback"),
    ("critical or damage with unmodeled scope", r"critical|crit|damage"),
)
UNMODELED = "unmodeled stat"


def _reason(stat_id):
    for reason, pattern in _REASONS:
        if re.search(pattern, stat_id):
            return reason
    return UNMODELED


def classify(stat_id: str, scope: str = "all") -> str:
    """Reason a stat is refused, or "" when it is modeled in this scope ("all", or the hit model's "hit")."""
    if _templates(stat_id, scope) is not None:
        return ""
    return _reason(stat_id)
