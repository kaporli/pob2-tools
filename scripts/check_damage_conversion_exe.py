"""Check the conversion and penetration vocabulary (#376) against the client executable.

    python scripts/check_damage_conversion_exe.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl

For every stat of `catalog.damage_conversion.VOCAB`: it exists in `Stats`, and one of the client's own conversion, gain or
penetration functions loads it or its main hand twin (`mov edx, <index>` inside `RANGES`). The others are listed in `PRESENCE_ONLY`
and `TEXT_ONLY`: no such function computes with them, so their rule comes from the client's description text. The method and its
limits are those of scripts/exe_stat_loads.py. Read only.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-optimizer"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exe_stat_loads import scan, stat_indices, text_section  # noqa: E402
from pob2opt.catalog.damage_conversion import VOCAB  # noqa: E402

BUILD = "27491293"
# RVA ranges of the client's functions that compute the totals (docs/specs/damage-conversion.md).
RANGES = {
    "conversion and gain, both steps": (0x2659C00, 0x2664700),
    "totals per type pair": (0x2664700, 0x266AA00),
    "physical gained as a random element": (0x27DC490, 0x27DC5C0),
    "resistance inverted": (0x272DDB0, 0x272DF00),
    "penetration": (0x2748300, 0x2749600),
    "penetration per hand": (0x27A6F00, 0x27A9000),
    "ignored resistances": (0x27BFD00, 0x27C0200),
    "critical penetration": (0x27C7900, 0x27C7A00),
    "resistances of a hit": (0x2804150, 0x2805200),
}
# These only answer "does the attacker have a stat that depends on the target"; the server applies the stat.
PRESENCE = ((0x27AACA0, 0x27AC680), (0x27A5500, 0x27A56A0))
PRESENCE_ONLY = frozenset((
    "cold_penetration_%_vs_chilled_enemies",
    "non_skill_all_damage_%_to_gain_as_lightning_vs_frozen_enemies",
    "non_skill_base_all_damage_%_to_gain_as_fire_with_attacks_vs_burning_enemies",
    "non_skill_base_all_damage_%_to_gain_as_physical_against_pinned_enemies",
    "non_skill_base_physical_damage_%_to_gain_as_cold_vs_dazed_enemies",
    "non_skill_base_physical_damage_%_to_gain_as_cold_vs_shocked_enemies",
    "non_skill_base_physical_damage_%_to_gain_as_lightning_vs_chilled_enemies",
    "non_skill_base_physical_damage_%_to_gain_as_lightning_vs_dazed_enemies",
    "non_skill_cold_damage_%_to_gain_as_fire_per_1%_chill_effect_on_enemy",
    "non_skill_cold_damage_%_to_gain_as_fire_vs_frozen_enemies",
    "non_skill_lightning_damage_%_to_gain_as_cold_vs_chilled_enemies",
    "physical_damage_%_to_gain_as_fire_vs_heavy_stunned",
    "physical_damage_%_to_gain_as_lightning_vs_electrocuted",
    "spells_gain_%_of_damage_as_extra_chaos_per_curse_on_target",
    "spells_gain_%_of_damage_as_extra_phys_per_curse_on_target",
    "support_crazed_minions_non_skill_base_all_damage_%_to_gain_as_cold_if_revived_recently",
))
TEXT_ONLY = frozenset((
    "blade_vortex_electified_blades_gain_damage_%_as_lightning",
    "blade_vortex_spectral_blades_gain_damage_%_as_chaos",
    "critical_strikes_ignore_elemental_resistances",
    "critical_strikes_ignore_lightning_resistance",
    "critical_strikes_ignore_positive_elemental_resistances",
    "hits_ignore_elemental_resistances_vs_frozen_enemies",
    "local_cold_penetration_%_vs_frozen_enemies",
    "local_hits_with_this_weapon_penetrate_infinite_lightning_resistance_on_shocked_monsters",
    "local_hits_with_weapon_penetrate_infinite_cold_resistance_on_chilled_monsters",
    "non_skill_all_damage_%_to_gain_as_cold_vs_frozen_enemies",
    "sacrificed_minion_bow_attacks_gain_%_of_damage_as_extra_physical",
    "support_buried_blade_%_damage_to_gain_as_cold_when_consuming_frenzy_charges_for_chilled_ground",
    "treat_frozen_enemy_monster_resistances_as_inverted",
    "walking_calamity_non_skill_base_all_damage_%_to_gain_as_fire",
    "windstorm_gain_all_damage_%_as_corresponding_element_if_empowered",
))


def twins(path):
    """{stat: its main hand twin} from the `MainHandAlias_Stat` column."""
    out = {}
    with open(path, encoding="utf-8") as f:
        cols = [c["name"] for c in json.loads(f.readline())["columns"]]
        i, m = cols.index("Id"), cols.index("MainHandAlias_Stat")
        for line in f:
            row = json.loads(line)
            if row[m]:
                out[row[i]] = row[m]["id"]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--stats", type=Path, required=True)
    args = ap.parse_args(argv)
    index, twin = stat_indices(args.stats), twins(args.stats)
    va, text = text_section(args.exe.read_bytes())
    bad, found = [], dict.fromkeys(RANGES, 0)
    for stat in VOCAB:
        if stat not in index:
            bad.append(f"{stat}: not in Stats")
            continue
        loads = [int(x, 16) for s in {stat, twin.get(stat, stat)} for x in scan(va, text, index[s])[1]]
        where = {name for name, (lo, hi) in RANGES.items() if any(lo <= x < hi for x in loads)}
        for name in where:
            found[name] += 1
        kind = "computed" if where else "presence" if any(lo <= x < hi for x in loads for lo, hi in PRESENCE) else "text"
        listed = "presence" if stat in PRESENCE_ONLY else "text" if stat in TEXT_ONLY else "computed"
        if kind != listed:
            bad.append(f"{stat}: listed as {listed}, the scan says {kind} {sorted(map(hex, loads))[:6]}")
    for name, n in found.items():
        print(f"{n:4d} stats loaded by: {name}")
    print(f"{len(VOCAB)} stats, {len(PRESENCE_ONLY)} only tested for presence, {len(TEXT_ONLY)} loaded by none of these, {len(bad)} differ from the lists")
    for line in bad:
        print("  " + line)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
