-- Dev-only PoB 0.26.0 oracle runner for keystones (#258). Runs each variant of KEYSTONE_IN (a JSON file) in the headless engine
-- and writes KEYSTONE_OUT: the hit and defence outputs. A variant: {name, class, level, skill, skill_level, gem_id?, nodes,
-- items: [{text}], supports, config, legality?}. Every node of `nodes` is allocated, keystones included. Derived from pob_jewel_runner.lua.
-- legality (#276): {main, off} item texts. The main hand is worn in Weapon 1; res.legality says whether PoB lets the off-hand item into
-- Weapon 2, and holds the attribute requirements PoB reads for the worn weapons (output "<Attr>RequirementsOn<slot>").
local dkjson = require("dkjson")
local function rc() build.buildFlag = true runCallback("OnFrame") end
local function readAll(p) local f = assert(io.open(p, "rb")) local s = f:read("*a") f:close() return s end
local PATS = { "Hit", "Min", "Max", "Crit", "Speed", "Accuracy", "Rate", "Time", "Average", "Mult", "Total", "Str$", "Dex$", "Int$", "Cost", "Effective", "Pen" }
local SKIP = { "Taken", "Pool", "Evade", "Block", "Ward", "Aegis", "Suppress", "Leech", "Recoup", "Regen", "Recovery", "Avoid", "Reserv", "Bypass", "Overwhelm", "NotHit", "Mana", "Spirit", "Charge", "Flask" }
local KEEP = { "Armour", "Evasion", "EnergyShield", "Life", "FireResist", "ColdResist", "LightningResist", "ChaosResist",
	"FireResistTotal", "ColdResistTotal", "LightningResistTotal", "ChaosResistTotal", "FireResistMax", "ColdResistMax",
	"LightningResistMax", "ChaosResistMax", "TotalEHP", "PhysicalMaximumHitTaken", "Mana", "Spirit", "Accuracy", "AccuracyHitChance",
	"HitChance", "CritChance", "CritMultiplier", "PreEffectiveCritChance", "CritEffect", "ChaosInoculation",
	"ManaCost", "ManaRegenRecovery", "ManaPerSecondCost", "TotalNumberOfHits", "LifeRegen", "EnergyShieldRecharge", "EnergyShieldRechargeDelay", "GlobalWeaponAttributeRequirements", "GlobalItemAttributeRequirements" }
local function pick(o)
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
	for _, k in ipairs(KEEP) do if type(o[k]) == "number" then r[k] = o[k] end end
	return r
end
local function classId(name)
	for i, c in pairs(build.spec.tree.classes) do if c.name == name then return i end end
	error("no class " .. name)
end
local function modStr(m)
	local tags = {}
	for _, t in ipairs(m) do if type(t) == "table" and t.type then tags[#tags + 1] = t.type end end
	return m.name .. "|" .. m.type .. "|" .. tostring(type(m.value) == "table" and "tbl" or m.value) .. "|f" .. tostring(m.flags) .. "|k" .. tostring(m.keywordFlags) .. (#tags > 0 and ("|" .. table.concat(tags, ",")) or "")
end
local function addItem(text, noAuto)
	build.itemsTab:CreateDisplayItemFromRaw(text, true)
	assert(build.itemsTab.displayItem, "item parse failed")
	build.itemsTab:AddDisplayItem(noAuto)
	return build.itemsTab.items[build.itemsTab.itemOrderList[#build.itemsTab.itemOrderList]]
end

function RunVariant(sc)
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
	for _, it in ipairs(sc.items or {}) do addItem(it.text, false) end
	local gid = sc.gem_id
	if not gid then
		local hits = {}
		for id, g in pairs(data.gems) do if g.name == sc.skill then hits[#hits + 1] = id end end
		if #hits == 1 then gid = hits[1] end
	end
	local gems = { { nameSpec = sc.skill, gemId = gid, level = sc.skill_level or 1, quality = 0, enabled = true, count = 1, enableGlobal1 = true } }
	for _, s in ipairs(sc.supports or {}) do
		gems[#gems + 1] = { nameSpec = s, level = 1, quality = 0, enabled = true, count = 1, enableGlobal1 = true }
	end
	local g = { label = "main", enabled = true, gemList = gems }
	table.insert(build.skillsTab.socketGroupList, g)
	build.skillsTab:ProcessSocketGroup(g)
	build.mainSocketGroup = #build.skillsTab.socketGroupList
	local parsed = {}
	local ids = {}
	for _, id in ipairs(sc.nodes or {}) do ids[#ids + 1] = id end
	for _, id in ipairs(ids) do
		local node = assert(build.spec.nodes[id], "no node " .. id)
		node.alloc = true
		build.spec.allocNodes[id] = node
	end
	build.itemsTab:UpdateSockets()
	rc()
	rc()
	local legality
	if sc.legality then
		local main = addItem(sc.legality.main, true)
		build.itemsTab.slots["Weapon 1"]:SetSelItemId(main.id)
		rc()
		local off = addItem(sc.legality.off, true)
		local valid = build.itemsTab:IsItemValidForSlot(off, "Weapon 2") and true or false
		build.itemsTab.slots["Weapon 2"]:SetSelItemId(off.id)
		rc()
		rc()
		legality = { valid = valid, req = {} }
		for k, v in pairs(build.calcsTab.mainOutput) do
			if type(v) == "number" and k:find("RequirementsOn") then legality.req[k] = v end
		end
	end
	local o = build.calcsTab.mainOutput
	local res = { out = pick(o), jewels = parsed, socketed = {}, resist_max = {}, legality = legality }
	if o.MainHand then res.out_mainhand = pick(o.MainHand) end
	local mdb = build.calcsTab.mainEnv.modDB
	for _, elem in ipairs({ "Fire", "Cold", "Lightning", "Chaos" }) do
		local elemental = elem ~= "Chaos"
		res.resist_max[elem] = math.min(data.misc.MaxResistCap, mdb:Sum("BASE", nil, elem .. "ResistMax", elemental and "ElementalResistMax" or nil))
	end
	for nodeId, slot in pairs(build.itemsTab.sockets) do
		if slot.selItemId and slot.selItemId > 0 then res.socketed[#res.socketed + 1] = { node = nodeId, inactive = slot.inactive and true or false } end
	end
	return res
end

local inp = dkjson.decode(readAll(KEYSTONE_IN))
local results = {}
for _, sc in ipairs(inp.variants) do
	local ok, r = pcall(RunVariant, sc)
	if ok then r.name = sc.name results[#results + 1] = r else results[#results + 1] = { name = sc.name, error = tostring(r) } end
end
local sockets = {}
for id, node in pairs(build.spec.nodes) do if node.isJewelSocket then sockets[#sockets + 1] = id end end
table.sort(sockets)
local f = assert(io.open(KEYSTONE_OUT, "wb"))
f:write(dkjson.encode({ results = results, sockets = sockets }))
f:close()
return { n = #results }
