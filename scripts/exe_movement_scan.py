"""Static check of the movement rules against the game executable (#370): each function listed in docs/specs/movement.md loads the
stats the rule names.

    python scripts/exe_movement_scan.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl [--json out.json] [--full DIR]

A stat is loaded as a 32-bit immediate, its `Stats` data row + 1 (docs/specs/client-executable.md). For each function (start RVA and
length, with the parts its exception table lists after it, Steam build 27491293) the scan looks for the index of each stat inside it as the immediate of a register move (opcodes
0xB8 to 0xBF) and reports the RVA of the first one. Read only: the file is opened for reading, nothing is run or written but the
optional JSON: --json the functions with the number of stats found, --full the RVA of each load. Both go to a folder outside the
repository. The virtual functions of the travel actions are read from their vtables. Exit code 1 when a stat or a slot is not
found, as after a client update.
"""
import argparse
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exe_stat_loads import stat_indices, text_section  # noqa: E402

from pob2opt.catalog import movement  # noqa: E402

# rule: (function RVA, length in bytes, stats it loads)
RULES = {
    "walking speed": (0x1C90130, 0x1BE, ("movement_velocity_+permyriad", "virtual_action_speed_+%", "movement_velocity_cap")),
    "speed change in permyriad": (0x263D700, 0x340, ("no_movement_speed", "movement_speed_cannot_be_reduced_below_base",
                                                     "movement_speed_has_single_modifier", "movement_speed_single_modifier_+%",
                                                     "intermediary_total_movement_velocity_+%_including_final")),
    "total change": (0x2641CD0, 0x284, ("combined_movement_speed_+%", "combined_movement_velocity_+%_final")),
    "sum of increases": (0x263DC90, 0x32B9, (
        *(s for s, (role, _, _) in movement.VOCAB.items() if role in movement.SPEED_ROLES or role == "evasion_step"),
        "virtual_effective_sprint_movement_speed_+%")),
    "final multipliers": (0x2640F50, 0xD7F, ("from_armour_movement_speed_+permyriad_final", "virtual_ignore_armour_movement_penalties",
                                             "vivisection_movement_speed_+%_final")),
    "armour penalties ignored": (0x263DBA0, 0xF0, ("ignore_armour_movement_penalties",)),
    "single modifier": (0x263D4E0, 0x219, ("movement_speed_is_only_base_+1%_per_x_evasion_rating",
                                           "abyss_socketable_movement_speed_is_only_base_+%_per_15_spirit_up_to_+40%")),
    "slows on the action speed": (0x2793040, 0x405, ("action_speed_cannot_be_reduced_below_base", "combined_action_speed_+%_final_from_slows")),
    "Slowing Potency": (0x27929C0, 0x54A, ("base_slow_potency_+%", "slow_potency_+%_while_totem_active", "virtual_slows_have_no_potency_on_you")),
    "no Slowing Potency": (0x2792930, 0x90, ("slows_have_no_potency_on_you", "slows_have_no_potency_on_you_while_sprinting")),
    "sprint bonus, halved": (0x263D370, 0xC3, ("keystone_unwavering_stance",)),
    "play rate of an action": (0x222EDD0, 0x10E, ("virtual_action_speed_+%",)),
    "reach of a leap": (0x1D5EEE0, 0x91, ("base_leap_slam_maximum_distance_+%",)),
    "step of a leap": (0x1D853E0, 0x113, ("melee_conditional_step_distance",)),
    "reach from the weapon": (0x1D812F0, 0x163, ("main_hand_maximum_attack_distance", "attack_maximum_action_distance_+")),
    "time added by the distance": (0x1D85FA0, 0xF1, ("skill_added_attack_time_by_distance_ms",)),
    "sprint": (0x263D280, 0xEE, ("sprint_movement_speed_+%",)),
    "dodge roll distance": (0x2822E80, 0x14E, ("dodge_roll_base_travel_distance", "dodge_roll_travel_distance_+_if_dodge_rolled_recently",
                                               "dodge_roll_travel_distance_+_if_not_dodge_rolled_recently")),
    "dodge roll speed": (0x2643060, 0xB9, ("dodge_roll_speed_+%",)),
    "speed while using a skill": (0x1C21C50, 0xCB, ("movement_speed_+%_final_while_performing_action",
                                                    "virtual_movement_speed_penalty_%_while_performing_action")),
    "penalty change": (0x2641F70, 0x525, ("movement_speed_penalty_+%_while_performing_action", "movement_speed_penalty_+%_while_performing_fire_skills",
                                          "movement_speed_penalty_+%_while_performing_cold_skills")),
    "final penalty": (0x26424A0, 0x56B, ("deadeye_movement_speed_penalty_+%_final_while_performing_action",
                                         "support_mobility_movement_speed_penalty_+%_final_while_performing_action",
                                         "support_deliberation_movement_speed_penalty_+%_final_while_performing_action")),
    "speed ramp": (0x1C21D20, 0x55, ("movement_speed_acceleration_+%_per_second_while_performing_action",)),
    "speed lock": (0x2213390, 0x2896, ("movement_speed_while_performing_action_locked_duration_%",)),
    "blink distance": (0x1CC4BF0, 0x74B, ("blink_travel_distance",)),
    "charge speed (Shield Charge, Stampede)": (0x200E760, 0xFE, ("movement_velocity_+permyriad", "virtual_action_speed_+%", "movement_velocity_cap")),
    "charge base speed": (0x200C8B0, 0x3DF, ("shield_charge_base_movement_speed",)),
    "charge speed (Rampage)": (0x1F26895, 0xED, ("movement_velocity_+permyriad", "virtual_action_speed_+%", "bear_rampage_base_movement_speed",
                                                 "movement_velocity_cap")),
    # the dodge roll's time is its animation's, and the start of a charge lasts one use
    "action time from the animation": (0x1D7B0A0, 0x24B, ("virtual_action_attack_or_cast_time_uses_animation_length",)),
    "use time": (0x1D858A0, 0xC3, ("skill_minimum_use_time_ms",)),
    "base use time": (0x1D85970, 0x62C, ("main_hand_total_base_attack_duration_ms", "off_hand_total_base_attack_duration_ms",
                                         "virtual_base_spell_cast_time_ms")),
    "base attack time (main hand)": (0x27110C0, 0x2CF, (
        "active_skill_base_attack_time_override", "bear_skills_additional_base_attack_time_when_performing_from_default_stance",
        "main_hand_base_weapon_attack_duration_ms", "additional_weapon_base_attack_time_ms")),
    "base attack time (off hand)": (0x2711390, 0x2E4, ("active_skill_base_attack_time_override", "off_hand_base_weapon_attack_duration_ms")),
    "attack time of a skill level fills the override": (0x229EFD0, 0x3F1, ("active_skill_base_attack_time_override",)),
    "attack speed (main hand)": (0x2710510, 0x1BA, ("attack_speed_cannot_be_modified",)),
    "attack speed (off hand)": (0x2710D70, 0x128, ("attack_speed_cannot_be_modified",)),
    "channel start override": (0x1D79A30, 0x178, ("channel_skill_start_animation_duration_override_ms", "channel_start_duration_as_%_of_use_time")),
    "channel start multiplier": (0x1C20330, 0x46, ("channel_skill_start_animation_duration_multiplier_permyriad",)),
    "minimum channel time": (0x1C149F0, 0x8D, ("minimum_channel_time_ms", "shapeshift_minimum_channel_time_ms_+")),
}

# action: (vtable RVA, {virtual slot: function RVA}). Slot 0x7C0: the time factor. 0x178, 0x180: multiplier and duration of the start.
# 0x188, 0x190: of the end. 0x868, 0x870: whether the loop and the end play at natural speed (0x155F00 returns 1, 0x12FBE0 returns 0).
_CHARGE = {0x178: 0x1C20330, 0x180: 0x1D79A30, 0x188: 0x1C203C0, 0x190: 0x1D79BB0, 0x7C0: 0x1D860A0}
SLOTS = {
    "dodge roll": (0x39CCF20, {0x1B8: 0x1DF5DB0, 0x7C0: 0x1DF68F0}),
    "Shield Charge": (0x3A46380, {**_CHARGE, 0x1B8: 0x200C8B0, 0x240: 0x200CDA0, 0x868: 0x155F00, 0x870: 0x155F00}),
    "Stampede": (0x39E61F0, {**_CHARGE, 0x1B8: 0x1E80C20, 0x250: 0x1E81E30, 0x868: 0x12FBE0, 0x870: 0x12FBE0}),
    "Rampage": (0x3A01458, {**_CHARGE, 0x1B8: 0x1F25140, 0x240: 0x1F25860, 0x868: 0x155F00, 0x870: 0x155F00}),
}


def pointer(data, rva):
    """The 64-bit pointer at an RVA, as an RVA."""
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    count, size = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
    for i in range(count):
        _, va, raw_size, raw = struct.unpack_from("<IIII", data, pe + 24 + size + 40 * i + 8)
        if va <= rva < va + raw_size:
            return struct.unpack_from("<Q", data, raw + rva - va)[0] - struct.unpack_from("<Q", data, pe + 24 + 24)[0]
    raise ValueError(f"RVA {rva:#x} is in no section")


def find(text_va, text, start, length, index):
    """RVA of the first register move of `index` in the function, or None."""
    lo, hi, pat = start - text_va, start - text_va + length, struct.pack("<I", index)
    i = text.find(pat, lo, hi)
    while i >= 0:
        if 0xB8 <= text[i - 1] <= 0xBF:
            return text_va + i - 1
        i = text.find(pat, i + 1, hi)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--stats", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--full", type=Path)
    args = ap.parse_args(argv)
    data = args.exe.read_bytes()
    va, text = text_section(data)
    index, out, short, missing = stat_indices(args.stats), {}, {}, []
    for rule, (start, length, stats) in RULES.items():
        found = {s: find(va, text, start, length, index[s]) for s in stats}
        missing += [f"{rule}: {s}" for s, at in found.items() if at is None]
        out[rule] = {"function": hex(start), "loads": {s: at and hex(at) for s, at in found.items()}}
        short[rule] = {"function": hex(start), "stats": len(found), "found": sum(at is not None for at in found.values())}
        print(rule, hex(start), f"{sum(at is not None for at in found.values())} of {len(found)} stats")
    for action, (table, slots) in SLOTS.items():
        bad = [k for k, f in slots.items() if pointer(data, table + k) != f]
        missing += [f"{action}: virtual slot {k:#x}" for k in bad]
        out["slots of " + action] = {"vtable": hex(table), "slots": {hex(k): hex(f) for k, f in slots.items() if k not in bad}}
        short["slots of " + action] = {"vtable": hex(table), "slots": len(slots), "found": len(slots) - len(bad)}
        print("slots of", action, hex(table), f"{len(slots) - len(bad)} of {len(slots)}")
    for m in missing:
        print("NOT FOUND", m)
    for path, body in ((args.json, short), (args.full and args.full / "movement-scan.json", out)):
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
