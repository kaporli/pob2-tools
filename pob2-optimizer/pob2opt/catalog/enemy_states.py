"""Base effects of enemy states that the client holds as game constants (coverage round 3).

`GameConstants` (Data/Balance) has `SunderedArmourIncreasedPhysicalDamageTaken`: the increased physical damage an enemy with fully
broken armour takes, in percent. The other enemy states a build can inflict (Exposure, Intimidate, Withered) have no base value in
the client tables the engine reads: the exposure magnitude is a stat of the skill that applies it, and `BuffDefinitions` lists the
stats of Intimidated and Withered without values. Those are not modeled.
"""
from __future__ import annotations

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.enemy_states/1"
FULLY_BROKEN_ARMOUR = "Fully Broken Armour"
CONSTANTS = {"fully_broken_armour_physical_taken_pct": "SunderedArmourIncreasedPhysicalDamageTaken"}


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, tables=[("GameConstants", ["Id", "Value", "Divisor"])])
    rows = {r["Id"]: r for r in raw["tables"]["GameConstants"]}
    out = {}
    for key, name in CONSTANTS.items():
        row = rows[name]
        if row["Divisor"] != 1:
            raise ValueError(f"{name}: divisor {row['Divisor']} is not read")
        out[key] = row["Value"]
    return {"schema": SCHEMA, "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                                          "files": raw["files"], "bundles": raw["bundles"]}, "constants": out}


def load(snapshot, digest):
    """{key: percent} of a captured snapshot; a changed or hand-edited snapshot is refused."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or not isinstance(snapshot.get("constants"), dict)
            or set(snapshot["constants"]) != set(CONSTANTS) or content_hash(snapshot) != digest
            or not all(type(v) is int and v >= 0 for v in snapshot["constants"].values())):
        raise ValueError("invalid or stale enemy states snapshot")
    return dict(snapshot["constants"])
