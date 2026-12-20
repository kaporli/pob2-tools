"""Dev-only PoB oracle for the level of granted skills (#313): tree-granted Herald (and its explosion skill), an item-granted
Grasp of Darkness, and the level stats on top.

    python scripts/check_granted_skill_level_pob.py --install <PoE2 Steam dir> --tools <client tools> \
        [--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob FILE | --pob-results FILE] [--json FILE]

Synthetic builds only (no real character): a Monk of the Acolyte of Chayula at a given level with one node allocated, or a
dagger worn with the two lines of the Conqueror modifier. PoB reads the level of every active skill after its own setup. The
engine side is `combat.granted.resolve` on the `catalog.granted_skills` snapshot. PoB is a test oracle only and is run through
the pob2-mcp engine class, never the MCP server (give absolute paths, the engine changes directory).
"""
import argparse
import json
import sys
from pathlib import Path

from pob2opt.catalog import granted_skills
from pob2opt.combat import granted

DOC = """<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
	<Build ascendClassName="Acolyte of Chayula" characterLevelAutoMode="false" className="Monk" level="{level}" mainSocketGroup="1" targetVersion="0_1" viewMode="TREE">
		<Buffs buffList="" combatList="" curseList=""/>
	</Build>
	<Skills activeSkillSet="1" defaultGemLevel="normalMaximum" defaultGemQuality="nil" showLegacyGems="false" showSupportGemTypes="ALL" sortGemsByDPS="true" sortGemsByDPSField="CombinedDPS" matchGemLevelToCharacterLevel="false">
		<SkillSet id="1">{groups}</SkillSet>
	</Skills>
	<Tree activeSpec="1">
		<Spec ascendClassId="3" ascendancyInternalId="Monk3" classId="10" classInternalId="10" masteryEffects="" nodes="" secondaryAscendClassId="nil" treeVersion="1_0">
			<Sockets/>
			<Overrides>
				<AttributeOverride dexNodes="" intNodes="" strNodes=""/>
			</Overrides>
		</Spec>
	</Tree>
	<Items activeItemSet="1" showStatDifferences="true" useSecondWeaponSet="nil">
		<ItemSet id="1" useSecondWeaponSet="false"/>
	</Items>
	<Config/>
</PathOfBuilding2>
"""
HERALD = "node/34817"
GRASP = "mod/ConquerorsDaggerEngulfInDarknessChaosSkills1"
# The Herald group with the supports of the row, as a saved skill group of the tree grant.
GROUP = ('<Skill enabled="true" label="" source="Tree:34817" mainActiveSkill="1" includeInFullDPS="false">'
         '<Gem enabled="true" level="1" quality="0" skillId="HeraldOfChayulaPlayer" nameSpec="Herald of Chayula"/>{supports}</Skill>')
SUPPORT = '<Gem enabled="true" level="1" quality="0" skillId="{id}" nameSpec="{id}"/>'
# item line (PoB text) -> client stat id and value
LEVEL_LINES = {"+2 to Level of all Attack Skills": ("attack_skill_gem_level_+", 2), "+1 to Level of all Skills": ("all_skill_gem_level_+", 1),
               "+1 to Level of all Herald Skill Gems": ("herald_skill_gem_level_+", 1),
               "+1 to Level of all Fire Skills": ("fire_skill_gem_level_+", 1),
               "+1 to Level of all Projectile Skills": ("projectile_skill_gem_level_+", 1)}
# name, source, character level, node ids allocated, item lines (a dagger) or (), supports, stated level
ROWS = (
    [(f"herald_{lv}", HERALD, lv, (34817,), (), (), None) for lv in (60, 77, 78, 83, 84, 90, 100)]
    + [(f"grasp_{lv}", GRASP, lv, (), ("Trigger Engulf In Darkness on Hit with Chaos Skills",
                                       "Grants Skill: Level 19 Grasp of Darkness"), (), 19) for lv in (77, 78, 80, 84, 90)]
    + [("herald_80_dark_entries", HERALD, 80, (34817, 63074), (), (), None),
       ("herald_80_attack_item", HERALD, 80, (34817,), ("+2 to Level of all Attack Skills",), (), None),
       ("herald_80_all_item", HERALD, 80, (34817,), ("+1 to Level of all Skills",), (), None),
       ("herald_80_herald_item", HERALD, 80, (34817,), ("+1 to Level of all Herald Skill Gems",), (), None),
       ("herald_80_fire_item", HERALD, 80, (34817,), ("+1 to Level of all Fire Skills",), (), None),
       ("herald_80_projectile_item", HERALD, 80, (34817,), ("+1 to Level of all Projectile Skills",), (), None),
       ("herald_80_chaos_mastery", HERALD, 80, (34817,), (), ("SupportChaosMasteryPlayer",), None)]
)
# PoB at this commit leaves the level of a skill linked to Chaos Mastery unchanged (here and on Ethereal Knives), while the same
# stat of Fire Mastery raises Fireball by one (`CONTROL`). The client text of Chaos Mastery says "granting them an additional
# level". Why PoB does not apply it is unverified. The row is recorded and not counted as agreement or difference.
PRESENT_DIFFERENCE = {"herald_80_chaos_mastery"}
CONTROL = ('<Skill enabled="true" label="" mainActiveSkill="1"><Gem enabled="true" level="15" quality="0" skillId="FireballPlayer" '
           'nameSpec="Fireball"/><Gem enabled="true" level="1" quality="0" skillId="SupportFireMasteryPlayer" '
           'nameSpec="Fire Mastery"/></Skill>')
LUA = """
local env = build.calcsTab.mainEnv
local act = {}
for _, s in ipairs(env.player.activeSkillList) do
  act[#act+1] = {id = s.activeEffect.grantedEffect.id, level = s.activeEffect.level}
end
return {active = act, level = build.characterLevel}
"""


def pob_side(pob_root, mcp):
    sys.path.insert(0, mcp)
    from pob2mcp.engine import Pob2Engine
    engine = Pob2Engine(pob_root)
    out = {}
    for name, source, level, nodes, lines, supports, stated in ROWS:
        groups = GROUP.format(supports="".join(SUPPORT.format(id=s) for s in supports)) if supports else ""
        engine.call("load_build_xml", {"xml": DOC.format(level=level, groups=groups), "name": name})
        if nodes:
            engine.call("alloc_nodes", {"ids": list(nodes)})
        if lines:
            text = ["Rarity: RARE", "Oracle Dagger", "Honed Dagger", *lines]
            engine.call("equip_item", {"raw": chr(10).join(text), "slot": "Weapon 1"})
        engine.call("get_stats", {"all": True})
        out[name] = {"character_level": level,
                     "active": {a["id"]: a["level"] for a in engine.eval_lua(LUA)["active"]}}
    engine.call("load_build_xml", {"xml": DOC.format(level=80, groups=CONTROL), "name": "control"})
    engine.call("get_stats", {"all": True})
    out["control_fireball_fire_mastery"] = {"character_level": 80, "gem_level_set": 15,
                                            "active": {a["id"]: a["level"] for a in engine.eval_lua(LUA)["active"]}}
    return out


def engine_side(snapshot):
    out = {}
    for name, source, level, nodes, lines, supports, stated in ROWS:
        stats = [("item", *LEVEL_LINES[line]) for line in lines if line in LEVEL_LINES]
        if 63074 in nodes:
            stats.append(("passive:63074", "chaos_skill_gem_level_+", 1))
        # item_gate: the clamp of an item grant by the character's level; PoB applies it, no client text states it
        got = granted.resolve(snapshot, source, level, source_level=stated, stats=stats,
                              supports=[(s, 1) for s in supports], item_gate=True)
        out[name] = {g.effect_id: g.level for g in got}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--pob-root")
    ap.add_argument("--mcp")
    ap.add_argument("--save-pob")
    ap.add_argument("--pob-results")
    ap.add_argument("--json")
    args = ap.parse_args(argv)
    if args.pob_results:
        pob = json.loads(Path(args.pob_results).read_text(encoding="utf-8"))
    else:
        pob = pob_side(args.pob_root, args.mcp)
        if args.save_pob:
            Path(args.save_pob).write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    snapshot = granted_skills.capture(args.install.resolve(), args.tools.resolve())
    eng = engine_side(snapshot)
    rows, bad = [], 0
    for name, source, level, *_ in ROWS:
        for effect, lv in eng[name].items():
            p = pob[name]["active"].get(effect)
            ok = None if name in PRESENT_DIFFERENCE else p == lv
            bad += ok is False
            rows.append({"row": name, "character_level": level, "effect_id": effect, "engine_level": lv, "pob_level": p,
                         "agree": ok})
    for r in rows:
        print(r["row"], r["effect_id"], r["engine_level"], r["pob_level"], {True: "ok", False: "DIFFERENT", None: "PoB does not apply the support level"}[r["agree"]])
    counted = [r for r in rows if r["agree"] is not None]
    print(f"{len(counted) - bad} of {len(counted)} counted rows agree ({len(rows) - len(counted)} recorded, not counted)")
    if args.json:
        Path(args.json).write_text(json.dumps({"rows": rows}, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
