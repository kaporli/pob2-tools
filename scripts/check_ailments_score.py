"""Dev run of the opt-in ailment score (#315) on the real client snapshots: a Witch with six allocated nodes that carry ailment stats.

    python scripts/check_ailments_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot ailments.json \
        --dot-snapshot skill_dot.json --json FILE

Writes the score of three scenarios (ignite from the nodes; ignite, bleed and poison with declared chances and contributing types plus a
damage over time skill and Withered) with coverage before and after the ailment stats are counted read. The snapshots are written by
`python -m pob2opt.catalog.ailments --out` and `python -m pob2opt.catalog.skill_dot --out`. Takes about three minutes.
"""
import argparse
import json
import sys
from fractions import Fraction as F
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import p09_reference_run as ref  # noqa: E402

from pob2opt.catalog import ailments as ailments_catalog  # noqa: E402
from pob2opt.catalog import skill_dot  # noqa: E402
from pob2opt.combat import ailments as am  # noqa: E402
from pob2opt.combat import enemy_presets  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

NODES = (1073, 2887, 3834, 5579, 8554, 9324)  # ignite magnitude and duration, ailment chance, poison magnitude, fire damage
DECLARED = tuple(("declared", s, v) for s, v in (("base_chance_to_inflict_bleeding_%", 10), ("base_chance_to_poison_on_hit_%", 20),
                                                  ("elemental_damage_can_inflict_bleeding", 1), ("all_damage_can_poison", 1),
                                                  ("damage_over_time_+%", 20)))


WATCH = ("decay_inflicted_+%", "support_decay_decay_inflicted_+%_final", "decay_inflicted_+%_per_100_max_life", "base_decay_inflicted_on_hit",
         "decay_inflicted_on_hit", "inflict_%_of_killed_targets_decay_to_another_target", "base_decay_gained_per_minute",
         "base_decay_lost_per_minute", "base_decay_to_consume_per_minute", "base_decay_to_inflict_per_minute",
         "base_chaos_damage_to_deal_per_minute_if_target_has_decay", "base_chaos_damage_taken_per_minute_if_has_decay",
         "skill_deal_X_chaos_damage_per_decay_consumed", "number_of_additional_poison_stacks",
         "number_of_additional_poison_stacks_while_dual_wielding", "number_of_additional_poison_stacks_if_you_have_at_least_100_tribute",
         "chance_to_poison_on_hit_can_apply_multiple_stacks", "number_of_additional_ignites_allowed", "bleeding_stacks_up_to_x_times",
         "double_number_of_poison_you_can_inflict", "poisons_you_inflict_can_stack_infintely", "generic_poisons_you_inflict_can_stack_infintely",
         "poisons_inflicted_with_melee_hits_can_stack_infinitely", "local_hits_with_this_weapon_ignore_poison_limit")


def decay_sources(sc):
    """Passive nodes (with values) and item mods (stat ids; the value is rolled) that carry a Decay or stacking-cap stat."""
    nodes = {str(g): [(st, v) for st, v in n["stats"] if st in WATCH] for g, n in sc.passives.items() if isinstance(n, dict) and "stats" in n}
    mods = {str(m): [st for st, _ in e["stats"] if st in WATCH] for m, e in sc.gear.items() if isinstance(e, dict) and "stats" in e}
    return {"watched_stats": list(WATCH), "nodes": {k: v for k, v in sorted(nodes.items()) if v},
            "item_mods": {k: v for k, v in sorted(mods.items()) if v}}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--snapshot", type=Path, required=True)
    ap.add_argument("--dot-snapshot", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    a = json.loads(args.snapshot.read_text(encoding="utf-8"))
    d = json.loads(args.dot_snapshot.read_text(encoding="utf-8"))
    hashes = {**ref.HASHES, **ref.V4_HASHES, "charges": ref.CHARGES_HASH, "mages_legacy": ref.MAGES_LEGACY_HASH,
              "ailments": ailments_catalog.content_hash(a), "skill_dot": skill_dot.content_hash(d)}
    del hashes["item_quality"]
    sc = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes, supports="v4", passives="v4", round3=True)
    enemy = cs.profile(enemy_presets.natural(sc.monsters, sc.rules, 82), {"physical": 1, "fire": 1, "cold": 1, "lightning": 1,
                                                                          "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=1 / 0.7)
    build = cs.Build("Witch", 90, "FireballPlayer", 20, nodes=NODES, rewards=None)
    plain = sc.score(build, enemy)
    cases = {"ignite_from_nodes": am.Scenario(enemy_level=82),
             "decay": am.Scenario(enemy_level=82, dot_skills=(("ContagionPlayer", 20), ("SoulrendPlayer", 20, 2), ("HeraldOfChayulaPlayer", 18, 1),
                                                              ("HeraldOfChayulaPlayer", 18, 2)),
                                  consumer_uptime=(("SoulrendPlayer", 1, "channelled the whole time"),)),
             "all_ailments_dot_withered": am.Scenario(enemy_level=82, stats=DECLARED, dot_skills=(("ContagionPlayer", 20),), withered=4)}
    rows = {"hit_only": {"dps": str(plain.dps), "coverage": str(plain.coverage), "digest": plain.digest}}
    for name, scenario in cases.items():
        out = sc.score_ailments(build, enemy, scenario)
        d = out.as_dict()
        rows[name] = {"status": out.status, "reasons": out.reasons, "dps": d["dps"], "hit_dps": d["hit_dps"], "ailment_dps": d["ailment_dps"],
                      "dot_dps": d["dot_dps"], "coverage_before": str(plain.coverage), "coverage": d["coverage"],
                      "moved": d["moved"], "consumed": d["consumed"], "skipped": d["skipped"], "not_modelled": d["not_modelled"],
                      "ailments": {k: {x: v for x, v in e.items() if x in ("chance_per_hit", "duration_s", "concurrent", "max_stacks",
                                                                          "dps", "source_types", "enemy_multiplier")}
                                   for k, e in d["ailments"].items()},
                      "dots": [{x: v for x, v in e.items() if x in ("effect_id", "level", "type", "increased_percent", "dps")} for e in d["dots"]],
                      "decay": d["decay"], "decay_dps": d["decay_dps"],
                      "digest": d["digest"], "rule": d["rule"]}
        print(name, out.status, float(out.dps), "ailments", sorted(out.ailments), "dot", float(out.dot_dps), "coverage",
              float(plain.coverage), "->", float(out.coverage))
    sources = decay_sources(sc)
    if args.json:
        (args.json.parent / "decay-sources.json").write_text(json.dumps(sources, indent=1, sort_keys=True) + chr(10),
                                                            encoding="utf-8", newline=chr(10))
        args.json.write_text(json.dumps({"build": {"class": "Witch", "level": 90, "skill": "FireballPlayer", "skill_level": 20,
                                                    "nodes": list(NODES), "enemy_level": 82},
                                          "pins": dict(sc.pins), "rows": rows}, indent=1, sort_keys=True) + "\n",
                             encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
