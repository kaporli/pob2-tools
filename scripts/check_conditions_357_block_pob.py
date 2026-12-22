"""Dev-only PoB oracle for the block counts of #357 ("per 1% Chance to Block", "per Overcapped Block chance").

    python scripts/check_conditions_357_block_pob.py --install <PoE2 Steam dir> --tools <client tools> \
        --pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> [--save-pob FILE | --pob-results FILE] [--json FILE]

Each case wears a client shield base (by name) with local block modifiers and an amulet with global ones in PoB, and reads PoB's
BlockChance, BlockChanceOverCap, BlockChanceMax and ShieldBlockChance. The engine side is `ClientScorer._block` on the same stats with
the client snapshot (`catalog.condition_keywords` /3: ShieldTypes.Block, the base maximum block of Character.ot). PoB is a test oracle
only, run through the pob2-mcp engine class, never the MCP server. PoB modifies nothing in the engine.
"""
import argparse
import json
import sys
from pathlib import Path

from pob2opt.catalog import armour_bases, condition_keywords
from pob2opt.evaluation import client_score as cs

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_condition_uptime_pob as base  # noqa: E402  (its build document)

# (local added block, local increased block, global added block, global increased block, added maximum block)
CASES = ((0, 0, 0, 0, 0), (5, 20, 0, 0, 0), (3, 0, 10, 50, 0), (6, 30, 15, 80, 5))
LINES = (("local_additional_block_chance_%", "{:+d}% Chance to Block", "Weapon 2"), ("local_block_chance_+%", "{}% increased Block chance", "Weapon 2"),
         ("additional_block_%", "{:+d}% to Block chance", "Amulet"), ("block_chance_+%", "{}% increased Block chance", "Amulet"),
         ("additional_maximum_block_%", "{:+d}% to maximum Block chance", "Amulet"))


def pick_shields(kw, rows):
    """Client shield bases with a unique name: the lowest and the highest block, and two between."""
    counts = {}
    for r in rows:
        counts[r["name"]] = counts.get(r["name"], 0) + 1
    named = sorted((kw["shield_block"][r["id"]], r["name"], r["id"]) for r in rows if r["id"] in kw["shield_block"] and counts[r["name"]] == 1)
    picks = [named[0], named[len(named) // 3], named[2 * len(named) // 3], named[-1]]
    return list(dict.fromkeys(picks))


def pob_side(pob_root, mcp, shields):
    sys.path.insert(0, mcp)
    from pob2mcp.engine import Pob2Engine
    engine = Pob2Engine(pob_root)
    engine.eval_lua("main.defaultItemQuality = 0; return 0")
    out = []
    for _, name, _ in shields:
        for case in CASES:
            engine.call("load_build_xml", {"xml": base.DOC.format(nodes=""), "name": f"{name}-{case}"})
            local = [fmt.format(v) for (_, fmt, slot), v in zip(LINES, case) if slot == "Weapon 2" and v]
            glob = [fmt.format(v) for (_, fmt, slot), v in zip(LINES, case) if slot == "Amulet" and v]
            engine.call("equip_item", {"raw": "\n".join(["Rarity: RARE", "Oracle Shield", name] + local), "slot": "Weapon 2"})
            if glob:
                engine.call("equip_item", {"raw": "\n".join(["Rarity: RARE", "Oracle Amulet", "Lapis Amulet"] + glob), "slot": "Amulet"})
            got = engine.eval_lua("local o = build.calcsTab.mainEnv.player.output; return {block = o.BlockChance, over = o.BlockChanceOverCap, "
                                  "max = o.BlockChanceMax, shield = o.ShieldBlockChance}")
            out.append({"shield": name, "case": list(case), "pob": got})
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
    kw = condition_keywords.capture(args.install.resolve(), args.tools.resolve())
    rows = armour_bases.capture(args.install.resolve(), args.tools.resolve())["bases"]
    shields = pick_shields(kw, rows)
    if args.pob_results:
        pob = json.loads(Path(args.pob_results).read_text(encoding="utf-8"))
    else:
        pob = pob_side(args.pob_root, args.mcp, shields)
        if args.save_pob:
            Path(args.save_pob).write_text(json.dumps(pob, indent=1, sort_keys=True) + chr(10), encoding="utf-8", newline=chr(10))
    ids = {name: sid for _, name, sid in shields}
    out = []
    for r in pob:
        stats = [(f"item:{slot}:x", st, v) for (st, _, slot), v in zip(LINES, r["case"]) if v]
        b = cs.Build(class_name="Monk", level=90, skill="x", skill_level=1, items=({"slot": "Weapon 2", "base_id": ids[r["shield"]], "mods": ()},))
        chance, over = cs.ClientScorer._block(b, stats, kw)
        ok = (chance, over) == (r["pob"]["block"], r["pob"]["over"])
        out.append({"shield": r["shield"], "client_block": kw["shield_block"][ids[r["shield"]]], "case": r["case"], "engine": [chance, over],
                    "pob": r["pob"], "agree": ok})
        print(r["shield"], r["case"], [chance, over], r["pob"], "ok" if ok else "DIFFERENT")
    print(f"{sum(r['agree'] for r in out)} of {len(out)} rows agree; base maximum block {kw['block_max_base']}")
    if args.json:
        Path(args.json).write_text(json.dumps({"rows": out}, indent=1) + chr(10), encoding="utf-8", newline=chr(10))
    return 0 if all(r["agree"] for r in out) else 1


if __name__ == "__main__":
    sys.exit(main())
