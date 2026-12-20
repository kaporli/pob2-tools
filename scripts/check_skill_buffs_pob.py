"""Dev-only oracle for skill buffs (#320): `combat.buffs` against PoB 0.26.0 (2e216b1, runs/p12-dev). PoB is an oracle, never engine data.

Each row builds a PoB build with one socket group (the buff skill and its supports), reads the modifier PoB puts on the player or the
enemy, and compares it with what `combat.buffs.resolve` reads from the client snapshot (`catalog.skill_buffs`) for the same skill,
level, supports, stacks and enemy rarity:

* breach: Into the Breach, percent of damage gained as extra Chaos from the Purple Flames (PoB: `DamageGainAsChaos` BASE of the player),
  at gem level 1 and 18, with Remnant supports, with 5 and 10 stacks. PoB floors the percent of one flame.
* banner: War Banner, the "Aura grants" rows (PoB: `Damage` MORE with the Attack flag and `Accuracy` INC, with the config "Is Banner
  Planted?"). PoB has no attack speed row for the banner: the engine's is listed, not compared.
* curse: Despair alone, with Heightened Curse, and with the Blasphemy support (level 13) on enemies of Normal and Unique rarity (PoB
  config "Is the enemy a Boss?" None and Pinnacle; the Pinnacle one is a Unique enemy): resistance points taken off (PoB: enemy
  `ChaosResist` BASE, whole points).
* direstrike: Direstrike II on Withering Presence, `Damage` INC with the Attack flag (PoB: while on Low Life).

With --pob-results the PoB side is read from a saved file (no PoB needed); without it PoB runs (--pob2-mcp, --pob-root). PYTHONPATH
`pob2-optimizer;scripts`.
"""
import argparse
import json
import sys
from pathlib import Path

DOC = """<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
	<Build ascendClassName="None" characterLevelAutoMode="false" className="Monk" level="90" mainSocketGroup="1" targetVersion="0_1" viewMode="TREE">
		<Buffs buffList="" combatList="" curseList=""/>
	</Build>
	<Skills activeSkillSet="1" defaultGemLevel="normalMaximum" defaultGemQuality="nil" showLegacyGems="false" showSupportGemTypes="ALL" sortGemsByDPS="true" sortGemsByDPSField="CombinedDPS" matchGemLevelToCharacterLevel="false" activeSkillSetId="1">
		<SkillSet id="1"><Skill enabled="true" label="" mainActiveSkill="1" slot="">{gems}</Skill></SkillSet>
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
GEM = ('<Gem enabled="true" enableGlobal1="true" enableGlobal2="true" level="{level}" nameSpec="{effect}" quality="0" '
       'skillId="{effect}" count="1"/>')
CONFIG = "build.configTab.input.%s=%s build.configTab:BuildModList() build.buildFlag=true build.calcsTab:BuildOutput() return 1"
PLAYER = ("local db=build.calcsTab.mainEnv.player.modDB local r={} local cfg={flags=ModFlag.Attack,keywordFlags=0} "
          "for _,t in ipairs(db:Tabulate(%s,cfg,%s)) do r[#r+1]={t.value,t.mod.source or ''} end return r")
GAIN = "return {build.calcsTab.mainEnv.player.modDB:Sum('BASE',nil,'DamageGainAsChaos')}"
ENEMY = ("local db=build.calcsTab.mainEnv.enemyDB local r={} for _,t in ipairs(db:Tabulate('BASE',nil,'ChaosResist')) do "
         "r[#r+1]={t.value,t.mod.source or ''} end return r")
BREACH, BANNER, DESPAIR, WP = "IntoTheBreachPlayer", "WarBannerPlayer", "DespairPlayer", "WitheringPresencePlayer"
RESONANCE, HEIGHTENED, BLASPHEMY, DIRESTRIKE = ("SupportInterludePlayerTwo", "SupportCurseEffectPlayer", "SupportBlasphemyPlayer",
                                                  "SupportDirestrikePlayerTwo")
ROWS = [
    {"id": "breach_l1_10", "kind": "breach", "skill": BREACH, "level": 1, "supports": [], "stacks": 10},
    {"id": "breach_l18_10", "kind": "breach", "skill": BREACH, "level": 18, "supports": [], "stacks": 10},
    {"id": "breach_l18_5", "kind": "breach", "skill": BREACH, "level": 18, "supports": [], "stacks": 5},
    {"id": "breach_l18_resonance_10", "kind": "breach", "skill": BREACH, "level": 18, "supports": [[RESONANCE, 1]], "stacks": 10},
    {"id": "banner_l14", "kind": "banner", "skill": BANNER, "level": 14, "supports": []},
    {"id": "despair_normal", "kind": "curse", "skill": DESPAIR, "level": 18, "supports": [], "rarity": "Normal", "boss": "None"},
    {"id": "despair_unique", "kind": "curse", "skill": DESPAIR, "level": 18, "supports": [], "rarity": "Unique", "boss": "Pinnacle"},
    {"id": "despair_heightened", "kind": "curse", "skill": DESPAIR, "level": 18, "supports": [[HEIGHTENED, 1]], "rarity": "Normal",
     "boss": "None"},
    {"id": "despair_blasphemy", "kind": "curse", "skill": DESPAIR, "level": 18, "supports": [[BLASPHEMY, 13]], "rarity": "Normal",
     "boss": "None"},
    {"id": "despair_blasphemy_unique", "kind": "curse", "skill": DESPAIR, "level": 18, "supports": [[BLASPHEMY, 13]],
     "rarity": "Unique", "boss": "Pinnacle"},
    {"id": "despair_blasphemy_heightened_unique", "kind": "curse", "skill": DESPAIR, "level": 18,
     "supports": [[BLASPHEMY, 13], [HEIGHTENED, 1]], "rarity": "Unique", "boss": "Pinnacle"},
    {"id": "direstrike_wp", "kind": "direstrike", "skill": WP, "level": 12, "supports": [[DIRESTRIKE, 1]]},
]


def gems(row):
    return "".join(GEM.format(effect=e, level=lv) for e, lv in [(row["skill"], row["level"])] + [tuple(s) for s in row["supports"]])


def run_pob(mcp, root):
    sys.path.insert(0, str(mcp.resolve()))
    from pob2mcp.engine import Pob2Engine
    e = Pob2Engine(str(root.resolve()))

    def config(name, value):
        e.eval_lua(CONFIG % (name, json.dumps(value)))
    out = {}
    for row in ROWS:
        e.call("load_build_xml", {"xml": DOC.replace("{gems}", gems(row)), "name": row["id"]})
        kind = row["kind"]
        if kind == "breach":
            config("purpleFlameStacks", row["stacks"])
            out[row["id"]] = {"gain_as_chaos": e.eval_lua(GAIN)[0]}
        elif kind == "banner":
            config("bannerPlanted", True)
            out[row["id"]] = {"damage_more": e.eval_lua(PLAYER % ("'MORE'", "'Damage'")),
                              "accuracy_inc": e.eval_lua(PLAYER % ("'INC'", "'Accuracy'")),
                              "speed_inc": e.eval_lua(PLAYER % ("'INC'", "'Speed'"))}
        elif kind == "curse":
            config("enemyIsBoss", row["boss"])
            out[row["id"]] = {"chaos_resist": e.eval_lua(ENEMY)}
        else:
            config("conditionLowLife", True)
            out[row["id"]] = {"damage_inc": e.eval_lua(PLAYER % ("'INC'", "'Damage'"))}
    return out


def pick(rows, source):
    got = [v for v, s in rows if source in s]
    return got[0] if got else None


def engine_side(install, tools, pob):
    from pob2opt.catalog import skill_buffs
    from pob2opt.combat import buffs
    from pob2opt.domain.identity import content_hash
    snap = skill_buffs.capture(install, tools)
    digest = content_hash(snap)
    skill_buffs.load(snap, digest)
    results = []
    for row in ROWS:
        b = buffs.BuffSkill(row["skill"], row["level"], tuple(tuple(s) for s in row["supports"]), stacks=row.get("stacks"))
        got = buffs.resolve(snap, (b,), (), row.get("rarity", "Normal"))
        theirs = pob[row["id"]]
        checks = []
        if row["kind"] == "breach":
            checks.append(("gain_as_chaos", dict(got.gain).get("DamageGainAsChaos"), theirs["gain_as_chaos"]))
        elif row["kind"] == "banner":
            mine = {(r["name"], r["kind"]): r["value"] for r in got.rows}
            checks.append(("damage_more", mine.get(("Damage", "MORE")), pick(theirs["damage_more"], "WarBanner")))
            checks.append(("accuracy_inc", mine.get(("Accuracy", "INC")), pick(theirs["accuracy_inc"], "WarBanner")))
            checks.append(("speed_inc (engine only)", mine.get(("Speed", "INC")), pick(theirs["speed_inc"], "WarBanner")))
        elif row["kind"] == "curse":
            points = dict(got.enemy).get("chaos")
            checks.append(("chaos_resist_points", int(points) if points is not None else None,
                           -pick(theirs["chaos_resist"], "Despair")))
        else:
            mine = [r for r in got.rows if r["name"] == "Damage" and r["kind"] == "INC"]
            checks.append(("damage_inc", mine[0]["value"] if mine else None, pick(theirs["damage_inc"], "Direstrike")))
            checks.append(("requires (engine only)", list(mine[0]["requires"]) if mine else None, None))
        for name, mine, pobv in checks:
            only = "engine only" in name
            results.append({"row": row["id"], "check": name, "engine": mine, "pob": pobv, "ok": only or mine == pobv,
                            "compared": not only})
    return results, digest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--pob-results", type=Path)
    ap.add_argument("--save-pob", type=Path)
    ap.add_argument("--pob2-mcp", type=Path, default=Path.home() / "PycharmProjects/pob2-mcp")
    ap.add_argument("--pob-root", type=Path)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    for name in ("pob_results", "save_pob", "json", "install", "tools", "pob2_mcp", "pob_root"):  # the PoB engine changes directory
        if getattr(args, name):
            setattr(args, name, getattr(args, name).resolve())
    pob = json.loads(args.pob_results.read_text(encoding="utf-8")) if args.pob_results else run_pob(args.pob2_mcp, args.pob_root)
    if args.save_pob:
        args.save_pob.resolve().write_text(json.dumps(pob, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    results, digest = engine_side(args.install.resolve(), args.tools.resolve(), pob)
    for r in results:
        print("ok      " if r["ok"] else "MISMATCH", r["row"], r["check"], "engine", r["engine"], "pob", r["pob"])
    compared = [r for r in results if r["compared"]]
    print(f"{sum(r['ok'] for r in compared)}/{len(compared)} compared ok; skill_buffs {digest}")
    if args.json:
        args.json.resolve().write_text(json.dumps({"rows": results, "skill_buffs": digest}, indent=1, sort_keys=True) + "\n",
                                       encoding="utf-8", newline="\n")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
