from __future__ import annotations

from typing import Any

from .weapons import _field, _idx, _int, _row, _str, _table

__all__ = ["project_implicits", "weapon_ranges"]

_STAT_COUNT = 8
_PREFIX = "local_weapon_implicit_hidden_%_base_damage_is_"
_ELEMENTS = ("fire", "cold", "lightning", "chaos")
_CONVERSIONS = {f"{_PREFIX}{e}": e for e in _ELEMENTS}


def _sint(v: Any, ctx: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{ctx}: expected integer, got {v!r}")
    return v


def _list(v: Any, ctx: str) -> list:
    if not isinstance(v, (list, tuple)):
        raise ValueError(f"{ctx}: must be a list")
    return list(v)


def _project_mod(mods: list, stats: list, row: int) -> dict:
    ctx = f"Mods[{row}]"
    mod = _row(mods, row, "Mods")
    mod_id = _str(_field(mod, "Id", ctx), ctx + ".Id")
    granted = _list(_field(mod, "GrantedEffectsPerLevel", ctx), ctx + ".GrantedEffectsPerLevel")
    for g in granted:
        _int(g, ctx + ".GrantedEffectsPerLevel")
    out = []
    for n in range(1, _STAT_COUNT + 1):
        ref = _field(mod, f"Stat{n}", ctx)
        if ref is None:
            continue
        sctx = f"{ctx}.Stat{n}"
        srow = _idx(ref, len(stats), sctx)
        stat_id = _str(_field(_row(stats, srow, "Stats"), "Id", f"Stats[{srow}]"), f"Stats[{srow}].Id")
        rng = _list(_field(mod, f"Stat{n}Value", ctx), sctx + "Value")
        if len(rng) != 2:
            raise ValueError(f"{sctx}Value: expected [min, max]")
        lo, hi = _sint(rng[0], sctx + "Value"), _sint(rng[1], sctx + "Value")
        if hi < lo:
            raise ValueError(f"{sctx}Value: invalid range {lo}..{hi}")
        out.append({"stat_id": stat_id, "min": lo, "max": hi})
    return {"mod_row": row, "mod_id": mod_id, "granted": bool(granted), "stats": out}


def project_implicits(tables: dict, weapons: list) -> list:
    mods = _table(tables, "Mods")
    stats = _table(tables, "Stats")
    if not isinstance(weapons, (list, tuple)):
        raise ValueError("weapons must be a list")
    rows: set = set()
    for i, w in enumerate(weapons):
        ctx = f"weapons[{i}]"
        for r in _list(_field(w, "implicit_rows", ctx), ctx + ".implicit_rows"):
            rows.add(_idx(r, len(mods), ctx + ".implicit_rows"))
    return [_project_mod(mods, stats, r) for r in sorted(rows)]


def weapon_ranges(weapon: dict, mods: dict) -> dict:
    ctx = "weapon"
    dmin = _int(_field(weapon, "damage_min", ctx), ctx + ".damage_min")
    dmax = _int(_field(weapon, "damage_max", ctx), ctx + ".damage_max")
    if dmax < dmin:
        raise ValueError(f"{ctx}: invalid damage range {dmin}..{dmax}")
    rows = _list(_field(weapon, "implicit_rows", ctx), ctx + ".implicit_rows")
    if not rows:
        return {"physical": (dmin, dmax)}
    if len(rows) > 1:
        raise ValueError(f"{ctx}: multiple implicit mods unsupported")
    row = _int(rows[0], ctx + ".implicit_rows")
    if not isinstance(mods, dict) or row not in mods:
        raise ValueError(f"{ctx}: unknown implicit mod {row}")
    mod = mods[row]
    mctx = f"mod[{row}]"
    if _field(mod, "mod_row", mctx) != row or isinstance(mod["mod_row"], bool):
        raise ValueError(f"{mctx}: mod_row mismatch")
    granted = _field(mod, "granted", mctx)
    if not isinstance(granted, bool):
        raise ValueError(mctx + ".granted must be a bool")
    if granted:
        raise ValueError(f"{mctx}: granted effects unsupported")
    stats = _list(_field(mod, "stats", mctx), mctx + ".stats")
    if len(stats) == 2:
        for element in _ELEMENTS:
            names = [f"local_weapon_implicit_hidden_added_{end}_{element}_damage"
                     for end in ("minimum", "maximum")]
            if [_field(x, "stat_id", mctx) for x in stats] == names:
                values = [_int(_field(x, "min", mctx), mctx) for x in stats]
                if (values != [_int(_field(x, "max", mctx), mctx) for x in stats]
                        or values[0] > values[1]):
                    raise ValueError("ambiguous local added damage")
                return {"physical": (dmin, dmax), element: tuple(values)}
    if len(stats) != 1:
        raise ValueError(f"{mctx}: expected exactly one stat")
    stat_id = _str(_field(stats[0], "stat_id", mctx), mctx + ".stat_id")
    element = _CONVERSIONS.get(stat_id)
    if element is None:
        raise ValueError(f"{mctx}: unsupported stat {stat_id}")
    lo = _sint(_field(stats[0], "min", mctx), mctx + ".min")
    hi = _sint(_field(stats[0], "max", mctx), mctx + ".max")
    if lo != hi:
        raise ValueError(f"{mctx}: ambiguous roll {lo}..{hi}")
    if not 1 <= lo <= 100:
        raise ValueError(f"{mctx}: percent {lo} outside 1..100")
    cmin, cmax = dmin * lo // 100, dmax * lo // 100
    return {"physical": (dmin * (100 - lo) // 100, dmax * (100 - lo) // 100), element: (cmin, cmax)}
