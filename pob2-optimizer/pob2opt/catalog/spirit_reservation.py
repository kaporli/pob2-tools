"""Spirit and reservation from the client (#351): what each granted effect reserves at each level, the supports that change it, the
stats that make the Spirit pool and the reservation efficiency, and the Spirit of base items.

Client sources (Data/Balance tables with the pinned schema):

* `GrantedEffectsPerLevel`: `Reservation` (the Spirit a skill reserves, or the Spirit a support adds to the skill it supports) and
  `ReservationMultiplier` (percent, 100 when the support leaves it alone) at every gem level.
* `GrantedEffectStatSets` and `GrantedEffectStatSetsPerLevel`: the reservation stats of a skill (`base_spirit_reservation`, the per
  socketed Curse and per banner terms, the flags that reserve Life or nothing).
* `ActiveSkills`, `ActiveSkillType`, `GrantedEffects`: the skill types, and the allowed and excluded types of a support.
* `ItemSpirit`: the Spirit of a base item (the sceptres).
* `KeywordPopups` `Efficiency`: "50% increased Reservation Efficiency" leaves 67% of the base reservation, 100% leaves 50%. The numbers
  are parsed and checked against the divisor the client code uses (`client_executable.RESERVATION`), which is what a snapshot is
  refused on if it differs.

The formula (order of the steps, integer truncation, float rounding) is read from the executable: `catalog.client_executable`.
`combat.spirit` turns this into a Spirit pool, the reservation of a skill and a legality verdict.
"""
from __future__ import annotations

import re
from fractions import Fraction

from ..chayula.client import read_files
from ..domain.identity import content_hash
from . import client_executable as exe, stat_text

# /2 (#351 part 2): the Life chain, the -2% per 1 efficiency, the final terms and the per 100 Life efficiency follow the executable
# (`client_executable.LIFE_RESERVATION`, embedded below), so a score that reserves Life cannot move without a pin change.
SCHEMA = "catalog.spirit_reservation/2"
TABLES = (("Stats", ("Id",)),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets", "ActiveSkill", "AllowedActiveSkillTypes",
                              "ExcludedActiveSkillTypes")),
          ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "AdditionalStats", "AdditionalStatsValues")),
          ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "Reservation", "ReservationMultiplier")),
          ("ActiveSkills", ("Id", "DisplayedName", "ActiveSkillTypes")),
          ("ActiveSkillType", ("Id",)),
          ("ItemSpirit", ("BaseItemType", "SpiritGranted")),
          ("BaseItemTypes", ("Id",)),
          ("KeywordPopups", ("Id", "Definition")))
# Stats of a skill or support that change what it reserves (stat ids of the client; all are checked against `Stats`).
RESERVE_STATS = (
    "base_spirit_reservation", "additional_base_spirit_reservation", "blasphemy_base_spirit_reservation_per_socketed_curse",
    "enduring_legacy_base_spirit_reservation_per_socketed_banner", "first_X_minions_have_0_base_spirit_reservation",
    "skill_no_cost_or_reservation", "skill_no_spirit_reservation", "base_skill_no_spirit_reservation",
    "skill_reserves_life_instead_of_spirit", "skill_reserves_X_life_permyriad_per_spirit_instead_of_spirit",
    "display_skill_reserves_in_all_weapon_sets", "skill_no_reservation", "skill_no_life_reservation")
# Stats that the pool and the reservation read from the build (all checked against `Stats`).
BUILD_STATS = (
    exe.SPIRIT_TERMS + tuple(exe.EFFICIENCY_KINDS) + (exe.NON_MINION,)
    + ("reservation_+%", "reservation_+%_final", "reservation_efficiency_+%", "base_reservation_efficiency_+%",
       "spirit_reservation_efficiency_+%", "base_spirit_reservation_efficiency_+%", "combined_reservation_efficiency_+%_final",
       "reservation_efficiency_+%_with_unique_abyss_jewel_socketed", "reservation_efficiency_+%_of_skills_per_socketed_idol",
       "local_spirit_+%", "local_spirit", "keystone_ancestral_bond", "totem_reservation_efficiency_+%", "spirit_does_not_exist",
       "local_cannot_give_spirit", "local_spirit_+_per_rune_or_soul_core", "body_armour_grants_spirit_+%", "life_reservation_+%",
       "life_reservation_+%_final", "life_reservation_efficiency_+%", "num_charm_slots", "local_additional_charm_slots",
       "num_charm_slots_+_if_you_have_at_least_100_tribute", "tribute", "reservation_efficiency_-2%_per_1",
       "unique_spirit_reservations_are_halved", "tactician_spirit_reservation_+%_final_for_permanent_buffs",
       "buff_skills_spirit_reservation_efficiency_+%_per_100_maximum_life", "base_life_reservation_efficiency_+%"))


# Model choice: the client sets the flag stat of each efficiency kind in code; a skill has the flag of the skill type of the same name.
FLAG_TYPES = {"skill_is_aura_skill": "Aura", "skill_is_herald_skill": "Herald", "skill_is_meta": "Meta", "skill_creates_minions": "CreatesMinion",
              "skill_creates_companions": "Companion", "base_skill_creates_skeleton_minions": "CreatesSkeletonMinion",
              "base_skill_creates_undead_minions": "CreatesUndeadMinion", "skill_is_remnant_skill": "GeneratesRemnants"}


TOTEM_TYPE = "SummonsTotem"  # model choice: skill_summons_totems is the skill type of the same name
MULTIPLE_TYPE = "MultipleReservation"  # the client type of the skills that reserve per minion


def half_away(x):
    """Round half away from zero (the client adds or subtracts 0.5 and truncates)."""
    x = Fraction(x)
    return int(x + Fraction(1, 2)) if x >= 0 else -int(-x + Fraction(1, 2))


def efficiency_examples(popups):
    """[(increase, percent of the base left)] stated by the Efficiency keyword text ("50% increased ... 67% of their base value")."""
    text = stat_text.clean(popups["Efficiency"]).replace("\r", " ")
    out = [(int(a), int(b)) for a, b in re.findall(r"(\d+)% increased Reservation Efficiency causes your Reservations to be (\d+)% of", text)]
    if not out:
        raise ValueError("the Efficiency popup is not the recorded wording")
    return out


def _name(refs, names):
    return [names[r] for r in refs or () if isinstance(r, int) and 0 <= r < len(names)]


def build(t):
    """The snapshot body from decoded tables (pure; `capture` reads them)."""
    stats = [r["Id"] for r in t["Stats"]]
    missing = [s for s in RESERVE_STATS + BUILD_STATS if s not in set(stats)]
    if missing:
        raise ValueError(f"stats missing from the client: {missing}")
    types = [r["Id"] for r in t["ActiveSkillType"]]
    popups = {r["Id"]: r["Definition"] for r in t["KeywordPopups"] if r["Id"] == "Efficiency"}
    examples = efficiency_examples(popups)
    for inc, left in examples:
        if half_away(Fraction(100 * 100, 100 + inc)) != left:
            raise ValueError(f"the Efficiency popup states {inc}% -> {left}%, which the client divisor does not give")
    absent = sorted(v for v in tuple(FLAG_TYPES.values()) + (TOTEM_TYPE, MULTIPLE_TYPE) if v not in types)
    if absent or set(FLAG_TYPES) != set(exe.EFFICIENCY_KINDS.values()):
        raise ValueError(f"skill types missing from the client: {absent}")
    names = [r["Id"] for r in t["GrantedEffects"]]
    per_level = {}
    for r in t["GrantedEffectsPerLevel"]:
        ref = r["GrantedEffect"]
        if isinstance(ref, int) and 0 <= ref < len(names):
            per_level.setdefault(names[ref], {})[r["Level"]] = (r["Reservation"], r["ReservationMultiplier"])
    sets = t["GrantedEffectStatSets"]
    by_set = {}
    for r in t["GrantedEffectStatSetsPerLevel"]:
        by_set.setdefault(r["StatSet"], {})[r["GemLevel"]] = r
    keep = set(RESERVE_STATS)

    def stat_sets(effect):
        out = {}
        for ref in [effect["StatSet"]] + list(effect["AdditionalStatSets"] or ()):
            if not isinstance(ref, int) or not 0 <= ref < len(sets):
                continue
            row = sets[ref]
            for s in _name(row["ImplicitStats"], stats):
                if s in keep:
                    out.setdefault(s, {})["implicit"] = 1
            for s, v in zip(row["ConstantStats"], row["ConstantStatsValues"]):
                if stats[s] in keep:
                    out.setdefault(stats[s], {})["constant"] = v
            for lv, p in by_set.get(ref, {}).items():
                for s, v in zip(p["AdditionalStats"], p["AdditionalStatsValues"]):
                    if stats[s] in keep:
                        out.setdefault(stats[s], {}).setdefault("levels", {})[str(lv)] = v
        return out

    effects = {}
    for effect in t["GrantedEffects"]:
        eid = effect["Id"]
        levels = per_level.get(eid, {})
        own = stat_sets(effect)
        reserves = any(res for res, _ in levels.values())
        scaled = any(mult != 100 for _, mult in levels.values())
        if not (reserves or scaled or own):
            continue
        entry = {"support": bool(effect["IsSupport"]), "levels": {str(lv): list(v) for lv, v in sorted(levels.items())}, "stats": own}
        ref = effect["ActiveSkill"]
        if effect["IsSupport"]:
            entry["allowed"] = _name(effect["AllowedActiveSkillTypes"], types)
            entry["excluded"] = _name(effect["ExcludedActiveSkillTypes"], types)
        elif isinstance(ref, int) and 0 <= ref < len(t["ActiveSkills"]):
            active = t["ActiveSkills"][ref]
            entry["name"] = active["DisplayedName"] or eid
            entry["types"] = _name(active["ActiveSkillTypes"], types)
        else:
            continue
        effects[eid] = entry
    items = {}
    base_names = [r["Id"] for r in t["BaseItemTypes"]]
    for r in t["ItemSpirit"]:
        ref = r["BaseItemType"]
        if isinstance(ref, int) and 0 <= ref < len(base_names) and r["SpiritGranted"]:
            items[base_names[ref].rsplit("/", 1)[-1]] = r["SpiritGranted"]
    if not effects or not items:
        raise ValueError("no reservation data in the client tables")
    return {"schema": SCHEMA, "effects": effects, "item_spirit": dict(sorted(items.items())),
            "efficiency_examples": examples, "exe": {k: v for k, v in sorted(exe.RESERVATION.items())},
            "exe_life": {k: v for k, v in sorted(exe.LIFE_RESERVATION.items())},
            "terms": {"spirit": list(exe.SPIRIT_TERMS), "efficiency_kinds": dict(exe.EFFICIENCY_KINDS),
                      "non_minion": exe.NON_MINION, "flag_types": dict(FLAG_TYPES)}}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (), TABLES)
    body = build(raw["tables"])
    body["sources"] = {"steam_build": build_id, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                       "bundles": raw["bundles"]}
    return body


def load(snapshot, digest):
    """The snapshot itself; a changed or hand-edited one is refused."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("effects"), dict) or not isinstance(snapshot.get("item_spirit"), dict)):
        raise ValueError("invalid or stale spirit and reservation snapshot")
    return snapshot


# The stats `combat.spirit` reads (the rest of RESERVE_STATS and BUILD_STATS are checked against the client and listed as unread).
READ = (("base_spirit", "base_spirit_from_equipment", "cannot_gain_spirit_from_equipment", "spirit_+%", "local_spirit_+%",
         "spirit_+_if_at_least_200_strength", "spirit_+_if_at_least_200_intelligence", "spirit_+_if_at_least_200_dexterity",
         "reservation_+%", "reservation_+%_final", "reservation_efficiency_+%", "base_reservation_efficiency_+%",
         "spirit_reservation_efficiency_+%", "base_spirit_reservation_efficiency_+%", "combined_reservation_efficiency_+%_final",
         exe.NON_MINION, "keystone_ancestral_bond", "totem_reservation_efficiency_+%", "spirit_does_not_exist", "local_cannot_give_spirit",
         "local_spirit", "local_spirit_+_per_rune_or_soul_core", "body_armour_grants_spirit_+%", "max_life_%_as_spirit",
         "spirit_+_per_2_levels", "+1_spirit_per_X_energy_shield_on_body_armour", "+1_spirit_per_X_evasion_rating_on_body_armour",
         "ascendancy_beidats_will_spirit_+_per_X_maximum_life", "unique_prism_guardian_spirit_+_per_X_maximum_life",
         "spirit_+_per_empty_charm_slot", "spirit_+%_per_equipped_corrupted_item", "vivisection_spirit_+%_final",
         "keystone_lord_of_the_wilds", "spirit_+%_if_you_have_at_least_100_tribute", "spirit_+%_per_stackable_unique_jewel",
         "base_spirit_per_socketed_idol", "life_reservation_+%", "life_reservation_+%_final", "num_charm_slots",
         "local_additional_charm_slots", "num_charm_slots_+_if_you_have_at_least_100_tribute", "skill_reserves_life_instead_of_spirit",
         "skill_reserves_X_life_permyriad_per_spirit_instead_of_spirit", "first_X_minions_have_0_base_spirit_reservation")
        + tuple(exe.EFFICIENCY_KINDS)
        + ("base_spirit_reservation", "additional_base_spirit_reservation", "blasphemy_base_spirit_reservation_per_socketed_curse",
           "enduring_legacy_base_spirit_reservation_per_socketed_banner", "skill_no_cost_or_reservation", "skill_no_spirit_reservation",
           "base_skill_no_spirit_reservation")
        # Read since the executable's Life and efficiency functions were decoded (docs/specs/aura-effects.md).
        + ("reservation_efficiency_-2%_per_1", "unique_spirit_reservations_are_halved",
           "tactician_spirit_reservation_+%_final_for_permanent_buffs", "buff_skills_spirit_reservation_efficiency_+%_per_100_maximum_life",
           "base_life_reservation_efficiency_+%"))


def claims():
    """{stat id: reader} the Spirit and reservation model reads (for the coverage map)."""
    return {s: "Spirit and reservation model (opt-in, combat.spirit, ClientScorer spirit=)" for s in READ}
