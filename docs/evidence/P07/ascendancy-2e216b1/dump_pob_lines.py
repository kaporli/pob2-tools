"""Dump PoB's per-line parse of every passive tree node (pob_lines.json) and its flag bits (pob_flags.json).

Usage: python dump_pob_lines.py <PoB checkout> <output dir>. Needs pob2-mcp on the path. The checkout's git
commit is recorded as pob_commit. Each sd line of a node
lists the mods PoB parsed from it, with `extra` when text was left unparsed and `combined` when the line was
merged with the next ones.
"""
import json
import subprocess
import sys
from pathlib import Path

from pob2mcp.engine import Pob2Engine

LUA = r'''
newBuild()
local out = {}
for id, node in pairs(build.spec.tree.nodes) do
  local lines = {}
  for i, line in ipairs(node.sd or {}) do
    local m = node.mods and node.mods[i]
    local mods = {}
    for _, mod in ipairs(m and m.list or {}) do
      local tags = {}
      for _, t in ipairs(mod) do
        local ks = {}
        for k, x in pairs(t) do ks[#ks+1] = k .. "=" .. tostring(type(x) == "table" and "tbl" or x) end
        table.sort(ks)
        tags[#tags+1] = table.concat(ks, ",")
      end
      mods[#mods+1] = { name = mod.name, type = mod.type, value = type(mod.value) == "table" and "tbl" or mod.value,
                        flags = mod.flags, keywordFlags = mod.keywordFlags, tags = tags }
    end
    lines[#lines+1] = { sd = line, mods = mods, extra = m and m.extra or nil, combined = m and m.combined or nil }
  end
  out[#out+1] = { id = node.id, name = node.name, asc = node.ascendancyName, lines = lines,
    kind = (node.isKeystone and "keystone") or (node.isNotable and "notable") or (node.type == "ClassStart" and "start")
           or (node.isAscendancyStart and "ascstart") or "small" }
end
return { nodes = out, version = build.spec.treeVersion, pob = launch.versionNumber }
'''


def main(root, out):
    e = Pob2Engine(root)
    r = e.eval_lua(LUA)
    out = Path(out)
    (out / "pob_lines.json").write_text(json.dumps(
        {"pob_version": r["pob"], "pob_commit": subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip(),
         "tree_version": r["version"], "nodes": r["nodes"]}), encoding="utf-8")
    flags = e.eval_lua("return {ModFlag = ModFlag, KeywordFlag = KeywordFlag}")
    (out / "pob_flags.json").write_text(json.dumps(flags), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:3])
