"""Audit combat.defences against PoB 0.26.0 (2e216b1). See docs/specs/defences.md.

1. Naked characters: every row of --class-stats (runs/base-excerpt/class_stats.json) equals defences() with no
   nodes and no items for Life, Mana, EnergyShield, Str, Dex, Int, Evasion, Armour and Spirit. Exact.
2. --pob-defences (runs/defence-excerpt/pob_def_raw.json) with --scenarios (scenarios_in.json): per scenario,
   nodes by graph id and items by mod id and PoB's rolled values (as check_typed_v4), then Life, Mana, EnergyShield,
   Spirit, Armour, Evasion, Str, Dex, Int and, per element and chaos, Resist, ResistOverCap and ResistTotal
   equal PoB's, exactly. A weapon is a placeholder base: no defence depends on which weapon base it is, so no
   weapon is "unmapped" here. Item quality is not an input to these fields, so quality scenarios run too.
   A failure prints the sources that were applied, ignored, refused and partial.
Any mismatch, refusal or unmapped scenario not named in --allow fails the run (PoB-version drift only).

Input is the client (--install, --tools, the three hashes) or the excerpts (--passives-excerpt, --gear-excerpt;
the class index is then built from --class-stats, which is a stand-in: no unarmed weapon, base life and mana 16 and 30).
"""
import argparse
import json
from collections import Counter
from pathlib import Path

import check_gear
import check_passives
import check_typed_v4 as v4
from pob2opt.catalog import class_base, gear, passives
from pob2opt.combat.defences import RESISTS, defences
from pob2opt.domain.identity import content_hash

NAKED = ("Life", "Mana", "EnergyShield", "Str", "Dex", "Int", "Evasion", "Armour", "Spirit")
POOLS = ("Life", "Mana", "EnergyShield", "Spirit", "Armour", "Evasion")
PROBE = "probe"  # placeholder weapon base


def flat(result):
    """The engine result in PoB's output names."""
    out = {k: result[k] for k in POOLS}
    out.update(result["attributes"])
    for name, r in result["resistances"].items():
        out.update({f"{name}Resist": r["capped"], f"{name}ResistOverCap": r["overcap"],
                    f"{name}ResistTotal": r["total"]})
    return out


def excerpt_class_index(rows):
    """Class rows standing in for the client Characters table, from naked PoB rows (levels share attributes)."""
    index = {}
    for r in rows:
        index.setdefault(r["class"], {
            "id": r["class"], "name": r["class"], "integer_id": r["class_id"], "base_life": 16, "base_mana": 30,
            "strength": r["Str"], "dexterity": r["Dex"], "intelligence": r["Int"],
            "unarmed_min": 0, "unarmed_max": 0, "unarmed_speed": 0})
    return index


def naked_failures(index, rows):
    out = []
    for r in rows:
        if r["class"] not in index:
            out.append(f"{r['class']}: not in the class index")
            continue
        mine = flat(defences(index, r["class"], r["level"], (), (), {}, {}))
        out += [f"{r['class']} level {r['level']} {k}: PoB {r[k]} engine {mine[k]}" for k in NAKED if r[k] != mine[k]]
    return out


def build(scn, pas, mods):
    """Engine inputs for a scenario: (nodes, items) or raise v4.Unmapped."""
    for n in scn["nodes"]:
        if n not in pas:
            raise v4.Unmapped(f"passive node {n} is not in the client snapshot")
    items = []
    for it in scn["items"]:
        try:
            m = [{"mod_id": x["id"], "values": v4.roll_values(mods[x["id"]], x["values"])} for x in it["mods"]]
        except KeyError as exc:
            raise v4.Unmapped(f"unknown client mod {exc}") from None
        items.append({"slot": it["slot"], "base_id": PROBE if it["slot"] in gear.WEAPON_SLOTS else it["base"],
                      "mods": m})
    return tuple(scn["nodes"]), tuple(items)


def compare(index, pas, mods, scn, pob, not_reported=()):
    """{"name", "status", "fields", "notes", "evidence"} for one scenario."""
    out = {"name": scn["name"], "fields": [], "notes": [], "evidence": []}
    if "error" in pob:
        return {**out, "status": "skipped", "notes": ["PoB run failed: " + pob["error"]]}
    try:
        nodes, items = build(scn, pas, mods)
        got = defences(index, scn["class"], scn["level"], nodes, items, pas, mods, weapons=[{"base_id": PROBE}])
    except v4.Unmapped as exc:
        return {**out, "status": "unmapped", "notes": [str(exc)]}
    except ValueError as exc:
        return {**out, "status": "refused", "notes": [str(exc)]}
    mine = flat(got)
    # A field PoB does not report fails unless it is listed in not_reported.
    out["fields"] = [(k, pob["out"].get(k), mine[k], k in pob["out"] and pob["out"][k] == mine[k])
                     for k in mine if k in pob["out"] or k not in not_reported]
    out["status"] = "ok" if all(f[3] for f in out["fields"]) else "mismatch"
    if out["status"] != "ok":
        out["evidence"] = [f"{k}: {got[k]}" for k in ("applied", "ignored", "refused", "partial")]
    return out


def report(results):
    counts = Counter(r["status"] for r in results)
    for r in results:
        print(f"{r['status']:>18}  {r['name']}")
        for n in r["notes"]:
            print(f"{'':>20}note: {n}")
        for name, pob, mine, ok in r["fields"]:
            if not ok:
                print(f"{'':>20}{name}: PoB {pob} engine {mine}")
        for e in r["evidence"]:
            print(f"{'':>20}{e}")
    print({"pob": dict(counts)})


def run(index, pas, mods, class_rows, scenarios, pob, allow, not_reported=()):
    """Returns (failures, results)."""
    failures = naked_failures(index, class_rows)
    by_name = {r["name"]: r for r in pob["results"]}
    results = []
    for scn in scenarios["scenarios"]:
        r = compare(index, pas, mods, scn, by_name[scn["name"]], not_reported) if scn["name"] in by_name else \
            {"name": scn["name"], "status": "unmapped", "fields": [], "notes": ["no PoB result"], "evidence": []}
        if r["status"] in ("mismatch", "refused", "unmapped") and r["name"] in allow:
            r["status"] = "allowed:" + r["status"]
        results.append(r)
    failures += [f"scenario {r['name']}: {r['status']}" for r in results
                 if r["status"] in ("mismatch", "refused", "unmapped")]
    return failures, results


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path)
    ap.add_argument("--tools", type=Path)
    for key in ("class-base", "passives", "gear"):
        ap.add_argument("--" + key + "-hash")
    ap.add_argument("--passives-excerpt", type=Path, help="passives.json instead of the client")
    ap.add_argument("--gear-excerpt", type=Path, help="mods.json instead of the client")
    ap.add_argument("--class-stats", type=Path, required=True)
    ap.add_argument("--pob-defences", type=Path)
    ap.add_argument("--scenarios", type=Path)
    ap.add_argument("--allow", action="append", help="comma list of scenario names classed as PoB drift")
    ap.add_argument("--not-reported", help="comma list of output fields PoB does not report (else a failure)")
    args = ap.parse_args(argv)
    rows = json.loads(args.class_stats.read_text(encoding="utf-8"))["rows"]
    if args.passives_excerpt and args.gear_excerpt:
        index = excerpt_class_index(rows)
        pas = passives.project_passives(check_passives.excerpt_tables(args.passives_excerpt))
        mods = gear.project_item_mods(check_gear.excerpt_tables(args.gear_excerpt))
        print("excerpts (no client build)")
    elif args.install and args.tools and args.class_base_hash and args.passives_hash and args.gear_hash:
        snapshot = class_base.capture(args.install.resolve(), args.tools.resolve())
        index = class_base.load(snapshot, args.class_base_hash)
        pas = passives.load(passives.capture(args.install.resolve(), args.tools.resolve()), args.passives_hash)
        mods = gear.load(gear.capture(args.install.resolve(), args.tools.resolve()), args.gear_hash)
        print("steam build", snapshot["sources"]["steam_build"])
    else:
        ap.error("give the excerpts, or --install, --tools and the three hashes")
    allow = {n for chunk in args.allow or [] for n in chunk.split(",") if n}
    scenarios = pob = {"scenarios": [], "results": []}
    if args.pob_defences and args.scenarios:
        scenarios = json.loads(args.scenarios.read_text(encoding="utf-8"))
        pob = json.loads(args.pob_defences.read_text(encoding="utf-8"))
    failures, results = run(index, pas, mods, rows, scenarios, pob, allow,
                            set((args.not_reported or "").split(",")) - {""})
    print(len(rows), "naked rows", sorted(index))
    report(results)
    print("records", content_hash([[r["name"], r["status"], r["fields"], r["notes"]] for r in results]))
    if failures:
        raise SystemExit("defence audit failed:\n" + "\n".join(failures))


if __name__ == "__main__":
    main()
