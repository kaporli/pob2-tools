-- Dev-only PoB 0.26.0 oracle: which minions PoB names for each skill (data.skills[id].minionList) and the stats of those minions.
-- Writes NAMES_OUT as JSON {skills: {id: [minion ids]}, minions: {id: {name, life, damage, attackTime, damageSpread, ...}}}.
local dkjson = require("dkjson")
local out = { skills = {}, minions = {} }
for id, s in pairs(data.skills) do
	if type(s.minionList) == "table" and #s.minionList > 0 then
		local l = {}
		for _, m in ipairs(s.minionList) do l[#l + 1] = m end
		out.skills[id] = l
	end
end
for id, m in pairs(data.minions) do
	out.minions[id] = { name = m.name, life = m.life, damage = m.damage, attackTime = m.attackTime, damageSpread = m.damageSpread,
		armour = m.armour, evasion = m.evasion, baseDamageIgnoresAttackSpeed = m.baseDamageIgnoresAttackSpeed, skillList = m.skillList }
end
local f = assert(io.open(NAMES_OUT, "wb"))
f:write(dkjson.encode(out))
f:close()
