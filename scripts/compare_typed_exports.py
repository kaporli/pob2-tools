"""Compare a typed-export snapshot against literal PoB Lua data (upstream 2e216b1)."""
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

from pob2opt.catalog.implicits import weapon_ranges

SKILL_FILES = ("act_str", "act_int", "act_dex")
BASE_FILES = ("mace", "axe", "staff", "bow", "flail", "dagger", "crossbow")
SUPPORT_FILES = ("sup_int", "sup_str", "sup_dex")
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


def support_values(block: str):
    """First stat set of a support: constantStats, stats ids and per-level positional values."""
    body = dict(_set_bodies(block)).get("1")
    if body is None:
        return None
    const = {}
    cs = re.search(r"^\t\t\tconstantStats = \{\n(.*?)^\t\t\t\},$", body, _M)
    for stat, value in re.findall(r'\{ "([^"]+)", (-?\d+(?:\.\d+)?) \},', cs.group(1) if cs else ""):
        const.setdefault(stat, []).append(Decimal(value))
    st = re.search(r"^\t\t\tstats = \{\n(.*?)^\t\t\t\},$", body, _M)
    stats = re.findall(r'"([^"]+)",', st.group(1) if st else "")
    lv = re.search(r"^\t\t\tlevels = \{\n(.*?)^\t\t\t\},$", body, _M)
    levels = {}
    for level, line in re.findall(r"^\t\t\t\t\[(\d+)\] = \{(.*)\},$", lv.group(1) if lv else "", re.M):
        lead = re.match(r"\s*((?:-?\d+(?:\.\d+)?,\s*)*)", line).group(1)
        levels[int(level)] = [Decimal(x) for x in re.findall(r"-?\d+(?:\.\d+)?", lead)]
    return const, stats, levels


def _mod_value(found, stat, level):
    """PoB value of a stat at a level: a constant, else the positional level value, else None."""
    const, stats, levels = found
    if len(const.get(stat, ())) == 1 and stat not in stats:
        return const[stat][0]
    if stats.count(stat) == 1 and stat not in const and level in levels:
        at = stats.index(stat)
        return levels[level][at] if at < len(levels[level]) else None
    return None


def _supports(texts, rows, out):
    c = out["supports"]
    for row in rows:
        eid = _str(row["effect_id"], "effect_id")
        blocks = _blocks(texts, tuple(n for n in SUPPORT_FILES if n in texts), "skills", eid)
        if len(blocks) != 1:
            c["ambiguous" if blocks else "missing"] += 1
            continue
        if "mods" in row:  # v2 entry: every mod must be found and equal
            found = support_values(blocks[0])
            want = [(m["stat"], _int(m["value"], "value")) for m in row["mods"]]
            got = [found and _mod_value(found, stat, _int(row["level"], "level")) for stat, _ in want]
            if any(g is None for g in got):
                c["missing"] += 1
                continue
            c["comparable"] += 1
            c["mismatched"] += any(g != v for g, (_, v) in zip(got, want))
            continue
        stat, pct = _str(row["stat_id"], "stat_id"), _int(row["percent"], "percent")
        cs = re.search(r"^\t\t\tconstantStats = \{\n(.*?)^\t\t\t\},$", blocks[0], _M)
        lit = cs and re.search(rf'\{{ "{re.escape(stat)}", (-?\d+(?:\.\d+)?) \}},', cs.group(1))
        if not lit:
            c["missing"] += 1
            continue
        c["comparable"] += 1
        c["mismatched"] += Decimal(lit.group(1)) != pct


def _set_bodies(block: str):
    sets = re.search(r"^\tstatSets = \{\n(.*?)^\t\},?$", block, _M)
    return re.findall(r"^\t\t\[(\d+)\] = \{\n(.*?)^\t\t\},$", sets.group(1) if sets else "", _M)


def set_labels(block: str) -> Dict[int, Any]:
    """Per statSets index, the set's label text or None when it has none."""
    out = {}
    for index, body in _set_bodies(block):
        m = re.search(r'^\t\t\tlabel = "(.*)",$', body, re.M)
        out[int(index)] = m.group(1) if m else None
    return out


def set_multipliers(block: str) -> Dict[int, Dict[int, Any]]:
    """Per statSets index and level, the exported baseMultiplier (Decimal) or None when absent."""
    out: Dict[int, Dict[int, Any]] = {}
    for index, body in _set_bodies(block):
        levels = re.search(r"^\t\t\tlevels = \{\n(.*?)^\t\t\t\},$", body, _M)
        rows = {}
        for level, line in re.findall(r"^\t\t\t\t\[(\d+)\] = \{(.*)\},$", levels.group(1) if levels else "", re.M):
            m = re.search(r"\bbaseMultiplier = (-?\d+(?:\.\d+)?),", line)
            rows[int(level)] = Decimal(m.group(1)) if m else None
        out[int(index)] = rows
    return out


def _sets(texts, rows, out):
    c, cache = out["sets"], {}
    # Client parts of one effect that share a label cannot be told apart in PoB either.
    mine = Counter((r["effect_id"], r["level"], r["label"]) for r in rows)
    c["unresolved"] = 0
    for row in rows:
        eid, level = _str(row["effect_id"], "effect_id"), _int(row["level"], "level")
        want, label = row["multiplier_bp"], row["label"]
        _int(row["part"], "part")
        # Only ok parts carry a claim. PoB's set order is its own, so match by label.
        if row["status"] != "ok":
            c["unresolved"] += 1
            continue
        _int(want, "multiplier_bp")
        if eid not in cache:
            blocks = _blocks(texts, SKILL_FILES, "skills", eid)
            cache[eid] = ((set_labels(blocks[0]), set_multipliers(blocks[0]))
                          if len(blocks) == 1 else len(blocks))
        found = cache[eid]
        if isinstance(found, int):
            c["ambiguous" if found else "missing"] += 1
            continue
        labels, multipliers = found
        if label is None or label == "Hidden":
            c["ambiguous"] += 1
            continue
        same = [i for i, text in labels.items() if text == label]
        if len(same) != 1 or mine[eid, level, label] != 1:
            c["ambiguous" if same else "missing"] += 1
            continue
        levels = multipliers[same[0]]
        if level not in levels:
            c["missing"] += 1
            continue
        c["comparable"] += 1
        # Absent baseMultiplier means no multiplier (10000 bp).
        c["mismatched"] += (Decimal(10000) if levels[level] is None else levels[level] * 10000) != want


def compare(root: Path, snapshot: dict) -> Dict[str, Any]:
    texts = {n: _read(root / f"{n}.lua") for n in SKILL_FILES + BASE_FILES + SUPPORT_FILES}
    out: Dict[str, Any] = {k: _counts() for k in ("offsets", "weapons", "supports")}
    _offsets(texts, snapshot["offsets"], out)
    _weapons(texts, snapshot, out)
    _supports(texts, snapshot["supports"], out)
    if "parts" in snapshot:
        out["sets"] = _counts()
        _sets(texts, snapshot["parts"], out)
    return out
