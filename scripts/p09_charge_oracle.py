"""Flicker Strike under the accepted charge method: oracle outputs from Path of Building at 0 to 5 Power Charges (#298).

    python scripts/p09_charge_oracle.py --pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> [--out FILE]

Plain builds (a quarterstaff of the named base, no passives, no modifiers) at several weapon bases and gem levels. For each count
n the config has `usePowerCharges` set and `overridePowerCharges` = n (n = 0 leaves it unset, as 0 reads as the maximum).
Saved for `scripts/check_charge_skills.py`, which replays them against the engine. The numbers are oracle outputs, never engine data.
"""
import argparse
import json
import sys
from pathlib import Path

DOC = """<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
	<Build ascendClassName="None" characterLevelAutoMode="false" className="Monk" level="{level}" mainSocketGroup="1" targetVersion="0_1" viewMode="TREE">
		<Buffs buffList="" combatList="" curseList=""/>
	</Build>
	<Skills activeSkillSet="1" defaultGemLevel="normalMaximum" defaultGemQuality="nil" showLegacyGems="false" showSupportGemTypes="ALL" sortGemsByDPS="true" sortGemsByDPSField="CombinedDPS">
		<SkillSet id="1">
			<Skill enabled="true" includeInFullDPS="true" label="" mainActiveSkill="1" mainActiveSkillCalcs="1" set1="true" set2="true">
				<Gem corruptLevel="nil" corrupted="nil" count="1" enableGlobal1="true" enableGlobal2="true" enabled="true" gemId="Metadata/Items/Gems/SkillGemFlickerStrike" level="{gem}" nameSpec="Flicker Strike" quality="0" skillId="FlickerStrikePlayer" variantId="FlickerStrike"/>
			</Skill>
		</SkillSet>
	</Skills>
	<Tree activeSpec="1">
		<Spec ascendClassId="0" ascendancyInternalId="" classId="10" classInternalId="10" masteryEffects="" nodes="" secondaryAscendClassId="nil" treeVersion="0_5">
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
STAVES = "Metadata/Items/Weapons/TwoHandWeapons/Staves/"
BUILDS = (  # (id, weapon base, base path, character level, gem level)
    ("wrapped-gem20", "Wrapped Quarterstaff", STAVES + "FourQuarterstaff1", 90, 20),
    ("wrapped-gem10", "Wrapped Quarterstaff", STAVES + "FourQuarterstaff1", 90, 10),
    ("gothic-gem20", "Gothic Quarterstaff", STAVES + "FourQuarterstaff3", 90, 20),
    ("crackling-gem20-lv70", "Crackling Quarterstaff", STAVES + "FourQuarterstaff4", 70, 20),
)
KEYS = ("AverageDamage", "AverageBurstHits", "AverageBurstDamage", "Speed", "TotalDPS", "HitChance",
        "PreEffectiveCritChance", "CritChance", "CritMultiplier", "ManaCost", "PowerCharges", "PowerChargesMax", "Time",
        "Accuracy")
# A bare enemy: the engine scores against `Enemy()` with no armour, evasion or resistance.
ENEMY = {"enemyArmour": 0, "enemyEvasion": 0, "enemyFireResist": 0, "enemyColdResist": 0, "enemyLightningResist": 0,
         "enemyChaosResist": 0}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pob-root", required=True)
    ap.add_argument("--mcp", required=True)
    ap.add_argument("--out", default="docs/evidence/P09-CHARGES/pob-oracle.json")
    args = ap.parse_args(argv)
    sys.path.insert(0, args.mcp)
    from pob2mcp.engine import Pob2Engine
    engine = Pob2Engine(args.pob_root)
    out = {"kind": "oracle", "not_a_claim": "Path of Building outputs for plain Flicker Strike builds at forced Power Charge counts. "
           "Test oracle only, not engine data.", "builds": []}
    for ident, weapon, base_id, level, gem in BUILDS:
        engine.call("load_build_xml", {"xml": DOC.format(level=level, gem=gem), "name": ident})
        engine.call("equip_item", {"raw": "\n".join(("Rarity: NORMAL", weapon)), "slot": "Weapon 1"})
        # A normal item reads as quality 20 whatever its text says. Set it to 0 (the base damage the client replay reads).
        engine.eval_lua("for _, i in pairs(build.itemsTab.items) do i.quality = 0; i:BuildModList() end "
                        "build.itemsTab:PopulateSlots(); build.buildFlag = true; return true")
        for name, value in ENEMY.items():
            engine.call("set_config", {"name": name, "value": value})
        rows = []
        for n in range(6):
            engine.call("set_config", {"name": "usePowerCharges", "value": n > 0})
            engine.call("set_config", {"name": "overridePowerCharges", "value": n if n else None})
            stats = engine.call("get_stats", {"all": True})
            rows.append({"charges": n, **{k: stats.get(k) for k in KEYS}})
        info = engine.eval_lua("local db = build.calcsTab.mainEnv.enemyDB; local r = { level = build.calcsTab.mainEnv.enemyLevel }; "
                               "for _, k in ipairs({'Armour', 'Evasion', 'FireResist', 'ColdResist', 'LightningResist', 'ChaosResist', "
                               "'PhysicalResist'}) do r[k] = db:Sum('BASE', nil, k) end; return r")
        out["builds"].append({"id": ident, "weapon": weapon, "base_id": base_id, "level": level, "gem_level": gem, "enemy": info, "by_charges": rows})
        print(ident, [(r["charges"], round(r["Speed"], 4), r["AverageBurstHits"]) for r in rows])
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
