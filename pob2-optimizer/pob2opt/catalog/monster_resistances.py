"""The MonsterResistances rows of the client and the one reader of a cell, for enemies and minions (#330, #388).

A row holds per element four pairs of lists: values, and the levels they belong to. The pinned schema names the first five columns that differ
from a constant Fire1 to Fire5: Fire1 to Fire4 are the four value lists and Fire5 is the list of levels of Fire4 (`COLUMNS`). The other three
level lists hold 0 only, on every row (`scripts/monster_resistance_tiers.py`).

Choices, not client facts (no function of the client reads a cell, only the loader 0x2990da0 names the table):

* The four pairs are the rarities in the client's own order, Normal, Magic, Rare, Unique: the order of its `Rarity` table and of the stat
  `monster_rarity` (0 to 3), which picks one of four in 0x2820b10. As a check only: Path of Building names the columns the same way.
* Between two levels of a list the value is on the straight line between them (`BETWEEN`): minor and major resistances hold the same value at
  levels 0 and 45, which would say nothing if a value held until the next level. "step" is the other reading. Above the last level it is
  the last value. Only the unique lists have more than one level.
* Several rows of one element add; the sum is rounded to a whole percent, half away from zero.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import floor

ELEMENTS = ("Fire", "Cold", "Lightning", "Chaos")
RARITIES = ("normal", "magic", "rare", "unique")
COLUMNS = (*RARITIES, "unique_levels")  # what the columns 1 to 5 of an element hold
TABLE = ("MonsterResistances", ("Id",) + tuple(f"{e}{i}" for e in ELEMENTS for i in range(1, len(COLUMNS) + 1)))
BETWEEN = ("linear", "step")


@dataclass(frozen=True)
class Cell:
    """One element of one row: ((value, ...), (level, ...)) per rarity."""

    values: tuple
    levels: tuple

    def at(self, rarity, level, between=BETWEEN[0]):
        """The percent, unrounded, for a monster of `rarity` (a name of `RARITIES`) and `level`."""
        if rarity not in RARITIES:
            raise ValueError("rarity is one of " + ", ".join(RARITIES))
        if between not in BETWEEN:
            raise ValueError("between is one of " + ", ".join(BETWEEN))
        if type(level) is not int or level < 0:
            raise ValueError("level is a whole number of at least 0")
        k = RARITIES.index(rarity)
        values, levels = self.values[k], self.levels[k]
        i = max((n for n, x in enumerate(levels) if x <= level), default=0)
        if between == "step" or i + 1 == len(levels):
            return values[i]
        return values[i] + Fraction((values[i + 1] - values[i]) * (level - levels[i]), levels[i + 1] - levels[i])


def _list(v):
    return tuple(v) if isinstance(v, (list, tuple)) else (v,)


def cell(columns):
    """The `Cell` of the five columns of an element (`COLUMNS`), as a snapshot holds them: a number, or a list of numbers."""
    if len(columns) != len(COLUMNS) or any(type(x) is not int for v in columns for x in _list(v)) or any(not _list(v) for v in columns):
        raise ValueError("monster resistances: invalid row")
    *values, unique = map(_list, columns)
    levels = ((0,),) * (len(RARITIES) - 1) + (unique,)
    if any(len(v) != len(x) for v, x in zip(values, levels)) or unique[0] != 0 or list(unique) != sorted(set(unique)):
        raise ValueError("monster resistances: a value without a level of its own")
    return Cell(tuple(values), levels)


def snapshot_row(row):
    """A client row for a snapshot: {"id", element: its five columns}, a list of one as the number."""
    one = lambda v: v[0] if isinstance(v, list) and len(v) == 1 else v  # noqa: E731
    return {"id": row["Id"], **{e.lower(): [one(row[f"{e}{i}"]) for i in range(1, len(COLUMNS) + 1)] for e in ELEMENTS}}


def cells(rows):
    """((element, (`Cell` of each row that has some of it, ...)), ...) of the snapshot rows of a monster type."""
    found = [(e.lower(), [cell(r[e.lower()]) for r in rows]) for e in ELEMENTS]
    return tuple((e, tuple(c for c in row if any(x for v in c.values for x in v))) for e, row in found)


def percent(row, rarity, level, between=BETWEEN[0]):
    """The whole percent of the `Cell`s of one element for a monster of `rarity` and `level`."""
    x = sum(c.at(rarity, level, between) for c in row)
    return floor(abs(x) + Fraction(1, 2)) * (1 if x >= 0 else -1)
