"""Compare a typed-export snapshot against literal PoB Lua data (upstream 2e216b1)."""
import re
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

from pob2opt.catalog.implicits import weapon_ranges

SKILL_FILES = ("act_str", "act_int", "act_dex")
BASE_FILES = ("mace", "axe", "staff", "bow", "flail", "dagger", "crossbow")
_M = re.M | re.S


def _int(value: Any, name: str) -> int:
    if type(value) is not int:
        raise TypeError(f"{name} must be an exact int")
    return value


def _str(value: Any, name: str) -> str:
    if type(value) is not str or not value:
        raise TypeError(f"{name} must be a non-empty str")
    return value


def _blocks(texts: Dict[str, str], names: tuple, prefix: str, ident: str) -> List[str]:
    return [block for n in names for block in texts[n].get((prefix, ident), ())]


def _read(path):
    blocks = {}
    pattern = r'^(skills|itemBases)\["([^"]+)"\] = \{\n(.*?)^\}$'
    for prefix, key, body in re.findall(pattern, path.read_text(encoding="utf-8-sig"), _M):
        blocks.setdefault((prefix, key), []).append(body)
    return blocks


def _counts() -> Dict[str, int]:
    return {"comparable": 0, "missing": 0, "ambiguous": 0, "mismatched": 0}


def _offsets(texts, rows, out):
    c, out["nonzero_timings"] = out["offsets"], 0
    for row in rows:
        eid, level = _str(row["effect_id"], "effect_id"), _int(row["level"], "level")
        want = _int(row["offset_ms"], "offset_ms")
        blocks = _blocks(texts, SKILL_FILES, "skills", eid)
        if len(blocks) != 1:
            c["ambiguous" if blocks else "missing"] += 1
            continue
        lv = re.search(r"^\tlevels = \{\n(.*?)^\t\},$", blocks[0], _M)
        line = lv and re.search(rf"^\t\t\[{level}\] = \{{(.*)\}},$", lv.group(1), re.M)
        if not line or len(re.findall(rf"^\t\t\[{level}\] = ", lv.group(1), re.M)) != 1:
            c["missing"] += 1
            continue
        t = re.search(r"\badditionalAttackTime = (-?\d+(?:\.\d+)?),", line.group(1))
        if not t and "additionalAttackTime" in line.group(1):
            c["ambiguous"] += 1
            continue
        ms = (Decimal(t.group(1)) if t else Decimal(0)) * 1000
        c["comparable"] += 1
        out["nonzero_timings"] += ms != 0
        c["mismatched"] += ms != want


def _weapons(texts, snap, out):
    c, by_row = out["weapons"], {r["mod_row"]: r for r in snap["implicits"]}
    out["unsupported"] = 0
    for w in snap["weapons"]:
        if not w["implicit_rows"]:
            continue
        bid = _str(w["base_id"], "base_id")
        try:
            ranges = weapon_ranges(w, by_row)
        except ValueError:
            out["unsupported"] += 1
            continue
        blocks = _blocks(texts, BASE_FILES, "itemBases", bid)
        if len(blocks) != 1:
            c["ambiguous" if blocks else "missing"] += 1
            continue
        wl = re.search(r"^\tweapon = \{(.*)\},$", blocks[0], re.M)
        pairs = re.findall(r"(\w+) = (-?\d+(?:\.\d+)?)", wl.group(1)) if wl else []
        lua = dict(pairs)
        if len(lua) != len(pairs):
            # PoB bases.lua writes a key twice when a type is both converted and added.
            c["ambiguous"] += 1
            continue
        names = [(t + "Min", t + "Max") for t in ("Physical", "Cold", "Lightning", "Fire", "Chaos")]
        if not lua:
            c["missing"] += 1
            continue
        for a, b in names:
            if a not in lua and b not in lua:
                lua[a] = lua[b] = "0"
        if not all(a in lua and b in lua for a, b in names):
            c["missing"] += 1
            continue
        c["comparable"] += 1
        got = [(Decimal(lua[a]), Decimal(lua[b])) for a, b in names]
        c["mismatched"] += got != [ranges.get(a[:-3].lower(), (0, 0)) for a, _ in names]


def _supports(texts, rows, out):
    c = out["supports"]
    for row in rows:
        eid, stat = _str(row["effect_id"], "effect_id"), _str(row["stat_id"], "stat_id")
        pct = _int(row["percent"], "percent")
        blocks = _blocks(texts, ("sup_int",), "skills", eid)
        if len(blocks) != 1:
            c["ambiguous" if blocks else "missing"] += 1
            continue
        cs = re.search(r"^\t\t\tconstantStats = \{\n(.*?)^\t\t\t\},$", blocks[0], _M)
        lit = cs and re.search(rf'\{{ "{re.escape(stat)}", (-?\d+(?:\.\d+)?) \}},', cs.group(1))
        if not lit:
            c["missing"] += 1
            continue
        c["comparable"] += 1
        c["mismatched"] += Decimal(lit.group(1)) != pct


def compare(root: Path, snapshot: dict) -> Dict[str, Any]:
    texts = {n: _read(root / f"{n}.lua") for n in SKILL_FILES + BASE_FILES + ("sup_int",)}
    out: Dict[str, Any] = {k: _counts() for k in ("offsets", "weapons", "supports")}
    _offsets(texts, snapshot["offsets"], out)
    _weapons(texts, snapshot, out)
    _supports(texts, snapshot["supports"], out)
    return out
