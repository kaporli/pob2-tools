"""Typed damage snapshot with one entry per additional stat set of a level (typed_damage/2)."""
from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .damage_levels import _STAT, _get, _i, _list, _s, _spell, _table
from .typed_damage import build

DAMAGE_STATS = frozenset(_STAT)
STATUSES = ("ok", "no damage evidence", "no stat level", "unlisted stat level",
            "unresolved primary level", "invalid damage stats", "level list differs")


def _bool(v, what):
    if type(v) is not bool:
        raise ValueError(f"{what}: expected bool")
    return v


def _level_rows(rows, nsets, nstats, neffects):
    out = {}
    for i, row in enumerate(rows):
        w = f"GrantedEffectStatSetsPerLevel[{i}]"
        key = _i(_get(row, "StatSet", w), w, nsets), _i(_get(row, "GemLevel", w), w)
        bm = _get(row, "BaseMultiplier", w)
        if type(bm) is not int:
            raise ValueError(f"{w}: BaseMultiplier must be int")
        refs = [_i(r, w, nstats) for r in _list(_get(row, "FloatStats", w), w)]
        vals = _list(_get(row, "BaseResolvedValues", w), w)
        if len(refs) != len(vals):
            raise ValueError(f"{w}: FloatStats/BaseResolvedValues unpaired")
        effects = frozenset(_i(g, w, neffects) for g in _list(_get(row, "GrantedEffects", w), w))
        if key in out:
            raise ValueError(f"{w}: duplicate stat level {key}")
        out[key] = (i, bm, refs, vals, effects)
    return out


def project_parts(tables, levels):
    """One entry per additional set of each level row. Part 1 is the primary set."""
    effects = _table(tables, "GrantedEffects")
    sets = _table(tables, "GrantedEffectStatSets")
    stats = _table(tables, "Stats")
    labels = _table(tables, "GrantedEffectLabels")
    per_level = _level_rows(_table(tables, "GrantedEffectStatSetsPerLevel"), len(sets), len(stats), len(effects))
    ids = [_s(_get(s, "Id", f"Stats[{i}]"), f"Stats[{i}].Id") for i, s in enumerate(stats)]
    base_rows = {i: (refs, vals) for i, _, refs, vals, _ in per_level.values()}
    # PoB pairs set rows with primary rows by position, so the level lists must agree.
    gem_levels = {}
    for set_row, level in per_level:
        gem_levels.setdefault(set_row, []).append(level)
    gem_levels = {k: sorted(v) for k, v in gem_levels.items()}
    parts = []
    for lv in levels:
        if not lv["additional_sets"]:
            continue
        w = f"GrantedEffects[{lv['effect_row']}]"
        extra = _list(_get(effects[lv["effect_row"]], "AdditionalStatSets", w), w)
        if len(extra) != lv["additional_sets"]:
            raise ValueError(f"{w}: additional set count changed")
        for part, set_row in enumerate(extra, 2):
            w = f"GrantedEffectStatSets[{set_row}]"
            srow = sets[_i(set_row, w, len(sets))]
            label = _get(srow, "Label", w)
            entry = {"effect_id": lv["effect_id"], "level": lv["level"], "part": part, "set_row": set_row,
                     "set_id": _s(_get(srow, "Id", w), w + ".Id"),
                     "label": None if label is None else _s(
                         _get(labels[_i(label, w + ".Label", len(labels))], "Text", "GrantedEffectLabels"), "label text"),
                     "use_set_attack_multi": _bool(_get(srow, "UseSetAttackMulti", w), w),
                     "ignored": [ids[_i(r, w, len(ids))] for r in _list(_get(srow, "IgnoredStats", w), w)],
                     "stat_level_row": None, "multiplier_bp": None, "spell": {}, "status": "ok"}
            hit = per_level.get((set_row, lv["level"]))
            if hit is None:
                entry["status"] = "no stat level"
            elif gem_levels[set_row] != gem_levels.get(lv["set_row"]):
                entry["status"] = "level list differs"
            elif lv["effect_row"] not in hit[4]:
                entry["status"] = "unlisted stat level"
            elif lv["stat_level_row"] is None:
                entry["status"] = "unresolved primary level"
            else:
                row, bm, refs, vals, _ = hit
                base_refs, base_vals = base_rows[lv["stat_level_row"]]
                try:
                    own = _spell(refs, vals, stats, f"{lv['effect_id']} part {part}")
                    # PoB concatenates base values first. A damage stat on both sides is refused.
                    merged = _spell(base_refs + refs, base_vals + vals, stats, f"{lv['effect_id']} part {part}")
                except ValueError:
                    entry["status"] = "invalid damage stats"
                else:
                    entry.update(stat_level_row=row, multiplier_bp=10000 + bm, spell=merged)
                    if not bm and not own:
                        entry["status"] = "no damage evidence"
            parts.append(entry)
    return parts


def capture(install, tools):
    inputs = read_tables(install, tools, sets=True)
    data = build(inputs, "catalog.typed_damage/2")
    data["parts"] = project_parts(inputs[-1]["tables"], data["levels"])
    return data


if __name__ == "__main__":
    import argparse
    from collections import Counter
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], dict(Counter(p["status"] for p in snapshot["parts"])),
          content_hash(snapshot))
