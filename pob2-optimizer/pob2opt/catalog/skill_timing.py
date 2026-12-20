"""Extract base timing fields for primary gem levels from the offline client."""
from collections.abc import Mapping, Sequence


def _int(v, name, lo=None):
    if type(v) is not int:
        raise ValueError(f"{name} must be an integer")
    if lo is not None and v < lo:
        raise ValueError(f"{name} must be >= {lo}")
    return v


def _get(row, field, where):
    if not isinstance(row, Mapping):
        raise ValueError(f"{where} row must be a mapping")
    if field not in row:
        raise ValueError(f"{where} row missing field {field}")
    return row[field]


def _table(tables, name):
    if not isinstance(tables, Mapping) or name not in tables:
        raise ValueError(f"missing table {name}")
    t = tables[name]
    if isinstance(t, (str, bytes)) or not isinstance(t, Sequence):
        raise ValueError(f"table {name} must be a sequence of rows")
    return t


def _row(table, index, name):
    _int(index, f"{name} index", 0)
    if index >= len(table):
        raise ValueError(f"{name} index {index} out of range")
    return table[index]


def project_timing(tables, cost_rows):
    effects = _table(tables, "GrantedEffects")
    levels = _table(tables, "GrantedEffectsPerLevel")
    if isinstance(cost_rows, (Mapping, str, bytes)):
        raise ValueError("expected cost rows")
    try:
        rows = iter(cost_rows)
    except TypeError:
        raise ValueError("cost_rows must be iterable") from None
    out = []
    keys = set()
    sources = set()
    for cost in rows:
        effect_id = _get(cost, "effect_id", "cost")
        if type(effect_id) is not str or not effect_id:
            raise ValueError("effect_id must be a nonempty string")
        level = _int(_get(cost, "level", "cost"), "level")
        if level < 1:
            raise ValueError("level must be positive")
        level_row = _int(_get(cost, "level_row", "cost"), "level_row", 0)
        effect_row = _int(_get(cost, "effect_row", "cost"), "effect_row", 0)
        key = (effect_id, level)
        if key in keys:
            raise ValueError(f"duplicate key {key}")
        if level_row in sources:
            raise ValueError(f"duplicate source row {level_row}")
        keys.add(key)
        sources.add(level_row)

        effect = _row(effects, effect_row, "GrantedEffects")
        lvl = _row(levels, level_row, "GrantedEffectsPerLevel")
        if _get(effect, "Id", "GrantedEffects") != effect_id:
            raise ValueError(f"GrantedEffects[{effect_row}].Id mismatch")
        if _int(_get(lvl, "GrantedEffect", "GrantedEffectsPerLevel"), "GrantedEffect") != effect_row:
            raise ValueError(f"GrantedEffectsPerLevel[{level_row}].GrantedEffect mismatch")
        if _int(_get(lvl, "Level", "GrantedEffectsPerLevel"), "Level") != level:
            raise ValueError(f"GrantedEffectsPerLevel[{level_row}].Level mismatch")

        paused = _get(effect, "CooldownNotRecoverDuringActive", "GrantedEffects")
        if type(paused) is not bool:
            raise ValueError("CooldownNotRecoverDuringActive must be a bool")
        table = "GrantedEffectsPerLevel"
        out.append({
            "effect_id": effect_id,
            "level": level,
            "level_row": level_row,
            "effect_row": effect_row,
            "cast_us": _int(_get(effect, "CastTime", "GrantedEffects"), "CastTime", 0) * 1000,
            "cooldown_us": _int(_get(lvl, "Cooldown", table), "Cooldown", 0) * 1000,
            "cooldown_paused_while_active": paused,
            "attack_time_raw": _int(_get(lvl, "AttackTime", table), "AttackTime", 0),
            "attack_speed_multiplier_raw": _int(_get(lvl, "AttackSpeedMultiplier", table), "AttackSpeedMultiplier"),
            "cooldown_group_raw": _int(_get(lvl, "CooldownGroup", table), "CooldownGroup"),
            "cooldown_bypass_raw": _int(_get(lvl, "CooldownBypassType", table), "CooldownBypassType"),
            "stored_uses": _int(_get(lvl, "StoredUses", table), "StoredUses", 0),
        })
    out.sort(key=lambda r: (r["effect_id"], r["level"]))
    return out


def capture(install, tools):
    """Bind the timing projection to the exact cost snapshot from one read."""
    from ..chayula.client import read_tables
    from ..domain.identity import content_hash
    from .skill_costs import cost_snapshot

    build, versions, digest, raw = read_tables(install, tools, timing=True)
    costs = cost_snapshot(build, versions, digest, raw)
    levels = project_timing(raw["tables"], costs["levels"])
    return {
        "schema": "catalog.skill_timing/1", "patch_verified": False,
        "sources": costs["sources"], "cost_snapshot_sha256": content_hash(costs),
        "levels": levels, "levels_sha256": content_hash(levels),
    }


def capture2(install, tools):
    """catalog.skill_timing/2 (#313): timing of every level of the cost snapshot /2 (additional effects included), bound to it."""
    from ..chayula.client import read_tables
    from ..domain.identity import content_hash
    from .skill_costs import cost_snapshot

    build, versions, digest, raw = read_tables(install, tools, links2=True)
    costs = cost_snapshot(build, versions, digest, raw, links2=True)
    levels = project_timing(raw["tables"], costs["levels"])
    return {
        "schema": "catalog.skill_timing/2", "patch_verified": False,
        "sources": costs["sources"], "cost_snapshot_sha256": content_hash(costs),
        "levels": levels, "levels_sha256": content_hash(levels),
    }


def main():
    import argparse
    import json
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
        "positive_rows": {k: sum(row[k] > 0 for row in levels)
                          for k in ("cast_us", "cooldown_us", "attack_time_raw")},
        "snapshot_sha256": content_hash(snapshot),
        "cost_snapshot_sha256": snapshot["cost_snapshot_sha256"],
        "levels_sha256": snapshot["levels_sha256"], "patch_verified": False,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
