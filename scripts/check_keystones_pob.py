"""Dev-only PoB oracle for keystones (#258): each scenario scored without and with keystones allocated, engine against PoB.

The engine side is `evaluation.client_score` on the client snapshots, with the keystones snapshot (`catalog.keystones/1`) so
keystone flags reach the hit and the defences. The PoB side is PoB 0.26.0 (2e216b1) run headless with
scripts/pob_keystone_runner.lua: the same scenario with the keystone node allocated. PoB is an oracle here only; the engine
reads the client. A keystone is allocated by its client graph id.

Compared per variant: the hit fields of check_client_score.fields (AverageHit, AverageDamage, Speed, TotalDPS, HitChance within
the rounding bounds of PoB's integer hit ends), the crit chance, and the defences (Life, Mana, Spirit, Armour, Evasion, Energy
Shield, resistance totals and maxima, exact). A variant is `ok`, `mismatch` (with each differing field), `refused` (the engine
refused it, with its reason) or `allowed:...`. The keystone-free baseline of a scenario must be ok for its variants to count.
With --pob-results the PoB side is read from a saved file; without, PoB is run (needs --pob2-mcp, --pob-root).

#276 adds Eldritch Battery (Mana and Energy Shield pools, the mana cost the replay pays against PoB's ManaCost) and the Giant's Blood legality
rows of scripts/keystone_legality.py (off-hand pairings and weapon attribute requirements, engine legality checks against PoB's
IsItemValidForSlot and requirement outputs).
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import check_client_score as ccs
import check_jewels_pob as cj
import check_typed_v4 as v4
import keystone_legality as kl
from pob_oracle import POB_DEFAULT_REWARDS
from pob2opt.combat import enemy_presets
from pob2opt.combat.defences import defences
from pob2opt.evaluation import client_score as cs

# stat id -> client graph id (PassiveSkills.PassiveSkillGraphId)
KEYSTONES = {"resolute_technique": 44017, "keystone_iron_reflexes": 28492, "keystone_avatar_of_fire": 18684,
             "keystone_chaos_inoculation": 56349, "keystone_fire_spells_become_chaos_spells": 42680,
             "keystone_blood_magic": 51749, "keystone_darkness": 14793, "keystone_giants_blood": 32349,
             "keystone_eldritch_battery": 57513}
# Two keystones at once.
PAIRS = (("resolute_technique", "keystone_iron_reflexes"), ("keystone_chaos_inoculation", "keystone_iron_reflexes"),
         ("keystone_blood_magic", "keystone_darkness"), ("keystone_eldritch_battery", "keystone_chaos_inoculation"),
         ("keystone_eldritch_battery", "keystone_blood_magic"))
SCENARIOS = (("pob", "mace_strike_phys_pct"), ("pob", "mace_strike_phys_pct+eva"), ("pob", "bow_shot_aspd_crit"),
             ("pob", "bow_shot_aspd_crit+eva"), ("pob", "fireball_fire_nodes"), ("pob", "firebolt_crit_nodes"),
             ("pob", "spark_lightning_nodes"), ("pob", "mace_strike_phys_pct+body"), ("pob", "fireball_fire_nodes+body"),
             ("lexicon", "mixed_02"), ("lexicon", "mixed_09"), ("lexicon", "mixed_10"), ("lexicon", "mixed_11"),
             ("lexicon", "def_es_evasion_armour"), ("lexicon", "def_es_evasion_armour+body"))
# Scenarios scored as they are (their own nodes already hold keystones in PoB): only the baseline variant.
AS_IS = (("lexicon", "mixed_09"), ("lexicon", "mixed_10"), ("lexicon", "mixed_11"))
# Attack scenarios also run against an enemy with evasion (`<name>+eva`): the hit chance shows only below 100%.
WITH_EVASION = (("pob", "mace_strike_phys_pct"), ("pob", "bow_shot_aspd_crit"))
ENEMY_EVASION = 1500
# Scenarios also run with a body armour worn (`<name>+body`): Golden Mantle has energy shield, so Eldritch Battery moves a slot value
# next to the tree's energy shield with its increases (#276).
WITH_BODY = (("lexicon", "def_es_evasion_armour"),)
# Variants that differ from PoB with a known cause (status becomes `allowed:mismatch`). Empty until a cause is documented.
ALLOWED = {}


def _with_evasion(out):
    for key in WITH_EVASION:
        scn = out[key]
        extra = {"config": {**scn["config"], "enemyEvasion": ENEMY_EVASION}}
        if "pob" in scn:
            extra["pob"] = {**scn["pob"], "enemy": {**scn["pob"]["enemy"], "Evasion": ENEMY_EVASION}}
        out[(key[0], key[1] + "+eva")] = {**scn, "name": key[1] + "+eva", **extra}
    return out


def _with_body(out):
    for key in WITH_BODY:
        out[(key[0], key[1] + "+body")] = {**out[key], "name": key[1] + "+body", "items": out[key]["items"] + [cj.BODY]}
    return out


def load_scenarios(sets):
    return _with_body(_with_evasion(cj.load_scenarios(sets)))


def load_inputs(inputs):
    return _with_body(_with_evasion(cj.load_inputs(inputs)))


def variants_for(scenarios):
    """[{key, config, keystones}]: a baseline per scenario, then each keystone alone and the pairs."""
    out = []
    for key in SCENARIOS:
        out.append({"key": key, "config": "baseline", "keystones": []})
        if key in AS_IS:
            continue
        out += [{"key": key, "config": s, "keystones": [s]} for s in KEYSTONES]
        out += [{"key": key, "config": "+".join(p), "keystones": list(p)} for p in PAIRS]
    return out + kl.variants()


def nodes_of(scn, variant):
    return list(scn["nodes"]) + [KEYSTONES[s] for s in variant["keystones"]]


def pob_input(scn, variant):
    if "legality" in variant:
        # Giant's Blood legality (#276): the host scenario with no items, the main hand and the off-hand base as item texts.
        legal = {k: kl.item_text(v) for k, v in variant["legality"].items()}
        return {"name": f"{variant['key'][0]}/{variant['key'][1]}/{variant['config']}", "class": scn["class"],
                "level": scn["level"], "skill": scn["skill"], "gem_id": scn.get("gem_id"), "skill_level": scn["skill_level"],
                "nodes": nodes_of(scn, variant), "items": [], "supports": scn["supports"], "config": scn["config"],
                "legality": legal}
    return {"name": f"{variant['key'][0]}/{variant['key'][1]}/{variant['config']}", "class": scn["class"],
            "level": scn["level"], "skill": scn["skill"], "gem_id": scn.get("gem_id"), "skill_level": scn["skill_level"],
            "nodes": nodes_of(scn, variant), "items": [{"text": i["text"]} for i in scn["items"]],
            "supports": scn["supports"], "config": scn["config"]}


def run_pob(inputs, pob2_mcp, pob_root, runner):
    sys.path.insert(0, str(pob2_mcp))
    from pob2mcp.engine import Pob2Engine
    import tempfile
    engine = Pob2Engine(str(pob_root))
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp, "in.json"), Path(tmp, "out.json")
        src.write_text(json.dumps({"variants": inputs}), encoding="utf-8")
        engine.eval_lua(f'KEYSTONE_IN="{src.as_posix()}" KEYSTONE_OUT="{dst.as_posix()}" dofile("{Path(runner).resolve().as_posix()}")')
        return json.loads(dst.read_text(encoding="utf-8"))


_KEPT = re.compile(r"^(AverageHit|AverageDamage|Speed|TotalDPS|HitChance|AccuracyHitChance|Accuracy|CritMultiplier|CritChance|"
                   r"PreEffectiveCritChance|CritEffect|Life|Mana|ManaCost|Spirit|Armour|Evasion|EnergyShield|GlobalWeaponAttributeRequirements|GlobalItemAttributeRequirements|"
                   r"(Fire|Cold|Lightning|Chaos)ResistTotal)$")


def slim(pob):
    """The PoB results without the outputs the comparison does not read (the saved file stays small)."""
    keep = lambda out: {k: v for k, v in out.items() if _KEPT.match(k)}
    return {**pob, "results": [{**r, **{k: keep(r[k]) for k in ("out", "out_mainhand") if k in r}} for r in pob["results"]]}


def engine_run(scorer, world, scn, variant, rewards):
    args, _ = v4.build_scenario(world, scn, {})
    nodes = tuple(args["nodes"]) + tuple(KEYSTONES[s] for s in variant["keystones"])
    build = cs.Build(scn["class"], scn["level"], args["skill"], args["level"], nodes, tuple(args["items"]),
                     tuple(args["supports"]), rewards)
    level = scn["pob"]["enemy"]["level"]
    preset = enemy_presets.natural(scorer.monsters, scorer.rules, level)
    enemy = cs.EnemyProfile("pob scenario enemy", args["enemy"], ccs.pob_enemy_hit(preset, scorer.rules), 10.0)
    res = scorer.replay.run(cs.Actor(cs.MANA), [cs.Target("target", 10 ** 12)],
                            [cs.HitRequest(0, build.skill, build.skill_level, "target", supports=tuple(build.supports),
                                           enemy=enemy.enemy, part=build.part, character=(build.class_name, build.level),
                                           nodes=nodes, items=tuple(build.items), rewards=rewards)], cs.WINDOW_US)
    score = scorer.score(build, enemy)
    d = None
    if score.status == "scored":
        d = defences(scorer.index, build.class_name, build.level, nodes, build.items, scorer.passives, scorer.gear,
                     build.resistance_penalty, build.rewards, scorer.weapons, scorer.armour, build.conditions,
                     dict(build.counts), (), None, scorer.replay.keystone_index)
    rule = res.rule
    crit = res.hits[0].breakdown if res.result and res.hits else None
    cost = res.timed.bindings[0].amount if res.result else None   # the mana cost the replay pays (Eldritch Battery doubles it)
    return score, d, rule, crit, cost


def compare(scn, score, d, res, crit, cost=None):
    """Fields (name, PoB, engine, ok): cj.compare plus Mana, Spirit, the crit chance and the mana cost of the skill."""
    fields = cj.compare(scn, score, d, res)
    out = res["out"]
    for name in ("Mana", "Spirit"):
        fields.append([name, out.get(name), d[name], out.get(name) == d[name]])
    if "ManaCost" in out and cost is not None:
        fields.append(["ManaCost", out["ManaCost"], cost, out["ManaCost"] == cost])
    hit = res.get("out_mainhand") or out
    if crit is not None and "CritChance" in hit:
        want, got = hit["CritChance"], float(crit.crit_pct)
        fields.append(["CritChance", want, got, abs(want - got) <= 0.011])
    return fields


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
    scorer = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes)
    s = scorer.snapshots
    world = v4.make_world(s["costs"], s["profiles"], s["damage"], s["passives"], s["gear"])
    scenarios = load_scenarios(args.set)
    if args.pob_results:
        saved = json.loads(args.pob_results.read_text(encoding="utf-8"))
        variants, pob = saved["variants"], saved["pob"]
    else:
        variants = variants_for(scenarios)
        pob_in = load_inputs(args.inputs)
        pob = run_pob([pob_input(pob_in[kl.HOST if "legality" in v else tuple(v["key"])], v) for v in variants], args.pob2_mcp, args.pob_root, args.runner)
        if args.save_pob:
            args.save_pob.write_text(json.dumps({"variants": variants, "pob": slim(pob)}, indent=1, sort_keys=True) + "\n",
                                     encoding="utf-8", newline="\n")
    results = {r["name"]: r for r in pob["results"]}
    rows, base_ok = [], {}
    legal_exp = None
    for v in variants:
        key = tuple(v["key"])
        name = f"{key[0]}/{key[1]}/{v['config']}"
        if "legality" in v:
            res = results.get(name)
            if res is None or "error" in res:
                rows.append({"scenario": f"{key[0]}/{key[1]}", "config": v["config"], "fields": [], "status": "pob error",
                             "notes": [(res or {}).get("error", "missing")]})
                continue
            legal_exp = legal_exp or kl.export()
            baseline = results.get(f"{key[0]}/{key[1]}/baseline")
            rows.append(kl.rows_for(v, res["legality"], legal_exp, baseline["legality"] if baseline else None))
            if v["config"] == "baseline":
                base_ok[rows[-1]["scenario"]] = rows[-1]["status"] == "ok"
            continue
        scn = scenarios[key]
        row = {"scenario": f"{key[0]}/{key[1]}", "config": v["config"], "fields": [], "notes": []}
        res = results.get(name)
        if res is None or "error" in res:
            rows.append({**row, "status": "pob error", "notes": [(res or {}).get("error", "missing")]})
            continue
        try:
            score, d, rule, crit, cost = engine_run(scorer, world, scn, v, POB_DEFAULT_REWARDS)
        except (v4.Skip, v4.Unmapped) as exc:
            rows.append({**row, "status": "unmapped", "notes": [str(exc)]})
            continue
        row["rule"] = rule
        if score.status != "scored":
            rows.append({**row, "status": "refused", "notes": list(score.reasons)})
            continue
        # Blood Magic pays the cost in Life (PoB shows ManaCost 0): the engine has no life cost slot (partial line), so not compared.
        paid_in_life = "keystone_blood_magic" in v["keystones"]
        row["fields"] = compare(scn, score, d, res, crit, None if paid_in_life else cost)
        if paid_in_life:
            row["notes"].append("ManaCost not compared: Blood Magic converts the cost to Life, which the engine does not model")
        row.update(dps=((res.get("out_mainhand") or res["out"])["TotalDPS"], float(score.dps)), coverage=float(score.coverage))
        bad = [f for f in row["fields"] if not f[3]]
        row["status"] = "mismatch" if bad else "ok"
        if v["config"] == "baseline":
            base_ok[row["scenario"]] = not bad
        rows.append(row)
    for r in rows:
        cause = ALLOWED.get(f"{r['scenario']}/{r['config']}")
        if cause and r["status"] == "mismatch":
            r["status"], r["notes"] = "allowed:mismatch", r["notes"] + ["cause: " + cause]
    for r in rows:
        if r["config"] != "baseline" and not base_ok.get(r["scenario"], False):
            r["notes"].append("baseline does not match: variant not counted")
            r["status"] = "baseline " + r["status"]
    for r in rows:
        line = f"{r['status']:>18}  {r['scenario']}/{r['config']}"
        if r.get("rule"):
            line += f"  {r['rule']}"
        if r.get("dps"):
            line += f"  dps PoB {r['dps'][0]:.4f} engine {r['dps'][1]:.4f}  coverage {r['coverage']:.3f}"
        print(line)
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
