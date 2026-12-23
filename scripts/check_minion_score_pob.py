"""Dev-only PoB 0.26.0 check of the minion score's modifiers (#330): the minion's attack, life, evasion and resistances with companion,
ally in presence and scaled minion stats, against `evaluation.minion_score`. PoB is a check only; the engine reads the client. PoB runs
headless (`pob2mcp.engine.Pob2Engine`, never the MCP server) through scripts/pob_minion_runner.lua, as in check_minions_pob.py.

  python scripts/check_minion_score_pob.py --install <game> --tools <tools> --pob2-mcp ~/PycharmProjects/pob2-mcp \
      --pob-root <PoB checkout> --out docs/evidence/MINION-SCORE/parity.json
"""
import argparse
import json
import sys
from fractions import Fraction
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "pob2-optimizer")]

import check_minions_pob as base  # noqa: E402

from pob2opt.catalog import client_constants, minion_model, minion_monsters, minion_stats  # noqa: E402
from pob2opt.chayula.client import read_files  # noqa: E402
from pob2opt.combat import minion_mods, minions as mn  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.combat.modifiers import rnd  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import minion_score as ms  # noqa: E402

MODEL = ROOT / "docs" / "evidence" / "MINION-SCORE" / "snapshot.json"
MONSTERS = ROOT / "docs" / "evidence" / "MINION-MONSTERS" / "snapshot.json"
P = "allies_in_presence_"
# PoB wording of a custom modifier: the parent stats the engine reads for it.
MODS = {
    "companion_damage": ("Companions deal 40% increased Damage", (("companion_damage_+%", 40),)),
    "companion_chaos": ("Companions gain 20% Damage as Extra Chaos Damage", (("companion_%_damage_as_chaos", 20),)),
    "companion_cold": ("Companions gain 15% Damage as Extra Cold Damage", (("companion_%_damage_as_cold", 15),)),
    "ally_damage": ("Allies in your Presence deal 30% increased Damage", ((P + "damage_+%", 30),)),
    "ally_speed": ("Allies in your Presence have 10% increased Attack Speed", ((P + "attack_speed_+%", 10),)),
    "ally_crit": ("Allies in your Presence have 30% increased Critical Hit Chance", ((P + "critical_strike_chance_+%", 30),)),
    "ally_bonus": ("Allies in your Presence have 25% increased Critical Damage Bonus", ((P + "critical_strike_multiplier_+", 25),)),
    "ally_fire": ("Allies in your Presence deal 10 to 20 added Attack Fire Damage",
                  ((P + "attack_minimum_added_fire_damage", 10), (P + "attack_maximum_added_fire_damage", 20))),
    "ally_resist": ("Allies in your Presence have +12% to all Elemental Resistances", ((P + "resist_all_elements_%", 12),)),
    "minion_damage": ("Minions deal 50% increased Damage", (("minion_damage_+%", 50),)),
    "cast_speed": ("Minions have 20% increased Cast Speed", (("minion_cast_speed_+%", 20),)),
    "both_speeds": ("Minions have 20% increased Attack and Cast Speed", (("minion_attack_and_cast_speed_+%", 20),)),
    "minion_life": ("Minions have 33% increased maximum Life", (("minion_maximum_life_+%", 33),)),
}
SCENARIOS = [(skill, 10, (m,)) for skill in ("Raise Zombie", "Wolf Pack") for m in MODS] + [
    ("Wolf Pack", 10, ("companion_damage", "minion_damage", "ally_damage", "ally_fire", "companion_chaos")),
    ("Raise Zombie", 10, ("minion_damage", "ally_damage", "ally_fire", "ally_crit", "ally_bonus"))] + [
    (skill, level, mods) for skill in ("Skeletal Storm Mage", "Skeletal Frost Mage")
    for level, mods in ((1, ()), (10, ()), (20, ()), (10, ("minion_damage",)), (10, ("cast_speed",)), (10, ("both_speeds",)), (10, ("ally_fire", "ally_crit")))] + [
    ("Skeletal Storm Mage", level, mods, "DeathStormSkeletonStormMageMinion", 2) for level, mods in ((10, ()), (19, ("minion_damage", "both_speeds")))]
# The minions whose monster is a choice: (gem id, client skill id, monster, gem level, mods), their pools only.
W = "Metadata/Monsters/"
CHOSEN = [(gem, skill, W + monster, level, mods)
          for gem, skill, monsters in (("SkillGemSummonSpectre", "SummonSpectrePlayer", ("Ghouls/Ghoul", "Gargoyle/GargoyleGolemRed", "Skeletons/BoneRabble/BoneRabbleSquire",
                                                                              "VaalHumanoids/VaalHumanoidShieldLegs/VallHumanoidShieldLegs")),
                                       ("SkillGemSummonBeast", "SummonBeastPlayer", ("Wolves/Wolf1", "GoreCharger/GoreCharger", "ElephantRhino/ElephantRhino")))
          for monster in monsters for level, mods in ((1, ()), (10, ()), (19, ("minion_life", "ally_resist")))]


def chosen_side(data, model, monsters, rules, skill_id, monster, level, mods):
    """The pools of a chosen monster, with its own stats, as `minion_score` makes them."""
    skill = data.skill(skill_id)
    stats = {**dict(skill.constants), **dict(dict(skill.level_stats).get(level, ())), **{k: 1 for k in skill.implicit}}
    facts = {"max_life": 1000, "strength": 0, "dexterity": 0, "evasion": 0}
    m = minion_mods.read(data, model, skill, [("d", k, v) for x in mods for k, v in MODS[x][1]], (), facts, frozenset({minion_mods.PRESENCE}), {}, stats)
    mine = ms._own(monsters, skill, ms.Scenario(skill_id, level, monster), monster, m, stats, [])
    lvl = mn.minion_level(data, level)
    pool = ms.pools(monsters.extend(data), monster, lvl, mine, rules, model["popups"], facts=facts, rarity=mn.rarity(skill))
    return {"level": lvl, "life": pool.life, "energy_shield": pool.energy_shield, "armour": pool.armour, "evasion": pool.evasion, "spirit": 0, "duration": None,
            "limit": None, **{f"{k}_resist": dict(pool.resistances).get(k, 0) for k in ("fire", "cold", "lightning", "chaos")}}


def pob_resistances(install, tools):
    """{(skill id, monster): PoB's resistances of its type}: PoB exports the first resistance row of a type, the client's table lists them all; the
    normal value of a spectre and the rare one of a companion."""
    elements = ("Fire", "Cold", "Lightning", "Chaos")
    t = read_files(install, tools, (), (("MonsterVarieties", ("Id", "MonsterType")), ("MonsterTypes", ("MonsterResistances",)),
                                        ("MonsterResistances", tuple(f"{e}{n}" for e in elements for n in (1, 3)))))[3]["tables"]
    rows = {r["Id"]: t["MonsterResistances"][t["MonsterTypes"][r["MonsterType"]]["MonsterResistances"][0]] for r in t["MonsterVarieties"]
            if r["Id"] in {monster for _, _, monster, _, _ in CHOSEN}}
    return {(skill, monster): {e.lower(): rows[monster][f"{e}{3 if skill == 'SummonBeastPlayer' else 1}"][0] for e in elements}
            for _, skill, monster, _, _ in CHOSEN}


def chosen_known(data, monster, level, mods, first):
    """The known differences of a chosen monster: those of `check_minions_pob.known`, its life with the increased life, and the resistances."""
    out = base.known(data, monster, level, lambda: {})
    rows = [r for x in mods for r in MODS[x][1]]
    total = out["life"][0] + out["energy_shield"][0]
    share = data.variety(monster).es_from_life * data.base.energy_shield_share / 100
    out["life"] = (rnd(Fraction(total * (100 + sum(v for k, v in rows if k == "minion_maximum_life_+%")), 100) * (100 - Fraction(share)) / 100),
                   "PoB takes the Energy Shield share after the increased life; the client splits the base first (0x282ad80)")
    gear = sum(v for k, v in rows if k == P + "resist_all_elements_%")
    out.update({f"{e}_resist": (x + (gear if e != "chaos" else 0), "PoB reads the first resistance row of a monster type; the type lists more, one per element")
                for e, x in first.items()})
    return out


def engine_side(data, model, rules, name, level, mods, enemy, effect=None):
    skill_id, variety = base.SKILLS[name]
    skill = data.skill(skill_id)
    stats = {**dict(skill.constants), **dict(dict(skill.level_stats).get(level, ())), **{k: 1 for k in skill.implicit}}
    rows = [("d", k, v) for m in mods for k, v in MODS[m][1]]
    facts = {"max_life": 1000, "strength": 0, "dexterity": 0, "evasion": 0}
    got = minion_mods.read(data, model, skill, rows, (), facts, frozenset({minion_mods.PRESENCE}), {}, stats)
    got.sums.update(puppet_stacks=0, souls=0, puppet_damage=0, puppet_speed=0)
    lvl = mn.minion_level(data, level)
    pool = ms.pools(data, variety, lvl, got, rules, model["popups"], facts=facts)
    hit = ms.attack(data, model, variety, lvl, got, enemy, rules, skill=skill, facts=facts, popups=model["popups"], effect=effect)
    out = {"level": lvl, "life": pool.life, "energy_shield": pool.energy_shield, "armour": pool.armour, "evasion": pool.evasion, "spirit": 0, "duration": None, "limit": None, **{f"{k}_resist": dict(pool.resistances).get(k, 0)
                                                                         for k in ("fire", "cold", "lightning", "chaos")},
           "speed": ms.most_uses(data, hit, got)[0], "crit_pct": hit["crit_pct"], "crit_multiplier": hit["crit_multiplier"],
           "average_hit": hit["per_hit"]}
    for t, lo, hi in hit["ranges"]:
        out[f"{t}_min"], out[f"{t}_max"] = lo, hi
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("--install", "--tools"):
        ap.add_argument(name, type=Path, required=True)
    ap.add_argument("--pob2-mcp", required=True)
    ap.add_argument("--pob-root", required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    args.out = args.out.resolve()
    raw, model = (json.loads(p.read_text(encoding="utf-8")) for p in (base.SNAPSHOT, MODEL))
    data, model = minion_stats.load(raw, content_hash(raw)), minion_model.load(model, content_hash(model))
    consts = client_constants.capture(args.install.resolve(), args.tools.resolve())
    rules = client_constants.load(consts, content_hash(consts))
    variants = [{**base.variant(n, lvl, ()), "name": f"{n} L{lvl} " + "+".join(m), "mods": "\n".join(MODS[x][0] for x in m),
                 "minion_skill": own[1] if own else None} for n, lvl, m, *own in SCENARIOS]
    monsters = json.loads(MONSTERS.read_text(encoding="utf-8"))
    monsters = minion_monsters.load(monsters, content_hash(monsters))
    variants += [{"name": f"{skill} {monster} L{level}", "class": "Witch", "level": 90, "skill": skill, "gem": "Metadata/Items/Gems/" + gem, "skill_level": level, "mods": "\n".join(MODS[x][0] for x in mods),
                  "monster": monster} for gem, skill, monster, level, mods in CHOSEN]
    first = pob_resistances(args.install.resolve(), args.tools.resolve())
    results = base.run_pob(variants, args.pob2_mcp, args.pob_root)
    rows, bad = [], 0
    for (_, skill, monster, level, mods), pob in zip(CHOSEN, results[len(SCENARIOS):]):
        title = f"{skill} {monster.removeprefix(W)} L{level} " + "+".join(mods)
        if "error" in pob or pob["type"] != monster:
            raise SystemExit(f"{title}: {pob.get('error') or pob['type']}")
        side = chosen_side(data, model, monsters, rules, skill, monster, level, mods)
        fields = [f for f in base.compare(pob, side, chosen_known(monsters.extend(data), monster, pob["level"], mods, first[skill, monster])) if f["field"] != "spirit"]
        bad += sum(not f["ok"] and "known_difference" not in f for f in fields)
        rows.append({"scenario": title, "fields": fields})
    for (name, level, mods, *own), pob in zip(SCENARIOS, results):
        title = f"{name} L{level} " + "+".join(mods) + (f" {own[0]}" if own else "")
        if "error" in pob:
            raise SystemExit(f"{title}: {pob['error']}")
        e = pob["enemy"]
        enemy = Enemy(armour=int(e["armour"]), resistances=tuple((n, int(e[n])) for n in ("fire", "cold", "lightning", "chaos")))
        side = partial(engine_side, data, model, rules, name, level, mods, enemy, own[0] if own else None)
        fields = [f for f in base.compare(pob, side(), base.known(data, base.SKILLS[name][1], pob["level"], side)) if f["field"] != "spirit"]
        missing = {"life", "evasion", "fire_resist", "speed", "crit_pct", "average_hit"} - {f["field"] for f in fields}
        if missing:  # a check that compares nothing must not pass
            raise SystemExit(f"{title}: PoB gave no {sorted(missing)}")
        bad += sum(not f["ok"] and "known_difference" not in f for f in fields)
        rows.append({"scenario": title, "fields": fields})
    total = sum(len(r["fields"]) for r in rows)
    known = sum("known_difference" in f for r in rows for f in r["fields"])
    args.out.write_text(json.dumps({"schema": "check_minion_score_pob/2", "fields": total, "mismatches": bad, "known_differences": known, "rows": rows}, indent=1) + "\n",
                        encoding="utf-8", newline="\n")
    for r in rows:
        for f in r["fields"]:
            if not f["ok"] and "known_difference" not in f:
                print(r["scenario"], f)
    print(f"{total} fields, {bad} differ, {known} known differences")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
