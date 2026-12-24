-- Dev-only PoB 0.26.0 oracle runner for minions (#330). Runs each variant of MINION_IN (a JSON file) in the headless engine and
-- writes MINION_OUT: the minion actor's life and attack outputs. A variant: {name, class, level, skill, skill_level, supports?,
-- mods?, minion_skill?, monster?, gem?}. `minion_skill`: the number of the minion's own skill. `monster`: the id of the spectre or tamed beast, `gem` its gem id. `mods` is the text of custom modifiers (one per line). `others`: more
-- skills ({name, level}, ...), each in its own group; `config`: {config option: value}; `player`: the skill needs no minion, and `own` is the player's output. Derived from pob_keystone_runner.lua.
local dkjson = require("dkjson")
local function rc() build.buildFlag = true runCallback("OnFrame") end
local function readAll(p) local f = assert(io.open(p, "rb")) local s = f:read("*a") f:close() return s end
local function classId(name)
	for i, c in pairs(build.spec.tree.classes) do if c.name == name then return i end end
	error("no class " .. name)
end
local KEEP = { "Life", "Armour", "Evasion", "EnergyShield", "FireResist", "ColdResist", "LightningResist", "ChaosResist",
	"Accuracy", "TotalDPS", "AverageDamage", "AverageHit", "Speed", "HitSpeed", "CritChance", "CritMultiplier", "HitChance",
	"PhysicalMinBase", "PhysicalMaxBase",
	-- a spell has no hand: its hit is on the output itself
	"PhysicalMin", "PhysicalMax", "FireMin", "FireMax", "ColdMin", "ColdMax", "LightningMin", "LightningMax", "ChaosMin", "ChaosMax",
	"PhysicalEffMult", "FireEffMult", "ColdEffMult", "LightningEffMult", "ChaosEffMult" }
local HIT = { "PhysicalMin", "PhysicalMax", "PhysicalHitAverage", "AverageHit", "AverageDamage", "HitChance", "CritChance", "CritMultiplier",
	"PhysicalMinBase", "PhysicalMaxBase", "FireMinBase", "FireMaxBase", "PhysicalEffMult", "FireEffMult", "FireMin", "FireMax", "ColdMin", "ColdMax", "LightningMin", "LightningMax", "ChaosMin", "ChaosMax", "Accuracy", "Speed" }
local function pick(o)
	local r = {}
	for _, k in ipairs(KEEP) do
		if type(o[k]) == "number" then r[k] = o[k]
		elseif type(o[k]) == "table" then
			r[k] = {}
			for kk, v in pairs(o[k]) do if type(v) == "number" then r[k][kk] = v end end
		end
	end
	if type(o.MainHand) == "table" then
		r.MainHand = {}
		for _, k in ipairs(HIT) do if type(o.MainHand[k]) == "number" then r.MainHand[k] = o.MainHand[k] end end
	end
	return r
end

function RunVariant(sc)
	main.defaultItemQuality = 0
	newBuild()
	build.characterLevelAutoMode = false
	build.characterLevel = sc.level
	build.spec:SelectClass(classId(sc.class))
	build.characterLevelAutoMode = false
	build.characterLevel = sc.level
	build.configTab.input.customMods = sc.mods or ""
	for k, v in pairs(sc.config or {}) do build.configTab.input[k] = v end
	build.configTab:BuildModList()
	build.configTab:UpdateLevel()
	if sc.monster then
		build.spectreList, build.beastList = { sc.monster }, { sc.monster }
	end
	local gid = sc.gem
	for id, g in pairs(data.gems) do if not sc.gem and g.name == sc.skill then gid = id end end
	local gems = { { nameSpec = sc.skill, gemId = gid, level = sc.skill_level or 1, quality = 0, enabled = true, count = 1, enableGlobal1 = true,
		skillMinionSkill = sc.minion_skill, skillMinionSkillCalcs = sc.minion_skill,
		skillMinion = sc.monster, skillMinionCalcs = sc.monster } }
	for _, s in ipairs(sc.supports or {}) do
		gems[#gems + 1] = { nameSpec = s, level = 1, quality = 0, enabled = true, count = 1, enableGlobal1 = true }
	end
	local g = { label = "main", enabled = true, gemList = gems }
	table.insert(build.skillsTab.socketGroupList, g)
	build.skillsTab:ProcessSocketGroup(g)
	local main_group = #build.skillsTab.socketGroupList
	for _, other in ipairs(sc.others or {}) do
		local id
		for k, d in pairs(data.gems) do if d.name == other[1] then id = k end end
		assert(id, "no gem " .. other[1])
		local extra = { label = other[1], enabled = true, gemList = { { nameSpec = other[1], gemId = id, level = other[2], quality = 0, enabled = true, count = 1, enableGlobal1 = true } } }
		table.insert(build.skillsTab.socketGroupList, extra)
		build.skillsTab:ProcessSocketGroup(extra)
	end
	build.mainSocketGroup = main_group
	build.itemsTab:UpdateSockets()
	rc()
	rc()
	local env = build.calcsTab.mainEnv
	if sc.player then return { own = pick(build.calcsTab.mainOutput) } end
	local m = env.player.mainSkill and env.player.mainSkill.minion
	assert(m, "no minion on the main skill")
	local out = m.output or {}
	local o = build.calcsTab.mainOutput
	local res = { level = m.level, type = m.type, effect = m.mainSkill and m.mainSkill.activeEffect and m.mainSkill.activeEffect.grantedEffect.id, minion = pick(m.output or {}), player = {},
		life_table = m.lifeTable and m.lifeTable[m.level], damage_mult = m.minionData and m.minionData.damage,
		life_mult = m.minionData and m.minionData.life, attack_time = m.minionData and m.minionData.attackTime, weapon = m.weaponData1 }
	local ed = env.enemy and env.enemy.modDB
	if ed then
		res.enemy = { armour = ed:Sum("BASE", nil, "Armour"), level = env.enemyLevel }
		for _, e in ipairs({ "Fire", "Cold", "Lightning", "Chaos" }) do res.enemy[e:lower()] = ed:Sum("BASE", nil, e .. "Resist") end
	end
	for _, k in ipairs({ "ActiveMinionLimit", "SummonedMinionsPerCast", "SpiritReserved", "Duration", "SkillDuration", "Spirit" }) do
		if type(o[k]) == "number" then res.player[k] = o[k] end
	end
	return res
end

local inp = dkjson.decode(readAll(MINION_IN))
local results = {}
for _, sc in ipairs(inp.variants) do
	local ok, r = pcall(RunVariant, sc)
	if ok then r.name = sc.name results[#results + 1] = r else results[#results + 1] = { name = sc.name, error = tostring(r) } end
end
local f = assert(io.open(MINION_OUT, "wb"))
f:write(dkjson.encode({ results = results }))
f:close()
return { n = #results }
