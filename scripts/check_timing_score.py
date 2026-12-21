"""Dev run of the opt-in timing score (#353) on the real client snapshots.

    python scripts/check_timing_score.py --install <PoE2 Steam dir> --tools <client tools> --durations-hash <sha256> --json FILE

Scores a Witch (level 90, level 20 skills, no items) with real passive nodes that carry cooldown recovery, added cooldown uses, skill
effect duration and cost stats against a level 82 enemy: the plain hit score and the timing score. Writes, per case, the rate, the
damage per second, the cooldown, the duration, the cost, the stats read and skipped and the coverage before and after.
"""
import argparse
import json
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.combat import enemy_presets  # noqa: E402
from pob2opt.combat import skill_timing_mods as tm  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

# name: (skill, passive graph ids, declared stats)
CASES = {
    "frost_bomb_plain": ("FrostBombPlayer", (), ()),
    "frost_bomb_careful_planning": ("FrostBombPlayer", (363,), ()),  # 15% increased Cooldown Recovery Rate
    "frost_bomb_duration_and_cost": ("FrostBombPlayer", (71, 2732, 3567), ()),  # duration -4%, Mana cost efficiency 8%, Mana cost +10%
    "bunkerbuster_expert_planning": ("BunkerbusterPlayer", (58418,), ()),  # +1 cooldown use and 30% cooldown recovery
    "arc_cost_nodes": ("ArcPlayer", (2732, 3567, 9554), ()),
    "arc_blood_magic_text": ("ArcPlayer", (), (("declared", "spells_cost_life_instead_of_mana_%", 100),
                                              ("declared", "base_life_cost_efficiency_+%", 20))),
}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--durations-hash", required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH,
              "durations": args.durations_hash}
    del hashes["item_quality"]
    sc = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    rows = {}
    for name, (skill, nodes, declared) in CASES.items():
        build = cs.Build("Witch", 90, skill, 20, nodes=nodes, rewards=None)
        plain = sc.score(build, enemy)
        out = sc.score_timing(build, enemy, tm.Scenario(declared))
        d = out.as_dict()
        rows[name] = {"status": out.status, "reasons": d["reasons"], "plain_dps": str(plain.dps), "dps": d["dps"], "rate": d["rate"],
                      "plain_rate": str(plain.rate), "timing": d["timing"], "consumed": d["consumed"], "skipped": d["skipped"],
                      "moved": d["moved"], "reported": d["reported"], "coverage_before": str(plain.coverage), "coverage": d["coverage"], "digest": d["digest"],
                      "rule": d["rule"]}
        print(name, out.status, float(plain.dps or 0), "->", float(out.dps or 0), "coverage", float(plain.coverage), "->", float(out.coverage),
              [c[1] for c in out.consumed])
    if args.json:
        args.json.write_text(json.dumps({"build": {"class": "Witch", "level": 90, "skill_level": 20, "enemy_level": 82},
                                         "pins": dict(sc.pins), "rows": rows}, indent=1, sort_keys=True) + "\n",
                             encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
