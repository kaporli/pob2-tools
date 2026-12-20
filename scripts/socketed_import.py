"""Socketed runes and soul cores of an imported item, as the `soul_cores` the scorer reads (#321). Development tool.

Reads a PoB item text (`Sockets: S S`, `Rune: <name>` lines) or a GGG character item (`socketedItems[].baseType`, `sockets`)
and maps each name to the client base item id of a `catalog.socketables/1` snapshot (names are unique there). A name with
no core is returned in `unresolved`, never guessed. `{rune}`-tagged lines (including `Bonded:`) are the display of the
cores, so `mod_lines` leaves them out of the mod matching (`p09_seed_import.map_item`); the scorer derives their stats from
`soul_cores` and the item class.

Usage: python scripts/socketed_import.py --snapshot full.json (--pob-xml build.xml | --ggg-json character.json)
       [--out socketed.json]. Prints {slot: {"soul_cores", "sockets", "unique", "corrupted", "extra_socket", "unresolved"}}.
The GGG path (`sockets[].type`, `frameType`, `corrupted`) follows the fields PoB's importer reads: no real character sample is in the repository (unverified).
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

GGG_SLOTS = {"Weapon": "Weapon 1", "Offhand": "Weapon 2", "Helm": "Helmet", "BodyArmour": "Body Armour", "Gloves": "Gloves",
             "Boots": "Boots", "Amulet": "Amulet", "Belt": "Belt", "Ring": "Ring 1", "Ring2": "Ring 2"}
JEWELS = ("Diamond", "Emerald", "Ruby", "Sapphire")  # GGG lists passive jewels among socketedItems
TAG = re.compile(r"^(\{[^}]*\})+")
UNIQUE_FRAME = 3  # GGG frameType of a unique item


def _fold(name):
    return " ".join(name.replace("ö", "o").split()).lower()


def core_ids(body):
    """{folded core name: base item id} of a snapshot (names are unique: checked at capture)."""
    return {_fold(c["name"]): k for k, c in body["cores"].items()}


def _resolve(names, body):
    ids, unresolved = [], []
    by_name = core_ids(body)
    for name in names:
        if _fold(name) in ("", "none"):
            continue
        if _fold(name) in by_name:
            ids.append(by_name[_fold(name)])
        else:
            unresolved.append(name)
    return ids, unresolved


def mod_lines(text):
    """[{"text", "tags"}] of an item text after its `Implicits:` line, without the `{rune}`-tagged lines."""
    lines = text.split("\n")
    start = next((n + 1 for n, ln in enumerate(lines) if ln.startswith("Implicits:")), len(lines))
    out = []
    for ln in lines[start:]:
        m = TAG.match(ln)
        tags = re.findall(r"\{([^}]*)\}", m[0]) if m else []
        if "rune" in tags:
            continue
        out.append({"text": ln[m.end():] if m else ln, "tags": tags})
    return out


def _extra_socket(body, names, sockets):
    """Whether the item has exactly one socket more than the client class maximum of its base (the importer's inference: the item's
    mods are not read here, so a `local_item_max_sockets_+` mod would also show as one)."""
    for name in names:
        ids = body.get("base_names", {}).get(name, [])
        if len(ids) == 1 and ids[0] in body["bases"]:
            return sockets == body["classes"][body["bases"][ids[0]]]["max_sockets"] + 1
    return False


def from_pob_item(text, body):
    """{"soul_cores", "sockets", "unique", "corrupted", "unresolved"} of one PoB item text."""
    sockets, names, unique, corrupted = 0, [], False, False
    for ln in text.split("\n"):
        ln = ln.strip()
        corrupted = corrupted or ln in ("Corrupted", "Twice Corrupted")
        key, _, val = ln.partition(":")
        if key == "Sockets":
            sockets = val.split().count("S")
        elif key == "Rune":
            names.append(val.strip())
        elif key == "Rarity":
            unique = val.strip().upper() == "UNIQUE"
    ids, unresolved = _resolve(names, body)
    head = [ln.strip() for ln in text.split("\n")[:3]]
    return {"soul_cores": ids, "sockets": sockets, "unique": unique, "corrupted": corrupted,
            "extra_socket": _extra_socket(body, head, sockets), "unresolved": unresolved}


def from_ggg_item(item, body):
    """{"slot", "soul_cores", "sockets", "unique", "unresolved", "base_id"} of one GGG character item."""
    socketed = [s for s in item.get("socketedItems", ()) if s.get("baseType") not in JEWELS]
    socketed.sort(key=lambda s: s.get("socket", 0))
    ids, unresolved = _resolve([s.get("baseType", "") for s in socketed], body)
    sockets = sum(1 for s in item.get("sockets", ()) if s.get("type") != "jewel")
    base = body.get("base_names", {}).get(item.get("baseType"), [])
    return {"slot": GGG_SLOTS.get(item.get("inventoryId")), "soul_cores": ids, "sockets": sockets,
            "unique": item.get("frameType") == UNIQUE_FRAME, "corrupted": bool(item.get("corrupted")),
            "extra_socket": _extra_socket(body, [item.get("baseType")], sockets), "unresolved": unresolved,
            "base_id": base[0] if len(base) == 1 else None}


def attach(item, socketed):
    """The scorer item (`{slot, base_id, mods}`) with `soul_cores`, and `sockets` / `unique` / `corrupted` when the source gives them."""
    out = dict(item)
    if socketed["soul_cores"]:
        out["soul_cores"] = list(socketed["soul_cores"])
        if socketed.get("sockets"):
            out["sockets"] = socketed["sockets"]
        for key in ("unique", "corrupted", "extra_socket"):
            if socketed.get(key):
                out[key] = True
    return out


def pob_xml_items(path):
    root = ET.parse(path).getroot()
    items = {int(i.get("id")): i.text or "" for i in root.iter("Item")}
    slots = {}
    for s in root.iter("Slot"):
        if s.get("itemId") and s.get("itemId") != "0":
            slots[s.get("name")] = items.get(int(s.get("itemId")), "")
    return slots


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", type=Path, required=True)
    ap.add_argument("--pob-xml", type=Path)
    ap.add_argument("--ggg-json", type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    body = json.loads(args.snapshot.read_text(encoding="utf-8"))
    out = {}
    if args.pob_xml:
        for slot, text in pob_xml_items(args.pob_xml).items():
            got = from_pob_item(text.strip("\n"), body)
            if got["soul_cores"] or got["unresolved"]:
                out[slot] = got
    if args.ggg_json:
        data = json.loads(args.ggg_json.read_text(encoding="utf-8"))
        for item in data.get("items", data if isinstance(data, list) else ()):
            got = from_ggg_item(item, body)
            if got["slot"] and (got["soul_cores"] or got["unresolved"]):
                out[got.pop("slot")] = got
    text = json.dumps(out, indent=1, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
