"""Dev run of the opt-in Dreamer's Wrath score (#338) on the real client snapshots.

    python scripts/check_dreamers_wrath_score.py --install <PoE2 Steam dir> --tools <client tools> --json FILE [--snapshot FILE]

A Monk of the Acolyte of Chayula (level 80) with a one hand mace, the Herald of the Dreamer node (34817) and the Chaos Damage node on its path
(32771), scored as a rotation of Mace Strike and Dreamer's Wrath. Rows vary the rotation (attacks per use), the gem level of the Herald (Chaos
Mastery), the damage modifiers, increased Decay inflicted and an extra Decay source. The scorer is built on the /2 links2 snapshots, the ailments
and skill_dot snapshots, the Dreamer's Wrath snapshot and the granted skills snapshot, each pinned (`HASHES`). Takes several minutes.
"""
import argparse
import json
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import dreamers_wrath as dw_catalog  # noqa: E402
from pob2opt.combat import dreamers_wrath as dwm, enemy_presets  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

# Steam build 27491293. The /2 links2 snapshots and typed damage /4 (support catalog v4) replace the /1 and /3 pins of the reference run.
HASHES = {**ref.HASHES, **{k: v for k, v in ref.V4_HASHES.items() if k in ("passives",)},
          "cost": "28faed3a57600abc9ab74d57ddb9000e8e234f697fa33341f2e20ffbf3c7558a",
          "timing": "ebe5cd65f6e41d80406dff8c9e9f46708791d9f3a77c015e17898b3254989d9e",
          "profile": "6c7592a3d41007f79c61367d9e099c6c3a3d1fcf2e494c964255a871a6cc0019",
          "damage": "243f4f6a82ad8d9d37ddb62ce3274ee67820b86af733a013d939a28724b983bc",
          "conversions": "3a013eac90f5fa72b19449cf05f309cc60f1105862c6fa9a700893f4090b7772",
          "ailments": "9a4fd5bfb9f5ac8edb6ef9c5bbd9fbfeb2d547462efbfa90da546299e0347121",
          "skill_dot": "90fc283f4eb7061ac8e09bd2758c2d5d9534b8c1e6eeacb9feb1ee6bd910f935",
          "dreamers_wrath": "5886199a0e1936194576703cddbfa65666ca954ee540669399f1431a7fe602f4",
          "granted": "66878be35cd8509660df0cc5a47d90587dc823a277faba855ef556c3a8c650b3"}
NODES = (32771, 34817)
CHAOS_MASTERY = (("SupportChaosMasteryPlayer", 1),)
ENEMY_LEVEL = 82


def scorer_and_enemy(install, tools, hashes=None):
    scorer = cs.from_client(install, tools, hashes or HASHES, supports="v4", passives="v4", round3=True, links2=True)
    enemy = cs.profile(enemy_presets.natural(scorer.monsters, scorer.rules, ENEMY_LEVEL),
                       {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    return scorer, enemy


def rows_for(scorer):
    bases = {}
    for key, w in scorer.replay._weapons.items():
        bases.setdefault(w["class_id"], key[0])
    items = ({"slot": "Weapon 1", "base_id": bases["One Hand Mace"], "mods": []},)

    def build(extra=()):
        return cs.Build("Monk", 80, "Melee1HMacePlayer", 20, items=items, rewards=None, nodes=NODES + tuple(extra))

    decay_more = (("declared", "decay_inflicted_+%", 50),)
    return [
        ("one_attack_in_the_immunity", build(), dwm.Scenario(attacks_per_use=1, enemy_level=ENEMY_LEVEL)),
        ("two_attacks", build(), dwm.Scenario(attacks_per_use=2, enemy_level=ENEMY_LEVEL)),
        ("three_attacks", build(), dwm.Scenario(attacks_per_use=3, enemy_level=ENEMY_LEVEL)),
        ("five_attacks", build(), dwm.Scenario(attacks_per_use=5, enemy_level=ENEMY_LEVEL)),
        ("ten_attacks", build(), dwm.Scenario(attacks_per_use=10, enemy_level=ENEMY_LEVEL)),
        ("chaos_mastery_level_19", build(), dwm.Scenario(attacks_per_use=5, enemy_level=ENEMY_LEVEL, supports=CHAOS_MASTERY)),
        ("chaos_damage_node", build((858,)), dwm.Scenario(attacks_per_use=5, enemy_level=ENEMY_LEVEL)),
        ("area_damage_node", build((36737,)), dwm.Scenario(attacks_per_use=5, enemy_level=ENEMY_LEVEL)),
        ("decay_nodes", build((21377, 45922)), dwm.Scenario(attacks_per_use=5, enemy_level=ENEMY_LEVEL)),
        ("increased_decay_inflicted", build(), dwm.Scenario(attacks_per_use=5, enemy_level=ENEMY_LEVEL, stats=decay_more)),
        ("contagion_inflicts_decay", build(), dwm.Scenario(attacks_per_use=5, enemy_level=ENEMY_LEVEL, dot_skills=(("ContagionPlayer", 20),))),
        ("node_not_allocated", cs.Build("Monk", 80, "Melee1HMacePlayer", 20, items=items, rewards=None),
         dwm.Scenario(attacks_per_use=5, enemy_level=ENEMY_LEVEL)),
    ]


def run(scorer, enemy):
    out = []
    for name, build, scenario in rows_for(scorer):
        s = scorer.score_dreamers_wrath(build, enemy, scenario)
        d = s.as_dict()
        row = {"name": name, "attacks_per_use": scenario.attacks_per_use, "status": s.status, "reasons": list(s.reasons)}
        if s.status == "scored":
            row.update({k: d[k] for k in ("rule", "herald", "decay", "explosion", "use", "consumed", "damage_per_use", "explosion_dps",
                                          "main_dps", "total_dps", "coverage", "coverage_before", "moved", "digest")})
        out.append(row)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--snapshot", type=Path, help="write the catalog.dreamers_wrath/1 snapshot here")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    if args.snapshot:
        snap = dw_catalog.capture(install, tools)
        assert content_hash(snap) == HASHES["dreamers_wrath"], content_hash(snap)
        args.snapshot.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    scorer, enemy = scorer_and_enemy(install, tools)
    rows = run(scorer, enemy)
    for r in rows:
        print(r["name"], r["status"], r.get("consumed"), r.get("damage_per_use"), r.get("explosion_dps"), r.get("total_dps"), r["reasons"])
    if args.json:
        args.json.write_text(json.dumps({"hashes": {k: HASHES[k] for k in sorted(HASHES)}, "enemy_level": ENEMY_LEVEL, "rows": rows},
                                        indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
