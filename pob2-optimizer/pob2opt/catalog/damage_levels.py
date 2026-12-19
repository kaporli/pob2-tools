"""Project damage levels from cost rows, stat-level tables and profiles."""

_TYPES = ("physical", "fire", "cold", "lightning", "chaos")
_STAT = {f"spell_{m}_base_{t}_damage": (t, k)
         for t in _TYPES for m, k in (("minimum", 0), ("maximum", 1))}


def _i(v, what, n=None):
    if type(v) is not int or v < 0 or (n is not None and v >= n):
        raise ValueError(f"{what}: invalid index {v!r}")
    return v


def _s(v, what):
    if not isinstance(v, str) or not v:
        raise ValueError(f"{what}: expected str, got {v!r}")
    return v


def _get(row, key, what):
    if not isinstance(row, dict) or key not in row:
        raise ValueError(f"{what}: missing {key}")
    return row[key]


def _list(v, what):
    if not isinstance(v, list):
        raise ValueError(f"{what}: expected list")
    return v


def _table(tables, name):
    if not isinstance(tables, dict) or name not in tables:
        raise ValueError(f"tables: missing {name}")
    return _list(tables[name], name)


def _index(levels, nstats, nsets, neffects):
    idx = {}
    for i, row in enumerate(levels):
        w = f"GrantedEffectStatSetsPerLevel[{i}]"
        key = (_i(_get(row, "StatSet", w), w, nsets), _i(_get(row, "GemLevel", w), w))
        if not key[1]:
            raise ValueError(f"{w}: invalid gem level")
        ges = [_i(g, w, neffects) for g in _list(_get(row, "GrantedEffects", w), w)]
        bm = _get(row, "BaseMultiplier", w)
        if type(bm) is not int:
            raise ValueError(f"{w}: BaseMultiplier must be int")
        refs = [_i(r, w, nstats) for r in _list(_get(row, "FloatStats", w), w)]
        vals = _list(_get(row, "BaseResolvedValues", w), w)
        if len(refs) != len(vals):
            raise ValueError(f"{w}: FloatStats/BaseResolvedValues unpaired")
        if key in idx:
            raise ValueError(f"{w}: duplicate stat level {key}")
        idx[key] = (i, frozenset(ges), bm, refs, vals)
    return idx


def _spell(refs, vals, stats, what):
    ranges = {}
    for ref, v in zip(refs, vals):
        sid = _s(_get(stats[ref], "Id", f"Stats[{ref}]"), f"Stats[{ref}].Id")
        hit = _STAT.get(sid)
        if hit is None:
            continue
        t, k = hit
        slot = ranges.setdefault(t, [None, None])
        if slot[k] is not None:
            raise ValueError(f"{what}: duplicate {sid}")
        if type(v) is not int or v < 0:
            raise ValueError(f"{what}: bad value for {sid}: {v!r}")
        slot[k] = v
    out = {}
    for t, (lo, hi) in ranges.items():
        if lo is None or hi is None:
            raise ValueError(f"{what}: unpaired {t} endpoint")
        if lo > hi:
            raise ValueError(f"{what}: inverted {t} range")
        out[t] = [lo, hi]
    return out


def project_levels(tables, costs, profiles):
    effects = _table(tables, "GrantedEffects")
    sets = _table(tables, "GrantedEffectStatSets")
    stats = _table(tables, "Stats")
    stat_levels = _index(_table(tables, "GrantedEffectStatSetsPerLevel"), len(stats), len(sets), len(effects))
    _list(costs, "costs")
    _list(profiles, "profiles")
    pairs = set()
    for p in profiles:
        pair = (_s(_get(p, "effect_id", "profile"), "profile.effect_id"),
                _i(_get(p, "effect_row", "profile"), "profile.effect_row"))
        if pair in pairs:
            raise ValueError(f"profiles: duplicate {pair}")
        pairs.add(pair)
    meta, seen, out = {}, set(), []
    for c in costs:
        eid = _s(_get(c, "effect_id", "cost"), "cost.effect_id")
        erow = _i(_get(c, "effect_row", "cost"), "cost.effect_row")
        lrow = _i(_get(c, "level_row", "cost"), "cost.level_row")
        lvl = _i(_get(c, "level", "cost"), "cost.level")
        if lvl == 0:
            raise ValueError("invalid level")
        if (eid, erow) not in pairs:
            continue
        if (eid, lvl) in seen:
            raise ValueError(f"costs: duplicate {(eid, lvl)}")
        seen.add((eid, lvl))
        if (eid, erow) not in meta:
            w = f"GrantedEffects[{erow}]"
            eff = effects[_i(erow, w, len(effects))]
            if _s(_get(eff, "Id", w), w + ".Id") != eid:
                raise ValueError(f"{w}: Id does not match {eid}")
            srow = _i(_get(eff, "StatSet", w), w + ".StatSet", len(sets))
            sid = _s(_get(sets[srow], "Id", f"GrantedEffectStatSets[{srow}]"),
                     f"GrantedEffectStatSets[{srow}].Id")
            extra = _list(_get(eff, "AdditionalStatSets", w), w + ".AdditionalStatSets")
            for ref in extra:
                _i(ref, w, len(sets))
            meta[(eid, erow)] = (srow, sid, len(extra))
        srow, sid, extra = meta[(eid, erow)]
        row = {"effect_id": eid, "effect_row": erow, "level": lvl,
               "level_row": lrow, "set_row": srow, "set_id": sid,
               "stat_level_row": None, "multiplier_bp": None,
               "additional_sets": extra, "spell": {}}
        hit = stat_levels.get((srow, lvl))
        if hit is not None and erow in hit[1]:
            row["stat_level_row"] = hit[0]
            row["multiplier_bp"] = 10000 + hit[2]
            row["spell"] = _spell(hit[3], hit[4], stats,
                                  f"{eid} level {lvl}")
        out.append(row)
    out.sort(key=lambda r: (r["effect_id"], r["level"]))
    return out
