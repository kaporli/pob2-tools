"""Unique and radius jewels (#380): snapshot catalog.unique_jewels/1.

Reads client files only: the distance list of every jewel socket and keystone (Data/PassiveJewelDistanceList.pjd), the node
kinds and class starts (PassiveSkills), the attribute choices (PassiveSkillVariants), the unique and unveiled jewel mods
(Mods), the radii, transformations and node grants (PassiveJewelRadii, PassiveJewelTransformations,
PassiveJewelNodeModifyingStats), what a timeless jewel turns passives into (AlternateTreeVersions, AlternatePassiveSkills,
AlternatePassiveAdditions, AlternateTreeExtraAdditionsFromJewelStats), the limits and names (UniqueJewelLimits, UniqueStashLayout, Words) and the distance
multiplier (GameConstants). Pairs with catalog.jewels/1, which holds the bases, the sockets and the jewel domain mods.
The rules that read it are in `combat.unique_jewels`. See docs/specs/jewels.md.
"""
from __future__ import annotations

import base64
import json
import re
import struct

from ..chayula.client import read_files, read_tables
from ..domain.identity import content_hash
from . import passives

SCHEMA = "catalog.unique_jewels/1"
DISTANCES = "Data/PassiveJewelDistanceList.pjd"
MODIFYING = "Data/Balance/PassiveJewelNodeModifyingStats.datc64"
FLAG = 4                       # StatSemantics FLAG as stored: never scaled
SMALL, NOTABLE = 1, 2          # Mods.RadiusJewelType: granted to the small or the notable passives in radius
_STATS = range(1, 9)
_JEWEL_STAT = re.compile(r"unique_jewel|^local_jewel_|^local_historic_abyss_jewel_")
TABLES = (
    ("Mods", ("Id", "Domain", "GenerationType", "GrantedEffectsPerLevel", "RadiusJewelType")
     + tuple(f"Stat{n}" for n in _STATS) + tuple(f"Stat{n}Value" for n in _STATS)),
    ("Stats", ("Id", "Semantic", "IsScalable")),
    ("PassiveSkills", ("Id", "PassiveSkillGraphId", "IsKeystone", "IsNotable", "IsJewelSocket", "IsAttribute", "Characters",
                       "Stats", "Stat1Value")),
    ("PassiveSkillVariants", ("Type", "Variant")), ("PassiveSkillVariantTypes", ("Id",)),
    ("PassiveJewelRadii", ("ID", "RingOuterRadius", "RingInnerRadius", "Radius")),
    ("PassiveJewelTransformations", ("Stat", "BaseStat", "TransformedStat")),
    ("PassiveJewelNodeModifyingStats", ("JwelStat", "Stat")),
    ("UniqueJewelLimits", ("JewelName", "Limit")), ("Words", ("Text",)),
    ("UniqueStashLayout", ("WordsKey", "UniqueStashTypesKey")), ("UniqueStashTypes", ("Id",)),
    ("GameConstants", ("Id", "Value", "Divisor")),
    ("SkillGemsForUniqueStat", ("Index", "SkillGems")), ("SkillGems", ("GemEffects",)),
    ("GemEffects", ("GrantedEffect",)), ("GrantedEffects", ("Id",)),
    ("AlternateTreeVersions", ("ConquerorType", "SmallAttributeReplaced", "SmallNormalPassiveReplaced",
                               "SmallAttributePassiveSkillAdditions", "SmallNormalPassiveSkillAdditions", "NotableAdditions",
                               "NotableReplacementSpawnWeight")),
    ("AlternatePassiveSkills", ("Id", "AlternateTreeVersion", "PassiveType", "Stats", "Stat1", "Stat2", "Stat3", "Stat4", "Stat5",
                                "Stat6", "SpawnWeight", "ConquerorIndex", "Random", "ConquerorVersion", "ConquerorSpawnWeight")),
    ("AlternatePassiveAdditions", ("Id", "AlternateTreeVersion", "SpawnWeight", "Stats", "Stat1", "Stat2", "Stat3", "PassiveType")),
    ("AlternateTreeExtraAdditionsFromJewelStats", ("Id", "Stat", "NodeType", "JewelType")),
)
CONQUERED_KINDS = {1: "attribute", 2: "small", 3: "notable", 4: "keystone"}  # PassiveType, set at RVA 0x22c8eb6 to 0x22c8f45
ATTRIBUTES = {"base_strength": "Str", "base_dexterity": "Dex", "base_intelligence": "Int"}


def parse_distances(data: bytes) -> dict:
    """{"sockets": {graph id: [[distance, node], ...]}, "keystones": the same}, nearest first.

    Layout: u16 socket count, u16 keystone count, u16 distance count; per centre u16 graph id, u16 first, u16 count; per
    distance f32 distance, u16 node graph id, u16 zero. The two list readers are RVA 0xad97e0 (sockets) and 0xad9830."""
    sockets, keystones, total = struct.unpack_from("<3H", data)
    if len(data) != 6 + 6 * (sockets + keystones) + 8 * total:
        raise ValueError("jewel distance list: unexpected size")
    start, out, seen = 6 + 6 * (sockets + keystones), {"sockets": {}, "keystones": {}}, 0
    for i in range(sockets + keystones):
        centre, first, count = struct.unpack_from("<3H", data, 6 + 6 * i)
        if first != seen:
            raise ValueError("jewel distance list: lists are not contiguous")
        seen += count
        rows = [struct.unpack_from("<fHH", data, start + 8 * (first + k)) for k in range(count)]
        if any(a[0] > b[0] for a, b in zip(rows, rows[1:])) or any(r[2] for r in rows):
            raise ValueError("jewel distance list: malformed list")
        out["sockets" if i < sockets else "keystones"][centre] = [[d, n] for d, n, _ in rows]
    if seen != total:
        raise ValueError("jewel distance list: lists do not cover the file")
    return out


def _enum(tools, name):
    schema = json.loads((tools / "schema.json").read_bytes())
    found = next(e for e in schema["enumerations"] if e["name"] == name)
    return {i + found["indexing"]: n for i, n in enumerate(found["enumerators"]) if n}


def _conquest(t, stats) -> dict:
    """What a timeless jewel can turn a passive into. The client reads the last two columns of
    an alternate passive as the lowest and highest jewel revision it belongs to (RVA 0x22c9620). An addition's conqueror (row byte
    0x54, RVA 0x22c9a47) has no name in the schema and is 0, any conqueror, in every row."""
    rows = {"passives": ("AlternatePassiveSkills", 6), "additions": ("AlternatePassiveAdditions", 3)}
    out = {"versions": [[v["ConquerorType"], {
        "attribute": [100 * v["SmallAttributeReplaced"], v["SmallAttributePassiveSkillAdditions"]],
        "small": [100 * v["SmallNormalPassiveReplaced"], v["SmallNormalPassiveSkillAdditions"]],
        "notable": [v["NotableReplacementSpawnWeight"], v["NotableAdditions"]], "keystone": [100, [0, 0]]}]
        for v in t["AlternateTreeVersions"]]}
    for name, (table, most) in rows.items():
        out[name] = []
        for r in t[table]:
            if not r["SpawnWeight"]:
                continue
            skill = name == "passives"
            out[name].append({
                "id": r["Id"], "version": r["AlternateTreeVersion"], "kinds": [CONQUERED_KINDS[k] for k in r["PassiveType"]],
                "stats": [[stats[s], list(r[f"Stat{n}"])] for n, s in enumerate(r["Stats"][:most], 1)],
                "conqueror": r["ConquerorIndex"] if skill else 0,
                "revisions": [r["ConquerorVersion"], r["ConquerorSpawnWeight"]] if skill else [0, 255],
                "additions": list(r["Random"]) if skill else [0, 0]})
    out["extra"] = [[stats[r["Id"]], stats[r["Stat"]], CONQUERED_KINDS[r["NodeType"]], r["JewelType"]]
                    for r in t["AlternateTreeExtraAdditionsFromJewelStats"]]
    return out


def project(raw, generation, domains) -> dict:
    """The snapshot body from `read_files` output (tables, the two binary files) and the client's enumerations."""
    t = raw["tables"]
    stats = [s["Id"] for s in t["Stats"]]
    fixed = {s["Id"] for s in t["Stats"] if s["Semantic"] == FLAG or not s["IsScalable"]}
    mods = []
    for m in t["Mods"]:
        found = [[stats[m[f"Stat{n}"]], list(m[f"Stat{n}Value"])] for n in _STATS if m[f"Stat{n}"] is not None]
        domain = domains.get(m["Domain"])
        if generation.get(m["GenerationType"]) != "UNIQUE" or m["GrantedEffectsPerLevel"]:
            continue
        # A unique jewel also carries item and unveiled domain mods. No client table links a unique item to its mods, so a
        # mod of those domains is kept when one of its stats names a jewel or it is granted to passives in radius.
        if domain not in ("ITEM", "UNVEILED") or not (any(_JEWEL_STAT.search(s) for s, _ in found)
                                                      or m["RadiusJewelType"] in (SMALL, NOTABLE)):
            continue
        mods.append({"id": m["Id"], "radius": m["RadiusJewelType"], "stats": found})
    nodes = {}
    for p in t["PassiveSkills"]:
        kind = ("socket" if p["IsJewelSocket"] else "start" if p["Characters"] else "keystone" if p["IsKeystone"]
                else "notable" if p["IsNotable"] else "attribute" if p["IsAttribute"] else "small")
        nodes[p["PassiveSkillGraphId"]] = kind
    variants = {}
    for v in t["PassiveSkillVariants"]:
        if t["PassiveSkillVariantTypes"][v["Type"]]["Id"] != "GenericAttribute":
            continue
        p = t["PassiveSkills"][v["Variant"]]
        stat = stats[p["Stats"][0]]
        if len(p["Stats"]) != 1 or stat not in ATTRIBUTES:
            raise ValueError("unexpected attribute choice " + p["Id"])
        variants[ATTRIBUTES[stat]] = [stat, p["Stat1Value"]]
    distances = parse_distances(base64.b64decode(raw["binary"][DISTANCES]))
    unknown = [n for part in distances.values() for c, rows in part.items() for n in [c] + [r[1] for r in rows] if n not in nodes]
    if unknown:
        raise ValueError(f"jewel distance list: {unknown[:3]} are not passives")
    listed = {n for part in distances.values() for rows in part.values() for _, n in rows}
    # The four flags have no name in the schema: replace the node's stats, small, notable, keystone (row bytes 32 to 35).
    data = base64.b64decode(raw["binary"][MODIFYING])
    if struct.unpack_from("<I", data)[0] != len(t["PassiveJewelNodeModifyingStats"]):
        raise ValueError("PassiveJewelNodeModifyingStats: row count")
    grants = []
    for i, g in enumerate(t["PassiveJewelNodeModifyingStats"]):
        flags = data[4 + 36 * i + 32:4 + 36 * i + 36]
        if any(f > 1 for f in flags):
            raise ValueError("PassiveJewelNodeModifyingStats: unexpected row layout")
        grants.append({"stat": stats[g["JwelStat"]], "grants": stats[g["Stat"]], "replaces": bool(flags[0]),
                       "small": bool(flags[1]), "notable": bool(flags[2]), "keystone": bool(flags[3])})
    words = [w["Text"] for w in t["Words"]]
    limits = {words[u["JewelName"]]: u["Limit"] for u in t["UniqueJewelLimits"]}
    jewel_tab = next(i for i, u in enumerate(t["UniqueStashTypes"]) if u["Id"] == "Jewel")
    names = {words[u["WordsKey"]] for u in t["UniqueStashLayout"] if u["UniqueStashTypesKey"] == jewel_tab} | set(limits)
    scale = next(c for c in t["GameConstants"] if c["Id"] == "PassiveTreeJewelDistanceMultiplier")
    # `unique_jewel_specific_skill_level_+_skill` holds an `Index` of SkillGemsForUniqueStat, not a row number: the client looks it up in the
    # table's key map (RVA 0x290d420, 0x2842fd0). The first row has Index 1.
    skills = {str(r["Index"]): sorted({t["GrantedEffects"][t["GemEffects"][e]["GrantedEffect"]]["Id"] for g in r["SkillGems"]
                      for e in t["SkillGems"][g]["GemEffects"]}) for r in t["SkillGemsForUniqueStat"]}
    return {
        "multiplier": [scale["Value"], scale["Divisor"]],
        "radii": [[r["ID"], r["RingOuterRadius"], r["RingInnerRadius"], r["Radius"]] for r in t["PassiveJewelRadii"]],
        "names": {n: limits.get(n) for n in sorted(names)},
        "mods": sorted(mods, key=lambda m: m["id"]),
        "transforms": [[stats[r["Stat"]], stats[r["BaseStat"]], stats[r["TransformedStat"]]]
                       for r in t["PassiveJewelTransformations"]],
        "grants": grants, "attributes": variants, "skills": skills, "conquest": _conquest(t, stats),
        "kinds": {str(n): nodes[n] for n in sorted(listed)},
        "distances": {k: {str(c): rows for c, rows in sorted(v.items())} for k, v in distances.items()},
        "fixed": sorted(fixed)}


def capture(install, tools):
    from ..combat.unique_jewels import STATS
    from . import client_stats
    build, versions, digest, raw = read_files(install, tools, ("bin:" + DISTANCES, "bin:" + MODIFYING), TABLES)
    body = project(raw, _enum(tools, "ModGenerationType"), _enum(tools, "ModDomains"))
    wide_build, _, _, wide = read_tables(install, tools, stats=True)
    if wide_build != build:
        raise ValueError("stat text is from another Steam build")
    data = client_stats.project(wide)
    wanted = ({s for m in body["mods"] for s, _ in m["stats"]} | {r[2] for r in body["transforms"]}
              | {g["grants"] for g in body["grants"]} | {s for s, _ in body["attributes"].values()} | set(STATS)
              | {s for k in ("passives", "additions") for r in body["conquest"][k] for s, _ in r["stats"]}
              | {r[1] for r in body["conquest"]["extra"]})
    missing = sorted(wanted - {s["Id"] for s in raw["tables"]["Stats"]})
    if missing:
        raise ValueError(f"stats the client does not have: {missing[:5]}")
    text = {s: {"row": ({k: data["stats"][s][k] for k in passives._ROW_KEYS} if s in data["stats"] else None),
                "entry": data["text"].get(s)} for s in sorted(wanted)}
    return {"schema": SCHEMA, "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                                          "files": raw["files"], "bundles": raw["bundles"]}, **body, "stat_text": text}


def claim_tables(install, tools) -> dict:
    """What the coverage claims need (`combat.unique_jewels.claims`): the transformations, the node grants, the timeless tables, and
    the conqueror of each timeless mod."""
    from ..combat.unique_jewels import CONQUERED
    _, _, _, raw = read_files(install, tools, ("bin:" + DISTANCES, "bin:" + MODIFYING), TABLES)
    body = project(raw, _enum(tools, "ModGenerationType"), _enum(tools, "ModDomains"))
    row = next(i for i, s in enumerate(raw["tables"]["Stats"]) if s["Id"] == CONQUERED)
    return {"transforms": body["transforms"], "grants": [[g["stat"], g["grants"]] for g in body["grants"]], "conquest": body["conquest"],
            "conquerors": {m["Id"]: m["Stat1Value"][0] for m in raw["tables"]["Mods"] if m["Stat1"] == row}}


class UniqueJewels:
    """A loaded snapshot: `mods` {id: mod} on top of the jewel domain mods of catalog.jewels, `derived` stat rows, and the
    tables as captured with integer graph ids."""

    def __init__(self, data, lexicon=1):
        self.source, self.names = data["sources"], data["names"]
        self.multiplier, self.radii = data["multiplier"], data["radii"]
        self.mods = {m["id"]: m for m in data["mods"]}
        self.transforms, self.grants, self.attributes = data["transforms"], data["grants"], data["attributes"]
        self.skills, self.conquest = data["skills"], data["conquest"]
        self.kinds = {int(n): k for n, k in data["kinds"].items()}
        self.sockets, self.keystones = ({int(c): rows for c, rows in data["distances"][k].items()} for k in ("sockets", "keystones"))
        self.fixed = frozenset(data["fixed"])
        self.derived = passives.derive_all(data["stat_text"], None, lexicon)


def load(snapshot, digest, lexicon=1) -> UniqueJewels:
    keys = {"schema", "sources", "multiplier", "radii", "names", "mods", "transforms", "grants", "attributes", "skills", "conquest",
            "kinds", "distances", "fixed", "stat_text"}
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or set(snapshot) != keys
            or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale unique jewels snapshot")
    return UniqueJewels(snapshot, lexicon)


def check_pairing(index: UniqueJewels, jewel_index, passive_index):
    """Refuse a snapshot of another Steam build than the jewels snapshot, or one that names nodes the passives lack."""
    if index.source["steam_build"] != jewel_index.source["steam_build"]:
        raise ValueError("stale unique jewels snapshot: another Steam build than the jewels snapshot")
    missing = sorted(n for n in index.kinds if n not in passive_index)
    if missing:
        raise ValueError(f"stale unique jewels snapshot: {missing[:3]} are not nodes of the passives snapshot")


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
