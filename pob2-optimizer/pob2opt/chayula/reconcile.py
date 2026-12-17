"""CH-03 comparison of observations before promotion to the CH-02 catalog.

A range is not a rolled item. A source may lack an effect translation, a
grant level or an entire family. Keep these nullable facts out of the stricter
catalog rather than fabricating the required values.
"""
from collections import defaultdict
from .catalog import SCHEMA as CATALOG_SCHEMA
from ..domain.identity import content_hash

VERSION = "chayula.client-slice/1"
FIELDS = {
    "nodes": {"name": "text", "kind": "category", "effects": "native_stat"},
    "edges": {"a": "node_id", "b": "node_id"},
    "gem_levels": {"gem": "skill_id", "level": "level", "costs": "resource_units"},
    "grants": {"source": "entity_id", "skill": "skill_id", "level": "level"},
    "support_restrictions": {"support": "skill_id", "requires": "type_ids", "excludes": "type_ids"},
    "item_rolls": {"level": "item_level", "ranges": "native_stat_interval", "lines": "text"},
    "rules": {"value": "rule_specific"},
}


def empty():
    return {family: {} for family in FIELDS}


def add(tables, family, key, locator, **fields):
    """Deduplicate identical observations. Keep conflicting duplicates diagnostic."""
    if not key or not locator or fields.keys() != FIELDS[family].keys():
        raise ValueError(f"{family}/{key}: invalid identity, locator or fields")
    row = tables[family].setdefault(key, {"values": fields, "sources": []})
    if content_hash(row["values"]) != content_hash(fields):
        row["ambiguous"] = True
    row["sources"].append(locator)


def snapshot(tables, *, source_hash, patch, kind):
    if tables.keys() != FIELDS.keys():
        raise ValueError("required table mismatch")
    for family, rows in tables.items():
        for key, row in rows.items():
            if row["values"].keys() != FIELDS[family].keys() or not row["sources"]:
                raise ValueError(f"{family}/{key}: schema drift")
    return {"schema": VERSION, "target": CATALOG_SCHEMA, "kind": kind, "patch": patch,
            "source_hash": source_hash, "data_hash": content_hash(tables), "tables": tables,
            "identity": content_hash([VERSION, source_hash, patch, kind, content_hash(tables)])}


def reconcile(client, pob):
    """Exhaustive outer join. No conflict resolution by preference or display name."""
    for side in (client, pob):
        rebuilt = snapshot(side["tables"], source_hash=side["source_hash"],
                           patch=side["patch"], kind=side["kind"])
        if rebuilt != side:
            raise ValueError("stale snapshot or schema drift")
    matched = bool(client["patch"] and client["patch"] == pob["patch"])
    trusted = matched and (client["kind"], pob["kind"]) == ("captured_rows", "pob_engine")
    quarantine, supported, families, fields, renamed = {}, empty(), {}, [], []
    for family, spec in FIELDS.items():
        left, right = client["tables"][family], pob["tables"][family]
        counts = dict(client=len(left), pob=len(right), equal=0, conflict=0, gap=0)
        families[family] = counts
        signatures = defaultdict(lambda: [[], []])
        ids = sorted(left.keys() | right.keys())
        for key in ids or [None]:
            a, b = left.get(key), right.get(key)
            ref = f"{family}/{key}" if key else family
            reasons = set()
            if not trusted:
                reasons.add("patch_or_provenance_unverified")
            if any(row and row.get("ambiguous") for row in (a, b)):
                reasons.add("ambiguous_identity")
            if key and (not a or not b):
                signatures[content_hash((a or b)["values"])][int(not a)].append(key)
            for name, unit in spec.items():
                x, y = [row["values"][name] if row else None for row in (a, b)]
                if x is None or y is None:
                    status = "gap"
                elif content_hash(x) != content_hash(y):
                    status = "conflict"
                else:
                    status = "equal"
                counts[status] += 1
                if status != "equal":
                    reasons.add(status)
                fields.append({"path": f"{ref}.{name}", "unit": unit, "status": status,
                               "client": x, "pob": y,
                               "sources": [r["sources"] if r else None for r in (a, b)]})
            if reasons:
                quarantine[ref] = sorted(reasons)
            else:
                supported[family][key] = a["values"]
        for before, after in signatures.values():
            if len(before) == len(after) == 1:
                renamed.append([family, before[0], after[0]])
        counts["required"] = max(len(ids), 1) * len(spec)
        if sum(counts[k] for k in ("equal", "conflict", "gap")) != counts["required"]:
            raise AssertionError("incomplete field accounting")

    for key, edge in list(supported["edges"].items()):
        if any(edge[k] not in supported["nodes"] for k in ("a", "b")):
            quarantine[f"edges/{key}"] = ["unverified_endpoint"]
            del supported["edges"][key]
    return {"schema": "chayula.reconcile/1", "families": families, "fields": fields,
            "patch_verified": matched, "quarantine": quarantine, "renamed": renamed,
            "supported": supported, "accounted": len(fields)}
