"""Monster varieties, types and resistance rows from the client: life and damage multiplier, attack time, resistances.

Read as the client stores them (Data/Balance/MonsterVarieties, MonsterTypes and MonsterResistances .datc64, pinned schema).
A variety carries `LifeMultiplier` and `DamageMultiplier` (percent of the level row of `catalog.monster_stats`) and `AttackSpeed`.
The files read here do not describe `AttackSpeed`; it reads as milliseconds per attack (1500 on most rows, 1000 on rows whose
`DamageMultiplier` is 67, about 1000/1500). A type links to resistance rows, five columns per element: the values of the four
rarities and the levels of the unique values (`monster_resistances.COLUMNS`, which also reads them). Display names are not kept.
Rarity life scaling tables (`MagicMonsterLifeScalingPerLevel`, `RareMonsterLifeScalingPerLevel`) are in the pinned schema but not in
the installed client, so no rarity multiplier is read. See docs/specs/workloads.md.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..chayula.client import read_files
from ..domain.identity import content_hash
from . import monster_resistances

SCHEMA = "catalog.monster_varieties/1"
TABLES = (
    ("MonsterVarieties", ("Id", "MonsterType", "LifeMultiplier", "DamageMultiplier", "AttackSpeed", "BossHealthBar")),
    ("MonsterTypes", ("Id", "Armour", "Evasion", "MonsterResistances")),
    monster_resistances.TABLE,
)


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    t = raw["tables"]
    types = [{"id": r["Id"], "armour": r["Armour"], "evasion": r["Evasion"], "resistances": list(r["MonsterResistances"])}
             for r in t["MonsterTypes"]]
    resistances = [monster_resistances.snapshot_row(r) for r in t["MonsterResistances"]]
    varieties = [[r["Id"], r["MonsterType"], r["LifeMultiplier"], r["DamageMultiplier"], r["AttackSpeed"], bool(r["BossHealthBar"])]
                 for r in t["MonsterVarieties"]]
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                        "bundles": raw["bundles"]},
            "variety_columns": ["id", "type", "life_multiplier", "damage_multiplier", "attack_speed", "boss_health_bar"],
            "varieties": varieties, "types": types, "resistances": resistances}


@dataclass(frozen=True)
class Variety:
    index: int
    id: str
    type: int
    life_multiplier: int  # percent of the level row's life
    damage_multiplier: int  # percent of the level row's damage
    attack_speed: int  # read as milliseconds per attack (not described by the files read)
    boss: bool


@dataclass(frozen=True)
class Tables:
    varieties: tuple
    types: tuple  # dicts: id, armour, evasion, resistances (resistance row indices)
    resistances: tuple  # dicts: id, fire, cold, lightning, chaos (`monster_resistances.COLUMNS` each)

    def variety(self, index, id):
        """The variety at `index`, refused when its id differs (a stale pin)."""
        if type(index) is not int or not 0 <= index < len(self.varieties) or self.varieties[index].id != id:
            raise ValueError(f"monster variety {index} is not {id!r} in this snapshot")
        return self.varieties[index]

    def resistances_of(self, variety, rarity, level, between=monster_resistances.BETWEEN[0]):
        """{element: percent} of a variety's type for a monster of `rarity` and `level` (`monster_resistances.percent`)."""
        cells = monster_resistances.cells([self.resistances[row] for row in self.types[variety.type]["resistances"]])
        return {e: monster_resistances.percent(row, rarity, level, between) for e, row in cells}


def load(snapshot, digest):
    """Tables of a snapshot whose hash is `digest`."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale monster varieties snapshot")
    types, res = tuple(snapshot["types"]), tuple(snapshot["resistances"])
    out = []
    for i, r in enumerate(snapshot["varieties"]):
        id, ty, life, dmg, speed, boss = r
        if (type(id) is not str or any(type(v) is not int or v < 0 for v in (ty, life, dmg, speed)) or type(boss) is not bool
                or ty >= len(types)):
            raise ValueError("monster varieties: invalid row")
        out.append(Variety(i, id, ty, life, dmg, speed, boss))
    for t in types:
        if any(type(x) is not int or not 0 <= x < len(res) for x in t["resistances"]):
            raise ValueError("monster types: invalid resistance row")
    monster_resistances.cells(res)  # refuses an invalid row
    return Tables(tuple(out), types, res)


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snapshot, separators=(",", ":")), encoding="utf-8", newline="\n")
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
