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
          "cost": "c97ed38f28df1168a92309d16ccf2c1ef082bf7dd1bbaca43020fb67d70ffbf2",
          "timing": "9b47d24521da8714b3d6fb3107898e9e51340df0a37a7c7c800b5006e928968e",
          "profile": "44b7d9bec44a4126a43be8ca458904ec7aa1c5b6addb95452ffce9c85916bb0d",
          "damage": "fa652e04435b2e0bb7bddfbce33711f0f4c02a3dfe04b449bcea739182d22161",
          "conversions": "e03249d4c8c4a4c9b2cf35ff152e83d6a6a6cdfaa5dc68b902c4c359966bddf8",
          "ailments": "91f155cc4b0f366c4f5d19f6ba0bc4d82502c7e9ab593ed8514a579dcef34edc",
          "skill_dot": "77afac2b047e941eaa2f714f694bcd639ca87d4cf4efbd0884b9cd9be7838094",
          "dreamers_wrath": "2317fb7d6dee5a16b0c29c5500d710b26449492be25a7058415cde059b8c7212",
          "granted": "e6696a551809ae83a245d23aba9367c90673e15bc02a951dee9003ed9986640a"}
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
