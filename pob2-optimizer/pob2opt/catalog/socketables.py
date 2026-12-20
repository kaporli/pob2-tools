"""Socketed runes and soul cores read from the client (#321). Opt-in: the gear index only applies them when a
`catalog.socketables/1` snapshot is attached (`GearIndex.socketables`); without it a listed core is not applied.

What the client holds, and where:
* the augments: `SoulCores` (base item, type, required level, limit, where it may be socketed) and `SoulCoreStats`. A row
  of `SoulCoreStats` is one (core, category) pair: the stats the core gives on the items of that category (`Stats`) and
  the Bonded stats it adds (`BondedStats`). Rune, Soul Core, Idol, Abyssal Eye and Congealed Mist are `SoulCoreTypes`.
* the categories: `SoulCoreStatCategories`, a list of item classes (`TargetItemClasses`). Three have an empty list:
  `All` ("All Equipment"), `Martial Weapon` (keyword `MartialWeapon`, "Axes, Bows, Claws, ... Traps") and `Armour`.
  A group is read off the item metadata: martial classes are those under `Metadata/Items/Weapons/AbstractWeapon` whose
  name is one the keyword `MartialWeapon` lists (fishing rods are not); caster classes are those of the `Caster Weapon`
  category; armour classes are those under `Metadata/Items/Armours/AbstractArmour` (shields and foci included); `All` is
  every class with `Sockets` metadata, a jewellery class only for a core that has `CanSocketInJewellery`. `Martial Or Caster Weapon` and
  `Martial Weapon Wand or Staff` name the martial group plus their listed classes (their Display text says so).
* sockets per base: `Sockets { socket_info = "n:min:weight ..." }` of the abstract item the base inherits from
  (`BaseItemTypes.InheritsFrom`). The largest n is the class maximum; `local_item_max_sockets_+` mods add to it.
* Bonded: the string `ItemDisplayShamanOnly` is "Bonded:"; the keyword `ShamanOnlyMods` says they are "available only
  to players who have allocated the Shaman's Wisdom of the Maji Ascendancy Notable", the notable that carries the stat
  `ascendancy_shaman_gain_additional_socketable_mods` ("Gain the Bonded modifiers on Runes and Idols"). The Bonded lines
  of a Rune or an Idol apply when that stat is on an allocated node, and not otherwise. Only a Rune or an Idol has Bonded
  stats in this client (checked at capture).
* effect: `SoulCoreTypes.EffectStat` (`local_rune_effect_+%`, `local_soul_core_effect_+%`) on a worn mod scales the
  stats of that type on that item. The client gives no rounding rule: a scaled value that is not a whole number is refused.
* limits: `SoulCores.Limit` to `SoulCoreLimits`.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files, read_tables
from ..domain.identity import content_hash
from . import passives

SCHEMA = "catalog.socketables/1"
EQUIPMENT = "Metadata/Items/Equipment"
WEAPON_ROOT = "Metadata/Items/Weapons/AbstractWeapon"
ARMOUR_ROOT = "Metadata/Items/Armours/AbstractArmour"
GATE_STAT = "ascendancy_shaman_gain_additional_socketable_mods"
MAX_SOCKETS_STAT = "local_item_max_sockets_+"  # "{0:+d} to maximum Sockets"
KEYWORD_ID = "ShamanOnlyMods"
BONDED_STRING = "ItemDisplayShamanOnly"
CASTER_CATEGORY = "Caster Weapon"
MARTIAL_KEYWORD = "MartialWeapon"
JEWELLERY = ("Amulet", "Ring", "Belt")  # the jewellery item classes (client ItemClasses ids)
BONDED_TYPES = ("Rune", "Idol")
IDOL_UNLOCK_STAT = "local_non_fox_idols_gain_additional_socketable_mods"  # on the Fox Idol row: "Other Idols socketed in this item gain the benefits of their Bonded modifiers"
HAS_SOCKETS_STAT = "local_has_X_sockets"  # "Has {0} Sockets"
EXTRA_SOCKET_STAT = "local_extra_socket"  # "Extra Socket": no Mods row carries it (searched, see the spec)
# "This item gains bonuses from Socketed Items as though it was <class>": stat -> item class (None: the client names no one class).
AS_IF = {"local_item_benefit_socketable_as_if_helmet": "Helmet", "local_item_benefit_socketable_as_if_gloves": "Gloves",
         "local_item_benefit_socketable_as_if_boots": "Boots", "local_item_benefit_socketable_as_if_body_armour": "Body Armour",
         "local_item_benefit_socketable_as_if_shield": None}
# Category id -> group, for the categories whose class list is empty or is added to a group. Checked against the client at
# capture: every category with an empty class list must be here, and a martial one must say so in its Display.
GROUPS = {"All": ("all",), "Martial Weapon": ("martial",), "Armour": ("armour",),
          "Martial Or Caster Weapon": ("martial",), "Martial Weapon Wand or Staff": ("martial",)}
TABLES = (
    ("SoulCores", ("BaseItemType", "RequiredLevel", "Limit", "Type", "IsSocketBound", "CanSocketInUniqueItems",
                   "CanSocketInJewellery", "CanSocketInCorruptedSanctified")),
    ("SoulCoreLimits", ("Id", "Limit", "Text")),
    ("SoulCoreStats", ("SoulCore", "StatCategory", "Stats", "StatsValues", "BondedStats", "BondedStatsValues")),
    ("SoulCoreStatCategories", ("Id", "TargetItemClasses", "Display")),
    ("SoulCoreTypes", ("Id", "EffectStat", "Name", "SocketedStat")),
    ("BaseItemTypes", ("Id", "ItemClass", "Name", "InheritsFrom")),
    ("ItemClasses", ("Id", "Name")),
    ("Stats", ("Id",)),
    ("PassiveSkills", ("Id", "Name", "PassiveSkillGraphId", "Stats")),
    ("KeywordPopups", ("Id", "Term", "Definition")),
    ("Mods", ("Id", "Domain", *[f"Stat{k}" for k in range(1, 7)])),
    ("ClientStrings", ("Id", "Text")),
)
_SOCKETS = re.compile(r'^\s*socket_info\s*=\s*"([^"]*)"\s*$', re.M)
_EXTENDS = re.compile(r'^\s*extends\s*"([^"]+)"\s*$', re.M)


def socket_info(text):
    """[(sockets, minimum item level, weight)] of a `socket_info` line, or None when the text has none."""
    found = _SOCKETS.findall(text or "")
    if not found:
        return None
    if len(found) != 1:
        raise ValueError("more than one socket_info")
    return [tuple(int(x) for x in part.split(":")) for part in found[0].split()]


def project(tables, files):
    """The snapshot body from the client tables and the `.it` metadata texts ({path: text or None}). Pure."""
    stats = [r["Id"] for r in tables["Stats"]]
    classes = [r["Id"] for r in tables["ItemClasses"]]

    def chain(path):
        out = []
        while path:
            out.append(path)
            text = files.get(path + ".it")
            m = _EXTENDS.search(text) if text else None
            path = m.group(1) if m else None
        return out

    by_class, bases, base_names = {}, {}, {}
    for b in tables["BaseItemTypes"]:
        links = chain(b["InheritsFrom"])
        if EQUIPMENT not in links:
            continue
        info = next((i for i in (socket_info(files.get(p + ".it")) for p in links) if i is not None), None)
        if info is None:
            continue
        cls = classes[b["ItemClass"]]
        group = "weapon" if WEAPON_ROOT in links else "armour" if ARMOUR_ROOT in links else "other"
        top = max(n for n, _, _ in info)
        prev = by_class.setdefault(cls, {"group": group, "max_sockets": top, "socket_info": [list(x) for x in info]})
        if prev["group"] != group or prev["max_sockets"] != top:
            raise ValueError(f"item class {cls}: bases disagree on group or sockets")
        bases[b["Id"]] = cls
        base_names.setdefault(b["Name"], []).append(b["Id"])
    cats = {}
    for r in tables["SoulCoreStatCategories"]:
        cats[r["Id"]] = {"classes": sorted(classes[i] for i in r["TargetItemClasses"]), "display": r["Display"],
                         "groups": list(GROUPS.get(r["Id"], ()))}
    for cid, c in cats.items():
        if not c["classes"] and not c["groups"]:
            raise ValueError(f"category {cid} has no item classes and no known group")
        if "martial" in c["groups"] and cid != "Martial Or Caster Weapon" and "Martial Weapon" not in c["display"]:
            raise ValueError(f"category {cid}: Display does not name Martial Weapon")
    caster = set(cats[CASTER_CATEGORY]["classes"])
    martial_words = {w.lower() for pair in re.findall(r"\[(\w+)\|(\w+)\]", next(
        r["Definition"] for r in tables["KeywordPopups"] if r["Id"] == MARTIAL_KEYWORD)) for w in pair}
    names = {r["Id"]: r["Name"] for r in tables["ItemClasses"]}
    for cls, v in by_class.items():
        if cls in JEWELLERY:
            v["group"] = "jewellery"
        elif cls in caster:
            v["group"] = "caster"
        elif v["group"] == "weapon" and not any(w in martial_words for w in names[cls].lower().split()):
            v["group"] = "other"
        v["name"] = names[cls]
    missing = [c for c in JEWELLERY if c not in by_class]
    if missing:
        raise ValueError(f"jewellery classes without socket data: {missing}")
    for cls in caster:
        if cls not in by_class:
            raise ValueError(f"caster class {cls} has no socket data")
    types = [r["Id"] for r in tables["SoulCoreTypes"]]
    limits = [r["Id"] for r in tables["SoulCoreLimits"]]
    cat_ids = [r["Id"] for r in tables["SoulCoreStatCategories"]]
    cores, order, core_names = {}, {}, {}
    for i, r in enumerate(tables["SoulCores"]):
        item = tables["BaseItemTypes"][r["BaseItemType"]]
        if item["Id"] in cores:
            raise ValueError(f"duplicate soul core {item['Id']}")
        order[i] = item["Id"]
        if core_names.setdefault(item["Name"], item["Id"]) != item["Id"]:
            raise ValueError(f"two soul cores are named {item['Name']}")
        cores[item["Id"]] = {
            "name": item["Name"], "type": types[r["Type"]], "level": r["RequiredLevel"],
            "limit": None if r["Limit"] is None else limits[r["Limit"]],
            "socket_bound": bool(r["IsSocketBound"]), "unique_items": bool(r["CanSocketInUniqueItems"]),
            "jewellery": bool(r["CanSocketInJewellery"]), "sanctified": bool(r["CanSocketInCorruptedSanctified"]),
            "rows": []}

    def pairs(core, ids, values, what):
        ids, values = list(ids or ()), list(values or ())
        if len(ids) != len(values):
            raise ValueError(f"{core['name']}: {what} and values differ in length")
        return [[stats[s], v] for s, v in zip(ids, values)]

    for r in tables["SoulCoreStats"]:
        core = cores[order[r["SoulCore"]]]
        row = {"category": cat_ids[r["StatCategory"]], "stats": pairs(core, r["Stats"], r["StatsValues"], "Stats"),
               "bonded": pairs(core, r["BondedStats"], r["BondedStatsValues"], "BondedStats")}
        if row["bonded"] and core["type"] not in BONDED_TYPES:
            raise ValueError(f"{core['name']}: Bonded stats on a {core['type']}")
        core["rows"].append(row)
    for needed in (MAX_SOCKETS_STAT, HAS_SOCKETS_STAT, EXTRA_SOCKET_STAT, IDOL_UNLOCK_STAT, *AS_IF):
        if needed not in stats:
            raise ValueError(f"{needed} not found in Stats")
    extra_ref = stats.index(EXTRA_SOCKET_STAT)
    extra_mods = sum(1 for m in tables["Mods"] for k in range(1, 7) if m[f"Stat{k}"] == extra_ref)
    for stat, cls in AS_IF.items():
        if cls is not None and cls not in by_class:
            raise ValueError(f"{stat}: class {cls} has no socket data")
    gate = [i for i, s in enumerate(stats) if s == GATE_STAT]
    if len(gate) != 1:
        raise ValueError(f"{GATE_STAT} not found once in Stats")
    nodes = [{"graph_id": p["PassiveSkillGraphId"], "id": p["Id"], "name": p["Name"]}
             for p in tables["PassiveSkills"] if gate[0] in (p["Stats"] or ())]
    if not nodes:
        raise ValueError(f"no passive node carries {GATE_STAT}")
    keyword = next(r for r in tables["KeywordPopups"] if r["Id"] == KEYWORD_ID)
    label = next(r["Text"] for r in tables["ClientStrings"] if r["Id"] == BONDED_STRING)
    keywords = {r["Id"]: r["Definition"].replace("\r", "") for r in tables["KeywordPopups"]}
    named = {}
    for r in tables["SoulCoreLimits"]:
        m = re.search(r"\[(\w+)\|", r["Text"])
        if m:
            named[r["Id"]] = {"keyword": m.group(1), "definition": keywords[m.group(1)]}
    return {"schema": SCHEMA, "max_sockets_stat": MAX_SOCKETS_STAT, "has_sockets_stat": HAS_SOCKETS_STAT,
            "extra_socket": {"stat": EXTRA_SOCKET_STAT, "mods_with_stat": extra_mods}, "idol_unlock_stat": IDOL_UNLOCK_STAT,
            "as_if": dict(AS_IF), "named_limits": named,
            "gate": {"stat": GATE_STAT, "nodes": sorted(nodes, key=lambda n: n["graph_id"]),
                     "keyword": keyword["Definition"].replace("\r", ""), "label": label},
            "types": {r["Id"]: {"name": r["Name"], "count_stat": stats[r["SocketedStat"]],
                                "effect_stat": None if r["EffectStat"] is None else stats[r["EffectStat"]]}
                      for r in tables["SoulCoreTypes"]},
            "limits": {r["Id"]: {"limit": r["Limit"], "text": r["Text"]} for r in tables["SoulCoreLimits"]},
            "categories": cats, "classes": dict(sorted(by_class.items())), "bases": dict(sorted(bases.items())),
            "base_names": {k: sorted(v) for k, v in sorted(base_names.items())},
            "cores": dict(sorted(cores.items()))}


def stat_ids(body):
    out = {t["effect_stat"] for t in body["types"].values() if t["effect_stat"]}
    out |= {body["max_sockets_stat"], body["has_sockets_stat"], body["extra_socket"]["stat"], body["idol_unlock_stat"], *body["as_if"]}
    for core in body["cores"].values():
        for row in core["rows"]:
            out |= {s for s, _ in row["stats"]} | {s for s, _ in row["bonded"]}
    return sorted(out)


def capture(install, tools):
    from . import client_stats
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    tables, files, bundles = raw["tables"], dict(raw["files"]), dict(raw["bundles"])
    paths = {b["InheritsFrom"] + ".it" for b in tables["BaseItemTypes"] if b["InheritsFrom"]}
    texts = {}
    while True:
        need = sorted(p for p in paths if p not in texts)
        if not need:
            break
        more = read_files(install, tools, need, ())[3]
        for p, text in more["contents"].items():
            texts[p] = text
            m = _EXTENDS.search(text or "")
            if m:
                paths.add(m.group(1) + ".it")
        files.update(more["files"])
        bundles.update(more["bundles"])
    body = project(tables, texts)
    wide = read_tables(install, tools, stats=True)[3]
    data = client_stats.project(wide)
    keys = ("Id", "IsLocal", "IsWeaponLocal", "Semantic")
    body["stat_text"] = {s: {"row": {k: data["stats"][s][k] for k in keys} if s in data["stats"] else None,
                             "entry": data["text"].get(s)} for s in stat_ids(body)}
    body["sources"] = {"steam_build": build, "tools": versions, "schema_sha256": digest, "files": files,
                       "bundles": bundles}
    return body


class Socketables:
    """A validated snapshot: the cores, the categories, the sockets per class, and `derived` (stat -> lexicon result)."""

    def __init__(self, body):
        self.body = body
        self.cores, self.categories, self.classes = body["cores"], body["categories"], body["classes"]
        self.bases, self.gate = body["bases"], body["gate"]
        self.effect = {t: v["effect_stat"] for t, v in body["types"].items() if v["effect_stat"]}
        self.max_sockets_stat, self.has_sockets_stat = body["max_sockets_stat"], body["has_sockets_stat"]
        self.idol_unlock_stat, self.as_if = body["idol_unlock_stat"], body["as_if"]
        self.consumed = {self.max_sockets_stat, self.has_sockets_stat, *self.as_if, *self.effect.values()}
        self.gate_nodes = frozenset(n["graph_id"] for n in body["gate"]["nodes"])
        self.derived = passives.derive_all(body["stat_text"])
        self.by_name = {c["name"]: k for k, c in self.cores.items()}

    def category_matches(self, category, cls):
        c, info = self.categories[category], self.classes[cls]
        if cls in c["classes"]:
            return True
        for g in c["groups"]:
            if (g == "all" or (g == "martial" and info["group"] == "weapon") or (g == "armour" and info["group"] == "armour")):
                return True
        return False

    def rows_for(self, core_id, cls):
        """The `SoulCoreStats` rows of the core whose category holds the item class `cls` (a name, or a list of names: the item's
        own class and the ones it benefits as, each row once)."""
        core = self.cores[core_id]
        found = []
        for c in ([cls] if isinstance(cls, str) else cls):
            if self.classes[c]["group"] == "jewellery" and not core["jewellery"]:
                continue
            found += [r for r in core["rows"] if self.category_matches(r["category"], c) and not any(r is x for x in found)]
        return found

    def limit_key(self, core_id):
        """(key, limit) of the core's limit, or None. A named limit is shared by every core that has it; a limit with
        no name text (`GenericLimit1`) is the core's own."""
        name = self.cores[core_id]["limit"]
        if name is None:
            return None
        lim = self.body["limits"][name]
        return (name if lim["text"] else core_id), lim["limit"]

    def max_sockets(self, base_id):
        if base_id not in self.bases:
            raise ValueError(f"{base_id} has no socket data (not an equipment base)")
        return self.classes[self.bases[base_id]]["max_sockets"]


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("cores"), dict) or not isinstance(snapshot.get("stat_text"), dict)):
        raise ValueError("invalid or stale socketables snapshot")
    return Socketables(snapshot)


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snap, sort_keys=True), encoding="utf-8")
    print(snap["sources"]["steam_build"], content_hash(snap))


if __name__ == "__main__":
    main()
