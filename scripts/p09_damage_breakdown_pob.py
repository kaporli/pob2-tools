"""PoB side of the damage-per-use breakdown of the P09 reference candidate (#302). Oracle only, development tool.

Loads the seed export (docs/evidence/P09-T01.1/seed/export-flicker-main.xml) in PoB 0.26.0 (2e216b1, runs/p12-dev) headless through
`pob2mcp.engine.Pob2Engine` (not the MCP server), sets 5 Power Charges and reads the main hand's per-type damage chain, the enemy,
and the damage, critical, penetration and gain-as rows with their sources. `--tree-version 1_0` loads the same allocation on the
1.0 tree (nodes the tree lacks are dropped by PoB). The enemy is the export's Pinnacle boss preset; its armour, evasion and
resistances are read back and must equal `p09_flicker_benchmark.ENEMY`.

Usage: python scripts/p09_damage_breakdown_pob.py --pob-root runs/p12-dev --mcp ~/PycharmProjects/pob2-mcp --out pob-damage.json
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "docs" / "evidence" / "P09-T01.1" / "seed" / "export-flicker-main.xml"
TYPES = ("Physical", "Cold", "Fire", "Lightning", "Chaos")
LUA = """
local env=build.calcsTab.mainEnv
local sk=env.player.mainSkill
local ml=sk.skillModList
local cfg=sk.skillCfg
local o=env.player.output.MainHand
local r={sums={},mh={},enemy={}}
for k,v in pairs(o) do if type(v)=='number' then r.mh[k]=v end end
for _,T in ipairs({'Physical','Cold','Fire','Lightning','Chaos'}) do
  local nm={'Damage',T..'Damage','AttackDamage','MeleeDamage'}
  if T=='Cold' or T=='Fire' or T=='Lightning' then nm[#nm+1]='ElementalDamage' end
  r.sums[T..'_inc']=ml:Sum('INC',cfg,unpack(nm))
  r.sums[T..'_more']=ml:More(cfg,unpack(nm))
end
for _,k in ipairs({'Armour','Evasion','FireResist','ColdResist','LightningResist','ChaosResist'}) do r.enemy[k]=env.enemyDB:Sum('BASE',nil,k) end
r.enemy.level=env.enemyLevel
local function tab(kind,...)
  local out={}
  for _,t in ipairs(ml:Tabulate(kind,cfg,...)) do out[#out+1]={t.mod.name,t.value,t.mod.source or ''} end
  return out
end
r.inc=tab('INC','Damage','PhysicalDamage','ColdDamage','FireDamage','LightningDamage','ElementalDamage','AttackDamage')
r.inc_melee=tab('INC','MeleeDamage')
r.more=tab('MORE','Damage','PhysicalDamage','ColdDamage','FireDamage','LightningDamage','ElementalDamage','AttackDamage','MeleeDamage')
r.pen=tab('BASE','PhysicalPenetration','ColdPenetration','FirePenetration','LightningPenetration','ElementalPenetration')
r.crit_inc=tab('INC','CritChance'); r.crit_base=tab('BASE','CritChance','CritMultiplier'); r.crit_mult_inc=tab('INC','CritMultiplier')
r.gain=tab('BASE','PhysicalDamageGainAsLightning','PhysicalDamageGainAsCold','PhysicalDamageGainAsFire','DamageGainAsLightning','DamageGainAsCold','DamageGainAsFire','DamageGainAsPhysical')
local function etab(kind,...)
  local out={}
  for _,t in ipairs(env.enemyDB:Tabulate(kind,cfg,...)) do out[#out+1]={t.mod.name,t.value,t.mod.source or ''} end
  return out
end
r.enemy_more=etab('MORE','DamageTaken','PhysicalDamageTaken','ColdDamageTaken','FireDamageTaken','LightningDamageTaken','ElementalDamageTaken')
r.enemy_inc=etab('INC','DamageTaken','PhysicalDamageTaken','ColdDamageTaken','FireDamageTaken','LightningDamageTaken','ElementalDamageTaken','SelfCritChance')
r.enemy_res=etab('BASE','PhysicalDamageReduction','ColdResist','FireResist','LightningResist','ElementalResist','ColdPenetration','ElementalPenetration')
r.enemy_flag=etab('FLAG','Condition:Shocked','Condition:Frozen','Condition:Chilled','Condition:Ignited','Condition:Stunned','Condition:HeavyStunned')
r.enemy_res_inc=etab('INC','ColdResist','FireResist','LightningResist','ElementalResist','PhysicalDamageReduction')
r.player_pen=tab('BASE','ColdPenetration','ElementalPenetration','FirePenetration','LightningPenetration')
return r
"""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pob-root", type=Path, required=True)
    ap.add_argument("--mcp", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--tree-version", default="")
    ap.add_argument("--config", action="append", default=[], metavar="NAME=JSON",
                    help="PoB config option set before reading, e.g. conditionFullLife=true or enemyDistance=10 (repeatable)")
    ap.add_argument("--dealloc", default="", help="comma-separated passive node ids to deallocate after loading")
    args = ap.parse_args(argv)
    out = args.out.resolve()
    xml = SEED.read_text(encoding="utf-8")
    if args.tree_version:
        xml, n = re.subn(r'(<Spec [^>]*?)treeVersion="[^"]*"', rf'treeVersion="{args.tree_version}"', xml, count=1)
        if n != 1:
            raise SystemExit("the seed Spec has no treeVersion attribute")
    sys.path.insert(0, str(args.mcp.resolve()))
    from pob2mcp.engine import Pob2Engine
    e = Pob2Engine(str(args.pob_root.resolve()))  # chdirs into the PoB tree
    e.call("load_build_xml", {"xml": xml})
    emptied = []
    before = e.call("eval", {"code": "return build.spec:CountAllocNodes()"})
    if args.dealloc:
        # Deallocating cascades through disconnected nodes, so the nodes' own modifiers are emptied instead.
        ids = ",".join(args.dealloc.split(","))
        emptied = e.call("eval", {"code": "local r={} for _, id in ipairs({%s}) do local n=build.spec.nodes[id]; if n and n.alloc then "
                                          "n.modList=new('ModList'); n.finalModList=new('ModList'); r[#r+1]=id end end return r" % ids})
    after = e.call("eval", {"code": "return build.spec:CountAllocNodes()"})
    e.call("set_config", {"name": "usePowerCharges", "value": True})
    e.call("set_config", {"name": "overridePowerCharges", "value": 5})
    for item in args.config:
        name, _, value = item.partition("=")
        e.call("set_config", {"name": name, "value": json.loads(value)})
    stats = e.call("get_stats", {"all": True})
    data = e.call("eval", {"code": LUA})
    keep = ("AverageDamage", "AverageBurstDamage", "AverageBurstHits", "CritChance", "CritMultiplier", "HitChance", "Speed", "Time", "TotalDPS", "PowerCharges")
    keep += tuple(f"{t}{m}OnWeapon 1" for t in TYPES for m in ("Min", "Max"))
    data["stats"] = {k: stats.get(k) for k in keep}
    data["allocated_nodes"] = [before, after]
    data["emptied_nodes"] = emptied if args.dealloc else []
    data["config_set"] = args.config
    data["tree_version"] = args.tree_version or "default (0_5 in this checkout)"
    out.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
