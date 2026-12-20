"""Monster varieties, types and resistance rows from the client: life and damage multiplier, attack time, resistances.

Read as the client stores them (Data/Balance/MonsterVarieties, MonsterTypes and MonsterResistances .datc64, pinned schema).
A variety carries `LifeMultiplier` and `DamageMultiplier` (percent of the level row of `catalog.monster_stats`) and `AttackSpeed`.
The files read here do not describe `AttackSpeed`; it reads as milliseconds per attack (1500 on most rows, 1000 on rows whose
`DamageMultiplier` is 67, about 1000/1500). A type links to resistance rows: five tier columns per element, whose meaning is
not stated (a major resistance falls 75, 60, 50, 30, 0 over the columns), so the tier is a declared input. Eight cells (the fourth
and fifth column of the Minor and Major resistance rows of each element) hold four values; the first is read, equal to the scalar
rows' fourth column (15 and 30), the other three are kept in the snapshot and not read. Variety display names are not kept.
Rarity life scaling tables (`MagicMonsterLifeScalingPerLevel`, `RareMonsterLifeScalingPerLevel`) are in the pinned schema but not in
the installed client, so no rarity multiplier is read. See docs/specs/workloads.md.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.monster_varieties/1"
ELEMENTS = ("Fire", "Cold", "Lightning", "Chaos")
TIERS = 5
TABLES = (
    ("MonsterVarieties", ("Id", "MonsterType", "LifeMultiplier", "DamageMultiplier", "AttackSpeed", "BossHealthBar")),
    ("MonsterTypes", ("Id", "Armour", "Evasion", "MonsterResistances")),
    ("MonsterResistances", ("Id",) + tuple(f"{e}{i}" for e in ELEMENTS for i in range(1, TIERS + 1))),
)


def _one(v):
    return v[0] if isinstance(v, list) and len(v) == 1 else v


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    t = raw["tables"]
    types = [{"id": r["Id"], "armour": r["Armour"], "evasion": r["Evasion"], "resistances": list(r["MonsterResistances"])}
             for r in t["MonsterTypes"]]
    resistances = [{"id": r["Id"], **{e.lower(): [_one(r[f"{e}{i}"]) for i in range(1, TIERS + 1)] for e in ELEMENTS}}
                   for r in t["MonsterResistances"]]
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
    resistances: tuple  # dicts: id, fire, cold, lightning, chaos (five tier values each)

    def variety(self, index, id):
        """The variety at `index`, refused when its id differs (a stale pin)."""
        if type(index) is not int or not 0 <= index < len(self.varieties) or self.varieties[index].id != id:
            raise ValueError(f"monster variety {index} is not {id!r} in this snapshot")
        return self.varieties[index]

    def resistances_of(self, variety, tier):
        """{element: percent} of a variety's type at a tier column (1 to 5). Several rows of one element add (model choice)."""
        if type(tier) is not int or not 1 <= tier <= TIERS:
            raise ValueError(f"resistance tier is 1 to {TIERS}")
        first = lambda v: v if type(v) is int else v[0]  # noqa: E731
        out = {e.lower(): 0 for e in ELEMENTS}
        for row in self.types[variety.type]["resistances"]:
            for e in out:
                out[e] += first(self.resistances[row][e][tier - 1])
        return {e: v for e, v in out.items()}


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
    for r in res:
        if any(len(r[e.lower()]) != TIERS or any(not (type(v) is int or (type(v) is list and v and all(type(x) is int for x in v)))
                                                   for v in r[e.lower()]) for e in ELEMENTS):
            raise ValueError("monster resistances: invalid row")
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
