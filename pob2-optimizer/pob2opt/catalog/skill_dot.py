"""Skill stat sets that deal damage over time of their own (#315).

A level (part 1) or additional part is listed when its stat set holds a nonzero `base_<type>_damage_to_deal_per_minute` stat
(its resolved value is per minute), `base_decay_to_inflict_per_minute` (Decay inflicted per minute) or the flag
`spell_damage_modifiers_apply_to_skill_dot`. Later parts also take the primary set's stats, as in `catalog.skill_conversions`.
Schema `catalog.skill_dot/1`; see docs/specs/ailments.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .ailments import DECAY_SKILL_STAT, SKILL_DOT, SPELL_DOT_FLAG
from .skill_conversions import _hits, _stat_ids
from .stat_sets import project_parts
from .typed_damage import build

SCHEMA = "catalog.skill_dot/1"
_PATTERN = re.compile("^(" + "|".join(re.escape(s) for s in (*SKILL_DOT, DECAY_SKILL_STAT, SPELL_DOT_FLAG)) + ")$")


def _row(effect_id, level, part, found):
    totals = {}
    for stat, value in found:  # stat values add up
        totals[stat] = totals.get(stat, 0) + value
    return {"effect_id": effect_id, "level": level, "part": part,
            "dot_per_minute": {SKILL_DOT[s]: totals[s] for s in sorted(totals) if s in SKILL_DOT},
            "decay_per_minute": totals.get(DECAY_SKILL_STAT, 0),
            "spell_modifiers_apply": bool(totals.get(SPELL_DOT_FLAG, 0))}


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
    """{(effect_id, level, part): row} of a validated snapshot."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or not isinstance(snapshot.get("rows"), list)
            or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale skill damage over time snapshot")
    out = {}
    for r in snapshot["rows"]:
        key = r["effect_id"], r["level"], r["part"]
        if key in out:
            raise ValueError("duplicate skill damage over time row")
        if (not isinstance(r["dot_per_minute"], dict) or any(type(v) is not int for v in r["dot_per_minute"].values())
                or type(r["decay_per_minute"]) is not int):
            raise ValueError("malformed skill damage over time row")
        out[key] = r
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
