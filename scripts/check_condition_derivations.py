"""Dev run of the derived conditions (#343) on the real client snapshots: a Witch with nodes that carry conditional stats.

    python scripts/check_condition_derivations.py --install <PoE2 Steam dir> --tools <client tools> [--json FILE]

Scores Fireball with `ClientScorer.score_uptime` under two scenarios and writes every condition with its uptime, basis and what it came
from, next to the community score (every condition off) and the weighted score. Takes about three minutes (the scorer build).
The snapshots (charge sources, ailments, condition keywords) are captured from the client and their hashes recorded in the output.
"""
import argparse
import json
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import ailments as ailments_catalog  # noqa: E402
from pob2opt.catalog import charge_sources, condition_keywords, elemental_ailments  # noqa: E402
from pob2opt.catalog import stun as stun_catalog  # noqa: E402
from pob2opt.combat import enemy_presets  # noqa: E402
from pob2opt.combat import uptime as up  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

# graph id: what the node's conditional stat asks for
NODES = {24630: "against Ignited Enemies", 51369: "against Burning Enemies", 6660: "against Enemies affected by Elemental Ailments",
         2999: "when on Low Life / when on Full Life", 9020: "against Rare and Unique Enemies", 3472: "if you've dealt a Critical Hit Recently",
         9009: "if you've killed Recently", 19044: "per 100 maximum Mana", 5088: "with Elemental Skills", 3128: "with Cold Skills",
         4709: "against Enemies within 2m", 3608: "while moving"}
# Arc: lightning hits (inherent shock from the elemental model), the stun model (Stunned, Dazed, Pinned with `pins`)
ARC_NODES = {46024: "against Shocked Enemies", 21070: "against Stunned Enemies", 21945: "against Dazed Enemies", 13696: "against Pinned Enemies",
             20008: "against Heavy Stunned Enemies", 19722: "against Frozen Enemies", 4467: "against Blinded Enemies"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    snaps = {"uptime": charge_sources.capture(install, tools), "ailments": ailments_catalog.capture(install, tools),
             "conditions": condition_keywords.capture(install, tools),
             "elemental": elemental_ailments.capture(install, tools), "stun": stun_catalog.capture(install, tools)}
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH,
              **{k: content_hash(v) for k, v in snaps.items()}}
    del hashes["item_quality"]
    sc = cs.from_client(install, tools, hashes, supports="v4", passives="v4", round3=True, mana=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    builds = {"fireball": (cs.Build("Witch", 90, "FireballPlayer", 20, nodes=tuple(NODES), rewards=None, enemy_level=82, rarity="Rare", distance=1.5), NODES),
              "arc": (cs.Build("Witch", 90, "ArcPlayer", 20, nodes=tuple(ARC_NODES), rewards=None, enemy_level=82, rarity="Rare"), ARC_NODES)}
    scenarios = {
        "derived": up.Scenario(derive_kills=True),
        "route_layout_pins": up.Scenario(derive_kills=True, moving_share=0.3, enemy_distances=(1, 2, 2, 2.5, 3, 7), pins=True),
    }
    out = {"snapshots": {k: content_hash(v) for k, v in snaps.items()}, "builds": {}}
    for bname, (build, nodes) in builds.items():
        out["builds"][bname] = {"class": "Witch", "level": 90, "skill": build.skill, "skill_level": 20, "nodes": {str(g): w for g, w in nodes.items()},
                                "enemy_level": 82, "rarity": "Rare", "scenarios": {}}
        for name, scenario in scenarios.items():
            r = sc.score_uptime(build, enemy, scenario)
            out["builds"][bname]["scenarios"][name] = {"community_dps": float(r.community.dps), "weighted_dps": r.weighted_dps, "states": r.states,
                                                       "reasons": list(r.reasons), "not_modelled": list(r.not_modelled),
                                                       "conditions": list(r.conditions), "survival_window_s": enemy.window_s}
            print(bname, name, float(r.community.dps), r.weighted_dps, r.states, r.reasons)
            for c in r.conditions:
                print("  ", c["condition"], c.get("uptime", c.get("count")), c["basis"], c.get("chance_basis", ""))
            print("   not modelled:", sorted(r.not_modelled))
    if args.json:
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
