"""Import worn flasks and charms into `combat.flasks.Item`s (#332). Development tool, not engine code.

Two inputs:
  character json   the account API export: equipment rows with `inventoryId == "Flask"` (flasks and charms alike) carry the base type
                   name and, per mod group, client mod ids with their stat values (the same shape `chayula_import` reads).
  build xml        a build file's `<Item>` texts and the `<Slot name="Flask N" / "Charm N" itemId=...>` entries. Each explicit line is
                   matched to a flask-domain client mod by its stat reading (`p09_seed_import.Client.match_line`).
The base is a `catalog.flasks` row (by id or name). The base's own implicit mods (a charm's use trigger) are added by
`combat.flasks.from_mods`. Every line that is not mapped is listed with its reason; nothing is rounded to make a line fit.

Usage (PYTHONPATH="pob2-optimizer;scripts"): python scripts/flask_import.py --character FILE.json | --xml FILE.xml --snapshot flasks.json
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "scripts")]

from pob2opt.catalog import flasks as catalog  # noqa: E402
from pob2opt.combat import flasks as model  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

GROUPS = ("explicit", "crafted", "fractured", "desecrated", "enchant")
SLOT = re.compile(r"^(Flask|Charm) \d+$")
TAGS = re.compile(r"\[(?:[^\]|]*\|)?([^\]]*)\]")


def _result(index, base, mods, unmapped, name=None):
    item = model.from_mods(index, base, mods)
    return {"name": name or index.base(base)["name"], "base": index.base(base)["id"], "item": item, "mods": mods,
            "unmapped": unmapped}


def from_character(char, index):
    """[{name, base, item, mods, unmapped}] for the flask and charm rows of an account API character export."""
    out = []
    for eq in char.get("equipment", ()):
        if eq.get("inventoryId") != "Flask":
            continue
        unmapped, mods = [], []
        try:
            base = index.base(eq["baseType"])["id"]
        except ValueError as exc:
            out.append({"name": eq.get("baseType"), "base": None, "item": None, "mods": [], "unmapped": [{"reason": str(exc)}]})
            continue
        implicit = set(index.base(base)["implicit_mods"])
        for group in GROUPS:
            for m in eq.get("mods", {}).get(group, ()):
                entry = index.mods.get(m["id"])
                if entry is None:
                    unmapped.append({"mod": m["id"], "reason": "not a flask-domain client mod"})
                    continue
                stats = m.get("stats", {})
                if set(stats) != {s for s, _ in entry["stats"]}:
                    unmapped.append({"mod": m["id"], "reason": "the export's stat ids differ from the client mod's"})
                    continue
                if m["id"] not in implicit:
                    mods.append((m["id"], [stats[s] for s, _ in entry["stats"]]))
        out.append(_result(index, base, mods, unmapped, eq.get("typeLine") or eq.get("name")))
    return out


def map_lines(index, base, lines, match_line):
    """([(mod id, [values])], [{line, reason}]): each explicit line to the flask mod that reads it.

    match_line(text) -> [{stat id: value}] readings of a line (the client stat descriptions). A mod is taken when its stat ids hold a
    reading and each value is in the mod's range; the lowest level mod that fits is taken (a tier is not told by a value)."""
    mods, unmapped, used = [], [], set()
    implicit = set(index.base(base)["implicit_mods"])
    for line in lines:
        found = None
        for reading in match_line(line):
            fits = [m for m in index.mods.values() if m["id"] not in implicit and m["id"] not in used
                    and set(reading) <= {s for s, _ in m["stats"]}
                    and all(min(r) <= reading[s] <= max(r) for s, r in m["stats"] if s in reading)]
            if fits:
                found = (min(fits, key=lambda m: (m["level"], m["id"])), reading)
                break
        if found is None:
            unmapped.append({"line": line, "reason": "no flask-domain client mod reads this line"})
            continue
        mod, reading = found
        used.add(mod["id"])
        mods.append((mod["id"], [reading.get(s, rng[0]) for s, rng in mod["stats"]]))
    return mods, unmapped


def from_xml(text, index, match_line):
    """Flask and charm rows of a build file. Items worn in a `Flask N` or `Charm N` slot only."""
    root = ET.fromstring(text)
    items = {i.get("id"): (i.text or "").strip() for i in root.iter("Item")}
    out = []
    for slot in root.iter("Slot"):
        name = slot.get("name", "")
        if not SLOT.match(name) or slot.get("itemId") in (None, "0"):
            continue
        lines = [ln for ln in items.get(slot.get("itemId"), "").split("\n")]
        if len(lines) < 3:
            out.append({"slot": name, "base": None, "item": None, "mods": [], "unmapped": [{"reason": "item text too short"}]})
            continue
        base_line = lines[2]
        try:
            base = index.base(base_line)["id"]
        except ValueError as exc:
            out.append({"slot": name, "base": None, "item": None, "mods": [], "unmapped": [{"reason": str(exc)}]})
            continue
        n_impl = next((int(ln.split(":")[1]) for ln in lines if ln.startswith("Implicits:")), 0)
        start = next((i + 1 for i, ln in enumerate(lines) if ln.startswith("Implicits:")), 3)
        body = [re.sub(r"^(\{[^}]*\})+", "", ln) for ln in lines[start + n_impl:]]
        body = [TAGS.sub(r"\1", ln) for ln in body if ln.strip()]
        mods, unmapped = map_lines(index, base, body, match_line)
        row = _result(index, base, mods, unmapped, lines[1])
        row["slot"] = name
        out.append(row)
    return out


def _index(path):
    snap = json.loads(Path(path).read_text(encoding="utf-8"))
    return catalog.load(snap, content_hash(snap))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", required=True, help="catalog.flasks/1 snapshot (flasks.json)")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--character")
    src.add_argument("--xml")
    ap.add_argument("--install", type=Path)
    ap.add_argument("--tools", type=Path)
    args = ap.parse_args(argv)
    index = _index(args.snapshot)
    if args.character:
        rows = from_character(json.loads(Path(args.character).read_text(encoding="utf-8")), index)
    else:
        from p09_seed_import import Client
        client = Client(args.install, args.tools)
        rows = from_xml(Path(args.xml).read_text(encoding="utf-8"), index, client.match_line)
    print(json.dumps([{k: v for k, v in r.items() if k != "item"} for r in rows], indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
