"""Static check of the functions the action rules cite (#345, #353, #361; docs/specs/action-rules.md): where each stat is loaded.

    python scripts/exe_action_rules.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl [--json out.json]

A function's extent comes from the exception directory (`.pdata`, adjacent parts joined). A stat counts as loaded when its index
(`Stats` data row + 1, docs/specs/client-executable.md) stands as a 32-bit immediate behind a `mov r32, imm32` in the function ("direct") or
in a function it calls directly ("call 1"), or one call further ("call 2"). "elsewhere" lists the functions that load it when none of those do: the
client then reads it through a derived stat. Read only: nothing is run or patched; the JSON holds stat ids, indices and RVAs.
"""
import argparse
import bisect
import json
import struct
from pathlib import Path

from exe_stat_loads import scan, stat_indices, text_section

BUILD = "27491293"
# function: (what it computes, the stats of the rule)
RULES = {
    0x27F9B80: ("immobilisation increases (Heavy Stun and Pin buildup)", ["hit_damage_immobilisation_multiplier_+%"]),
    0x27E23F0: ("Heavy Stun buildup finals", ["active_skill_hit_damage_stun_multiplier_+%_final"]),
    0x27E2D10: ("whether a hit builds Heavy Stun", ["cannot_stun", "cannot_heavy_stun", "support_pin_buildup_pin_instead_of_stun"]),
    0x27E90A0: ("Pin buildup of one damage type", ["support_pin_buildup_pin_instead_of_stun"]),
    0x27F9D00: ("immobilisation final (Heavy Stun and Pin buildup)", ["ascendancy_tactician_suppressing_fire_hit_damage_immobilisation_multiplier_+%_final"]),
    0x27E8F10: ("Pin buildup increases", ["hit_damage_pin_multiplier_+%"]),
    0x27E8D40: ("Pin buildup finals", ["active_skill_pins_as_though_dealt_damage_+%_final", "support_pin_pin_buildup_+%_final"]),
    0x27EBB60: ("Pin duration", ["pin_duration_+%", "support_pin_pin_duration_+%_final", "support_pinned_pin_duration_+%_final"]),
    0x27804A0: ("whether any damage pins", ["cannot_pin", "base_all_damage_can_pin"]),
    0x2780520: ("whether physical damage pins", ["base_physical_damage_can_pin", "support_pin_physical_damage_can_pin"]),
    0x27DFB10: ("flat stun threshold", ["stun_threshold_+_per_strength", "stun_threshold_+_per_dexterity"]),
    0x27E0150: ("increased stun threshold", ["stun_threshold_+%", "stun_threshold_+%_if_stunned_recently", "stun_threshold_+%_when_not_stunned_recently",
                                             "stun_threshold_+%_per_number_of_times_stunned_recently",
                                             "stun_threshold_+%_for_each_time_hit_recently_up_to_100%", "stun_threshold_+%_per_rage",
                                             "stun_threshold_+%_when_on_full_life", "stun_threshold_+%_while_channelling"]),
    0x2709280: ("Blind effect", ["blind_effect_+%"]),
    0x276CCF0: ("Blind chance of a hand", ["global_chance_to_blind_on_hit_%", "attacks_chance_to_blind_on_hit_%"]),
    0x27CB8C0: ("Intimidate effect", ["base_intimidate_effect_+%"]),
    0x2718BC0: ("Culling Strike threshold", ["base_culling_strike_threshold_+%"]),
    0x2718F40: ("Culling Strike threshold, rare", ["culling_strike_threshold_+%_vs_rare_or_unique_monsters"]),
    0x27951F0: ("cooldown before recovery: the unique modifier", ["unique_cooldown_modifier_ms"]),
    0x2795040: ("cooldown modifiers", ["base_cooldown_modifier_ms", "warcry_cooldown_modifier_ms", "projectile_spell_cooldown_modifier_ms"]),
    0x2793F50: ("cooldown recovery", ["base_cooldown_speed_+%", "base_spell_cooldown_speed_+%", "warcry_cooldown_speed_+%", "travel_skill_cooldown_speed_+%",
                                      "movement_skills_cooldown_speed_+%", "guard_skill_cooldown_recovery_+%"]),
    0x27D9E80: ("stored uses", ["base_added_cooldown_count", "added_cooldown_count_if_not_instant", "grenade_skill_cooldown_count_+",
                                "trap_skill_added_cooldown_count"]),
    0x272E9A0: ("skill effect duration", ["base_skill_effect_duration", "fixed_skill_effect_duration"]),
    0x27313E0: ("duration increases", ["skill_effect_duration_+%", "warcry_duration_+%", "mark_skill_duration_+%", "curse_skill_effect_duration_+%"]),
    0x27F8FC0: ("channel times", ["base_minimum_channel_time_ms"]),
    0x1CFCB40: ("pierce", ["virtual_always_pierce", "returning_projectiles_always_pierce"]),
    0x1D05240: ("return", ["projectiles_cannot_return", "projectiles_return", "attack_projectiles_return", "projectile_return_%_chance"]),
    0x1D01640: ("terrain chain", ["projectile_chance_to_chain_1_extra_time_from_terrain_%"]),
}


def extents(data):
    """Sorted (start, end) RVAs of the functions, adjacent `.pdata` parts kept apart."""
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    count, opt = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
    for i in range(count):
        off = pe + 24 + opt + 40 * i
        if data[off:off + 8].rstrip(b"\0") == b".pdata":
            vsize, _, rsize, raw = struct.unpack_from("<IIII", data, off + 8)
            size = min(vsize, rsize) // 12 * 12
            return sorted((a, b) for a, b, _ in struct.iter_unpack("<III", data[raw:raw + size]) if a)
    raise ValueError("no .pdata section")


class Image:
    def __init__(self, data):
        self.va, self.text = text_section(data)
        self.parts = extents(data)
        self.starts = [p[0] for p in self.parts]

    def function(self, rva):
        """(start, end) around an RVA; a leaf function without an entry runs to the next padding byte pair."""
        i = bisect.bisect_right(self.starts, rva) - 1
        if i >= 0 and rva < self.parts[i][1]:
            j = i
            while i and self.parts[i - 1][1] == self.parts[i][0]:
                i -= 1
            while j + 1 < len(self.parts) and self.parts[j][1] == self.parts[j + 1][0]:
                j += 1
            return self.parts[i][0], self.parts[j][1]
        end = self.text.find(b"\xcc\xcc", rva - self.va)
        return rva, self.va + min(end if end >= 0 else rva - self.va + 0x200, rva - self.va + 0x400)

    def calls(self, extent):
        a, b = extent[0] - self.va, extent[1] - self.va
        out = set()
        for i in range(a, b - 4):
            if self.text[i] in (0xE8, 0xE9):
                t = self.va + i + 5 + struct.unpack_from("<i", self.text, i + 1)[0]
                if self.va <= t < self.va + len(self.text):
                    out.add(t)
        return out

    def immediates(self, extent):
        """Values of the `mov r32, imm32` instructions (0xB8 to 0xBF before the value) and of dword stores."""
        a, b = extent[0] - self.va, extent[1] - self.va
        return {struct.unpack_from("<I", self.text, i + 1)[0] for i in range(a, b - 4) if 0xB8 <= self.text[i] <= 0xBF}


def check(image, indices, rules=RULES):
    rows = []
    for rva, (what, stats) in sorted(rules.items()):
        own = image.function(rva)
        levels, seen, front = [image.immediates(own)], {own[0]}, [own]
        for _ in range(2):
            nxt = [image.function(t) for e in front for t in image.calls(e) if t not in seen]
            seen |= {e[0] for e in nxt}
            front = [e for e in nxt if e[1] - e[0] < 0x2000]
            levels.append(set().union(*(image.immediates(e) for e in front)) if front else set())
        for stat in stats:
            if stat not in indices:
                raise SystemExit(f"{stat}: not in Stats")
            n = indices[stat]
            where = next((w for w, lv in zip(("direct", "call 1", "call 2"), levels) if n in lv), "elsewhere")
            row = {"function": hex(rva), "rule": what, "stat": stat, "index": n, "loaded": where}
            if where == "elsewhere":
                row["loads"] = scan(image.va, image.text, n)[1][:6]
            rows.append(row)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--stats", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    rows = check(Image(args.exe.read_bytes()), stat_indices(args.stats))
    for r in rows:
        print(r["function"], r["loaded"], r["stat"], *r.get("loads", ()))
    if args.json:
        args.json.write_text(json.dumps({"build": BUILD, "rows": rows}, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
