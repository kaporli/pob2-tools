"""PoB oracle for catalog.skill_geometry (#82). Development only, never shipped.

1. Static: for every effect the client snapshot lists that PoB 0.26.0 also has, the constant stats and per-level
   values of the tracked stats equal PoB's `constantStats` and per-level stat values.
2. Calc: with a one-gem build at gem level 1 and no modifiers, PoB's AreaOfEffectRadius equals the client radius and
   AreaOfEffectRadiusMetres equals radius / radius_units_per_metre (the unit check).
Usage: python scripts/check_skill_geometry.py SNAPSHOT.json [--pob DIR] [--out FILE]
Needs PYTHONPATH=pob2-optimizer and the pob2-mcp checkout at ~/PycharmProjects/pob2-mcp (engine class only).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pob2opt.catalog.skill_geometry import RADIUS, STATS

POB_DEFAULT = r"C:\Users\Elias\PycharmProjects\pob2-tools\runs\p12-dev"
DUMP = """
local want = {%s}
local out = {}
for id, s in pairs(data.skills) do
  local ss = s.statSets and s.statSets[1]
  if ss then
    local e = {const = {}, levels = {}, name = s.name}
    for _, c in ipairs(ss.constantStats or {}) do if want[c[1]] then e.const[c[1]] = c[2] end end
    for lvl, row in pairs(ss.levels or {}) do
      if type(lvl) == "number" then
        for j, st in ipairs(ss.stats or {}) do
          if want[st] and row[j] ~= nil then e.levels[tostring(lvl)] = e.levels[tostring(lvl)] or {}; e.levels[tostring(lvl)][st] = row[j] end
        end
      end
    end
    out[id] = e
  end
end
return out
"""
CALC = """
local g = {label = "t", enabled = true, gemList = {{nameSpec = %s, level = 1, quality = 0, enabled = true,
  enableGlobal1 = true, count = 1}}}
table.insert(build.skillsTab.socketGroupList, g)
build.mainSocketGroup = #build.skillsTab.socketGroupList
build.skillsTab:ProcessSocketGroup(g)
build.buildFlag = true
runCallback("OnFrame")
local o = build.calcsTab.mainOutput
local ms = build.calcsTab.mainEnv.player.mainSkill
return {radius = o.AreaOfEffectRadius, metres = o.AreaOfEffectRadiusMetres, id = ms and ms.activeEffect.grantedEffect.id}
"""


def lua_str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("snapshot", type=Path)
    ap.add_argument("--pob", default=POB_DEFAULT)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--calc-limit", type=int, default=40)
    args = ap.parse_args(argv)
    args.snapshot = args.snapshot.resolve()  # the engine changes the working directory
    args.out = args.out and args.out.resolve()
    sys.path.insert(0, str(Path.home() / "PycharmProjects/pob2-mcp"))
    from pob2mcp.engine import Pob2Engine
    snap = json.loads(args.snapshot.read_text(encoding="utf-8"))
    engine = Pob2Engine(args.pob)
    pob = engine.eval_lua(DUMP % ",".join(f"[{s!r}]=true".replace("'", '"') for s in STATS))
    compared = same = 0
    diffs, pob_omits = [], []
    for eid, eff in snap["effects"].items():
        if eid not in pob:
            continue
        compared += 1
        p = pob[eid]
        pc = p["const"] or {}
        if pc == eff["constants"]:
            ok = True
        elif not pc:  # PoB's export has no constant stats for this effect
            pob_omits.append(eid)
            continue
        else:
            ok = False
            diffs.append((eid, "constants", eff["constants"], pc))
        pl = p["levels"] or {}
        for lvl, stats in eff["levels"].items():
            if pl.get(lvl, {}) != stats:
                ok = False
                diffs.append((eid, f"level {lvl}", stats, pl.get(lvl)))
                break
        same += ok
    engine.call("new_build")
    calc = {"checked": 0, "match": 0, "unit_match": 0, "skipped": [], "mismatch": []}
    per = snap["radius_units_per_metre"]
    for eid, eff in snap["effects"].items():
        if calc["checked"] >= args.calc_limit:
            break
        r = eff["constants"].get(RADIUS)
        if not r or eid not in pob or not eid.endswith("Player") or "Triggered" in eid or "Unique" in eid:
            continue
        try:
            out = engine.eval_lua(CALC % lua_str(pob[eid]["name"]))
        except Exception as e:  # a skill the one-gem build cannot calculate
            calc["skipped"].append([eid, str(e)[:60]])
            continue
        if not out or out.get("radius") is None:
            calc["skipped"].append([eid, "no radius in output"])
            continue
        if out.get("id") != eid:  # PoB's main skill of the gem is another effect of it
            calc["skipped"].append([eid, "main skill is " + str(out.get("id"))])
            engine.eval_lua("table.remove(build.skillsTab.socketGroupList); return true")
            continue
        calc["checked"] += 1
        calc["match"] += out["radius"] == r
        calc["unit_match"] += abs(out["metres"] - r / per) < 1e-9
        if out["radius"] != r:
            calc["mismatch"].append([eid, r, out["radius"]])
        engine.eval_lua("table.remove(build.skillsTab.socketGroupList); return true")
    report = {"static": {"compared": compared, "equal": same, "diffs": diffs[:20], "diff_count": len(diffs), "pob_omits_constants": pob_omits},
              "calc": calc}
    text = json.dumps(report, indent=1)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    print(json.dumps({"static": [compared, same, len(diffs), len(pob_omits)], "calc": {k: (v if type(v) is int else len(v)) for k, v in calc.items()}}))
    return 0 if not diffs and not calc["mismatch"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
