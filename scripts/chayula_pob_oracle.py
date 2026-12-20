"""PoB 0.26.0 side of the synced-build comparison (#311). Oracle only, development tool.

Loads a PoB build XML headless through `pob2mcp.engine.Pob2Engine` on a PoB checkout (not the MCP server), selects each
socket group's skills in turn and reads the offence and defence stats. The XML and the output stay outside the repository.

Usage: python scripts/chayula_pob_oracle.py BUILD.xml --pob-root runs/p12-dev --mcp ~/PycharmProjects/pob2-mcp --out pob.json \
           [--skills Name,Name] [--config NAME=JSON ...]
"""
import argparse
import json
import sys
from pathlib import Path

OFFENCE = ("TotalDPS", "CombinedDPS", "FullDPS", "AverageHit", "AverageDamage", "Speed", "HitChance", "CritChance", "CritMultiplier",
           "PreEffectiveCritChance", "Time", "TotalDot", "ImpaleDPS", "WithPoisonDPS")
DEFENCE = ("Life", "EnergyShield", "Mana", "Spirit", "TotalEHP", "Armour", "Evasion", "Deflection", "FireResist", "ColdResist",
           "LightningResist", "ChaosResist", "PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken",
           "LightningMaximumHitTaken", "ChaosMaximumHitTaken", "FireResistOverCap", "ColdResistOverCap")
HANDS = """
local o = build.calcsTab.mainEnv.player.output
local r = {}
for _, h in ipairs({"MainHand", "OffHand"}) do
  if o[h] then
    r[h] = {}
    for _, k in ipairs({"AverageHit", "AverageDamage", "Speed", "HitChance", "CritChance", "CritMultiplier", "TotalDPS", "Time"}) do
      if type(o[h][k]) == "number" then r[h][k] = o[h][k] end
    end
  end
end
return r
"""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("xml", type=Path)
    ap.add_argument("--pob-root", type=Path, required=True)
    ap.add_argument("--mcp", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--skills", default="", help="comma-separated skill ids to read (default: every skill of every group)")
    ap.add_argument("--config", action="append", default=[], metavar="NAME=JSON")
    args = ap.parse_args(argv)
    sys.path.insert(0, str(args.mcp.resolve()))
    from pob2mcp.engine import Pob2Engine
    e = Pob2Engine(str(args.pob_root.resolve()))
    e.eval_lua("print = function() end")
    e.call("load_build_xml", {"xml": args.xml.read_text(encoding="utf-8-sig")})
    for item in args.config:
        name, _, value = item.partition("=")
        e.call("set_config", {"name": name, "value": json.loads(value)})
    want = {s for s in args.skills.split(",") if s}
    out = {"skills": {}}
    for g in e.call("get_skills")["groups"]:
        for s in g["activeSkills"]:
            if want and s["id"] not in want:
                continue
            e.call("set_main_skill", {"group": g["index"], "skill": s["index"]})
            stats = e.call("get_stats", {"all": True})
            row = {"group": g["index"], "skill": s["index"], "gems": [(x["name"], x["level"]) for x in g["gems"]],
                   "offence": {k: stats.get(k) for k in OFFENCE}, "hands": e.call("eval", {"code": HANDS})}
            out["skills"][s["id"]] = row
    stats = e.call("get_stats", {"all": True})
    out["defence"] = {k: stats.get(k) for k in DEFENCE}
    out["config"] = args.config
    args.out.write_text(json.dumps(out, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    print({k: (v["offence"]["TotalDPS"], v["offence"]["Speed"]) for k, v in out["skills"].items()})


if __name__ == "__main__":
    main()
