"""PoB scenarios with an ascendancy selected and all its nodes allocated (#246).

Usage: python run_asc.py <PoB checkout> <output dir>. Needs pob2-mcp on the path.
Writes pob_asc.json (per node: in PoB's calculation, mods PoB applies; one scenario with the wrong ascendancy
selected) and, for the defence audit, scenarios_asc_in.json (name, class, level, nodes PoB includes, no items)
with pob_asc_def.json (the defence outputs of runner_def.lua's field set, in check_defences.py's shape).
"""
import json
import sys
from pathlib import Path

from pob2mcp.engine import Pob2Engine

LEVEL = 90
DEF = ["Life", "Mana", "EnergyShield", "Spirit", "Armour", "Evasion", "Str", "Dex", "Int",
       "FireResist", "ColdResist", "LightningResist", "ChaosResist",
       "FireResistOverCap", "ColdResistOverCap", "LightningResistOverCap", "ChaosResistOverCap",
       "FireResistTotal", "ColdResistTotal", "LightningResistTotal", "ChaosResistTotal"]
LUA = r'''
local DEF = %s
local function rc() build.buildFlag = true runCallback("OnFrame") end
local function tags(mod)
  local out = {}
  for _, t in ipairs(mod) do
    local ks = {}
    for k, x in pairs(t) do ks[#ks+1] = k .. "=" .. tostring(type(x) == "table" and "tbl" or x) end
    table.sort(ks); out[#out+1] = table.concat(ks, ",")
  end
  return out
end
local function run(className, ascName, nodesOf)
  newBuild()
  build.characterLevelAutoMode = false
  build.characterLevel = %d
  local spec = build.spec
  local classId, ascId
  for i, c in pairs(spec.tree.classes) do
    if c.name == className then
      classId = i
      for j, a in pairs(c.classes or {}) do if a.name == ascName then ascId = j end end
    end
  end
  assert(classId and ascId, "no class/ascendancy " .. className .. "/" .. ascName)
  spec:SelectClass(classId)
  spec:SelectAscendClass(ascId)
  local ids = {}
  for id, node in pairs(spec.tree.nodes) do
    if node.ascendancyName == nodesOf and not node.isAscendancyStart then ids[#ids+1] = id end
  end
  table.sort(ids)
  for _, id in ipairs(ids) do
    local node = spec.nodes[id]
    node.alloc = true
    spec.allocNodes[id] = node
  end
  spec:BuildAllDependsAndPaths()
  rc() rc()
  local env = build.calcsTab.mainEnv
  local o = build.calcsTab.mainOutput
  local out = { class = className, ascendancy = ascName, nodes_of = nodesOf, selected = spec.curAscendClassName,
                level = build.characterLevel, nodes = {}, out = {} }
  for _, k in ipairs(DEF) do if type(o[k]) == "number" then out.out[k] = o[k] end end
  for _, id in ipairs(ids) do
    local node = spec.nodes[id]
    local mods = {}
    for _, m in ipairs(node.finalModList or {}) do
      mods[#mods+1] = { name = m.name, type = m.type, value = type(m.value) == "table" and "tbl" or m.value,
                        flags = m.flags, keywordFlags = m.keywordFlags, tags = tags(m) }
    end
    out.nodes[#out.nodes+1] = { id = id, name = node.dn, in_calc = env.allocNodes[id] ~= nil, mods = mods }
  end
  return out
end
local scenarios, wrong, list = {}, {}, {}
newBuild()
for _, c in pairs(build.spec.tree.classes) do
  for _, a in pairs(c.classes or {}) do if a.name ~= "None" then list[#list+1] = { c.name, a.name } end end
end
table.sort(list, function(a, b) return a[2] < b[2] end)
for _, p in ipairs(list) do scenarios[#scenarios+1] = run(p[1], p[2], p[2]) end
-- wrong ascendancy: the second ascendancy's nodes with the first selected
wrong[1] = run(list[2][1], list[2][2], list[3][2])
return { scenarios = scenarios, wrong_ascendancy = wrong }
''' % ("{" + ", ".join(f'"{k}"' for k in DEF) + "}", LEVEL)


def main(root, out):
    out = Path(out)
    r = Pob2Engine(root).eval_lua(LUA)
    scenarios = [s for s in r["scenarios"] if s.get("nodes")]
    for sc in r["wrong_ascendancy"]:
        sc["nodes"] = sc.get("nodes") or []
    (out / "pob_asc.json").write_text(json.dumps({"pob_version": "0.26.0", "tree_version": "1_0", "scenarios": scenarios,
                                                  "wrong_ascendancy": r["wrong_ascendancy"]}), encoding="utf-8")
    names = [f"asc {s['ascendancy']}" for s in scenarios]
    (out / "scenarios_asc_in.json").write_text(json.dumps({"scenarios": [
        {"name": n, "class": s["class"], "level": s["level"], "items": [],
         "nodes": [x["id"] for x in s["nodes"] if x["in_calc"]]} for n, s in zip(names, scenarios)]}), encoding="utf-8")
    (out / "pob_asc_def.json").write_text(json.dumps({"results": [
        {"name": n, "out": s["out"]} for n, s in zip(names, scenarios)]}), encoding="utf-8")
    print(len(scenarios), sum(len(s["nodes"]) for s in scenarios))


if __name__ == "__main__":
    main(*sys.argv[1:3])
