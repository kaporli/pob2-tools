"""Skill effect durations read from the client (#353).

Per active skill effect with a duration stat: `base_skill_effect_duration` and `base_secondary_skill_effect_duration`, in
milliseconds, from the constant stats of each of its stat sets (the primary set, then the additional sets) and from the per-level
additional and float stats of that set (`GrantedEffectStatSets`, `GrantedEffectStatSetsPerLevel`). `combat.skill_timing_mods`
applies the duration modifiers to these values. See docs/specs/skill-timing.md.
"""
from __future__ import annotations

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.skill_durations/1"
STATS = ("base_skill_effect_duration", "base_secondary_skill_effect_duration")
TABLES = (("Stats", ("Id",)), ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets", "ActiveSkill")),
          ("GrantedEffectStatSets", ("ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "FloatStats", "BaseResolvedValues", "AdditionalStats",
                                             "AdditionalStatsValues")))


def _pairs(ids, values, wanted, where):
    if len(ids) != len(values):
        raise ValueError(f"{where}: stat and value lists differ in length")
    out = {}
    for s, v in zip(ids, values):
        if s in wanted:
            if type(v) is not int or v < 0:
                raise ValueError(f"{where}: duration must be a whole number of milliseconds")
            out[wanted[s]] = v
    return out


def project(tables):
    """{effect id: {"<stat set position>": {"constants": {stat id: ms}, "levels": {"<level>": {stat id: ms}}}}} for every active
    skill effect with a duration stat in one of its stat sets (position 0 is the primary set)."""
    names = [r["Id"] for r in tables["Stats"]]
    wanted = {i: n for i, n in enumerate(names) if n in STATS}
    sets = tables["GrantedEffectStatSets"]
    by_set = {}
    for i, row in enumerate(tables["GrantedEffectStatSetsPerLevel"]):
        where = f"GrantedEffectStatSetsPerLevel[{i}]"
        got = _pairs(row["FloatStats"], row["BaseResolvedValues"], wanted, where)
        got.update(_pairs(row["AdditionalStats"], row["AdditionalStatsValues"], wanted, where))
        if got:
            level = by_set.setdefault(row["StatSet"], {})
            if row["GemLevel"] in level:
                raise ValueError(f"{where}: duplicate level")
            level[row["GemLevel"]] = got
    out, seen = {}, set()
    for effect in tables["GrantedEffects"]:
        eid = effect["Id"]
        if eid in seen:
            raise ValueError(f"duplicate GrantedEffects Id {eid}")
        seen.add(eid)
        if effect["IsSupport"] or type(effect["ActiveSkill"]) is not int:
            continue
        parts = {}
        for position, ref in enumerate([effect["StatSet"], *effect["AdditionalStatSets"]]):
            if type(ref) is not int or not 0 <= ref < len(sets):
                continue
            const = _pairs(sets[ref]["ConstantStats"], sets[ref]["ConstantStatsValues"], wanted, f"GrantedEffectStatSets[{ref}]")
            levels = by_set.get(ref, {})
            if const or levels:
                parts[str(position)] = {"constants": const, "levels": {str(k): v for k, v in sorted(levels.items())}}
        if parts:
            out[eid] = parts
    return dict(sorted(out.items()))


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {"schema": SCHEMA, "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                                          "files": raw["files"], "bundles": raw["bundles"]},
            "stats": list(STATS), "effects": project(raw["tables"])}


def load(snapshot, digest):
    """Validate a snapshot against `digest`."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("effects"), dict)):
        raise ValueError("invalid or stale skill durations snapshot")
    return snapshot


def base_ms(snapshot, effect, level):
    """{stat set position: {stat id: ms}} of an effect at a gem level (the set's constants, then the level's own values); {} for an
    effect without a duration."""
    out = {}
    for position, part in snapshot["effects"].get(effect, {}).items():
        got = {**part["constants"], **part["levels"].get(str(level), {})}
        if got:
            out[position] = got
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
    print(snap["sources"]["steam_build"], len(snap["effects"]), content_hash(snap))


if __name__ == "__main__":
    main()
