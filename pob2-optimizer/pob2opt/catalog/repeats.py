"""How often the object of a repeating skill hits, for a bound on skills whose hits are not settled (#391, standard mode).

Only the stats of `SKILLS` are read: the interval, how long the object lasts, how many last at once. See docs/specs/standard-mode.md.
"""
from __future__ import annotations

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.repeats/1"
# {effect: (interval, duration, how many last at once)}: a cast over the limit ends the oldest object.
SKILLS = {"OrbOfStormsPlayer": ("orb_of_storms_base_bolt_frequency_ms", "base_skill_effect_duration", "orb_of_storms_base_maximum_number_of_orbs")}
TABLES = (("Stats", ("Id",)), ("GrantedEffects", ("Id", "StatSet")), ("GrantedEffectStatSets", ("ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "FloatStats", "AdditionalStats", "AdditionalStatsValues")))


def project(tables):
    names = [s["Id"] for s in tables["Stats"]]
    out = {}
    for e in tables["GrantedEffects"]:
        if e["Id"] not in SKILLS:
            continue
        row = tables["GrantedEffectStatSets"][e["StatSet"]]
        held = {names[s]: v for s, v in zip(row["ConstantStats"] or (), row["ConstantStatsValues"] or ())}
        by_level = {names[s] for r in tables["GrantedEffectStatSetsPerLevel"] if r["StatSet"] == e["StatSet"]
                    for s in (*(r["FloatStats"] or ()), *(r["AdditionalStats"] or ()))}
        want = SKILLS[e["Id"]]
        if by_level & set(want):
            raise ValueError(f"{e['Id']}: {sorted(by_level & set(want))} changes with the gem level")
        if any(held.get(s, 0) < 1 for s in want):
            raise ValueError(f"{e['Id']}: the client states no {[s for s in want if held.get(s, 0) < 1]}")
        out[e["Id"]] = dict(zip(("interval_ms", "lasts_ms", "limit"), (held[s] for s in want)))
    if set(out) != set(SKILLS):
        raise ValueError(f"not in the client: {sorted(set(SKILLS) - set(out))}")
    return dict(sorted(out.items()))


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {"schema": SCHEMA, "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                                          "files": raw["files"], "bundles": raw["bundles"]}, "skills": project(raw["tables"])}


def load(snapshot, snapshot_hash):
    if not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != snapshot_hash:
        raise ValueError("invalid or stale repeats snapshot")
    return snapshot["skills"]
