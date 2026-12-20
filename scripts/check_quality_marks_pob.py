"""Dev-only oracle for opt-in item quality and the Marked enemy state (#305): the engine against PoB 0.26.0 (2e216b1, runs/p12-dev).

PoB is an oracle only. Items are created with `Corrupted` so PoB keeps the quality written in the item text. Rows:

* weapon: a Sinister Quarterstaff (client base 54..90 physical) with a local physical increase and a quality; the weapon physical
  range PoB reports against `combat.modifiers.local_ranges` with quality.
* armour: a Full Plate (armour 270) and an Ancestral Tiara (energy shield 109) with flat and local increase rows and a quality; the
  item defence PoB reports against `combat.defences.item_defences` with the client maximum.
* mark: the seed export (docs/evidence/P09-T01.1/seed) loaded in PoB; its enemy "increased damage taken" row from
  `Skill:WolfPounceMarkPlayer` and the count behind it, against the engine's `Marked` state read from the client stats of that skill.

With --pob-results the PoB side is read from a saved file (no PoB needed); without it PoB runs (--pob2-mcp, --pob-root).
PYTHONPATH `pob2-optimizer;scripts`.
"""
import argparse
import json
import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "docs" / "evidence" / "P09-T01.1" / "seed" / "export-flicker-main.xml"
WEAPON_BASE, WEAPON_ID = "Sinister Quarterstaff", "Metadata/Items/Weapons/TwoHandWeapons/Staves/FourQuarterstaff3Endgame"
WEAPONS = [(0, 0), (0, 20), (25, 0), (25, 20), (100, 20), (25, 10), (25, 7), (40, 13)]  # (local physical increase, quality)
BODY = [([], 0), ([], 20), (["50% increased Armour"], 20), (["+20 to Armour", "50% increased Armour"], 20),
        (["+20 to Armour", "50% increased Armour"], 13)]
HELM = [(["60% increased Energy Shield", "+10 to maximum Energy Shield"], 20), (["60% increased Energy Shield"], 7)]
RAW = ["Rarity: RARE", "Test", "{base}", "Quality: {q}", "LevelReq: 1", "Implicits: 0", "Corrupted"]
EQUIP = ("local it=build.itemsTab it:CreateDisplayItemFromRaw(%s,false) local item=it.displayItem it:AddDisplayItem(true) local s=it.slots[%s] "
         "s:SetSelItemId(item.id) it:PopulateSlots() build.buildFlag=true "
         "build.calcsTab:BuildOutput() return 1")
MARK = ("local env=build.calcsTab.mainEnv local r={rows={}} "
        "for _,t in ipairs(env.enemyDB:Tabulate('INC',nil,'DamageTaken')) do r.rows[#r.rows+1]={t.mod.name,t.value,t.mod.source or ''} end "
        "r.count=env.player.modDB:Sum('BASE',nil,'Multiplier:MinionPresenceCount') "
        "r.limit=env.player.modDB:Sum('BASE',nil,'Multiplier:PredatorsMarkLimit') return r")


def run_pob(mcp, root):
    sys.path.insert(0, str(mcp.resolve()))
    from pob2mcp.engine import Pob2Engine
    e = Pob2Engine(str(root.resolve()))
    e.call("load_build_xml", {"xml": SEED.read_text(encoding="utf-8")})

    def equip(base, slot, q, extra):
        raw = "\n".join(RAW).format(base=base, q=q).split("\n") + list(extra)
        e.eval_lua(EQUIP % (json.dumps("\n".join(raw)), json.dumps(slot)))

    out = {"weapon": [], "armour": []}
    out["mark"] = e.eval_lua(MARK)  # the seed's enemy rows, read before the items below change the build
    for inc, q in WEAPONS:
        equip(WEAPON_BASE, "Weapon 1", q, ["%d%% increased Physical Damage" % inc] if inc else [])
        got = e.eval_lua("local w=build.calcsTab.mainEnv.player.weaponData1 return {w.PhysicalMin,w.PhysicalMax}")
        out["weapon"].append({"increase": inc, "quality": q, "pob": got})
    for base, slot, cases in (("Full Plate", "Body Armour", BODY), ("Ancestral Tiara", "Helmet", HELM)):
        for extra, q in cases:
            equip(base, slot, q, extra)
            got = e.eval_lua("local a=build.calcsTab.mainEnv.player.itemList[%s].armourData return {a.Armour,a.Evasion,a.EnergyShield}"
                             % json.dumps(slot))
            out["armour"].append({"base": base, "extra": extra, "quality": q, "pob": got})
    return out


def engine_side(install, tools, pob):
    from pob2opt.catalog import armour_bases, item_quality, mark_effects
    from pob2opt.catalog.weapons import project_weapons
    from pob2opt.chayula.client import read_tables
    from pob2opt.combat import modifiers, round3
    from pob2opt.combat.defences import item_defences
    from pob2opt.combat.mitigation import Enemy
    from pob2opt.domain.identity import content_hash
    quality_snap = item_quality.capture(install, tools)
    maxima = item_quality.load(quality_snap, content_hash(quality_snap))
    bases = {b["name"]: b for b in armour_bases.capture(install, tools)["bases"]}
    weapon = next(w for w in project_weapons(read_tables(install, tools, damage=True)[3]["tables"]) if w["base_id"] == WEAPON_ID)
    rows = []
    for r in pob["weapon"]:
        item_quality.check(maxima, "weapon", r["quality"])
        block = {"added": {}, "physical_increase": r["increase"], "quality": r["quality"]}
        got = list(modifiers.local_ranges({"physical": (weapon["damage_min"], weapon["damage_max"])}, block)["physical"])
        rows.append({"kind": "weapon", "input": [r["increase"], r["quality"]], "engine": got, "pob": r["pob"], "ok": got == r["pob"]})
    for r in pob["armour"]:
        local = []
        for line in r["extra"]:
            local.append({"name": "Armour" if "Armour" in line else "EnergyShield", "kind": "INC" if "increased" in line else "BASE",
                          "value": int(line.split("%")[0].lstrip("+").split(" ")[0])})
        key = "Armour" if r["base"] == "Full Plate" else "EnergyShield"
        eng = item_defences(bases[r["base"]], local, r["quality"], maxima["armour"])[key]
        pobv = r["pob"][0] if key == "Armour" else r["pob"][2]
        rows.append({"kind": "armour", "input": [r["base"], r["extra"], r["quality"]], "engine": eng, "pob": pobv, "ok": eng == pobv})
    marks_snap = mark_effects.capture(install, tools)
    marks = mark_effects.load(marks_snap, content_hash(marks_snap))
    entry = marks["WolfPounceMarkPlayer"]
    pob_rows = [x for x in pob["mark"]["rows"] if x[2] == "Skill:WolfPounceMarkPlayer"]
    count = int(pob["mark"]["count"])
    taken = round3.take([], {"Hit"}, True, counts={entry["wording"]: count}, states=(("Marked", "WolfPounceMarkPlayer"),)).enemy(
        Enemy(0, (), 0), None, marks).taken_pct
    rows.append({"kind": "mark", "input": {"count": count, "per_enemy": entry["per_enemy"], "cap": entry["cap"]},
                 "engine": float(taken), "pob": pob_rows[0][1] if pob_rows else None,
                 "ok": bool(pob_rows) and Fraction(pob_rows[0][1]) == taken})
    return rows, content_hash(quality_snap), content_hash(marks_snap)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--pob-results", type=Path)
    ap.add_argument("--save-pob", type=Path)
    ap.add_argument("--pob2-mcp", type=Path, default=Path.home() / "PycharmProjects/pob2-mcp")
    ap.add_argument("--pob-root", type=Path)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    save, rep = (args.save_pob.resolve() if args.save_pob else None), (args.json.resolve() if args.json else None)
    pob = json.loads(args.pob_results.read_text(encoding="utf-8")) if args.pob_results else run_pob(args.pob2_mcp, args.pob_root)
    if save:
        save.write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    rows, quality_hash, marks_hash = engine_side(args.install.resolve(), args.tools.resolve(), pob)
    for r in rows:
        print("ok      " if r["ok"] else "MISMATCH", r["kind"], r["input"], "engine", r["engine"], "pob", r["pob"])
    print(f"{sum(r['ok'] for r in rows)}/{len(rows)} ok; item_quality {quality_hash}; mark_effects {marks_hash}")
    if rep:
        rep.write_text(json.dumps({"rows": rows, "item_quality": quality_hash, "mark_effects": marks_hash}, indent=1) + "\n",
                       encoding="utf-8", newline="\n")
    return 0 if all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
