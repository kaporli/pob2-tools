"""Jewels in allocated passive sockets (#247).

Reads client rows only: the Jewel item class and its bases (BaseItemTypes), the mods of the jewel mod domain (Mods), the
affix limits of each rarity (Rarity) and the passive nodes flagged IsJewelSocket (PassiveSkills). A jewel is a plain
magic or rare jewel in an allocated socket. Its mods go through `catalog.gear.item_modifiers` as an item in the slot
"Jewel <node>", so the stat lexicon, the local-stat checks and the refusal lists are the gear ones.
Radius jewels, timeless jewels, unique jewels and every mod that is not a prefix or suffix are refused with a reason.
See docs/specs/jewels.md.
"""
from __future__ import annotations

import json

from ..chayula.client import read_files, read_tables
from ..domain.identity import content_hash
from . import gear, passives

SCHEMA = "catalog.jewels/1"
CLASS_ID = "Jewel"
_STAT_COUNT = 8
_RARITIES = ("Normal", "Magic", "Rare", "Unique")
_AFFIX = {"PREFIX": "prefix", "SUFFIX": "suffix"}
TABLES = (
    ("Mods", ("Id", "Level", "Domain", "GenerationType", "Families", "SpawnWeight_Tags", "SpawnWeight_Values",
              "GrantedEffectsPerLevel", "RadiusJewelType")
     + tuple(f"Stat{n}" for n in range(1, _STAT_COUNT + 1)) + tuple(f"Stat{n}Value" for n in range(1, _STAT_COUNT + 1))),
    ("BaseItemTypes", ("Id", "ItemClass", "Name", "DropLevel", "Implicit_Mods", "Tags", "ModDomain")),
    ("ItemClasses", ("Id",)),
    ("Tags", ("Id",)),
    ("Stats", ("Id",)),
    ("ModFamily", ("Id",)),
    ("Rarity", ("Id", "MinMods", "MaxMods", "MaxPrefix", "MaxSuffix")),
    ("PassiveSkills", ("Id", "PassiveSkillGraphId", "Name", "IsJewelSocket", "IsAnointmentOnly")),
    ("PassiveJewelSlots", ("Slot", "SinisterJewelSocket")),
)


def slot(node: int) -> str:
    """The item slot name of a jewel in the socket `node`."""
    return f"{gear.JEWEL_SLOT_PREFIX}{node}"


def _ref(table, i, what):
    if type(i) is not int or not 0 <= i < len(table):
        raise ValueError(f"{what}: bad row reference {i!r}")
    return table[i]


def _generation_names(tools):
    """{value: name} of the client's ModGenerationType enumeration (pinned schema, 1-based)."""
    schema = json.loads((tools / "schema.json").read_bytes())
    enum = next(e for e in schema["enumerations"] if e["name"] == "ModGenerationType")
    if enum["indexing"] != 1:
        raise ValueError("ModGenerationType: unexpected indexing")
    return {i + 1: name for i, name in enumerate(enum["enumerators"]) if name}


def project(tables: dict, generation: dict) -> dict:
    """The jewel part of a snapshot from `read_files` tables: bases, mods, rarities, sockets, the none radius value."""
    classes, tags, stats, families = (tables[n] for n in ("ItemClasses", "Tags", "Stats", "ModFamily"))
    mods = tables["Mods"]
    class_rows = [i for i, c in enumerate(classes) if c["Id"] == CLASS_ID]
    if len(class_rows) != 1:
        raise ValueError("expected exactly one Jewel item class")
    bases = []
    for i, b in enumerate(tables["BaseItemTypes"]):
        if b["ItemClass"] != class_rows[0]:
            continue
        where = f"BaseItemTypes[{i}]"
        bases.append({"id": b["Id"], "name": b["Name"], "drop_level": b["DropLevel"], "domain": b["ModDomain"],
                      "tags": sorted(_ref(tags, t, where)["Id"] for t in b["Tags"]),
                      "implicits": sorted(_ref(mods, m, where)["Id"] for m in b["Implicit_Mods"])})
    domains = {b["domain"] for b in bases}
    if len(domains) != 1:
        raise ValueError("jewel bases disagree on the mod domain")
    domain = domains.pop()
    out_mods = []
    for i, m in enumerate(mods):
        if m["Domain"] != domain:
            continue
        where = f"Mods[{i}]"
        found = []
        for n in range(1, _STAT_COUNT + 1):
            ref = m[f"Stat{n}"]
            if ref is None:
                continue
            lo, hi = m[f"Stat{n}Value"]
            if hi < lo:
                raise ValueError(f"{where}.Stat{n}Value: invalid range {lo}..{hi}")
            found.append([_ref(stats, ref, where)["Id"], [lo, hi]])
        if m["GenerationType"] not in generation:
            raise ValueError(f"{where}: unknown generation type {m['GenerationType']!r}")
        out_mods.append({"id": m["Id"], "level": m["Level"], "generation": generation[m["GenerationType"]],
                         "families": sorted(_ref(families, f, where)["Id"] for f in m["Families"]),
                         "spawn": [[_ref(tags, t, where)["Id"], w]
                                   for t, w in zip(m["SpawnWeight_Tags"], m["SpawnWeight_Values"])],
                         "radius": m["RadiusJewelType"], "granted": bool(m["GrantedEffectsPerLevel"]),
                         "stats": found})
    ids = [m["id"] for m in out_mods]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate jewel mod id")
    # The radius value of a mod that is not tied to a radius: the one every affix a plain base rolls carries.
    plain = [b for b in bases if "radius_jewel" not in " ".join(b["tags"]) and not b["implicits"]
             and "not_for_sale" not in b["tags"]]
    none = {m["radius"] for m in out_mods if m["generation"] in _AFFIX and any(_weight(m, b["tags"]) for b in plain)}
    if len(none) != 1:
        raise ValueError("plain bases roll mods with different radius values")
    rarity = {r["Id"]: {"min_mods": r["MinMods"], "max_mods": r["MaxMods"], "max_prefix": r["MaxPrefix"],
                        "max_suffix": r["MaxSuffix"]} for r in tables["Rarity"]}
    if set(rarity) != set(_RARITIES):
        raise ValueError("unexpected rarities")
    skills = tables["PassiveSkills"]
    sinister = {_ref(skills, r["Slot"], "PassiveJewelSlots")["PassiveSkillGraphId"]
                for r in tables["PassiveJewelSlots"] if r["SinisterJewelSocket"]}
    sockets = [{"graph_id": p["PassiveSkillGraphId"], "id": p["Id"], "name": p["Name"],
                "anointment_only": bool(p["IsAnointmentOnly"]),
                "sinister": p["PassiveSkillGraphId"] in sinister}
               for p in skills if p["IsJewelSocket"]]
    graph = [s["graph_id"] for s in sockets]
    if len(set(graph)) != len(graph):
        raise ValueError("duplicate socket graph id")
    return {"class": CLASS_ID, "domain": domain, "radius_none": none.pop(), "rarity": rarity,
            "bases": sorted(bases, key=lambda b: b["id"]), "mods": sorted(out_mods, key=lambda m: m["id"]),
            "sockets": sorted(sockets, key=lambda s: s["graph_id"])}


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    body = project(raw["tables"], _generation_names(tools))
    wide_build, _, _, wide = read_tables(install, tools, stats=True)
    if wide_build != build:
        raise ValueError("stat text is from another Steam build")
    from . import client_stats
    data = client_stats.project(wide)
    wanted = sorted({s for m in body["mods"] for s, _ in m["stats"]})
    stat_text = {s: {"row": ({k: data["stats"][s][k] for k in passives._ROW_KEYS} if s in data["stats"] else None),
                     "entry": data["text"].get(s)} for s in wanted}
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            **body, "stat_text": stat_text}


class JewelIndex(dict):
    """{mod id: mod} with `derived` (the stat lexicon's result per stat, as a gear_mods/2 index), `bases`, `sockets`
    ({graph id: node}), `rarity`, `radius_none` and `source` (the snapshot's sources)."""

    derived: dict
    bases: dict
    sockets: dict
    rarity: dict
    radius_none: int
    source: dict


def load(snapshot, digest, lexicon=1):
    """Validate a captured snapshot and return its JewelIndex. A changed or hand-edited snapshot is refused as stale.
    lexicon: the stat lexicon version (1 is the pinned default)."""
    keys = ("sources", "class", "domain", "radius_none", "rarity", "bases", "mods", "sockets", "stat_text")
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or any(k not in snapshot for k in keys)
            or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale jewels snapshot")
    index = JewelIndex((m["id"], m) for m in snapshot["mods"])
    if len(index) != len(snapshot["mods"]):
        raise ValueError("duplicate jewel mod id")
    index.derived = passives.derive_all(snapshot["stat_text"], None, lexicon)
    index.bases = {b["id"]: b for b in snapshot["bases"]}
    index.sockets = {s["graph_id"]: s for s in snapshot["sockets"]}
    index.rarity, index.radius_none, index.source = snapshot["rarity"], snapshot["radius_none"], snapshot["sources"]
    return index


def check_pairing(index: JewelIndex, passive_index, passive_sources=None):
    """Refuse a jewels snapshot that does not belong to the passives snapshot: another Steam build or a socket the
    passives do not list."""
    if passive_sources is not None and passive_sources.get("steam_build") != index.source["steam_build"]:
        raise ValueError("stale jewels snapshot: another Steam build than the passives snapshot")
    missing = sorted(g for g in index.sockets if g not in passive_index)
    if missing:
        raise ValueError(f"stale jewels snapshot: sockets {missing[:3]} are not passive nodes of the passives snapshot")


def _weight(mod, base_tags):
    """The spawn weight of a mod on a base: the first listed tag the base has, "default" always matches."""
    for tag, weight in mod["spawn"]:
        if tag == "default" or tag in base_tags:
            return weight
    return 0


def base_refusal(base) -> str:
    """Why a jewel base is out of scope, or "" for a plain base."""
    if any(t.endswith("radius_jewel") for t in base["tags"]) or base["implicits"]:
        return f"{base['name']}: radius jewel, out of scope"
    if "not_for_sale" in base["tags"]:
        return f"{base['name']}: not a regular drop base (timeless or unique-only jewel), out of scope"
    return ""


def mod_refusal(index: JewelIndex, base, mod) -> str:
    """Why a jewel mod cannot be on a magic or rare jewel of this base, or "" when it can."""
    if mod["radius"] != index.radius_none:
        return "radius mod, out of scope"
    if mod["granted"]:
        return "grants effects, out of scope"
    if mod["generation"] not in _AFFIX:
        return f"{mod['generation'].lower()} mod, not a prefix or suffix"
    if not _weight(mod, base["tags"]) > 0:
        return f"cannot roll on {base['name']}"
    return ""


def resolve(jewels, index: JewelIndex, passive_index, nodes) -> list:
    """The jewels as items for `gear.item_modifiers` (slot "Jewel <node>"), every problem refused with its reason.

    jewels: [{node, base_id, rarity, mods: [{mod_id, values}]}]. nodes: the allocated graph ids. A socket must be a node of
    the passives, flagged a jewel socket and neither sinister nor anointment-only, allocated, and holds one jewel. A jewel must be a magic or rare jewel of a
    plain base, with mods that roll on the base, no family twice and no more prefixes, suffixes or mods than its rarity
    allows (Rarity table)."""
    if type(jewels) is not tuple:
        raise ValueError("jewels must be a tuple")
    allocated = set(nodes)
    reasons, items, used = [], [], set()
    for n, jewel in enumerate(jewels):
        ctx = f"jewels[{n}]"
        if not isinstance(jewel, dict) or not {"node", "base_id", "rarity", "mods"} <= set(jewel):
            raise ValueError(f"{ctx}: expected {{node, base_id, rarity, mods}}")
        node = jewel["node"]
        why = []
        if type(node) is not int:
            raise ValueError(f"{ctx}: node must be an int graph id")
        if node not in passive_index:
            why.append(f"node {node} is unknown")
        elif node not in index.sockets:
            why.append(f"node {node} is not a jewel socket")
        elif index.sockets[node]["anointment_only"] or index.sockets[node]["sinister"]:
            why.append(f"socket {node} is not a tree socket (sinister or anointment-only: Voices or an anoint), out of scope")
        elif node not in allocated:
            why.append(f"socket {node} is not allocated")
        if node in used:
            why.append(f"socket {node} holds more than one jewel")
        used.add(node)
        base = index.bases.get(jewel["base_id"])
        if base is None:
            why.append(f"unknown jewel base {jewel['base_id']!r}")
        elif (r := base_refusal(base)):
            why.append(r)
        rarity = jewel["rarity"]
        if rarity not in index.rarity:
            why.append(f"unknown rarity {rarity!r}")
        elif rarity == "Unique":
            why.append("unique jewel: its stats and any radius or conversion effect are out of scope")
        mods = jewel["mods"]
        if base is not None and not why and isinstance(mods, list):
            limit = index.rarity[rarity]
            count = {"prefix": 0, "suffix": 0}
            families = set()
            for m in mods:
                entry = index.get(m.get("mod_id")) if isinstance(m, dict) else None
                if entry is None:
                    why.append(f"unknown jewel mod {m.get('mod_id') if isinstance(m, dict) else m!r}")
                    continue
                if (r := mod_refusal(index, base, entry)):
                    why.append(f"{entry['id']}: {r}")
                    continue
                count[_AFFIX[entry["generation"]]] += 1
                if families & set(entry["families"]):
                    why.append(f"{entry['id']}: family already on the jewel")
                families |= set(entry["families"])
            if len(mods) > limit["max_mods"] or count["prefix"] > limit["max_prefix"] \
                    or count["suffix"] > limit["max_suffix"]:
                why.append(f"{rarity} allows {limit['max_prefix']} prefixes, {limit['max_suffix']} suffixes and "
                           f"{limit['max_mods']} mods, got {count['prefix']}, {count['suffix']} and {len(mods)}")
        if why:
            reasons.append(f"{ctx} (node {node}): " + "; ".join(why))
            continue
        items.append({"slot": slot(node), "base_id": base["id"], "mods": mods})
    if reasons:
        raise ValueError("jewel refused: " + " | ".join(reasons))
    return items


def jewel_modifiers(jewels, index: JewelIndex, passive_index, nodes, weapons, scope="all") -> dict:
    """`gear.item_modifiers` output for the jewels (see `resolve`). A local stat on a jewel is an error there."""
    return gear.item_modifiers(resolve(jewels, index, passive_index, nodes), index, weapons, scope, jewel_slots=True)


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
