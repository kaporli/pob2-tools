"""Project the hit-damage supports and scale damage ranges with them."""
from __future__ import annotations

from fractions import Fraction

from .weapons import _field, _idx, _int, _row, _str, _table

__all__ = ["project_supports", "scale"]

_SPECS = {
    "SupportElementalFocusPlayer": (("Hit",), "support_gem_elemental_damage_+%_final"),
    "SupportControlledDestructionPlayer": (
        ("Hit", "Spell"), "support_controlled_destruction_spell_damage_+%_final"),
}
_ELEMENTAL = ("fire", "cold", "lightning")
_EFFECT_EMPTY = ("ExcludedActiveSkillTypes", "AddedActiveSkillTypes", "AddedMinionActiveSkillTypes",
                 "SupportWeaponRestrictions", "AdditionalStatSets", "CostTypes")
_LEVEL_EMPTY = ("FloatStats", "BaseResolvedValues", "AdditionalStats", "AdditionalStatsValues")


def _list(v, ctx):
    if not isinstance(v, (list, tuple)):
        raise ValueError(f"{ctx}: expected a list")
    return v


def _int_exact(v, ctx):
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{ctx}: expected integer, got {v!r}")
    return v


def _empty(row, key, ctx):
    if _list(_field(row, key, ctx), f"{ctx}.{key}"):
        raise ValueError(f"{ctx}.{key}: must be empty")


def _effect(tables, name, i, row, tags, stat_id):
    ctx = f"GrantedEffects[{i}]"
    if _field(row, "IsSupport", ctx) is not True:
        raise ValueError(f"{ctx}: IsSupport must be true")
    for key in _EFFECT_EMPTY:
        _empty(row, key, ctx)
    types = _table(tables, "ActiveSkillType")
    raw = [_str(_field(_row(types, _idx(r, len(types), ctx + ".AllowedActiveSkillTypes"), "ActiveSkillType"),
                       "Id", "ActiveSkillType"), "ActiveSkillType.Id")
           for r in _list(_field(row, "AllowedActiveSkillTypes", ctx), ctx + ".AllowedActiveSkillTypes")]
    if tuple(raw) != tags + (("AND",) if len(tags) > 1 else ()):
        raise ValueError(f"{ctx}: unexpected AllowedActiveSkillTypes {raw}")
    sets = _table(tables, "GrantedEffectStatSets")
    stat_set = _idx(_field(row, "StatSet", ctx), len(sets), ctx + ".StatSet")
    sctx = f"GrantedEffectStatSets[{stat_set}]"
    srow = _row(sets, stat_set, "GrantedEffectStatSets")
    stats = _table(tables, "Stats")
    cs = _list(_field(srow, "ConstantStats", sctx), sctx + ".ConstantStats")
    vals = _list(_field(srow, "ConstantStatsValues", sctx), sctx + ".ConstantStatsValues")
    if len(cs) != 1 or len(vals) != 1:
        raise ValueError(f"{sctx}: expected exactly one constant stat")
    sid = _str(_field(_row(stats, _idx(cs[0], len(stats), sctx), "Stats"), "Id", "Stats"), "Stats.Id")
    if sid != stat_id:
        raise ValueError(f"{sctx}: stat {sid} does not match {stat_id}")
    return stat_set, _int_exact(vals[0], sctx + ".ConstantStatsValues")


def project_supports(tables: dict) -> list:
    effects = _table(tables, "GrantedEffects")
    rows: dict = {}
    for i in range(len(effects)):
        eid = _field(_row(effects, i, "GrantedEffects"), "Id", f"GrantedEffects[{i}]")
        if eid in _SPECS:
            if eid in rows:
                raise ValueError(f"duplicate effect {eid}")
            rows[eid] = i
    info = {}
    for eid, (tags, stat_id) in _SPECS.items():
        if eid not in rows:
            raise ValueError(f"unresolved effect {eid}")
        info[eid] = _effect(tables, eid, rows[eid], effects[rows[eid]], tags, stat_id)
    by_row = {v: k for k, v in rows.items()}

    levels = _table(tables, "GrantedEffectsPerLevel")
    found: dict = {}
    for i in range(len(levels)):
        ctx = f"GrantedEffectsPerLevel[{i}]"
        row = _row(levels, i, "GrantedEffectsPerLevel")
        er = _idx(_field(row, "GrantedEffect", ctx), len(effects), ctx + ".GrantedEffect")
        level = _int(_field(row, "Level", ctx), ctx + ".Level")
        if er not in by_row:
            continue
        if level < 1:
            raise ValueError(f"{ctx}: level must be positive")
        for key in ("CostMultiplier", "ReservationMultiplier"):
            if _int_exact(_field(row, key, ctx), f"{ctx}.{key}") != 100:
                raise ValueError(f"{ctx}.{key}: expected 100")
        if (er, level) in found:
            raise ValueError(f"duplicate level {level} for {by_row[er]}")
        found[(er, level)] = i
    for eid, er in rows.items():
        if not any(k[0] == er for k in found):
            raise ValueError(f"no levels for {eid}")

    stat_levels = _table(tables, "GrantedEffectStatSetsPerLevel")
    matches: dict = {}
    for i in range(len(stat_levels)):
        ctx = f"GrantedEffectStatSetsPerLevel[{i}]"
        row = _row(stat_levels, i, "GrantedEffectStatSetsPerLevel")
        key = (_int(_field(row, "StatSet", ctx), ctx + ".StatSet"),
               _int(_field(row, "GemLevel", ctx), ctx + ".GemLevel"))
        matches.setdefault(key, []).append(i)

    out = []
    for (er, level), level_row in found.items():
        eid = by_row[er]
        stat_set, percent = info[eid]
        hits = matches.get((stat_set, level), [])
        if len(hits) != 1:
            raise ValueError(f"{eid} level {level}: expected one stat level row, found {len(hits)}")
        ctx = f"GrantedEffectStatSetsPerLevel[{hits[0]}]"
        srow = stat_levels[hits[0]]
        refs = _list(_field(srow, "GrantedEffects", ctx), ctx + ".GrantedEffects")
        if [_idx(ref, len(effects), ctx) for ref in refs].count(er) != 1:
            raise ValueError(f"{ctx}: does not list effect row {er}")
        for key in _LEVEL_EMPTY:
            _empty(srow, key, ctx)
        if _int_exact(_field(srow, "BaseMultiplier", ctx), ctx + ".BaseMultiplier") != 0:
            raise ValueError(f"{ctx}.BaseMultiplier: expected 0")
        tags, stat_id = _SPECS[eid]
        out.append({
            "effect_id": eid, "level": level, "effect_row": er, "level_row": found[(er, level)],
            "stat_level_row": hits[0], "required": sorted(tags), "stat_id": stat_id, "percent": percent,
        })
    return sorted(out, key=lambda d: (d["effect_id"], d["level"]))


def scale(ranges: dict, tags: set, selected: tuple, index: dict, *,
          increased: tuple = ()) -> dict:
    """Apply summed increased, then each selected support's more multiplier separately."""
    if type(selected) is not tuple or type(increased) is not tuple:
        raise ValueError("expected modifier tuples")
    total = 100
    for n, v in enumerate(increased):
        total += _int_exact(v, f"increased[{n}]")
    if total < 0:
        raise ValueError("increased total below -100")
    factor = Fraction(total, 100)
    out = {}
    for name, rng in ranges.items():
        if not isinstance(name, str) or not isinstance(rng, tuple) or len(rng) != 2:
            raise ValueError(f"range {name!r}: expected (min, max) tuple")
        lo, hi = (_int(v, f"range {name}") for v in rng)
        if hi < lo:
            raise ValueError(f"range {name}: invalid {lo}..{hi}")
        out[name] = (lo * factor, hi * factor)
    seen = set()
    for key in selected:
        if not isinstance(key, tuple) or len(key) != 2:
            raise ValueError(f"selected entry {key!r}: expected (effect_id, level)")
        if not isinstance(key[0], str) or type(key[1]) is not int or key[1] < 1:
            raise ValueError("invalid support identity")
        if key[0] in seen:
            raise ValueError(f"duplicate selected {key}")
        seen.add(key[0])
        entry = index.get(key)
        if entry is None:
            raise ValueError(f"unresolved support {key}")
        eid = entry["effect_id"]
        if eid not in _SPECS or (eid, entry["level"]) != key or entry["stat_id"] != _SPECS[eid][1]:
            raise ValueError(f"malformed index entry for {key}")
        if not set(_SPECS[eid][0]) <= tags:
            raise ValueError(f"{eid} requires {sorted(_SPECS[eid][0])}")
        more = Fraction(100 + _int_exact(entry["percent"], f"{key}.percent"), 100)
        if more <= 0:
            raise ValueError("invalid support multiplier")
        for name, (lo, hi) in out.items():
            if eid == "SupportElementalFocusPlayer" and name not in _ELEMENTAL:
                continue
            out[name] = (lo * more, hi * more)
    return out
