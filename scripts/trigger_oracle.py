"""Meta gem trigger rows: oracle outputs from Path of Building for Cast on Critical, the melee hit meta gems, Cast on Elemental
Ailment and Elemental Invocation (#329).

    python scripts/trigger_oracle.py --pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> [--out FILE]

Plain builds: no passives, no items except a weapon for the melee source. Socket group 1 holds the meta gem, the triggered spell
and optional energy supports; group 2 holds the source skill. For each row the triggered spell is the main skill (the trigger
rate and the triggered DPS) and then the source is the main skill (its own speed, hit chance, crit chance, damage, so the engine
side can be checked apart from the trigger arithmetic). Saved for `scripts/check_trigger_skills.py`. Oracle outputs only.
"""
import argparse
import json
import sys
from pathlib import Path

DOC = """<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
	<Build ascendClassName="None" characterLevelAutoMode="false" className="{cls}" level="{level}" mainSocketGroup="1" targetVersion="0_1" viewMode="TREE">
		<Buffs buffList="" combatList="" curseList=""/>
	</Build>
	<Skills activeSkillSet="1" defaultGemLevel="normalMaximum" defaultGemQuality="nil" showLegacyGems="false" showSupportGemTypes="ALL" sortGemsByDPS="true" sortGemsByDPSField="CombinedDPS">
		<SkillSet id="1">
{groups}
		</SkillSet>
	</Skills>
	<Tree activeSpec="1">
		<Spec ascendClassId="0" ascendancyInternalId="" classId="{class_id}" classInternalId="{class_id}" masteryEffects="" nodes="" secondaryAscendClassId="nil" treeVersion="0_5">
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
GEM = ('<Gem corruptLevel="nil" corrupted="nil" count="1" enableGlobal1="true" enableGlobal2="true" enabled="true" '
       'level="{level}" nameSpec="{name}" quality="0" skillId="{skill}"/>')
GEMS = {  # name: (gem id, skill id, variant id)
    "Cast on Critical": ("Metadata/Items/Gems/SkillGemCastOnCriticalStrike", "MetaCastOnCritPlayer", "CastOnCriticalStrike"),
    "Fire Spell on Hit": ("Metadata/Items/Gems/SkillGemCastFireSpellOnHit", "MetaCastFireSpellOnHitPlayer", "CastFireSpellOnHit"),
    "Thundergod's Wrath": ("Metadata/Items/Gems/SkillGemCastLightningSpellOnHit", "MetaCastLightningSpellOnHitPlayer",
                                     "CastLightningSpellOnHit"),
    "Fireball": ("Metadata/Items/Gems/SkillGemFireball", "FireballPlayer", "Fireball"),
    "Spark": ("Metadata/Items/Gems/SkillGemSpark", "SparkPlayer", "Spark"),
    "Sunder": ("Metadata/Items/Gems/SkillGemSunder", "SunderPlayer", "Sunder"),
    "Cast on Elemental Ailment": ("Metadata/Items/Gems/SkillGemCastOnElementalAilment", "MetaCastOnElementalAilmentPlayer",
                                  "CastOnElementalAilment"),
    "Elemental Invocation": ("Metadata/Items/Gems/SkillGemElementalInvocation", "MetaElementalInvocationPlayer", "ElementalInvocation"),
    "Frostbolt": ("Metadata/Items/Gems/SkillGemFrostbolt", "FrostboltPlayer", "FrostBolt"),
    "Boundless Energy": ("Metadata/Items/Gems/SkillGemBoundlessEnergySupport", "SupportBoundlessEnergyPlayer", "BoundlessEnergySupport"),
    "Energy Retention": ("Metadata/Items/Gems/SkillGemEnergyRetentionSupport", "SupportEnergyRetentionPlayer", "EnergyRetentionSupport"),
}
STAVES = "Metadata/Items/Weapons/TwoHandWeapons/"
# id: (class, class id, character level, meta, meta level, spells, supports, source, source level, source weapon, power, enemy level)
ROWS = (
    ("coc-fireball-spark-unique-l84", "Witch", 1, 90, "Cast on Critical", 20, (("Fireball", 20),), (), ("Spark", 20), None, 20, 84),
    ("coc-fireball-spark-unique-l20", "Witch", 1, 90, "Cast on Critical", 20, (("Fireball", 20),), (), ("Spark", 20), None, 20, 20),
    ("coc-fireball-spark-rare-l20", "Witch", 1, 90, "Cast on Critical", 20, (("Fireball", 20),), (), ("Spark", 20), None, 5, 20),
    ("coc-fireball-spark-lvl1-l20", "Witch", 1, 90, "Cast on Critical", 1, (("Fireball", 20),), (), ("Spark", 20), None, 20, 20),
    ("coc-fireball-spark-lvl10-l70", "Witch", 1, 90, "Cast on Critical", 10, (("Fireball", 10),), (), ("Spark", 10), None, 20, 70),
    ("coc-fireball-boundless-l20", "Witch", 1, 90, "Cast on Critical", 20, (("Fireball", 20),), (("Boundless Energy", 1),), ("Spark", 20), None, 20, 20),
    ("coc-fireball-retention-l20", "Witch", 1, 90, "Cast on Critical", 20, (("Fireball", 20),), (("Energy Retention", 1),), ("Spark", 20), None, 20, 20),
    ("coc-two-spells-l20", "Witch", 1, 90, "Cast on Critical", 20, (("Fireball", 20), ("Spark", 10)), (), ("Spark", 20), None, 20, 20),
    ("fire-hit-sunder-unique-l84", "Warrior", 6, 90, "Fire Spell on Hit", 20, (("Fireball", 20),), (), ("Sunder", 20), "mace", 20, 84),
    ("fire-hit-sunder-unique-l20", "Warrior", 6, 90, "Fire Spell on Hit", 20, (("Fireball", 20),), (), ("Sunder", 20), "mace", 20, 20),
    ("fire-hit-sunder-rare-l20", "Warrior", 6, 90, "Fire Spell on Hit", 20, (("Fireball", 20),), (), ("Sunder", 20), "mace", 5, 20),
    ("lightning-hit-sunder-unique-l20", "Warrior", 6, 90, "Thundergod's Wrath", 20, (("Spark", 20),), (), ("Sunder", 20), "mace", 20, 20),
    # Shock, Freeze and Ignite events (the elemental ailment and ailment models of the engine give the event rates)
    ("coea-fireball-spark-rare-l20", "Witch", 1, 90, "Cast on Elemental Ailment", 20, (("Fireball", 20),), (), ("Spark", 20), None, 5, 20),
    ("coea-fireball-spark-unique-l70", "Witch", 1, 90, "Cast on Elemental Ailment", 20, (("Fireball", 20),), (), ("Spark", 20), None, 20, 70),
    ("coea-fireball-frostbolt-rare-l20", "Witch", 1, 90, "Cast on Elemental Ailment", 20, (("Fireball", 20),), (), ("Frostbolt", 20), None, 5, 20),
    ("coea-spark-fireball-rare-l20", "Witch", 1, 90, "Cast on Elemental Ailment", 20, (("Spark", 20),), (), ("Fireball", 20), None, 5, 20),
    ("coea-spark-fireball-unique-l84", "Witch", 1, 90, "Cast on Elemental Ailment", 20, (("Spark", 20),), (), ("Fireball", 20), None, 20, 84),
    # An Invocation: Energy kept, triggers per use over its cooldown
    ("invocation-fireball-spark-rare-l20", "Witch", 1, 90, "Elemental Invocation", 20, (("Fireball", 20),), (), ("Spark", 20), None, 5, 20),
    ("invocation-fireball-spark-unique-l70", "Witch", 1, 90, "Elemental Invocation", 20, (("Fireball", 20),), (), ("Spark", 20), None, 20, 70),
    ("invocation-spark-fireball-retention-l20", "Witch", 1, 90, "Elemental Invocation", 20, (("Spark", 20),), (("Energy Retention", 1),), ("Fireball", 20), None, 5, 20),
)
GROUP = ('\t\t\t<Skill enabled="true" includeInFullDPS="true" label="" mainActiveSkill="1" mainActiveSkillCalcs="1" set1="true" set2="true">\n'
         '{gems}\n\t\t\t</Skill>')
KEYS = ("SkillTriggerRate", "EnergyPerSecond", "MaxEnergy", "TriggerRateCap", "TotalDPS", "AverageDamage", "Speed", "HitSpeed",
        "HitChance", "CritChance", "PreEffectiveCritChance", "CritMultiplier", "Cooldown", "EnemyAilmentThreshold", "Time", "TotalDot")


def gem(name, level):
    skill = GEMS[name][1]
    return "\t\t\t\t" + GEM.format(level=level, name=name, skill=skill)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pob-root", required=True)
    ap.add_argument("--mcp", required=True)
    ap.add_argument("--out", default="docs/evidence/TRIGGERS/pob-oracle.json")
    args = ap.parse_args(argv)
    sys.path.insert(0, args.mcp)
    from pob2mcp.engine import Pob2Engine
    engine = Pob2Engine(args.pob_root)
    out = {"kind": "oracle", "not_a_claim": "Path of Building outputs for plain meta gem builds. Test oracle only, not engine data.",
           "rows": []}
    for ident, cls, cid, level, meta, mlevel, spells, supports, source, weapon, power, elevel in ROWS:
        group1 = GROUP.format(gems="\n".join([gem(meta, mlevel)] + [gem(n, lv) for n, lv in spells] + [gem(n, lv) for n, lv in supports]))
        group2 = GROUP.format(gems=gem(*source))
        doc = DOC.format(cls=cls, class_id=cid, level=level, groups=group1 + "\n" + group2)
        engine.call("load_build_xml", {"xml": doc, "name": ident})
        if weapon:
            engine.call("equip_item", {"raw": "Rarity: NORMAL\nWooden Club\n", "slot": "Weapon 1"})
            engine.eval_lua("for _, i in pairs(build.itemsTab.items) do i.quality = 0; i:BuildModList() end "
                            "build.itemsTab:PopulateSlots(); build.buildFlag = true; return true")
        for name, value in {"enemyArmour": 0, "enemyEvasion": 0, "enemyFireResist": 0, "enemyColdResist": 0, "enemyLightningResist": 0,
                            "enemyChaosResist": 0, "monsterPower": power, "enemyLevel": elevel}.items():
            engine.call("set_config", {"name": name, "value": value})
        rows = {}
        for label, group, skill in (("triggered", 1, 2), ("source", 2, 1)):  # group 1: the meta gem is skill 1, the first spell skill 2
            engine.call("set_main_skill", {"group": group, "skill": skill})
            stats = engine.call("get_stats", {"all": True})
            rows[label] = {k: stats.get(k) for k in KEYS}
        engine.call("set_main_skill", {"group": 1, "skill": 2})
        # PoB uses the best Energy source of all its skills, which includes the default attack of an equipped weapon (Mace Strike).
        picked = engine.eval_lua("local m = build.calcsTab.mainEnv.player.mainSkill; return { message = m.infoMessage, level = "
                                 "m.activeEffect.level }")
        info = engine.eval_lua("local r = { power = build.calcsTab.mainEnv.modDB:Sum('BASE', nil, 'MonsterPower'), "
                               "level = build.calcsTab.mainEnv.enemyLevel }; return r")
        out["rows"].append({"id": ident, "class": cls, "level": level, "meta": meta, "meta_level": mlevel, "spells": spells,
                            "supports": supports, "source": source, "weapon": weapon, "power": power, "enemy_level": elevel,
                            "info": info, "picked": picked, "out": rows})
        print(ident, rows["triggered"]["SkillTriggerRate"], rows["triggered"]["MaxEnergy"], rows["triggered"]["EnergyPerSecond"])
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
