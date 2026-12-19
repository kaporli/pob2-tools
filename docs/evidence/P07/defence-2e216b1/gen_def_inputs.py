import json, re
import os
BASE = os.environ.get("BASE", "./")  # directory holding the excerpt folders
lua = open(BASE + "gear-excerpt/ModItem.lua", encoding="utf8").read()
MODS = {}
for m in re.finditer(r'\["(\w+)"\] = \{ type = "(\w+)", affix = "([^"]*)", ((?:"[^"]*", )+)statOrder', lua):
    i, ty, aff, lines = m.groups()
    MODS[i] = (ty, aff, re.findall(r'"([^"]*)"', lines))


def fmt(v):
    return str(int(v)) if float(v).is_integer() else ("%.2f" % v).rstrip("0").rstrip(".")


def roll_line(line, frac):
    vals = []

    def sub(m):
        a, b = float(m.group(1)), float(m.group(2))
        v = round(a + (b - a) * frac)
        vals.append(v)
        return fmt(v)

    out = re.sub(r"\((-?[\d.]+)-(-?[\d.]+)\)", sub, line)
    if not vals:
        vals = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", line)]
    return out, vals


def mod(mid, frac=0.5):
    if mid not in MODS:
        mid = [k for k in MODS if k.rstrip("_") == mid][0]
    ty, aff, lines = MODS[mid]
    out, allv = [], []
    for l in lines:
        t, v = roll_line(l, frac)
        out.append(t)
        allv.append(v)
    return {"id": mid, "type": ty, "template": lines, "roll_fraction": frac, "lines": out, "values": allv}


def item(slot, base, mods, ilvl=60):
    lines = ["Rarity: Rare", "Parity " + base, base, "Quality: 0", "Item Level: %d" % ilvl, "Implicits: 0"]
    for m in mods:
        lines += m["lines"]
    return {"slot": slot, "base": base, "quality": 0, "text": "\n".join(lines), "mods": [
        {k: m[k] for k in ("id", "values", "lines", "roll_fraction", "template")} for m in mods]}


def M(spec):
    return mod(spec[0], spec[1]) if isinstance(spec, tuple) else mod(spec)


def I(slot, base, *specs):
    return item(slot, base, [M(s) for s in specs])


S = []


def sc(name, cls, level, nodes=(), items=(), kind=""):
    S.append({"name": name, "kind": kind, "class": cls, "level": level, "skill": None,
              "nodes": list(nodes), "items": list(items), "supports": [],
              "config": {"enemyIsBoss": "None", "enemyLevel": level}})


R, A, B, R2, SH = "Ring 1", "Amulet", "Belt", "Ring 2", "Weapon 2"
BELT, RING = "Rawhide Belt", "Ring"
sc("base_warrior_1", "Warrior", 1, kind="baseline")
sc("base_witch_50", "Witch", 50, kind="baseline")
sc("base_ranger_90", "Ranger", 90, kind="baseline")
sc("belt_life_flat", "Warrior", 50, items=[I(B, BELT, "IncreasedLife7")], kind="item_resource")
sc("ring_mana_flat", "Sorceress", 50, items=[I(R, RING, "IncreasedMana5")], kind="item_resource")
sc("ring_es_flat", "Witch", 50, items=[I(R, RING, "IncreasedEnergyShield4")], kind="item_resource")
sc("amulet_life_pct_belt_life", "Warrior", 90, items=[I(A, "Jade Amulet", "MaximumLifeIncrease3"), I(B, BELT, ("IncreasedLife10", 1.0))], kind="item_resource")
sc("amulet_mana_pct_rings_mana", "Sorceress", 90, items=[I(A, "Lapis Amulet", "MaximumManaIncrease2"), I(R, RING, "IncreasedMana8"), I(R2, RING, ("IncreasedMana4", 0.0))], kind="item_resource")
sc("amulet_es_pct_rings_es", "Witch", 90, items=[I(A, "Lapis Amulet", "IncreasedEnergyShieldPercent3"), I(R, RING, "IncreasedEnergyShield5"), I(R2, RING, "IncreasedEnergyShield3")], kind="item_resource")
sc("belt_armour_flat", "Warrior", 50, items=[I(B, BELT, "IncreasedPhysicalDamageReductionRating4")], kind="item_defence")
sc("ring_evasion_flat", "Ranger", 50, items=[I(R, RING, "IncreasedEvasionRating4")], kind="item_defence")
sc("amulet_armour_pct_belt_armour", "Warrior", 90, items=[I(A, "Amber Amulet", "IncreasedPhysicalDamageReductionRatingPercent3"), I(B, BELT, "IncreasedPhysicalDamageReductionRating6")], kind="item_defence")
sc("amulet_evasion_pct_ring_evasion", "Ranger", 90, items=[I(A, "Jade Amulet", "IncreasedEvasionRatingPercent3"), I(R, RING, "IncreasedEvasionRating6")], kind="item_defence")
sc("mix_inc_defences_amulet_ring_belt", "Mercenary", 70, items=[I(A, "Jade Amulet", "IncreasedPhysicalDamageReductionRatingPercent2", "IncreasedEvasionRatingPercent2"), I(R, RING, "IncreasedEvasionRating3", "IncreasedEnergyShield3"), I(B, BELT, "IncreasedPhysicalDamageReductionRating3", "IncreasedLife5")], kind="item_defence")
sc("res_single_each_under_cap", "Warrior", 50, items=[I(R, RING, "FireResist4"), I(R2, RING, "ColdResist3"), I(B, BELT, "LightningResist5")], kind="item_res")
sc("res_all_ele_amulet_chaos_ring", "Witch", 50, items=[I(A, "Amber Amulet", "AllResistances4"), I(R, RING, "ChaosResist4")], kind="item_res")
sc("res_high_under_cap", "Warrior", 90, items=[
    I(R, RING, ("FireResist8", 1.0), ("ColdResist8", 1.0)), I(R2, RING, ("LightningResist7", 1.0)),
    I(B, BELT, ("FireResist5", 1.0), ("ColdResist7", 0.0), ("LightningResist8", 0.5))], kind="item_res")
sc("res_chaos_over_cap", "Ranger", 90, items=[I(R, RING, ("ChaosResist6", 1.0)), I(A, "Jade Amulet", ("ChaosResist6", 1.0)), I(B, BELT, ("ChaosResist5", 1.0), ("AllResistances5", 1.0))], kind="item_res")
sc("res_hybrid_soul", "Sorceress", 70, items=[I(A, "Lapis Amulet", "SoulInfluenceFireAndChaosResistance"), I(R, RING, "SoulInfluenceColdAndChaosResistance"), I(R2, RING, ("SoulInfluenceLightningAndChaosResistance", 1.0))], kind="item_res")

CAPITEMS = lambda extra=(): [
    I(R, RING, ("FireResist8", 1.0), ("ColdResist8", 1.0)), I(R2, RING, ("FireResist8", 1.0), ("ColdResist8", 1.0)),
    I(B, BELT, ("FireResist4", 0.0), ("ColdResist4", 1.0), ("LightningResist8", 1.0)), I(A, "Jade Amulet", ("AllResistances4", 1.0))] + list(extra)
sc("res_exact_cap_and_over_cap", "Warrior", 90, items=CAPITEMS(), kind="item_res")
sc("res_cap_with_max_res_shield", "Warrior", 90, items=CAPITEMS([I(SH, "Golden Shield", "MaximumFireResist3", "MaximumColdResist1")]), kind="item_maxres")
sc("max_res_shield_single", "Warrior", 90, items=[I(SH, "Golden Shield", "MaximumFireResist3", "MaximumColdResist2", "MaximumLightningResist1", "MaximumChaosResist3"), I(R, RING, ("FireResist8", 1.0), ("ColdResist8", 1.0)), I(R2, RING, "LightningResist8", "ChaosResist6")], kind="item_maxres")
sc("max_res_shield_all_ele", "Witch", 90, items=[I(SH, "Golden Shield", "MaximumElementalResistance2", "AllResistances2"), I(A, "Lapis Amulet", ("AllResistances6", 1.0)), I(R, RING, ("FireResist8", 1.0))], kind="item_maxres")
sc("max_res_shield_under_cap", "Ranger", 50, items=[I(SH, "Golden Shield", "MaximumElementalResistance1", "MaximumChaosResist2", "FireResist2")], kind="item_maxres")
sc("nodes_life", "Warrior", 1, [7793, 13311, 48343, 17386], kind="node")
sc("nodes_mana", "Sorceress", 50, [20772, 9654, 57906], kind="node")
sc("nodes_es", "Witch", 50, [44871, 62624, 18970, 13855], kind="node")
sc("nodes_armour_evasion", "Warrior", 50, [29323, 1913, 6109, 13828, 38057, 59779], kind="node")
sc("nodes_global_defences", "Mercenary", 70, [33824, 10830, 1276], kind="node")
sc("nodes_resistances", "Ranger", 50, [14960, 35404, 36540, 9663, 61722], kind="node")
sc("nodes_max_res", "Sorceress", 90, [9928, 44745, 49308, 49123], kind="node")
sc("nodes_hybrid_res_defence", "Ranger", 90, [35743, 62237, 14394, 50124], kind="node")
sc("nodes_negative_all_res", "Warrior", 50, [17058], kind="node")
sc("nodes_attributes", "Monk", 50, [20437, 34202, 8349, 19338, 16871], kind="node")
sc("mix_life_nodes_items", "Warrior", 90, [7793, 48343, 17386], [I(A, "Jade Amulet", "MaximumLifeIncrease3"), I(B, BELT, "IncreasedLife10")], kind="node_item")
sc("mix_es_nodes_items", "Witch", 90, [33824, 44871, 62624], [I(A, "Lapis Amulet", "IncreasedEnergyShieldPercent4"), I(R, RING, "IncreasedEnergyShield5"), I(B, BELT, "IncreasedLife3")], kind="node_item")
sc("mix_res_nodes_items", "Ranger", 90, [14960, 36540, 61722, 9928], [I(A, "Jade Amulet", "AllResistances4"), I(R, RING, "FireResist6", "ChaosResist3"), I(SH, "Golden Shield", "MaximumElementalResistance2")], kind="node_item")
sc("mix_negative_res_items", "Sorceress", 50, [17058], [I(A, "Lapis Amulet", "AllResistances3"), I(R, RING, "FireResist3")], kind="node_item")
sc("mix_armour_evasion_nodes_items", "Mercenary", 90, [29323, 6109, 38057, 33824], [I(A, "Jade Amulet", "IncreasedPhysicalDamageReductionRatingPercent3", "IncreasedEvasionRatingPercent3"), I(R, RING, "IncreasedEvasionRating5"), I(B, BELT, "IncreasedPhysicalDamageReductionRating5")], kind="node_item")
sc("mix_kitchen_sink", "Warrior", 90, [7793, 20772, 44871, 29323, 6109, 14960, 9663, 9928, 61722], [
    I(A, "Jade Amulet", "MaximumLifeIncrease2", "MaximumManaIncrease2", "IncreasedEnergyShieldPercent2"),
    I(R, RING, "IncreasedMana4", "FireResist5", "ChaosResist4"),
    I(R2, RING, "IncreasedEnergyShield4", "ColdResist5", "LightningResist5"),
    I(B, BELT, "IncreasedLife8", "IncreasedPhysicalDamageReductionRating4"),
    I(SH, "Golden Shield", "MaximumElementalResistance1", "MaximumChaosResist1")], kind="node_item")
sc("local_body_evasion", "Ranger", 50, items=[I("Body Armour", "Leather Vest", "LocalIncreasedEvasionRating3", "LocalIncreasedEvasionRatingPercent3")], kind="local_armour")
sc("local_body_armour_es_hybrid", "Warrior", 50, items=[I("Body Armour", "Pelt Mantle", "LocalBaseArmourAndEnergyShield3", "LocalIncreasedArmourAndEnergyShield3")], kind="local_armour")
sc("local_helmet_armour", "Warrior", 50, items=[I("Helmet", "Soldier Greathelm", "LocalIncreasedPhysicalDamageReductionRating3", "LocalIncreasedArmourAndBase3")], kind="local_armour")
sc("local_helmet_es_life", "Witch", 50, items=[I("Helmet", "Wicker Tiara", "LocalIncreasedEnergyShield3", "LocalIncreasedEnergyShieldAndLife3")], kind="local_armour")
sc("local_shield_armour_evasion", "Warrior", 50, items=[I(SH, "Pelage Targe", "LocalIncreasedArmourAndEvasionAndLife3", "LocalBaseArmourAndEvasionRating2")], kind="local_armour")
sc("local_body_es_plus_global", "Witch", 90, items=[I("Body Armour", "Hexer's Robe", "LocalIncreasedEnergyShield5", "LocalIncreasedEnergyShieldPercent5"), I(R, RING, "IncreasedEnergyShield4"), I(A, "Lapis Amulet", "IncreasedEnergyShieldPercent3")], kind="local_armour")
sc("local_body_pct_armour", "Warrior", 50, items=[I("Body Armour", "Iron Cuirass", "LocalIncreasedPhysicalDamageReductionRatingPercent3")], kind="local_armour")
sc("local_body_bare_base_only", "Warrior", 50, items=[I("Body Armour", "Iron Cuirass")], kind="local_armour")
json.dump({"scenarios": S}, open(BASE + "defence-excerpt/scenarios_def_in.json", "w"), indent=1)
print(len(S))
