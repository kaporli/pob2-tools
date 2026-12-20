"""Dev-only PoB oracle for the v4 support catalog (#305): Close Combat II (distance ramp, cost multiplier), Hit and Run (usage
condition, MORE Speed) and the cost multiplier of three other supports, engine against PoB 0.26.0.

Engine side: `evaluation.client_score` on the client snapshots with `supports="v4"` (the v4 damage hash is computed here, the
other hashes are the pinned ones). PoB side: scripts/pob_keystone_runner.lua (supports by name, `config.enemyDistance`). PoB is an
oracle only. Variants run on the `mace_strike_bare_club` scenario of the pinned PoB scenario set.

Compared per variant: AverageHit, Speed (hit fields, `check_client_score.fields` tolerances) and ManaCost (exact). Hit and Run is also
run with the condition not declared: the engine then leaves the Speed row out and its Speed equals the support-free value (PoB applies
the speed with no condition; that difference is the declared model choice, reported as `undeclared`).
With --pob-results the PoB side is read from a saved file; without, PoB is run (needs --pob2-mcp, --pob-root).
"""
import argparse
import json
import sys
from fractions import Fraction
from pathlib import Path

import check_client_score as ccs
import check_jewels_pob as cj
import check_keystones_pob as ck
import check_typed_v4 as v4
from pob2opt.catalog import typed_v3
from pob2opt.combat import enemy_presets
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs

SCENARIO = ("pob", "mace_strike_bare_club")  # damage and speed variants
EVA = ("pob", "mace_strike_bare_club", "eva")  # the same against an enemy with evasion (the hit chance shows below 100 percent)
ENEMY_EVASION = 1500
COST = ("pob", "boneshatter_phys_aspd")  # a skill with a Mana cost, for the cost multiplier
MOVED = "after you have moved 10 metres"
CC2 = ("Close Combat II", "SupportCloseCombatPlayerTwo")
HR = ("Hit and Run", "SupportHitAndRunPlayer")
# name, scenario, PoB support names, engine effect ids, skill level (None: the scenario's), enemyDistance in tenths of a metre
# (None: not set), declared conditions, compare ("all", "cost": ManaCost only, "undeclared": the condition is not declared)
VARIANTS = (
    ("base", SCENARIO, [], [], None, None, [], "all"),
    ("cc2_d10", SCENARIO, [CC2[0]], [CC2[1]], None, 10, [], "all"),
    ("cc2_d12", SCENARIO, [CC2[0]], [CC2[1]], None, 12, [], "all"),
    ("cc2_d15", SCENARIO, [CC2[0]], [CC2[1]], None, 15, [], "all"),
    ("cc2_d20", SCENARIO, [CC2[0]], [CC2[1]], None, 20, [], "all"),
    ("hit_and_run", SCENARIO, [HR[0]], [HR[1]], None, None, [MOVED], "all"),
    ("hit_and_run_undeclared", SCENARIO, [HR[0]], [HR[1]], None, None, [], "undeclared"),
    ("cc2_and_hit_and_run", SCENARIO, [CC2[0], HR[0]], [CC2[1], HR[1]], None, 20, [MOVED], "all"),
    ("cc1_d20", SCENARIO, ["Close Combat I"], ["SupportCloseCombatPlayer"], None, 20, [], "all"),
    ("eva_base", EVA, [], [], None, None, [], "all"),
    ("eva_heightened_accuracy", EVA, ["Heightened Accuracy I"], ["SupportHeightenedAccuracyPlayer"], None, None, [], "all"),
    ("cost_base", COST, [], [], None, None, [], "cost"),
    ("cost_cc2", COST, [CC2[0]], [CC2[1]], None, 20, [], "cost"),
    ("cost_cc2_lvl5", COST, [CC2[0]], [CC2[1]], 5, 20, [], "cost"),
    ("cost_cc2_lvl10", COST, [CC2[0]], [CC2[1]], 10, 20, [], "cost"),
    ("cost_cc2_lvl15", COST, [CC2[0]], [CC2[1]], 15, 20, [], "cost"),
    ("cost_cc1", COST, ["Close Combat I"], ["SupportCloseCombatPlayer"], None, 20, [], "cost"),
    ("cost_two_supports", COST, [CC2[0], "Heightened Accuracy I"], [CC2[1], "SupportHeightenedAccuracyPlayer"], None, 20, [], "cost"),
)


def hashes_for(install, tools, base):
    """The pinned hashes plus the v4 damage hash."""
    return {**base, "damage": content_hash(typed_v3.capture(install, tools, "v4"))}


def pick(table, key):
    """The scenario of a key; a third element "eva" gives it an enemy with evasion (as `check_keystones_pob` does)."""
    scn = table[key[:2]]
    if len(key) == 3:
        scn = {**scn, "config": {**scn["config"], "enemyEvasion": ENEMY_EVASION},
               **({"pob": {**scn["pob"], "enemy": {**scn["pob"]["enemy"], "Evasion": ENEMY_EVASION}}} if "pob" in scn else {})}
    return scn


def pob_inputs(scns, scns_in):
    out = []
    for name, key, sup, _, level, dist, _, _ in VARIANTS:
        scn, sin = pick(scns, key), pick(scns_in, key)
        config = {**scn["config"], **({} if dist is None else {"enemyDistance": dist})}
        out.append({"name": name, "class": scn["class"], "level": scn["level"], "skill": scn["skill"],
                    "gem_id": sin.get("gem_id"), "skill_level": level or sin["skill_level"], "nodes": scn["nodes"],
                    "items": [{"text": i["text"]} for i in sin["items"]], "supports": sup, "config": config})
    return out


def engine_run(scorer, world, scn, variant, rewards):
    name, _, _, eids, level, dist, conds, _ = variant
    args, _ = v4.build_scenario(world, scn, {})
    build = cs.Build(scn["class"], scn["level"], args["skill"], level or args["level"], tuple(args["nodes"]),
                     tuple(args["items"]), tuple((e, 1) for e in eids), rewards, conditions=frozenset(conds),
                     distance=None if dist is None else Fraction(dist, 10))
    preset = enemy_presets.natural(scorer.monsters, scorer.rules, scn["pob"]["enemy"]["level"])
    enemy = cs.EnemyProfile("pob scenario enemy", args["enemy"], ccs.pob_enemy_hit(preset, scorer.rules), 10.0)
    score = scorer.score(build, enemy)
    res = scorer.replay.run(cs.Actor(cs.MANA), [cs.Target("target", 10 ** 12)],
                            [cs.HitRequest(0, build.skill, build.skill_level, "target", supports=tuple(build.supports),
                                           enemy=enemy.enemy, part=build.part, character=(build.class_name, build.level),
                                           nodes=tuple(build.nodes), items=tuple(build.items), rewards=rewards,
                                           conditions=build.conditions, distance=build.distance)], cs.WINDOW_US)
    cost = res.timed.bindings[0].amount if res.result else None
    return score, cost


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    for key in cs.PIN_KEYS:
        if key != "damage":
            ap.add_argument("--" + key.replace("_", "-") + "-hash", required=True)
    ap.add_argument("--set", nargs=3, metavar=("HITS", "DEFENCES", "INPUTS"), required=True)
    ap.add_argument("--pob-results", type=Path)
    ap.add_argument("--save-pob", type=Path)
    ap.add_argument("--pob2-mcp", type=Path, default=Path.home() / "PycharmProjects/pob2-mcp")
    ap.add_argument("--pob-root", type=Path)
    ap.add_argument("--runner", type=Path, default=Path(__file__).with_name("pob_keystone_runner.lua"))
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    for name in ("pob_results", "save_pob", "json", "pob_root", "runner"):
        if getattr(args, name):
            setattr(args, name, getattr(args, name).resolve())
    base = {k: getattr(args, k + "_hash") for k in cs.PIN_KEYS if k != "damage"}
    scorer = cs.from_client(install, tools, hashes_for(install, tools, base), supports="v4")
    s = scorer.snapshots
    world = v4.make_world(s["costs"], s["profiles"], s["damage"], s["passives"], s["gear"])
    hits, defs, inputs = (str(Path(p).resolve()) if p != "-" else p for p in args.set)
    scns = cj.load_scenarios([("pob", hits, defs)])
    scns_in = cj.load_inputs([("pob", inputs)])
    if args.pob_results:
        pob = json.loads(args.pob_results.read_text(encoding="utf-8"))
    else:
        pob = ck.slim(ck.run_pob(pob_inputs(scns, scns_in), args.pob2_mcp.resolve(), args.pob_root.resolve(), args.runner))
        pob = {"variants": pob_inputs(scns, scns_in), **pob}
        if args.save_pob:
            args.save_pob.write_text(json.dumps(pob, indent=1) + "\n", encoding="utf-8", newline="\n")
    by = {r["name"]: r for r in pob["results"]}
    rows, bad = [], 0
    base_speed = None
    for v in VARIANTS:
        name, kind, scn = v[0], v[7], pick(scns, v[1])
        res = by[name]
        if "error" in res:
            rows.append({"variant": name, "status": "pob error", "error": res["error"]})
            bad += 1
            continue
        score, cost = engine_run(scorer, world, scn, v, "all")
        if score.status != "scored":
            rows.append({"variant": name, "status": "refused", "reasons": list(score.reasons)})
            bad += 1
            continue
        hit = res.get("out_mainhand") or res["out"]
        fields = [list(f) for f in ccs.fields(scn, hit, None, score) if f[0] in ("AverageHit", "Speed", "HitChance")]
        if "ManaCost" in res["out"]:
            fields.append(["ManaCost", res["out"]["ManaCost"], cost, res["out"]["ManaCost"] == cost])
        if name == "base":
            base_speed = float(score.rate)
        if kind == "cost":
            fields = [f for f in fields if f[0] == "ManaCost"]
        if kind == "undeclared":
            status = "undeclared" if float(score.rate) == base_speed and not all(f[3] for f in fields) else "unexpected"
        else:
            status = "ok" if all(f[3] for f in fields) else "mismatch"
        bad += status in ("mismatch", "unexpected")
        rows.append({"variant": name, "status": status, "fields": fields})
    for r in rows:
        print(r["variant"], r["status"], [(f[0], f[1], f[2]) for f in r.get("fields", []) if True])
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
