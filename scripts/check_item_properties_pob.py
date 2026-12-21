"""Dev-only oracle for item properties (#352): the engine against PoB 0.26.0 (2e216b1, runs/p12-dev).

    python scripts/check_item_properties_pob.py --snapshot itemprops.json --socketables socketables.json \
        [--pob-root <PoB checkout> --mcp <pob2-mcp checkout> --save-pob FILE | --pob-results FILE] [--json FILE]

PoB side: an item is built from text and worn (`Pob2Engine`, never the MCP server; absolute paths, the engine changes the working
directory). Read back: the item's requirements (`item.requirements.strMod`, `dexMod`, `intMod`), the Life and Chaos Resistance
the character gets with the item (modDB sums, as a difference from the same item without the line), and the weapon's attack
speed increase and critical chance. Engine side: `combat.item_requirements`, `catalog.gear.item_modifiers` with the item properties
and socketables snapshots, `combat.modifiers.local_crit`. Rows where the engine follows a client rule and PoB differs are listed as
`differs` with the reason. Restart after about 12 loads.
"""
import argparse
import json
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_condition_uptime_pob as base  # noqa: E402  (its PoB build document)

from pob2opt.catalog import item_properties as ip  # noqa: E402
from pob2opt.catalog import socketables  # noqa: E402
from pob2opt.catalog.gear import GearIndex, item_modifiers  # noqa: E402
from pob2opt.combat import item_requirements, modifiers  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

CUIRASS = ("Metadata/Items/Armours/BodyArmours/FourBodyStr5", "Maraketh Cuirass", "Body Armour")
SABATONS = ("Metadata/Items/Armours/Boots/FourBootsStrDex2", "Braced Sabatons", "Boots")
CUFFS = ("Metadata/Items/Armours/Gloves/FourGlovesStrInt1", "Rope Cuffs", "Gloves")
BOW = ("Metadata/Items/Weapons/TwoHandWeapons/Bows/FourBow4", "Recurve Bow", "Weapon 1")
# PoB text -> (client stat id, value)
LINES = {
    "+10 Strength Requirement": ("local_strength_requirement_+", 10),
    "25% reduced Strength Requirement": ("local_strength_requirement_+%", -25),
    "50% increased Attribute Requirements": ("local_attribute_requirements_+%", 50),
    "Convert 50% of Requirements to Dexterity": ("local_requirements_%_to_convert_to_dexterity", 50),
    "Convert 100% of Requirements to Intelligence": ("local_requirements_%_to_convert_to_intelligence", 100),
    "Has no Attribute Requirements": ("local_no_attribute_requirements", 1),
    "+10 Strength and Intelligence Requirement": ("local_strength_and_intelligence_requirement_+", 10),
    "+7 to maximum Life per Socket filled": ("local_base_maximum_life_+_per_rune_or_soul_core", 7),
    "+4% to Chaos Resistance for each Corrupted Item [Equipped]": ("base_chaos_damage_resistance_%_per_equipped_corrupted_item", 4),
    "3% increased Critical Hit Chance per 4% Quality": ("local_critical_strike_chance_+%_per_4%_quality", 3),
    "3% increased Attack Speed per 8% Quality": ("local_attack_speed_+%_per_8%_quality", 3),
}
REQ_ROWS = {
    "req_base": (CUIRASS, []),
    "req_flat": (CUIRASS, ["+10 Strength Requirement"]),
    "req_flat_reduced": (CUIRASS, ["+10 Strength Requirement", "25% reduced Strength Requirement"]),
    "req_attribute_increase": (SABATONS, ["50% increased Attribute Requirements"]),
    "req_convert_to_dexterity": (CUFFS, ["Convert 50% of Requirements to Dexterity"]),
    "req_convert_to_intelligence": (CUFFS, ["Convert 100% of Requirements to Intelligence"]),
    "req_none": (CUIRASS, ["Has no Attribute Requirements"]),
    "req_strength_and_intelligence": (CUFFS, ["+10 Strength and Intelligence Requirement"]),
}
DIFFERS = {}
EQUIP = ("local it=build.itemsTab it:CreateDisplayItemFromRaw(%s,false) local item=it.displayItem it:AddDisplayItem(true) "
         "local s=it.slots[%s] s:SetSelItemId(item.id) it:PopulateSlots() build.buildFlag=true build.calcsTab:BuildOutput() ")
REQ = ("local item=build.itemsTab.items[build.itemsTab.slots[%s].selItemId] "
       "return {item.requirements.strMod,item.requirements.dexMod,item.requirements.intMod}")
POOLS = "local m=build.calcsTab.mainEnv.player.modDB return {m:Sum('BASE',nil,'Life'), m:Sum('BASE',nil,'ChaosResist')}"
WEAPON = ("local w=build.calcsTab.mainEnv.player.weaponData1 return {w.AttackSpeedInc, w.CritChance}")


def raw_item(name, lines, extra=()):
    return "\n".join(["Rarity: RARE", "Test", name, "LevelReq: 1", "Implicits: 0", *extra, *lines])


def wear(e, name, slot, lines, extra=()):
    e.eval_lua(EQUIP % (json.dumps(raw_item(name, lines, extra)), json.dumps(slot)) + "return 1")


def clear(e, slots):
    for s in slots:
        e.eval_lua("local it=build.itemsTab local s=it.slots[%s] s:SetSelItemId(0) it:PopulateSlots() build.buildFlag=true build.calcsTab:BuildOutput() return 1" % json.dumps(s))


def pob_side(pob_root, mcp):
    sys.path.insert(0, str(mcp))
    from pob2mcp.engine import Pob2Engine
    out, state = {}, {"e": None, "loads": 0}

    def engine():
        if state["e"] is None or state["loads"] >= 12:
            state["e"], state["loads"] = Pob2Engine(pob_root), 0
            state["e"].call("load_build_xml", {"xml": base.DOC.format(nodes=""), "name": "itemprops"})
        state["loads"] += 1
        return state["e"]

    for name, ((_, pob_name, slot), lines) in REQ_ROWS.items():
        e = engine()
        wear(e, pob_name, slot, lines)
        out[name] = e.eval_lua(REQ % json.dumps(slot))
    e = engine()
    sock = ["Rune: Iron Rune"]
    for n in (0, 1, 2):
        extra = ["Sockets: " + " ".join("S" * 1 for _ in range(max(n, 1)))] + sock * n
        wear(e, CUIRASS[1], "Body Armour", [], extra)
        plain = e.eval_lua(POOLS)
        wear(e, CUIRASS[1], "Body Armour", ["+7 to maximum Life per Socket filled"], extra)
        out[f"per_socket_{n}"] = {"with": e.eval_lua(POOLS), "without": plain}
    clear(e, ["Body Armour"])
    e = engine()
    for n, others in ((1, []), (2, [SABATONS]), (3, [SABATONS, CUFFS])):
        clear(e, ["Body Armour", "Boots", "Gloves"])
        for _, nm, sl in others:
            wear(e, nm, sl, [], ["Corrupted"])
        wear(e, CUIRASS[1], "Body Armour", ["+4% to Chaos Resistance for each Corrupted Item [Equipped]"], ["Corrupted"])
        with_ = e.eval_lua(POOLS)
        clear(e, ["Body Armour"])
        wear(e, CUIRASS[1], "Body Armour", [], ["Corrupted"])
        out[f"per_corrupted_{n}"] = {"with": with_, "without": e.eval_lua(POOLS)}
    clear(e, ["Body Armour", "Boots", "Gloves"])
    e = engine()
    for q in (0, 5, 20):
        wear(e, BOW[1], "Weapon 1", [], [f"Quality: {q}"])
        plain = e.eval_lua(WEAPON)
        wear(e, BOW[1], "Weapon 1", ["3% increased Critical Hit Chance per 4% Quality", "3% increased Attack Speed per 8% Quality"], [f"Quality: {q}"])
        out[f"quality_{q}"] = {"with": e.eval_lua(WEAPON), "without": plain}
    return out


def close(a, b):
    return abs(a - b) <= 1e-9 * max(abs(a), abs(b), 1e-300)


def engine_side(props, soc, pob):
    mods, rows = {}, []

    def idx():
        g = GearIndex({m: {"id": m, "level": 1, "granted": False, "stats": [[s, [-10 ** 6, 10 ** 6]]]} for m, (s, _) in mods.items()})
        g.derived, g.itemprops, g.socketables = {}, props, soc
        return g

    def mod_of(text):
        stat, value = LINES[text]
        mid = "m:" + text
        mods[mid] = (stat, value)
        return {"mod_id": mid, "values": [value]}

    for name, ((base_id, _, slot), lines) in REQ_ROWS.items():
        item = {"slot": slot, "base_id": base_id, "mods": [mod_of(t) for t in lines], "soul_cores": []}
        need = item_requirements.requirements(props, idx(), soc, item, [])
        ours, theirs = [need["Str"], need["Dex"], need["Int"]], pob[name]
        rows.append({"row": name, "engine": ours, "pob": theirs, "agree": ours == [int(x) for x in theirs], "differs": DIFFERS.get(name)})
    by_name = {c["name"]: k for k, c in soc.cores.items()}
    for n in (0, 1, 2):
        item = {"slot": "Body Armour", "base_id": CUIRASS[0], "mods": [mod_of("+7 to maximum Life per Socket filled")],
                "soul_cores": [by_name["Iron Rune"]] * n}
        out = item_modifiers([item], idx(), [], bonded=False)
        life = sum(r["value"] for r in out["rows"] if r["name"] == "Life" and r["kind"] == "BASE" and r["stat"].startswith("local_base_maximum_life"))
        p = pob[f"per_socket_{n}"]
        theirs = p["with"][0] - p["without"][0]
        rows.append({"row": f"per_socket_{n}", "engine": life, "pob": theirs, "agree": life == theirs, "differs": None})
    for n, others in ((1, []), (2, [SABATONS]), (3, [SABATONS, CUFFS])):
        items = [{"slot": "Body Armour", "base_id": CUIRASS[0], "mods": [mod_of("+4% to Chaos Resistance for each Corrupted Item [Equipped]")],
                  "soul_cores": [], "corrupted": True}]
        items += [{"slot": sl, "base_id": b, "mods": [], "soul_cores": [], "corrupted": True} for b, _, sl in others]
        out = item_modifiers(items, idx(), [], bonded=False)
        chaos = sum(r["value"] for r in out["rows"] if r["name"] == "ChaosResist")
        p = pob[f"per_corrupted_{n}"]
        theirs = p["with"][1] - p["without"][1]
        rows.append({"row": f"per_corrupted_{n}", "engine": chaos, "pob": theirs, "agree": chaos == theirs, "differs": None})
    for q in (0, 5, 20):
        item = {"slot": "Weapon 1", "base_id": BOW[0], "mods": [mod_of("3% increased Critical Hit Chance per 4% Quality"),
                                                              mod_of("3% increased Attack Speed per 8% Quality")], "soul_cores": [], "quality": q}
        out = item_modifiers([item], idx(), [{"base_id": BOW[0]}], bonded=False)
        block = out["local"]["Weapon 1"]
        p = pob[f"quality_{q}"]
        base_crit = Fraction(str(p["without"][1]))  # PoB's unmodified critical chance in percent, declared to the engine
        crit = float(modifiers.local_crit(int(base_crit * 100), block))
        ours = {"attack_speed_increase": block["attack_speed_increase"], "crit_chance": crit}
        theirs = {"attack_speed_increase": p["with"][0] - p["without"][0], "crit_chance": p["with"][1]}
        agree = all(close(ours[k], theirs[k]) for k in ours)
        rows.append({"row": f"quality_{q}", "engine": ours, "pob": theirs, "agree": agree, "differs": DIFFERS.get(f"quality_{q}")})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", type=Path, required=True, help="catalog.item_properties/1 JSON")
    ap.add_argument("--socketables", type=Path, required=True, help="catalog.socketables/1 JSON")
    ap.add_argument("--pob-root", default=str(Path(__file__).resolve().parents[2] / "p12-dev"))
    ap.add_argument("--mcp", default=str(Path.home() / "PycharmProjects/pob2-mcp"))
    ap.add_argument("--save-pob")
    ap.add_argument("--pob-results")
    ap.add_argument("--json")
    args = ap.parse_args(argv)
    snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
    sj = json.loads(args.socketables.read_text(encoding="utf-8"))
    props, soc = ip.load(snap, content_hash(snap)), socketables.load(sj, content_hash(sj))
    if args.pob_results:
        pob = json.loads(Path(args.pob_results).read_text(encoding="utf-8"))
    else:
        pob = pob_side(args.pob_root, args.mcp)
        if args.save_pob:
            Path(args.save_pob).write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    rows = engine_side(props, soc, pob)
    unexplained = 0
    for r in rows:
        unexplained += (not r["agree"]) and not r["differs"]
        tag = "ok       " if r["agree"] else ("differs  " if r["differs"] else "MISMATCH ")
        print(tag, r["row"], r["engine"], r["pob"])
    print(f"{sum(r['agree'] for r in rows)} of {len(rows)} rows agree, {sum(1 for r in rows if r['differs'])} differ by a stated client rule")
    if args.json:
        Path(args.json).write_text(json.dumps({"rows": rows, "snapshot": content_hash(snap)}, indent=1, sort_keys=True) + "\n",
                                   encoding="utf-8", newline="\n")
    return 1 if unexplained else 0


if __name__ == "__main__":
    sys.exit(main())
