-- Runs scenarios from scenarios_lex_in.json inside the PoB2 headless engine, writes pob_raw.json.
local dkjson = require("dkjson")
local DIR = SCEN_DIR or os.getenv("SCEN_DIR") or "./"
local OUTDIR = DIR

local function rc() build.buildFlag = true runCallback("OnFrame") end

local function readAll(p) local f = assert(io.open(p, "rb")) local s = f:read("*a") f:close() return s end

local function flatNum(t)
	local r = {}
	if not t then return r end
	for k, v in pairs(t) do
		local tv = type(v)
		if tv == "number" or tv == "string" or tv == "boolean" then r[tostring(k)] = v end
	end
	return r
end

local PATS = { "Hit", "Min", "Max", "Crit", "Speed", "Accuracy", "Rate", "Time", "Average", "Mult", "Total", "Str$", "Dex$", "Int$", "Cost", "Effective", "Pen" }
local SKIP = { "Taken", "Resist", "Reduction", "Pool", "Evade", "Block", "Ward", "Aegis", "Suppress", "Leech", "Recoup", "Regen", "Recovery", "Avoid", "Reserv", "Bypass", "Overwhelm", "NotHit", "Armour", "Life", "Mana", "EnergyShield", "Charge", "Flask", "Dot", "Stun", "Ignite", "Bleed", "Poison", "Freeze", "Shock", "Chill", "Impale", "Spirit", "Loot", "LightRadius", "Movement", "Totem", "Warcry", "Presence", "Surrounded", "Duration", "Weapon" }

local DEF = { "Life", "Mana", "EnergyShield", "Spirit", "Armour", "Evasion", "Str", "Dex", "Int",
  "FireResist", "ColdResist", "LightningResist", "ChaosResist",
  "FireResistOverCap", "ColdResistOverCap", "LightningResistOverCap", "ChaosResistOverCap",
  "FireResistTotal", "ColdResistTotal", "LightningResistTotal", "ChaosResistTotal",
  "PhysicalDamageReduction", "EvadeChance", "MeleeEvadeChance", "ProjectileEvadeChance",
  "TotalEHP", "LifeUnreserved", "ManaUnreserved", "EnergyShieldRecoveryCap",
  "PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken", "LightningMaximumHitTaken", "ChaosMaximumHitTaken",
  "BlockChance", "SpellBlockChance", "Ward",
  "MissingFireResist", "MissingColdResist", "MissingLightningResist", "MissingChaosResist" }
local function pick(o)
	local r = {}
	for _, k in ipairs(DEF) do if type(o[k]) == "number" then r[k] = o[k] end end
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
	for _, id in ipairs(sc.nodes or {}) do
		local node = assert(build.spec.nodes[id], "no node " .. id)
		node.alloc = true
		build.spec.allocNodes[id] = node
	end
	rc()
	local out1 = build.calcsTab.mainOutput
	local first = pick(out1)
	rc()
	local env = build.calcsTab.mainEnv
	local o = build.calcsTab.mainOutput
	local res = {}
	res.out = pick(o)
	if o.MainHand then res.out_mainhand = pick(o.MainHand) end
	if o.OffHand then res.out_offhand = pick(o.OffHand) end
	local second = pick(o)
	res.verify_stable = true
	for _, k in ipairs(DEF) do if first[k] ~= second[k] then res.verify_stable = false end end
	res.char_level = build.characterLevel
	res.class = build.spec.curClassName
	res.nodes_counted = 0
	local nodeInfo = {}
	for _, id in ipairs(sc.nodes or {}) do
		local n = env.allocNodes and env.allocNodes[id]
		if n then res.nodes_counted = res.nodes_counted + 1 end
		local ms = {}
		for _, m in ipairs(build.spec.nodes[id].finalModList or {}) do ms[#ms + 1] = modStr(m) end
		nodeInfo[#nodeInfo + 1] = { id = id, name = build.spec.nodes[id].dn, in_calc = n ~= nil, mods = ms }
	end
	res.node_info = nodeInfo
	-- items as PoB parsed them
	local its = {}
	for slotName, slot in pairs(build.itemsTab.slots) do
		local id = slot.selItemId
		if id and id > 0 and build.itemsTab.items[id] then
			local item = build.itemsTab.items[id]
			local lines = {}
			for _, l in ipairs(item.explicitModLines or {}) do lines[#lines + 1] = l.line end
			local imp = {}
			for _, l in ipairs(item.implicitModLines or {}) do imp[#imp + 1] = l.line end
			local mods = {}
			for _, m in ipairs(item.modList or {}) do mods[#mods + 1] = modStr(m) end
			its[#its + 1] = { slot = slotName, base = item.baseName, explicit = lines, implicit = imp, mods = mods, weapon = item.weaponData and item.weaponData[1] and flatNum(item.weaponData[1]) or nil }
		end
	end
	res.items_parsed = its
	-- enemy
	local db = env.enemyDB
	local en = { level = env.enemyLevel }
	for _, k in ipairs({ "PhysicalResist", "FireResist", "ColdResist", "LightningResist", "ChaosResist", "Armour", "Evasion", "PhysicalDamageReduction" }) do
		en[k] = db:Sum("BASE", nil, k)
	end
	en.is_boss = build.configTab.input.enemyIsBoss
	res.enemy = en
	local pm = env.modDB
	res.player_basic = { Str = o.Str, Dex = o.Dex, Int = o.Int, Accuracy = o.Accuracy, Life = o.Life }
	return res
end

local inp = dkjson.decode(readAll(DIR .. "scenarios_lex_in.json"))
local results = {}
for i, sc in ipairs(inp.scenarios) do
	local ok, r = pcall(RunScenario, sc)
	if ok then r.name = sc.name results[#results + 1] = r else results[#results + 1] = { name = sc.name, error = tostring(r) } end
end
local f = assert(io.open(OUTDIR .. "pob_lex_def_raw.json", "wb"))
f:write(dkjson.encode({ results = results }))
f:close()
return { n = #results, errors = (function() local e = {} for _, r in ipairs(results) do if r.error then e[#e + 1] = r.name .. ": " .. r.error end end return e end)() }
