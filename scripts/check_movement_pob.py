"""Dev-only oracle for the walking speed total (#370): the engine against PoB 0.26.0 (2e216b1, runs/p12-dev).

    python scripts/check_movement_pob.py --pob-root <PoB checkout> --mcp <pob2-mcp checkout> [--json FILE]

One Fireball build per row with the row's mod lines on an amulet and a body armour or shield where named; PoB's movement speed modifier
against `combat.movement.total_percent` with the same stats. PoB is a test oracle only and is run through the pob2-mcp engine class,
never the MCP server. PoB rounds to a tenth of a percent, the client rule to a whole percent: rows under half a percent apart agree.
"""
import argparse
import json
import sys
from pathlib import Path

from pob2opt.combat import movement as model

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_ailments_pob as ap  # noqa: E402  (its PoB build document and helpers)

INC = ("base_movement_velocity_+%", 30, "30% increased Movement Speed")
PLATE, SHIELD = ("Body Armour", "Rusted Cuirass", -500), ("Weapon 2", "Splintered Tower Shield", -300)
# name: ([(stat id, value, PoB line)], [(slot, PoB base name, client penalty in hundredths of a percent)], config, uptimes)
ROWS = {
    "plain": ([], [], {}, {}),
    "increased": ([INC], [], {}, {}),
    "body_armour": ([], [PLATE], {}, {}),
    "increased_body_armour": ([INC], [PLATE], {}, {}),
    "increased_body_armour_shield": ([INC], [PLATE, SHIELD], {}, {}),
    "ignore_armour": ([INC, ("ignore_armour_movement_penalties", 1, "Ignore all Movement Penalties from Armour")], [PLATE], {}, {}),
    "base_floor": ([("base_movement_velocity_+%", -20, "20% reduced Movement Speed"),
                    ("movement_speed_cannot_be_reduced_below_base", 1, "Movement Speed cannot be modified to below base value")], [], {}, {}),
    "killed_recently": ([("movement_speed_+%_if_enemy_killed_recently", 20, "20% increased Movement Speed if you've Killed Recently")], [],
                        {"conditionKilledRecently": True}, {model.KILLED: 1}),
    "low_life": ([("movement_velocity_+%_when_on_low_life", 20, "20% increased Movement Speed when on Low Life")], [],
                 {"conditionLowLife": True}, {"when on Low Life": 1}),
}


def main(argv=None):
    ap_ = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap_.add_argument("--pob-root", required=True)
    ap_.add_argument("--mcp", required=True)
    ap_.add_argument("--json", type=Path)
    args = ap_.parse_args(argv)
    if args.json:  # the engine changes the working directory
        args.json = args.json.resolve()
    sys.path.insert(0, args.mcp)
    from pob2mcp.engine import Pob2Engine
    engine, out = Pob2Engine(args.pob_root), {}
    for name, (stats, worn, config, weights) in ROWS.items():
        doc = ap.base.DOC.replace('<SkillSet id="1"/>', '<SkillSet id="1">' + ap.GEM.format(n="Fireball", s="FireballPlayer") + "</SkillSet>")
        engine.call("load_build_xml", {"xml": doc.format(nodes=""), "name": "movement"})
        for key, value in config.items():
            engine.call("set_config", {"name": key, "value": value})
        if stats:
            engine.call("equip_item", {"raw": "\n".join(["Rarity: RARE", "Oracle Amulet", "Lapis Amulet", *[s[2] for s in stats]]), "slot": "Amulet"})
        for slot, base, _ in worn:
            engine.call("equip_item", {"raw": "\n".join(["Rarity: RARE", "Oracle Piece", base]), "slot": slot})
        pob = 100 * (engine.call("get_stats", {"all": True})["MovementSpeedMod"] - 1)
        total, _ = model.total_percent(model.collect([("row", s, v) for s, v, _ in stats]), weights, {}, sum(w[2] for w in worn))
        out[name] = {"pob_percent": round(pob, 6), "engine_percent": float(total), "agrees": abs(pob - float(total)) <= 0.5 + 1e-6}
        print(name, out[name])
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0 if all(r["agrees"] for r in out.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
