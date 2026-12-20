local dkjson = require("dkjson")
local OUT = "" .. (SCEN_DIR or os.getenv("SCEN_DIR") or "./") .. "pob_taken.json"
local B = "+3000 to Armour\n+4000 to Evasion Rating\n+600 to maximum Energy Shield\n+900 to maximum Life\n+40% to all Elemental Resistances\n+20% to Chaos Resistance\n"
local cases = {
  { "base", "" },
  { "block_20", "+20% to Block chance" },
  { "block_60_cap", "+60% to Block chance" },
  { "block_inc", "+20% to Block chance\n50% increased Block chance" },
  { "block_max", "+20% to Block chance\n+10% to maximum Block chance" },
  { "block_projectile", "+30% to Block chance\n+20% to Block chance against Projectiles" },
  { "taken_inc_20", "20% increased Damage Taken" },
  { "taken_red_20", "20% reduced Damage Taken" },
  { "taken_more_25", "25% more Damage Taken" },
  { "taken_less_30", "30% less Damage Taken" },
  { "taken_mix", "20% increased Damage Taken\n10% less Damage Taken\n15% reduced Physical Damage Taken\n20% reduced Fire Damage Taken\n10% increased Chaos Damage Taken" },
  { "taken_ele", "30% reduced Elemental Damage Taken" },
  { "taken_chaos", "40% reduced Chaos Damage Taken" },
  { "reduction_10", "10% additional Physical Damage Reduction" },
  { "deflect_1000", "+1000 to Deflection Rating" },
  { "deflect_evasion", "Gain Deflection Rating equal to 20% of Evasion Rating" },
  { "deflect_armour", "Gain Deflection Rating equal to 30% of Armour" },
  { "deflect_both", "Gain Deflection Rating equal to 25% of Evasion Rating\nGain Deflection Rating equal to 10% of Armour\n+300 to Deflection Rating" },
  { "deflect_big", "+20000 to Deflection Rating" },
  { "as_chaos_20", "20% of Physical Damage from Hits taken as Chaos Damage" },
  { "as_mix", "20% of Physical Damage from Hits taken as Chaos Damage\n25% of Physical Damage from Hits taken as Fire Damage" },
  { "as_ele", "30% of Fire Damage from Hits taken as Cold Damage" },
  { "recoup_life", "30% of Damage taken Recouped as Life" },
  { "recoup_all", "20% of Damage taken Recouped as Life, Mana and Energy Shield" },
  { "recoup_phys_life", "40% of Physical Damage taken Recouped as Life" },
  { "recoup_speed", "30% of Damage taken Recouped as Life\n50% increased Recoup speed" },
  { "life_on_block", "+20% to Block chance\n+100 Life gained when you Block" },
  { "es_on_block", "+20% to Block chance\n+60 Energy Shield when you Block" },
  { "mana_on_block", "+20% to Block chance\n+80 Mana gained when you Block" },
  { "all_on_block", "+35% to Block chance\n+150 Life gained when you Block\n+60 Energy Shield when you Block" },
  { "block_effect", "+40% to Block chance\nYou take 30% of damage from Blocked Hits" },
  { "block_max_cap", "+70% to Block chance\n+10% to maximum Block chance" },
  { "block_override", "+80% to Block chance\nMaximum Block chance is 75%" },
  { "deflect_inc", "Gain Deflection Rating equal to 20% of Evasion Rating\n+1000 to Deflection Rating\n50% increased Deflection Rating" },
  { "deflect_effect", "Gain Deflection Rating equal to 30% of Evasion Rating\nPrevent +20% of Damage from Deflected Hits" },
  { "as_ele_split", "30% of Fire Damage from Hits taken as Cold Damage\n-20% to Cold Resistance" },
  { "as_over", "70% of Physical Damage from Hits taken as Fire Damage\n60% of Physical Damage from Hits taken as Chaos Damage" },
  { "recoup_es_mana", "25% of Damage taken Recouped as Energy Shield\n15% of Damage taken Recouped as Mana\n20% of Damage taken Recouped as Life" },
  { "recoup_ele", "40% of Elemental Damage taken Recouped as Life\n30% of Physical Damage taken Recouped as Life\n10% of Chaos Damage taken Recouped as Life" },
  { "recoup_block", "+30% to Block chance\n30% of Damage taken Recouped as Life\n+100 Life gained when you Block" },
  { "recoup_4s", "30% of Damage taken Recouped as Life\nRecoup effects instead occur over 4 seconds" },
  { "combo", "+25% to Block chance\n10% reduced Damage Taken\n+500 to Deflection Rating\n15% of Physical Damage from Hits taken as Chaos Damage" },
}
local fields = { "Life", "Mana", "EnergyShield", "Armour", "Evasion", "FireResist", "ColdResist", "LightningResist", "ChaosResist", "DeflectionRating", "DeflectChance", "DeflectEffect",
  "BlockChance", "BlockChanceMax", "BlockChanceOverCap", "ProjectileBlockChance", "SpellBlockChance", "SpellProjectileBlockChance", "BlockEffect",
  "EffectiveBlockChance", "EffectiveProjectileBlockChance", "EffectiveSpellBlockChance", "EffectiveSpellProjectileBlockChance", "EffectiveAverageBlockChance",
  "ConfiguredDamageChance", "ConfiguredNotHitChance", "EvadeChance", "PhysicalDamageReduction", "TotalEHP", "NumberOfDamagingHits",
  "NumberOfMitigatedDamagingHits", "TotalNumberOfHits", "EHPSurvivalTime", "EnemyCritEffect", "totalTakenHit",
  "PhysicalTakenHit", "LightningTakenHit", "ColdTakenHit", "FireTakenHit", "ChaosTakenHit",
  "PhysicalTakenHitMult", "FireTakenHitMult", "ChaosTakenHitMult", "PhysicalAttackTakenHitMult", "PhysicalSpellTakenHitMult",
  "LifeRecoup", "ManaRecoup", "EnergyShieldRecoup", "anyRecoup", "TotalLifeRecoupRecovery", "TotalManaRecoupRecovery", "TotalEnergyShieldRecoupRecovery",
  "LifeRecoupRecoveryMax", "LifeRecoupRecoveryAvg", "ManaRecoupRecoveryMax", "EnergyShieldRecoupRecoveryMax", "PhysicalRecoupableDamageTaken", "FireRecoupableDamageTaken", "ChaosRecoupableDamageTaken", "LifeRecoveryRateMod", "LifeOnBlock", "EnergyShieldOnBlock", "ManaOnBlock",
  "PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken", "LightningMaximumHitTaken", "ChaosMaximumHitTaken",
  "PhysicalResistTakenHitMulti", "PhysicalAfterReductionTakenHitMulti" }
local out = {}
for _, enemy in ipairs({ "None", "Pinnacle" }) do
  for _, cat in ipairs({ "Melee", "Projectile", "Spell", "SpellProjectile" }) do
  for _, c in ipairs(cases) do
    newBuild()
    build.spec:SelectClass(1)
    build.configTab.input.customMods = B .. c[2]
    build.configTab.input.enemyIsBoss = enemy
    build.configTab.input.enemyDamageType = cat
    build.configTab:BuildModList()
    build.buildFlag = true
    runCallback("OnFrame")
    local o = build.calcsTab.mainOutput
    local row = { name = c[1] .. "_" .. cat .. "_" .. enemy, case = c[1], category = cat, mods = B .. c[2], extra = c[2], enemy = enemy, class = "Witch", level = build.characterLevel }
    local lvl = build.calcsTab.mainEnv.enemyLevel
    row.enemyLevel, row.monsterDamage, row.monsterAccuracy = lvl, data.monsterDamageTable[lvl], data.monsterAccuracyTable[lvl]
    for _, f in ipairs(fields) do row[f] = o[f] end
    out[#out + 1] = row
  end
  end
end
local f = assert(io.open(OUT, "wb"))
f:write(dkjson.encode({ source = "PoB " .. launch.versionNumber .. " (2e216b1) headless, Witch, custom modifiers", rows = out }, { indent = true }))
f:close()
return #out
