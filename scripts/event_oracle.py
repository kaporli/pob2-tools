"""Heralds, Surges and storms: oracle outputs from Path of Building for the damage of one explosion (#329).

    python scripts/event_oracle.py --pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> [--out FILE]

A plain build with a weapon and the skill as a gem of its own; the stat set that deals the damage is the one shown. Only the damage of one
hit is comparable: the oracle takes no kill rate for them. Saved for `scripts/check_triggered_skills.py`. Oracle outputs only.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trigger_oracle import DOC, GROUP  # noqa: E402
from triggered_oracle import CLUB, FIND, KEYS, QUARTERSTAFF, gem  # noqa: E402

BOW = "Rarity: NORMAL\nCrude Bow\n"
SWORD = "Rarity: NORMAL\nCorroded Longsword\n"
# id: (class, class id, weapon, skill, stat set)
ROWS = (("ice-staff", "Monk", 10, QUARTERSTAFF, "HeraldOfIcePlayer", 2), ("ice-club", "Warrior", 6, CLUB, "HeraldOfIcePlayer", 2),
        ("thunder-staff", "Monk", 10, QUARTERSTAFF, "HeraldOfThunderPlayer", 2), ("thunder-bow", "Ranger", 2, BOW, "HeraldOfThunderPlayer", 2),
        ("blood-staff", "Monk", 10, QUARTERSTAFF, "HeraldOfBloodPlayer", 2), ("ash-staff", "Monk", 10, QUARTERSTAFF, "HeraldOfAshPlayer", 2),
        ("elemental-surge-bow", "Ranger", 2, BOW, "AmazonTriggerElementalSurgePlayer", 1),
        ("chaos-surge-bow", "Ranger", 2, BOW, "ChaosSpearTriggerChaosSurgePlayer", 1), ("gemini-surge-bow", "Ranger", 2, BOW, "GeminiSurgePlayer", 1),
        ("byrnabas-cold", "Witch", 1, None, "ByrnabasTornadoColdPlayer", 1), ("byrnabas-lightning", "Witch", 1, None, "ByrnabasTornadoLightningPlayer", 1),
        ("release-toxins-staff", "Monk", 10, QUARTERSTAFF, "ReleaseToxinsPlayer", 2),
        # skills another skill releases: the seventh entry is the gem that holds them
        *((f"{skill}-{part}", "Witch", 1, None, skill, part, owner) for skill, part, owner in (
            ("ApocalypseFirePlayer", 1, "ApocalypsePlayer"), ("ApocalypseLightningPlayer", 1, "ApocalypsePlayer"), ("ApocalypseLightningPlayer", 2, "ApocalypsePlayer"),
            ("ArcticArmourPlayer", 1, "ArcticArmourPlayer"), ("ArohonguiBloodMoonFragmentsPlayer", 1, "ArohonguiBloodMoonPlayer"),
            ("BlessingOfLunarisBeamSpellPlayer", 1, "BlessingOfLunarisPlayer"), ("HarbingerOfMadnessPlayer", 1, "HarbingerOfMadnessPlayer"),
            ("LivingLightningZapSpell", 1, "SupportLivingLightningPlayer"), ("ShardOfWinterFragmentsPlayer", 1, "ShardOfWinterPlayer"),
            ("SpiritOfNgamahuSpell", 1, "SummonSpiritOfNgamahuPlayer"), ("SpiritsOfSoleraiSpell", 1, "SpiritsOfSoleraiPlayer"),
            ("TriggeredFrostflamePlayer", 1, "FrostflameReservationPlayer"), ("TriggeredSupportSplinteringIceIceFragmentSpellPlayer", 1, "SupportSplinteringIcePlayer"))),
        *((f"{skill}-staff", "Monk", 10, QUARTERSTAFF, skill, 1, owner) for skill, owner in (
            ("ChargedStaffShockwavePlayer", "ChargedStaffPlayer"), ("ShatteringPalmExplosionPlayer", "ShatteringPalmPlayer"), ("StaggeringPalmProjectilePlayer", "StaggeringPalmPlayer"))),
        *((f"{skill}-sword", "Warrior", 6, SWORD, skill, 1, owner) for skill, owner in (
            ("SlicingWindsShockwavePlayer", "SlicingWindsPlayer"), ("TriggeredBladePillarPlayer", "EarthrendPlayer"), ("TriggeredBladePillarPlayerHighLimit", "RainOfSteelPlayer"))))
SHOW = """for _, group in ipairs(build.skillsTab.socketGroupList) do
  for _, s in ipairs(group.displaySkillList or {}) do
    local e = s.activeEffect
    if e.grantedEffect.id == '%s' and e.srcInstance then e.srcInstance.statSet = { [e.grantedEffect.id] = %d }; build.buildFlag = true end
  end
end
return true"""


def holding(skill):
    """The gem that holds the skill; a support is on a skill it can support."""
    source = {"SupportLivingLightningPlayer": "FireballPlayer", "SupportSplinteringIcePlayer": "FrostWallPlayer"}.get(skill)
    return gem(source, 20) + gem(skill, 20) if source else gem(skill, 20)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pob-root", required=True)
    ap.add_argument("--mcp", required=True)
    ap.add_argument("--out", default="docs/evidence/TRIGGERED/event-oracle.json")
    args = ap.parse_args(argv)
    path = Path(args.out).resolve()  # before the engine starts: it changes the working directory
    sys.path.insert(0, args.mcp)
    from pob2mcp.engine import Pob2Engine
    engine = Pob2Engine(args.pob_root)
    out = {"kind": "oracle", "not_a_claim": "Path of Building outputs for plain builds with a herald, Surge or storm. Test oracle only, not engine data.",
           "rows": []}
    for ident, cls, cid, weapon, skill, part, *owner in ROWS:
        doc = DOC.format(cls=cls, class_id=cid, level=90, groups=GROUP.format(gems=holding(*(owner or [skill])))).replace('treeVersion="0_5"', 'treeVersion="1_0"')
        engine.call("load_build_xml", {"xml": doc, "name": ident})
        if weapon:
            engine.call("equip_item", {"raw": weapon, "slot": "Weapon 1"})
        engine.eval_lua("for _, i in pairs(build.itemsTab.items) do i.quality = 0; i:BuildModList() end "
                        "build.itemsTab:PopulateSlots(); build.buildFlag = true; return true")
        for name in ("enemyArmour", "enemyEvasion", "enemyFireResist", "enemyColdResist", "enemyLightningResist", "enemyChaosResist"):
            engine.call("set_config", {"name": name, "value": 0})
        engine.call("get_stats", {"all": True})
        engine.eval_lua(SHOW % (skill, part))
        engine.call("get_stats", {"all": True})
        found = engine.eval_lua(FIND % skill)
        found = found.get("result", found) if isinstance(found, dict) else found
        row = {"id": ident, "class": cls, "skill": skill, "part": part, "weapon": bool(weapon), "level": 90, "out": {}}
        if found.get("group"):
            engine.call("set_main_skill", {"group": found["group"], "skill": found["skill"]})
            stats = engine.call("get_stats", {"all": True})
            row["out"] = {k: stats.get(k) for k in KEYS}
            shown = engine.eval_lua("local e = build.calcsTab.mainEnv.player.mainSkill.activeEffect; "
                                    "return { id = e.grantedEffect.id, set = e.statSet.index, level = e.level }")
            row["shown"] = shown.get("result", shown) if isinstance(shown, dict) else shown
        out["rows"].append(row)
        print(ident, row.get("shown"), {k: row["out"].get(k) for k in ("AverageHit", "AverageDamage", "CritChance", "HitChance")})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
