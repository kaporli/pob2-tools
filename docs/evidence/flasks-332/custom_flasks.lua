-- Items of cases.json built in PoB 0.26.0 (2e216b1); writes pob_flasks.json with each item's flaskData.
local dkjson = require("dkjson")
local DIR = SCEN_DIR or os.getenv("SCEN_DIR") or "./"
local fh = assert(io.open(DIR .. "cases.json", "rb"))
local cases = dkjson.decode(fh:read("*a"))
fh:close()
local out = {}
for _, c in ipairs(cases) do
	local raw = "Rarity: MAGIC\n" .. c.base .. "\n" .. c.base .. "\nQuality: " .. tostring(c.quality or 0) .. "\n" .. table.concat(c.lines, "\n") .. "\n"
	build.itemsTab:CreateDisplayItemFromRaw(raw, true)
	local item = build.itemsTab.displayItem
	local row = { name = c.name, base = c.base, parsed = item ~= nil }
	if item then
		local fd = item.flaskData or {}
		if item.base.charm then fd = item.charmData or {} end
		row.quality = item.quality
		local b = item.base and (item.base.flask or item.base.charm) or {}
		row.base_data = { life = b.life, mana = b.mana, duration = b.duration, chargesUsed = b.chargesUsed, chargesMax = b.chargesMax }
		row.data = {}
		for k, v in pairs(fd) do
			if type(v) == "number" then row.data[k] = v end
		end
		row.mods = {}
		for _, m in ipairs(item.explicitModLines or {}) do row.mods[#row.mods + 1] = { line = m.line, extra = m.extra } end
	end
	out[#out + 1] = row
end
local w = assert(io.open(DIR .. "pob_flasks.json", "wb"))
w:write(dkjson.encode(out, { indent = true, keyorder = nil }))
w:close()
return #out
