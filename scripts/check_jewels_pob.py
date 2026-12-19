"""Dev-only PoB oracle for jewels (#247): each scenario scored with and without jewels in allocated sockets, engine against PoB.

The engine side is `evaluation.client_score` on the client snapshots (jewels from `catalog.jewels/1`). The PoB side is PoB 0.26.0
(2e216b1) run headless with scripts/pob_jewel_runner.lua: the same scenario, the jewel as an item in the socket. PoB is an oracle here
only: its ModJewel.lua gives the line text of each jewel mod (so PoB parses what the client mod says); the engine reads the client.

Compared per variant: the hit fields of check_client_score.fields (AverageHit, AverageDamage, Speed, TotalDPS, HitChance within the
rounding bounds of PoB's integer hit ends) and the defences (Life, Armour, Evasion, EnergyShield, resistance totals and maxima, exact).
A variant is `ok`, `mismatch` (with each differing field), or `refused` (the engine refused it). The jewel-less baseline of a scenario must be
ok for its variants to count. With --pob-results the PoB side is read from a saved file; without, PoB is run (needs --pob2-mcp, --pob-root).
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import check_client_score as ccs
import check_typed_v4 as v4
from pob_oracle import POB_DEFAULT_REWARDS
from pob2opt.catalog import jewels as jewel_catalog
from pob2opt.combat import enemy_presets
from pob2opt.combat.defences import defences
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs

ITEM_LEVEL = 80
SCENARIOS = (("pob", "mace_strike_phys_pct"), ("pob", "bow_shot_aspd_crit"), ("pob", "fireball_fire_nodes"),
             ("pob", "spark_lightning_nodes"), ("pob", "firebolt_crit_nodes"), ("lexicon", "mixed_01"),
             ("lexicon", "mixed_04"), ("lexicon", "def_resists"), ("pob", "mace_strike_phys_pct+body"),
             ("pob", "fireball_fire_nodes+body"), ("pob", "fireball_fire_nodes+res"))
# Scenarios also run with a body armour worn (`<name>+body`), so armour, evasion and energy shield jewels have a base to scale.
WITH_BODY = (("pob", "mace_strike_phys_pct"), ("pob", "fireball_fire_nodes"))
BODY = {"slot": "Body Armour", "base": "Golden Mantle", "quality": 0, "mods": [],
        "text": "\n".join(["Rarity: Rare", "Parity Golden Mantle", "Golden Mantle", "Quality: 0", "Item Level: 60",
                            "Implicits: 0"])}
# The scenario against an enemy with fire resistance (`<name>+res`): penetration shows only above 0 resistance.
WITH_RES = (("pob", "fireball_fire_nodes"),)
ENEMY_FIRE_RES = 40
SOCKETS = (26725, 36634)
# Variants that differ from PoB with a known cause (the status becomes `allowed:mismatch`).
ALLOWED = {"pob/fireball_fire_nodes+res/refused_penetration":
           "Damage Penetrates Fire Resistance has no row (refused, listed, counted against coverage): the engine ignores it"}
# name, applies to ("attack", "spell", "any"), jewels: [(rarity, [(client mod id, roll: "min" or "max")])]
CONFIGS = (
    ("attack_damage_speed", "attack", [("Rare", [("JewelAttackDamage", "max"), ("JewelAttackSpeed", "max")])]),
    ("physical_melee_damage", "attack", [("Rare", [("JewelPhysicalDamage", "min"), ("JewelAttackDamage", "max"),
                                                   ("JewelMeleeDamage", "max")])]),
    ("crit_accuracy", "attack", [("Rare", [("JewelCriticalDamage", "max"), ("JewelAccuracy", "min")])]),
    ("elemental_damage", "any", [("Rare", [("JewelElementalDamage", "max"), ("JewelFireDamage", "min")])]),
    ("spell_damage_cast_speed", "spell", [("Rare", [("JewelSpellDamage", "max"), ("JewelCastSpeed", "max"),
                                                    ("JewelCriticalDamage", "min")])]),
    ("armour_max_fire_res", "any", [("Rare", [("JewelArmour", "max"), ("JewelMaximumFireResistance", "max")])]),
    ("evasion_max_lightning_res", "any", [("Rare", [("JewelEvasion", "min"), ("JewelMaximumLightningResistance", "max")])]),
    ("energy_shield_max_cold_res", "any", [("Rare", [("JewelEnergyShield", "max"), ("JewelMaximumColdResistance", "max")])]),
    ("magic_prefix_suffix", "attack", [("Magic", [("JewelAttackDamage", "max"), ("JewelAttackSpeed", "min")])]),
    ("two_jewels", "any", [("Rare", [("JewelElementalDamage", "min"), ("JewelAccuracy", "max")]),
                           ("Magic", [("JewelArmour", "min"), ("JewelCriticalDamage", "max")])]),
    ("refused_penetration", "any", [("Rare", [("JewelFirePenetration", "max"), ("JewelElementalDamage", "max")])]),
)
HIT_KINDS = {"attack": ("attack",), "spell": ("spell",)}


def pob_mod_lines(pob_root):
    """{mod id: (type, affix, [line templates])} from PoB's ModJewel.lua (oracle input: the text PoB parses)."""
    text = (Path(pob_root) / "src/Data/ModJewel.lua").read_text(encoding="utf-8")
    out = {}
    for m in re.finditer(r'\["(\w+)"\] = \{ type = "(\w+)", affix = "([^"]*)", ((?:"[^"]*", )+)statOrder', text):
        out[m.group(1)] = (m.group(2), m.group(3), re.findall(r'"([^"]*)"', m.group(4)))
    return out


def roll(index, mod_id, end):
    """Values of one client mod rolled at its minimum or maximum."""
    return [rng[0 if end == "min" else 1] for _, rng in index[mod_id]["stats"]]


def line_text(template, values):
    it = iter(values)
    return re.sub(r"\(-?[\d.]+--?[\d.]+\)", lambda _: str(next(it)), template)


def jewel_from(index, lines, rarity, mods, node):
    """(engine jewel, PoB item text) for a jewel config on a base that can roll every mod."""
    base = next(b for b in sorted(index.bases.values(), key=lambda b: b["id"])
                if not jewel_catalog.base_refusal(b)
                and all(not jewel_catalog.mod_refusal(index, b, index[m]) for m, _ in mods))
    engine_mods = [{"mod_id": m, "values": roll(index, m, end)} for m, end in mods]
    texts = [line_text(lines[m][2][0], roll(index, m, end)) for m, end in mods]
    if rarity == "Magic":
        prefix = next((lines[m][1] for m, _ in mods if index[m]["generation"] == "PREFIX"), "")
        suffix = next((lines[m][1] for m, _ in mods if index[m]["generation"] == "SUFFIX"), "")
        header = [f"Rarity: Magic", f"{prefix} {base['name']} {suffix}".replace("  ", " ").strip()]
    else:
        header = ["Rarity: Rare", "Oracle Jewel", base["name"]]
    text = "\n".join(header + [f"Item Level: {ITEM_LEVEL}", "Implicits: 0"] + texts)
    return {"node": node, "base_id": base["id"], "rarity": rarity, "mods": engine_mods}, text


def _with_body(out):
    for key in WITH_BODY:
        out[(key[0], key[1] + "+body")] = {**out[key], "name": key[1] + "+body", "items": out[key]["items"] + [BODY]}
    for key in WITH_RES:
        scn = out[key]
        extra = {"config": {**scn["config"], "enemyFireResist": ENEMY_FIRE_RES}}
        if "pob" in scn:  # the hits file: the engine reads the enemy from here
            extra["pob"] = {**scn["pob"], "enemy": {**scn["pob"]["enemy"], "FireResist": ENEMY_FIRE_RES}}
        out[(key[0], key[1] + "+res")] = {**scn, "name": key[1] + "+res", **extra}
    return out


def load_scenarios(sets):
    out = {}
    for name, path, _ in sets:
        for scn in json.loads(Path(path).read_text(encoding="utf-8"))["scenarios"]:
            out[(name, scn["name"])] = scn
    return _with_body(out)


def load_inputs(inputs):
    """{(set, name): PoB scenario input} from the scenarios_in files (they carry the gem id PoB needs)."""
    return _with_body({(name, scn["name"]): scn for name, path in inputs
                       for scn in json.loads(Path(path).read_text(encoding="utf-8"))["scenarios"]})


def variants_for(scorer, scenarios, lines):
    """The variants: [{key, scenario, config, build, pob input}]; a baseline (no jewels) per scenario comes first."""
    index = scorer.replay.jewel_index
    out = []
    for key in SCENARIOS:
        scn = scenarios[key]
        attack = scn["pob"]["kind"] == "attack"
        out.append({"key": key, "config": "baseline", "jewels": []})
        for cname, kind, jewels in CONFIGS:
            if kind != "any" and (kind == "attack") != attack:
                continue
            placed = []
            for n, (rarity, mods) in enumerate(jewels):
                placed.append(jewel_from(index, lines, rarity, mods, SOCKETS[n]))
            out.append({"key": key, "config": cname, "jewels": placed})
    return out


def pob_input(scn, variant):
    """The PoB variant: the scenario from its scenarios_in entry, the jewels as item text."""
    return {"name": f"{variant['key'][0]}/{variant['key'][1]}/{variant['config']}", "class": scn["class"],
            "level": scn["level"], "skill": scn["skill"], "gem_id": scn.get("gem_id"), "skill_level": scn["skill_level"],
            "nodes": scn["nodes"], "items": [{"text": i["text"]} for i in scn["items"]], "supports": scn["supports"],
            "config": scn["config"], "jewels": [{"node": j["node"], "text": t} for j, t in variant["jewels"]]}


def run_pob(inputs, pob2_mcp, pob_root, runner):
    sys.path.insert(0, str(pob2_mcp))
    from pob2mcp.engine import Pob2Engine
    import tempfile
    engine = Pob2Engine(str(pob_root))
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp, "in.json"), Path(tmp, "out.json")
        src.write_text(json.dumps({"variants": inputs}), encoding="utf-8")
        engine.eval_lua(f'JEWEL_IN="{src.as_posix()}" JEWEL_OUT="{dst.as_posix()}" dofile("{Path(runner).resolve().as_posix()}")')
        return json.loads(dst.read_text(encoding="utf-8"))


_KEPT = re.compile(r"^(AverageHit|AverageDamage|Speed|TotalDPS|HitChance|AccuracyHitChance|CritMultiplier|CritChance|Life|Armour|"
                   r"Evasion|EnergyShield|(Fire|Cold|Lightning|Chaos)ResistTotal|\w+StoredHitMax)$")


def slim(pob):
    """The PoB results without the outputs the comparison does not read (the saved file stays small)."""
    keep = lambda out: {k: v for k, v in out.items() if _KEPT.match(k)}
    results = [{**r, **{k: keep(r[k]) for k in ("out", "out_mainhand") if k in r}} for r in pob["results"]]
    return {**pob, "results": results}


def engine_run(scorer, world, scn, variant, rewards):
    args, notes = v4.build_scenario(world, scn, {})
    jewels = tuple(j for j, _ in variant["jewels"])
    nodes = tuple(args["nodes"]) + tuple(j["node"] for j in jewels)
    build = cs.Build(scn["class"], scn["level"], args["skill"], args["level"], nodes, tuple(args["items"]),
                     tuple(args["supports"]), rewards, jewels=jewels)
    level = scn["pob"]["enemy"]["level"]
    preset = enemy_presets.natural(scorer.monsters, scorer.rules, level)
    enemy = cs.EnemyProfile("pob scenario enemy", args["enemy"], ccs.pob_enemy_hit(preset, scorer.rules), 10.0)
    score = scorer.score(build, enemy)
    d = None
    if score.status == "scored":
        d = defences(scorer.index, build.class_name, build.level, nodes, build.items, scorer.passives, scorer.gear,
                     build.resistance_penalty, build.rewards, scorer.weapons, scorer.armour, build.conditions,
                     dict(build.counts), jewels, scorer.replay.jewel_index)
    return score, d


RES = ("Fire", "Cold", "Lightning", "Chaos")


def compare(scn, score, d, res):
    """Fields (name, PoB, engine, ok): the hit fields of check_client_score and the defences, exact."""
    out = res["out"]
    hit = res.get("out_mainhand") or out  # an attack's per-hit values are in MainHand
    fields = [list(f) for f in ccs.fields(scn, hit, None, score)]
    pairs = [("Life", out.get("Life"), d["Life"]), ("Armour", out.get("Armour"), d["Armour"]),
             ("Evasion", out.get("Evasion"), d["Evasion"]), ("EnergyShield", out.get("EnergyShield"), d["EnergyShield"])]
    for r in RES:
        pairs += [(f"{r}ResistTotal", out.get(f"{r}ResistTotal"), d["resistances"][r]["total"]),
                  (f"{r}ResistMax", res["resist_max"][r], d["resistances"][r]["max"])]
    fields += [[n, a, b, a == b] for n, a, b in pairs]
    return fields


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    for key in cs.PIN_KEYS + ("jewels",):
        ap.add_argument("--" + key.replace("_", "-") + "-hash", required=True)
    ap.add_argument("--set", action="append", nargs=3, metavar=("NAME", "HITS", "DEFENCES"), required=True)
    ap.add_argument("--inputs", action="append", nargs=2, metavar=("NAME", "SCENARIOS_IN"), required=True,
                    help="the scenarios_in file of a set (PoB input: gem ids and item text)")
    ap.add_argument("--pob-results", type=Path, help="saved PoB side (inputs and results); without it PoB is run")
    ap.add_argument("--save-pob", type=Path, help="write the PoB inputs and results here")
    ap.add_argument("--pob2-mcp", type=Path, default=Path.home() / "PycharmProjects/pob2-mcp")
    ap.add_argument("--pob-root", type=Path, help="PoB 0.26.0 checkout at 2e216b1")
    ap.add_argument("--runner", type=Path, default=Path(__file__).with_name("pob_jewel_runner.lua"))
    ap.add_argument("--json", type=Path, help="write the rows here")
    args = ap.parse_args(argv)
    # The PoB engine changes the working directory: take every path first.
    args.inputs = [(n, str(Path(p).resolve())) for n, p in args.inputs]
    for name in ("save_pob", "json", "pob_results", "pob_root", "pob2_mcp", "runner"):
        if getattr(args, name):
            setattr(args, name, getattr(args, name).resolve())
    args.set = [(n, str(Path(h).resolve()), str(Path(d).resolve()) if d != "-" else d) for n, h, d in args.set]
    hashes = {k: getattr(args, k + "_hash") for k in cs.PIN_KEYS + ("jewels",)}
    scorer = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes)
    s = scorer.snapshots
    world = v4.make_world(s["costs"], s["profiles"], s["damage"], s["passives"], s["gear"])
    scenarios = load_scenarios(args.set)
    if args.pob_results:
        saved = json.loads(args.pob_results.read_text(encoding="utf-8"))
        lines = None
    else:
        lines = pob_mod_lines(args.pob_root)
    # The saved file holds the engine jewels too, so a replay needs neither PoB nor its data.
    if args.pob_results:
        variants = [{**v, "jewels": [(j, t) for j, t in v["jewels"]]} for v in saved["variants"]]
        pob = saved["pob"]
    else:
        variants = variants_for(scorer, scenarios, lines)
        pob_in = load_inputs(args.inputs)
        inputs = [pob_input(pob_in[v["key"]], v) for v in variants]
        pob = run_pob(inputs, args.pob2_mcp, args.pob_root, args.runner)
        if args.save_pob:
            args.save_pob.write_text(json.dumps({"variants": [{**v, "key": list(v["key"])} for v in variants], "pob": slim(pob)},
                                                indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    for v in variants:
        v["key"] = tuple(v["key"])
    results = {r["name"]: r for r in pob["results"]}
    nodes = scorer.replay.jewel_index.sockets
    tree = {g for g, s in nodes.items() if not (s["anointment_only"] or s["sinister"])}
    pob_sockets = set(pob["sockets"])
    print(f"jewel sockets: client {len(nodes)} flagged, {len(tree)} tree sockets (not sinister or anointment-only); PoB tree {len(pob_sockets)}")
    print(f"  client tree sockets PoB lacks {sorted(tree - pob_sockets)}; PoB sockets that are client sinister or "
          f"anointment-only {sorted(pob_sockets & (set(nodes) - tree))}; PoB sockets the client does not flag {sorted(pob_sockets - set(nodes))}")
    rewards = POB_DEFAULT_REWARDS
    rows, base_ok = [], {}
    for v in variants:
        scn = scenarios[v["key"]]
        name = f"{v['key'][0]}/{v['key'][1]}/{v['config']}"
        row = {"scenario": f"{v['key'][0]}/{v['key'][1]}", "config": v["config"], "fields": [], "notes": []}
        res = results.get(name)
        if res is None or "error" in res:
            rows.append({**row, "status": "pob error", "notes": [(res or {}).get("error", "missing")]})
            continue
        row["pob_mods"] = [j["mods"] for j in res["jewels"]]
        try:
            score, d = engine_run(scorer, world, scn, v, rewards)
        except (v4.Skip, v4.Unmapped) as exc:
            rows.append({**row, "status": "unmapped", "notes": [str(exc)]})
            continue
        if score.status != "scored":
            rows.append({**row, "status": "refused", "notes": list(score.reasons)})
            continue
        row["fields"] = compare(scn, score, d, res)
        row.update(dps=((res.get("out_mainhand") or res["out"])["TotalDPS"], float(score.dps)), coverage=float(score.coverage),
                   unread=len(score.refused) + len(score.partial))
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
            r["notes"].append("baseline without jewels does not match: variant not counted")
            r["status"] = "baseline " + r["status"]
    for r in rows:
        line = f"{r['status']:>18}  {r['scenario']}/{r['config']}"
        if r.get("dps"):
            line += f"  dps PoB {r['dps'][0]:.4f} engine {r['dps'][1]:.4f}  coverage {r['coverage']:.3f}"
        print(line)
        for n in r["notes"]:
            print(f"{'':>20}note: {n}")
        for f in r["fields"]:
            if not f[3]:
                print(f"{'':>20}{f[0]}: PoB {f[1]} engine {f[2]}")
    print(dict(Counter(r["status"] for r in rows)))
    print("records", content_hash([[r["scenario"], r["config"], r["status"], r["fields"]] for r in rows]))
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    return 1 if any(r["status"] in ("refused", "unmapped", "pob error") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
