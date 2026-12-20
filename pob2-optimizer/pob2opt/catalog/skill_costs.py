"""Project granted-effect cost components from decoded DAT tables."""
from __future__ import annotations

from typing import Any, Iterable


def _int(value: Any, what: str, minimum: int) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{what}: expected integer >= {minimum}, got {value!r}")
    return value


def _rows(tables: Any, name: str) -> list:
    if not isinstance(tables, dict) or name not in tables:
        raise ValueError(f"missing table {name}")
    rows = tables[name]
    if not isinstance(rows, list):
        raise ValueError(f"{name}: expected list")
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"{name}[{i}]: expected dict")
    return rows


def _field(row: dict, key: str, where: str) -> Any:
    if key not in row:
        raise ValueError(f"{where}: missing {key}")
    return row[key]


def _int_list(value: Any, where: str, minimum: int) -> list:
    if not isinstance(value, list):
        raise ValueError(f"{where}: expected list")
    for j, item in enumerate(value):
        _int(item, f"{where}[{j}]", minimum)
    return value


def project_costs(tables: dict, links: Iterable[dict]) -> list:
    """Preserve raw units and row indices, including mixed costs and empty lists."""
    if not isinstance(links, Iterable) or isinstance(links, (str, bytes, dict)):
        raise ValueError("expected an iterable of links")
    effects = _rows(tables, "GrantedEffects")
    types = _rows(tables, "CostTypes")
    per_level = _rows(tables, "GrantedEffectsPerLevel")

    type_ids = []
    type_divisors = []
    for i, row in enumerate(types):
        tid = _field(row, "Id", f"CostTypes[{i}]")
        if not isinstance(tid, str) or not tid or tid in type_ids:
            raise ValueError(f"CostTypes[{i}].Id: expected distinct nonempty string")
        type_ids.append(tid)
        type_divisors.append(_int(_field(row, "Divisor", f"CostTypes[{i}]"),
                                  f"CostTypes[{i}].Divisor", 1))

    effect_ids = []
    effect_types = []
    seen_ids = set()
    for i, row in enumerate(effects):
        eid = _field(row, "Id", f"GrantedEffects[{i}]")
        if not isinstance(eid, str) or not eid:
            raise ValueError(f"GrantedEffects[{i}].Id: expected distinct nonempty string")
        if eid in seen_ids:
            raise ValueError(f"GrantedEffects[{i}]: duplicate Id {eid!r}")
        seen_ids.add(eid)
        ct = _int_list(_field(row, "CostTypes", f"GrantedEffects[{i}]"),
                       f"GrantedEffects[{i}].CostTypes", 0)
        for j, t in enumerate(ct):
            if t >= len(types):
                raise ValueError(f"GrantedEffects[{i}].CostTypes[{j}]: index {t} out of range")
        effect_ids.append(eid)
        effect_types.append(ct)

    primary: dict = {}  # effect_row -> effect_id
    for n, link in enumerate(links):
        if not isinstance(link, dict):
            raise ValueError(f"link {n}: expected dict")
        row = _int(_field(link, "effect_row", f"link {n}"), f"link {n}.effect_row", 0)
        eid = _field(link, "effect_id", f"link {n}")
        if row >= len(effects):
            raise ValueError(f"link {n}: effect_row {row} out of range")
        if not isinstance(eid, str) or eid != effect_ids[row]:
            raise ValueError(f"link {n}: effect_id {eid!r} does not match row {row}")
        primary[row] = eid

    by_effect: dict = {row: [] for row in primary}
    for k, lv in enumerate(per_level):
        where = f"GrantedEffectsPerLevel[{k}]"
        erow = _int(_field(lv, "GrantedEffect", where), f"{where}.GrantedEffect", 0)
        if erow >= len(effects):
            raise ValueError(f"{where}: GrantedEffect {erow} out of range")
        level = _int(_field(lv, "Level", where), f"{where}.Level", 1)
        amounts = _int_list(_field(lv, "CostAmounts", where), f"{where}.CostAmounts", 0)
        if len(amounts) != len(effect_types[erow]):
            raise ValueError(f"{where}: CostAmounts length {len(amounts)} != "
                  f"CostTypes length {len(effect_types[erow])}")
        if erow in by_effect:
            by_effect[erow].append((level, k, amounts))

    out = []
    for erow, eid in primary.items():
        entries = by_effect[erow]
        if not entries:
            raise ValueError(f"linked effect {eid!r} has no levels")
        seen_levels = set()
        for level, k, amounts in entries:
            if level in seen_levels:
                raise ValueError(f"duplicate level {level} for effect {eid!r}")
            seen_levels.add(level)
            comps = [
                {"type_row": t, "type_id": type_ids[t], "amount": a,
                 "divisor": type_divisors[t]}
                for t, a in zip(effect_types[erow], amounts)
            ]
            out.append({"effect_id": eid, "effect_row": erow, "level": level,
                        "level_row": k, "components": comps})
    out.sort(key=lambda r: (r["effect_id"], r["level"]))
    return out


def capture(install, tools):
    """Read the pinned offline projection without level or character filters."""
    from ..chayula.client import read_tables
    return cost_snapshot(*read_tables(install, tools, mechanics=True))


def capture2(install, tools):
    """catalog.skill_costs/2 (#313): `capture` with the additional effects of gems (`gem_links2`); `capture` is unchanged."""
    from ..chayula.client import read_tables
    return cost_snapshot(*read_tables(install, tools, links2=True), links2=True)


def cost_snapshot(build, versions, digest, raw, links2=False):
    """Build the cost snapshot from one validated reader result."""
    from ..chayula.p12_lineage import gem_links, gem_links2
    from ..domain.identity import content_hash

    links = gem_links2(raw["tables"]) if links2 else gem_links(raw["tables"])
    rows = project_costs(raw["tables"], links)
    if not rows:
        raise ValueError("empty primary skill catalog")
    return {
        "schema": "catalog.skill_costs/2" if links2 else "catalog.skill_costs/1", "patch_verified": False,
        "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                    "files": raw["files"], "bundles": raw["bundles"]},
        "links": links, "levels": rows, "levels_sha256": content_hash(rows),
    }


def main():
    """Print counts and digests only. Keep the decoded tables private."""
    import argparse
    import json
    from collections import Counter
    from pathlib import Path
    from ..domain.identity import content_hash

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    levels = snapshot["levels"]
    print(json.dumps({
        "build": snapshot["sources"]["steam_build"],
        "effects": len({r["effect_id"] for r in levels}), "levels": len(levels),
        "component_counts": Counter(len(r["components"]) for r in levels),
        "levels_sha256": snapshot["levels_sha256"], "snapshot_sha256": content_hash(snapshot),
        "patch_verified": snapshot["patch_verified"],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
