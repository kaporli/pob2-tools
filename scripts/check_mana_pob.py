"""Dev-only PoB oracle for the mana model (#280): pool, regeneration, Mind Over Matter survival and the skill's mana cost.

Reuses the scenarios and the PoB runner of scripts/check_keystones_pob.py. Each scenario is run without keystones and with Mind Over
Matter, Eldritch Battery, Mind Over Matter with Eldritch Battery, Chaos Inoculation and Blood Magic allocated. The engine side is
`evaluation.client_score` with `mana=True` and the keystones snapshot. PoB 0.26.0 (2e216b1) is the oracle only; the engine reads the client.

Compared per variant: the fields of check_keystones_pob.compare except ManaCost (hit, Life, Mana, Spirit, Armour, Evasion, Energy Shield,
resistances), then ManaRegenRecovery (regeneration per second), TotalEHP (survival against PoB's default enemy hit, relative 1e-9),
ManaCost (whole Mana of one use after cost modifiers) and ManaPerSecondCost (within the speed rounding of the hit). A variant is `ok`,
`mismatch`, `refused` or `unmapped`. Leech and on-hit gains have no row here (the oracle scenarios have no such stat).
With --pob-results the PoB side is read from a saved file; without, PoB is run (needs --pob-root).
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import check_client_score as ccs
import check_keystones_pob as ck
import check_typed_v4 as v4
from pob_oracle import POB_DEFAULT_REWARDS
from pob2opt.evaluation import client_score as cs

ck.KEYSTONES["keystone_mana_shield"] = 45918  # PassiveSkills.PassiveSkillGraphId of Mind Over Matter
MOM, EB, CI, BM = "keystone_mana_shield", "keystone_eldritch_battery", "keystone_chaos_inoculation", "keystone_blood_magic"
COMBOS = ([MOM], [EB], [MOM, EB], [MOM, CI], [MOM, BM])
# Passive nodes with mana modifiers, allocated like a keystone (PassiveSkillGraphId): +10% Mana Regeneration Rate, +15% Mana Regeneration Rate
# with 20% Mana Cost Efficiency, 10% reduced Mana Cost, 15% increased Mana Recovery Rate.
NODES = {"node_regen": 1468, "node_regen_efficiency": 16790, "node_raw_mana": 3567, "node_recovery": 14324}
NODE_SCENARIOS = (("pob", "mace_strike_phys_pct"), ("pob", "fireball_fire_nodes"), ("pob", "spark_lightning_nodes"))
ck.KEYSTONES.update(NODES)
SCENARIOS = (("pob", "mace_strike_phys_pct"), ("pob", "mace_strike_phys_pct+body"), ("pob", "bow_shot_aspd_crit"),
             ("pob", "fireball_fire_nodes"), ("pob", "fireball_fire_nodes+body"), ("pob", "spark_lightning_nodes"),
             ("pob", "firebolt_crit_nodes"), ("lexicon", "def_es_evasion_armour"), ("lexicon", "def_es_evasion_armour+body"),
             ("lexicon", "mixed_02"))
EHP_TOL = 1e-9
# The scenario holds `evasion_rating_also_reduces_physical_damage` (node 65173), which the engine refuses: its baseline survival
# differs from PoB's with no keystone allocated, so no survival field is compared (the pools are).
EHP_SKIP = ("def_es_evasion_armour",)
_KEPT = re.compile(ck._KEPT.pattern[:-2] + r"|TotalEHP|ManaRegenRecovery|ManaPerSecondCost|TotalNumberOfHits)$")


def variants_for():
    out = []
    for key in SCENARIOS:
        out.append({"key": key, "config": "baseline", "keystones": []})
        out += [{"key": key, "config": "+".join(c), "keystones": list(c)} for c in COMBOS]
        if key in NODE_SCENARIOS:
            out += [{"key": key, "config": "+".join(c), "keystones": list(c)} for n in NODES for c in ([n], [n, MOM])]
    return out


def slim(pob):
    keep = lambda out: {k: v for k, v in out.items() if _KEPT.match(k)}
    return {**pob, "results": [{**r, **{k: keep(r[k]) for k in ("out", "out_mainhand") if k in r}} for r in pob["results"]]}


def compare(scn, score, d, res, keystones=()):
    """Fields (name, PoB, engine, ok)."""
    fields = ck.compare(scn, score, d, res, None, None)
    out, m = res["out"], score.survival["mana"]
    hit = res.get("out_mainhand") or out
    attack = scn["pob"]["kind"] == "attack"
    add = [("ManaRegenRecovery", out.get("ManaRegenRecovery"), m["regeneration"], out.get("ManaRegenRecovery") == m["regeneration"]),
           ("ManaCost", out.get("ManaCost"), m["cost_per_use"], out.get("ManaCost") == m["cost_per_use"])]
    if scn["name"].startswith(EHP_SKIP):
        pass
    else:
        want, got = out["TotalNumberOfHits"], score.survival["total_hits"]
        add.append(("TotalNumberOfHits", want, got, abs(got - want) <= EHP_TOL * abs(want)))
        if "TotalEHP" in out and CI not in keystones:
            # With Chaos Inoculation PoB's TotalEHP still counts the immune chaos part of the hit in its damage sum, the engine
            # removes it (client_score): the hit counts above are compared instead.
            want, got = out["TotalEHP"], score.survival["ehp"]
            add.append(("TotalEHP", want, got, abs(got - want) <= EHP_TOL * abs(want)))
    if "ManaPerSecondCost" in out:
        want, got = out["ManaPerSecondCost"], m["cost_per_second"]
        tol = m["cost_per_use"] * ccs.tolerance(hit, attack)[1] + 1e-9
        add.append(("ManaPerSecondCost", want, got, abs(got - want) <= tol))
    return fields + [list(f) for f in add]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    for key in cs.PIN_KEYS + ("keystones",):
        ap.add_argument("--" + key.replace("_", "-") + "-hash", required=True)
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
    scorer = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes, mana=True)
    s = scorer.snapshots
    world = v4.make_world(s["costs"], s["profiles"], s["damage"], s["passives"], s["gear"])
    scenarios = ck.load_scenarios(args.set)
    if args.pob_results:
        saved = json.loads(args.pob_results.read_text(encoding="utf-8"))
        variants, pob = saved["variants"], saved["pob"]
    else:
        variants = variants_for()
        pob_in = ck.load_inputs(args.inputs)
        pob = ck.run_pob([ck.pob_input(pob_in[tuple(v["key"])], v) for v in variants], args.pob2_mcp, args.pob_root, args.runner)
        if args.save_pob:
            args.save_pob.write_text(json.dumps({"variants": variants, "pob": slim(pob)}, indent=1, sort_keys=True) + "\n",
                                     encoding="utf-8", newline="\n")
    results = {r["name"]: r for r in pob["results"]}
    rows, base_ok = [], {}
    for v in variants:
        key = tuple(v["key"])
        name = f"{key[0]}/{key[1]}/{v['config']}"
        row = {"scenario": f"{key[0]}/{key[1]}", "config": v["config"], "fields": [], "notes": []}
        res = results.get(name)
        if res is None or "error" in res:
            rows.append({**row, "status": "pob error", "notes": [(res or {}).get("error", "missing")]})
            continue
        try:
            score, d, rule, crit, cost = ck.engine_run(scorer, world, scenarios[key], v, POB_DEFAULT_REWARDS)
        except (v4.Skip, v4.Unmapped) as exc:
            rows.append({**row, "status": "unmapped", "notes": [str(exc)]})
            continue
        row["rule"] = rule
        if score.status != "scored":
            rows.append({**row, "status": "refused", "notes": list(score.reasons)})
            continue
        row["fields"] = compare(scenarios[key], score, d, res, v["keystones"])
        if BM in v["keystones"]:
            row["fields"] = [f for f in row["fields"] if f[0] not in ("ManaCost", "ManaPerSecondCost")]
            row["notes"].append("ManaCost not compared: Blood Magic converts the cost to Life, which the engine does not model")
        bad = [f for f in row["fields"] if not f[3]]
        row["status"] = "mismatch" if bad else "ok"
        if v["config"] == "baseline":
            base_ok[row["scenario"]] = not bad
        rows.append(row)
    for r in rows:
        if r["config"] != "baseline" and not base_ok.get(r["scenario"], False):
            r["notes"].append("baseline does not match: variant not counted")
            r["status"] = "baseline " + r["status"]
    for r in rows:
        print(f"{r['status']:>18}  {r['scenario']}/{r['config']}")
        for n in r["notes"]:
            print(f"{'':>20}note: {n}")
        for f in r["fields"]:
            if not f[3]:
                print(f"{'':>20}{f[0]}: PoB {f[1]} engine {f[2]}")
    print(dict(Counter(r["status"] for r in rows)))
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    return 1 if any(r["status"] in ("unmapped", "pob error") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
