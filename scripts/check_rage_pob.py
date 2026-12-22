"""Dev-only oracle for the Rage maximum and the Rage effect (#363): the engine against PoB 0.26.0 (2e216b1, runs/p12-dev).

    python scripts/check_rage_pob.py --snapshot charge_sources4.json \
        [--pob-root <PoB checkout> --mcp <pob2-mcp checkout> --save-pob FILE | --pob-results FILE] [--json FILE]

PoB side: Mace Strike (level 20, a mace in Weapon 1) with the row's amulet lines and the configured Rage count. Engine side: `combat.rage.state`
on the same stat ids with the `catalog.charge_sources/4` snapshot. Compared per row: the maximum Rage, and the Attack dps at the configured
Rage over the dps at 0 Rage against the engine's (100 + more per Rage x effective Rage) / 100, within 1e-4 (PoB rounds the damage
range of each type to whole numbers; a large added fire hit keeps that, and the enemy armour, below the tolerance). PoB computes no Rage generation or loss, so
the distribution has no oracle (the unit tests give its values). PoB's own loss numbers (2 s delay, 10 Rage per second) are older than
the client's GameConstants (4 s, 300 per minute) and are not compared. PoB is a test oracle only and is run through the pob2-mcp engine
class, never the MCP server.
"""
import argparse
import json
import sys
from pathlib import Path

from pob2opt.combat import rage
from pob2opt.domain.identity import content_hash

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_ailments_pob as ap  # noqa: E402  (its PoB build document and helpers)

ATTACK = ("Mace Strike", "Melee1HMacePlayer")
GAIN = ("gain_x_rage_on_melee_hit", 3, "Gain 3 Rage on Melee Hit")
# A large added fire hit against 0% fire resistance: PoB's rounding of each damage type's range to whole numbers then moves the dps ratio
# by less than the tolerance, and the enemy's armour (which falls with a larger physical hit) has almost no damage to act on. The added
# damage is the same at every Rage count and does not change the ratio the engine predicts.
ADDED = "Adds 10000 to 20000 Fire Damage to Attacks"
TOLERANCE = 1e-4
# name: ([(stat id, value, PoB line)] on the amulet, configured Rage)
ROWS = {
    "rage_0": ([GAIN], 0),
    "rage_10": ([GAIN], 10),
    "rage_30": ([GAIN], 30),
    "rage_above_maximum": ([GAIN], 50),
    "maximum_plus_10_at_40": ([GAIN, ("maximum_rage", 10, "+10 to Maximum Rage")], 40),
    "maximum_plus_25_at_10": ([GAIN, ("maximum_rage", 25, "+25 to Maximum Rage")], 10),
    "effect_50_at_10": ([GAIN, ("rage_effect_+%", 50, "50% increased Rage effect")], 10),
    "effect_50_at_7": ([GAIN, ("rage_effect_+%", 50, "50% increased Rage effect")], 7),
}


def pob_row(engine, lines, rage_count):
    doc = ap.base.DOC.replace('<SkillSet id="1"/>', '<SkillSet id="1">' + ap.GEM.format(n=ATTACK[0], s=ATTACK[1]) + "</SkillSet>")
    engine.call("load_build_xml", {"xml": doc.format(nodes=""), "name": "rage"})
    for name, value in {"enemyLevel": 82, "enemyIsBoss": "None", "enemyPhysicalResist": 0, "enemyFireResist": 0, "multiplierRage": rage_count}.items():
        engine.call("set_config", {"name": name, "value": value})
    engine.call("equip_item", {"raw": "\n".join(["Rarity: RARE", "Oracle Mace", "Marauding Mace"]), "slot": "Weapon 1"})
    engine.call("equip_item", {"raw": "\n".join(["Rarity: RARE", "Oracle Amulet", "Lapis Amulet", ADDED, *lines]), "slot": "Amulet"})
    stats = engine.call("get_stats", {"all": True})
    return {k: stats.get(k) for k in ("TotalDPS", "AverageDamage", "Rage", "RageEffect", "MaximumRage", "Speed")}


def pob_side(pob_root, mcp):
    sys.path.insert(0, mcp)
    from pob2mcp.engine import Pob2Engine
    out, engine, loads = {}, None, 0
    for name, (amulet, count) in ROWS.items():
        for k in sorted({0, count}):
            if engine is None or loads >= 12:
                engine, loads = Pob2Engine(pob_root), 0
            out[f"{name}@{k}"] = pob_row(engine, [x[2] for x in amulet], k)
            loads += 1
    return out


def engine_side(snapshot, pob):
    rows = []
    for name, (amulet, count) in ROWS.items():
        raw = [("item:Amulet:x", s, v) for s, v, _ in amulet]
        st = rage.state(raw, snapshot, 1.0, 0.0, attack=True, melee=True, axe=False)
        held = min(count, st.maximum)
        p0, pk = pob[f"{name}@0"], pob[f"{name}@{count}"]
        ours = {"MaximumRage": st.maximum, "RageEffect": st.effective(held), "dps_ratio": (100 + st.more_pct(held)) / 100}
        theirs = {"MaximumRage": pk["MaximumRage"], "RageEffect": pk["RageEffect"],
                  "dps_ratio": pk["TotalDPS"] / p0["TotalDPS"] if p0["TotalDPS"] else None}
        agree = (ours["MaximumRage"] == theirs["MaximumRage"] and ours["RageEffect"] == theirs["RageEffect"]
                 and theirs["dps_ratio"] is not None and abs(ours["dps_ratio"] - theirs["dps_ratio"]) <= TOLERANCE * ours["dps_ratio"])
        rows.append({"row": name, "rage": count, "engine": ours, "pob": theirs, "agree": agree})
    return rows


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--snapshot", type=Path, required=True, help="catalog.charge_sources/4 JSON")
    a.add_argument("--pob-root", default=str(Path(__file__).resolve().parents[2] / "p12-dev"))
    a.add_argument("--mcp", default=str(Path.home() / "PycharmProjects/pob2-mcp"))
    a.add_argument("--save-pob")
    a.add_argument("--pob-results")
    a.add_argument("--json")
    args = a.parse_args(argv)
    snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
    if args.pob_results:
        pob = json.loads(Path(args.pob_results).read_text(encoding="utf-8"))
    else:
        pob = pob_side(args.pob_root, args.mcp)
        if args.save_pob:
            Path(args.save_pob).write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    rows = engine_side(snap, pob)
    for r in rows:
        print("ok      " if r["agree"] else "MISMATCH", r["row"], r["engine"], r["pob"])
    print(f"{sum(r['agree'] for r in rows)} of {len(rows)} rows agree")
    if args.json:
        Path(args.json).write_text(json.dumps({"rows": rows, "snapshot": content_hash(snap)}, indent=1, sort_keys=True) + "\n",
                                   encoding="utf-8", newline="\n")
    return 0 if all(r["agree"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
