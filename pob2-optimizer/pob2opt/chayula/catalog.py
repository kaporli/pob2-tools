"""Versioned normalized catalog for Chayula runs (#148).

A catalog is plain JSON. ``normalize`` validates it, sorts every unordered
collection and returns the canonical dict. Four hashes come out of it:

* ``data``: the table rows only.
* ``compat``: client build, game patch, PoB tree, worker revision and the
  compatibility verdict. Never mixed into provenance.
* ``provenance``: input kinds and hashes plus one source pin per row.
* ``catalog``: schema, ``data`` and ``compat``. Provenance is excluded, so a
  re-pinned source does not invalidate results.

``dependency_hash`` covers only the rows a result declares, so one changed
value, edge or rule invalidates the results that read it.
"""

from __future__ import annotations

import math
import re
from typing import Any, Callable

from ..catalog.entities import catalog_hash, entity_id
from ..domain.identity import canonical_text, content_hash

SCHEMA = "chayula.catalog.normalized/1"
VERSIONS = ("client_build", "game_patch", "pob_tree", "worker_revision")
KINDS = ("pob_engine", "captured_rows", "synthetic", "official_notes")
COMPATIBILITY = ("verified", "partial", "unknown", "stale")
UNITS = ("flat", "pct", "count", "ms")
#: Tables the adapter fills from an existing export. The rest stay empty.
ADAPTED = ("nodes", "edges", "gem_levels")

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,159}")
_SHA = re.compile(r"[0-9a-f]{64}")

_UNIT = "enum:" + "|".join(UNITS)
_EFFECTS = {"effects": "list:effect", "unknown_effects": "list:str"}
EFFECT = {"stat": "str", "value": "num", "unit": _UNIT}
TOP = ("schema", "versions", "compatibility", "inputs", "tables", "provenance")
INPUT = {"id": "id", "kind": "enum:" + "|".join(KINDS), "sha256": "sha",
         "game_patch": "str"}
PROVENANCE = {"row": "str", "input": "id", "locator": "str", "sha256": "sha"}
#: Required tables and the exact fields of their rows.
TABLES = {
    "nodes": {"id": "id", "kind": "enum:small|notable|keystone|other",
              "name": "text", **_EFFECTS},
    "edges": {"id": "id", "a": "id", "b": "id"},
    "gem_levels": {"id": "id", "gem": "str", "level": "int", **_EFFECTS},
    "support_restrictions": {"id": "id", "support": "str",
                             "requires": "list:str", "excludes": "list:str"},
    "grants": {"id": "id", "source": "str", "skill": "str", "level": "int"},
    "item_rolls": {"id": "id", "base": "str", "mod": "str", "value": "num",
                   "min": "num", "max": "num", "unit": _UNIT},
    "rules": {"id": "id", "name": "str", "value": "num", "unit": _UNIT},
}


class CatalogError(ValueError):
    """Every problem found, each as ``field.path: message``."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


class _Bad(Exception):
    def __init__(self, path: str, message: str) -> None:
        self.path, self.message = path, message


def _value(tag: str, v: Any, path: str) -> Any:
    kind, _, arg = tag.partition(":")
    if kind in ("id", "sha", "str", "text"):
        if not isinstance(v, str):
            raise _Bad(path, "must be a string")
        if kind == "id" and not _ID.fullmatch(v):
            raise _Bad(path, "invalid identifier")
        if kind == "sha" and not _SHA.fullmatch(v):
            raise _Bad(path, "must be 64 lowercase hex digits")
        if kind == "str" and not v.strip():
            raise _Bad(path, "must not be blank")
        return v
    if kind == "int":
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise _Bad(path, "must be a non-negative integer")
        return v
    if kind == "num":
        if (not isinstance(v, (int, float)) or isinstance(v, bool)
                or not math.isfinite(v)):
            raise _Bad(path, "must be a finite number")
        return int(v) if isinstance(v, float) and v.is_integer() else v
    if kind == "enum":
        if v not in arg.split("|"):
            raise _Bad(path, "must be one of %s" % ", ".join(arg.split("|")))
        return v
    if kind == "effect":
        return _shape(EFFECT, v, path)
    if kind == "list":
        if not isinstance(v, list):
            raise _Bad(path, "must be a list")
        items = [_value(arg, x, "%s[%d]" % (path, i)) for i, x in enumerate(v)]
        return sorted(items, key=canonical_text)
    raise AssertionError(tag)  # pragma: no cover - table typo


def _shape(spec: dict[str, str], data: Any, path: str) -> dict:
    if not isinstance(data, dict):
        raise _Bad(path, "must be an object")
    for key in sorted(set(data) - set(spec)):
        raise _Bad("%s.%s" % (path, key), "unexpected field")
    for key in spec:
        if key not in data:
            raise _Bad("%s.%s" % (path, key), "missing")
    return {k: _value(t, data[k], "%s.%s" % (path, k)) for k, t in spec.items()}


def _list(raw: Any, path: str, errors: list[str]) -> list:
    if isinstance(raw, list):
        return raw
    errors.append("%s: must be a list" % path)
    return []


def _each(spec, raw, path, errors, key="id"):
    """Valid rows with their input index. Duplicate keys are rejected."""
    seen: dict[str, int] = {}
    for i, item in enumerate(_list(raw, path, errors)):
        where = "%s[%d]" % (path, i)
        try:
            row = _shape(spec, item, where)
        except _Bad as bad:
            errors.append("%s: %s" % (bad.path, bad.message))
            continue
        if row[key] in seen:
            errors.append("%s.%s: duplicate of [%d]" % (where, key, seen[row[key]]))
            continue
        seen[row[key]] = i
        yield i, where, row


def _tables(raw: Any, errors: list[str]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    if not isinstance(raw, dict):
        errors.append("tables: must be an object")
        return out
    for name in sorted(set(raw) - set(TABLES)):
        errors.append("tables.%s: unexpected table" % name)
    for name, spec in TABLES.items():
        if name not in raw:
            errors.append("tables.%s: missing required table" % name)
            continue
        rows, pairs = [], {}
        nodes = {r["id"] for r in out.get("nodes", ())}
        for i, where, row in _each(spec, raw[name], "tables." + name, errors):
            problems = []
            if name == "edges":
                a, b = row["a"], row["b"] = sorted((row["a"], row["b"]))
                problems = ["%s.%s: unknown node %r" % (where, k, row[k])
                            for k in "ab" if "nodes" in out and row[k] not in nodes]
                if a == b:
                    problems.append("%s: edge endpoints must differ" % where)
                elif (a, b) in pairs:
                    problems.append("%s: duplicate of [%d]" % (where, pairs[a, b]))
                else:
                    pairs[a, b] = i
            if name == "item_rolls" and not row["min"] <= row["value"] <= row["max"]:
                problems.append("%s.value: outside min..max" % where)
            errors += problems
            if not problems:
                rows.append(row)
        out[name] = sorted(rows, key=lambda r: r["id"])
    return out


def normalize(data: Any) -> dict:
    """The canonical catalog, or ``CatalogError`` listing every problem."""
    if not isinstance(data, dict):
        raise CatalogError(["catalog: must be an object"])
    errors = ["%s: unexpected field" % k for k in sorted(set(data) - set(TOP))]
    errors += ["%s: missing" % k for k in TOP if k not in data]
    if errors:
        raise CatalogError(errors)
    if data["schema"] != SCHEMA:
        raise CatalogError(["schema: expected %r" % SCHEMA])

    versions = compat = None
    try:
        versions = _shape({k: "str" for k in VERSIONS}, data["versions"], "versions")
        compat = _value("enum:" + "|".join(COMPATIBILITY),
                        data["compatibility"], "compatibility")
    except _Bad as bad:
        errors.append("%s: %s" % (bad.path, bad.message))
    for key in VERSIONS:
        if versions and versions[key].strip().lower() == "unknown":
            errors.append("versions.%s: unresolved (unknown)" % key)

    inputs = []
    for i, where, row in _each(INPUT, data["inputs"], "inputs", errors):
        if versions and row["game_patch"] != versions["game_patch"]:
            errors.append("%s.game_patch: %r differs from versions.game_patch %r"
                          % (where, row["game_patch"], versions["game_patch"]))
        inputs.append(row)

    tables = _tables(data["tables"], errors)
    refs = {"%s/%s" % (t, r["id"]) for t, rows in tables.items() for r in rows}
    input_ids = {i["id"] for i in inputs}
    pins = []
    for i, where, pin in _each(PROVENANCE, data["provenance"], "provenance",
                               errors, key="row"):
        if pin["row"] not in refs:
            errors.append("%s.row: unknown row %r" % (where, pin["row"]))
        elif pin["input"] not in input_ids:
            errors.append("%s.input: unknown input %r" % (where, pin["input"]))
        else:
            pins.append(pin)
    covered = {p["row"] for p in pins}
    errors += ["provenance: no entry for %s" % r for r in sorted(refs - covered)]
    if errors:
        raise CatalogError(errors)
    return {"schema": SCHEMA, "versions": versions, "compatibility": compat,
            "inputs": sorted(inputs, key=lambda x: x["id"]), "tables": tables,
            "provenance": sorted(pins, key=lambda x: x["row"])}


# -- identity -----------------------------------------------------------------

def _compat(cat: dict) -> str:
    return content_hash({"versions": cat["versions"],
                         "compatibility": cat["compatibility"]})


def hashes(cat: dict) -> dict[str, str]:
    """Hashes of a normalized catalog. ``catalog`` is the cache identity."""
    compat = _compat(cat)
    data = content_hash(cat["tables"])
    inputs = [{k: i[k] for k in ("id", "kind", "sha256")} for i in cat["inputs"]]
    return {"compat": compat, "data": data,
            "provenance": content_hash({"inputs": inputs, "rows": cat["provenance"]}),
            "catalog": content_hash({"schema": SCHEMA, "compat": compat,
                                     "data": data})}


def _index(cat: dict) -> dict[str, dict]:
    return {"%s/%s" % (t, r["id"]): r for t, rows in cat["tables"].items()
            for r in rows}


def row(cat: dict, ref: str) -> dict:
    """One row by ``table/id``. Raises ``KeyError`` when absent."""
    return _index(cat)[ref]


def dependency_hash(cat: dict, refs: list[str]) -> str:
    """Identity of the rows a result reads, under the same compat hash."""
    index = _index(cat)
    unknown = ["refs[%d]: unknown row %r" % (i, r)
               for i, r in enumerate(refs) if r not in index]
    if unknown:
        raise CatalogError(unknown)
    return content_hash({"compat": _compat(cat),
                         "rows": {r: index[r] for r in sorted(set(refs))}})


# -- queries ------------------------------------------------------------------

def provenance(cat: dict, ref: str) -> dict[str, str]:
    """Where a row came from: kind, input, locator and both source hashes."""
    pin = next(p for p in cat["provenance"] if p["row"] == ref)
    source = next(i for i in cat["inputs"] if i["id"] == pin["input"])
    return {"kind": source["kind"], "input": source["id"],
            "locator": pin["locator"], "sha256": pin["sha256"],
            "input_sha256": source["sha256"], "game_patch": source["game_patch"]}


def unknown_effects(cat: dict) -> list[tuple[str, str]]:
    """Effect text the catalog could not model, as ``(ref, text)``."""
    return sorted((ref, text) for ref, r in _index(cat).items()
                  for text in r.get("unknown_effects", ()))


# -- adapter ------------------------------------------------------------------

def from_export(export: Any, *, client_build: str, pob_tree: str,
                worker_revision: str,
                parse_effect: Callable[[str], dict | None] | None = None) -> dict:
    """Normalize a ``CatalogExport``. Fills ``ADAPTED`` tables only.

    Client build, PoB tree and worker revision are not in an export, so the
    caller states them. Node text is kept as unknown effects unless
    ``parse_effect`` returns ``{stat, value, unit}`` for the line. Row shapes
    follow ``catalog/entities.py``; they are not checked against a live export.
    """
    profile, entities = export.profile, export.catalog.entities
    if export.catalog.patch_profile_id != profile.record_id:
        raise CatalogError(["catalog.patch_profile_id: incompatible profile"])
    if (profile.catalog_hash != export.catalog.catalog_hash
            or catalog_hash(entities) != export.catalog.catalog_hash):
        raise CatalogError(["catalog.catalog_hash: stale or mismatched content"])
    for table in ("passive_nodes", "passive_edges", "granted_skills"):
        if table not in entities:
            raise CatalogError([f"catalog.entities.{table}: missing required table"])
    reader = export.reader.get("kind")
    if reader not in ("pob_engine", "captured_rows"):
        raise CatalogError(["reader.kind: unsupported %r" % (reader,)])
    tables: dict[str, list] = {name: [] for name in TABLES}
    pins: list[dict] = []

    def add(table: str, entity: Any, new: dict) -> None:
        tables[table].append(new)
        pins.append({"row": "%s/%s" % (table, new["id"]), "input": "in.export",
                     "locator": entity.entity_id,
                     "sha256": content_hash(entity.raw_reference)})

    def split(lines: Any) -> tuple[list, list]:
        known, unknown = [], []
        for line in lines or ():
            effect = parse_effect(line) if parse_effect else None
            if effect:
                known.append(effect)
            else:
                unknown.append(line)
        return known, unknown

    for e in entities.get("passive_nodes", ()):
        raw = e.raw_reference
        known, unknown = split(raw.get("sd"))
        special = (raw.get("type") in {"ClassStart", "AscendClassStart", "Mastery", "Socket"}
                   or any(raw.get(k) for k in ("isAscendancyStart", "isMastery", "isJewelSocket")))
        add("nodes", e, {
            "id": e.entity_id, "name": (e.display_names or [""])[0],
            "kind": ("other" if special else "keystone" if raw.get("isKeystone")
                     else "notable" if raw.get("isNotable") else "small"),
            "effects": known, "unknown_effects": unknown})
    for e in entities.get("passive_edges", ()):
        raw = e.raw_reference
        add("edges", e, {"id": e.entity_id,
                         "a": entity_id("passive_nodes", raw["from"]),
                         "b": entity_id("passive_nodes", raw["to"])})
    for e in entities.get("granted_skills", ()):
        costs = e.raw_reference.get("costs") or ()
        by_level: dict[int, list] = {}
        for cost in (costs.values() if isinstance(costs, dict) else costs):
            by_level.setdefault(cost["level"], []).append({
                "stat": "cost.%s" % str(cost["resource"]).lower(),
                "value": cost["amount"], "unit": "flat"})
        for level, effects in by_level.items():
            add("gem_levels", e, {"id": "%s/level/%s" % (e.entity_id, level),
                                  "gem": e.entity_id, "level": level,
                                  "effects": effects, "unknown_effects": []})
    patch = profile.patch_id
    return normalize({
        "schema": SCHEMA,
        "versions": {"client_build": client_build, "game_patch": patch,
                     "pob_tree": pob_tree, "worker_revision": worker_revision},
        "compatibility": getattr(profile.compatibility, "value",
                                 profile.compatibility),
        "inputs": [{"id": "in.export", "kind": reader, "game_patch": patch,
                    "sha256": export.catalog.catalog_hash}],
        "tables": tables, "provenance": pins})
