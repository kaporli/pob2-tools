"""Monster stats per level from the client (`DefaultMonsterStats`): damage, accuracy, evasion, armour, life.

The table is read as the client stores it (Data/Balance/DefaultMonsterStats.datc64, pinned schema). Nothing here reads
Path of Building. The caps and the critical damage bonus of monsters are in `catalog.client_constants` (Monster.ot).
See docs/specs/client-score.md.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.monster_stats/1"
TABLE = ("DefaultMonsterStats", ("DisplayLevel", "Damage", "Evasion", "Accuracy", "Armour", "MonsterLife",
                                 "MoreElementalDamage", "MoreChaosDamage", "Difficulty"))


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), (TABLE,))
    rows = raw["tables"]["DefaultMonsterStats"]
    levels = [int(r["DisplayLevel"]) for r in rows]
    if levels != list(range(1, len(levels) + 1)):
        raise ValueError("DefaultMonsterStats: levels are not 1..n")
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "levels": [{"level": int(r["DisplayLevel"]), "damage": r["Damage"], "evasion": r["Evasion"],
                        "accuracy": r["Accuracy"], "armour": r["Armour"], "life": r["MonsterLife"],
                        "more_elemental_damage": r["MoreElementalDamage"], "more_chaos_damage": r["MoreChaosDamage"],
                        "difficulty": r["Difficulty"]} for r in rows]}


@dataclass(frozen=True)
class MonsterLevel:
    level: int
    damage: Fraction  # the client's f32 damage, kept to four places
    evasion: int
    accuracy: int
    armour: int
    life: int
    more_elemental_damage: int  # percent, stored by the client, not applied by any preset
    more_chaos_damage: int
    difficulty: int


def load(snapshot, digest):
    """{level: MonsterLevel} of a snapshot whose hash is `digest`."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale monster stats snapshot")
    out = {}
    for r in snapshot["levels"]:
        ints = {k: r[k] for k in ("level", "evasion", "accuracy", "armour", "life", "more_elemental_damage",
                                  "more_chaos_damage", "difficulty")}
        if any(type(v) is not int or v < 0 for v in ints.values()) or isinstance(r["damage"], bool) or not isinstance(r["damage"], (int, float)) or r["damage"] <= 0:
            raise ValueError("monster stats: invalid row")
        if r["level"] in out:
            raise ValueError("monster stats: duplicate level")
        out[r["level"]] = MonsterLevel(damage=Fraction(str(round(r["damage"], 4))), **ints)
    if sorted(out) != list(range(1, len(out) + 1)):
        raise ValueError("monster stats: levels are not 1..n")
    return out


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        import json
        args.out.write_text(json.dumps(snapshot), encoding="utf-8")
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
