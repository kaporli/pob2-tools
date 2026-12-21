"""Dev-only PoB oracle for the counted conditions of #357.

    python scripts/check_conditions_357_pob.py --install <PoE2 Steam dir> --tools <client tools> \
        --pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> [--save-pob FILE | --pob-results FILE] [--json FILE]

PoB counts "per N of your lowest Attribute", "per 1% Cold Resistance above 75%" and "per N Armour (Evasion, Energy Shield) on Equipped
Helmet / Gloves / Boots / Shield" from the character. Rows:
* items: PoB's ArmourOn / EvasionOn / EnergyShieldOn of a plain item against the client's base defences (`catalog.armour_bases`) by name.
* attributes and resistance: PoB's total of Strength, Dexterity, Intelligence and Cold Resistance with one amulet, then the count of
  "1% increased Damage per N ..." in PoB (the increased Damage total) against the engine's count from PoB's totals (the engine's
  floor of the total over N, the capped resistance above 75).
PoB is a test oracle only and is run through the pob2-mcp engine class, never the MCP server. PoB modifies nothing in the engine.
"""
import argparse
import json
import sys
from pathlib import Path

from pob2opt.catalog import armour_bases
from pob2opt.combat import conditions as cond

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_condition_uptime_pob as base  # noqa: E402  (its build document)

SLOTS = {"Helmet": "Helmet", "Gloves": "Gloves", "Boots": "Boots", "Weapon 2": "Weapon 2"}
ATTRIBUTE_CASES = ((10, 20, 30), (4, 4, 7), (50, 12, 12))  # added Strength, Dexterity, Intelligence
RESIST_CASES = ((125, 0), (140, 0), (130, 15), (150, 20))  # added Cold Resistance (the build has a -50 penalty), added maximum Cold Resistance
COLD_WORDING = "per 1% Cold Resistance above 75%"


def pick_bases(rows):
    """Per slot, the client bases with the highest armour, evasion and energy shield (one each, by name)."""
    names = {}
    counts = {}
    for r in rows:
        counts[r["name"]] = counts.get(r["name"], 0) + 1
    rows = [r for r in rows if counts[r["name"]] == 1]  # a name shared by several bases (unique variants) does not identify one
    for slot, classes in armour_bases.SLOT_CLASSES.items():
        if slot not in SLOTS:
            continue
        pool = [r for r in rows if r["item_class"] in classes and r["item_class"] != "Focus"]
        chosen = []
        for key in ("armour", "evasion", "energy_shield"):
            best = max(pool, key=lambda r: r[key], default=None)
            if best and best[key] > 0 and best["name"] not in chosen:
                chosen.append(best["name"])
        names[slot] = chosen
    return names


def pob_side(pob_root, mcp, bases):
    sys.path.insert(0, mcp)
    from pob2mcp.engine import Pob2Engine
    engine = Pob2Engine(pob_root)
    out = {"items": {}, "attributes": [], "resistance": []}
    engine.eval_lua("main.defaultItemQuality = 0; return 0")  # PoB gives a non-unique item 20 percent quality by default
    for slot, names in bases.items():
        for name in names:
            engine.call("load_build_xml", {"xml": base.DOC.format(nodes=""), "name": f"{slot}-{name}"})
            engine.call("equip_item", {"raw": f"Rarity: RARE\nOracle {name}\n{name}", "slot": slot})
            lua = ("local o = build.calcsTab.mainEnv.player.output; return {armour = o['ArmourOn%s'] or 0, evasion = o['EvasionOn%s'] or 0, "
                   "es = o['EnergyShieldOn%s'] or 0}" % (slot, slot, slot))
            out["items"][f"{slot}|{name}"] = engine.eval_lua(lua)
    for s, d, i in ATTRIBUTE_CASES:
        engine.call("load_build_xml", {"xml": base.DOC.format(nodes=""), "name": f"attr{s}-{d}-{i}"})
        text = chr(10).join(["Rarity: RARE", "Oracle Amulet", "Lapis Amulet", f"+{s} to Strength", f"+{d} to Dexterity", f"+{i} to Intelligence",
                             "1% increased Damage per 5 of your lowest attribute"])
        engine.call("equip_item", {"raw": text, "slot": "Amulet"})
        out["attributes"].append(engine.eval_lua(
            "local e = build.calcsTab.mainEnv; local o = e.player.output; return {str = o.Str, dex = o.Dex, int = o.Int, "
            "lowest = o.LowestAttribute, inc = e.player.modDB:Sum('INC', nil, 'Damage')}"))
    for res, mx in RESIST_CASES:
        engine.call("load_build_xml", {"xml": base.DOC.format(nodes=""), "name": f"res{res}-{mx}"})
        lines = ["Rarity: RARE", "Oracle Amulet", "Lapis Amulet", f"+{res}% to Cold Resistance", "1% increased Damage per 1% cold resistance above 75%"]
        if mx:
            lines.insert(4, f"+{mx}% to maximum Cold Resistance")
        engine.call("equip_item", {"raw": chr(10).join(lines), "slot": "Amulet"})
        out["resistance"].append(engine.eval_lua(
            "local e = build.calcsTab.mainEnv; local o = e.player.output; return {cold = o.ColdResist, over75 = o.ColdResistOver75, "
            "max = o.ColdResistMax, inc = e.player.modDB:Sum('INC', nil, 'Damage')}"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--pob-root")
    ap.add_argument("--mcp")
    ap.add_argument("--save-pob")
    ap.add_argument("--pob-results")
    ap.add_argument("--json")
    args = ap.parse_args(argv)
    rows = armour_bases.capture(args.install.resolve(), args.tools.resolve())["bases"]
    bases = pick_bases(rows)
    if args.pob_results:
        pob = json.loads(Path(args.pob_results).read_text(encoding="utf-8"))
    else:
        pob = pob_side(args.pob_root, args.mcp, bases)
        if args.save_pob:
            Path(args.save_pob).write_text(json.dumps(pob, indent=1, sort_keys=True) + chr(10), encoding="utf-8", newline=chr(10))
    by_name = {r["name"]: r for r in rows}
    out, bad = [], 0
    for key, got in pob["items"].items():
        slot, name = key.split("|")
        row = by_name[name]
        mine = {"armour": row["armour"], "evasion": row["evasion"], "es": row["energy_shield"]}
        ok = all(mine[k] == got[k] for k in mine)
        bad += not ok
        out.append({"row": "item defences", "slot": slot, "base": name, "engine": mine, "pob": got, "agree": ok})
    for got in pob["attributes"]:
        facts = cond.Facts(pools={"LowestAttribute": min(got["str"], got["dex"], got["int"])})
        count = cond.derive(cond.classify("per 5 of your lowest Attribute"), facts, {}, None, 10.0)[2]["count"]
        ok = count == got["inc"] and min(got["str"], got["dex"], got["int"]) == got["lowest"]
        bad += not ok
        out.append({"row": "per 5 of your lowest Attribute", "pob_totals": got, "engine": count, "pob": got["inc"], "agree": ok})
    for got in pob["resistance"]:
        facts = cond.Facts(pools={"ResistAbove75:cold": max(0, got["cold"] - 75)})
        count = cond.derive(cond.classify(COLD_WORDING), facts, {}, None, 10.0)[2]["count"]
        ok = count == got["inc"] and max(0, got["cold"] - 75) == got["over75"]
        bad += not ok
        out.append({"row": COLD_WORDING, "pob_totals": got, "engine": count, "pob": got["inc"], "agree": ok})
    for r in out:
        print(r["row"], r.get("slot", ""), r.get("base", ""), r["engine"], r["pob"], "ok" if r["agree"] else "DIFFERENT")
    print(f"{sum(r['agree'] for r in out)} of {len(out)} rows agree; {bad} unexpected differences")
    if args.json:
        Path(args.json).write_text(json.dumps({"rows": out}, indent=1) + chr(10), encoding="utf-8", newline=chr(10))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
