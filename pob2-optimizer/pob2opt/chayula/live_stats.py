"""Live stats from dumped tables: tables[name] is a list of row dicts, FKs are row indices."""
from numbers import Number


def _fk(tables, table, i, ctx, null_ok=False):
    """Return the row at index i of table. Rejects non-int, bool, negative, out of range."""
    if i is None and null_ok:
        return None
    if isinstance(i, bool) or not isinstance(i, int):
        raise ValueError(f"{ctx}: FK into {table} must be int, got {i!r}")
    rows = tables.get(table)
    if rows is None:
        raise ValueError(f"{ctx}: table {table} missing")
    if i < 0 or i >= len(rows):
        raise ValueError(f"{ctx}: FK {i} out of range for {table} (size {len(rows)})")
    return rows[i]


def _fks(tables, table, seq, ctx):
    if seq is None:
        return []
    if not isinstance(seq, (list, tuple)):
        raise ValueError(f"{ctx}: expected list of FKs, got {seq!r}")
    return [_fk(tables, table, i, ctx) for i in seq]


def _index(tables, table, key, ctx):
    """Map key -> row index. Duplicate keys are an error."""
    out = {}
    for n, row in enumerate(tables.get(table) or []):
        k = row.get(key)
        if k in out:
            raise ValueError(f"{ctx}: duplicate {table}.{key} {k!r}")
        out[k] = n
    return out


def _num(v, ctx):
    if isinstance(v, bool) or not isinstance(v, Number):
        raise ValueError(f"{ctx}: non-numeric value {v!r}")
    return v


def _stat_pairs(tables, ids, vals, ctx, out):
    ids = [] if ids is None else ids
    vals = [] if vals is None else vals
    if len(ids) != len(vals):
        raise ValueError(f"{ctx}: {len(ids)} stats but {len(vals)} values")
    for i, v in zip(ids, vals):
        sid = _fk(tables, "Stats", i, ctx)["Id"]
        if sid in out:
            raise ValueError(f"{ctx}: duplicate stat {sid!r}")
        out[sid] = _num(v, ctx)


def effect_stats(tables, skill, level):
    """Stat id -> value for a GrantedEffects Id at a gem level, primary StatSet only."""
    if type(level) is not int or level < 1:
        raise ValueError("invalid level")
    effects = _index(tables, "GrantedEffects", "Id", "effect_stats")
    if skill not in effects:
        raise ValueError(f"effect_stats: unknown skill {skill!r}")
    ctx = f"effect_stats[{skill}]"
    ge = tables["GrantedEffects"][effects[skill]]
    sidx = ge.get("StatSet")
    _fk(tables, "GrantedEffectStatSets", sidx, ctx)
    sset = tables["GrantedEffectStatSets"][sidx]
    out = {}
    _stat_pairs(tables, sset.get("ConstantStats"), sset.get("ConstantStatsValues"), ctx, out)
    hits = []
    for n, row in enumerate(tables.get("GrantedEffectStatSetsPerLevel") or []):
        _fk(tables, "GrantedEffectStatSets", row.get("StatSet"), f"{ctx} perlevel[{n}]")
        if row["StatSet"] == sidx and row.get("GemLevel") == level:
            hits.append(row)
    if len(hits) != 1:
        raise ValueError(f"{ctx}: {len(hits)} per-level rows for level {level}")
    pl = hits[0]
    _stat_pairs(tables, pl.get("FloatStats"), pl.get("BaseResolvedValues"), ctx, out)
    _stat_pairs(tables, pl.get("AdditionalStats"), pl.get("AdditionalStatsValues"), ctx, out)
    return out


def tree_grants(tables, allocated):
    """Skills granted by allocated passive node Ids, one dict per granted effect."""
    allocated = set(allocated)
    nodes = {}
    for i, row in enumerate(tables["PassiveSkills"]):
        n = row["PassiveSkillGraphId"]
        if n in allocated:
            if n in nodes:
                raise ValueError("ambiguous passive graph ID")
            nodes[n] = i
    result = []
    for nid in sorted(allocated):
        if nid not in nodes:
            raise ValueError(f"tree_grants: unknown passive {nid!r}")
        ctx = f"tree_grants[{nid}]"
        gidx = tables["PassiveSkills"][nodes[nid]].get("GrantedSkill")
        gem = _fk(tables, "SkillGems", gidx, ctx, null_ok=True)
        if gem is None:
            continue
        base = _fk(tables, "BaseItemTypes", gem.get("BaseItemType"), ctx)["Id"]
        level = gem.get("CraftingLevel")
        level = 0 if level is None else _num(level, ctx)
        types = gem.get("CraftingTypes")
        if types is not None and not isinstance(types, (list, tuple)):
            raise ValueError(f"{ctx}: CraftingTypes must be a list")
        craftable = level > 0 or bool(types)
        for eff in _fks(tables, "GemEffects", gem.get("GemEffects"), ctx):
            ge = _fk(tables, "GrantedEffects", eff.get("GrantedEffect"), ctx)
            result.append({"skill": ge["Id"], "source": f"Tree:{nid}",
                           "gem_id": base, "craftable": craftable})
    return result
