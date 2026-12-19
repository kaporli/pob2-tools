from __future__ import annotations

from typing import Any

__all__ = ["project_weapons", "project_requirements"]


def _table(tables: Any, name: str) -> list:
    if not isinstance(tables, dict) or name not in tables:
        raise ValueError(f"missing table {name}")
    rows = tables[name]
    if not isinstance(rows, (list, tuple)):
        raise ValueError(f"table {name} must be a list")
    return rows


def _field(row: Any, key: str, ctx: str) -> Any:
    if not isinstance(row, dict) or key not in row:
        raise ValueError(f"{ctx}: missing field {key}")
    return row[key]


def _int(v: Any, ctx: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise ValueError(f"{ctx}: expected non-negative integer, got {v!r}")
    return v


def _idx(v: Any, size: int, ctx: str) -> int:
    v = _int(v, ctx)
    if v >= size:
        raise ValueError(f"{ctx}: index {v} out of range (size {size})")
    return v


def _str(v: Any, ctx: str) -> str:
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"{ctx}: expected non-empty string")
    return v


def _row(table: list, i: int, name: str) -> dict:
    r = table[i]
    if not isinstance(r, dict):
        raise ValueError(f"{name}[{i}]: row must be an object")
    return r


def project_weapons(tables: dict) -> list:
    wt = _table(tables, "WeaponTypes")
    bt = _table(tables, "BaseItemTypes")
    wc = _table(tables, "WeaponClasses")
    ic = _table(tables, "ItemClasses")
    out, seen = [], set()
    for i, w in enumerate(wt):
        ctx = f"WeaponTypes[{i}]"
        if not isinstance(w, dict):
            raise ValueError(f"{ctx}: row must be an object")
        base_row = _idx(_field(w, "BaseItemType", ctx), len(bt), ctx + ".BaseItemType")
        wc_row = _idx(_field(w, "WeaponClass", ctx), len(wc), ctx + ".WeaponClass")
        base = _row(bt, base_row, "BaseItemTypes")
        base_id = _str(_field(base, "Id", f"BaseItemTypes[{base_row}]"), f"BaseItemTypes[{base_row}].Id")
        if base_id in seen:
            raise ValueError(f"duplicate base_id {base_id}")
        seen.add(base_id)
        class_row = _idx(_field(base, "ItemClass", f"BaseItemTypes[{base_row}]"), len(ic), f"BaseItemTypes[{base_row}].ItemClass")
        wc_class = _idx(_field(_row(wc, wc_row, "WeaponClasses"), "ItemClass", f"WeaponClasses[{wc_row}]"), len(ic), f"WeaponClasses[{wc_row}].ItemClass")
        if wc_class != class_row:
            raise ValueError(f"{ctx}: base item class {class_row} disagrees with weapon class {wc_class}")
        class_id = _str(_field(_row(ic, class_row, "ItemClasses"), "Id", f"ItemClasses[{class_row}]"), f"ItemClasses[{class_row}].Id")
        speed = _int(_field(w, "Speed", ctx), ctx + ".Speed")
        if speed <= 0:
            raise ValueError(f"{ctx}: speed must be positive")
        dmin = _int(_field(w, "DamageMin", ctx), ctx + ".DamageMin")
        dmax = _int(_field(w, "DamageMax", ctx), ctx + ".DamageMax")
        if dmax < dmin:
            raise ValueError(f"{ctx}: invalid damage range {dmin}..{dmax}")
        crit = _int(_field(w, "CritChance", ctx), ctx + ".CritChance")
        imp = _field(base, "Implicit_Mods", f"BaseItemTypes[{base_row}]")
        if not isinstance(imp, (list, tuple)):
            raise ValueError(f"BaseItemTypes[{base_row}].Implicit_Mods must be a list")
        implicit = [_int(m, f"BaseItemTypes[{base_row}].Implicit_Mods") for m in imp]
        out.append({
            "weapon_row": i, "base_row": base_row, "base_id": base_id,
            "class_row": class_row, "class_id": class_id,
            "speed_us": speed * 1000,
            "damage_min": dmin, "damage_max": dmax, "crit_raw": crit,
            "implicit_rows": implicit,
        })
    return out


def project_requirements(tables: dict, profiles: list) -> list:
    acts = _table(tables, "ActiveSkills")
    reqs = _table(tables, "ActiveSkillWeaponRequirement")
    wield = _table(tables, "WieldableClasses")
    ic = _table(tables, "ItemClasses")
    if not isinstance(profiles, (list, tuple)):
        raise ValueError("profiles must be a list")
    out, seen = [], set()
    for n, p in enumerate(profiles):
        ctx = f"profiles[{n}]"
        effect_id = _str(_field(p, "effect_id", ctx), ctx + ".effect_id")
        if effect_id in seen:
            raise ValueError(f"duplicate effect_id {effect_id}")
        seen.add(effect_id)
        effect_row = _int(_field(p, "effect_row", ctx), ctx + ".effect_row")
        active_row = _idx(_field(p, "active_row", ctx), len(acts), ctx + ".active_row")
        active_id = _str(_field(p, "active_id", ctx), ctx + ".active_id")
        act = _row(acts, active_row, "ActiveSkills")
        if _str(_field(act, "Id", f"ActiveSkills[{active_row}]"), f"ActiveSkills[{active_row}].Id") != active_id:
            raise ValueError(f"{ctx}: active_id does not match ActiveSkills[{active_row}].Id")
        ref = _field(act, "WeaponRequirements", f"ActiveSkills[{active_row}]")
        req_row = req_id = None
        allowed: list = []
        if ref is not None:
            req_row = _idx(ref, len(reqs), f"ActiveSkills[{active_row}].WeaponRequirements")
            req = _row(reqs, req_row, "ActiveSkillWeaponRequirement")
            rctx = f"ActiveSkillWeaponRequirement[{req_row}]"
            req_id = _str(_field(req, "Id", rctx), rctx + ".Id")
            wl = _field(req, "WieldableClasses", rctx)
            if not isinstance(wl, (list, tuple)):
                raise ValueError(rctx + ".WieldableClasses must be a list")
            for r in wl:
                wr = _idx(r, len(wield), rctx + ".WieldableClasses")
                wrow = _row(wield, wr, "WieldableClasses")
                wctx = f"WieldableClasses[{wr}]"
                cr = _idx(_field(wrow, "ItemClass", wctx), len(ic), wctx + ".ItemClass")
                two = _field(wrow, "TwoWeaponSlots", wctx)
                if not isinstance(two, bool):
                    raise ValueError(wctx + ".TwoWeaponSlots must be a bool")
                cid = _str(_field(_row(ic, cr, "ItemClasses"), "Id", f"ItemClasses[{cr}]"), f"ItemClasses[{cr}].Id")
                allowed.append({"wield_row": wr, "class_row": cr, "class_id": cid, "two_slots": two})
        out.append({
            "effect_id": effect_id, "effect_row": effect_row, "active_row": active_row,
            "requirement_row": req_row, "requirement_id": req_id, "allowed": allowed,
        })
    return sorted(out, key=lambda d: d["effect_id"])
