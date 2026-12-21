"""Import a character export (the account API's character JSON) into `client_score.Build` inputs (#311). Development tool.

The export carries client mod ids and stat values for every item mod, so no text is matched for those. This tool reads:

  items      worn items by slot, Weapon 1 and the off-hand (Weapon 2) included; each mod id is checked against the gear snapshot
             and its values against the stat ids the export gives. Rune and soul core lines are listed with the client table
             that holds them. Flasks and charms are listed and not scored (the scorer reads no flask or charm slot);
             `scripts/flask_import.py` reads them for the opt-in flask model.
  jewels     jewels in passive sockets, as `catalog.jewels.resolve` takes them.
  gems       each skill group: gem names go to client granted effect ids (SkillGems, GemEffects, GrantedEffects); a support is
             applied when the support catalog holds (effect id, level) and refused with its reason otherwise.
  passives   the allocated hashes are client graph ids; attribute nodes carry their choice from `skill_overrides`.

Every line or gem that is not applied is listed with its reason. Nothing is rounded to make a line fit. The export is read from a
path given on the command line; nothing of it is stored in the repository.

Usage (PYTHONPATH="pob2-optimizer;scripts"): python scripts/chayula_import.py CHARACTER.json --out-dir DIR
"""
import argparse
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "scripts")]

from pob2opt.chayula.client import read_files  # noqa: E402

INSTALL = Path("C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2")
SLOT_OF = {"Weapon": "Weapon 1", "Offhand": "Weapon 2", "Helm": "Helmet", "BodyArmour": "Body Armour", "Gloves": "Gloves",
           "Boots": "Boots", "Amulet": "Amulet", "Belt": "Belt", "Ring": "Ring 1", "Ring2": "Ring 2"}
TRIGGERS = {"trigger_engulfed_in_darkness_on_hit_with_chaos_skills": "EngulfedInDarknessFromHitWithChaosSkillsPlayer"}
MOD_GROUPS = ("implicit", "explicit", "fractured", "crafted", "desecrated", "enchant")
ATTRIBUTE = {"strength": "Str", "dexterity": "Dex", "intelligence": "Int"}
TAGS = re.compile(r"\[(?:[^\]|]*\|)?([^\]]*)\]")


def plain(text):
    """An API description with its [Tag|Label] markup reduced to the label."""
    return TAGS.sub(r"\1", text)


class Names:
    """Gem and base names to client ids, from the client tables."""

    def __init__(self, install, tools):
        _, _, _, raw = read_files(install, tools, tables=[
            ("SkillGems", ["BaseItemType", "GemEffects"]), ("GemEffects", ["Id", "GrantedEffect"]),
            ("GrantedEffects", ["Id", "IsSupport", "StatSet"]), ("BaseItemTypes", ["Id", "Name"]),
            ("PassiveJewelSlots", ["Slot"]), ("PassiveSkills", ["PassiveSkillGraphId"]), ("Stats", ["Id"]),
            ("GrantedEffectStatSets", ["Id", "ConstantStats", "ConstantStatsValues"]),
            ("Mods", ["Id", "Domain", "GenerationType", "Stat1"])])
        t = raw["tables"]
        self.bases = defaultdict(list)
        for r in t["BaseItemTypes"]:
            self.bases[r["Name"]].append(r["Id"])
        self.effects = defaultdict(list)
        for g in t["SkillGems"]:
            name = t["BaseItemTypes"][g["BaseItemType"]]["Name"]
            for e in g["GemEffects"]:
                row = t["GrantedEffects"][t["GemEffects"][e]["GrantedEffect"]]
                self.effects[name].append((row["Id"], bool(row["IsSupport"])))
        # The export's jewel "x" is the row of PassiveJewelSlots; its Slot is a PassiveSkills row, whose graph id is the socket node.
        self.jewel_node = [t["PassiveSkills"][r["Slot"]]["PassiveSkillGraphId"] for r in t["PassiveJewelSlots"]]
        stats = [r["Id"] for r in t["Stats"]]
        self.constants = {}
        for r in t["GrantedEffects"]:
            ss = t["GrantedEffectStatSets"][r["StatSet"]]
            self.constants[r["Id"]] = [(stats[a], b) for a, b in zip(ss["ConstantStats"], ss["ConstantStatsValues"])]
        self.mods = {r["Id"]: {"domain": r["Domain"], "generation": r["GenerationType"],
                               "stat": None if r["Stat1"] is None else stats[r["Stat1"]]} for r in t["Mods"]}


def gem_level(gem):
    for p in gem.get("properties", ()):
        if p["name"] == "Level":
            return int(re.match(r"\d+", p["values"][0][0])[0])
    return 1


def mod_reason(names, mod_id):
    """Why the gear snapshot lacks a mod, from its client Mods row."""
    row = names.mods.get(mod_id)
    if row is None:
        return "no client Mods row with this id"
    why = f"Mods row has domain {row['domain']}, generation type {row['generation']}, first stat {row['stat']}"
    effect = TRIGGERS.get(row["stat"])
    if effect and effect in names.constants:
        const = ", ".join(f"{s}={v}" for s, v in names.constants[effect][:3])
        why += (f"; it triggers {effect} (client constants {const}), a triggered skill the scorer has no rule for; its Darkness "
                "is the declared Engulf trigger rate of combat.darkness")
    else:
        why += "; the gear snapshot reads domain 1 mods only"
    return why


def import_items(char, scorer, names):
    """(items for the Build, listing). Each listing row: slot, name, base, mods applied, lines not applied with reasons."""
    items, listing = [], []
    index = scorer.gear
    for eq in char["equipment"]:
        inv = eq["inventoryId"]
        row = {"inventory": inv, "base": eq["baseType"], "rarity": eq.get("rarity"), "unmapped": []}
        listing.append(row)
        if inv == "Flask":
            row["reason"] = "flask or charm: the hit scorer reads no flask or charm slot, so the item is not scored here (scripts/flask_import.py reads it for combat.flasks)"
            row["lines"] = [plain(m["description"]) for k in ("implicitMods", "explicitMods") for m in eq.get(k, ())]
            continue
        slot = SLOT_OF.get(inv)
        if slot is None:
            row["reason"] = f"inventory {inv!r} is not a scored slot"
            continue
        ids = names.bases.get(eq["baseType"], [])
        if len(ids) != 1:
            row["reason"] = f"{len(ids)} client BaseItemTypes rows named {eq['baseType']!r}"
            continue
        mods = []
        for group in MOD_GROUPS:
            for m in eq.get("mods", {}).get(group, ()):
                entry = index.get(m["id"])
                if entry is None:
                    row["unmapped"].append({"mod": m["id"], "reason": mod_reason(names, m["id"])})
                    if m["id"] in names.mods:  # a client mod the gear snapshot cannot hold: its stats still reach the Darkness model
                        row.setdefault("extra_stats", []).extend(m.get("stats", {}).items())
                    continue
                stats = m.get("stats", {})
                if [s for s, _ in entry["stats"]] != list(stats) and set(s for s, _ in entry["stats"]) != set(stats):
                    row["unmapped"].append({"mod": m["id"], "reason": "the export's stat ids differ from the client mod's"})
                    continue
                mods.append({"mod_id": m["id"], "values": [stats[s] for s, _ in entry["stats"]]})
        runes = [x["typeLine"] for x in eq.get("socketedItems", ())]
        for r in eq.get("runeMods", ()):
            row["unmapped"].append({"line": plain(r if isinstance(r, str) else r["description"]),
                                    "reason": f"line of a socketed rune or soul core ({', '.join(runes) or 'unnamed'}): a SoulCoreStats "
                                              "row, not a Mods row; the gear snapshot reads Mods rows only"})
        row["slot"], row["mods"] = slot, len(mods)
        items.append({"slot": slot, "base_id": ids[0], "mods": mods, "quality": 0})
    return items, listing


def import_jewels(char, scorer, names):
    """(jewels for Build.jewels, listing). A jewel missing a key, or a mod missing a stat, is listed with its reason."""
    out, listing = [], []
    jindex = scorer.replay.jewel_index
    for j in char.get("jewels", ()):
        row = {"node": None, "base": j.get("baseType"), "rarity": j.get("rarity"), "unmapped": []}
        listing.append(row)
        missing = [k for k in ("x", "baseType", "rarity") if j.get(k) is None]
        if missing or not 0 <= j["x"] < len(names.jewel_node):
            row["unmapped"].append({"reason": f"export lacks {missing}" if missing else f"socket slot {j['x']} is not a PassiveJewelSlots row"})
            continue
        node = row["node"] = names.jewel_node[j["x"]]
        by_name = [b for b, v in jindex.bases.items() if v["name"] == j["baseType"]]
        if len(by_name) != 1:
            row["unmapped"].append({"reason": f"{len(by_name)} client jewel bases named {j['baseType']!r}"})
            continue
        mods = []
        for m in j.get("mods", {}).get("explicit", ()):
            entry = jindex.get(m.get("id"))
            stats = m.get("stats") or {}
            if entry is None:
                row["unmapped"].append({"mod": m.get("id"), "reason": "not a jewel mod of the jewels snapshot"})
            elif any(s not in stats for s, _ in entry["stats"]):
                row["unmapped"].append({"mod": m["id"], "reason": "the export lacks a stat value of the client mod"})
            else:
                mods.append({"mod_id": m["id"], "values": [stats[s] for s, _ in entry["stats"]]})
        out.append({"node": node, "base_id": by_name[0], "rarity": str(j["rarity"]).capitalize(), "mods": mods})
        row["mods"] = len(mods)
    return out, listing


def import_passives(char):
    nodes = [int(h) for h in char["passives"]["hashes"]]
    over = char["passives"].get("skill_overrides", {})
    choices = []
    for h, o in over.items():
        key = o.get("id", "")
        attr = next((v for k, v in ATTRIBUTE.items() if key.startswith("generic_attribute_" + k)), None)
        if attr is not None and int(h) in nodes:
            choices.append((int(h), attr))
    return tuple(nodes), tuple(sorted(choices))


def support_reason(names, effect_id):
    const = ", ".join(f"{s}={v}" for s, v in names.constants.get(effect_id, ())[:3]) or "no constant stats"
    return f"not in the support catalog (typed-hit/8 v4); client stats: {const}; no hit rule reads them"


def import_groups(char, scorer, names):
    """[{skill, effect_id, level, supports: [(id, level)], refused: [{gem, effect_id, reason}], gems: [...]}] per skill group."""
    catalog = {(s["effect_id"], s["level"]) for s in scorer.snapshots["damage"]["supports"]}
    catalog_ids = {e for e, _ in catalog}
    out = []
    for g in char["skills"]:
        eff = [e for e, sup in names.effects.get(g["typeLine"], ()) if not sup]
        row = {"skill": g["typeLine"], "inventory": g["inventoryId"], "effect_ids": eff, "level": gem_level(g), "supports": [],
               "refused": []}
        out.append(row)
        for s in g.get("socketedItems", ()):
            if not s.get("support"):
                row["refused"].append({"gem": s["typeLine"], "reason": "an active skill gem in the group (a meta skill's socketed skill)"})
                continue
            ids = [e for e, sup in names.effects.get(s["typeLine"], ()) if sup]
            level = gem_level(s)
            if len(ids) != 1:
                row["refused"].append({"gem": s["typeLine"], "reason": f"{len(ids)} client support effects with this name"})
            elif (ids[0], level) in catalog:
                row["supports"].append((ids[0], level))
            elif ids[0] in catalog_ids:
                row["refused"].append({"gem": s["typeLine"], "effect_id": ids[0],
                                       "reason": f"the support catalog holds {ids[0]} but not at level {level}"})
            else:
                row["refused"].append({"gem": s["typeLine"], "effect_id": ids[0], "reason": support_reason(names, ids[0])})
    return out


def hands_of(items, scorer):
    """("Weapon 1", "Weapon 2") when both slots hold weapon bases (a shield or quiver in the off-hand is armour), else ()."""
    weapons = {w[0] for w in scorer.replay._weapons}
    held = {i["slot"] for i in items if i["base_id"] in weapons}
    return ("Weapon 1", "Weapon 2") if {"Weapon 1", "Weapon 2"} <= held else ()


def import_character(char, scorer, names, *, off_hand=True, jewels=True):
    """The Build inputs of one character. off_hand and jewels False give what the earlier importer read (the "before" figure)."""
    items, item_listing = import_items(char, scorer, names)
    if not off_hand:
        items = [i for i in items if i["slot"] != "Weapon 2"]
    nodes, choices = import_passives(char)
    jw, jewel_listing = import_jewels(char, scorer, names) if jewels else ([], [])
    return {"class_name": re.sub(r"\d+$", "", char["class"]), "ascendancy": char["class"], "level": char["level"], "nodes": nodes,
            "choices": choices, "items": items, "jewels": tuple(jw), "groups": import_groups(char, scorer, names),
            "item_listing": item_listing, "jewel_listing": jewel_listing,
            "extra_stats": tuple((st, v) for r in item_listing for st, v in r.get("extra_stats", ())), "hands": hands_of(items, scorer)}
