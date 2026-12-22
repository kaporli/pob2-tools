"""What the stat index of the client executable (#374) holds for the enemy debuff stats (#378). Reads the index only.

    python scripts/check_debuffs_exe.py --index <stat_index.sqlite> --json docs/evidence/enemy-debuffs/exe-stats.json [STAT...]

Covers the vocabulary, the stats the score refuses, the rarity modifiers, the partial claims and STATs. "no reference found" means that no
client function loads the stat by a constant index. It does not prove that the client never uses it: the index can come from data at run time.
"""
import argparse
import json
import sqlite3
from pathlib import Path

from pob2opt.catalog.debuffs import CONSUMES, VOCAB
from pob2opt.combat import debuffs

RARITY = ("exposure_effect_on_self_+%_final_from_rarity", "object_inherent_armour_break_amount_+%_final_against_normal_monsters",
          "object_inherent_armour_break_amount_+%_final_against_magic_monsters")
# Stats of the family no score reads (the open items of docs/specs/enemy-debuffs.md).
OPEN = ("armour_break_physical_damage_%_dealt_as_armour_break_to_self", "armour_break_physical_damage_%_dealt_as_armour_break_vs_parried_enemies",
        "armour_break_taken_+%", "arrow_projectiles_return_if_they_have_pierced_a_fully_armour_broken_target",
        "body_armour_grants_x_physical_damage_taken_%_as_fire", "crushing_blow",
        "empowered_skills_treat_enemy_resistances_as_negated_on_elemental_damage_hit_%_chance",
        "enemies_you_fully_armour_break_count_as_on_full_life", "final_strike_apply_X_armour_break_on_hit",
        "hits_against_self_have_armour_break_physical_damage_%_dealt_as_armour_break",
        "hits_ignore_enemy_chaos_resistance_if_all_elder_items_equipped", "hits_ignore_enemy_chaos_resistance_if_all_shaper_items_equipped",
        "immune_to_exposure", "inflict_sundered_armour_on_knock_back", "melee_physical_damage_taken_%_to_deal_to_attacker",
        "physical_damage_taken_+", "physical_damage_taken_+_vs_beasts", "projectiles_pierce_enemies_with_fully_broken_armour",
        "skill_base_oil_exposure_-_to_total_elemental_resistance", "skill_effect_duration_is_sundered_armour_duration",
        "support_seraphs_heart_enemy_hits_%_chance_to_treat_all_resistances_as_90%",
        "thorns_damage_is_lucky_against_enemies_with_fully_broken_armour", "unique_shield_window_of_paradise_apply_elemental_exposure_while_raised",
        "volatility_physical_damage_taken_%_as_cold", "vulnerability_gem_level_+")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--index", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("stat", nargs="*")
    args = ap.parse_args(argv)
    db = sqlite3.connect(args.index.resolve().as_uri() + "?mode=ro", uri=True)
    out = {}
    for stat in sorted({*VOCAB, *CONSUMES, *RARITY, *OPEN, *debuffs.partial_claims(), *debuffs.claims(), *args.stat}):
        row = db.execute("select idx, status from stats where id=?", (stat,)).fetchone()
        if row is None:
            raise SystemExit(f"{stat} is not in the stat index")
        functions = [hex(f) for f, in db.execute("select distinct func from refs where stat=? order by 1", (row[0],))]
        out[stat] = {"index": row[0], "status": row[1], "functions": functions}
    none = [s for s, v in out.items() if v["status"] == "no reference found"]
    print(f"{len(out)} stats, {len(none)} without a reference, {sum(s.startswith('local_') for s in none)} of them local weapon stats")
    if args.json:
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
