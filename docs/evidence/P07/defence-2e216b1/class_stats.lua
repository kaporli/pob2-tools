local dkjson = require("dkjson")
local out = {}
local fields = { "Life", "Mana", "EnergyShield", "Str", "Dex", "Int", "Accuracy", "Evasion", "Armour", "Spirit", "Ward" }
for classId, class in pairs(build.spec.tree.classes) do
  for _, lvl in ipairs({ 1, 30, 60, 90, 100 }) do
    build.spec:SelectClass(classId)
    build.characterLevel = lvl
    if build.configTab and build.configTab.input then build.configTab.input.characterLevel = lvl end
    build.buildFlag = true
    runCallback("OnFrame")
    local o = build.calcsTab.mainOutput
    local row = { class = class.name, class_id = classId, level = lvl, actual_level = build.characterLevel }
    for _, f in ipairs(fields) do row[f] = o[f] end
    out[#out + 1] = row
  end
end
local f = assert(io.open("" .. (SCEN_DIR or os.getenv("SCEN_DIR") or "./") .. "class_stats.json", "wb"))
f:write(dkjson.encode({ source = "PoB " .. launch.versionNumber .. " (2e216b1) headless, naked character", rows = out }, { indent = true }))
f:close()
return #out
