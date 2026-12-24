"""The base damage an attack brings itself in place of a weapon's, read from the client (#391, standard mode).

`skills`: per effect and stat set the hidden weapon stats of a hand: its damage range by type, its attack duration and its critical chance, what it
adds per 15 (or 5) of the worn shield's Armour or Evasion, `replaces`, whether it takes the place of the unarmed stats of that hand, and `any_weapon`,
whether the skill asks for no weapon. A later stat set holds those of the first that it does not ignore. `unarmed_crit_raw`: the critical chance of an
empty hand in hundredths of a percent, from the character's object template. `casters`: {base id and base name: class} of the weapons no attack uses.
The rules are in `combat.weapon_needs`. See docs/specs/weapon-needs.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from .open_skills import _gem_effects

SCHEMA = "catalog.weapon_needs/1"
CASTERS = ("Wand", "Staff", "Sceptre")
CHARACTER = "metadata/characters/character.ot"
_CRIT = re.compile(r"^\s*unarmed_base_critical_strike_chance\s*=\s*(\d+)\s*$", re.M)
_RANGE = re.compile(r"^(main|off)_hand_weapon_(minimum|maximum)_(physical|fire|cold|lightning|chaos)_damage$")
_PER = re.compile(r"^off_hand_(minimum|maximum)_added_(physical|fire)_damage_per_(\d+)_shield_(armour|evasion|armour_and_evasion)(?:_rating)?$")
_TIME = re.compile(r"^(main|off)_hand_base_weapon_attack_duration_ms$")
_CRITS = re.compile(r"^(main|off)_hand_weapon_critical_strike_chance$")
_REPLACES = re.compile(r"^replace_(main|off)_hand_unarmed_attack_stats_with_\w+_type$")
_FREE = re.compile(r"^(any_weapon_type_allowed|ignore_skill_weapon_restrictions)$")
_ANY = (_RANGE, _PER, _TIME, _CRITS, _REPLACES, _FREE)
TABLES = (("Stats", ("Id",)), ("GemEffects", ("GrantedEffect", "AdditionalGrantedEffects")),
          ("ItemClasses", ("Id",)), ("BaseItemTypes", ("Id", "Name", "ItemClass")),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets")),
          ("GrantedEffectStatSets", ("ImplicitStats", "ConstantStats", "ConstantStatsValues", "IgnoredStats")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "FloatStats", "BaseResolvedValues", "AdditionalStats", "AdditionalStatsValues")))


def _values(tables):
    """({stat set row: {stat: {"base": constant, "levels": {gem level: value}}}} of the stats read here."""
    names = {i: s["Id"] for i, s in enumerate(tables["Stats"]) if any(p.match(s["Id"]) for p in _ANY)}
    out = {}

    def add(row, stats, values, level=None):
        for s, v in zip(stats or (), values or ()):
            if s in names:
                held = out.setdefault(row, {}).setdefault(names[s], {"base": 0, "levels": {}})
                if level is None:
                    held["base"] += v
                else:
                    held["levels"][level] = held["levels"].get(level, 0) + v

    for i, r in enumerate(tables["GrantedEffectStatSets"]):
        add(i, r["ImplicitStats"], [1] * len(r["ImplicitStats"] or ()))
        add(i, r["ConstantStats"], r["ConstantStatsValues"])
    for r in tables["GrantedEffectStatSetsPerLevel"]:
        add(r["StatSet"], r["FloatStats"], r["BaseResolvedValues"], str(r["GemLevel"]))
        add(r["StatSet"], r["AdditionalStats"], r["AdditionalStatsValues"], str(r["GemLevel"]))
    return out


def _shaped(held):
    """One stat set's stats as {"ranges": {hand: {type: [min, max]}}, "per_shield": [[type, rating, step, min, max]], "attack_ms", "crit_raw",
    "replaces": {hand: ...}}, without the empty ones."""
    ranges, per, out = {}, {}, {}
    for stat, value in sorted(held.items()):
        if m := _RANGE.match(stat):
            ranges.setdefault(m[1], {}).setdefault(m[3], {})[m[2]] = value
        elif m := _PER.match(stat):
            per.setdefault((m[2], m[4], int(m[3])), {})[m[1]] = value
        elif m := _TIME.match(stat):
            out.setdefault("attack_ms", {})[m[1]] = value["base"]
        elif m := _CRITS.match(stat):
            out.setdefault("crit_raw", {})[m[1]] = value["base"]
        elif m := _REPLACES.match(stat):
            out.setdefault("replaces", []).append(m[1])
        elif _FREE.match(stat):
            out["any_weapon"] = True
    if any(set(x) != {"minimum", "maximum"} for x in (*per.values(), *(t for hand in ranges.values() for t in hand.values()))):
        raise ValueError("a damage range of a hand without its least or its most")
    if ranges:
        out["ranges"] = {hand: {t: [x["minimum"], x["maximum"]] for t, x in types.items()} for hand, types in ranges.items()}
    if per:
        out["per_shield"] = [[*key, x["minimum"], x["maximum"]] for key, x in sorted(per.items())]
    return out


def project(tables, template):
    found, sets, effects = _values(tables), tables["GrantedEffectStatSets"], tables["GrantedEffects"]
    names, out = [s["Id"] for s in tables["Stats"]], {}
    for e in _gem_effects(tables):
        rows = [effects[e]["StatSet"], *(effects[e]["AdditionalStatSets"] or ())]
        first, own = found.get(rows[0], {}), {}
        for n, row in enumerate(rows, 1):
            ignored = {names[s] for s in sets[row]["IgnoredStats"] or ()} if n > 1 else set()
            kept, mine = {s: v for s, v in first.items() if s not in ignored} if n > 1 else {}, found.get(row, {})
            if twice := {s for s in set(kept) & set(mine) if not (_REPLACES.match(s) or _FREE.match(s))}:
                raise ValueError(f"{effects[e]['Id']}, stat set {n}: states {sorted(twice)} beside the first stat set")
            if shaped := _shaped({**kept, **mine}):
                own[str(n)] = shaped
        if own:
            out[effects[e]["Id"]] = own
    crit = _CRIT.findall(template)
    if len(crit) != 1:
        raise ValueError("the character template states no single unarmed critical chance")
    classes, casters = [c["Id"] for c in tables["ItemClasses"]], {}
    for b in tables["BaseItemTypes"]:
        kind = None if b["ItemClass"] is None else classes[b["ItemClass"]]
        for key in (b["Id"], b["Name"]) if kind in CASTERS else ():
            if casters.setdefault(key, kind) != kind:
                raise ValueError(f"{key} names bases of two classes")
    return {"skills": dict(sorted(out.items())), "unarmed_crit_raw": int(crit[0]), "casters": dict(sorted(casters.items()))}


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (CHARACTER,), TABLES)
    return {"schema": SCHEMA, "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                                          "files": raw["files"], "bundles": raw["bundles"]},
            **project(raw["tables"], raw["contents"][CHARACTER])}


def load(snapshot, snapshot_hash):
    if not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != snapshot_hash:
        raise ValueError("invalid or stale weapon needs snapshot")
    return {k: snapshot[k] for k in ("skills", "unarmed_crit_raw", "casters")}
