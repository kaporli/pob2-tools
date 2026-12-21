"""Dev run of the conditions of #357 on the real client snapshots: a Witch with passive nodes that carry the new wordings (found by stat id).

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

# stat id of a passive node -> the wording it asks for (the nodes are found in the passive index by their stat ids)
STATS = {"area_damage_+%_per_10_devotion": "per 10 Devotion", "armour_+%_while_ignited": "while Ignited",
         "armour_evasion_+%_while_leeching": "while Leeching", "attack_speed_+%_while_on_full_mana": "while on Full Mana",
         "spell_damage_+%_while_es_full": "while on Full Energy Shield", "critical_strike_chance_against_enemies_on_full_life_+%": "against Enemies that are on Full Life",
         "opening_strike_critical_damage_bonus_+": "for Opening Blows", "attack_damage_+%_while_not_on_low_mana": "while not on Low Mana",
         "cold_damage_+%_per_cold_resistance_above_75": "per 1% Cold Resistance above 75%",
         "damage_+%_per_5_of_your_lowest_attribute": "per 5 of your lowest Attribute", "spell_damage_+%_while_shocked": "while Shocked",
         "cast_speed_+%_while_chilled": "while Chilled", "evasion_rating_+%_if_energy_shield_recharge_started_in_past_2_seconds": "ES Recharge started",
         "sword_notable_attack_speed_+%_per_enemy_killed_recently_with_cap": "per Enemy killed Recently",
         "spell_damage_+%_per_200_mana_spent_recently": "per 200 Mana Spent Recently", "attack_damage_+%_per_target_power": "per Power of target",
         "ambushing_skill_critical_strike_chance_+%": "with Ambushing Skills", "armour_+%_per_rage": "for Every Rage"}


def nodes_of(passives):
    found = {}
    for graph, node in passives.items():
        stats = {s[0] for s in (node.get("stats") or ())} if isinstance(node, dict) else set()
        for stat in stats & set(STATS):
            found.setdefault(stat, graph)
    return found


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
    found = nodes_of(sc.passives)
    print("nodes found:", {STATS[s]: g for s, g in found.items()})
    out = {"snapshots": {k: content_hash(v) for k, v in snaps.items()}, "nodes": {str(g): STATS[s] for s, g in found.items()}, "runs": {}}
    scenarios = {"derived": up.Scenario(derive_kills=True), "declared": up.Scenario(derive_kills=True, counts={"rage": (20, "route")},
                                                                                     stats=(("base_life_leech_from_any_attack_damage_permyriad", 200, "dev"),))}
    for skill in ("FireballPlayer", "ArcPlayer"):
        build = cs.Build("Witch", 90, skill, 20, nodes=tuple(found.values()), rewards=None, enemy_level=82, rarity="Rare", distance=1.5)
        for name, scenario in scenarios.items():
            r = sc.score_uptime(build, enemy, scenario)
            print(skill, name, float(r.community.dps), r.weighted_dps, r.reasons)
            for c in r.conditions:
                print("  ", c["condition"], c.get("uptime", c.get("count")), c["basis"], c.get("note", "")[:60])
            out["runs"][f"{skill}/{name}"] = {"community_dps": float(r.community.dps), "weighted_dps": r.weighted_dps, "reasons": list(r.reasons),
                                                "not_modelled": sorted(r.not_modelled), "conditions": list(r.conditions), "states": r.states}
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + chr(10), encoding="utf-8", newline=chr(10))


if __name__ == "__main__":
    main()
