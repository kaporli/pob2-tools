"""Project gear affixes into character modifier rows and local weapon blocks (#238).

Reads client rows only. A worn mod yields global rows (the client stat lexicon, as for the
passives) and, on a weapon, a local block that #239 applies to the weapon base.
Every other stat is reported as a refusal with a reason, never dropped silently.
The `catalog.gear_mods/1` snapshot (a hand stat table instead of the lexicon) is retired: `load` refuses it.
"""
from __future__ import annotations

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from . import item_properties, passives
from .passives import NO_STAT_TEXT, _exact_int, _list
from .weapons import _field, _idx, _row, _str, _table

__all__ = ["GearIndex", "RETIRED", "SCHEMA2", "capture", "is_jewel_slot", "item_modifiers", "load", "project_item_mods"]

ITEM_DOMAIN = 1  # client ModDomains.ITEM (enum index 1 in the pinned schema)
_STAT_COUNT = 8
WEAPON_SLOTS = ("Weapon 1", "Weapon 2")
SLOTS = WEAPON_SLOTS + ("Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Belt")
JEWEL_SLOT_PREFIX = "Jewel "  # a jewel in a passive socket is the slot "Jewel <graph id>": any number of them (#247)


def is_jewel_slot(slot) -> bool:
    return isinstance(slot, str) and slot.startswith(JEWEL_SLOT_PREFIX) and slot[len(JEWEL_SLOT_PREFIX):].isdigit()
_TYPES = ("physical", "fire", "cold", "lightning", "chaos")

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

# Local armour stats (client Stats.IsLocal): each is the row name and kind of the stat on an armour piece. Rows with
# these names on an armour slot are local to the item (combat.defences.item_defences).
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


def item_modifiers(items, index: dict, weapons, scope: str = "all", jewel_slots: bool = False,
                   bonded: bool = False) -> dict:
    """Modifier rows, local weapon blocks and refusals for a list of worn items.

    items: [{slot, base_id, mods: [{mod_id, values: [int per stat]}]}]. weapons: the
    ``project_weapons`` list (a worn base is a weapon when its base_id is listed).
    Returns {"rows", "local": {slot: block}, "refusals": [{source, stat, value, reason}],
    "partial": {source: [refused stats]}, "inactive": [...]}.
    Socketed runes and soul cores (opt-in): an item's `soul_cores` (client base item ids) are applied when the index carries
    a `catalog.socketables` snapshot (`index.socketables`), by the item's class (see `_socketed`). `bonded` is whether the
    build has the node that gives the Bonded lines; without it they are listed in `inactive`, not applied.
    jewel_slots: only `catalog.jewels` passes True (slots "Jewel <node>", checked there against the allocated sockets);
    in worn items such a slot is refused.
    The index is a gear_mods/2 index: `derived` gives every other stat's rows from the client stat lexicon. A mod
    gives the stats the lexicon reads and lists the rest in `partial`, as a passive node does. Scope only decides
    whether a local armour stat is the item's own row ("all"). The consumers decide which rows apply.
    A modeled local stat on a non-weapon, an unknown mod or slot, or a value outside the
    client range raises. Local blocks carry sums in client units (crit_bp in
    hundredths of a percent, increases in percent, added damage as [min, max]).
    """
    derived = getattr(index, "derived", None)
    weapon_ids = {_str(w.get("base_id") if isinstance(w, dict) else None, "weapon.base_id")
                  for w in _list(weapons, "weapons")}
    rows, refusals, local, slots = [], [], {}, set()
    partial, inactive, limits, socketed = {}, [], {}, []
    soc = getattr(index, "socketables", None)
    props = getattr(index, "itemprops", None)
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
        legacy = getattr(index, "legacy", None)
        legacies, legacy_refused = {}, []
        if legacy is not None:
            from . import mages_legacy
            legacies, legacy_refused = mages_legacy.expand(legacy, [
                (st, v) for md in _list(_field(item, "mods", ctx), ctx + ".mods") if isinstance(md, dict) and md.get("mod_id") in index
                for (st, _), v in zip(index[md["mod_id"]]["stats"], md.get("values") or ())])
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
                if soc is not None and stat in soc.consumed:
                    continue  # read by the socketed cores of this item, gives nothing itself
                if legacy is not None and stat == legacy["effect_stat"]:
                    continue  # scales the legacy lines of this item, gives nothing itself
                if legacy is not None and stat in legacy["index_stats"]:
                    for lstat, lvalue in legacies[stat]:
                        _derived_rows(derived, lstat, lvalue, source, mod_rows, mod_refused)
                    mod_refused += [{"source": source, "stat": stat, "value": value, "reason": r} for r in legacy_refused]
                    legacy_refused = []  # once per item
                    continue
                if props is not None and stat in props.vocab:
                    _item_property(props, stat, value, item, items, soc, block, source, mod_rows, mod_local, mod_refused)
                    if stat in item_properties.KEYSTONES:
                        _derived_rows(derived, stat, value, source, mod_rows, mod_refused)
                elif stat in _LOCAL_ARMOUR and scope == "all":
                    if not is_armour:
                        raise ValueError(f"{mctx}: local armour stat {stat} on non-armour {slot} ({base_id})")
                    mod_rows += [{"source": source, "stat": stat, "name": name, "kind": kind, "value": value,
                                  "damage_types": None, "tags_required": (), "keywords_required": ()}
                                 for name, kind in _LOCAL_ARMOUR[stat]]
                elif stat in _LOCAL:
                    if block is None:
                        raise ValueError(f"{mctx}: local stat {stat} on non-weapon {slot} ({base_id})")
                    mod_local.append((stat, value))
                else:
                    _derived_rows(derived, stat, value, source, mod_rows, mod_refused)
            refusals += mod_refused
            if not mod_rows and not mod_local:
                continue
            if mod_refused:
                partial[source] = [r["stat"] for r in mod_refused]
            rows += mod_rows
            for stat, value in mod_local:
                _add_local(block, stat, value, source)
        if _list(item.get("soul_cores", ()), ctx + ".soul_cores"):
            if soc is None:
                inactive.append({"source": f"item:{slot}", "reason": "no socketables snapshot: socketed cores are not applied"})
            else:
                _socketed(soc, item, ctx, slot, base_id, index, block, is_armour, scope, bonded, rows, refusals, partial,
                          inactive, limits, _list(_field(item, "mods", ctx), ctx + ".mods"), socketed)
        if block is not None:
            for t, pair in block["added"].items():
                if None in pair:
                    raise ValueError(f"{ctx}: unpaired added {t} damage")
            block["added"] = {t: list(block["added"][t]) for t in sorted(block["added"])}
    for key, (count, limit) in limits.items():
        if count > limit:
            raise ValueError(f"socketed cores: {key} used {count} times, the client limit is {limit}")
    return {"rows": rows, "local": {s: b for s, b in local.items() if b is not None},
            "refusals": refusals, "partial": partial, "inactive": inactive, "socketed": socketed}


def _socketed(soc, item, ctx, slot, base_id, index, block, is_armour, scope, bonded, rows, refusals, partial, inactive,
              limits, mods, socketed):
    """Rows of the cores socketed in one item (`item["soul_cores"]`: client base item ids, in socket order).

    Each core gives the stats of its `SoulCoreStats` rows whose category holds the item class; a Rune's or Idol's Bonded stats
    too when `bonded`. The item's `local_rune_effect_+%` / `local_soul_core_effect_+%` mods scale the stats of that type
    (a result that is not a whole number is refused). Raises for a core or base the client does not know, more cores than
    sockets, a core that cannot go in this item, or (after all items, in `item_modifiers`) a limit exceeded."""
    cores = item["soul_cores"]
    if base_id not in soc.bases:
        raise ValueError(f"{ctx}: {base_id} has no socket data in the socketables snapshot")
    cls = soc.bases[base_id]
    stats = [(st, v) for md in mods if md.get("mod_id") in index
             for (st, _), v in zip(index[md["mod_id"]]["stats"], md.get("values") or ())]
    ceiling = soc.max_sockets(base_id) + sum(v for st, v in stats if st == soc.max_sockets_stat)
    has = [v for st, v in stats if st == soc.has_sockets_stat]
    if has:
        ceiling = max(ceiling, *has)  # "Has N Sockets" sets the count of the item
    # Engine choice (labelled): an item may declare one "Extra Socket" (`"extra_socket": true`) above the maximum. The client names the
    # stat `local_extra_socket` ("Extra Socket") but no Mods row carries it (searched, docs/evidence/engine-runes/mod-search.json), so
    # the amount is not read from the client; the real seed item (twice corrupted body armour) has the maximum plus one. Nothing above that.
    if item.get("extra_socket") not in (None, True, False):
        raise ValueError(f"{ctx}.extra_socket must be a boolean")
    ceiling += 1 if item.get("extra_socket") else 0
    declared = item.get("sockets", len(cores))
    if type(declared) is not int or not len(cores) <= declared <= ceiling:
        raise ValueError(f"{ctx}: {len(cores)} socketed in {declared!r} sockets; at most {ceiling} on {cls}")
    classes = [cls]
    for st, v in stats:
        if st in soc.as_if and v:
            target = soc.as_if[st]
            if target is None:
                refusals.append({"source": f"item:{slot}", "stat": st, "value": v,
                                 "reason": "the client names no one item class for this (a shield is four classes): the item's own class is used"})
            elif target not in classes:
                classes.append(target)
    unlock = False  # Fox Idol: "Other Idols socketed in this item gain the benefits of their Bonded modifiers"
    unlock_source = set()
    for n, core_id in enumerate(cores):
        if core_id in soc.cores and any(st == soc.idol_unlock_stat and v for r in soc.rows_for(core_id, classes) for st, v in r["stats"]):
            unlock = True
            unlock_source.add(n)
    props = getattr(index, "itemprops", None)
    extra = sum(v for st, v in stats if st == item_properties.SOCKETED_EFFECT) if props is not None else 0
    # Soul Cores of an item with a `SOUL_CORE_ALSO` stat read the rows of that class too (item properties).
    also = [c for st, v in stats if props is not None and st in props.vocab and v and (c := item_properties.SOUL_CORE_ALSO.get(st)) and c not in classes]
    scale = {typ: 100 + extra + sum(v for st, v in stats if st == soc.effect.get(typ)) for typ in soc.body["types"]}
    for n, core_id in enumerate(cores):
        if core_id not in soc.cores:
            raise ValueError(f"{ctx}.soul_cores[{n}]: unknown soul core {core_id}")
        core = soc.cores[core_id]
        if any(soc.classes[c]["group"] == "jewellery" for c in classes[:1]) and not core["jewellery"]:
            raise ValueError(f"{ctx}: {core['name']} cannot be socketed in jewellery")
        if item.get("unique") and not core["unique_items"]:
            raise ValueError(f"{ctx}: {core['name']} cannot be socketed in a unique item")
        found = soc.limit_key(core_id)
        if found is not None:
            key, limit = found
            limits[key] = (limits.get(key, (0, limit))[0] + 1, limit)
        percent = scale.get(core["type"], 100)
        matching = soc.rows_for(core_id, classes + also if core["type"] == "SoulCore" else classes)
        if not matching:
            raise ValueError(f"{ctx}: {core['name']} has no stats for the item class {cls} (the client: this core cannot be socketed in this item class)")
        # Bonded lines: the node gate (Runes and Idols), and per item the Idol unlock of another core (an Idol other than its source).
        live = bonded or (unlock and core["type"] == "Idol" and n not in unlock_source)
        applied = set()
        refused_by = {}
        for row in matching:
            for kind, pairs in (("", row["stats"]), (":bonded", row["bonded"])):
                for stat, value in pairs:
                    source = f"item:{slot}:socket{n}:{core_id}{kind}"
                    if kind and not live:
                        inactive.append({"source": source, "stat": stat, "value": value,
                                         "reason": f"Bonded: needs an allocated node with {soc.gate['stat']}"
                                                   + (f" or {soc.idol_unlock_stat} from another core in this item" if core["type"] == "Idol" else "")})
                        continue
                    if stat == soc.idol_unlock_stat:
                        continue  # read above: it unlocks the other Idols of this item and gives nothing itself
                    scaled, rest = divmod(value * percent, 100)
                    if rest:
                        refusals.append({"source": source, "stat": stat, "value": value,
                                         "reason": f"effect {percent}% gives a fractional value; the client gives no rounding"})
                        refused_by.setdefault(source, []).append(stat)
                        continue
                    socketed.append((source, stat, scaled))  # whatever the lexicon makes of it
                    mod_rows, mod_local, mod_refused = [], [], []
                    if stat in _LOCAL_ARMOUR and scope == "all" and is_armour:
                        mod_rows += [{"source": source, "stat": stat, "name": name, "kind": k, "value": scaled,
                                      "damage_types": None, "tags_required": (), "keywords_required": ()}
                                     for name, k in _LOCAL_ARMOUR[stat]]
                    elif stat in _LOCAL and block is not None:
                        mod_local.append((stat, scaled))
                    elif stat in _LOCAL or (stat in _LOCAL_ARMOUR and scope == "all"):
                        mod_refused.append({"source": source, "stat": stat, "value": scaled,
                                            "reason": f"local stat on {slot} ({base_id}), which has no such block"})
                    else:
                        _derived_rows(soc.derived, stat, scaled, source, mod_rows, mod_refused)
                    refusals += mod_refused
                    if mod_refused:
                        refused_by.setdefault(source, []).extend(r["stat"] for r in mod_refused)
                    if mod_rows or mod_local:
                        applied.add(source)  # as a mod: a source that gives nothing is a refusal only, not a partial one
                    rows += mod_rows
                    for st, v in mod_local:
                        _add_local(block, st, v, source)
        partial.update({src: stats for src, stats in refused_by.items() if src in applied})


def _item_property(props, stat, value, item, worn, soc, block, source, mod_rows, mod_local, mod_refused):
    """One stat of the item properties vocabulary (`catalog.item_properties`): rows, a local weapon stat, a refusal with its
    reason, or nothing when another reader takes it (requirements, quality limits, the effect of socketed items)."""
    from . import client_stats
    if stat in item_properties.SCALED:
        reason = props.reason(stat)
        if reason is None:
            kind, result = props.scaled[stat]
            try:
                n = props.count(kind, item, worn, soc)
            except ValueError as exc:
                reason = str(exc)
            else:
                if n:
                    mod_rows += client_stats.rows(stat, value * n, source, result)
                return
        mod_refused.append({"source": source, "stat": stat, "value": value, "reason": reason})
    elif stat in props.quality:
        quality = item.get("quality", 0)
        if block is None:
            mod_refused.append({"source": source, "stat": stat, "value": value,
                                "reason": f"alternate weapon quality on {item['slot']} ({item['base_id']}), which has no weapon block"})
        elif type(quality) is not int or quality < 0:
            raise ValueError(f"{source}: quality {quality!r} must be a whole number of percent")
        else:
            local, amount = props.quality_value(stat, value, quality)
            if amount:
                mod_local.append((local, amount))
    elif props.reason(stat) is not None:
        mod_refused.append({"source": source, "stat": stat, "value": value, "reason": props.reason(stat)})


def _derived_rows(derived, stat, value, source, mod_rows, mod_refused):
    """Append the lexicon rows of one stat to mod_rows, or its refusal to mod_refused."""
    from . import client_stats
    if derived is None:
        raise ValueError("gear index has no client stat text (use catalog.gear.load on a gear_mods/2 snapshot)")
    result = derived.get(stat) or {"templates": None, "reason": NO_STAT_TEXT}
    if result["templates"]:
        mod_rows += client_stats.rows(stat, value, source, result)
    else:
        mod_refused.append({"source": source, "stat": stat, "value": value, "reason": result["reason"]})


def _add_local(block, stat, value, source):
    field, extra = _LOCAL[stat]
    if field == "added":
        pair = block["added"].setdefault(extra[0], [None, None])
        pair[extra[1]] = (pair[extra[1]] or 0) + value
    else:
        block[field] += value
    if source not in block["sources"]:
        block["sources"].append(source)


SCHEMA2 = "catalog.gear_mods/2"  # `stat_text`: the client text of every stat on an item mod (typed-hit/6)
RETIRED = "catalog.gear_mods/1"  # a hand stat table instead of the lexicon: no longer read
_ROW_KEYS = ("Id", "IsLocal", "IsWeaponLocal", "Semantic")


def capture(install, tools):
    from . import client_stats
    build, versions, digest, raw = read_tables(install, tools, extended=True)
    index = project_item_mods(raw["tables"])
    out = {"schema": SCHEMA2,
           "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                       "files": raw["files"], "bundles": raw["bundles"]},
           "mods": [index[m] for m in sorted(index)]}
    _, _, _, wide = read_tables(install, tools, stats=True)
    data = client_stats.project(wide)
    wanted = sorted({s for m in index.values() for s, _ in m["stats"]})
    out["stat_text"] = {s: {"row": ({k: data["stats"][s][k] for k in _ROW_KEYS} if s in data["stats"] else None),
                            "entry": data["text"].get(s)} for s in wanted}
    return out


class GearIndex(dict):
    """{mod_id: mod} plus `derived`: {stat id: client_stats.derive() result} for the stats on the mods."""

    derived: dict
    socketables = None  # opt-in `catalog.socketables.Socketables`: the item's `soul_cores` are then applied
    legacy = None  # opt-in `catalog.mages_legacy` snapshot: the unique belt's legacy lines are then expanded
    itemprops = None  # opt-in `catalog.item_properties.ItemProperties` (#352): per-socket, per-corrupted-item and quality stats are then read


def load(snapshot, digest, only=None, lexicon=1):
    """Validate a captured gear_mods/2 snapshot and return its GearIndex {mod_id: mod}.

    `derived` holds the lexicon's result per stat. only: a set of stat ids, any other stat is refused as not pinned
    (an audit reproducing an older stat list). lexicon: the stat lexicon version. A gear_mods/1 snapshot is refused."""
    if isinstance(snapshot, dict) and snapshot.get("schema") == RETIRED:
        raise ValueError(f"{RETIRED} is retired: capture {SCHEMA2}")
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA2
            or not isinstance(snapshot.get("mods"), list) or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale gear mods snapshot")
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
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
