"""Capture three attack groups in separate native main-skill replays."""
from xml.etree import ElementTree as ET

from .live import replay, direct
from .live_groups import _active_skills, _root
from .live_pool import owned_pool

EXTRA = """
local o=build.calcsTab.mainOutput
local p=build.calcsTab.calcsEnv.player
local group=build.skillsTab.socketGroupList[build.mainSocketGroup]
local links={}
for _,a in ipairs(p.activeSkillList) do
    if a.socketGroup == group and a.activeEffect.grantedEffect.id == group.gemList[1].skillId then
        for _,e in ipairs(a.effectList) do table.insert(links,e.grantedEffect.id) end
    end
end
return {recharge=o.EnergyShieldRecharge,delay=o.EnergyShieldRechargeDelay,
        leech=o.LifeLeechAmountPerHit or 0,duration=o.LifeLeechDuration or 1,
        onhit=o.LifeOnHit or 0,onkill=o.LifeOnKill or 0,armour=o.Armour,
        avoid=o.MeleeEvadeChance,life_regen=o.LifeRegenRecovery,links=links}
"""


def capture(session, xml, budget):
    root = _root(xml)
    groups = _active_skills(root)
    pool = owned_pool(root)
    if pool["errors"]:
        raise ValueError("invalid equipment or grant")
    rows = {}
    for key, skill in (("stab", "MeleeDaggerDaggerPlayer"), ("fan", "EtherealKnivesPlayer"),
                       ("spin", "WhirlingBladesPlayer")):
        indices = [i for i, g in enumerate(groups, 1)
                   if g.find("Gem") is not None and g.find("Gem").get("skillId") == skill]
        if len(indices) != 1:
            raise ValueError("missing or ambiguous attack")
        index = indices[0]
        root.find("Build").set("mainSocketGroup", str(index))
        row, _ = replay(session, ET.tostring(root), pool["pool"], budget)
        row.update(session.engine.eval_lua(EXTRA))
        wanted = [g.get("skillId") for g in groups[index-1].findall("Gem")
                  if g.get("enabled", "true") == "true"]
        if not wanted or wanted[0] != skill or not set(wanted).issubset(row["links"]):
            raise ValueError("inactive attack or support")
        if not direct(row) or not row["accepted"]:
            raise ValueError("unsupported attack or reservation")
        rows[key] = row
    return rows
