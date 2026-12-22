"""Dev run of the opt-in minion score (#330) on the real client snapshots: a Witch whose nodes carry minion, companion and presence stats.

    python scripts/check_minion_score.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/MINION-SCORE/real-score.json

Zombies, skeletal snipers with their command, a wolf pack and a summon without a variety, with and without the nodes, against the natural
level 82 monster. The default score of the same builds is written beside them."""
import argparse
import json
import sys
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer")]
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import ailments, elemental_ailments, stun  # noqa: E402
from pob2opt.combat import enemy_presets, minion_mods as mm  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs, minion_score as ms  # noqa: E402

EVIDENCE = ROOT / "docs" / "evidence"
PICK = ("minion_damage_+%", "minion_maximum_life_+%", "minion_resummon_speed_+%", "companion_damage_+%", "minion_elemental_resistance_%",
        "minion_command_skill_cooldown_speed_+%", "allies_in_presence_damage_+%", "damage_+%_while_in_presence_of_companion")
V = "Metadata/Monsters/"
SNIPER = V + "Skeletons/PlayerSummoned/SkeletonArcherPlayerSummoned"


def nodes(sc):
    """For each picked stat the first passive node (by graph id) with at most two stats that carries it."""
    found = {}
    for g in sorted(sc.passives, key=lambda k: int(k) if str(k).isdigit() else 0):
        n = sc.passives[g]
        if isinstance(n, dict) and "stats" in n and len(n["stats"]) <= 2:
            for st, _ in n["stats"]:
                if st in PICK:
                    found.setdefault(st, int(g))
    return tuple(sorted(set(found.values())))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    where = args.install.resolve(), args.tools.resolve()
    saved = lambda name: content_hash(json.loads((EVIDENCE / name / "snapshot.json").read_text(encoding="utf-8")))  # noqa: E731
    hashes = {**ref.HASHES, **ref.V4_HASHES, "minions": saved("MINIONS"), "minion_model": saved("MINION-SCORE"),
              **{k: content_hash(m.capture(*where)) for k, m in (("ailments", ailments), ("elemental", elemental_ailments), ("stun", stun))}}
    hashes.pop("item_quality", None)
    sc = cs.from_client(*where, hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    held = {"enemy_level": 82, "conditions": frozenset({mm.PRESENCE, mm.COMPANION_NEAR})}
    cases = {"zombies": ms.Scenario("RaiseZombiePlayer", 19, V + "Zombies/PlayerSummoned/PlayerSummonedZombie_", **held),
             "snipers": ms.Scenario("SummonSkeletalSnipersPlayer", 19, SNIPER, count=6, supports=("SupportBiddingPlayer",),
                                    command="GasShotSkeletonSniperMinion", command_skill="CommandSkeletalSniperPlayer", **held),
             "wolf": ms.Scenario("WolfPackPlayer", 19, V + "Wolves/WolfCompanionPlayerSummoned", count=1, supports=("SupportLoyaltyPlayer",), **held),
             "shades": ms.Scenario("SummonWaterDjinnPlayer", 19, shades=("CreateShadePlayer", 19, ()), **held)}
    rows, picked = {}, nodes(sc)
    for label, allocated in (("bare", ()), ("nodes", picked)):
        build = cs.Build("Witch", 90, "FireballPlayer", 20, nodes=allocated, rewards=None)
        default = sc.score(build, enemy)
        rows[label] = {"default": {"dps": str(default.dps), "digest": default.digest}}
        for name, scenario in cases.items():
            out = sc.score_minions(build, enemy, scenario)
            rows[label][name] = {**out.as_dict(), "digest": out.digest}
            print(label, name, out.status, out.reasons, *(None if x is None else round(float(x), 1) for x in
                                                         (out.player_dps, out.minion_dps, out.dps_attacked, out.revive_s)), len(out.consumed))
    if args.json:
        args.json.write_text(json.dumps({"schema": "check_minion_score/1", "nodes": picked, "pins": dict(sc.pins), "rows": rows}, indent=1,
                                        sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
