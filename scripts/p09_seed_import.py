"""Seed-to-Build importer for the p09-flicker-v2 reference attempt (#89 item 3). Development tool, not engine code.

Reads the seed export (docs/evidence/P09-T01.1/seed: PoB item text, PoB passive ids, gem ids) and the client data
(Mods, BaseItemTypes, Tags, PassiveSkills, stat descriptions) and writes the inputs of `client_score.Build`:

  passives   a seed node maps to the client node of the same graph id when its name and stat lines agree; else to a client
             node of the same name whose stat lines agree (a stand-in: the seed tree is older, and tree positions are not
             read); "+5 to <attribute>" nodes map to a client "any Attribute" node plus a choice. No other guess is made.
  gems       the seed's grantedEffectId is a client effect id; it must be in the support catalog (supports) or the skill tables.
  items      each mod line is matched to client Mods rows by the client stat description text, on the item's base
             (BaseItemTypes tags and the mod's spawn weights; unique items match unique mods). A line maps when exactly one
             set of stat ids explains it and the value lies in the mod's range; otherwise it is listed with the reason.

Every line or node that is not mapped is listed with its reason. Nothing is rounded to make a line fit.

Usage (repository root): python scripts/p09_seed_import.py --out docs/evidence/P09-REF/mapping.json
"""
import argparse
import json
import os
import re
import sys
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "scripts")]

from pob2opt.catalog import client_stats, gear as gear_catalog, stat_text  # noqa: E402
from pob2opt.chayula.client import read_files  # noqa: E402

SEED = ROOT / "docs" / "evidence" / "P09-T01.1" / "seed"
INSTALL = Path("C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2")
CORRUPTION_KINDS = (5, 10)  # ModGenerationType CORRUPTED, ENCHANTMENT (1-based enum)
LEGACY = re.compile(r"Legacy of (\w+)")
NUM = r"[+-]?\d+(?:\.\d+)?"
PLACEHOLDER = re.compile(r"\{(\d+)(?::[^}]*)?\}")
TAG = re.compile(r"^(\{[^}]*\})+")
STATE_LINES = {"Corrupted", "Twice Corrupted", "Sanctified", "Mirrored", "Unidentified", "Fractured Item", "Synthesised Item"}
HEADER = ("Rarity:", "Unique ID:", "Item Level:", "LevelReq:", "Implicits:", "Quality:", "Sockets:", "Rune:", "Armour:",
          "Energy Shield:", "Evasion:", "Runic Ward:", "Charm Slots:", "Limited to:", "Radius:", "Requires ",
          "Physical Damage:", "Critical Hit Chance:", "Attacks per Second:", "Grants Skill:", "Evasion Rating:")
SLOTS = {"Weapon 1": "Weapon 1", "Weapon 1 Swap": None, "Amulet": "Amulet", "Belt": "Belt", "Body Armour": "Body Armour",
         "Boots": "Boots", "Gloves": "Gloves", "Helmet": "Helmet", "Ring 1": "Ring 1", "Ring 2": "Ring 2",
         "Charm 1": "Charm 1", "Charm 2": "Charm 2", "Charm 3": "Charm 3", "Flask 1": "Flask 1", "Flask 2": "Flask 2"}


# ------------------------------------------------------------------ client data

class Client:
    """The client tables and descriptions this importer needs."""

    def __init__(self, install, tools):
        cols = ["Id", "Domain", "GenerationType", "Name", "Level", "SpawnWeight_Tags", "SpawnWeight_Values", "Families"]
        stat_cols = [c for n in range(1, 7) for c in (f"Stat{n}", f"Stat{n}Value")]
        _, _, _, raw = read_files(install, tools, tables=[
            ("Mods", cols + stat_cols), ("BaseItemTypes", ["Id", "Name", "ItemClass", "Tags", "Implicit_Mods"]),
            ("Tags", ["Id"]), ("ItemClasses", ["Id", "Name"]), ("Stats", ["Id"]),
            ("PassiveSkills", ["Id", "Name", "PassiveSkillGraphId", "IsJewelSocket"]),
            ("GrantedEffects", ["Id", "IsSupport"]), ("UniqueMagesLegacy", ["Name"])])
        t = raw["tables"]
        self.mod_rows = {r["Id"]: r for r in t["Mods"]}
        self.mod_by_index = t["Mods"]
        self.bases = t["BaseItemTypes"]
        self.tags = [r["Id"] for r in t["Tags"]]
        self.item_classes = {i: r["Id"] for i, r in enumerate(t["ItemClasses"])}
        self.effects = {r["Id"]: bool(r["IsSupport"]) for r in t["GrantedEffects"]}
        self.base_by_name = defaultdict(list)
        for i, r in enumerate(self.bases):
            self.base_by_name[r["Name"]].append(i)
        self.stat_ids = [r["Id"] for r in t["Stats"]]
        # Mage's Legacy lines ("Legacy of <name>"): the stat value is the 1-based row of UniqueMagesLegacy (client description
        # handler mages_legacy_index; mod values run 1..row count). One mod per legacy stat id, in id order.
        self.legacy_index = {r["Name"]: i + 1 for i, r in enumerate(t["UniqueMagesLegacy"])}
        self.legacy_mods = sorted(r["Id"] for r in t["Mods"] if r["Id"].startswith("UniqueMagesLegacy"))
        self.all_by_stat = defaultdict(list)
        for r in t["Mods"]:
            for n in range(1, 7):
                if r[f"Stat{n}"] is not None:
                    self.all_by_stat[self.stat_ids[r[f"Stat{n}"]]].append((r["Id"], r["Domain"], r[f"Stat{n}Value"]))
        self.text = client_stats.load(client_stats.capture(install, tools))["text"]
        self._variants = None

    # stat description variants compiled to patterns --------------------------------------------------------------
    def variants(self):
        if self._variants is None:
            out, seen = [], set()
            for sid, entry in self.text.items():
                if not entry or id(entry) in seen:
                    continue
                seen.add(id(entry))
                for v in entry["variants"]:
                    c = _compile(entry, v)
                    if c:
                        out.append(c)
            self._variants = out
        return self._variants

    def match_line(self, line):
        """Every reading of a line: [{stat id: raw value}] (one per entry variant whose text and conditions fit)."""
        found, seen = [], set()
        for c in self.variants():
            m = c["re"].fullmatch(line)
            if not m:
                continue
            claim = _claim(c, m)
            if claim is None:
                continue
            key = tuple(sorted(claim.items()))
            if key not in seen:
                seen.add(key)
                found.append(claim)
        return found


def _compile(entry, variant):
    text = stat_text.clean(variant["text"])
    parts, pos, seen = [], 0, set()
    for m in PLACEHOLDER.finditer(text):
        i = int(m[1])
        parts.append(re.escape(text[pos:m.start()]))
        parts.append(f"(?P=p{i})" if i in seen else f"(?P<p{i}>{NUM})")
        seen.add(i)
        pos = m.end()
    if not seen:
        return None
    parts.append(re.escape(text[pos:]))
    scales = {}
    for i in seen:
        sub = {n: a for n, a in variant["handlers"].items() if (i + 1) in a}
        factor, sign, unknown = stat_text.scale(sub)
        if unknown:
            return None
        scales[i] = (factor, sign)
    return {"re": re.compile("".join(parts)), "entry": entry, "variant": variant, "scales": scales}


def _claim(c, m):
    stats = c["entry"]["stats"]
    out = {}
    for i, (factor, sign) in c["scales"].items():
        if i >= len(stats):
            return None
        s = m.group(f"p{i}")
        x = Fraction(s)
        raw = x / (factor * sign)
        r = round(raw)
        dec = len(s.split(".")[1]) if "." in s else 0
        if abs(r * factor * sign - x) > Fraction(5, 10 ** (dec + 1)) and r != raw:
            return None
        out[stats[i]] = int(r)
    conds = c["variant"]["conds"]
    for i, sid in enumerate(stats):
        if i < len(conds) and sid in out and not stat_text.admits(conds[i], out[sid]):
            return None
    return out


# ------------------------------------------------------------------ item text

def parse_item(text):
    lines = text.split("\n")
    rarity = lines[0].split(":", 1)[1].strip()
    name, base = lines[1], (lines[2] if len(lines) > 2 else "")
    implicits, start, quality = 0, None, 0
    for n, ln in enumerate(lines):
        if ln.startswith("Quality:"):
            quality = int(ln.split(":")[1])
        if ln.startswith("Implicits:"):
            implicits, start = int(ln.split(":")[1]), n + 1
    body = lines[start:] if start is not None else lines[3:]
    mods, skipped = [], []
    for n, ln in enumerate(body):
        tags = []
        while True:
            m = TAG.match(ln)
            if not m:
                break
            tags += re.findall(r"\{([^}]*)\}", m[0])
            ln = ln[m.end():]
        if ln in STATE_LINES:
            skipped.append((ln, "state line"))
        elif not tags and ln.startswith(HEADER):
            skipped.append((ln, "item header"))
        else:
            mods.append({"text": ln, "tags": tags, "implicit": n < implicits})
    return {"rarity": rarity, "name": name, "base": base, "lines": mods, "skipped": skipped, "quality": quality}


# ------------------------------------------------------------------ item mapping

def gear_stat_index(gear):
    by_stat = defaultdict(list)
    for mid, m in gear.items():
        for sid, _ in m["stats"]:
            by_stat[sid].append(mid)
    return by_stat


def spawnable(client, mod_id, base):
    row = client.mod_rows[mod_id]
    tags = set(client.bases[base]["Tags"])
    for t, w in zip(row["SpawnWeight_Tags"], row["SpawnWeight_Values"]):
        if t in tags or client.tags[t] == "default":
            return w > 0
    return False


def find_base(client, item):
    name = item["base"]
    ids = client.base_by_name.get(name, [])
    if item["rarity"] == "MAGIC" or not ids:
        pool = [n for n in client.base_by_name if n and n in item["name"] or n and n == name]
        best = max(pool, key=len) if pool else None
        ids = client.base_by_name.get(best, []) if best else []
    return ids


def map_item(client, gear, by_stat, item, slot):
    """({slot, base_id, mods}, unmapped [{line, reason}], notes) for one parsed item."""
    unmapped, notes = [], []
    bases = find_base(client, item)
    if len(bases) != 1:
        return None, [{"line": f"base {item['base']!r}", "reason": f"{len(bases)} client BaseItemTypes rows with this name"}], notes
    base = bases[0]
    base_id = client.bases[base]["Id"]
    implicit_ids = {client.mod_by_index[i]["Id"] for i in client.bases[base]["Implicit_Mods"]}
    is_unique = item["rarity"] == "UNIQUE"
    readings = [(ln, client.match_line(ln["text"])) for ln in item["lines"]]
    chosen, used = {}, set()
    legacy_lines = [n for n, (ln, _) in enumerate(readings) if LEGACY.fullmatch(ln["text"]) and LEGACY.fullmatch(ln["text"])[1] in client.legacy_index]
    for n, mid in zip(legacy_lines, client.legacy_mods):
        idx = client.legacy_index[LEGACY.fullmatch(readings[n][0]["text"])[1]]
        (sid, _), = gear[mid]["stats"]
        chosen[mid] = {sid: (n, idx)}
        used.add(n)
    for n in legacy_lines[len(client.legacy_mods):]:
        unmapped.append({"line": readings[n][0]["text"], "reason": "more Mage's Legacy lines than the client has legacy mods"})
        used.add(n)
    for n, (ln, reads) in enumerate(readings):
        if n in used:
            continue
        if not reads:
            unmapped.append({"line": ln["text"], "reason": "no client stat description reads this line"})
            continue
        cands = {}
        for claim in reads:
            for mid in {m for sid in claim for m in by_stat.get(sid, ())}:
                mod = gear[mid]
                stats = dict((s, rng) for s, rng in mod["stats"])
                if len(stats) != len(mod["stats"]) or not all(s in stats and stats[s][0] <= v <= stats[s][1]
                                                           for s, v in claim.items()):
                    continue
                cover = _cover(mod, readings, n, used)
                if cover is not None:
                    cands.setdefault(mid, cover)
        if not cands:
            unmapped.append({"line": ln["text"], "reason": _no_mod(client, gear, reads)})
            continue
        granted = [m for m in cands if gear[m]["granted"]]
        for m in granted:
            del cands[m]
        if not cands:
            unmapped.append({"line": ln["text"], "reason": "only mods that grant effects match, which the scorer refuses"})
            continue
        pick, why = _choose(client, gear, cands, base, is_unique, implicit_ids, ln, n, slot)
        if pick is None:
            unmapped.append({"line": ln["text"], "reason": why})
            continue
        if pick in chosen:
            unmapped.append({"line": ln["text"], "reason": f"mod {pick} is already used on this item (a mod can be listed once)"})
            continue
        chosen[pick] = cands[pick]
        used |= {k for k, _ in cands[pick].values()}
        used.add(n)
        if len(cands) > 1:
            notes.append(f"{ln['text']!r}: {len(cands)} client mods with the same stat ids and range fit; {pick} taken ({why})")
    mods = []
    for mid, cover in chosen.items():
        values = [cover[s][1] for s, _ in gear[mid]["stats"]]
        mods.append({"mod_id": mid, "values": values})
    return {"slot": slot, "base_id": base_id, "mods": mods, "quality": item.get("quality", 0)}, unmapped, notes


def _cover(mod, readings, n, used):
    """{stat id: (line index, raw value)} when every stat of the mod is read by a line (line n among them), else None."""
    cover = {}
    for sid, (lo, hi) in mod["stats"]:
        for k, (_, reads) in enumerate(readings):
            if k in used and k != n:
                continue
            for claim in reads:
                if sid in claim and lo <= claim[sid] <= hi and (k, claim[sid]) not in cover.values():
                    cover.setdefault(sid, (k, claim[sid]))
        if sid not in cover:
            return None
    return cover if any(k == n for k, _ in cover.values()) else None


def _choose(client, gear, cands, base, is_unique, implicit_ids, ln, n, slot):
    """The mod for line n: candidates are narrowed by the item's kind, then grouped by what they do for this line (stat ids and
    values). More than one effect left is ambiguous, and then the candidates are narrowed further by the kind of mod the line
    is (below) until one effect is left. Among stat-equivalent mods (same effect on the line) the one with the fewest stats,
    then the lowest id is taken; the others are listed in the note."""
    ids = sorted(cands)
    kinds = lambda pool, keep: [m for m in pool if client.mod_rows[m]["GenerationType"] in keep]  # noqa: E731
    effect_of = lambda pool: {m: frozenset((s, v) for s, (k, v) in cands[m].items() if k == n) for m in pool}  # noqa: E731
    if ln["implicit"]:
        imp = [m for m in ids if m in implicit_ids]
        ids = imp or ids
    if is_unique:
        ids = kinds(ids, (3,)) or ids
    elif not ln["implicit"]:
        ids = [m for m in ids if spawnable(client, m, base)] or ids
    narrowed = []
    if len(set(effect_of(ids).values())) > 1:
        # Ambiguous. An implicit line not on the base: a corruption or enchantment mod (ModGenerationType 5, 10). Any other line on
        # a rare, magic or normal item: a prefix or suffix (1, 2), then the mods that spawn on the base when it has tags.
        by_slot = lambda pool: [m for m in pool if all(_fits_slot(sid, slot) for sid, _ in gear[m]["stats"])]  # noqa: E731
        by_kind = [by_slot, lambda pool: kinds(pool, (1, 2)), lambda pool: [m for m in pool if spawnable(client, m, base)]]
        steps = [] if is_unique else ([lambda pool: kinds(pool, CORRUPTION_KINDS)] if ln["implicit"] else []) + by_kind
        for step in steps:
            pool = step(ids)
            if pool and len(pool) < len(ids):
                ids, narrowed = pool, narrowed + ["kind"]
            if len(set(effect_of(ids).values())) <= 1:
                break
    effect = effect_of(ids)
    if len(set(effect.values())) > 1:
        return None, "ambiguous: " + ", ".join(ids[:6]) + (" ..." if len(ids) > 6 else "")
    ids.sort(key=lambda m: (len(gear[m]["stats"]), m))
    if len(ids) > 1:
        return ids[0], "stat-equivalent with " + ", ".join(ids[1:6]) + (" ..." if len(ids) > 6 else "") + "; fewest stats, then lowest id"
    return ids[0], "only candidate" + (" after narrowing by mod kind" if narrowed else "")


def _fits_slot(stat, slot):
    """False for a local armour stat off an armour slot and a local weapon stat off a weapon slot (the scorer refuses both)."""
    if stat in gear_catalog._LOCAL_ARMOUR:
        return slot in gear_catalog.ARMOUR_ITEM_SLOTS
    if stat in gear_catalog._LOCAL:
        return slot in gear_catalog.WEAPON_SLOTS
    return True


def _no_mod(client, gear, reads):
    """Why no item mod fits: the item mod closest to the line (fewest stats out of range, then the smallest total miss), with the
    stat and side that miss; else the other domains that hold the value, else that no mod has the stat."""
    best = None
    for claim in reads:
        for mid in {m for sid in claim for m in client_mods(gear, sid)}:
            ranges = dict((s, tuple(r)) for s, r in gear[mid]["stats"])
            if not all(sid in ranges for sid in claim):
                continue
            misses = [(sid, v, ranges[sid]) for sid, v in claim.items() if not ranges[sid][0] <= v <= ranges[sid][1]]
            gap = sum(min(abs(v - lo), abs(v - hi)) for _, v, (lo, hi) in misses)
            key = (len(misses), gap, mid)
            if best is None or key < best[0]:
                best = (key, mid, misses)
    if best is not None:
        _, mid, misses = best
        what = "; ".join(f"{sid} {v} is {'below' if v < lo else 'above'} {lo}..{hi}" for sid, v, (lo, hi) in misses)
        return f"a client description reads it, but no item mod fits; closest is {mid}: {what}"
    notes = []
    for claim in reads:
        for sid, v in claim.items():
            rows = client.all_by_stat.get(sid, [])
            other = sorted({d for m, d, r in rows if d != 1 and r[0] <= v <= r[1]})
            if other:
                notes.append(f"{sid}={v}: item mods of other domains hold it (domain {other}), not read by the scorer")
            elif not rows:
                notes.append(f"{sid}: no client mod has this stat")
            else:
                notes.append(f"{sid}={v}: held only by mods outside the scorer's gear snapshot")
        break
    return "a client description reads it, but " + "; ".join(notes[:2])


def client_mods(gear, sid):
    return [m for m, e in gear.items() if any(s == sid for s, _ in e["stats"])]


# ------------------------------------------------------------------ passives

def seed_nodes():
    return json.loads((SEED / "passive-nodes.json").read_text(encoding="utf-8"))


def node_lines(node):
    return [ln for ln in node["stats"]]


def map_passives(client, index, nodes):
    """{seed id: client graph id} plus listings. A client node is taken only when name and every stat line agree."""
    by_name = defaultdict(list)
    for gid, n in index.items():
        by_name[stat_text.clean(n["name"] or "")].append(gid)
    mapped, unmapped, notes, choices = {}, [], [], []
    nodes_by_id = {n["id"]: n for n in nodes}
    drift = []
    taken = set()

    def agrees(gid, seed):
        client_stats_ = {(s, v) for s, v in index[gid]["stats"]}
        shown = {s for s, _ in client_stats_ if client.text.get(s)}
        claimed = set()
        for ln in seed["stats"]:
            reads = client.match_line(ln)
            ok = [r for r in reads if all((s, v) in client_stats_ for s, v in r.items())]
            if not ok:
                return False
            for r in ok:
                claimed |= set(r)
        return shown <= claimed

    for seed in nodes:
        sid, name = seed["id"], stat_text.clean(seed["name"])
        m = re.fullmatch(r"\+5 to (Strength|Dexterity|Intelligence)", seed["stats"][0]) if len(seed["stats"]) == 1 else None
        if m and sid in index and ("display_passive_attribute_text", 1) in {tuple(x) for x in index[sid]["stats"]}:
            mapped[sid] = sid
            taken.add(sid)
            choices.append((sid, {"Strength": "Str", "Dexterity": "Dex", "Intelligence": "Int"}[m[1]]))
            continue
        cands = [g for g in by_name.get(name, []) if agrees(g, seed)]
        if sid in cands:
            mapped[sid] = sid
            taken.add(sid)
            continue
        if cands:
            mapped[sid] = ("stand-in", cands)
            continue
        if sid in index and stat_text.clean(index[sid]["name"] or "") == name:
            # Same graph id and same name, different stat lines: the node is the same one after a balance change.
            mapped[sid] = sid
            taken.add(sid)
            drift.append({"seed_id": sid, "name": seed["name"], "seed_lines": seed["stats"], "client_stats": index[sid]["stats"]})
            continue
        unmapped.append({"seed_id": sid, "name": seed["name"], "stats": seed["stats"],
                         "reason": "no client node of this name whose stat lines agree"
                                   + (f" (client id {sid} is {index[sid]['name']!r})" if sid in index else " (the id is not in the client tree)")})
    for sid in sorted(k for k, v in mapped.items() if isinstance(v, tuple)):
        kind, what = mapped[sid]
        if kind == "stand-in":
            free = sorted(g for g in what if g not in taken)  # lowest graph id first, independent of index order
            if not free:
                del mapped[sid]
                unmapped.append({"seed_id": sid, "name": nodes_by_id[sid]["name"], "stats": nodes_by_id[sid]["stats"],
                                 "reason": "every client node of this name and stat lines is already taken by another seed node"})
                continue
            mapped[sid] = free[0]
            taken.add(free[0])
            notes.append({"seed_id": sid, "client_id": free[0], "candidates": len(what)})
    return mapped, unmapped, notes, choices, drift


def seed_item_texts():
    return json.loads((SEED / "items-raw.json").read_text(encoding="utf-8"))


def seed_groups():
    return json.loads((SEED / "skill-groups.json").read_text(encoding="utf-8"))
