from math import isfinite


def _tbl(tables, name):
    rows = tables.get(name) if isinstance(tables, dict) else None
    if not isinstance(rows, (list, tuple)):
        raise ValueError(f"missing table {name}")
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            raise ValueError(f"{name}[{i}] is not a row")
    return rows


def _key(row, field, size, where, nullable=False):
    v = row.get(field) if field in row else _missing(where, field)
    if v is None and nullable:
        return None
    if isinstance(v, bool) or not isinstance(v, int) or v < 0 or v >= size:
        raise ValueError(f"{where}.{field}: invalid foreign key {v!r}")
    return v


def _missing(where, field):
    raise ValueError(f"{where}: missing field {field}")


def _keys(row, field, size, where):
    v = row.get(field)
    if not isinstance(v, list) or not v:
        raise ValueError(f"{where}.{field}: expected non-empty key list")
    return [_key({field: k}, field, size, where) for k in v]


def _text(row, field, where):
    v = row.get(field) if field in row else _missing(where, field)
    if not isinstance(v, str) or not v:
        raise ValueError(f"{where}.{field}: malformed id {v!r}")
    return v


def gem_links(tables) -> list:
    gems = _tbl(tables, "SkillGems")
    bases = _tbl(tables, "BaseItemTypes")
    variants = _tbl(tables, "GemEffects")
    effects = _tbl(tables, "GrantedEffects")
    out = []
    for g, gem in enumerate(gems):
        w = f"SkillGems[{g}]"
        b = _key(gem, "BaseItemType", len(bases), w)
        gem_id = _text(bases[b], "Id", f"BaseItemTypes[{b}]")
        for v in _keys(gem, "GemEffects", len(variants), w):
            wv = f"GemEffects[{v}]"
            var_id = _text(variants[v], "Id", wv)
            e = _key(variants[v], "GrantedEffect", len(effects), wv)
            we = f"GrantedEffects[{e}]"
            sup = effects[e].get("IsSupport") if "IsSupport" in effects[e] else _missing(we, "IsSupport")
            if not isinstance(sup, bool):
                raise ValueError(f"{we}.IsSupport: not a bool {sup!r}")
            out.append({
                "gem_row": g, "base_row": b, "gem_id": gem_id,
                "variant_row": v, "variant_id": var_id,
                "effect_row": e, "effect_id": _text(effects[e], "Id", we),
                "support": sup,
            })
    out.sort(key=lambda d: (d["gem_row"], d["variant_row"], d["effect_row"]))
    return out


def gem_links2(tables) -> list:
    """`gem_links` rows (each with role "primary") plus one row per `GemEffects.AdditionalGrantedEffects` entry (role
    "additional"), the effect a gem carries next to its own (the Herald's explosion skill). `gem_links` is unchanged."""
    variants = _tbl(tables, "GemEffects")
    effects = _tbl(tables, "GrantedEffects")
    out = [{**row, "role": "primary"} for row in gem_links(tables)]
    for r in list(out):
        wv = f"GemEffects[{r['variant_row']}]"
        more = variants[r["variant_row"]].get("AdditionalGrantedEffects") if "AdditionalGrantedEffects" in variants[r["variant_row"]] else _missing(wv, "AdditionalGrantedEffects")
        if not isinstance(more, (list, tuple)):
            raise ValueError(f"{wv}.AdditionalGrantedEffects: expected list")
        for e in more:
            e = _key({"AdditionalGrantedEffects": e}, "AdditionalGrantedEffects", len(effects), wv)
            we = f"GrantedEffects[{e}]"
            sup = effects[e].get("IsSupport") if "IsSupport" in effects[e] else _missing(we, "IsSupport")
            if not isinstance(sup, bool):
                raise ValueError(f"{we}.IsSupport: not a bool {sup!r}")
            out.append({**{k: r[k] for k in ("gem_row", "base_row", "gem_id", "variant_row", "variant_id")},
                        "effect_row": e, "effect_id": _text(effects[e], "Id", we), "support": sup, "role": "additional"})
    out.sort(key=lambda d: (d["gem_row"], d["variant_row"], d["role"] != "primary", d["effect_row"]))
    return out


def _num(v, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v):
        raise ValueError(f"{where}: malformed value {v!r}")
    return v


def modifier(tables, mod_id) -> list:
    if not isinstance(mod_id, str) or not mod_id:
        raise ValueError("mod_id must be a non-empty string")
    mods = _tbl(tables, "Mods")
    stats = _tbl(tables, "Stats")
    hits = [i for i, m in enumerate(mods) if m.get("Id") == mod_id]
    if not hits:
        raise KeyError(f"unknown mod {mod_id!r}")
    out = []
    for m in hits:
        row = mods[m]
        w = f"Mods[{m}]"
        for n in range(1, 9):
            k, vf = f"Stat{n}", f"Stat{n}Value"
            sk = _key(row, k, len(stats), w, nullable=True)
            val = row[vf] if vf in row else _missing(w, vf)
            if sk is None:
                if val not in (None, [0, 0], (0, 0)):
                    raise ValueError(f"{w}.{vf}: value without stat")
                continue
            if not isinstance(val, (list, tuple)) or len(val) != 2:
                raise ValueError(f"{w}.{vf}: expected (lo, hi) pair, got {val!r}")
            lo, hi = _num(val[0], f"{w}.{vf}"), _num(val[1], f"{w}.{vf}")
            out.append({
                "mod_row": m, "slot": n, "stat_row": sk,
                "stat_id": _text(stats[sk], "Id", f"Stats[{sk}]"),
                "lo": lo, "hi": hi,
            })
    return out
