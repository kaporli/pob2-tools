local dkjson = require("dkjson")
local OUT = "" .. (SCEN_DIR or os.getenv("SCEN_DIR") or "./") .. "pob_def_custom.json"
local cases = {
  { "armour_1k", "+1000 to Armour" },
  { "armour_10k", "+10000 to Armour" },
  { "armour_50k_cap", "+50000 to Armour" },
  { "evasion_2k", "+2000 to Evasion Rating" },
  { "evasion_20k", "+20000 to Evasion Rating" },
  { "es_500", "+500 to maximum Energy Shield" },
  { "es_2k_life_1k", "+2000 to maximum Energy Shield\n+1000 to maximum Life" },
  { "res_capped", "+120% to all Elemental Resistances\n+75% to Chaos Resistance" },
  { "res_partial", "+40% to Fire Resistance\n+20% to Cold Resistance\n+10% to Chaos Resistance" },
  { "hybrid", "+5000 to Armour\n+5000 to Evasion Rating\n+800 to maximum Energy Shield\n+500 to maximum Life\n+80% to all Elemental Resistances" },
  { "inc_life_armour", "50% increased maximum Life\n100% increased Armour\n+2000 to Armour" },
  { "max_res", "+5% to maximum Fire Resistance\n+130% to Fire Resistance" },
}
local out = {}
local fields = { "Life", "Mana", "EnergyShield", "Armour", "Evasion",
  "FireResist", "ColdResist", "LightningResist", "ChaosResist", "FireResistTotal", "FireResistOverCap",
  "PhysicalDamageReduction", "EvadeChance", "TotalEHP", "NumberOfDamagingHits", "NumberOfMitigatedDamagingHits", "TotalNumberOfHits", "EHPSurvivalTime", "EnemyCritEffect",
  "PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken", "LightningMaximumHitTaken", "ChaosMaximumHitTaken" }
for _, enemy in ipairs({ "None", "Pinnacle" }) do
  for _, c in ipairs(cases) do
    newBuild()
    build.spec:SelectClass(1)
    build.configTab.input.customMods = c[2]
    build.configTab.input.enemyIsBoss = enemy
    build.configTab:BuildModList()
    build.buildFlag = true
    runCallback("OnFrame")
    local o = build.calcsTab.mainOutput
    local row = { name = c[1] .. "_" .. enemy, mods = c[2], enemy = enemy, class = "Witch", level = build.characterLevel }
    for _, f in ipairs(fields) do row[f] = o[f] end
    out[#out + 1] = row
  end
end
local f = assert(io.open(OUT, "wb"))
f:write(dkjson.encode({ source = "PoB " .. launch.versionNumber .. " (2e216b1) headless, Witch, custom modifiers", rows = out }, { indent = true }))
f:close()
return #out
