-- Naked characters with the PoB quest reward options toggled. Usage: SCEN_DIR="<dir>/" return dofile(SCEN_DIR .. "campaign_rewards.lua")
local dkjson = require("dkjson")
local keys = {}
for _, q in ipairs(data.questRewards) do
  if q.useConfig ~= false and q.Stat then
    keys[#keys + 1] = { var = "quest" .. q.Description .. q.Area .. q.Info, stat = q.Stat, label = q.Description .. ": " .. q.Area }
  end
end
local fields = { "Life", "Mana", "Spirit", "Str", "Dex", "Int", "FireResist", "ColdResist", "LightningResist", "ChaosResist",
  "FireResistTotal", "ColdResistTotal", "LightningResistTotal", "ChaosResistTotal" }
local function run(class, level, off)
  local classId
  for id, c in pairs(build.spec.tree.classes) do if c.name == class then classId = id end end
  build.spec:SelectClass(classId)
  build.characterLevel = level
  local input = build.configTab.input
  input.characterLevel = level
  for _, k in ipairs(keys) do input[k.var] = not off[k.var] end
  build.configTab:BuildModList()
  build.buildFlag = true
  runCallback("OnFrame")
  local o = build.calcsTab.mainOutput
  local row = { class = class, level = level, off = {} }
  for v in pairs(off) do row.off[#row.off + 1] = v end
  table.sort(row.off)
  for _, f in ipairs(fields) do row[f] = o[f] end
  return row
end
local out = {}
for _, cl in ipairs({ { "Witch", 30 }, { "Warrior", 60 } }) do
  out[#out + 1] = run(cl[1], cl[2], {})
  local all = {}
  for _, k in ipairs(keys) do all[k.var] = true end
  out[#out + 1] = run(cl[1], cl[2], all)
  for _, k in ipairs(keys) do out[#out + 1] = run(cl[1], cl[2], { [k.var] = true }) end
end
local f = assert(io.open(SCEN_DIR .. "campaign_rewards.json", "wb"))
f:write(dkjson.encode({ source = "PoB " .. launch.versionNumber .. " headless, naked, quest reward options", options = keys, rows = out }, { indent = true }))
f:close()
return #out
