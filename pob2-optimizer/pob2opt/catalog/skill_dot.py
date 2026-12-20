"""Skill stat sets with ailment, damage over time and Decay stats (#315).

A level (part 1) or additional part is listed when its stat set holds a nonzero stat of `catalog.ailments.SKILL_STATS`: the
`base_<type>_damage_to_deal_per_minute` stats (resolved per minute), `base_decay_to_inflict_per_minute`, the Decay consumption stats
(`base_decay_to_consume_per_minute`, `base_chaos_damage_to_deal_per_minute_if_target_has_decay`), Herald Decay stats, the flag
`spell_damage_modifiers_apply_to_skill_dot`, and every ailment stat of the model's vocabulary (chance, stacks, necrotic poison, ...). The
row keeps the stat ids and their summed values. Later parts also take the primary set's stats, as in `catalog.skill_conversions`.
Schema `catalog.skill_dot/2` (`/1` held derived fields only and is refused); `load` adds the derived fields. See docs/specs/ailments.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .ailments import DECAY_SKILL, DECAY_SKILL_STAT, SKILL_DOT, SKILL_STATS, SPELL_DOT_FLAG
from .skill_conversions import _hits, _stat_ids
from .stat_sets import project_parts
from .typed_damage import build

SCHEMA = "catalog.skill_dot/2"
RETIRED = "catalog.skill_dot/1"
_PATTERN = re.compile("^(" + "|".join(re.escape(s) for s in SKILL_STATS) + ")$")


def _row(effect_id, level, part, found):
    totals = {}
    for stat, value in found:  # stat values add up
        totals[stat] = totals.get(stat, 0) + value
    return {"effect_id": effect_id, "level": level, "part": part, "stats": {s: totals[s] for s in sorted(totals)}}


def derived(row):
    """The row with the fields the model reads: damage per minute by type, Decay per minute, the spell flag and the Decay stats."""
    st = row["stats"]
    out = {**row, "dot_per_minute": {SKILL_DOT[s]: v for s, v in st.items() if s in SKILL_DOT and v},
           "decay_per_minute": st.get(DECAY_SKILL_STAT, 0), "spell_modifiers_apply": bool(st.get(SPELL_DOT_FLAG, 0))}
    for stat, name in DECAY_SKILL.items():
        out[name] = st.get(stat, 0)
    return out


def project(tables, levels, parts):
    ids = _stat_ids(tables)
    primary, out = {}, []
    for lv in levels:
        found = _hits(tables, ids, lv["set_row"], lv["stat_level_row"], _PATTERN)
        primary[lv["effect_id"], lv["level"]] = found
        if found:
            out.append(_row(lv["effect_id"], lv["level"], 1, found))
    for p in parts:
        found = _hits(tables, ids, p["set_row"], p["stat_level_row"], _PATTERN)
        if found:
            out.append(_row(p["effect_id"], p["level"], p["part"], found + primary[p["effect_id"], p["level"]]))
    return out


def capture(install, tools):
    inputs = read_tables(install, tools, typed3=True)
    data = build(inputs, "catalog.typed_damage/3")
    data["parts"] = project_parts(inputs[-1]["tables"], data["levels"])
    return {"schema": SCHEMA, "sources": data["sources"], "rows": project(inputs[-1]["tables"], data["levels"], data["parts"])}


def load(snapshot, digest):
    """{(effect_id, level, part): row with the derived fields} of a validated snapshot."""
    if isinstance(snapshot, dict) and snapshot.get("schema") == RETIRED:
        raise ValueError(f"{RETIRED} is retired: capture {SCHEMA}")
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or not isinstance(snapshot.get("rows"), list)
            or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale skill damage over time snapshot")
    out = {}
    for r in snapshot["rows"]:
        key = r["effect_id"], r["level"], r["part"]
        if key in out:
            raise ValueError("duplicate skill damage over time row")
        if not isinstance(r["stats"], dict) or any(type(v) is not int or s not in SKILL_STATS for s, v in r["stats"].items()):
            raise ValueError("malformed skill damage over time row")
        out[key] = derived(r)
    return out


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        import json
        args.out.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(snap["sources"]["steam_build"], len(snap["rows"]), content_hash(snap))


if __name__ == "__main__":
    main()
