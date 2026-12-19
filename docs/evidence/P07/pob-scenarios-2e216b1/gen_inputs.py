import json, re, sys
import os
# BASE env var: directory holding gear-excerpt/ and passive-excerpt/. Output goes next to this script.
BASE = os.environ.get("BASE", ".") + "/"
OUT = os.path.dirname(os.path.abspath(__file__)) + "/"
lua = open(BASE + "gear-excerpt/ModItem.lua", encoding="utf8").read()
MODS = {}
for m in re.finditer(r'\["(\w+)"\] = \{ type = "(\w+)", affix = "([^"]*)", ((?:"[^"]*", )+)statOrder', lua):
    i, ty, aff, lines = m.groups()
    MODS[i] = (ty, aff, re.findall(r'"([^"]*)"', lines))

ROLLS = [0.5, 0.0, 1.0, 0.25, 0.75]
_ri = [0]


def fmt(v):
    return str(int(v)) if float(v).is_integer() else ("%.2f" % v).rstrip("0").rstrip(".")


def roll_line(line, frac):
    vals = []

    def sub(m):
        a, b = float(m.group(1)), float(m.group(2))
        if a.is_integer() and b.is_integer():
            v = round(a + (b - a) * frac)
        else:
            v = round(a + (b - a) * frac, 2)
        vals.append(v)
        return fmt(v)

    out = re.sub(r"\((-?[\d.]+)-(-?[\d.]+)\)", sub, line)
    # fixed values (no range) are also recorded
    if not vals:
        vals = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", line)]
    return out, vals


def mod(mid, frac=None):
    ty, aff, lines = MODS[mid]
    if frac is None:
        frac = ROLLS[_ri[0] % len(ROLLS)]
        _ri[0] += 1
    out, allv = [], []
    for l in lines:
        t, v = roll_line(l, frac)
        out.append(t)
        allv.append(v)
    return {"id": mid, "type": ty, "template": lines, "roll_fraction": frac, "lines": out, "values": allv}


def item(slot, base, name, mods, ilvl=60, quality=0):
    lines = ["Rarity: Rare", name, base, "Quality: %d" % quality, "Item Level: %d" % ilvl, "Implicits: 0"]
    for m in mods:
        lines += m["lines"]
    return {"slot": slot, "base": base, "quality": quality, "text": "\n".join(lines), "mods": [
        {"id": m["id"], "values": m["values"], "lines": m["lines"], "roll_fraction": m["roll_fraction"], "template": m["template"]} for m in mods]}


def W(base, ids, q=0):
    return item("Weapon 1", base, "Parity " + base, [mod(i) for i in ids], quality=q)


def RING(ids, base="Ring"):
    return item("Ring 1", base, "Parity Ring", [mod(i) for i in ids])


def AMU(ids, base="Gold Amulet"):
    return item("Amulet", base, "Parity Amulet", [mod(i) for i in ids])


STD = {"enemyIsBoss": "None", "enemyLevel": 50}
NOARM = {"enemyIsBoss": "None", "enemyLevel": 50, "enemyArmour": 0, "enemyEvasion": 0}
ARM = {"enemyIsBoss": "None", "enemyLevel": 50, "enemyArmour": 3000}
S = []


def sc(name, cls, skill, nodes=(), items=(), supports=(), config=None, level=50):
    S.append({"gem_id": "Metadata/Items/Gems/SkillGemPlayerDefault1HMace" if skill == "Mace Strike" else None, "name": name, "class": cls, "level": level, "skill": skill, "skill_level": 1,
              "nodes": list(nodes), "items": list(items), "supports": list(supports),
              "config": dict(STD if config is None else config)})


# ---------------- attacks (mace / bow) ----------------
sc("mace_strike_bare_club", "Warrior", "Mace Strike", [], [W("Wooden Club", [])])
sc("mace_strike_phys_pct", "Warrior", "Mace Strike", [], [W("Wooden Club", ["LocalIncreasedPhysicalDamagePercent3"])])
sc("mace_strike_flat_phys_and_pct", "Warrior", "Mace Strike", [3027],
   [W("Morning Star", ["LocalAddedPhysicalDamage2", "LocalIncreasedPhysicalDamagePercent2"])])
sc("mace_strike_aspd_crit_acc", "Warrior", "Mace Strike", [9050, 378],
   [W("Morning Star", ["LocalIncreasedAttackSpeed2", "LocalCriticalStrikeChance1", "LocalIncreasedAccuracy2"])])
sc("mace_strike_fire_flat_nodes", "Warrior", "Mace Strike", [37608, 29270, 15427],
   [W("Wooden Club", ["LocalAddedFireDamage2", "LocalIncreasedPhysicalDamagePercent1"])])
sc("mace_strike_ring_added_phys", "Warrior", "Mace Strike", [375],
   [W("Morning Star", ["LocalAddedPhysicalDamage3"]), RING(["AddedPhysicalDamage2"])])
sc("mace_strike_amulet_crit", "Warrior", "Mace Strike", [630, 6010],
   [W("Morning Star", ["LocalIncreasedPhysicalDamagePercent4", "LocalCriticalStrikeChance3"]), AMU(["CriticalMultiplier2"])])
sc("mace_strike_acc_nodes_boss_default", "Warrior", "Mace Strike", [6010, 46071, 50588],
   [W("Wooden Club", ["LocalAddedPhysicalDamage2"])], config={})
sc("boneshatter_bare", "Warrior", "Boneshatter", [], [W("Morning Star", [])])
sc("boneshatter_phys_aspd", "Warrior", "Boneshatter", [55422, 3027],
   [W("Wooden Club", ["LocalIncreasedPhysicalDamagePercent2", "LocalIncreasedAttackSpeed1"])])
sc("boneshatter_heavy_swing", "Warrior", "Boneshatter", [58528],
   [W("Morning Star", ["LocalAddedPhysicalDamage2", "LocalIncreasedPhysicalDamagePercent3"])], supports=["Heavy Swing"])
sc("mace_strike_enemy_res_armour", "Warrior", "Mace Strike", [29270],
   [W("Morning Star", ["LocalAddedFireDamage3", "LocalAddedColdDamage2"])],
   config={"enemyIsBoss": "None", "enemyLevel": 50, "enemyFireResist": 30, "enemyColdResist": 20, "enemyArmour": 2000})
sc("bow_shot_bare", "Ranger", "Bow Shot", [], [W("Shortbow", [])])
sc("bow_shot_phys_flat", "Ranger", "Bow Shot", [3027],
   [W("Crude Bow", ["LocalAddedPhysicalDamage2", "LocalIncreasedPhysicalDamagePercent3"])])
sc("bow_shot_aspd_crit", "Ranger", "Bow Shot", [9050, 7066],
   [W("Recurve Bow", ["LocalIncreasedAttackSpeed3", "LocalCriticalStrikeChance2"])])
sc("bow_shot_elemental_nodes", "Ranger", "Bow Shot", [42794, 34612],
   [W("Shortbow", ["LocalAddedLightningDamage2", "LocalIncreasedPhysicalDamagePercent1", "LocalIncreasedAccuracy3"])])
sc("bow_shot_ring_amulet", "Ranger", "Bow Shot", [630],
   [W("Crude Bow", ["LocalAddedPhysicalDamage3"]), RING(["AddedFireDamage2"]), AMU(["CriticalStrikeChance2"])])
sc("lightning_arrow_phys_lightning", "Ranger", "Lightning Arrow", [64352, 29270],
   [W("Recurve Bow", ["LocalAddedPhysicalDamage2", "LocalIncreasedAttackSpeed1"])])
sc("lightning_arrow_conc_area", "Ranger", "Lightning Arrow", [],
   [W("Shortbow", ["LocalIncreasedPhysicalDamagePercent3"])], supports=["Concentrated Area"])
sc("bow_shot_deadly_poison_pct_acc", "Ranger", "Bow Shot", [50588],
   [W("Crude Bow", ["LocalIncreasedPhysicalDamagePercentAndAccuracyRating3"])], supports=["Deadly Poison I"])

# ---------------- spells ----------------
sp_w = lambda ids: W("Runic Fork", ids)
sc("fireball_bare", "Sorceress", "Fireball", [], [])
sc("fireball_fire_nodes", "Sorceress", "Fireball", [23450, 63021], [])
sc("fireball_spell_dmg_weapon", "Sorceress", "Fireball", [29652], [sp_w(["SpellDamageOnWeapon3", "FireDamagePrefixOnWeapon2"])])
sc("fireball_controlled_destruction", "Sorceress", "Fireball", [23450], [sp_w(["SpellAddedFireDamage3"])], supports=["Controlled Destruction"])
sc("firebolt_crit_nodes", "Sorceress", "Firebolt", [30117, 26682],
   [sp_w(["SpellCriticalStrikeChance2", "SpellDamageOnWeapon1"])])
sc("firebolt_cast_speed_ring", "Sorceress", "Firebolt", [52429, 54194],
   [sp_w(["SpellDamageOnWeapon2"]), RING(["SpellDamageRing2"])])
sc("firebolt_elemental_focus", "Sorceress", "Firebolt", [9141],
   [sp_w(["FireDamagePrefixOnWeapon3"])], supports=["Elemental Focus"])
sc("spark_bare", "Sorceress", "Spark", [], [])
sc("spark_lightning_nodes", "Sorceress", "Spark", [64352, 33292, 18822], [])
sc("spark_added_lightning_amulet", "Sorceress", "Spark", [29652],
   [sp_w(["SpellAddedLightningDamage2", "SpellCriticalStrikeMultiplier2"]), AMU(["LightningDamagePercent2"])])
sc("spark_boss_default", "Sorceress", "Spark", [55611, 63894], [sp_w(["SpellDamageOnWeapon3"])], config={})
sc("arc_cold_fire_mix", "Sorceress", "Arc", [9141, 25570],
   [sp_w(["SpellDamageOnWeapon2", "SpellCriticalStrikeChance1"])])
sc("frostbolt_cold_nodes", "Sorceress", "Frostbolt", [23455, 6554, 52429], [])
sc("frostbolt_cold_flat_res_pen", "Sorceress", "Frostbolt", [29652],
   [sp_w(["SpellAddedColdDamage3", "ColdDamagePrefixOnWeapon2"])],
   config={"enemyIsBoss": "None", "enemyLevel": 50, "enemyColdResist": 40})
sc("freezing_shards_nodes_weapon", "Sorceress", "Freezing Shards", [6554, 63894],
   [sp_w(["SpellDamageOnWeapon4", "SpellCriticalStrikeChance3"])])
sc("freezing_shards_conc_area_ctrl", "Witch", "Freezing Shards", [23455],
   [sp_w(["SpellAddedColdDamage2"])], supports=["Concentrated Area", "Controlled Destruction"])
sc("fireball_witch_ring_amulet", "Witch", "Fireball", [63894],
   [sp_w(["FireDamagePrefixOnWeapon1"]), RING(["SpellCriticalStrikeChanceRing2"]), AMU(["FireDamagePercent3"])])


sc("mace_strike_phys_pct_quality20", "Warrior", "Mace Strike", [], [W("Wooden Club", ["LocalIncreasedPhysicalDamagePercent3"], q=20)])
sc("bow_shot_phys_flat_quality20", "Ranger", "Bow Shot", [], [W("Crude Bow", ["LocalAddedPhysicalDamage2"], q=20)])

_noarm = ["mace_strike_bare_club", "mace_strike_phys_pct", "mace_strike_flat_phys_and_pct", "mace_strike_fire_flat_nodes", "boneshatter_bare",
          "boneshatter_phys_aspd", "bow_shot_bare", "bow_shot_phys_flat", "lightning_arrow_phys_lightning", "bow_shot_elemental_nodes",
          "mace_strike_phys_pct_quality20", "bow_shot_phys_flat_quality20"]
_arm = ["mace_strike_aspd_crit_acc", "mace_strike_ring_added_phys", "boneshatter_heavy_swing", "bow_shot_aspd_crit", "bow_shot_ring_amulet"]
for s in S:
    if s["name"] in _noarm:
        s["config"] = dict(NOARM)
    elif s["name"] in _arm:
        s["config"] = dict(ARM)


_ren = {"mace_strike_fire_flat_nodes": ("armour_breaker_flat_fire_nodes", "Armour Breaker"),
        "mace_strike_ring_added_phys": ("rolling_slam_ring_added_phys", "Rolling Slam"),
        "mace_strike_amulet_crit": ("armour_breaker_amulet_crit", "Armour Breaker"),
        "mace_strike_acc_nodes_boss_default": ("rolling_slam_acc_nodes_boss_default", "Rolling Slam"),
        "mace_strike_enemy_res_armour": ("armour_breaker_enemy_res_armour", "Armour Breaker"),
        "bow_shot_elemental_nodes": ("ice_shot_elemental_nodes", "Ice Shot"),
        "bow_shot_ring_amulet": ("rain_of_arrows_ring_amulet", "Rain of Arrows"),
        "bow_shot_deadly_poison_pct_acc": ("tornado_shot_deadly_poison_pct_acc", "Tornado Shot")}
for s in S:
    if s["name"] in _ren:
        s["name"], s["skill"] = _ren[s["name"]]
        s["gem_id"] = None
    if s["name"] == "freezing_shards_conc_area_ctrl":
        s["name"] = "freezing_shards_controlled_destruction"
        s["supports"] = ["Controlled Destruction"]
    if s["name"] == "mace_strike_aspd_crit_acc":
        s["supports"] = ["Deep Cuts I"]
_noarm += ["armour_breaker_flat_fire_nodes", "ice_shot_elemental_nodes"]
for s in S:
    if s["name"] in ("armour_breaker_flat_fire_nodes", "ice_shot_elemental_nodes"):
        s["config"] = dict(NOARM)
    if s["name"] in ("rolling_slam_ring_added_phys", "rain_of_arrows_ring_amulet"):
        s["config"] = dict(ARM)
    if s["name"] in ("armour_breaker_amulet_crit", "tornado_shot_deadly_poison_pct_acc"):
        s["config"] = dict(STD)

if __name__ == "__main__":
    # verify node values vs client
    nodes = {n["id"]: n for n in json.load(open(BASE + "passive-excerpt/pob_nodes.json"))["nodes"]}
    pas = {p["graph_id"]: p for p in json.load(open(BASE + "passive-excerpt/passives.json"))["passives"]}
    for s in S:
        for n in s["nodes"]:
            pn, cl = nodes[n], pas[n]
            assert len(pn["mods"]) == 1 and not pn["mods"][0]["tags"], n
            assert len(cl["stats"]) == 1 and cl["stats"][0][1] == pn["mods"][0]["value"] and cl["name"] == pn["name"], n
    json.dump({"scenarios": S}, open(OUT + "scenarios_in.json", "w"), indent=1)
    print(len(S))
