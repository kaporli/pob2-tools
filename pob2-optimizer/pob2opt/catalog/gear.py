"""Project gear affixes into character modifier rows and local weapon blocks (#238).

Reads client rows only. A worn mod yields global rows (same stat table as the
passives) and, on a weapon, a local block that #239 applies to the weapon base.
Every other stat is reported as a refusal with a reason, never dropped silently.
"""
from __future__ import annotations

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from . import passives
from .passives import DEFENCE_NAMES, _exact_int, _list, classify as _classify, make_rows
from .weapons import _field, _idx, _row, _str, _table

__all__ = ["GearIndex", "SCHEMA", "SCHEMA2", "capture", "classify", "is_jewel_slot", "item_modifiers", "load", "pob_local",
           "project_item_mods"]

ITEM_DOMAIN = 1  # every mod in PoB's item list has Domain 1
_STAT_COUNT = 8
WEAPON_SLOTS = ("Weapon 1", "Weapon 2")
SLOTS = WEAPON_SLOTS + ("Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Belt")
JEWEL_SLOT_PREFIX = "Jewel "  # a jewel in a passive socket is the slot "Jewel <graph id>": any number of them (#247)


def is_jewel_slot(slot) -> bool:
    return isinstance(slot, str) and slot.startswith(JEWEL_SLOT_PREFIX) and slot[len(JEWEL_SLOT_PREFIX):].isdigit()
_TYPES = ("physical", "fire", "cold", "lightning", "chaos")
_TYPE_NAME = {"physical": "Physical", "fire": "Fire", "cold": "Cold", "lightning": "Lightning",
              "chaos": "Chaos"}

# Local stat id -> (block field, damage type or None). Applies to that weapon only.
_LOCAL = {"local_physical_damage_+%": ("physical_increase", None),
          "local_critical_strike_chance": ("crit_bp", None),
          "local_critical_strike_chance_+%": ("crit_increase", None),
          "local_attack_speed_+%": ("attack_speed_increase", None),
          "local_accuracy_rating": ("accuracy", None)}
for _t in _TYPES:
    _LOCAL[f"local_minimum_added_{_t}_damage"] = ("added", (_t, 0))
    _LOCAL[f"local_maximum_added_{_t}_damage"] = ("added", (_t, 1))
del _t

# PoB name, type and flags for each local field, as calcLocal reads them (Item.lua).
_LOCAL_POB = {"physical_increase": ("PhysicalDamage", "INC", 0), "crit_bp": ("CritChance", "BASE", 0),
              "crit_increase": ("CritChance", "INC", 0), "attack_speed_increase": ("Speed", "INC", 1),
              "accuracy": ("Accuracy", "BASE", 0)}

# Local armour stats (Item.lua calcLocal 2748-2763): each is the PoB name and kind PoB parses for the same line, on
# an armour piece. Rows with these names on an armour slot are local to the item (combat.defences.item_defences).
ARMOUR_ITEM_SLOTS = ("Helmet", "Body Armour", "Gloves", "Boots")
_LOCAL_ARMOUR = {
    "local_base_physical_damage_reduction_rating": (("Armour", "BASE"),),
    "local_base_evasion_rating": (("Evasion", "BASE"),),
    "local_energy_shield": (("EnergyShield", "BASE"),),
    "local_physical_damage_reduction_rating_+%": (("Armour", "INC"),),
    "local_evasion_rating_+%": (("Evasion", "INC"),),
    "local_energy_shield_+%": (("EnergyShield", "INC"),),
    "local_armour_and_evasion_+%": (("ArmourAndEvasion", "INC"),),
    "local_armour_and_energy_shield_+%": (("ArmourAndEnergyShield", "INC"),),
    "local_evasion_and_energy_shield_+%": (("EvasionAndEnergyShield", "INC"),),
    "local_armour_and_evasion_and_energy_shield_+%": tuple((n, "INC") for n in ("Armour", "Evasion", "EnergyShield")),
}


# A refused stat in one of these reasons can change damage: its mod is refused whole.
DAMAGE_REASONS = frozenset({
    "conversion, extra or added damage", "critical or damage with unmodeled scope",
    "condition or enemy state", "scaled per count or stat", "penetration", "unmodeled stat"})
PARTIAL_DAMAGE = "partly modeled damage mod"


def classify(stat_id: str, scope: str = "all") -> str:
    """Reason a stat is refused, or "" when it is modeled (global or local) in this scope ("all" or "hit")."""
    if stat_id in _LOCAL or (stat_id in _LOCAL_ARMOUR and scope == "all"):
        return ""
    return _classify(stat_id, scope)


def project_item_mods(tables: dict) -> dict:
    """Return {mod_id: {id, level, granted, stats: [[stat_id, [min, max]], ...]}} for item-domain mods."""
    mods, stats = _table(tables, "Mods"), _table(tables, "Stats")
    out: dict = {}
    for i in range(len(mods)):
        ctx = f"Mods[{i}]"
        row = _row(mods, i, "Mods")
        domain = _exact_int(_field(row, "Domain", ctx), ctx + ".Domain")
        if domain != ITEM_DOMAIN:
            continue
        mod_id = _str(_field(row, "Id", ctx), ctx + ".Id")
        if mod_id in out:
            raise ValueError(f"{ctx}: duplicate mod id {mod_id}")
        granted = _list(_field(row, "GrantedEffectsPerLevel", ctx), ctx + ".GrantedEffectsPerLevel")
        found = []
        for n in range(1, _STAT_COUNT + 1):
            ref = _field(row, f"Stat{n}", ctx)
            if ref is None:
                continue
            sctx = f"{ctx}.Stat{n}"
            sid = _str(_field(_row(stats, _idx(ref, len(stats), sctx), "Stats"), "Id", "Stats"),
                       "Stats.Id")
            rng = _list(_field(row, f"Stat{n}Value", ctx), sctx + "Value")
            if len(rng) != 2:
                raise ValueError(f"{sctx}Value: expected [min, max]")
            lo, hi = _exact_int(rng[0], sctx + "Value"), _exact_int(rng[1], sctx + "Value")
            if hi < lo:
                raise ValueError(f"{sctx}Value: invalid range {lo}..{hi}")
            found.append([sid, [lo, hi]])
        out[mod_id] = {"id": mod_id, "level": _exact_int(_field(row, "Level", ctx), ctx + ".Level"),
                       "granted": bool(granted), "stats": found}
    return out


def _block(slot, base_id):
    return {"slot": slot, "base_id": base_id, "added": {}, "physical_increase": 0, "crit_bp": 0,
            "crit_increase": 0, "attack_speed_increase": 0, "accuracy": 0, "sources": []}


def item_modifiers(items, index: dict, weapons, scope: str = "all", jewel_slots: bool = False) -> dict:
    """Modifier rows, local weapon blocks and refusals for a list of worn items.

    items: [{slot, base_id, mods: [{mod_id, values: [int per stat]}]}]. weapons: the
    ``project_weapons`` list (a worn base is a weapon when its base_id is listed).
    Returns {"rows", "local": {slot: block}, "refusals": [{source, stat, value, reason}],
    "refused_mods": [{source, reason, stats}], "partial": {source: [refused stats]}}.
    A mod with modeled and refused stats is refused whole (``refused_mods``, no rows) when a
    refused stat has a damage reason; otherwise its modeled stats apply and it is in ``partial``.
    A mod whose modeled stats are all defence stats is never refused whole: no hit can change.
    jewel_slots: only `catalog.jewels` passes True (slots "Jewel <node>", checked there against the allocated sockets);
    in worn items such a slot is refused.
    Scope "hit" is the typed-hit/4 table: defence and weapon-class stats are refused with their old reasons.
    An index with `derived` (a gear_mods/2 snapshot, typed-hit/6) gives every other stat's rows from the client stat
    lexicon, whatever the scope: the consumers decide which apply.
    A modeled local stat on a non-weapon, an unknown mod or slot, or a value outside the
    client range raises. Local blocks carry sums in client units (crit_bp in
    hundredths of a percent, increases in percent, added damage as [min, max]).
    """
    from . import client_stats
    derived = getattr(index, "derived", None)
    weapon_ids = {_str(w.get("base_id") if isinstance(w, dict) else None, "weapon.base_id")
                  for w in _list(weapons, "weapons")}
    rows, refusals, local, slots = [], [], {}, set()
    refused_mods, partial = [], {}
    for n, item in enumerate(_list(items, "items")):
        ctx = f"items[{n}]"
        if not isinstance(item, dict):
            raise ValueError(f"{ctx}: expected an object")
        slot = _field(item, "slot", ctx)
        if is_jewel_slot(slot) and not jewel_slots:
            raise ValueError(f"{ctx}: jewel slots go in jewels, not items")
        if slot not in SLOTS and not (jewel_slots and is_jewel_slot(slot)):
            raise ValueError(f"{ctx}: unknown slot {slot!r}")
        if slot in slots:
            raise ValueError(f"{ctx}: slot {slot} worn twice")
        slots.add(slot)
        base_id = _str(_field(item, "base_id", ctx), ctx + ".base_id")
        is_weapon = slot in WEAPON_SLOTS and base_id in weapon_ids
        is_armour = slot in ARMOUR_ITEM_SLOTS or (slot == "Weapon 2" and not is_weapon)
        block = local[slot] = _block(slot, base_id) if is_weapon else None
        seen = set()
        for k, mod in enumerate(_list(_field(item, "mods", ctx), ctx + ".mods")):
            mctx = f"{ctx}.mods[{k}]"
            mod_id = _str(_field(mod, "mod_id", mctx), mctx + ".mod_id")
            if mod_id in seen:
                raise ValueError(f"{mctx}: mod {mod_id} repeats on one item")
            seen.add(mod_id)
            if mod_id not in index:
                raise ValueError(f"{mctx}: unknown mod {mod_id}")
            entry = index[mod_id]
            if entry["granted"]:
                raise ValueError(f"{mctx}: {mod_id} grants effects, unsupported")
            values = _list(_field(mod, "values", mctx), mctx + ".values")
            if len(values) != len(entry["stats"]):
                raise ValueError(f"{mctx}: {mod_id} takes {len(entry['stats'])} values")
            source = f"item:{slot}:{mod_id}"
            mod_rows, mod_local, mod_refused = [], [], []
            for (stat, (lo, hi)), value in zip(entry["stats"], values):
                _exact_int(value, f"{mctx}.values")
                if not lo <= value <= hi:
                    raise ValueError(f"{mctx}: {stat} value {value} outside {lo}..{hi}")
                if stat in _LOCAL_ARMOUR and scope == "all":
                    if not is_armour:
                        raise ValueError(f"{mctx}: local armour stat {stat} on non-armour {slot} ({base_id})")
                    mod_rows += [{"source": source, "stat": stat, "name": name, "kind": kind, "value": value,
                                  "damage_types": None, "tags_required": (), "keywords_required": ()}
                                 for name, kind in _LOCAL_ARMOUR[stat]]
                elif stat in _LOCAL:
                    if block is None:
                        raise ValueError(f"{mctx}: local stat {stat} on non-weapon {slot} ({base_id})")
                    mod_local.append((stat, value))
                elif derived is not None:
                    result = derived.get(stat) or {"templates": None, "reason": NO_STAT_TEXT}
                    if result["templates"]:
                        mod_rows += client_stats.rows(stat, value, source, result)
                    else:
                        mod_refused.append({"source": source, "stat": stat, "value": value, "reason": result["reason"]})
                elif (made := make_rows(stat, value, source, scope)) is not None:
                    mod_rows += made
                else:
                    mod_refused.append({"source": source, "stat": stat, "value": value,
                                        "reason": _classify(stat, scope)})
            refusals += mod_refused
            if not mod_rows and not mod_local:
                continue
            touches_hit = bool(mod_local) or any(r["name"] not in DEFENCE_NAMES for r in mod_rows)
            # Lexicon rows (gear_mods/2) never refuse a mod whole: a mod gives the stats the lexicon reads and lists the
            # rest, as a passive node does. The hand table refuses a mod with a damage stat it cannot model.
            bad = (sorted({r["stat"] for r in mod_refused if r["reason"] in DAMAGE_REASONS})
                   if touches_hit and derived is None else [])
            if bad:
                refused_mods.append({"source": source, "reason": PARTIAL_DAMAGE, "stats": bad})
                continue
            if mod_refused:
                partial[source] = [r["stat"] for r in mod_refused]
            rows += mod_rows
            for stat, value in mod_local:
                _add_local(block, stat, value, source)
        if block is not None:
            for t, pair in block["added"].items():
                if None in pair:
                    raise ValueError(f"{ctx}: unpaired added {t} damage")
            block["added"] = {t: list(block["added"][t]) for t in sorted(block["added"])}
    return {"rows": rows, "local": {s: b for s, b in local.items() if b is not None},
            "refusals": refusals, "refused_mods": refused_mods, "partial": partial}


def _add_local(block, stat, value, source):
    field, extra = _LOCAL[stat]
    if field == "added":
        pair = block["added"].setdefault(extra[0], [None, None])
        pair[extra[1]] = (pair[extra[1]] or 0) + value
    else:
        block[field] += value
    if source not in block["sources"]:
        block["sources"].append(source)


def pob_local(block: dict) -> list:
    """The PoB mods (name, type, flags, value) a local block stands for, for parity checks."""
    out = []
    for t, (lo, hi) in block["added"].items():
        out += [(_TYPE_NAME[t] + "Min", "BASE", 0, lo), (_TYPE_NAME[t] + "Max", "BASE", 0, hi)]
    for field, (name, kind, flags) in _LOCAL_POB.items():
        if block[field]:
            # PoB reads local crit base as percent: client hundredths / 100.
            out.append((name, kind, flags, block[field] / 100 if field == "crit_bp" else block[field]))
    return out


SCHEMA = "catalog.gear_mods/1"
SCHEMA2 = "catalog.gear_mods/2"  # adds `stat_text`: the client text of every stat on an item mod (typed-hit/6)
NO_STAT_TEXT = "stat has no entry in the snapshot text"
_ROW_KEYS = ("Id", "IsLocal", "IsWeaponLocal", "Semantic")


def capture(install, tools, schema=SCHEMA):
    from . import client_stats
    build, versions, digest, raw = read_tables(install, tools, extended=True)
    index = project_item_mods(raw["tables"])
    out = {"schema": schema,
           "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                       "files": raw["files"], "bundles": raw["bundles"]},
           "mods": [index[m] for m in sorted(index)]}
    if schema == SCHEMA2:
        _, _, _, wide = read_tables(install, tools, stats=True)
        data = client_stats.project(wide)
        wanted = sorted({s for m in index.values() for s, _ in m["stats"]})
        out["stat_text"] = {s: {"row": ({k: data["stats"][s][k] for k in _ROW_KEYS} if s in data["stats"] else None),
                                "entry": data["text"].get(s)} for s in wanted}
    elif schema != SCHEMA:
        raise ValueError(f"unknown gear snapshot schema {schema!r}")
    return out


class GearIndex(dict):
    """{mod_id: mod} plus `derived`: {stat id: client_stats.derive() result} for the stats on the mods."""

    derived: dict


def load(snapshot, digest, only=None, lexicon=1):
    """Validate a captured snapshot and return its index {mod_id: mod}.

    A gear_mods/2 snapshot returns a GearIndex: `derived` holds the lexicon's result per stat. only: a set of stat
    ids, any other stat is refused as not pinned (an audit reproducing an older stat list). lexicon: the stat lexicon version."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") not in (SCHEMA, SCHEMA2)
            or not isinstance(snapshot.get("mods"), list) or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale gear mods snapshot")
    if snapshot["schema"] == SCHEMA:
        return {m["id"]: m for m in snapshot["mods"]}
    if not isinstance(snapshot.get("stat_text"), dict):
        raise ValueError("invalid or stale gear mods snapshot")
    index = GearIndex((m["id"], m) for m in snapshot["mods"])
    index.derived = passives.derive_all(snapshot["stat_text"], only, lexicon)
    return index


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--schema", default=SCHEMA, choices=(SCHEMA, SCHEMA2))
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve(), args.schema)
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
