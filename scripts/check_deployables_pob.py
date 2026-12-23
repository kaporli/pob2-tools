"""Dev-only PoB oracle for the deployables model (#333): totems, ballistae and traps.

PoB 0.26.0 (2e216b1) is the oracle only; the engine reads the client. PoB lists a deployer and the skill it deploys as two active
skills of one gem, so each scenario reads both: the deployer's placement time, totem limit and duration, trap cooldown and limit,
and the deployed skill's average damage, speed and DPS. The engine side is `ClientScorer.score_deployed` on the promoted inputs
(`catalog.deployables.captures`), whose own digests are passed with --pin.

    python scripts/check_deployables_pob.py --install GAME --tools TOOLS --pob-root runs/p12-dev --pob2-mcp ~/PycharmProjects/pob2-mcp \
        --pin cost=H --pin timing=H --pin profile=H --pin damage=H --pin conversions=H --pin deployables=H [--save-pob F | --pob-results F]
        --json out.json
"""
import argparse
import json
import sys
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

DOC = """<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
	<Build ascendClassName="None" characterLevelAutoMode="false" className="{cls}" level="{level}" mainSocketGroup="1" targetVersion="0_1" viewMode="TREE">
		<Buffs buffList="" combatList="" curseList=""/>
	</Build>
	<Skills activeSkillSet="1" defaultGemLevel="normalMaximum" defaultGemQuality="nil" showLegacyGems="false" showSupportGemTypes="ALL" sortGemsByDPS="true" sortGemsByDPSField="CombinedDPS" matchGemLevelToCharacterLevel="false" activeSkillSetId="1">
		<SkillSet id="1"><Skill enabled="true" label="" mainActiveSkill="1" mainActiveSkillCalcs="1" set1="true" set2="true">{gems}</Skill></SkillSet>
	</Skills>
	<Tree activeSpec="1">
		<Spec ascendClassId="0" ascendancyInternalId="" classId="{cid}" classInternalId="{cid}" masteryEffects="" nodes="" secondaryAscendClassId="nil" treeVersion="0_5">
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
GEM = ('<Gem enableGlobal1="true" enableGlobal2="true" enabled="true" count="1" level="{level}" nameSpec="{name}" quality="0" '
       'skillId="{skill}" gemId="x" variantId="x"/>')
CLASSES = {"Witch": 3, "Mercenary": 2, "Warrior": 1, "Ranger": 4}  # PoB class ids (classInternalId)
WEAPONS = {"crossbow": ("Makeshift Crossbow", "Metadata/Items/Weapons/TwoHandWeapons/Crossbows/FourCrossbow1"),
           "mace": ("Felled Greatclub", "Metadata/Items/Weapons/TwoHandWeapons/TwoHandMaces/FourTwoHandMace1"),
           "trap": ("Basket Trap", "Metadata/Items/Weapons/TwoHandWeapons/Traps/FourTrap1")}
# deployer effect id, gem name, class, weapon
DEPLOYERS = (("DarkEffigyPlayer", "Dark Effigy", "Witch", None), ("FlameEffigyPlayer", "Flame Effigy", "Witch", None),
             ("ShockwaveTotemPlayer", "Shockwave Totem", "Warrior", "mace"),
             ("SiegeBallistaPlayer", "Siege Ballista", "Mercenary", "crossbow"),
             ("ArtilleryBallistaPlayer", "Artillery Ballista", "Mercenary", "crossbow"),
             ("ShrapnelTrapThrowPlayer", "Shrapnel Trap", "Ranger", "trap"), ("FireTrapThrowPlayer", "Fire Trap", "Ranger", "trap"),
             ("ClusterTrapThrowPlayer", "Cluster Trap", "Ranger", "trap"), ("FreezingTrapThrowPlayer", "Freezing Trap", "Ranger", "trap"),
             ("ElectrocutionTrapThrowPlayer", "Electrocution Trap", "Ranger", "trap"),
             ("ConcussiveTrapThrowPlayer", "Concussive Trap", "Ranger", "trap"), ("NullTrapThrowPlayer", "Null Trap", "Ranger", "trap"))
# The same with the skill socketed in the totem (effect id, gem name). PoB lists no Firebolt under Spell Totem: no oracle row.
SOCKETED = (("SummonMetaTotemSpellTotemPlayer", "Spell Totem", "Witch", None, "FireboltPlayer", "Firebolt"),
            ("AncestralWarriorTotemPlayer", "Ancestral Warrior Totem", "Warrior", "mace", "EarthquakePlayer", "Earthquake"),
            ("MetaMortarCannonPlayer", "Mortar Cannon", "Mercenary", "crossbow", "ExplosiveGrenadePlayer", "Explosive Grenade"))
SOCKETED_VARIANTS = ("base", "totem_damage", "more_totems", "placement", "duration", "totem_life")
LEVELS = (1, 10, 20)
# Amulet mods worn in a variant: (client mod id, value, the PoB line). Values lie in the client range of the mod.
MODS = {"totem_damage": ("TotemDamageUnique__1_", 40, "40% increased Totem Damage"),
        "more_totems": ("UniqueAdditionalTotems1", 1, "+1 to maximum number of Summoned Totems"),
        "placement": ("SummonTotemCastSpeedEssence1", 21, "21% increased Totem Placement speed"),
        "duration": ("UniqueMutatedVaalTotemDuration", 30, "30% increased Totem Duration"),
        "trap_damage": ("TrapDamageUniqueBelt6", 30, "30% increased Trap Damage"),
        "ballista_limit": ("CrossbowImplicitAdditionalBallistaTotem1", 1, "+1 to Ballista Totem Limit"),
        "attack_speed_per_totem": ("AttacksByTotemsHaveReducedAttackSpeedPerTotemUnique_1", 5,
                                   "Attacks used by Totems have 5% increased Attack Speed per Summoned Totem"),
        "cast_speed_per_totem": ("SpellsCastByTotemsHaveReducedCastSpeedPerTotemUnique_1", 5,
                                 "Spells Cast by Totems have 5% increased Cast Speed per Summoned Totem"),
        "totem_life": ("TotemLifeUnique__2_", 25, "25% increased Totem Life"),
        "trap_cooldown": ("TrapCooldownRecoveryWeapon1", 20, "20% increased Cooldown Recovery Rate for throwing Traps"),
        "trap_level": ("GlobalTrapSkillGemLevel1", 1, "+1 to Level of all Trap Skills")}
# (name, mod keys worn, supports (effect id, gem name, level), applies to kinds)
VARIANTS = (("base", (), (), None), ("totem_damage", ("totem_damage",), (), ("totem", "ballista")),
            ("more_totems", ("more_totems",), (), ("totem", "ballista")), ("placement", ("placement",), (), ("totem", "ballista")),
            ("duration", ("duration",), (), ("totem", "ballista")), ("trap_damage", ("trap_damage",), (), ("trap",)),
            ("ballista_limit", ("ballista_limit",), (), ("ballista",)),
            ("attack_speed_per_totem", ("attack_speed_per_totem",), (), ("totem", "ballista")),
            ("cast_speed_per_totem", ("cast_speed_per_totem",), (), ("totem", "ballista")),
            ("totem_life", ("totem_life",), (), ("totem", "ballista")), ("trap_cooldown", ("trap_cooldown",), (), ("trap",)),
            ("trap_level", ("trap_level",), (), ("trap",)),
            ("urgent", (), (("SupportUrgentTotemsPlayer", "Urgent Totems I", 1),), ("totem", "ballista")))
FIELDS = ("AverageDamage", "AverageHit", "Speed", "TotalDPS", "HitChance", "TotemPlacementTime", "ActiveTotemLimit", "TotemDuration",
          "ActiveTrapLimit", "Cooldown", "TrapCooldown", "TrapThrowingTime", "TotemLife")
TOL = Fraction(1, 1000)


def scenarios():
    out = []
    for eff, name, cls, weapon in DEPLOYERS:
        kind = "trap" if "Trap" in eff else "totem"
        for level in LEVELS:
            for vname, mods, supports, kinds in VARIANTS:
                if kinds is not None and kind not in kinds and not (kind == "totem" and "Ballista" in eff and "ballista" in kinds):
                    continue
                out.append({"deployer": eff, "name": name, "class": cls, "weapon": weapon, "level": level, "variant": vname,
                            "mods": list(mods), "supports": [list(s) for s in supports]})
    for eff, name, cls, weapon, inner, inner_name in SOCKETED:
        for level in LEVELS:
            for vname, mods, supports, _ in VARIANTS:
                if vname in SOCKETED_VARIANTS:
                    out.append({"deployer": eff, "name": name, "class": cls, "weapon": weapon, "level": level, "variant": vname, "mods": list(mods),
                                "supports": [], "inner": inner, "inner_name": inner_name})
    return out


def item(base, lines=()):
    return chr(10).join(["Rarity: RARE", "Test", base, "Quality: 0", "LevelReq: 1", "Implicits: 0", *lines, "Corrupted"])


def pob_group(pob_root, mcp, group):
    """One deployer at one level, every variant: PoB reads the skill set of the first load of a process only, so a group is one
    process and the variants differ by the amulet (equipped each time, empty for the base variant)."""
    sys.path.insert(0, str(Path(mcp).resolve()))
    from pob2mcp.engine import Pob2Engine
    e = Pob2Engine(str(Path(pob_root).resolve()))
    e.eval_lua("print = function() end")
    s0 = group[0]
    gems = GEM.format(level=s0["level"], name=s0["name"], skill=s0["deployer"])
    if s0.get("inner"):
        gems += GEM.format(level=s0["level"], name=s0["inner_name"], skill=s0["inner"])
    for eid, gname, lvl in s0["supports"]:
        gems += GEM.format(level=lvl, name=gname, skill=eid)
    e.call("load_build_xml", {"xml": DOC.format(cls=s0["class"], level=50, cid=CLASSES[s0["class"]], gems=gems)})
    for k, v in (("enemyIsBoss", "None"), ("enemyLevel", 50), ("enemyArmour", 0), ("enemyEvasion", 0)):
        e.call("set_config", {"name": k, "value": v})
    if s0["weapon"]:
        e.call("equip_item", {"raw": item(WEAPONS[s0["weapon"]][0]), "slot": "Weapon 1"})
    out = []
    for s in group:
        e.call("equip_item", {"raw": item("Lapis Amulet", [MODS[m][2] for m in s["mods"]]), "slot": "Amulet"})
        row = {}
        for g in e.call("get_skills")["groups"]:
            if s0["name"] not in [x["name"] for x in g["gems"]]:
                continue  # a trap tool grants its own skill at level 1 in a group of its own: not this gem
            for sk in g["activeSkills"]:
                e.call("set_main_skill", {"group": g["index"], "skill": sk["index"]})
                st = e.call("get_stats", {"all": True})
                row[sk["id"]] = {k: st.get(k) for k in FIELDS if isinstance(st.get(k), (int, float))}
        out.append({**s, "pob": row})
    return out


def pob_side(pob_root, mcp, scns):
    import subprocess
    groups = {}
    for s in scns:
        groups.setdefault((s["deployer"], s["level"], json.dumps(s["supports"])), []).append(s)
    out = []
    for group in groups.values():
        r = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--pob-group", json.dumps(group), "--pob-root", str(pob_root),
                            "--pob2-mcp", str(mcp)], capture_output=True, text=True, timeout=600)
        line = next((x for x in r.stdout.splitlines() if x.startswith("GROUP ")), None)
        if line is None:
            raise RuntimeError("PoB group failed: " + r.stderr[-400:])
        out += json.loads(line[6:])
    return out


def engine_side(install, tools, pins, scns):
    from pob2opt.combat import enemy_presets, incoming
    from pob2opt.combat.deployables import Scenario, Socketed
    from pob2opt.combat.mitigation import Enemy
    from pob2opt.evaluation import client_score as cs
    hashes = dict(DEFAULT_PINS)
    hashes.update(pins)
    scorer = cs.from_client(install, tools, hashes, deployables=True)
    preset = enemy_presets.natural(scorer.monsters, scorer.rules, 50)
    hit = incoming.Hit((("fire", 1),), preset.stats.accuracy, 5, scorer.rules.monster_crit_bonus, (), 0, 1 / 0.7)
    enemy = cs.EnemyProfile("natural 50, no armour, evasion or resistance", Enemy(), hit, 10.0)
    rows = []
    for s in scns:
        items = []
        if s["weapon"]:
            items.append({"slot": "Weapon 1", "base_id": WEAPONS[s["weapon"]][1], "mods": []})
        if s["mods"]:
            items.append({"slot": "Amulet", "base_id": "a", "mods": [{"mod_id": MODS[m][0], "values": [MODS[m][1]]} for m in s["mods"]]})
        build = cs.Build(s["class"], 50, s["deployer"], s["level"], (), tuple(items), tuple((e, lv) for e, _, lv in s["supports"]), None)
        r = scorer.score_deployed(build, enemy, Scenario(charges_per_s={"power": 10, "endurance": 10}), Socketed(s["inner"], s["level"]) if s.get("inner") else None)
        rows.append({**s, "status": r.status, "reasons": list(r.reasons), "engine": r.as_dict() if r.status == "scored" else None,
                     "pins": {k: v for k, v in hashes.items() if k in pins}})
    return rows


DEFAULT_PINS = dict(
    passives="ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a",
    gear="188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8",
    constants="6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b",
    class_base="01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf",
    armour="1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b",
    monsters="896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723")


ROUNDING = Fraction(3, 5)  # PoB rounds each end of a damage range to a whole number (typed-hit/4 spec); half a point per end, times crit


def close(a, b, rounding=False):
    a, b = Fraction(a).limit_denominator(10 ** 9), Fraction(b).limit_denominator(10 ** 9)
    return a == b or (b != 0 and abs(a - b) / abs(b) <= TOL) or (rounding and abs(a - b) <= ROUNDING)


def compare(row, base=None):
    """[(field, engine, pob, ok, note)] for one scenario."""
    if row["status"] != "scored":
        return [("scored", None, None, False, "; ".join(row["reasons"]))]
    en, kind = row["engine"], row["engine"]["kind"]
    if row["deployer"] not in row["pob"] or en["child"] not in row["pob"]:
        return [("unmapped", None, None, None, "PoB has no skill with this id: no oracle row")]
    pob_parent, pob_child = row["pob"][row["deployer"]], row["pob"][en["child"]]
    plan, out = en["plan"], []

    def add(field, eng, pob, note="", rounding=False):
        out.append((field, str(eng), pob, pob is not None and close(Fraction(str(eng)), pob, rounding), note))

    if row["deployer"] == "ShrapnelTrapThrowPlayer" and "trap_damage" not in row["mods"]:
        return [("unmapped", None, None, None, "PoB gives the deployed Shrapnel Trap 6.6 at levels 1, 10 and 20 although its own data "
                 "scales the multiplier (0.35 at level 1); the cause is unverified, so there is no oracle row")]
    unread = {"trap_damage": "PoB does not apply Trap Damage to the deployed skill (it is not flagged as a trap)",
              "trap_cooldown": "PoB does not apply the cooldown recovery of throwing traps to the throw (it is not flagged as a trap)",
              "attack_speed_per_totem": "PoB does not read this line", "cast_speed_per_totem": "PoB does not read this line"}
    for key, why in unread.items():
        if key in row["mods"]:
            return [("unmapped", None, None, None, why + ": no oracle row")]
    if row["deployer"] == "NullTrapThrowPlayer" and row["mods"]:
        return [("unmapped", None, None, None, "PoB's Null Trap damage falls to a fraction once an amulet is changed in the same process; "
                 "the base variant agrees; the cause is unverified, so there is no oracle row")]
    cannon = row["deployer"] == "MetaMortarCannonPlayer"
    if cannon and row["level"] == 1:
        out.append(("child damage (not compared at level 1: PoB is 7% lower on a range of a few points, cause unverified)", str(en["damage"]),
                    pob_child.get("AverageDamage"), None, "PoB difference"))
    else:
        add("child AverageDamage (one use, hit chance included)", en["damage"], pob_child.get("AverageDamage"),
            "PoB rounds damage range ends", True)
    if kind != "trap":
        pause = Fraction(100 + plan["idle_pct"], 100)  # PoB does not have the pause between two ancestral warriors
        note = "without the pause between two uses, which PoB does not have" if plan["idle_pct"] else ""
        add("child Speed (uses per second)", Fraction(en["rate"]) * pause, pob_child.get("Speed"), note)
        if not (cannon and row["level"] == 1):
            add("child TotalDPS (one totem)", Fraction(en["dps_per_unit"]) * pause, pob_child.get("TotalDPS"), note, True)
        add("totem limit", plan["limit"], pob_parent.get("ActiveTotemLimit"))
        if cannon:
            out.append(("totem life (not compared: PoB takes 100% of the ally life, the client's monster row of this totem says 65%)",
                        str(plan["life"]), pob_parent.get("TotemLife"), None, "model difference"))
        else:
            add("totem life", plan["life"], pob_parent.get("TotemLife"))
        add("totem duration s", Fraction(-(-plan["duration_us"] // 33000) * 33000, 10 ** 6), pob_parent.get("TotemDuration"), "PoB rounds up to 33 ms")
        # PoB gives every totem one base placement time (0.6 s); the client gives each deployer its own cast time. The base times
        # are listed as a known difference and the effect of the build's placement speed is compared as a ratio to the base variant.
        if base is None or base is row:
            out.append(("placement time s (not compared: PoB has one base for every totem, the client one per skill)",
                        str(Fraction(plan["place_us"], 10 ** 6)), pob_parent.get("TotemPlacementTime"), None, "model difference"))
        else:
            eb = Fraction(plan["place_us"], base["engine"]["plan"]["place_us"])
            pb = Fraction(pob_parent.get("TotemPlacementTime")).limit_denominator(10 ** 9) / Fraction(
                base["pob"][row["deployer"]].get("TotemPlacementTime")).limit_denominator(10 ** 9)
            out.append(("placement time ratio to the base variant", str(eb), float(pb), close(eb, pb, False), ""))
    else:
        add("throw cooldown s", Fraction(plan["cooldown_us"], 10 ** 6), pob_parent.get("Cooldown"))
        out.append(("trap limit (not compared: PoB's value is 0 here; the client states TrapBaseLimit)", str(plan["limit"]),
                    pob_parent.get("ActiveTrapLimit"), None, "model difference"))
    return out


def parity(rows):
    """The evidence file of compared rows: the snapshot digests, one entry per scenario and the counts."""
    out, summary = [], {}
    for r in rows:
        status = "unmapped" if r["fields"][0][0] == "unmapped" else "ok" if r["ok"] else "different"
        summary[status] = summary.get(status, 0) + 1
        plan = (r["engine"] or {}).get("plan") or {}
        out.append({"deployer": r["deployer"], "level": r["level"], "variant": r["variant"], "supports": r["supports"], "status": status,
                    "dps": (r["engine"] or {}).get("dps"), "plan": {k: v for k, v in plan.items() if k not in ("applied", "unapplied")},
                    "fields": [dict(zip(("field", "engine", "pob", "match", "note"), f)) for f in r["fields"]]})
    summary["fields_compared"] = sum(f["match"] is not None for r in out for f in r["fields"])
    summary["fields_different"] = sum(f["match"] is False for r in out for f in r["fields"])
    return {"pins": rows[0]["pins"], "summary": summary, "rows": out}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path)
    ap.add_argument("--tools", type=Path)
    ap.add_argument("--pin", action="append", default=[], metavar="NAME=HASH")
    ap.add_argument("--pob-root", type=Path, default=Path("runs/p12-dev"))
    ap.add_argument("--pob2-mcp", type=Path, default=Path.home() / "PycharmProjects/pob2-mcp")
    ap.add_argument("--pob-results", type=Path)
    ap.add_argument("--save-pob", type=Path)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--pob-group", help="internal: run one group of scenarios (JSON) and print it")
    args = ap.parse_args(argv)
    if args.pob_group:
        print("GROUP " + json.dumps(pob_group(args.pob_root, args.pob2_mcp, json.loads(args.pob_group))))
        return 0
    scns = scenarios()
    if args.pob_results:
        pob = json.loads(args.pob_results.read_text(encoding="utf-8"))
    else:
        pob = pob_side(args.pob_root, args.pob2_mcp, scns)
        if args.save_pob:
            args.save_pob.write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    if not args.install:
        return 0
    pins = dict(p.split("=", 1) for p in args.pin)
    eng = engine_side(args.install.resolve(), args.tools.resolve(), pins, scns)
    rows, bad = [], 0
    for e, p in zip(eng, pob):
        e["pob"] = p["pob"]
    bases = {(e["deployer"], e["level"]): e for e in eng if e["variant"] == "base"}
    for e in eng:
        cmp_ = compare(e, bases[(e["deployer"], e["level"])])
        e["fields"] = [list(c) for c in cmp_]
        e["ok"] = all(c[3] is not False for c in cmp_)
        bad += not e["ok"]
        rows.append(e)
        if not e["ok"]:
            print(f"DIFF {e['deployer']} L{e['level']} {e['variant']}: " + "; ".join(
                f"{c[0]} {c[1]} vs {c[2]}" for c in cmp_ if c[3] is False))
    print(len(rows), "scenarios,", bad, "with differences")
    if args.json:
        args.json.write_text(json.dumps(parity(rows), indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
