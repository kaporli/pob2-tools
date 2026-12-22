"""Armour and evasion of a monster as the client calculates them (#388), `PathOfExileSteam.exe` build 27491293 (static reading).

Functions 0x282b440 (armour) and 0x282b0f0 (evasion), for a monster with `uses_default_monster_stats` that is no trap object:

    b = trunc(level x Incremental + Base), k = trunc(ratio x RatioMultiplier), g = trunc(powf(1 + Improvement / 100, level) x 100)
    rating = trunc(g x (trunc(k x b / 100) + b) / 100)

The constants are `GameConstants` rows. The ratio is the monster type's (`MonsterTypes.Armour`, `Evasion`), written to `monster_base_str_ratio` and
`monster_base_dex_ratio` by 0x21f4d20: it is added to the base, 50 armour gives x2.5. The armour and evasion columns of
`DefaultMonsterStats` are close to ratio 0, not equal (level 82: 5356 and 938 against 5375 and 941).
The power is a 32 bit float. No level from 1 to 100 comes close enough to a whole number for its rounding to matter.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from fractions import Fraction

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.monster_scaling/1"
TABLE = ("GameConstants", ("Id", "Value", "Divisor"))
ROWS = {"armour": ("MonsterArmourBase", "MonsterArmourIncremental", "MonsterArmourStrengthRatioMultiplier", "MonsterArmourImprovement"),
        "evasion": ("MonsterEvasionBase", "MonsterEvasionIncremental", "MonsterEvasionDexterityRatioMultiplier", "MonsterEvasionImprovement")}


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), (TABLE,))
    rows = {r["Id"]: [r["Value"], r["Divisor"]] for r in raw["tables"]["GameConstants"]}
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest, "files": raw["files"], "bundles": raw["bundles"]},
            "constants": {i: rows[i] for ids in ROWS.values() for i in ids}}


@dataclass(frozen=True)
class Scaling:
    armour: tuple   # base, incremental, ratio multiplier, improvement
    evasion: tuple


def load(snapshot, digest):
    """The `Scaling` of a snapshot whose hash is `digest`."""
    if not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest:
        raise ValueError("invalid or stale monster scaling snapshot")
    rows = snapshot.get("constants", {})
    out = {}
    for name, ids in ROWS.items():
        pairs = [rows.get(i) for i in ids]
        if any(not isinstance(p, (list, tuple)) or len(p) != 2 or any(type(v) is not int or v < 0 for v in p) or not p[1] for p in pairs):
            raise ValueError(f"monster scaling: invalid {name} constants")
        out[name] = tuple(Fraction(v, d) for v, d in pairs)
    return Scaling(**out)


def _f32(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def rating(scaling, name, level, ratio=0):
    """The armour or evasion (`name`) of a monster of `level` whose type has `ratio` percent."""
    if name not in ROWS:
        raise ValueError("name is armour or evasion")
    if type(level) is not int or not 1 <= level <= 100 or type(ratio) is not int or ratio < 0:
        raise ValueError("monster scaling: level 1..100 and a nonnegative whole ratio")
    base, incremental, multiplier, improvement = getattr(scaling, name)
    b, k = int(level * incremental + base), int(ratio * multiplier)
    g = int(_f32(_f32(_f32(_f32(float(improvement)) / 100 + 1) ** level) * 100))
    return g * (k * b // 100 + b) // 100


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
