"""Dev-only PoB oracle for the gear conditions of the derived-condition model (#343).

    python scripts/check_condition_derivations_pob.py --install <PoE2 Steam dir> --tools <client tools> \
        --pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> [--save-pob FILE | --pob-results FILE] [--json FILE]

PoB sets a condition flag for what the character wears (DualWielding, UsingShield, UsingMartialWeapon, Unarmed, OffHandIsEmpty,
UsingMace). The engine derives the same wordings from the worn base items (`combat.conditions`); the class of each base comes from the
client (BaseItemTypes name to ItemClasses id) so the two sides wear the same named bases. Variants wear one or two bases in the two
weapon slots. A difference is listed, not hidden: PoB counts a character wielding only a Wand, Staff or Sceptre as Unarmed, while the
client text says "You are considered Unarmed while you have no equipped Martial or Caster Weapon" (KeywordPopups Unarmed), and
Caster Weapons are "Sceptres, Staves and Wands" (CasterWeapon). The engine follows the client; those rows are expected differences.
PoB is a test oracle only and is run through the pob2-mcp engine class, never the MCP server.
"""
import argparse
import json
import sys
from pathlib import Path

from pob2opt.catalog import condition_keywords
from pob2opt.chayula.client import read_files
from pob2opt.combat import conditions as cond

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_condition_uptime_pob as base  # noqa: E402  (its build document)

# variant: (weapon 1 base name, weapon 2 base name), as named in PoB's data and in the client's BaseItemTypes.
VARIANTS = {"none": (None, None), "sword": ("Golden Blade", None), "bow": ("Crude Bow", None), "dual_sword": ("Golden Blade", "Golden Blade"),
            "sword_shield": ("Golden Blade", "Splintered Tower Shield"), "wand": ("Withered Wand", None), "staff": ("Ashen Staff", None),
            "mace": ("Wooden Club", None), "sceptre": ("Rattling Sceptre", None), "shield_only": (None, "Splintered Tower Shield")}
# wording -> PoB condition flag
WORDINGS = {"while Dual Wielding": "DualWielding", "while holding a Shield": "UsingShield",
            "while wielding a Martial Weapon": "UsingMartialWeapon", "with Unarmed Attacks": "Unarmed",
            "while your Off Hand is empty": "OffHandIsEmpty", "with Maces or Sceptres": "UsingMace"}
# (variant, wording) rows where the client text and PoB differ on purpose (see the module text)
EXPECTED_DIFFERENCES = {("wand", "with Unarmed Attacks"), ("staff", "with Unarmed Attacks"), ("sceptre", "with Unarmed Attacks"),
                        ("sceptre", "with Maces or Sceptres")}
PER_STAT_KEY = "per_10_strength"
PER_STAT_EXTRA = (0, 7, 10, 19, 20)
SHIELD_CLASSES = ("Shield", "TowerShield", "Targe", "CrestShield", "Buckler")


def pob_side(pob_root, mcp):
    sys.path.insert(0, mcp)
    from pob2mcp.engine import Pob2Engine
    engine = Pob2Engine(pob_root)
    out = {}
    for name, (w1, w2) in VARIANTS.items():
        engine.call("load_build_xml", {"xml": base.DOC.format(nodes=""), "name": name})
        for slot, item in (("Weapon 1", w1), ("Weapon 2", w2)):
            if item:
                engine.call("equip_item", {"raw": f"Rarity: RARE\nOracle {item}\n{item}", "slot": slot})
        out[name] = engine.eval_lua("local c = {}; for k, v in pairs(build.calcsTab.mainEnv.player.modDB.conditions) do "
                                    "if v then c[#c + 1] = k end end; table.sort(c); return c")
    out[PER_STAT_KEY] = {}
    for extra in PER_STAT_EXTRA:  # "1% increased Damage per 10 Strength": PoB's increased Damage total at each Strength
        engine.call("load_build_xml", {"xml": base.DOC.format(nodes=""), "name": f"strength{extra}"})
        text = chr(10).join(["Rarity: RARE", "Oracle Amulet", "Lapis Amulet", f"+{extra} to Strength", "1% increased Damage per 10 Strength"])
        engine.call("equip_item", {"raw": text, "slot": "Amulet"})
        out[PER_STAT_KEY][str(extra)] = engine.eval_lua(
            "local env = build.calcsTab.mainEnv; return {str = env.player.output.Str, inc = env.player.modDB:Sum('INC', nil, 'Damage')}")
    return out


def client_classes(install, tools):
    """{base name: ItemClasses id} of the named bases, from BaseItemTypes."""
    _, _, _, raw = read_files(install, tools, (), (("BaseItemTypes", ("Id", "Name", "ItemClass")), ("ItemClasses", ("Id",))))
    classes = [c["Id"] for c in raw["tables"]["ItemClasses"]]
    wanted = {n for pair in VARIANTS.values() for n in pair if n}
    return {b["Name"]: classes[b["ItemClass"]] for b in raw["tables"]["BaseItemTypes"] if b["Name"] in wanted}


def engine_side(classes, keywords):
    out = {}
    for name, (w1, w2) in VARIANTS.items():
        weapons = tuple((slot, classes[n]) for slot, n in (("Weapon 1", w1), ("Weapon 2", w2)) if n and classes[n] not in SHIELD_CLASSES)
        shield = bool(w2 and classes[w2] in SHIELD_CLASSES)
        facts = cond.Facts(keywords, weapons=weapons, shield=shield, offhand_empty=w2 is None)
        out[name] = {w: cond.derive(cond.classify(w), facts, {}, None, 10.0)[0] == 1.0 for w in WORDINGS}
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
    if args.pob_results:
        pob = json.loads(Path(args.pob_results).read_text(encoding="utf-8"))
    else:
        pob = pob_side(args.pob_root, args.mcp)
        if args.save_pob:
            Path(args.save_pob).write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    classes = client_classes(args.install.resolve(), args.tools.resolve())
    eng = engine_side(classes, condition_keywords.capture(args.install.resolve(), args.tools.resolve()))
    rows, bad = [], 0
    for name in VARIANTS:
        if name == PER_STAT_KEY:
            continue
        for w, flag in WORDINGS.items():
            e, p = eng[name][w], flag in pob[name]
            expected = (name, w) in EXPECTED_DIFFERENCES
            ok = (e == p) != expected
            bad += not ok
            rows.append({"variant": name, "wording": w, "pob_flag": flag, "engine": e, "pob": p, "agree": e == p,
                         "expected_difference": expected})
    for extra, got in pob[PER_STAT_KEY].items():
        count = cond.derive(cond.classify("per 10 Strength"), cond.Facts(pools={"Str": got["str"]}), {}, None, 10.0)[2]["count"]
        rows.append({"variant": f"strength {got['str']}", "wording": "per 10 Strength", "pob_flag": "Damage INC per 10 Strength",
                     "engine": count, "pob": got["inc"], "agree": count == got["inc"], "expected_difference": False})
        bad += count != got["inc"]
    for r in rows:
        print(r["variant"], r["wording"], r["engine"], r["pob"], "ok" if r["agree"] else ("expected difference" if r["expected_difference"] else "DIFFERENT"))
    agree = sum(r["agree"] for r in rows)
    print(f"{agree} of {len(rows)} rows agree; {sum(r['expected_difference'] for r in rows)} expected differences; {bad} unexpected")
    if args.json:
        Path(args.json).write_text(json.dumps({"classes": classes, "rows": rows}, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
