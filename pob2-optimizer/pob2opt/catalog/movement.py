"""Movement and travel data read from the client (#370).

What the client holds, and where:
* `Metadata/Characters/Character.ot`: Pathfinding `base_speed` (units per second) and `sprint_movement_speed_+%`.
* Units: 10 per metre. The dodge roll distance texts divide their value by ten and say "metre", and Character.ot
  `base_presence_radius` 40 is the Presence popup's 4 metres. "Per second" comes from the executable (docs/specs/movement.md).
* `ArmourTypes.IncreasedMovementSpeed` (hundredths of a percent) per base, and the ArmourPenalties popup that calls it "less
  Movement Speed" for body armours and shields.
* GrantedEffectStatSets and GrantedEffectStatSetsPerLevel: the action movement stats, `can_perform_skill_while_moving`, the charge
  speeds, the blink and dodge roll distances and the support penalty multipliers, per effect and part (part 1 the primary set).
* GrantedEffects.CastTime, CooldownNotRecoverDuringActive and GrantedEffectsPerLevel cooldown and stored uses of the travel effects, and
  the attack time numbers of the charges (their start lasts one use).
* The dodge roll: the length of its animations (`OneRig.amd`, milliseconds) and the end of its `lock_cancelling` event
  (`base_dodge_roll.atl`), the earliest moment another action can replace it.
* `WeaponTypes.RangeMax`: the reach of the leaps that go as far as the weapon. The Werewolf popup: the movement speed of that form.
* `Data/StatDescriptions/stat_descriptions.csd`, then the passive skill and monster files: the wording of each stat in `VOCAB`. A wording that no longer matches refuses the
  capture.
The executable's rules are listed in docs/specs/movement.md with their RVAs.
"""
from __future__ import annotations

import base64
import json
import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from .delivery import unlink, wording

SCHEMA = "catalog.movement/2"
CHARACTER = "Metadata/Characters/Character.ot"
CSD = "Data/StatDescriptions/stat_descriptions.csd"
# read after it, for the stats it does not word
MORE_CSD = tuple(f"Data/StatDescriptions/{n}_stat_descriptions.csd" for n in ("passive_skill", "monster"))
ROLL_TIMELINE = "Metadata/Characters/Timelines/base_dodge_roll/base_dodge_roll.atl"
ROLL_MOTION = "Art/Models/CharactersFour/Animations/BaseDodgeRoll/OneRig.amd"
POPUPS = ("ArmourPenalties", "Sprint", "Presence", "Werewolf")
TABLES = (("Stats", ("Id",)), ("KeywordPopups", ("Id", "Definition")), ("BaseItemTypes", ("Id", "ItemClass")), ("ItemClasses", ("Id",)),
          ("ArmourTypes", ("BaseItemType", "IncreasedMovementSpeed")), ("WeaponTypes", ("BaseItemType", "RangeMax")),
          ("GrantedEffects", ("Id", "StatSet", "AdditionalStatSets", "CastTime", "CooldownNotRecoverDuringActive")),
          ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "StoredUses", "Cooldown", "AttackTime", "AttackSpeedMultiplier")),
          ("GrantedEffectStatSets", ("ImplicitStats", "ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "FloatStats", "BaseResolvedValues", "AdditionalStats",
                                             "AdditionalStatsValues")))
UNITS_PER_METRE = 10

ACTION = "movement_speed_+%_final_while_performing_action"
RAMP = "movement_speed_acceleration_+%_per_second_while_performing_action"
LOCK = "movement_speed_while_performing_action_locked_duration_%"
MOVES = "can_perform_skill_while_moving"
CHARGE = ("shield_charge_base_movement_speed", "bear_rampage_base_movement_speed")
CHANNEL = "base_minimum_channel_time_ms"
# What the attack time of a charge is made of besides its AttackTime or its weapon's.
TIME_OVERRIDE = "active_skill_base_attack_time_override"
TIME_ADDED = "bear_skills_additional_base_attack_time_when_performing_from_default_stance"
FIXED_SPEED = "attack_speed_cannot_be_modified"
BLINK = "blink_travel_distance"
ROLL = "dodge_roll_base_travel_distance"
DODGE_ROLL = "DodgeRollPlayer"
TRAVEL_STATS = (*CHARGE, BLINK, ROLL)
# Support stats that multiply the penalty for moving while using a skill.
SUPPORT_PENALTY = ("support_mobility_movement_speed_penalty_+%_final_while_performing_action",
                   "support_deliberation_movement_speed_penalty_+%_final_while_performing_action")

# The leaps the model travels with. "flat": the reach in units; None: the reach of the worn weapon plus the skill's own.
LEAPS = {"LeapSlamPlayer": 60, "MoltenCrashPlayer": 60, "WolfPouncePlayer": 60, "ThunderousLeapPlayer": None, "VaultingImpactPlayer": None}
LEAP_LEAST = "skill_minimum_use_time_ms"
LEAP_ADDED = "skill_added_attack_time_by_distance_ms"
LEAP_STEP = "melee_conditional_step_distance"
LEAP_REACH = "attack_maximum_action_distance_+"
BUFF = "base_skill_buff_movement_speed_+%_to_apply"
EFFECT_STATS = (ACTION, RAMP, LOCK, CHANNEL, *TRAVEL_STATS, *SUPPORT_PENALTY, BUFF)
FORMS = {"werewolf": "Werewolf"}  # form: the popup that gives its movement speed

# stat: (role, condition or scope, key fragment of the wording; None: the wording ends with the scope).
# increased: a term of the sum of increases; with a condition phrase it counts for that phrase's uptime. count: a term times a count
# (the phrase names it). declared: a term whose condition only the scenario gives. evasion_step: 1% per value Evasion, up to 75%.
# only_base, spirit_only: the two "other modifiers do not apply" stats. more: a final multiplier. ignore_armour, base_floor: flags.
# sprint: a term of the sprint bonus. sprint_half: halves it. no_sprint: a flag. penalty: increases the penalty for moving while using a
# skill (scope: a skill type). penalty_more: multiplies it. roll_*: dodge roll distance in units, and its speed. slow_potency: a term of
# the Slowing Potency on the player. slow_immune: slows do nothing (scope: only then). action_floor: the action speed is never slowed.
SPEED_ROLES = ("increased", "declared", "count")
VOCAB = {
    "base_movement_velocity_+%": ("increased", "", r"Speed$"),
    "movement_velocity_+%_when_on_low_life": ("increased", "when on Low Life", None),
    "movement_velocity_+%_when_on_full_life": ("increased", "when on Full Life", None),
    "movement_speed_+%_if_enemy_killed_recently": ("increased", "if you've Killed Recently", r"Killed.* Recently$"),
    "movement_speed_+%_while_you_have_energy_shield": ("increased", "while you have Energy Shield", None),
    "movement_velocity_+%_on_full_energy_shield": ("increased", "while on Full Energy Shield", None),
    "movement_speed_+%_while_dual_wielding": ("increased", "while Dual Wielding", None),
    "movement_speed_+%_while_surrounded": ("increased", "while Surrounded", None),
    "movement_velocity_+%_while_ignited": ("increased", "while Ignited", None),
    "movement_speed_+%_while_bleeding": ("increased", "while Bleeding", None),
    "movement_speed_+%_against_bloodlusting_enemies": ("increased", "while an enemy with an Open Weakness is in your Presence", None),
    "parry_movement_speed_+%_if_youve_parried_recently": ("increased", "if you've successfully Parried Recently", None),
    "movement_speed_+%_while_in_stealth": ("declared", "while in Stealth", None),
    "movement_velocity_+%_while_cursed": ("declared", "while Cursed", None),
    "movement_speed_+%_while_affected_by_ailment": ("declared", "while affected by an Ailment", None),
    "movement_speed_+%_if_used_a_warcry_recently": ("declared", "if you've used a Warcry Recently", None),
    "movement_speed_+%_if_used_a_mark_recently": ("declared", "if you've used a Mark Recently", None),
    "movement_speed_+%_during_flask_effect": ("declared", "during any Flask Effect", None),
    "movement_speed_+%_while_using_charm": ("declared", "while you have an active Charm", None),
    "movement_velocity_+%_per_frenzy_charge": ("count", "per Frenzy Charge", None),
    "movement_speed_+%_per_power_charge": ("count", "per Power Charge", None),
    "movement_speed_+%_per_endurance_charge": ("count", "per Endurance Charge", None),
    "movement_velocity_+1%_per_X_evasion_rating": ("evasion_step", "", r"^1% .* Evasion Rating, up to 75%"),
    "movement_speed_is_only_base_+1%_per_x_evasion_rating": ("only_base", "", r" 25%, plus 1% per .* 75%"),
    "abyss_socketable_movement_speed_is_only_base_+%_per_15_spirit_up_to_+40%": ("spirit_only", "", r"per 15 Spirit, .* 40%"),
    "vivisection_movement_speed_+%_final": ("more", "", r"(less|more) Movement Speed$"),
    "ignore_armour_movement_penalties": ("ignore_armour", "", r"^Ignore .* from Armour$"),
    "movement_speed_cannot_be_reduced_below_base": ("base_floor", "", r"below base value$"),
    "sprint_movement_speed_+%": ("sprint", "", r"while Sprinting$"),
    "keystone_unwavering_stance": ("sprint_half", "", r"Unwavering"),
    "cannot_sprint": ("no_sprint", "", r"cannot Sprint$"),
    "movement_speed_penalty_+%_while_performing_action": ("penalty", "", r"using Skills while moving$"),
    "movement_speed_penalty_+%_while_performing_fire_skills": ("penalty", "Fire", r"using Fire Skills while moving$"),
    "movement_speed_penalty_+%_while_performing_cold_skills": ("penalty", "Cold", r"using Cold Skills while moving$"),
    "deadeye_movement_speed_penalty_+%_final_while_performing_action": ("penalty_more", "", r"(less|more) .*using Skills while moving$"),
    "dodge_roll_base_travel_distance": ("roll_distance", "", r"metres? to Dodge Roll distance$"),
    "dodge_roll_travel_distance_+_if_dodge_rolled_recently": ("roll_distance_recent", "", r"distance if you've .* Recently$"),
    "dodge_roll_travel_distance_+_if_not_dodge_rolled_recently": ("roll_distance_fresh", "", r"distance if you haven't .* Recently$"),
    "dodge_roll_speed_+%": ("roll_speed", "", r"faster Dodge Roll$"),
    "base_slow_potency_+%": ("slow_potency", "", r"Slowing Potency .* on You$"),
    "slow_potency_+%_while_totem_active": ("slow_potency", "while you have a Totem", r"Slowing Potency .* while you have a Totem$"),
    "slows_have_no_potency_on_you": ("slow_immune", "", r"unaffected by Slows$"),
    "slows_have_no_potency_on_you_while_sprinting": ("slow_immune", "while Sprinting", r"unaffected by Slows while Sprinting$"),
    "action_speed_cannot_be_reduced_below_base": ("action_floor", "", r"^Action Speed .* below base value$"),
}


def fits(stat, text):
    """True when a client wording still says what the role of the stat rests on."""
    role, scope, key = VOCAB[stat]
    if role in SPEED_ROLES and "increased Movement Speed" not in text:
        return False
    return bool(re.search(key or re.escape(scope) + "$", text))


def character(text):
    """base_speed and the sprint numbers of Character.ot. Refuses a file that does not state each once."""
    out = {}
    for key, pattern in (("base_speed", r"^\s*base_speed\s*=\s*(\d+)\s*$"),
                         ("sprint_pct", r'^\s*"?sprint_movement_speed_\+%"?\s*=\s*(\d+)\s*$'),
                         ("presence_units", r'^\s*"?base_presence_radius"?\s*=\s*(\d+)\s*$')):
        found = re.findall(pattern, text.replace("\r", ""), re.M)
        if len(found) != 1:
            raise ValueError(f"{key} not found once in Character.ot")
        out[key] = int(found[0])
    return out


def check_popups(popups, char):
    """The popup statements the model rests on; raises when one changed."""
    armour, sprint, presence, *_ = (unlink(popups[k]).replace("\r", "") for k in POPUPS)
    if "less Movement Speed" not in armour:
        raise ValueError("the ArmourPenalties popup does not say less Movement Speed")
    if f"{char['sprint_pct']}% increased" not in sprint:
        raise ValueError("the Sprint popup and Character.ot differ")
    m = re.search(r"(\d+) metre", presence)
    if not m or int(m.group(1)) * UNITS_PER_METRE != char["presence_units"]:
        raise ValueError("the Presence popup and base_presence_radius do not give ten units per metre")


def forms(popups):
    """{form: percent increased movement speed while not sprinting} from the popups."""
    out = {}
    for form, popup in FORMS.items():
        found = re.findall(r"(\d+)% increased movement speed", unlink(popups[popup]), re.I)
        if len(found) != 1:
            raise ValueError(f"the {popup} popup does not give one movement speed")
        out[form] = int(found[0])
    return out


def weapon_range(tables):
    """{item class: reach in units} of the weapon classes whose bases share one."""
    seen = {}
    for row in tables["WeaponTypes"]:
        base = tables["BaseItemTypes"][row["BaseItemType"]]
        seen.setdefault(tables["ItemClasses"][base["ItemClass"]]["Id"], set()).add(row["RangeMax"])
    return {c: v.pop() for c, v in sorted(seen.items()) if len(v) == 1}


def dodge_roll(timeline, motion):
    """{"animation_ms", "lock_end_ms"} of a dodge roll on foot. timeline: the .atl text (JSON). motion: the .amd text, per animation its
    name, "once", its length in milliseconds and its keys. Refuses rolls of different lengths and a timeline with no single lock."""
    lengths = {int(ms) for ms in re.findall(r'^"dodge_\w+_01(?:_moving|_sprinting)?"\s+once\s+(\d+)\s', motion.replace("\r", ""), re.M)}
    if len(lengths) != 1:
        raise ValueError(f"the dodge roll animations do not share one length: {sorted(lengths)}")
    ends = [e["end_time"] for a in json.loads(timeline)["animations"] if a.get("name") == "GP_dodge_roll_base_01"
            for e in a.get("events", ()) if e.get("name") == "lock_cancelling"]
    length = lengths.pop()
    if len(ends) != 1 or not 0 < round(ends[0] * 1000) <= length:
        raise ValueError("the dodge roll timeline does not hold one lock_cancelling event within the roll")
    return {"animation_ms": length, "lock_end_ms": round(ends[0] * 1000)}


def project_effects(tables):
    """{effect id: {"parts": {part: {"constants", "levels", "flags"}}, travel effects also "cast_ms", "cooldown_while_active" and
    "uses": {level: [cooldown ms, stored uses]}, leaps also "leap": {"flat", "reach", "step", "least_ms", "added_ms"}, charges and leaps also "attack": {"override_ms", "added_ms", "fixed_speed", "levels": {level:
    [AttackTime ms, AttackSpeedMultiplier percent]}}}} for each effect with a stat of `EFFECT_STATS` or the flag that it can be used
    while moving."""
    ids = [r["Id"] for r in tables["Stats"]]
    wanted = {i: n for i, n in enumerate(ids) if n in EFFECT_STATS}
    flag = ids.index(MOVES)
    sets, by_set = tables["GrantedEffectStatSets"], {}
    for row in tables["GrantedEffectStatSetsPerLevel"]:
        got = {wanted[s]: v for a, b in (("FloatStats", "BaseResolvedValues"), ("AdditionalStats", "AdditionalStatsValues"))
               for s, v in zip(row[a], row[b]) if s in wanted}
        if got:
            by_set.setdefault(row["StatSet"], {})[str(row["GemLevel"])] = got
    out, travel = {}, {}
    for i, effect in enumerate(tables["GrantedEffects"]):
        parts = {}
        for k, ref in enumerate([effect["StatSet"], *(effect["AdditionalStatSets"] or ())], 1):
            if type(ref) is not int or not 0 <= ref < len(sets):
                continue
            const = {wanted[s]: v for s, v in zip(sets[ref]["ConstantStats"], sets[ref]["ConstantStatsValues"]) if s in wanted}
            levels = by_set.get(ref, {})
            moves = flag in sets[ref]["ImplicitStats"]
            if const or levels or moves:
                parts[str(k)] = {"constants": const, "levels": levels, "flags": [MOVES] if moves else []}
        leap = effect["Id"] in LEAPS
        if not parts and not leap:
            continue
        out[effect["Id"]] = {"parts": parts}
        if leap or any(s in TRAVEL_STATS for p in parts.values() for s in (*p["constants"], *(x for v in p["levels"].values() for x in v))):
            out[effect["Id"]].update(cast_ms=effect["CastTime"], uses={},
                                     cooldown_while_active=not effect["CooldownNotRecoverDuringActive"])
            travel[i] = effect["Id"]
        if leap or any(s in CHARGE for p in parts.values() for s in p["constants"]):
            main = sets[effect["StatSet"]]
            const = {ids[s]: v for s, v in zip(main["ConstantStats"], main["ConstantStatsValues"])}
            out[effect["Id"]]["attack"] = {"override_ms": const.get(TIME_OVERRIDE, 0), "added_ms": const.get(TIME_ADDED, 0),
                                           "fixed_speed": ids.index(FIXED_SPEED) in main["ImplicitStats"], "levels": {}}
            if leap:
                out[effect["Id"]]["leap"] = {"flat": LEAPS[effect["Id"]], "reach": const.get(LEAP_REACH, 0), "step": const.get(LEAP_STEP, 0),
                                             "least_ms": const.get(LEAP_LEAST, 0), "added_ms": const.get(LEAP_ADDED, 0)}
    for row in tables["GrantedEffectsPerLevel"]:
        if row["GrantedEffect"] in travel:
            entry = out[travel[row["GrantedEffect"]]]
            entry["uses"][str(row["Level"])] = [row["Cooldown"], row["StoredUses"]]
            if "attack" in entry:
                entry["attack"]["levels"][str(row["Level"])] = [row["AttackTime"], row["AttackSpeedMultiplier"]]
    return dict(sorted(out.items()))


def build(tables, character_text, csd_text, timeline, motion):
    """The snapshot body (pure)."""
    ids = {r["Id"] for r in tables["Stats"]}
    missing = [s for s in (*VOCAB, *EFFECT_STATS, MOVES, TIME_OVERRIDE, TIME_ADDED, FIXED_SPEED, LEAP_LEAST, LEAP_ADDED, LEAP_STEP, LEAP_REACH) if s not in ids]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    char = character(character_text)
    popups = {r["Id"]: r["Definition"] for r in tables["KeywordPopups"] if r["Id"] in POPUPS}
    if set(popups) != set(POPUPS):
        raise ValueError("KeywordPopups lacks one of " + ", ".join(POPUPS))
    check_popups(popups, char)
    stats = {}
    for stat, (role, scope, _) in VOCAB.items():
        text = wording(csd_text, stat)
        if not fits(stat, text):
            raise ValueError(f"{stat}: client wording {text!r} does not match its role {role}")
        stats[stat] = {"role": role, "scope": scope, "wording": text}
    bases = tables["BaseItemTypes"]
    penalty = {bases[r["BaseItemType"]]["Id"]: r["IncreasedMovementSpeed"] for r in tables["ArmourTypes"] if r["IncreasedMovementSpeed"]}
    return {"schema": SCHEMA, **char, "units_per_metre": UNITS_PER_METRE, "popups": popups, "stats": stats,
            "dodge_roll": dodge_roll(timeline, motion), "armour_permyriad": dict(sorted(penalty.items())), "effects": project_effects(tables),
            "forms": forms(popups), "weapon_range": weapon_range(tables)}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (CHARACTER, CSD, *MORE_CSD, ROLL_TIMELINE, "bin:" + ROLL_MOTION), TABLES)
    for path in (CHARACTER, CSD, *MORE_CSD, ROLL_TIMELINE):
        if raw["contents"].get(path) is None:
            raise ValueError(f"{path} not found in the client")
    motion = base64.b64decode(raw["binary"][ROLL_MOTION]).decode("utf-16-le").removeprefix("\ufeff")
    words = "\n".join(raw["contents"][p] for p in (CSD, *MORE_CSD))
    return {**build(raw["tables"], raw["contents"][CHARACTER], words, raw["contents"][ROLL_TIMELINE], motion),
            "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                        "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("stats"), dict) or not isinstance(snapshot.get("dodge_roll"), dict) or not isinstance(snapshot.get("effects"), dict)):
        raise ValueError("invalid or stale movement snapshot")
    return snapshot


def stats_at(snapshot, effect_id, level, part=1):
    """({stat: value}, moves) of an effect: the primary set, overlaid by the set of `part`; {} for an effect without these stats.
    moves: the skill can be used while moving."""
    parts = snapshot["effects"].get(effect_id, {}).get("parts", {})
    out, moves = {}, False
    for key in dict.fromkeys(("1", str(part))):
        p = parts.get(key)
        if p:
            out.update(p["constants"])
            out.update(p["levels"].get(str(level), {}))
            moves = moves or MOVES in p["flags"]
    return out, moves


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
    print(snap["sources"]["steam_build"], len(snap["stats"]), len(snap["effects"]), len(snap["armour_permyriad"]), content_hash(snap))


if __name__ == "__main__":
    main()
