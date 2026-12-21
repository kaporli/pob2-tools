"""Dev run of the opt-in stun score (#345) on the real client snapshots: a Witch with allocated nodes that carry stun stats.

    python scripts/check_stun_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot stun-snapshot.json --json FILE

Three scenarios against the natural level 82 monster: nothing declared, the nodes' stun stats, and the same with a declared Daze and a
unique enemy. Coverage is the score's own (units of the build read), before and after the stun stats are counted read.
The snapshot is written by `python -m pob2opt.catalog.stun --out`. Takes about three minutes.
"""
import argparse
import json
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import stun as catalog  # noqa: E402
from pob2opt.combat import enemy_presets  # noqa: E402
from pob2opt.combat import stun as model  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

PICK = ("hit_damage_stun_multiplier_+%", "stun_threshold_+%", "base_avoid_stun_%", "base_stun_recovery_+%")


def state_nodes(sc):
    """One passive node (the lowest graph id, at most two stats) for each stat whose rows need an enemy state."""
    found = {}
    for g in sorted(sc.passives, key=lambda k: int(k) if str(k).isdigit() else 0):
        n = sc.passives[g]
        if isinstance(n, dict) and "stats" in n and len(n["stats"]) <= 2:
            for st, _ in n["stats"]:
                if st in model.STATE_STATS and st not in found:
                    found[st] = int(g)
    return tuple(sorted(set(found.values())))


def nodes(sc, count=6):
    """The first `count` passive nodes (by graph id) that carry one of the stats above and no other stat the vocabulary lacks."""
    found = []
    for g in sorted(sc.passives, key=lambda k: int(k) if str(k).isdigit() else 0):
        n = sc.passives[g]
        if isinstance(n, dict) and "stats" in n and any(s in PICK for s, _ in n["stats"]) and len(n["stats"]) <= 2:
            found.append(int(g))
        if len(found) == count:
            break
    return tuple(found)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--snapshot", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH,
              "stun": catalog.content_hash(snap)}
    del hashes["item_quality"]
    sc = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    picked = nodes(sc)
    plain_build = cs.Build("Witch", 90, "FireballPlayer", 20, nodes=(), rewards=None)
    build = cs.Build("Witch", 90, "FireballPlayer", 20, nodes=picked, rewards=None)
    plain = sc.score(build, enemy)
    cases = {"none_allocated": (plain_build, model.Scenario(enemy_level=82)),
             "nodes": (build, model.Scenario(enemy_level=82)),
             "state_bonus_nodes": (cs.Build("Witch", 90, "FireballPlayer", 20, nodes=state_nodes(sc), rewards=None),
                                   model.Scenario(enemy_level=1, pins=True, stats=(("declared", "base_chance_to_daze_%", 50),))),
             "nodes_daze_unique": (build, model.Scenario(enemy_level=82, rarity="unique",
                                                         stats=(("declared", "base_chance_to_daze_%", 25),)))}
    rows = {"hit_only": {"dps": str(plain.dps), "coverage": str(plain.coverage), "digest": plain.digest,
                         "survival_time_to_death": str(plain.survival["time_to_death"])}}
    for name, (b, scenario) in cases.items():
        out = sc.score_stun(b, enemy, scenario)
        d = out.as_dict()
        base = sc.score(b, enemy)
        rows[name] = {"status": out.status, "reasons": out.reasons, "hit_dps": d["hit_dps"], "dps": d["dps"],
                      "enemy_downtime": d["enemy_downtime"], "player_stunned": d["player_stunned"],
                      "coverage_before": str(base.coverage), "coverage": d["coverage"], "moved": d["moved"], "consumed": d["consumed"],
                      "skipped": d["skipped"], "states": d["states"], "dealt": d["dealt"], "taken": d["taken"], "survival": d["survival"],
                      "community_time_to_death": str(base.survival["time_to_death"]), "digest": d["digest"], "rule": d["rule"]}
        print(name, out.status, "downtime", float(out.enemy_downtime or 0), "player stunned", float(out.player_stunned or 0),
              "coverage", float(base.coverage), "->", float(out.coverage))
    if args.json:
        args.json.write_text(json.dumps({"build": {"class": "Witch", "level": 90, "skill": "FireballPlayer", "skill_level": 20,
                                                    "nodes": list(picked), "state_nodes": list(state_nodes(sc)), "enemy_level": 82},
                                          "pins": dict(sc.pins), "rows": rows}, indent=1, sort_keys=True) + "\n",
                             encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
