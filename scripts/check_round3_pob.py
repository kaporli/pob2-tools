"""Dev-only PoB oracle for coverage round 3: engine with the round 3 rules against PoB 0.26.0 (2e216b1) on one-stat variants.

Each variant is a baseline scenario plus one client stat: a passive node that carries it (`nodes`) or a body armour with one client mod
(`mods`, the client's English text with the rolled value as the item line). The engine side is `client_score` built with `round3=True`;
the PoB side is scripts/pob_jewel_runner.lua. PoB is an oracle only. Compared like check_jewels_pob: the hit fields (AverageHit,
AverageDamage, Speed, TotalDPS, HitChance), Life, Armour, Evasion, EnergyShield, resistance totals and maxima (exact) and TotalEHP (1e-9).
A variant is `ok`, `mismatch`, `refused` (the engine refused it) or `pob error`. With --pob-results the PoB side is read from a saved file
(no PoB needed); without it PoB is run (--pob2-mcp, --pob-root).
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import check_client_score as ccs
import check_jewels_pob as J
import check_typed_v4 as v4
from pob2opt.catalog import stat_text
from pob2opt.combat import enemy_presets
from pob2opt.combat.defences import defences
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import client_score as cs
from pob_oracle import POB_DEFAULT_REWARDS

MACE = ("pob", "mace_strike_phys_pct+body")
FIRE = ("pob", "fireball_fire_nodes+body")
RES = ("pob", "fireball_fire_nodes+res+body")  # the fire scenario against an enemy with 40% fire resistance, body armour worn
# name, scenario, stat the variant tests, node ids carrying it or [(mod id, roll)] on the body armour
VARIANTS = (
    ("melee_attack_speed_node", MACE, "melee_attack_speed_+%", {"nodes": "stat"}),
    ("melee_crit_bonus_node", MACE, "melee_weapon_critical_strike_multiplier_+", {"nodes": "stat"}),
    ("gain_as_lightning_mod", MACE, "non_skill_base_all_damage_%_to_gain_as_lightning_with_attacks",
     {"mods": [("HandWrapsAddedLightningDamage1", "max")]}),
    ("gain_as_lightning_spell_mod", FIRE, "non_skill_base_all_damage_%_to_gain_as_lightning_with_attacks",
     {"mods": [("HandWrapsAddedLightningDamage1", "max")]}),
    ("melee_gem_level_mod", MACE, "melee_skill_gem_level_+", {"mods": [("GlobalMeleeSkillGemLevel1", "max")]}),
    ("melee_gem_level_two_mod", MACE, "melee_skill_gem_level_+",
     {"mods": [("CorruptionUpgradeGlobalMeleeSkillGemsLevel1", "max")]}),
    ("max_resist_override_mod", FIRE, "override_maximum_damage_resistance_%",
     {"mods": [("UniqueMaximumResistancesOverride1", "max")]}),
    ("armour_elemental_mod", FIRE, "armour_%_applies_to_fire_cold_lightning_damage",
     {"mods": [("ArmourAppliesToElementalDamage1", "max")]}),
    ("pen_fire_25_mod", RES, "base_reduce_enemy_fire_resistance_%", {"mods": [("CorruptionUpgradeFirePenetration1", "min")]}),
    ("pen_fire_past_zero_mods", RES, "base_reduce_enemy_fire_resistance_%",
     {"mods": [("CorruptionUpgradeFirePenetration1", "max"), ("FirePenetrationUnique__1", "max")]}),
    ("pen_elemental_mod", RES, "reduce_enemy_elemental_resistance_%", {"mods": [("AlloyElementalPenetration1", "max")]}),
    ("pen_cold_on_fire_mod", RES, "base_reduce_enemy_cold_resistance_%", {"mods": [("ColdResistancePenetrationEssence1", "max")]}),
    ("pen_below_zero_mods", RES, "elemental_penetration_can_go_down_to_override",
     {"mods": [("CorruptionUpgradeFirePenetration1", "max"), ("FirePenetrationUnique__1", "max"),
               ("UniqueElementalPenetrationBelowZero1", "max")]}),
    # enemy states: the engine input and PoB's config option (its fixed 20 points of exposure, its 10% increased damage taken)
    ("exposure_fire_20_state", RES, "exposure", {"states": (("Exposure", (("fire", 20),)),), "config": {"conditionEnemyFireExposure": True},
      "pob_lines": ["Inflict Fire Exposure on Hit"]}),
    ("exposure_then_penetration", RES, "exposure",
     {"mods": [("CorruptionUpgradeFirePenetration1", "min")], "states": (("Exposure", (("fire", 20),)),),
      "config": {"conditionEnemyFireExposure": True}, "pob_lines": ["Inflict Fire Exposure on Hit"]}),
    ("exposure_cold_on_fire_spell", RES, "exposure", {"states": (("Exposure", (("cold", 20),)),),
                                                      "config": {"conditionEnemyColdExposure": True},
                                                      "pob_lines": ["Inflict Cold Exposure on Hit"]}),
    ("intimidated_10_state", MACE, "intimidate", {"states": (("Intimidated", 10),), "config": {"conditionEnemyIntimidated": True}}),
    # crit-only penetration: the Zealotry condition is the caller's (engine `conditions`, PoB `player_flags`); without it nothing applies
    ("crit_pen_zealotry_mod", RES, "critical_strikes_penetrates_%_elemental_resistances_while_affected_by_zealotry",
     {"mods": [("ZealotryCriticalStrikesPenetratesElementalResistances", "max")], "conditions": ["while affected by Zealotry"],
      "player_flags": ["AffectedByZealotry"]}),
    ("crit_pen_zealotry_no_condition_mod", RES, "critical_strikes_penetrates_%_elemental_resistances_while_affected_by_zealotry",
     {"mods": [("ZealotryCriticalStrikesPenetratesElementalResistances", "max")]}),
    ("crit_pen_zealotry_and_fire_pen_mods", RES, "critical_strikes_penetrates_%_elemental_resistances_while_affected_by_zealotry",
     {"mods": [("ZealotryCriticalStrikesPenetratesElementalResistances", "max"), ("CorruptionUpgradeFirePenetration1", "min")],
      "conditions": ["while affected by Zealotry"], "player_flags": ["AffectedByZealotry"]}),
    ("intimidated_10_state_spell", RES, "intimidate", {"states": (("Intimidated", 10),), "config": {"conditionEnemyIntimidated": True}}),
    ("armour_elemental_node", FIRE, "armour_%_applies_to_fire_cold_lightning_damage", {"nodes": "stat"}),
)


def with_res_body(table):
    """Adds the `+res+body` scenario (enemy fire resistance and a body armour) to a scenario table."""
    base = table[("pob", "fireball_fire_nodes+res")]
    table[RES] = {**base, "name": RES[1], "items": base["items"] + [J.BODY]}
    return table


def render(entry, value):
    """The client's English line for a stat value: markup removed, {0} and {0:+d} filled."""
    shown = [v for v in entry["variants"] if not {"table_only"} & set(v["modes"])][0]
    text = stat_text.clean(shown["text"])
    return re.sub(r"\{0(?::\+d)?\}", lambda m: (f"+{value}" if "+d" in m.group(0) else str(value)), text)


def nodes_with(scorer, stat):
    """The first three passive nodes (graph id order) whose only stat is `stat`: PoB's tree lacks some client nodes."""
    found = sorted(n["graph_id"] for n in scorer.snapshots["passives"]["nodes"] if [s for s, _ in n["stats"]] == [stat])
    return found[:3]


KEPT = re.compile(r"^(TotalEHP)$")


def slim(pob):
    """J.slim plus TotalEHP."""
    base = J.slim(pob)
    kept = {r["name"]: r.get("out", {}).get("TotalEHP") for r in pob["results"]}
    for r in base["results"]:
        if kept.get(r["name"]) is not None:
            r["out"]["TotalEHP"] = kept[r["name"]]
    return base


def variant_inputs(scorer):
    out = []
    gear_mods = {m["id"]: m for m in scorer.snapshots["gear"]["mods"]}
    for name, key, stat, how in VARIANTS:
        extra_nodes, mods, lines = [], [], []
        if how.get("nodes") == "stat":
            for node in nodes_with(scorer, stat):
                out.append({"name": f"{name}_{node}", "key": key, "stat": stat, "nodes": [node], "mods": [], "lines": []})
            continue
        for mod_id, end in how.get("mods", ()):
            m = gear_mods[mod_id]
            values = [rng[0 if end == "min" else 1] for _, rng in m["stats"]]
            mods.append({"mod_id": mod_id, "values": values})
            lines += [render(scorer.snapshots["gear"]["stat_text"][s]["entry"], v) for (s, _), v in zip(m["stats"], values)]
        out.append({"name": name, "key": key, "stat": stat, "nodes": extra_nodes, "mods": mods, "lines": lines,
                    "states": how.get("states", ()), "config": how.get("config", {}), "pob_lines": how.get("pob_lines", []),
                    "conditions": how.get("conditions", []), "player_flags": how.get("player_flags", [])})
    return [{"name": "baseline", "key": k, "stat": "", "nodes": [], "mods": [], "lines": [], "states": (), "config": {}}
            for k in sorted({v["key"] for v in out})] + out


def pob_input(scn, v):
    items = [dict(i) for i in scn["items"]]
    for it in items:
        if it["slot"] == "Body Armour" and (v["lines"] or v.get("pob_lines")):
            it["text"] = it["text"] + "\n" + "\n".join(v["lines"] + v.get("pob_lines", []))
    return {"name": f"{v['key'][1]}/{v['name']}", "class": scn["class"], "level": scn["level"], "skill": scn["skill"],
            "gem_id": scn.get("gem_id"), "skill_level": scn["skill_level"], "nodes": list(scn["nodes"]) + v["nodes"],
            "items": [{"text": i["text"]} for i in items], "supports": scn["supports"], "config": {**scn["config"], **v.get("config", {})},
            "player_flags": v.get("player_flags", [])}


def engine_run(scorer, world, scn, v):
    args, _ = v4.build_scenario(world, scn, {})
    items = [dict(i) for i in args["items"]]
    for it in items:
        if it["slot"] == "Body Armour":
            it["mods"] = list(it["mods"]) + v["mods"]
    nodes = tuple(args["nodes"]) + tuple(v["nodes"])
    states = tuple(tuple(tuple(x) if isinstance(x, list) else x for x in s) if isinstance(s, (list, tuple)) else s
                   for s in v.get("states", ()))
    states = tuple((s[0], tuple(tuple(p) for p in s[1])) + tuple(s[2:]) if s[0] == "Exposure" else s for s in states)
    build = cs.Build(scn["class"], scn["level"], args["skill"], args["level"], nodes, tuple(items), tuple(args["supports"]),
                     POB_DEFAULT_REWARDS, enemy_states=states, conditions=frozenset(v.get("conditions", ())))
    preset = enemy_presets.natural(scorer.monsters, scorer.rules, scn["pob"]["enemy"]["level"])
    enemy = cs.EnemyProfile("pob scenario enemy", args["enemy"], ccs.pob_enemy_hit(preset, scorer.rules), 10.0)
    score = scorer.score(build, enemy)
    d = None
    if score.status == "scored":
        d = defences(scorer.index, build.class_name, build.level, nodes, build.items, scorer.passives, scorer.gear,
                     build.resistance_penalty, build.rewards, scorer.weapons, scorer.armour, build.conditions, dict(build.counts),
                     (), None, None, True)
    return score, d


def compare(scn, score, d, res):
    out = res["out"]
    hit = res.get("out_mainhand") or out
    fields = [list(f) for f in ccs.fields(scn, hit, out, score)]
    pairs = [("Life", out.get("Life"), d["Life"]), ("Armour", out.get("Armour"), d["Armour"]),
             ("Evasion", out.get("Evasion"), d["Evasion"]), ("EnergyShield", out.get("EnergyShield"), d["EnergyShield"])]
    for r in J.RES:
        pairs += [(f"{r}ResistTotal", out.get(f"{r}ResistTotal"), d["resistances"][r]["total"]),
                  (f"{r}ResistMax", res["resist_max"][r], d["resistances"][r]["max"])]
    return fields + [[n, a, b, a == b] for n, a, b in pairs]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    for key in cs.PIN_KEYS:
        ap.add_argument("--" + key.replace("_", "-") + "-hash", required=True)
    ap.add_argument("--set", action="append", nargs=3, metavar=("NAME", "HITS", "DEFENCES"), required=True)
    ap.add_argument("--inputs", action="append", nargs=2, metavar=("NAME", "SCENARIOS_IN"), required=True)
    ap.add_argument("--pob-results", type=Path)
    ap.add_argument("--save-pob", type=Path)
    ap.add_argument("--pob2-mcp", type=Path, default=Path.home() / "PycharmProjects/pob2-mcp")
    ap.add_argument("--pob-root", type=Path)
    ap.add_argument("--runner", type=Path, default=Path(__file__).with_name("pob_jewel_runner.lua"))
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    args.inputs = [(n, str(Path(p).resolve())) for n, p in args.inputs]
    for name in ("save_pob", "json", "pob_results", "pob_root", "pob2_mcp", "runner"):
        if getattr(args, name):
            setattr(args, name, getattr(args, name).resolve())
    args.set = [(n, str(Path(h).resolve()), str(Path(d).resolve()) if d != "-" else d) for n, h, d in args.set]
    hashes = {k: getattr(args, k + "_hash") for k in cs.PIN_KEYS}
    scorer = cs.from_client(args.install.resolve(), args.tools.resolve(), hashes, round3=True)
    s = scorer.snapshots
    world = v4.make_world(s["costs"], s["profiles"], s["damage"], s["passives"], s["gear"])
    scenarios = with_res_body(J.load_scenarios(args.set))
    if args.pob_results:
        saved = json.loads(args.pob_results.read_text(encoding="utf-8"))
        variants = [{**v, "key": tuple(v["key"])} for v in saved["variants"]]
        pob = saved["pob"]
    else:
        variants = variant_inputs(scorer)
        pob_in = with_res_body(J.load_inputs(args.inputs))
        pob = slim(J.run_pob([pob_input(pob_in[v["key"]], v) for v in variants], args.pob2_mcp, args.pob_root, args.runner))
        if args.save_pob:
            args.save_pob.write_text(json.dumps({"variants": [{**v, "key": list(v["key"])} for v in variants], "pob": pob},
                                                indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    results = {r["name"]: r for r in pob["results"]}
    rows, base_ok = [], {}
    for v in variants:
        scn = scenarios[v["key"]]
        label = f"{v['key'][1]}/{v['name']}"
        row = {"scenario": v["key"][1], "variant": v["name"], "stat": v["stat"], "fields": [], "notes": []}
        res = results.get(label)
        if res is not None and "no node" in res.get("error", ""):
            rows.append({**row, "status": "node not in PoB tree", "notes": [res["error"].split(": ")[-1]]})
            continue
        if res is None or "error" in res:
            rows.append({**row, "status": "pob error", "notes": [(res or {}).get("error", "missing")]})
            continue
        score, d = engine_run(scorer, world, scn, v)
        if score.status != "scored":
            rows.append({**row, "status": "refused", "notes": list(score.reasons)})
            continue
        row["fields"] = compare(scn, score, d, res)
        row["rule"] = score.rule
        row["coverage"] = float(score.coverage)
        bad = [f for f in row["fields"] if not f[3]]
        row["status"] = "mismatch" if bad else "ok"
        if v["name"] == "baseline":
            base_ok[row["scenario"]] = not bad
        rows.append(row)
    for r in rows:
        if r["variant"] != "baseline" and not base_ok.get(r["scenario"], False):
            r["notes"].append("baseline does not match: variant not counted")
            r["status"] = "baseline " + r["status"]
    for r in rows:
        print(f"{r['status']:>18}  {r['scenario']}/{r['variant']}")
        for n in r["notes"]:
            print(f"{'':>20}note: {n}")
        for f in r["fields"]:
            if not f[3]:
                print(f"{'':>20}{f[0]}: PoB {f[1]} engine {f[2]}")
    print(dict(Counter(r["status"] for r in rows)))
    print("records", content_hash([[r["scenario"], r["variant"], r["status"], r["fields"]] for r in rows]))
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    return 1 if any(r["status"] in ("refused", "pob error") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
