-- Dev-only PoB 0.26.0 oracle runner for switchable passive nodes (#289). Reads SWITCH_IN (JSON) and writes SWITCH_OUT.
-- Output: `options` (every switchable tree node: its option per class or ascendancy key: id, name, text lines) and, per
-- variant {name, class, ascendancy?, nodes}, the mods PoB reads from each allocated node after the class (and ascendancy) is
-- selected, plus the energy shield outputs. A MinionModifier is reported with its inner mod and minion = true.
local dkjson = require("dkjson")
local function rc() build.buildFlag = true runCallback("OnFrame") end
local function readAll(p) local f = assert(io.open(p, "rb")) local s = f:read("*a") f:close() return s end

local function classId(name)
	for i, c in pairs(build.spec.tree.classes) do if c.name == name then return i end end
	error("no class " .. name)
end
local function ascendId(class, name)
	for i, a in pairs(build.spec.tree.classes[class].classes) do if a.name == name then return i, a end end
	error("no ascendancy " .. name)
end
local function modRow(m)
	local minion = false
	if m.name == "MinionModifier" and type(m.value) == "table" and m.value.mod then m = m.value.mod minion = true end
	local tags = {}
	for _, t in ipairs(m) do if type(t) == "table" and t.type then tags[#tags + 1] = t.type end end
	return { name = m.name, type = m.type, value = type(m.value) == "table" and "tbl" or m.value, flags = m.flags,
		keywordFlags = m.keywordFlags, tags = tags, minion = minion }
end
local function modsOf(node)
	local out = {}
	for _, m in ipairs(node.modList or {}) do out[#out + 1] = modRow(m) end
	return out
end

local function options()
	local out = {}
	for id, node in pairs(build.spec.tree.nodes) do
		if node.isSwitchable then
			local opts = {}
			for key, o in pairs(node.options) do
				opts[key] = { id = o.id, name = o.dn, lines = o.sd, mods = modsOf(o) }
			end
			out[#out + 1] = { id = id, name = node.dn, options = opts }
		end
	end
	table.sort(out, function(a, b) return a.id < b.id end)
	return out
end

local function addItem(text)
	build.itemsTab:CreateDisplayItemFromRaw(text, true)
	assert(build.itemsTab.displayItem, "item parse failed")
	build.itemsTab:AddDisplayItem(true)
	return build.itemsTab.items[build.itemsTab.itemOrderList[#build.itemsTab.itemOrderList]]
end

local KEEP = { "Life", "EnergyShield", "EnergyShieldRecharge", "EnergyShieldRechargeDelay", "LifeRegenRecovery", "Mana" }
function RunVariant(sc)
	newBuild()
	build.characterLevelAutoMode = false
	build.characterLevel = sc.level or 90
	local okc = pcall(classId, sc.class)
	if not okc then return { skipped = "PoB has no class " .. sc.class } end
	build.spec:SelectClass(classId(sc.class))
	local asc = nil
	if sc.ascendancy then
		local i, a = ascendId(classId(sc.class), sc.ascendancy)
		build.spec:SelectAscendClass(i)
		asc = { id = a.id, internalId = a.internalId, name = a.name }
	end
	build.characterLevel = sc.level or 90
	build.configTab:BuildModList()
	build.configTab:UpdateLevel()
	local present, missing = {}, {}
	for _, id in ipairs(sc.nodes or {}) do
		local node = build.spec.nodes[id]
		if node then
			node.alloc = true
			build.spec.allocNodes[id] = node
			present[#present + 1] = id
		else
			missing[#missing + 1] = id
		end
	end
	if sc.item then
		local it = addItem(sc.item.text)
		build.itemsTab.slots[sc.item.slot]:SetSelItemId(it.id)
	end
	rc()
	rc()
	local res = { nodes = {}, out = {}, ascendancy = asc, missing = missing }
	for _, id in ipairs(present) do
		local node = build.spec.nodes[id]
		res.nodes[tostring(id)] = { name = node.dn, mods = modsOf(node), lines = node.sd }
	end
	local o = build.calcsTab.mainOutput
	for _, k in ipairs(KEEP) do if type(o[k]) == "number" then res.out[k] = o[k] end end
	return res
end

local inp = dkjson.decode(readAll(SWITCH_IN))
newBuild()
local results = {}
for _, sc in ipairs(inp.variants) do
	local ok, r = pcall(RunVariant, sc)
	if ok then r.name = sc.name results[#results + 1] = r else results[#results + 1] = { name = sc.name, error = tostring(r) } end
end
newBuild()
local f = assert(io.open(SWITCH_OUT, "wb"))
f:write(dkjson.encode({ options = options(), results = results, classes = (function()
	local t = {}
	for _, c in pairs(build.spec.tree.classes) do t[#t + 1] = c.name end
	table.sort(t)
	return t
end)() }))
f:close()
return { n = #results }
