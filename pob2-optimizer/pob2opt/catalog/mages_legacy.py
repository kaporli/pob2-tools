"""Mage's Legacies of the unique belt, read from the client.

A legacy line is a mod stat `local_unique_mages_legacy_<n>` whose value is a 1-based index into the client table
`UniqueMagesLegacy` (the description reads it with the index handler `mages_legacy_index`; mod values run 1..14 for 14 rows).
Each row lists the stats the legacy gives. A mod with `local_unique_mages_legacy_effect_+%_per_duplicate_mages_legacy` raises
every legacy's values by that percent for each duplicate (a legacy worn more than once counts once per extra copy).
`catalog.gear.item_modifiers` expands the lines when the gear index carries this snapshot (opt-in).
"""
from __future__ import annotations

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.mages_legacy/1"
HANDLER = "mages_legacy_index"
EFFECT = "local_unique_mages_legacy_effect_+%_per_duplicate_mages_legacy"
TABLES = (("Stats", ("Id",)), ("UniqueMagesLegacy", ("Name", "Stats", "StatValues")))


def capture(install, tools):
    from . import client_stats, stat_text
    snap = client_stats.capture(install, tools)
    text = client_stats.load(snap)["text"]
    index_stats = sorted(s for s, e in text.items() if e and any(HANDLER in v["handlers"] for v in e["variants"]))
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    stats = [r["Id"] for r in raw["tables"]["Stats"]]
    rows = []
    for r in raw["tables"]["UniqueMagesLegacy"]:
        if len(r["Stats"]) != len(r["StatValues"]) or not r["Stats"]:
            raise ValueError(f"UniqueMagesLegacy {r['Name']}: stat and value counts differ")
        rows.append({"name": r["Name"], "stats": [[stats[i], v] for i, v in zip(r["Stats"], r["StatValues"])]})
    if not index_stats or EFFECT not in stats or not rows:
        raise ValueError("the client has no Mage's Legacy stats")
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "index_stats": index_stats, "effect_stat": EFFECT, "legacies": rows}


def load(snapshot, digest):
    """Validate a snapshot against `digest`."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("legacies"), list) or not isinstance(snapshot.get("index_stats"), list)):
        raise ValueError("invalid or stale mages legacy snapshot")
    return snapshot


def expand(legacy, mods):
    """Stat rows of the legacy mods of one item. mods: [(stat id, value)] over the item's mods. Returns
    ({index stat id: [(stat, value)]}, [refusal reason]): the stats each legacy line gives after the duplicate effect."""
    from fractions import Fraction
    index = [(s, v) for s, v in mods if s in legacy["index_stats"]]
    for s, v in index:
        if not 1 <= v <= len(legacy["legacies"]):
            raise ValueError(f"{s} value {v} is outside 1..{len(legacy['legacies'])}")
    counts = {}
    for _, v in index:
        counts[v] = counts.get(v, 0) + 1
    duplicates = sum(c - 1 for c in counts.values())
    effect = sum(v for s, v in mods if s == legacy["effect_stat"]) * duplicates
    out, refused = {}, []
    for s, v in index:
        row = legacy["legacies"][v - 1]
        vals = []
        for stat, base in row["stats"]:
            scaled = Fraction(base) * (100 + effect) / 100
            if scaled.denominator != 1:
                refused.append(f"{row['name']}: {stat} {base} with {effect} percent more effect is not whole")
            else:
                vals.append((stat, int(scaled)))
        out.setdefault(s, []).extend(vals)
    return out, refused
