"""Dev-only PoB oracle for the recovery model (#286): Life regeneration, Energy Shield recharge rate and recharge delay.

Reuses the scenarios and the PoB runner of scripts/check_keystones_pob.py (as check_mana_pob.py does). Each scenario is run
without nodes and with passive nodes that hold recovery modifiers, alone and together. The engine side is
`combat.recovery_model` on the lexicon rows of the build and the defences of `ck.engine_run`, with a
`catalog.client_constants/2` snapshot. PoB 0.26.0 (2e216b1) is the oracle only; the engine reads the client.

Compared per variant: LifeRegen (Life regeneration per second, exact), EnergyShieldRecharge (per second, exact) and
EnergyShieldRechargeDelay (seconds, to 1e-9). A variant is `ok`, `mismatch`, `refused` or `unmapped`. With --pob-results
the PoB side is read from a saved file; without it PoB is run (needs --pob-root).
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import check_keystones_pob as ck
import check_typed_v4 as v4
from pob_oracle import POB_DEFAULT_REWARDS

from pob2opt.catalog import client_constants
from pob2opt.combat import mana_model, modifiers, recovery_model
from pob2opt.evaluation import client_score as cs

# Passive nodes (PassiveSkillGraphId): +10% and +25% Life Regeneration rate, 0.2% of maximum Life per second, +15% Life Recovery
# rate, +12% and +20% Energy Shield Recharge rate, and a node with "-1 second to base Energy Shield Recharge delay" (plus a
# conditional "40% more recharge rate on Low Energy Shield" that the engine leaves out without the condition).
NODES = {"node_life_inc": 1499, "node_life_inc_25": 11580, "node_life_pct": 4665, "node_life_recovery": 15374, "node_es_rate": 17973,
         "node_es_rate_20": 27686, "node_es_sooner": 46091}
ck.KEYSTONES.update(NODES)
EXTRA = (["node_life_inc", "node_life_inc_25", "node_life_pct"], ["node_life_pct", "node_life_recovery"], ["node_es_rate", "node_es_rate_20"],
         ["node_es_rate", "node_es_sooner"])
SCENARIOS = (("pob", "mace_strike_phys_pct"), ("pob", "fireball_fire_nodes"), ("pob", "fireball_fire_nodes+body"),
             ("pob", "spark_lightning_nodes"), ("lexicon", "def_es_evasion_armour"),
             ("lexicon", "def_es_evasion_armour+body"), ("lexicon", "mixed_02"))
FIELDS = (("LifeRegen", "life_regeneration", 0.0), ("EnergyShieldRecharge", "energy_shield_recharge", 0.0),
          ("EnergyShieldRechargeDelay", "energy_shield_recharge_delay_s", 1e-9))
# Node 17973 is switchable: a Witch gets the "Living Death" option (minion stats) instead of its recovery stats, which PoB applies.
# The default passive reader does not switch it, so the scenarios of this class (`def_es_*`, Witch) leave the variants with node 17973
# out. With --passives-options-hash the engine reads catalog.passives/3 with the build's class (#289) and nothing is left out.
SWITCHED = {"node_es_rate": ("lexicon", "def_es_")}
KEPT = ("Life", "EnergyShield", "LifeRegen", "EnergyShieldRecharge", "EnergyShieldRechargeDelay")


def variants_for(options=False):
    switched = {} if options else SWITCHED
    out = []
    for key in SCENARIOS:
        out.append({"key": key, "config": "baseline", "keystones": []})
        for c in [[n] for n in NODES] + list(EXTRA):
            if any(key[0] == switched[n][0] and key[1].startswith(switched[n][1]) for n in c if n in switched):
                continue
            out.append({"key": key, "config": "+".join(c), "keystones": list(c)})
    return out


def slim(pob):
    keep = lambda out: {k: v for k, v in out.items() if k in KEPT}
    return {**pob, "results": [{**r, "out": keep(r["out"])} if "out" in r else r for r in pob["results"]]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    for key in cs.PIN_KEYS + ("keystones",):
        ap.add_argument("--" + key.replace("_", "-") + "-hash", required=True)
    ap.add_argument("--passives-options-hash", help="hash of the catalog.passives/3 capture: the engine then reads node options "
                    "with the build's class, and the variants left out for switchable nodes are run")
    ap.add_argument("--recovery-constants-hash", required=True, help="hash of the catalog.client_constants/2 capture")
    ap.add_argument("--set", action="append", nargs=3, metavar=("NAME", "HITS", "DEFENCES"), required=True)
    ap.add_argument("--inputs", action="append", nargs=2, metavar=("NAME", "SCENARIOS_IN"), required=True)
    ap.add_argument("--pob-results", type=Path, help="saved PoB side (variants and results); without it PoB is run")
    ap.add_argument("--save-pob", type=Path, help="write the PoB variants and results here")
    ap.add_argument("--pob2-mcp", type=Path, default=Path.home() / "PycharmProjects/pob2-mcp")
    ap.add_argument("--pob-root", type=Path, help="PoB 0.26.0 checkout at 2e216b1")
    ap.add_argument("--runner", type=Path, default=Path(__file__).with_name("pob_keystone_runner.lua"))
    ap.add_argument("--json", type=Path, help="write the rows here")
    args = ap.parse_args(argv)
    args.inputs = [(n, str(Path(p).resolve())) for n, p in args.inputs]
    for name in ("save_pob", "json", "pob_results", "pob_root", "pob2_mcp", "runner"):
        if getattr(args, name):
            setattr(args, name, getattr(args, name).resolve())
    args.set = [(n, str(Path(h).resolve()), str(Path(d).resolve()) if d != "-" else d) for n, h, d in args.set]
    hashes = {k: getattr(args, k + "_hash") for k in cs.PIN_KEYS + ("keystones",)}
    rules = client_constants.load(*client_constants.capture_pinned(
        args.install.resolve(), args.tools.resolve(), args.recovery_constants_hash, recovery=True))
    if args.passives_options_hash:
        hashes["passives"] = args.passives_options_hash
    scorer = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes,
                            passives="v3" if args.passives_options_hash else "v2")
    s = scorer.snapshots
    world = v4.make_world(s["costs"], s["profiles"], s["damage"], s["passives"], s["gear"])
    scenarios = ck.load_scenarios(args.set)
    if args.pob_results:
        saved = json.loads(args.pob_results.read_text(encoding="utf-8"))
        variants, pob = saved["variants"], saved["pob"]
        have = {(tuple(v["key"]), v["config"]) for v in variants}
        missing = [v for v in variants_for(bool(args.passives_options_hash)) if (tuple(v["key"]), v["config"]) not in have]
        if missing:
            if not args.pob_root:
                raise SystemExit(f"{len(missing)} variants are not in the saved PoB side: give --pob-root to run them")
            pob_in = ck.load_inputs(args.inputs)
            extra = ck.run_pob([ck.pob_input(pob_in[tuple(v["key"])], v) for v in missing], args.pob2_mcp, args.pob_root,
                               args.runner)
            variants = variants + missing
            pob = {**pob, "results": pob["results"] + slim(extra)["results"]}
            if args.save_pob:
                args.save_pob.write_text(json.dumps({"variants": variants, "pob": pob}, indent=1, sort_keys=True) + "\n",
                                         encoding="utf-8", newline="\n")
    else:
        variants = variants_for(bool(args.passives_options_hash))
        pob_in = ck.load_inputs(args.inputs)
        pob = ck.run_pob([ck.pob_input(pob_in[tuple(v["key"])], v) for v in variants], args.pob2_mcp, args.pob_root,
                         args.runner)
        if args.save_pob:
            args.save_pob.write_text(json.dumps({"variants": variants, "pob": slim(pob)}, indent=1, sort_keys=True) + "\n",
                                     encoding="utf-8", newline="\n")
    results = {r["name"]: r for r in pob["results"]}
    rows = []
    for v in variants:
        key = tuple(v["key"])
        name = f"{key[0]}/{key[1]}/{v['config']}"
        row = {"scenario": f"{key[0]}/{key[1]}", "config": v["config"], "fields": [], "notes": []}
        res = results.get(name)
        if res is None or "error" in res:
            rows.append({**row, "status": "pob error", "notes": [(res or {}).get("error", "missing")]})
            continue
        try:
            score, d, _, _, _ = ck.engine_run(scorer, world, scenarios[key], v, POB_DEFAULT_REWARDS)
        except (v4.Skip, v4.Unmapped) as exc:
            rows.append({**row, "status": "unmapped", "notes": [str(exc)]})
            continue
        if score.status != "scored":
            rows.append({**row, "status": "refused", "notes": list(score.reasons)})
            continue
        built, _ = v4.build_scenario(world, scenarios[key], {})
        nodes = tuple(built["nodes"]) + tuple(ck.KEYSTONES[k] for k in v["keystones"])
        items = tuple(built["items"])
        opts = modifiers.options_of(scorer.passives, scenarios[key]["class"])
        got = modifiers.collect(scorer.passives, scorer.gear, scorer.weapons, nodes, items, scope="all", **opts)
        raw = mana_model.raw_stats(scorer.passives, scorer.gear, nodes, items, **opts)
        rep = recovery_model.report(rules, d["Life"], d["EnergyShield"], got.rows, raw)
        out = res["out"]
        for pob_name, key_name, tol in FIELDS:
            want, have = out.get(pob_name), rep[key_name]
            row["fields"].append([pob_name, want, have, want is not None and abs(have - want) <= tol])
        row["notes"] += [f"left out: {x}" for x in rep["left_out"]]
        row["status"] = "mismatch" if any(not f[3] for f in row["fields"]) else "ok"
        rows.append(row)
    for r in rows:
        print(f"{r['status']:>10}  {r['scenario']}/{r['config']}")
        for n in r["notes"]:
            print(f"{'':>12}note: {n}")
        for f in r["fields"]:
            if not f[3]:
                print(f"{'':>12}{f[0]}: PoB {f[1]} engine {f[2]}")
    print(dict(Counter(r["status"] for r in rows)))
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    return 1 if any(r["status"] in ("unmapped", "pob error") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
