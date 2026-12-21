"""Flask and charm bases, charges, buffs and mods from the client (#332). Opt-in snapshot `catalog.flasks/1`.

Client tables read: Flasks (Life and Mana recovery, recovery time, utility buffs), ComponentCharges (maximum charges and
charges used per use, keyed by the base's metadata path), UtilityFlaskBuffs and BuffDefinitions (the stats a charm grants
while it lasts), BaseItemTypes (the implicit mods of a charm base: its use trigger), ItemClasses, Mods of the flask domain
(domain 2: every flask and charm affix and unique line) and KeywordPopups (how many charges a kill grants, and monster Power).
Nothing here comes from a build tool. A value the client text does not give is refused at capture, never filled in.

Units: `recovery_time` is the client's integer (tenths of a second: the item text reads "Recovers N Life over S Seconds").
The client has no constant for the unit; the engine reads it as tenths and `docs/specs/flasks.md` records the check.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from .weapons import _field, _idx, _int, _row, _str, _table

SCHEMA = "catalog.flasks/1"
FLASK_DOMAIN = 2  # client ModDomains.FLASK (enum index 2 in the pinned schema)
KINDS = {"LifeFlask": "life", "ManaFlask": "mana", "UtilityFlask": "charm"}
GENERATIONS = {1: "prefix", 2: "suffix", 3: "unique"}
TABLES = (
    ("Flasks", ("BaseItemType", "Name", "Type", "LifePerUse", "ManaPerUse", "RecoveryTime", "RecoveryTime2", "GrantedEffect",
                "UtilityBuff")),
    ("ComponentCharges", ("BaseItemTypesKey", "MaxCharges", "PerCharge", "MaxCharges2", "PerCharge2")),
    ("UtilityFlaskBuffs", ("BuffDefinition", "StatValues", "StatValues2")),
    ("BuffDefinitions", ("Id", "Stats")),
    ("BaseItemTypes", ("Id", "Name", "ItemClass", "Implicit_Mods")),
    ("ItemClasses", ("Id",)),
    ("Stats", ("Id",)),
    ("Mods", ("Id", "Domain", "GenerationType", "Level", "Stat1", "Stat2", "Stat3", "Stat4", "Stat5", "Stat6", "Stat7", "Stat8",
              "Stat1Value", "Stat2Value", "Stat3Value", "Stat4Value", "Stat5Value", "Stat6Value", "Stat7Value", "Stat8Value")),
    ("KeywordPopups", ("Id", "Definition")),
)
RARITIES = ("normal", "magic", "rare", "unique")
_POWER_LINE = re.compile(r"^(Normal|Magic|Rare):\s*(\d+)\s*$", re.M)
_UNIQUE_POWER = re.compile(r"Unique monsters always have (\d+) Power")
_FLASK_LINE = re.compile(r"\[Rarity\|(Normal|Magic|Rare|Unique)\](?: and \[Rarity\|(Unique)\])? enemies grant Flask charges equal to "
                         r"(half their|their|twice their) \[Power\]")
_SHARE = {"half their": 0.5, "their": 1.0, "twice their": 2.0}
_CHARM_SHARE = re.compile(r"Charm charges can be regained by killing monsters, granting charges equal to half of the monster's \[Power\]")
_CHARM_SLOTS = re.compile(r"maximum number of Charm slots is capped at (\d+)")


def charge_rules(popups: dict) -> dict:
    """The kill charge rules, read from the client's Flask, Charm and Power glossary text. Refuses text it cannot read."""
    flask, charm, power = (popups.get(k) for k in ("Flask", "Charm", "Power"))
    if not (flask and charm and power):
        raise ValueError("KeywordPopups Flask, Charm and Power are required")
    mult = {m[0].lower(): int(m[1]) for m in _POWER_LINE.findall(power)}
    u = _UNIQUE_POWER.search(power)
    if set(mult) != {"normal", "magic", "rare"} or not u:
        raise ValueError("KeywordPopups Power: rarity multipliers not found")
    mult["unique"] = int(u[1])
    share = {}
    for m in _FLASK_LINE.finditer(flask):
        for r in (m[1], m[2]):
            if r:
                share[r.lower()] = _SHARE[m[3]]
    if set(share) != set(RARITIES):
        raise ValueError("KeywordPopups Flask: charges per kill by rarity not found")
    if not _CHARM_SHARE.search(charm):
        raise ValueError("KeywordPopups Charm: charges per kill not found")
    slots = _CHARM_SLOTS.search(charm)
    return {"power_by_rarity": mult, "flask_share_of_power": share, "charm_share_of_power": 0.5,
            "charm_slots_cap": int(slots[1]) if slots else None}


def project(tables: dict) -> dict:
    """{bases, mods, charge_rules} from the client tables. Sorted by id."""
    fl, cc = _table(tables, "Flasks"), _table(tables, "ComponentCharges")
    ub, bd = _table(tables, "UtilityFlaskBuffs"), _table(tables, "BuffDefinitions")
    bt, ic, st, md = (_table(tables, n) for n in ("BaseItemTypes", "ItemClasses", "Stats", "Mods"))
    stat_id = lambda i, ctx: _str(_field(_row(st, _idx(i, len(st), ctx), "Stats"), "Id", "Stats"), "Stats.Id")  # noqa: E731
    charges = {}
    for i, r in enumerate(cc):
        ctx = f"ComponentCharges[{i}]"
        key = _str(_field(r, "BaseItemTypesKey", ctx), ctx)
        vals = tuple(_int(_field(r, c, ctx), f"{ctx}.{c}") for c in ("MaxCharges", "PerCharge", "MaxCharges2", "PerCharge2"))
        if vals[:2] != vals[2:] or key in charges:
            raise ValueError(f"{ctx}: the two charge pairs differ or the base repeats")
        charges[key] = vals[:2]
    mods = {}
    for i in range(len(md)):
        ctx = f"Mods[{i}]"
        r = _row(md, i, "Mods")
        mods[i] = (_str(_field(r, "Id", ctx), ctx + ".Id"), r, ctx)
    bases = []
    for i, r in enumerate(fl):
        ctx = f"Flasks[{i}]"
        b = _idx(_field(r, "BaseItemType", ctx), len(bt), ctx + ".BaseItemType")
        base = _row(bt, b, "BaseItemTypes")
        base_id = _str(_field(base, "Id", f"BaseItemTypes[{b}]"), "BaseItemTypes.Id")
        cls = _str(_field(_row(ic, _idx(_field(base, "ItemClass", ctx), len(ic), ctx), "ItemClasses"), "Id", "ItemClasses"), "Id")
        if cls not in KINDS:
            raise ValueError(f"{ctx}: item class {cls!r} is not a flask or charm class")
        if base_id not in charges:
            raise ValueError(f"{ctx}: no ComponentCharges row for {base_id}")
        time, time2 = (_int(_field(r, c, ctx), f"{ctx}.{c}") for c in ("RecoveryTime", "RecoveryTime2"))
        if time != time2:
            raise ValueError(f"{ctx}: RecoveryTime and RecoveryTime2 differ")
        buffs = []
        for u in _field(r, "UtilityBuff", ctx) or []:
            ur = _row(ub, _idx(u, len(ub), ctx + ".UtilityBuff"), "UtilityFlaskBuffs")
            bdef = _row(bd, _idx(_field(ur, "BuffDefinition", ctx), len(bd), ctx), "BuffDefinitions")
            ids = [stat_id(s, ctx) for s in _field(bdef, "Stats", ctx) or []]
            values = [_int(v, ctx) for v in _field(ur, "StatValues", ctx) or []]
            if len(ids) != len(values):
                raise ValueError(f"{ctx}: a buff has {len(ids)} stats and {len(values)} values")
            buffs.append({"id": _str(_field(bdef, "Id", ctx), ctx), "stats": [[s, v] for s, v in zip(ids, values)]})
        implicit = []
        for m in _field(base, "Implicit_Mods", ctx) or []:
            mid, mr, mctx = mods[_idx(m, len(md), ctx)]
            implicit.append(mid)
        bases.append({"id": base_id, "name": _str(_field(r, "Name", ctx), ctx), "item_class": cls, "kind": KINDS[cls],
                      "life": _int(_field(r, "LifePerUse", ctx), ctx), "mana": _int(_field(r, "ManaPerUse", ctx), ctx),
                      "recovery_time": time, "max_charges": charges[base_id][0], "charges_used": charges[base_id][1],
                      "buffs": buffs, "implicit_mods": implicit})
    out_mods = []
    for i, (mid, r, ctx) in mods.items():
        if _int(_field(r, "Domain", ctx), ctx) != FLASK_DOMAIN:
            continue
        stats = []
        for n in range(1, 9):
            ref = _field(r, f"Stat{n}", ctx)
            if ref is None:
                continue
            rng = _field(r, f"Stat{n}Value", ctx)
            if not isinstance(rng, list) or len(rng) != 2 or not all(type(x) is int for x in rng):
                raise ValueError(f"{ctx}.Stat{n}Value: expected [min, max]")
            stats.append([stat_id(ref, ctx), rng])
        gen = _int(_field(r, "GenerationType", ctx), ctx)
        out_mods.append({"id": mid, "generation": GENERATIONS.get(gen, str(gen)), "level": _int(_field(r, "Level", ctx), ctx),
                         "stats": stats})
    popups = {_str(_field(p, "Id", "KeywordPopups"), "Id"): _field(p, "Definition", "KeywordPopups")
              for p in _table(tables, "KeywordPopups")}
    return {"bases": sorted(bases, key=lambda b: b["id"]), "mods": sorted(out_mods, key=lambda m: m["id"]),
            "charge_rules": charge_rules(popups)}


def capture(install, tools) -> dict:
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                        "bundles": raw["bundles"]},
            **project(raw["tables"])}


class Flasks:
    """Validated snapshot: `bases` and `mods` by id, `charge_rules`, `by_name` (name -> base ids)."""

    def __init__(self, snapshot):
        self.bases = {b["id"]: b for b in snapshot["bases"]}
        self.mods = {m["id"]: m for m in snapshot["mods"]}
        self.charge_rules = snapshot["charge_rules"]
        self.by_name = {}
        for b in snapshot["bases"]:
            self.by_name.setdefault(b["name"], []).append(b["id"])

    def base(self, key):
        """The base whose id or unique name is `key`; ValueError when unknown or ambiguous."""
        if key in self.bases:
            return self.bases[key]
        ids = self.by_name.get(key, [])
        if len(ids) != 1:
            raise ValueError(f"flask base {key!r}: {len(ids)} client rows")
        return self.bases[ids[0]]


def load(snapshot, digest) -> Flasks:
    """Validate a captured snapshot (schema, hash, row shape) and return its index."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("bases"), list) or not isinstance(snapshot.get("mods"), list)
            or not isinstance(snapshot.get("charge_rules"), dict)):
        raise ValueError("invalid or stale flasks snapshot")
    keys = {"id", "name", "item_class", "kind", "life", "mana", "recovery_time", "max_charges", "charges_used", "buffs",
            "implicit_mods"}
    for b in snapshot["bases"]:
        if not isinstance(b, dict) or set(b) != keys or b["kind"] not in KINDS.values():
            raise ValueError("invalid flask base row")
    for m in snapshot["mods"]:
        if not isinstance(m, dict) or set(m) != {"id", "generation", "level", "stats"}:
            raise ValueError("invalid flask mod row")
    return Flasks(snapshot)
