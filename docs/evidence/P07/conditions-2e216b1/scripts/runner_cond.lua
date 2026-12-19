-- Runs scenarios_cond_in.json in the PoB2 headless engine, condition off then on, writes pob_cond_<MODE>_raw.json.
-- Globals (set before dofile): SCEN_DIR, MODE = "hit" or "def". One scenario at a time, one engine process per mode.
local dkjson = require("dkjson")
local DIR = (SCEN_DIR or os.getenv("SCEN_DIR")):gsub("\\", "/"):gsub("/*$", "/")
local MODE = assert(MODE)

local function rc() build.buildFlag = true runCallback("OnFrame") end
local function readAll(p) local f = assert(io.open(p, "rb")) local s = f:read("*a") f:close() return s end

local PATS = { "Hit", "Min", "Max", "Crit", "Speed", "Accuracy", "Rate", "Time", "Average", "Mult", "Total", "Str$", "Dex$", "Int$", "Cost", "Effective", "Pen" }
local SKIP = { "Taken", "Resist", "Reduction", "Pool", "Evade", "Block", "Ward", "Aegis", "Suppress", "Leech", "Recoup", "Regen", "Recovery", "Avoid", "Reserv", "Bypass", "Overwhelm", "NotHit", "Armour", "Life", "Mana", "EnergyShield", "Charge", "Flask", "Dot", "Stun", "Ignite", "Bleed", "Poison", "Freeze", "Shock", "Chill", "Impale", "Spirit", "Loot", "LightRadius", "Movement", "Totem", "Warcry", "Presence", "Surrounded", "Duration", "Weapon" }
local function pickHit(o)
	local r = {}
	for k, v in pairs(o) do
		if type(v) == "number" then
			local ok = false
			for _, p in ipairs(PATS) do if k:find(p) then ok = true break end end
			if ok then for _, s in ipairs(SKIP) do if k:find(s) then ok = false break end end end
			if k == "TotalDPS" or k == "AverageDamage" or k == "CombinedDPS" or k == "Speed" or k == "HitSpeed" then ok = true end
			if ok then r[k] = v end
		end
	end
	return r
end

local DEF = { "Life", "Mana", "EnergyShield", "Spirit", "Armour", "Evasion", "Str", "Dex", "Int",
  "FireResist", "ColdResist", "LightningResist", "ChaosResist",
  "FireResistOverCap", "ColdResistOverCap", "LightningResistOverCap", "ChaosResistOverCap",
  "FireResistTotal", "ColdResistTotal", "LightningResistTotal", "ChaosResistTotal",
  "PhysicalDamageReduction", "EvadeChance", "MeleeEvadeChance", "ProjectileEvadeChance",
  "TotalEHP", "LifeUnreserved", "ManaUnreserved", "EnergyShieldRecoveryCap",
  "PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken", "LightningMaximumHitTaken", "ChaosMaximumHitTaken",
  "BlockChance", "SpellBlockChance", "Ward", "MissingFireResist", "MissingColdResist", "MissingLightningResist", "MissingChaosResist",
  "LifeRegenRecovery", "ManaRegenRecovery", "EnergyShieldRegenRecovery", "LifeRecoveryRateMod", "ManaRecoveryRateMod",
  "EffectiveMovementSpeedMod", "MovementSpeedMod", "StunThreshold", "AilmentThreshold", "FireResistMax", "ColdResistMax", "LightningResistMax", "ChaosResistMax",
  "FireResistOverCap", "SuppressionChance", "DeflectChance", "PhysicalTakenHitMult", "FireTakenHitMult", "ColdTakenHitMult", "LightningTakenHitMult", "ChaosTakenHitMult" }
local function pickDef(o)
	local r = {}
	for _, k in ipairs(DEF) do if type(o[k]) == "number" then r[k] = o[k] end end
	return r
end

local function snapshot()
	local o = build.calcsTab.mainOutput
	local s = {}
	if MODE == "hit" then
		s.out = pickHit(o)
		if o.MainHand then s.out_mainhand = pickHit(o.MainHand) end
		if o.OffHand then s.out_offhand = pickHit(o.OffHand) end
	else
		s.out = pickDef(o)
		-- also the per-hand hit tables are not a defence output
	end
	return s
end

local function same(a, b)
	if type(a) ~= "table" or type(b) ~= "table" then return a == b end
	for k, v in pairs(a) do if not same(v, b[k]) then return false end end
	for k, v in pairs(b) do if a[k] == nil then return false end end
	return true
end

local function diff(a, b, path, out)
	for k, v in pairs(a) do
		local p = path .. "/" .. k
		if type(v) == "table" then diff(v, b[k] or {}, p, out)
		elseif v ~= b[k] then out[#out + 1] = { field = p, off = v, on = b[k] } end
	end
	for k, v in pairs(b) do
		if type(v) ~= "table" and a[k] == nil then out[#out + 1] = { field = path .. "/" .. k, off = nil, on = v } end
	end
end

local function classId(name)
	for i, c in pairs(build.spec.tree.classes) do if c.name == name then return i end end
	error("no class " .. name)
end

local function setConfig(vars)
	for k, v in pairs(vars) do build.configTab.input[k] = v end
	build.configTab:BuildModList()
end

function RunScenario(sc)
	main.defaultItemQuality = 0
	newBuild()
	build.characterLevelAutoMode = false
	build.characterLevel = sc.level
	build.spec:SelectClass(classId(sc.class))
	build.characterLevelAutoMode = false
	build.characterLevel = sc.level
	for k, v in pairs(sc.config or {}) do build.configTab.input[k] = v end
	build.configTab:BuildModList()
	build.configTab:UpdateLevel()
	for _, it in ipairs(sc.items or {}) do
		build.itemsTab:CreateDisplayItemFromRaw(it.text, true)
		assert(build.itemsTab.displayItem, "item parse failed")
		build.itemsTab:AddDisplayItem(false)
	end
	if MODE == "hit" then
		local gid = sc.gem_id
		if not gid then
			local hits = {}
			for id, g in pairs(data.gems) do if g.name == sc.skill then hits[#hits + 1] = id end end
			if #hits == 1 then gid = hits[1] end
		end
		local gems = { { nameSpec = sc.skill, gemId = gid, level = sc.skill_level or 1, quality = 0, enabled = true, count = 1, enableGlobal1 = true } }
		local g = { label = "main", enabled = true, gemList = gems }
		table.insert(build.skillsTab.socketGroupList, g)
		build.skillsTab:ProcessSocketGroup(g)
		build.mainSocketGroup = #build.skillsTab.socketGroupList
	end
	for _, id in ipairs(sc.nodes or {}) do
		local node = assert(build.spec.nodes[id], "no node " .. id)
		node.alloc = true
		build.spec.allocNodes[id] = node
	end
	local res = { vars = sc.config_on }
	local offVars, onVars = {}, {}
	for k, v in pairs(sc.config_on) do
		onVars[k] = v
		offVars[k] = (type(v) == "number") and 0 or false
	end
	setConfig(offVars)
	rc()
	local off1 = snapshot()
	rc()
	local off2 = snapshot()
	res.off = off2
	res.off_stable = same(off1, off2)
	setConfig(onVars)
	rc()
	local on1 = snapshot()
	rc()
	local on2 = snapshot()
	res.on = on2
	res.on_stable = same(on1, on2)
	setConfig(offVars)
	rc()
	res.off_again_equal = same(snapshot(), off2)
	local d = {}
	diff(off2, on2, "", d)
	res.changed = d
	local env = build.calcsTab.mainEnv
	local o = build.calcsTab.mainOutput
	res.nodes_counted = 0
	for _, id in ipairs(sc.nodes or {}) do if env.allocNodes and env.allocNodes[id] then res.nodes_counted = res.nodes_counted + 1 end end
	res.char_level = build.characterLevel
	res.class = build.spec.curClassName
	local its = {}
	for slotName, slot in pairs(build.itemsTab.slots) do
		local id = slot.selItemId
		if id and id > 0 and build.itemsTab.items[id] then
			local item = build.itemsTab.items[id]
			local lines = {}
			for _, l in ipairs(item.explicitModLines or {}) do lines[#lines + 1] = l.line end
			its[#its + 1] = { slot = slotName, base = item.baseName, explicit = lines }
		end
	end
	res.items_parsed = its
	if MODE == "hit" then
		local ps = env.player.mainSkill
		res.skill = ps.activeEffect.grantedEffect.name
		res.gem_level_used = ps.activeEffect.srcInstance and ps.activeEffect.srcInstance.level
		res.kind = o.MainHand and "attack" or "spell"
	end
	res.enemy_level = env.enemyLevel
	return res
end

local inp = dkjson.decode(readAll(DIR .. "scenarios_cond_in.json"))
local results = {}
for _, sc in ipairs(inp.scenarios) do
	local ok, r = pcall(RunScenario, sc)
	if ok then r.name = sc.name results[#results + 1] = r else results[#results + 1] = { name = sc.name, error = tostring(r) } end
end
local f = assert(io.open(DIR .. "pob_cond_" .. MODE .. "_raw.json", "wb"))
f:write(dkjson.encode({ results = results }))
f:close()
return { n = #results, errors = (function() local e = {} for _, r in ipairs(results) do if r.error then e[#e + 1] = r.name .. ": " .. r.error end end return e end)() }
