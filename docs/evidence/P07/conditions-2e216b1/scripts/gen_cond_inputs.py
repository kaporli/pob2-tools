"""Builds scenarios_cond_in.json and condition_map.json (test tooling only).
Usage: python -I gen_cond_inputs.py <engine worktree> <runs dir> <out dir>
Reads client_stats_snapshot.json (out dir), passive-excerpt, gear-excerpt and p12-dev ConfigOptions.lua.
Every scenario carries the game `requires` strings (checked against client_stats.derive for each targeted carrier stat)
and the PoB config vars; the runner sets them off, then on."""
import json, re, sys
WT, RUNS, OUT = [a.replace("\\", "/").rstrip("/") for a in sys.argv[1:4]]
sys.path.insert(0, WT + "/pob2-optimizer")
from pob2opt.catalog import client_stats
snap = client_stats.load(json.load(open(OUT + "/client_stats_snapshot.json")))
pas = {p["graph_id"]: p for p in json.load(open(RUNS + "/passive-excerpt/passives.json"))["passives"]}
pob = {n["id"]: n for n in json.load(open(RUNS + "/passive-excerpt/pob_nodes_1_0.json"))["nodes"]}
mods = {m["id"]: m for m in json.load(open(RUNS + "/gear-excerpt/mods.json"))["mods"]}
lua = open(RUNS + "/gear-excerpt/ModItem.lua", encoding="utf8").read()
cfg = open(RUNS + "/p12-dev/src/Modules/ConfigOptions.lua", encoding="utf8").read()
CFGTYPE = dict(re.findall(r'var = "(\w+)", type = "(\w+)"', cfg))
MODS = {}
for m in re.finditer(r'\["(\w+)"\] = \{ type = "(\w+)", affix = "([^"]*)", ((?:"[^"]*", )+)statOrder', lua):
    MODS[m.group(1)] = re.findall(r'"([^"]*)"', m.group(4))


def requires_of(stat):
    r = client_stats.derive(stat, snap["stats"].get(stat), snap["text"].get(stat))
    return " ; ".join(r["requires"]), [t["name"] for t in r["templates"] or []]


def roll(line):
    def sub(m):
        a, b = float(m.group(1)), float(m.group(2))
        v = round(a + (b - a) * 0.5) if a.is_integer() and b.is_integer() else round(a + (b - a) * 0.5, 2)
        return str(int(v)) if float(v).is_integer() else str(v)
    return re.sub(r"\((-?[\d.]+)-(-?[\d.]+)\)", sub, line)


def item(slot, base, mod_ids=(), lines=()):
    ls = [roll(l) for i in mod_ids for l in MODS[i]] + list(lines)
    return {"slot": slot, "base": base, "quality": 0,
            "mods": [{"id": i, "template": MODS[i], "lines": [roll(l) for l in MODS[i]], "roll_fraction": 0.5} for i in mod_ids]
                    + ([{"id": None, "lines": list(lines)}] if lines else []),
            "text": "\n".join(["Rarity: Rare", "Parity " + base, base, "Quality: 0", "Item Level: 60", "Implicits: 0"] + ls)}


G = "Metadata/Items/Gems/SkillGemPlayerDefault"
SK = {"mace": ("Warrior", "Mace Strike", "Wooden Club", G + "1HMace"), "spell": ("Sorceress", "Fireball", "Withered Wand", None),
      "bow": ("Ranger", "Bow Shot", "Crude Bow", G + "Bow")}
SCEN, CMAP = [], {}


def S(name, kind, requires, config_on, nodes=(), items=(), lines=(), line_stat=None, armour=False, inverted=False, note=""):
    cls, skill, wb, gid = SK[kind]
    car = []
    for n in nodes:
        for st, v in pas[n]["stats"]:
            rq, tn = requires_of(st)
            car.append({"carrier": "node", "id": n, "name": pas[n]["name"], "stat": st, "value": v, "requires": rq, "templates": tn,
                        "pob_text": pob[n]["sd"], "targeted": rq in requires})
    for i in items:
        assert i in MODS, i
        for st, v in mods[i]["stats"]:
            rq, tn = requires_of(st)
            car.append({"carrier": "item_mod", "id": i, "stat": st, "value": v, "requires": rq, "templates": tn, "targeted": rq in requires})
    if line_stat:
        rq, tn = requires_of(line_stat)
        car.append({"carrier": "item_line", "id": None, "stat": line_stat, "value": None, "requires": rq, "templates": tn, "targeted": rq in requires})
    assert {c["requires"] for c in car if c["targeted"]} == set(requires), (name, requires)
    its = [item("Weapon 1", wb)]
    gl = [i for i in items if i.startswith("HandWraps")]
    ot = [i for i in items if not i.startswith("HandWraps")]
    if armour:
        its.append(item("Body Armour", "Rusted Cuirass"))
    if gl:
        its.append(item("Gloves", "Torn Gloves", gl))
    if ot or lines:
        its.append(item("Ring 1", "Ring", ot, lines))
    SCEN.append({"gem_id": gid, "name": name, "class": cls, "level": 50, "skill": skill, "skill_level": 1, "nodes": list(nodes), "items": its,
                 "supports": [], "requires": list(requires), "pob_config_vars": sorted(config_on), "config_on": config_on,
                 "condition_inverted": inverted, "carriers": car, "note": note, "config": {"enemyIsBoss": "None", "enemyLevel": 50}})
    for r in requires:
        e = CMAP.setdefault(r, {"pob_vars": sorted(config_on), "on": config_on, "var_types": {v: CFGTYPE[v] for v in config_on},
                                "inverted": inverted, "scenarios": []})
        assert e["pob_vars"] == sorted(config_on) and e["inverted"] == inverted, (r, e)
        e["scenarios"].append(name)


def on(var, val=True):
    return {var: val}


S("low_life", "mace", ["while on Low Life"], on("conditionLowLife"), nodes=[54437, 23650], items=["HandWrapsIncreasedLife2"])
S("full_life", "mace", ["while on Full Life", "when on Full Life"], on("conditionFullLife"), nodes=[52115],
  items=["HandWrapsAbyssModGlovesKurgalSuffixCastSpeedWhileOnFullMana"],
  note="Node 56453 (40% attack damage on Full Life, 60% on Low Life) left out so only one condition is toggled.")
S("low_mana", "mace", ["while on Low Mana"], on("conditionLowMana"), items=["HandWrapsIncreasedMana2"])
S("enemy_bleeding", "mace", ["against Bleeding Enemies"], on("conditionEnemyBleeding"), nodes=[55066, 57227])
S("enemy_blinded", "mace", ["against Blinded Enemies"], on("conditionEnemyBlinded"), nodes=[61373, 11836])
S("enemy_immobilised", "mace", ["against Immobilised Enemies"], on("conditionEnemyImmobilised"), nodes=[31745, 55058],
  items=["HandWrapsAbyssModGlovesAmanamuSuffixImmobilisationBuildUp"])
S("enemy_low_life", "mace", ["against Enemies that are ; on Low Life"], on("conditionEnemyLowLife"), nodes=[51867, 58939])
S("crit_recently_spell", "spell", ["if you've dealt a Critical Hit Recently"], on("conditionCritRecently"), nodes=[32404])
S("killed_recently", "mace", ["if you've Killed Recently"], on("conditionKilledRecently"), nodes=[40341])
S("hit_recently", "mace", ["if you have been Hit Recently"], on("conditionBeenHitRecently"), nodes=[54416], armour=True,
  note="Rusted Cuirass worn so the Armour node has a base to scale.")
S("ignited", "spell", ["while Ignited"], on("conditionIgnited"), nodes=[51868, 14265])
S("leeching", "mace", ["while Leeching"], on("conditionLeeching"), nodes=[46060], items=["HandWrapsDecayInfluenceFasterLeech1"])
S("moving", "mace", ["while moving"], on("conditionMoving"), nodes=[17077, 5049])
S("stationary", "mace", ["while stationary"], on("conditionStationary", 1), nodes=[46017, 1459],
  items=["ElementalDamageTakenWhileStationaryEssence1"])
S("surrounded", "mace", ["while Surrounded"], on("conditionSurrounded"), nodes=[16111, 7049, 22556], armour=True)
S("frenzy_charges", "mace", ["per Frenzy Charge"], on("useFrenzyCharges"), items=["AddedColdDamagePerFrenzyChargeEssence1"])
S("power_charges", "bow", ["per Power Charge"], on("usePowerCharges"), items=["HandWrapsMarksmanInfluenceProjectileSpeed2"])
S("endurance_charges", "mace", ["per Endurance Charge"], on("useEnduranceCharges"), lines=["4% increased Melee Damage per Endurance Charge"],
  line_stat="melee_damage_+%_per_endurance_charge",
  note="Unique-only stat melee_damage_+%_per_endurance_charge: the line is the game's wording for value 4 (no rare mod carries it).")
S("flask_effect", "mace", ["during any Flask Effect"], on("conditionUsingFlask"),
  items=["AttackAndCastSpeedDuringFlaskEffectEssence1", "ChaosResistanceWhileUsingFlaskEssence1"])
S("have_totem", "mace", ["while you have a Totem"], on("conditionHaveTotem"), nodes=[24259])
S("sprinting", "mace", ["while Sprinting"], on("conditionSprinting"), nodes=[54152, 15814], items=["TimeInfluenceSprintSpeed1"])
S("not_stunned_recently", "mace", ["if you haven't been Stunned Recently"], on("conditionStunnedRecently"), nodes=[35058], inverted=True,
  note="The game condition is negative: the stat applies while the config 'stunned recently' is OFF.")
S("mana_flask_8s", "mace", ["if you've used a Mana Flask in the past 8 seconds"], on("conditionUsingManaFlask"), nodes=[29875, 8607],
  note="PoB maps the wording to its UsingManaFlask condition (config conditionUsingManaFlask); there is no 8-second option.")
S("in_stealth", "mace", ["while in Stealth"], on("conditionInStealth"), nodes=[20236, 25226])
S("dodge_rolled_recently", "mace", ["if you've Dodge Rolled Recently"], on("conditionDodgeRolledRecently"), nodes=[20831])
S("shapeshifted", "mace", ["while Shapeshifted"], on("conditionShapeshifted"), nodes=[6222, 9037, 57608])
S("enemy_ailments", "mace", ["against Enemies affected by Elemental Ailments"], on("conditionEnemyIgnited"), nodes=[21572],
  note="PoB has no 'any ailment' toggle; the config var is a guess, kept only if the output changes.")

# Strings seen on the same stat families but with no scenario here (carriers are flask or out-of-scope stats); map only.
for r, v in {"when on Low Life": "conditionLowLife", "when on Full Life": "conditionFullLife"}.items():
    CMAP.setdefault(r, {"pob_vars": [v], "on": {v: True}, "var_types": {v: CFGTYPE[v]}, "inverted": False, "scenarios": []})
json.dump({"scenarios": SCEN}, open(OUT + "/scenarios_cond_in.json", "w"), indent=1)
json.dump(CMAP, open(OUT + "/condition_map.json", "w"), indent=1)
print(len(SCEN), "scenarios;", len(CMAP), "requires strings")
