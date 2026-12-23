"""Triggered skills of items, passives and supports: oracle outputs from Path of Building (#329, second part).

    python scripts/triggered_oracle.py --pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> [--out FILE]

Plain builds: one source skill, a weapon where it needs one, and the item, node or support that grants the triggered skill. For each
row the source and then the triggered skill is the main skill. Saved for `scripts/check_triggered_skills.py`. Oracle outputs only.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trigger_oracle import DOC, GROUP, GEM  # noqa: E402

QUARTERSTAFF = "Rarity: NORMAL\nWrapped Quarterstaff\n"
CLUB = "Rarity: NORMAL\nWooden Club\n"
AMULET = "Rarity: RARE\nTest\nJade Amulet\nImplicits: 1\nGrants Skill: Level 20 Lightning Bolt\nTrigger Lightning Bolt Skill on Critical Hit\n"
STAFF = "Rarity: RARE\nTest\nAshen Staff\nImplicits: 1\nGrants Skill: Level 20 Ember Fusillade\nTrigger Ember Fusillade Skill on casting a Spell\n"
# id: (class, class id, ascendancy (index, id), character level, nodes, source gem, source level, supports, {slot: item}, triggered effect)
ROWS = (
    ("lightning-bolt-crit-spark", "Witch", 1, (0, ""), 90, (), "SparkPlayer", 20, (), {"Amulet": AMULET}, "UniqueBreachLightningBoltPlayer"),
    ("lightning-bolt-crit-fireball", "Witch", 1, (0, ""), 90, (), "FireballPlayer", 20, (), {"Amulet": AMULET}, "UniqueBreachLightningBoltPlayer"),
    ("ember-use-spark", "Witch", 1, (0, ""), 90, (), "SparkPlayer", 20, (), {"Weapon 1": STAFF}, "UniqueDuskVigilTriggeredBlazingClusterPlayer"),
    ("hollow-resonance-ice-strike", "Monk", 10, (1, "Monk1"), 90, (34081, 19370, 57449, 17356), "IceStrikePlayer", 20, (), {"Weapon 1": QUARTERSTAFF}, "HollowResonancePlayer"),
    ("elemental-expression-ice-strike", "Monk", 10, (2, "Monk2"), 90, (44357, 63713, 57181, 52448), "IceStrikePlayer", 20, (), {"Weapon 1": QUARTERSTAFF},
     "ElementalExpressionTriggeredPlayer"),
    ("elemental-storm-spark", "Sorceress", 7, (1, "Sorceress1"), 90, (65413, 12882), "SparkPlayer", 20, (), {}, "ElementalStormPlayer"),
    ("blood-nova-sunder", "Warrior", 6, (0, ""), 90, (), "SunderPlayer", 20, ("SupportBloodNovaPlayer",), {"Weapon 1": CLUB}, "TriggeredBloodNovaPlayer"),
    ("crater-sunder", "Warrior", 6, (0, ""), 90, (), "SunderPlayer", 20, ("SupportCraterPlayer",), {"Weapon 1": CLUB}, "TriggeredCraterPlayer"),
    ("brambleslam-sunder", "Warrior", 6, (0, ""), 90, (), "SunderPlayer", 20, ("SupportBrambleslamPlayer",), {"Weapon 1": CLUB}, "TriggeredBrambleslamPlayer"),
)
KEYS = ("SkillTriggerRate", "TriggerRateCap", "TotalDPS", "AverageDamage", "AverageHit", "Speed", "HitSpeed", "HitChance", "CritChance",
        "PreEffectiveCritChance", "CritMultiplier", "Cooldown", "Time", "Str", "Dex", "Int", "Life", "Mana")
FIND = """local n, r = '%s', nil
for g, group in ipairs(build.skillsTab.socketGroupList) do
  for i, s in ipairs(group.displaySkillList or {}) do
    if s.activeEffect.grantedEffect.id == n then r = { group = g, skill = i, level = s.activeEffect.level } end
  end
end
return r or { group = 0 }"""


def gem(skill, level):
    return "\t\t\t\t" + GEM.format(level=level, name="", skill=skill)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pob-root", required=True)
    ap.add_argument("--mcp", required=True)
    ap.add_argument("--out", default="docs/evidence/TRIGGERED/pob-oracle.json")
    args = ap.parse_args(argv)
    path = Path(args.out).resolve()  # before the engine starts: it changes the working directory
    sys.path.insert(0, args.mcp)
    from pob2mcp.engine import Pob2Engine
    engine = Pob2Engine(args.pob_root)
    out = {"kind": "oracle", "not_a_claim": "Path of Building outputs for plain builds with a triggered skill. Test oracle only, not engine data.",
           "rows": []}
    for ident, cls, cid, (asc, asc_id), level, nodes, source, slevel, supports, items, triggered in ROWS:
        group = GROUP.format(gems="\n".join([gem(source, slevel)] + [gem(s, 1) for s in supports]))
        doc = DOC.format(cls=cls, class_id=cid, level=level, groups=group).replace('treeVersion="0_5"', 'treeVersion="1_0"')
        if nodes:
            doc = (doc.replace('ascendClassName="None"', f'ascendClassName="{asc_id}"').replace('ascendClassId="0"', f'ascendClassId="{asc}"')
                   .replace('ascendancyInternalId=""', f'ascendancyInternalId="{asc_id}"')
                   .replace('nodes=""', f'nodes="{",".join(map(str, nodes))}"'))
        engine.call("load_build_xml", {"xml": doc, "name": ident})
        for slot, raw in items.items():
            engine.call("equip_item", {"raw": raw, "slot": slot})
        engine.eval_lua("for _, i in pairs(build.itemsTab.items) do i.quality = 0; i:BuildModList() end "
                        "build.itemsTab:PopulateSlots(); build.buildFlag = true; return true")
        for name, value in {"enemyArmour": 0, "enemyEvasion": 0, "enemyFireResist": 0, "enemyColdResist": 0, "enemyLightningResist": 0,
                            "enemyChaosResist": 0}.items():
            engine.call("set_config", {"name": name, "value": value})
        engine.call("get_stats", {"all": True})
        rows, where = {}, {}
        for label, skill in (("source", source), ("triggered", triggered)):
            found = engine.eval_lua(FIND % skill)
            found = found.get("result", found) if isinstance(found, dict) else found
            where[label] = found
            if not found.get("group"):
                continue
            engine.call("set_main_skill", {"group": found["group"], "skill": found["skill"]})
            stats = engine.call("get_stats", {"all": True})
            rows[label] = {k: stats.get(k) for k in KEYS}
            info = engine.eval_lua("local m = build.calcsTab.mainEnv.player.mainSkill; return { id = m.activeEffect.grantedEffect.id, "
                                   "message = m.infoMessage, level = m.activeEffect.level }")
            rows[label]["info"] = info
        out["rows"].append({"id": ident, "class": cls, "ascendancy": asc_id, "level": level, "nodes": list(nodes), "source": [source, slevel],
                            "supports": list(supports), "items": sorted(items), "triggered": triggered, "where": where, "out": rows})
        print(ident, where, {k: (r.get("SkillTriggerRate"), r.get("Speed"), r.get("AverageDamage"), r.get("TotalDPS")) for k, r in rows.items()})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
