"""Ailment and damage over time rules read from the client (#315).

What the client holds, and where:
* GameConstants: damage per minute as a percent of the hit (`IgniteHitDamagePercentPerMinute` 1200, bleeding 1800, poison 1200),
  base durations (`BaseIgniteDuration` 5, `BasePoisonDuration` 4, `BaseBleedingDuration` 8 on non-players), the ignite chance
  multiplier (`IgniteChanceMultiplier` 20) and the Flammability duration (`BaseFlammabilityDuration` 8);
* KeywordPopups: the rule text of Bleeding, Ignite, Poison, Flammability, Debuff, Withered, Decay and Ailment Application. The
  percentages and durations are parsed from the text and must equal the constants (a mismatch refuses the snapshot);
* BuffDefinitions: the rows `ignited`, `poison`, `bleeding` and `withered` (merge mode as a number, buff limit, granted stats);
* DefaultMonsterStats: `AilmentThreshold` per monster level (the divisor of Flammability);
* the stat ids this model reads. Each must exist in the Stats table; the English text of `stat_descriptions.csd` is kept.
What the client does not hold in a readable form: the names of the buff merge modes (`BuffMergeModes` has no readable table), the
Decay lifetime, cap and consumption rules, the per-stack Withered values beyond the popup's 5 percent and 10 stacks. See
docs/specs/ailments.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from .charge_sources import wording

SCHEMA = "catalog.ailments/1"
CSD = "Data/StatDescriptions/stat_descriptions.csd"
CONSTANTS = ("IgniteHitDamagePercentPerMinute", "BleedingHitDamagePercentPerMinute", "PoisonHitDamagePercentPerMinute",
             "BaseIgniteDuration", "BasePoisonDuration", "BaseBleedingDuration", "BaseBleedingDurationPlayer",
             "IgniteChanceMultiplier", "AilmentChanceExponent", "BaseFlammabilityDuration", "PlayerAilmentThresholdLifeFactor")
POPUPS = ("Ailments", "Bleeding", "Ignite", "Poison", "Flammability", "Debuff", "Withered", "Decay", "AilmentApplication",
          "Aggravate", "AggravateIgnite")
BUFFS = ("ignited", "poison", "stacking_poison", "corrupted_blood", "bleeding", "shocked", "chilled", "withered")
TABLES = (("GameConstants", ("Id", "Value", "Divisor")),
          ("KeywordPopups", ("Id", "Term", "Definition")),
          ("BuffDefinitions", ("Id", "Description", "MergeMode", "BuffLimit", "Stats", "Stats2", "ConditionStats")),
          ("DefaultMonsterStats", ("DisplayLevel", "AilmentThreshold")),
          ("Stats", ("Id",)))

# Engine vocabulary: what each client stat id means to the model. Roles are the engine's own words:
#   chance (a base percent chance of a damaging ailment on hit), chance_inc (increased chance to inflict ailments, which also
#   scales Flammability), magnitude_inc, duration_inc, faster (damage taken faster, shortens the duration), stacks (the most
#   instances the target holds), can (a damage type that also contributes to the ailment), dot_inc (increased damage over time).
# A `local` stat belongs to the worn weapon and applies to attack skills only.
_A = ("ignite", "bleed", "poison")
VOCAB = {
    "base_chance_to_poison_on_hit_%": ("chance", "poison", False),
    "chance_to_poison_on_hit_%": ("chance", "poison", False),
    "local_poison_on_hit_%": ("chance", "poison", True),
    "base_chance_to_inflict_bleeding_%": ("chance", "bleed", False),
    "local_chance_to_bleed_on_hit_%": ("chance", "bleed", True),
    "base_chance_to_ignite_%": ("chance", "ignite", False),
    "chance_to_ignite_%": ("chance", "ignite", False),
    "ailment_chance_+%": ("chance_inc", _A, False),
    "base_ignite_effect_+%": ("magnitude_inc", ("ignite",), False),
    "base_bleeding_effect_+%": ("magnitude_inc", ("bleed",), False),
    "base_poison_effect_+%": ("magnitude_inc", ("poison",), False),
    "base_damaging_ailment_effect_+%": ("magnitude_inc", _A, False),
    "ignite_duration_+%": ("duration_inc", ("ignite",), False),
    "base_bleed_duration_+%": ("duration_inc", ("bleed",), False),
    "base_poison_duration_+%": ("duration_inc", ("poison",), False),
    "base_all_ailment_duration_+%": ("duration_inc", _A, False),
    "base_elemental_status_ailment_duration_+%": ("duration_inc", ("ignite",), False),
    "fire_ailment_duration_+%": ("duration_inc", ("ignite",), False),
    "damaging_ailments_deal_damage_+%_faster": ("faster", _A, False),
    "bleeding_stacks_up_to_x_times": ("stacks_set", ("bleed",), False),
    "number_of_additional_ignites_allowed": ("stacks_add", ("ignite",), False),
    "number_of_additional_poison_stacks": ("stacks_add", ("poison",), False),
    "number_of_additional_poison_stacks_while_dual_wielding": ("stacks_add", ("poison",), False),
    "number_of_additional_poison_stacks_if_you_have_at_least_100_tribute": ("stacks_add", ("poison",), False),
    "double_number_of_poison_you_can_inflict": ("stacks_double", ("poison",), False),
    "chance_to_poison_on_hit_can_apply_multiple_stacks": ("multi", ("poison",), False),
    "poisons_you_inflict_can_stack_infintely": ("unlimited", ("poison",), False),
    "generic_poisons_you_inflict_can_stack_infintely": ("unlimited", ("poison",), False),
    "poisons_inflicted_with_melee_hits_can_stack_infinitely": ("unlimited", ("poison",), False),
    "local_hits_with_this_weapon_ignore_poison_limit": ("unlimited", ("poison",), True),
    # Decay: increased and more Decay inflicted, Decay per hit
    "decay_inflicted_+%": ("decay_inc", "all", False),
    "support_decay_decay_inflicted_+%_final": ("decay_more", "all", False),
    "base_decay_inflicted_on_hit": ("decay_on_hit", "all", False),
    "decay_inflicted_on_hit": ("decay_on_hit", "all", False),
    "all_damage_can_ignite": ("can", ("ignite", "all"), False),
    "base_chaos_damage_can_ignite": ("can", ("ignite", "chaos"), False),
    "cold_damage_can_ignite": ("can", ("ignite", "cold"), False),
    "lightning_damage_can_ignite": ("can", ("ignite", "lightning"), False),
    "all_damage_can_poison": ("can", ("poison", "all"), False),
    "base_fire_damage_can_poison": ("can", ("poison", "fire"), False),
    "base_cold_damage_can_poison": ("can", ("poison", "cold"), False),
    "base_lightning_damage_can_poison": ("can", ("poison", "lightning"), False),
    "fire_damage_can_inflict_bleeding": ("can", ("bleed", "fire"), False),
    "cold_damage_can_inflict_bleeding": ("can", ("bleed", "cold"), False),
    "chaos_damage_can_inflict_bleeding": ("can", ("bleed", "chaos"), False),
    "elemental_damage_can_inflict_bleeding": ("can", ("bleed", "elemental"), False),
    # damage over time (generic chaos DoT and the other types): increased, per type
    "damage_over_time_+%": ("dot_inc", "all", False),
    "physical_damage_over_time_+%": ("dot_inc", "physical", False),
    "fire_damage_over_time_+%": ("dot_inc", "fire", False),
    "cold_damage_over_time_+%": ("dot_inc", "cold", False),
    "chaos_damage_over_time_+%": ("dot_inc", "chaos", False),
    "damage_+%": ("dot_inc_hit", "all", False),
    "chaos_damage_+%": ("dot_inc_hit", "chaos", False),
    "fire_damage_+%": ("dot_inc_hit", "fire", False),
    "physical_damage_+%": ("dot_inc_hit", "physical", False),
    "spell_damage_+%": ("dot_inc_spell", "all", False),
}
# A stat that holds only while a condition does: the scenario must declare the condition (`Scenario.conditions`).
CONDITION = {"number_of_additional_poison_stacks_while_dual_wielding": "dual wielding",
             "number_of_additional_poison_stacks_if_you_have_at_least_100_tribute": "at least 100 Tribute"}
# A stat that applies to melee hits only.
MELEE = frozenset({"poisons_inflicted_with_melee_hits_can_stack_infinitely"})
# Skill stats read from a stat set (`catalog.skill_dot`).
SKILL_DOT = {"base_chaos_damage_to_deal_per_minute": "chaos", "base_fire_damage_to_deal_per_minute": "fire",
             "base_physical_damage_to_deal_per_minute": "physical", "base_cold_damage_to_deal_per_minute": "cold",
             "base_lightning_damage_to_deal_per_minute": "lightning"}
SPELL_DOT_FLAG = "spell_damage_modifiers_apply_to_skill_dot"
DECAY_SKILL_STAT = "base_decay_to_inflict_per_minute"
# Decay stats of a skill's stat set: consumed per minute, damage per minute while the target has Decay, Decay per hit of a non-Herald
# attack (a Herald's stat), the Decay at which the client shows a fully Decayed target, chaos damage per Decay consumed.
DECAY_SKILL = {"base_decay_to_consume_per_minute": "consume_per_minute",
               "base_chaos_damage_to_deal_per_minute_if_target_has_decay": "damage_if_decay_per_minute",
               "skill_grants_apply_X_decay_on_hit_with_non_herald_attacks": "decay_on_hit_attacks",
               "skill_grants_apply_X_decay_on_hit": "decay_on_hit_all",
               "skill_show_decay_indicator_when_enemies_have_X_decay": "indicator",
               "skill_deal_X_chaos_damage_per_decay_consumed": "damage_per_decay_consumed",
               "cannot_inflict_decay": "cannot_inflict_decay"}
# The ailment stats a skill's own stat set may carry (read as rows of the source `skill:<effect id>`).
SKILL_AILMENT_ROLES = frozenset({"chance", "chance_inc", "magnitude_inc", "duration_inc", "faster", "stacks_set", "stacks_add",
                                 "stacks_double", "multi", "unlimited", "can", "decay_inc", "decay_more", "decay_on_hit"})
SKILL_STATS = tuple(sorted({s for s, v in VOCAB.items() if v[0] in SKILL_AILMENT_ROLES} | set(SKILL_DOT) | set(DECAY_SKILL)
                           | {SPELL_DOT_FLAG, DECAY_SKILL_STAT}))
STATS = tuple(sorted(set(VOCAB) | set(SKILL_DOT) | set(DECAY_SKILL) | {SPELL_DOT_FLAG, DECAY_SKILL_STAT}))


def _int(pattern, text, what):
    found = re.findall(pattern, text)
    if len(found) < 1:
        raise ValueError(f"popup text lacks {what}")
    return int(found[0])


def rules_from_text(popups):
    """The numbers the popups state: percent of the hit per second, default durations, the Flammability rule, Withered."""
    bl, ig, po = popups["Bleeding"], popups["Ignite"], popups["Poison"]
    fl, wi = popups["Flammability"], popups["Withered"]
    out = {
        "bleed_percent": _int(r"equal to (\d+)% of the \[Premitigation", bl, "bleed percent"),
        "ignite_percent": _int(r"equal to (\d+)% of the \[Fire\]", ig, "ignite percent"),
        "poison_percent": _int(r"equal to (\d+)% of the \[Premitigation\|Pre-mitigation\] \[Physical\] and", po, "poison percent"),
        "bleed_duration_player": _int(r"lasts (\d+) seconds on players", bl, "bleed duration"),
        "bleed_duration_other": _int(r"and (\d+) seconds on non-players", bl, "bleed duration"),
        "ignite_duration": _int(r"lasts for (\d+) seconds by default", ig, "ignite duration"),
        "poison_duration": _int(r"lasts (\d+) seconds by default", po, "poison duration"),
        "flammability_duration": _int(r"lasting (\d+) seconds by default", fl, "flammability duration"),
        "flammability_percent_per": _int(r"for every (\d+)% of the target's", fl, "flammability threshold share"),
        "withered_dot_taken_percent": _int(r"applies (\d+)% increased Damage Over Time Taken", wi, "withered percent"),
        "withered_max_stacks": _int(r"inflicted up to (\d+) times", wi, "withered stacks"),
        "bleed_moving_extra_percent": _int(r"extra (\d+)% damage while the target is moving", bl, "bleed moving"),
        "debuffs_strongest_only": ("Unless otherwise stated" in popups["Debuff"] and "do not stack" in popups["Debuff"]
                                   and "strongest effect applies" in popups["Debuff"]),
    }
    if not out["debuffs_strongest_only"]:
        raise ValueError("the Debuff popup no longer states the strongest-only default with its \"Unless otherwise stated\" qualifier")
    return out


def build(constants, popups, buffs, thresholds, stat_ids, csd_text, merge_modes=None):
    """The snapshot body (pure; `capture` reads the tables). constants: {id: (value, divisor)}."""
    known = set(stat_ids)
    missing = [s for s in STATS if s not in known]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    for name in CONSTANTS:
        if name not in constants:
            raise ValueError(f"GameConstants lacks {name}")
    rules = rules_from_text(popups)
    c = {k: constants[k][0] // constants[k][1] if constants[k][0] % constants[k][1] == 0 else constants[k][0] / constants[k][1]
         for k in constants}
    # The text and the constants must agree: the percent per second is the per-minute constant over 60.
    for key, const in (("bleed_percent", "BleedingHitDamagePercentPerMinute"), ("ignite_percent", "IgniteHitDamagePercentPerMinute"),
                       ("poison_percent", "PoisonHitDamagePercentPerMinute")):
        if rules[key] * 60 != c[const]:
            raise ValueError(f"{key} in the popup differs from {const}")
    for key, const in (("ignite_duration", "BaseIgniteDuration"), ("poison_duration", "BasePoisonDuration"),
                       ("bleed_duration_other", "BaseBleedingDuration"), ("bleed_duration_player", "BaseBleedingDurationPlayer"),
                       ("flammability_duration", "BaseFlammabilityDuration")):
        if rules[key] != c[const]:
            raise ValueError(f"{key} in the popup differs from {const}")
    if rules["flammability_percent_per"] * c["IgniteChanceMultiplier"] != 100:
        raise ValueError("the Flammability share per percent differs from IgniteChanceMultiplier")
    if buffs["withered"]["buff_limit"] != rules["withered_max_stacks"]:
        raise ValueError("the Withered buff limit differs from the popup")
    return {"schema": SCHEMA, "constants": {k: c[k] for k in sorted(c)}, "rules": rules,
            "popups": {k: popups[k] for k in sorted(popups)}, "buffs": buffs,
            "ailment_threshold": thresholds,
            "stats": {s: {"wording": wording(csd_text, s)} for s in STATS},
            "merge_modes": merge_modes or {}, "merge_modes_readable": False}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (CSD,), TABLES)
    if raw["contents"].get(CSD) is None:
        raise ValueError(f"{CSD} not found in the client")
    t = raw["tables"]
    constants = {r["Id"]: (r["Value"], r["Divisor"]) for r in t["GameConstants"] if r["Id"] in CONSTANTS}
    popups = {r["Id"]: r["Definition"] for r in t["KeywordPopups"] if r["Id"] in POPUPS}
    for name in POPUPS:
        if name not in popups:
            raise ValueError(f"KeywordPopups lacks {name}")
    ids = [r["Id"] for r in t["Stats"]]
    buffs, modes = {}, {}
    for r in t["BuffDefinitions"]:
        if r["Id"] in BUFFS:
            buffs[r["Id"]] = {"merge_mode": r["MergeMode"], "buff_limit": r["BuffLimit"], "description": r["Description"],
                              "stats": [ids[i] for i in r["Stats"]], "count_stats": [ids[i] for i in r["Stats2"]],
                              "condition_stats": [ids[i] for i in r["ConditionStats"]]}
        m = modes.setdefault(str(r["MergeMode"]), {"buffs": 0, "buff_limits": {}, "examples": []})
        m["buffs"] += 1
        m["buff_limits"][str(r["BuffLimit"])] = m["buff_limits"].get(str(r["BuffLimit"]), 0) + 1
        if len(m["examples"]) < 6:
            m["examples"].append(r["Id"])
    if sorted(buffs) != sorted(BUFFS):
        raise ValueError("BuffDefinitions lacks one of " + ", ".join(BUFFS))
    levels = [(int(r["DisplayLevel"]), r["AilmentThreshold"]) for r in t["DefaultMonsterStats"]]
    if [lv for lv, _ in levels] != list(range(1, len(levels) + 1)):
        raise ValueError("DefaultMonsterStats: levels are not 1..n")
    body = build(constants, popups, buffs, [v for _, v in levels], ids, raw["contents"][CSD], modes)
    return {**body, "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                                "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("rules"), dict)):
        raise ValueError("invalid or stale ailments snapshot")
    return snapshot


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        import json
        args.out.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(snap["sources"]["steam_build"], len(snap["stats"]), content_hash(snap))


if __name__ == "__main__":
    main()
