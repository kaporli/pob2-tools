"""Builds scenarios_lex_in.json and targets.json from candidates.json/classes.json (list_targets.py output).
Usage: python -I gen_lex_inputs.py <runs dir>   (writes into <runs dir>/lexicon-excerpt)"""
import json, re, sys
from collections import defaultdict
RUNS = sys.argv[1].replace("\\", "/").rstrip("/")
OUT = RUNS + "/lexicon-excerpt/"
cand = json.load(open(OUT + "candidates.json"))
cls = json.load(open(OUT + "classes.json"))
pobnodes = {n["id"]: n for n in json.load(open(RUNS + "/passive-excerpt/pob_nodes_1_0.json"))["nodes"]}
lua = open(RUNS + "/gear-excerpt/ModItem.lua", encoding="utf8").read()
MODS = {}
for m in re.finditer(r'\["(\w+)"\] = \{ type = "(\w+)", affix = "([^"]*)", ((?:"[^"]*", )+)statOrder.*?weightKey = \{([^}]*)\}', lua):
    i, ty, aff, lines, wk = m.groups()
    MODS[i] = (ty, re.findall(r'"([^"]*)"', lines), re.findall(r'"(\w+)"', wk))


def fmt(v):
    return str(int(v)) if float(v).is_integer() else ("%.2f" % v).rstrip("0").rstrip(".")


def roll_line(line, frac=0.5):
    vals = []

    def sub(m):
        a, b = float(m.group(1)), float(m.group(2))
        v = round(a + (b - a) * frac) if a.is_integer() and b.is_integer() else round(a + (b - a) * frac, 2)
        vals.append(v)
        return fmt(v)
    out = re.sub(r"\((-?[\d.]+)-(-?[\d.]+)\)", sub, line)
    if not vals:
        vals = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", line)]
    return out, vals


def mod(mid):
    ty, lines, _ = MODS[mid]
    out, allv = [], []
    for l in lines:
        t, v = roll_line(l)
        out.append(t)
        allv.append(v)
    return {"id": mid, "type": ty, "template": lines, "roll_fraction": 0.5, "lines": out, "values": allv}


SC = {}
G = "Metadata/Items/Gems/SkillGemPlayerDefault"


def S(name, cls_, level, skill, wbase, stats, gem_id=None, off="shield"):
    SC[name] = dict(name=name, cls=cls_, level=level, skill=skill, wbase=wbase, stats=list(stats), gem_id=gem_id, off=off)


S("sword_one_hand", "Mercenary", 40, "Sword Slash", "Broadsword", ["sword_damage_+%", "sword_attack_speed_+%", "one_handed_attack_speed_+%", "one_handed_melee_attack_speed_+%", "one_handed_melee_accuracy_rating_+%", "one_handed_melee_critical_strike_multiplier_+", "damage_+%_with_one_handed_melee_weapons", "damage_+%_with_one_handed_weapons"], G + "1HSword")
S("axe_two_hand", "Warrior", 60, "Guillotine", "Splitting Greataxe", ["axe_damage_+%", "axe_attack_speed_+%", "damage_+%_with_two_handed_weapons", "two_handed_melee_accuracy_rating_+%", "two_handed_melee_critical_strike_multiplier_+", "damage_+%_with_two_handed_melee_weapons"], off=None)
S("flail_melee", "Warrior", 30, "Guillotine", "Chain Flail", ["flail_damage_+%", "flail_attack_speed_+%", "melee_accuracy_rating_+%", "melee_splash", "gain_accuracy_rating_equal_to_strength"])
S("dagger_stab", "Ranger", 45, "Dagger Stab", "Glass Shank", ["dagger_damage_+%", "dagger_attack_speed_+%", "critical_strike_multiplier_with_dagger_+", "gain_accuracy_rating_equal_to_intelligence"], G + "Dagger")
S("spear_stab", "Huntress", 55, "Spear Stab", "Hunting Spear", ["spear_damage_+%", "spear_attack_speed_+%", "spear_critical_strike_multiplier_+", "spear_accuracy_rating_+%"], G + "Spear")
S("crossbow_shot", "Mercenary", 50, "Crossbow Shot", "Sturdy Crossbow", ["crossbow_damage_+%", "crossbow_attack_speed_+%", "crossbow_critical_strike_multiplier_+"], G + "Crossbow", off=None)
S("bow_shot_class", "Ranger", 50, "Bow Shot", "Shortbow", ["bow_damage_+%", "bow_attack_speed_+%", "bow_critical_strike_multiplier_+", "bow_accuracy_rating_+%", "physical_bow_damage_+%"], G + "Bow", off="quiver")
S("rain_of_arrows_misc", "Ranger", 70, "Rain of Arrows", "Crude Bow", ["attack_critical_strike_chance_+%", "base_projectile_speed_+%", "bow_attacks_have_culling_strike", "attack_area_of_effect_+%", "additional_base_critical_strike_chance"], off="quiver")
S("quarterstaff_strike", "Monk", 35, "Quarterstaff Strike", "Wrapped Quarterstaff", ["quarterstaff_attack_speed_+%", "quarterstaff_critical_strike_multiplier_+", "quarterstaff_accuracy_rating_+%"], G + "Quarterstaff", off=None)
S("spell_area_phys", "Sorceress", 50, "Fireball", "Withered Wand", ["spell_area_of_effect_+%", "spell_physical_damage_+%", "wand_mod_all_spell_damage_+%_final", "base_cooldown_speed_+%", "base_spell_cooldown_speed_+%", "skill_effect_duration_+%", "base_skill_area_of_effect_+%"])
S("spell_focus_final", "Sorceress", 60, "Spark", "Withered Wand", ["foci_mod_all_spell_damage_+%_final", "non_skill_base_elemental_damage_%_to_gain_as_fire", "non_skill_base_elemental_damage_%_to_gain_as_cold", "non_skill_base_elemental_damage_%_to_gain_as_lightning", "non_skill_base_cold_damage_%_to_gain_as_lightning", "non_skill_base_lightning_damage_%_to_gain_as_cold"], off="focus")
S("spell_staff_final", "Witch", 45, "Frostbolt", "Ashen Staff", ["staff_mod_all_spell_damage_+%_final", "non_skill_base_physical_damage_%_to_gain_as_chaos", "non_skill_base_physical_damage_%_to_gain_as_cold", "non_skill_base_physical_damage_%_to_gain_as_fire", "non_skill_base_physical_damage_%_to_gain_as_lightning"], off=None)
S("spell_mana_arcane", "Witch", 55, "Arc", "Withered Wand", ["base_should_have_arcane_surge_from_stat", "arcane_surge_mana_regen_modifier_on_you_applies_to_life_regen_instead", "mana_regeneration_rate_+%", "mana_regeneration_rate_modifiers_apply_to_rage_regeneration", "no_inherent_mana_regeneration", "no_inherent_rage_loss", "sacrificing_energy_shield_does_not_interrupt_recharge", "maximum_mana_+%", "base_maximum_mana"])
S("def_resists", "Warrior", 50, "Mace Strike", "Wooden Club", ["base_fire_damage_resistance_%", "base_cold_damage_resistance_%", "base_lightning_damage_resistance_%", "base_chaos_damage_resistance_%", "base_resist_all_elements_%"], G + "1HMace")
S("def_max_resists", "Warrior", 70, "Mace Strike", "Wooden Club", ["additional_maximum_all_elemental_resistances_%", "base_maximum_fire_damage_resistance_%", "base_maximum_cold_damage_resistance_%", "base_maximum_lightning_damage_resistance_%", "base_maximum_chaos_damage_resistance_%", "chaos_damage_resistance_is_doubled", "cold_and_chaos_damage_resistance_%", "fire_and_chaos_damage_resistance_%", "lightning_and_chaos_damage_resistance_%", "modifiers_to_maximum_fire_resistance_apply_to_maximum_cold_and_lightning_resistance"], G + "1HMace")
S("def_life_mana", "Mercenary", 80, "Crossbow Shot", "Sturdy Crossbow", ["maximum_life_+%", "base_maximum_life", "life_regeneration_rate_+%", "oracle_maximum_life_+%_final", "oracle_maximum_mana_+%_final", "titan_maximum_life_+%_final"], G + "Crossbow", off=None)
S("def_es_evasion_armour", "Witch", 65, "Firebolt", "Withered Wand", ["maximum_energy_shield_+%", "base_maximum_energy_shield", "evasion_rating_+%", "base_evasion_rating", "physical_damage_reduction_rating_+%", "base_physical_damage_reduction_rating", "evasion_and_physical_damage_reduction_rating_+%", "global_armour_evasion_energy_shield_+%", "witchhunter_armour_evasion_+%_final", "master_of_elements_evasion_rating_+%_final"])
S("def_spirit_misc", "Druid", 75, "Quarterstaff Strike", "Wrapped Quarterstaff", ["base_spirit", "spirit_+%", "base_spirit_from_equipment", "stun_threshold_+%", "stun_threshold_+", "base_movement_velocity_+%", "chance_to_avoid_death_%", "charm_charges_gained_+%", "flask_charges_gained_+%", "primalist_charm_charges_gained_+%_final"], G + "Quarterstaff", off=None)
S("def_immunities", "Warrior", 85, "Mace Strike", "Wooden Club", ["immune_to_poison", "immune_to_hinder", "immune_to_maim", "immune_to_exposure", "cannot_be_blinded", "immune_to_corrupted_blood", "base_cannot_be_electrocuted", "base_unaffected_by_bleeding", "cannot_be_poisoned", "body_armour_grants_unaffected_by_damaging_ailments", "maximum_chance_to_evade_is_50%", "maximum_physical_damage_reduction_is_50%", "slows_have_no_potency_on_you"], G + "1HMace")
KEYS = ["keystone_blood_magic", "keystone_chaos_inoculation", "keystone_mana_shield", "keystone_iron_reflexes", "keystone_glancing_blows", "keystone_vaal_pact", "keystone_eternal_youth", "keystone_giants_blood", "keystone_pain_attunement", "resolute_technique", "keystone_eldritch_battery", "keystone_avatar_of_fire", "keystone_bulwark"]
assigned = {s for v in SC.values() for s in v["stats"]}
targets_all = set(cls["nopob"]) | assigned | {k for k in KEYS if k in cand}
missing = [s for s in assigned if s not in cand]
assert not missing, missing
rest = sorted(targets_all - assigned, key=lambda s: (s.startswith("keystone") or s == "resolute_technique", s))
CLASSES = ["Warrior", "Ranger", "Sorceress", "Witch", "Monk", "Mercenary", "Huntress", "Druid"]
SKILLS = [("Mace Strike", "Wooden Club", G + "1HMace"), ("Bow Shot", "Crude Bow", G + "Bow"), ("Fireball", "Withered Wand", None), ("Frostbolt", "Withered Wand", None),
          ("Quarterstaff Strike", "Wrapped Quarterstaff", G + "Quarterstaff"), ("Crossbow Shot", "Sturdy Crossbow", G + "Crossbow"), ("Spear Stab", "Hunting Spear", G + "Spear"), ("Arc", "Withered Wand", None)]
PER = 6
chunks = [rest[i:i + PER] for i in range(0, len(rest), PER)]
for i, ch in enumerate(chunks):
    sk, wb, gid = SKILLS[i % len(SKILLS)]
    off = "quiver" if wb == "Crude Bow" else ("shield" if wb in ("Wooden Club", "Withered Wand", "Hunting Spear") else None)
    S("mixed_%02d" % (i + 1), CLASSES[i % 8], 30 + (6 * i) % 60 + 5, sk, wb, ch, gid, off=off)

BASEFOR = {"ring": ("Ring 1", "Ring"), "amulet": ("Amulet", "Amber Amulet"), "belt": ("Belt", "Rawhide Belt"), "helmet": ("Helmet", "Twig Circlet"),
           "body_armour": ("Body Armour", "Quilted Vest"), "gloves": ("Gloves", "Torn Gloves"), "boots": ("Boots", "Rawhide Boots"),
           "shield": ("Weapon 2", "Hardwood Targe"), "focus": ("Weapon 2", "Twig Focus"), "quiver": ("Weapon 2", "Broadhead Quiver")}
WEAPONKEYS = {"wand", "staff", "sceptre", "bow", "sword", "mace", "axe", "spear", "flail", "dagger", "crossbow", "quarterstaff", "talisman", "claw"}


def kind_of(mid):
    keys = MODS[mid][2]
    for k in ("ring", "amulet", "belt", "focus", "shield", "quiver", "helmet", "body_armour", "gloves", "boots"):
        if k in keys:
            return k
    for k in keys:
        if k in WEAPONKEYS:
            return "weapon"
        if k.endswith("shield"):
            return "shield"
        if k.endswith("armour"):
            return "body_armour"
    if mid.startswith("HandWraps"):
        return "gloves"
    return "ring"


def carrier(stat):
    c = cand[stat]
    nds = [(ns, n) for n, _, ns in c["nodes"] if n in pobnodes]
    if nds:
        return ("node", min(nds)[1])
    its = [(len(MODS[i][1]), i) for i, _, _ in c["items"] if i in MODS]
    return ("item", min(its)[1])


scen, targets = [], {}
for sc in SC.values():
    nodes, bykind, why_stat = [], defaultdict(list), {}
    for stat in sc["stats"]:
        kind, ref = carrier(stat)
        if kind == "node":
            nodes.append(ref)
            why_stat[stat] = ("node", ref)
        else:
            k = kind_of(ref)
            if k in ("shield", "focus", "quiver") and k != sc["off"]:
                raise SystemExit("%s: %s needs %s, scenario allows %s" % (sc["name"], stat, k, sc["off"]))
            bykind[k].append(ref)
            why_stat[stat] = ("item", ref)
    items = [("Weapon 1", sc["wbase"], bykind.pop("weapon", []))]
    for k, ids in bykind.items():
        slot, base = BASEFOR[k]
        ids = list(dict.fromkeys(ids))
        for j in range(0, len(ids), 5):
            items.append((("Ring 2" if j else slot) if k == "ring" else slot, base, ids[j:j + 5]))
    its = []
    for slot, base, ids in items:
        ms = [mod(i) for i in ids]
        text = "\n".join(["Rarity: Rare", "Parity " + base, base, "Quality: 0", "Item Level: 60", "Implicits: 0"] + [l for m in ms for l in m["lines"]])
        its.append({"slot": slot, "base": base, "quality": 0, "text": text, "mods": [{k: m[k] for k in ("id", "values", "lines", "roll_fraction", "template")} for m in ms]})
    lvl = min(sc["level"], 95)
    scen.append({"gem_id": sc["gem_id"], "name": sc["name"], "class": sc["cls"], "level": lvl, "skill": sc["skill"], "skill_level": 1,
                 "nodes": list(dict.fromkeys(nodes)), "items": its, "supports": [], "targets": sc["stats"],
                 "config": {"enemyIsBoss": "None", "enemyLevel": lvl}})
    for stat in sc["stats"]:
        targets.setdefault(stat, {"scenarios": [], "carrier": []})
        targets[stat]["scenarios"].append(sc["name"])
        targets[stat]["carrier"].append(why_stat[stat])
nopob = set(cls["nopob"])
for s, t in targets.items():
    c = cand[s]
    t["templates"] = [tp["name"] + "/" + tp["kind"] for tp in c["templates"]]
    t["class"] = "no_pob_template" if s in nopob else "pob_has_template"
    t["why"] = ("named stat the lexicon derives; PoB has no template for it on its carriers (oracle cannot see it)" if s in nopob else
                "named stat the lexicon derives, not in _STATS; PoB parses its carrier, so lexicon rows and PoB rows can be compared")
json.dump({"scenarios": scen}, open(OUT + "scenarios_lex_in.json", "w"), indent=1)
json.dump(targets, open(OUT + "targets.json", "w"), indent=1)
print(len(scen), "scenarios;", len(targets), "target stats; nopob", sum(1 for t in targets.values() if t["class"] == "no_pob_template"), "of", len(nopob))
