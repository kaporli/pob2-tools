"""Check of the block, deflection, evasion and Parry rules of `combat.block` against the game executable (#372). Static and read only.

    python scripts/check_block_rules.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl [--json FILE]

RULES: per derived stat, the function that computes it (RVA, Steam build 27491293), the stats it must load (`mov r32, index`, index = Stats
row + 1) and the float constants it must reach. NO_READER: stats whose index is loaded nowhere, or only where the stat is registered: what
they do is not in the client's code in this form. A miss makes the exit code 1. The executable is opened for reading and nothing else.
"""
import argparse
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exe_stat_loads import stat_indices  # noqa: E402

RULES = {
    "uncapped_block_%": (0x263B4F0, 0x263BB20, ("combined_base_block_%", "block_chance_+%", "block_chance_+%_final", "block_chance_+%_while_surrounded",
                         "block_chance_+%_while_sprinting", "max_chance_to_block_attacks_if_not_blocked_recently"), (100.0, 0.5, -0.5)),
    "uncapped_projectile_block_%": (0x263BB20, 0x263C190, ("combined_base_block_%", "additional_block_chance_against_projectiles_%", "block_chance_+%",
                                    "block_chance_+%_against_projectiles"), (100.0, 0.5)),
    "combined_base_block_%": (0x263A070, 0x263B4F0, ("base_block_chance_%_from_shield", "block_chance_from_equipped_shield_is_%", "shield_block_%",
                              "block_while_dual_wielding_%", "additional_staff_block_%", "additional_block_chance_%_while_holding_focus",
                              "additional_block_%"), ()),
    "display_effective_block_%": (0x263C340, 0x263C4A0, ("always_block",), (1.0, 100.0)),
    "virtual_cannot_block": (0x263CB80, 0x263CBF0, ("cannot_block",), ()),
    "virtual_block_%_damage_taken": (0x27C8AA0, 0x27C8BA0, ("base_block_%_damage_taken", "block_%_damage_taken_while_active_blocking"), ()),
    "deflection_rating": (0x27F74D0, 0x27F7C80, ("base_deflection_rating_%_of_evasion_rating", "base_deflection_rating_%_of_armour",
                          "additional_deflection_rating", "amount_of_missing_50_energy_shield_chunks", "deflection_rating_+%",
                          "deflection_rating_+%_while_moving", "deflection_rating_+%_if_used_life_flask_in_past_8_seconds"), (100.0, 0.5)),
    "chance to deflect from accuracy and rating": (0x2B94F10, 0x2B94F80, (), (0.12, 1.5, 1.0)),
    "chance to hit from accuracy and evasion": (0x2B94E30, 0x2B94F0C, (), (0.95, 4.0, 1.0)),
    "total_extra_deflect_rolls": (0x27F7CD0, 0x27F7DD0, ("keystone_glancing_blows", "base_deflect_chance_luck"), ()),
    "damage_%_deflected": (0x27F8520, 0x27F8700, ("base_damage_%_deflected", "base_damage_%_deflected_if_you_have_not_deflected_recently"), ()),
    "maximum_chance_to_evade_%": (0x2756B70, 0x2756BE0, ("maximum_chance_to_evade_is_50%",), ()),
    "cannot_evade": (0x2756AF0, 0x2756B70, ("base_cannot_evade",), ()),
    "Parried magnitude": (0x281C690, 0x281C7E0, ("parried_magnitude_+%",), (100.0, 0.5)),
    "virtual_parry_effect_duration_+%": (0x281C1D0, 0x281C330, ("virtual_skill_effect_duration_+%", "parry_skill_effect_duration_+%"), ()),
    "virtual_parry_duration_ms": (0x281C450, 0x281C690, ("additional_parry_duration_seconds", "parry_duration_ms_+"), (100.0, 0.5)),
    "player poise threshold": (0x2643BE0, 0x2643E10, ("is_player", "post_intermediary_maximum_life_for_thresholds"), (100.0, 0.5)),
    "maximum_ward": (0x264C310, 0x264C81B, ("base_maximum_ward", "ward_+_per_armour_and_evasion_rating_on_body_armour",
                     "ward_+_per_maximum_energy_shield_on_body_armour", "combined_maximum_ward_+%_final"), (100.0, 0.5)),
    "Ward regeneration": (0x2657F80, 0x26585D4, ("base_ward_regeneration_per_minute", "maximum_ward", "combined_ward_regeneration_rate_+%_final"), (100.0,)),
    "Ward regeneration increases": (0x2658770, 0x265893A, ("ward_regeneration_rate_+%", "ward_regeneration_rate_+%_if_have_crit_recently",
                                    "ward_regeneration_rate_+%_while_sprinting"), ()),
    "Ward regeneration more": (0x2658940, 0x2658BF5, ("ward_regeneration_rate_is_doubled",), ()),
    "ward_cost": (0x27D38D0, 0x27D3C85, ("base_ward_cost_efficiency_+%", "cost_+%"), ()),
    "Ward of an item per level": (0x2B5B6D0, 0x2B5B730, ("local_hand_wraps_ward_per_2_levels", "local_ward"), ()),
    "item Armour": (0x27F6410, 0x27F6592, ("base_helmet_armour", "base_gloves_armour", "base_boots_armour",
                    "base_body_armour_physical_damage_reduction_rating", "base_shield_physical_damage_reduction_rating"), ()),
    "off hand least added physical damage": (0x26787E0, 0x2679997, ("off_hand_minimum_added_physical_damage_per_5_shield_armour",
                                             "off_hand_minimum_added_physical_damage_per_5_shield_armour_and_evasion_rating"), ()),
    "off hand most added physical damage": (0x26799A0, 0x267AB65, ("off_hand_maximum_added_physical_damage_per_5_shield_armour",
                                            "off_hand_maximum_added_physical_damage_per_5_shield_armour_and_evasion_rating"), ()),
    "main hand least added physical damage": (0x2673A60, 0x2674A41, (
        "main_hand_attacks_with_this_weapon_minimum_added_physical_damage_per_1%_block_chance",
        "quarterstaff_skills_minimum_added_physical_damage_per_1%_block_chance", "skill_is_quarterstaff_skill", "block_%"), ()),
    "main hand most added physical damage": (0x2674A50, 0x2675A31, (
        "main_hand_attacks_with_this_weapon_maximum_added_physical_damage_per_1%_block_chance",
        "quarterstaff_skills_maximum_added_physical_damage_per_1%_block_chance", "skill_is_quarterstaff_skill", "block_%"), ()),
    "damage gained as fire": (0x265FF70, 0x2660B12, ("non_skill_all_damage_%_to_gain_as_fire_+_per_1%_attack_block_chance",
                              "non_skill_all_damage_%_to_gain_as_fire_+_per_2%_attack_block_chance", "block_%"), ()),
    "dodge roll cannot avoid": (0x2802410, 0x2802449, ("keystone_bulwark", "base_dodge_roll_cannot_avoid_damage"), ()),
    "virtual_heavy_stun_threshold_+%": (0x27E1060, 0x27E11B0, ("heavy_stun_threshold_+%", "virtual_stun_threshold_+%"), ()),
}
# Registered or present in the Stats table, but loaded by no other function: {stat: loads that are not a read}. The one of the Frenzy stat is
# the number of a client text (0x25ac683 passes it to the text lookup 0x28386d0), the others are registrations.
NO_READER = {"virtual_block_recovery_+%": 1, "parry_stun_threshold_+%_during_parry": 0, "block_%_damage_taken_from_elemental": 0,
             "base_damage_%_deflected_vs_crit": 0, "additional_block_chance_%_when_in_off_hand": 0, "energy_shield_gained_on_block": 0,
             "active_block_light_stun_threshold_+%_final": 0, "recover_X_ward_on_block": 0, "shock_attackers_for_4_seconds_on_block_%_chance": 0,
             "chance_to_gain_frenzy_charge_on_block_%": 1, "parry_damage_+%": 0, "parry_physical_damage_%_to_convert_to_cold": 0}


class Image:
    """The sections of a PE file, read by relative virtual address."""

    def __init__(self, data):
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe:pe + 4] != b"PE\0\0":
            raise ValueError("not a PE file")
        count, opt = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
        self.data, self.sections = data, []
        for i in range(count):
            off = pe + 24 + opt + 40 * i
            vsize, va, rsize, raw = struct.unpack_from("<IIII", data, off + 8)
            self.sections.append((data[off:off + 8].rstrip(b"\0"), va, raw, min(vsize, rsize)))

    def read(self, rva, size):
        for _, va, raw, length in self.sections:
            if va <= rva and rva + size <= va + length:
                return self.data[raw + rva - va:raw + rva - va + size]
        return b""


def loads(code, index):
    """Offsets of `mov r32, index` in `code` (opcode 0xB8 to 0xBF before the 32 bit value)."""
    pat, out, i = struct.pack("<I", index), [], 0
    while (i := code.find(pat, i)) >= 0:
        if i and 0xB8 <= code[i - 1] <= 0xBF:
            out.append(i - 1)
        i += 1
    return out


def floats(image, start, code):
    """Every float32 a 4 byte displacement at the end of an instruction in `code` can point to."""
    out = set()
    for i in range(len(code) - 4):
        raw = image.read(start + i + 4 + struct.unpack_from("<i", code, i)[0], 4)
        if len(raw) == 4:
            out.add(raw)
    return out


def check(image, ids):
    text = next(s for s in image.sections if s[0] == b".text")
    code = image.data[text[2]:text[2] + text[3]]
    rows, failed = {}, []
    for name, (start, end, stats, constants) in RULES.items():
        body = image.read(start, end - start)
        found = {s: [hex(start + i) for i in loads(body, ids[s])] if s in ids else None for s in stats}
        seen = floats(image, start, body)
        values = {str(c): struct.pack("<f", c) in seen for c in constants}
        rows[name] = {"function": hex(start), "stats": found, "constants": values}
        failed += [f"{name}: {k}" for k, v in {**found, **values}.items() if not v]
    unread = {}
    for stat, registered in NO_READER.items():
        at = [hex(text[1] + i) for i in loads(code, ids[stat])] if stat in ids else None
        unread[stat] = {"index": ids.get(stat), "loads": at, "registration": registered}
        if at is None or len(at) != registered:
            failed.append(f"no reader: {stat}")
    return {"rules": rows, "no_reader": unread, "failed": failed}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--stats", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--addresses", action="store_true", help="keep the addresses in the JSON (for local use)")
    args = ap.parse_args(argv)
    got = check(Image(args.exe.read_bytes()), stat_indices(args.stats))
    if args.json and not args.addresses:  # the repository holds no list of stats with addresses
        for rule in got["rules"].values():
            rule["stats"] = {s: bool(at) for s, at in rule["stats"].items()}
            del rule["function"]
        for rule in got["no_reader"].values():
            rule["loads"] = len(rule["loads"] or ())
    if args.json:
        args.json.write_text(json.dumps(got, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(len(got["rules"]), "rules,", len(got["no_reader"]), "stats without a reader, failed:", got["failed"] or "none")
    return 1 if got["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
