"""Constants read from the installed client executable by static analysis (#339). Not data files: the numbers are in code.

File `PathOfExileSteam.exe` (the 85 MB game binary; `PathOfExile_x64Steam.exe` is a 496 KB launcher), Steam build 27491293, image
base 0x140000000. Each entry gives the RVA of the instruction that uses the value, the RVA of the constant when it is a data constant, and what the code
does with it. All addresses are RVAs from the image base, not file offsets.
The analysis is read only and is described in docs/specs/client-executable.md. Only the values and addresses are kept here.
"""
from __future__ import annotations

BUILD = 27491293
IMAGE = "PathOfExileSteam.exe"

# name: (value, RVA of the instruction that uses it, RVA of the constant itself or None for an immediate operand, what the code does)
VALUES = {
    # 0x2b94cd0: armour reduction = min(maximum / 100, extra / 100 + A / (A + RATIO * D)) - penalty / 100, with A the absolute armour,
    # D the hit damage, extra the stat additional_physical_damage_reduction_%_against_hits and penalty (r9) the enemy physical
    # reduction penalty of the outgoing hit callers (0 in the character sheet estimates).
    "armour_ratio": (10, 0x2b94cfb, 0x3bd61c8, "armour reduction = armour / (armour + 10 * hit damage), mulss with 10.0f"),
    # 0x271f8f0: resistance = min(maximum, max(uncapped, FLOOR)). Same shape for the four elements.
    "resistance_floor": (-200, 0x271fa78, None, "resistance = min(maximum, max(uncapped, -200)), mov ecx, 0xffffff38"),
    # 0x271e470: maximum fire resistance = min(sum, CAP) unless an override stat applies.
    "maximum_resistance_cap": (90, 0x271e59c, None, "maximum resistance = min(base and additions, 90), mov ecx, 0x5a"),
    # 0x2b94f10: deflect fraction = clamp(SCALE * (1 - A / (A + RATING_SCALE * B)), 0, CAP) with A the accuracy and B the
    # deflection rating. 0 when B is 0.
    "deflect_rating_scale": (0.12, 0x2b94f53, 0x3bd57b4, "weight of the deflection rating against the accuracy (32 bit float)"),
    "deflect_scale": (1.5, 0x2b94f67, 0x3bd5da8, "deflect fraction = 1.5 * (1 - accuracy / (accuracy + 0.12 * rating))"),
    "deflect_cap": (0.95, 0x2b94f32, None, "highest deflect fraction, mov dword ptr [rsp+0x38], 0x3f733333 (32 bit float)"),
}

# Reservation and Spirit (#351). Functions of the build above, read by stat index (exe index = Stats row + 1). Integer steps truncate toward
# zero (the compiler's divide by 100 and by 10000); the last step is a float divide rounded half away from zero (add or subtract 0.5, then
# cvttss2si) and clamped at 0. Order of the Spirit reservation of a skill (function 0x27d4b20 and its twin 0x27d4e49):
#   base      = (base_spirit_reservation + additional_base_spirit_reservation) * combined_support_reservation_multiplier_permyriad / 10000
#               (0x27d1280, truncated; the permyriad stat is the product of the supports' reservation multipliers)
#   base     += base * reservation_+% / 100                      (0x3258, truncated)
#   base     += base * reservation_+%_final / 100                (0x325d, truncated)
#   divisor   = (100 + reservation_efficiency_+% + spirit_reservation_efficiency_+%) * (100 + combined_reservation_efficiency_+%_final) / 100
#   reserved  = max(0, round_half_away(base * 100 / divisor))     (a divisor of 0 or less reserves everything)
# `reservation_efficiency_+%` of a skill is the sum of base_reservation_efficiency_+% and the stats of the kinds the skill is (function
# 0x27691b0, flags skill_is_aura_skill, skill_is_herald_skill, skill_is_meta, skill_creates_minions, skill_creates_companions, ...).
# Spirit (function 0x27f4340): the pool is round_half_away(total_base_spirit_after_conversion * (100 + increases) / 100), no minimum;
# the base adds base_spirit, base_spirit_from_equipment (0x27f4a67, none with cannot_gain_spirit_from_equipment) and the attribute,
# body armour and life terms listed in `SPIRIT_TERMS`.
# Totem branch of function 0x27d1280 (keystone_ancestral_bond with skill_summons_totems): the base is round_half_away(7500 / (100 +
# totem_reservation_efficiency_+%)) in float32, 0x7fffffff when the divisor is not positive, replacing base_spirit_reservation and the
# additional reservation, then the permyriad multiplier as above. The keystone text says "Totems reserve 75 Spirit each" (7500 / 100).
# Float arithmetic of the last reservation step is float32: float(base) x 100 / divisor, with divisor = float(100 + spirit efficiency
# + efficiency) x max((100 + combined final) / 100, 0) (function 0x1c1b70 is max with 0); round by sign (+0.5 when the value is not
# negative, else -0.5), then truncate. Spirit pool (0x27f4340): float32 base x max((100 + increases) / 100, 0) x max((100 + vivisection final)
# / 100, 0) x (0.5 with keystone_lord_of_the_wilds) rounded by sign; the base is clamped at 0 (0x27f4a24, cmovg) and the life conversion
# (0x27f47a0) is round(before + life x max(percent / 100, 0)).
RESERVATION = {
    "reservation_base": 0x27d1280, "reservation_chain": 0x27d4b20, "efficiency_kinds": 0x27691b0, "spirit_pool": 0x27f4340,
    "spirit_base": 0x27f4a24, "spirit_conversion": 0x27f47a0, "totem_base": 7500, "half": 0.5, "hundred": 100, "permyriad": 10000,
    "lord_of_the_wilds": 0.5,
}
SPIRIT_TERMS = (
    "base_spirit", "base_spirit_from_equipment", "base_spirit_per_socketed_idol", "cannot_gain_spirit_from_equipment",
    "ascendancy_beidats_will_spirit_+_per_X_maximum_life", "unique_prism_guardian_spirit_+_per_X_maximum_life",
    "+1_spirit_per_X_evasion_rating_on_body_armour", "+1_spirit_per_X_energy_shield_on_body_armour",
    "spirit_+_if_at_least_200_strength", "spirit_+_if_at_least_200_intelligence", "spirit_+_if_at_least_200_dexterity",
    "spirit_+_per_empty_charm_slot", "max_life_%_as_spirit", "spirit_+_per_2_levels",
    "spirit_+%", "spirit_+%_per_stackable_unique_jewel", "spirit_+%_per_equipped_corrupted_item",
    "spirit_+%_if_you_have_at_least_100_tribute", "vivisection_spirit_+%_final", "keystone_lord_of_the_wilds",
    "virtual_spirit_does_not_exist",
)
# Stats that raise or lower the efficiency of a skill of one kind, with the client's own flag stat for the kind.
EFFICIENCY_KINDS = {
    "reservation_efficiency_+%_of_aura_skills": "skill_is_aura_skill",
    "reservation_efficiency_+%_of_herald_skills": "skill_is_herald_skill",
    "reservation_efficiency_+%_of_meta_skills": "skill_is_meta",
    "reservation_efficiency_+%_of_minion_skills": "skill_creates_minions",
    "reservation_efficiency_+%_of_companion_skills": "skill_creates_companions",
    "reservation_efficiency_+%_of_skeleton_minion_skills": "base_skill_creates_skeleton_minions",
    "reservation_efficiency_+%_of_undead_minion_skills": "base_skill_creates_undead_minions",
    "reservation_efficiency_+%_of_remnant_skills": "skill_is_remnant_skill",
}
NON_MINION = "reservation_efficiency_+%_of_non_minion_skills"


def value(name):
    return VALUES[name][0]
