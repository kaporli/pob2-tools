"""Typed damage snapshot with base critical chance columns per level and part (typed_damage/3)."""
from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .damage_levels import _get, _table
from .hit_supports import project_supports
from .stat_sets import project_parts
from .typed_damage import build

SUPPORTS_CATALOG = "v2"


def _raw(row, key, what, signed=False):
    # Later sets store offsets to the primary value, which can be negative.
    v = _get(row, key, what)
    if type(v) is not int or (v < 0 and not signed):
        raise ValueError(f"{what}: {key} must be a nonnegative int")
    return v


def _entry(effect_id, level, part, own, base, tables):
    """Raw columns in hundredths of a percent and the value PoB skills.lua exports as critChance.

    Primary set: AttackCritChance when nonzero. Later sets: base plus set AttackCritChance
    when the set's own value is nonzero. SpellCritChance is recorded, PoB does not read it.
    """
    entry = {"effect_id": effect_id, "level": level, "part": part,
             "attack_raw": None, "spell_raw": None, "crit_raw": None}
    if own is None:
        return entry
    rows = _table(tables, "GrantedEffectStatSetsPerLevel")
    w = f"GrantedEffectStatSetsPerLevel[{own}]"
    row = rows[own]
    entry["attack_raw"] = _raw(row, "AttackCritChance", w, signed=part > 1)
    entry["spell_raw"] = _raw(row, "SpellCritChance", w, signed=True)
    # PoB critChance equals AttackCritChance when nonzero, else SpellCritChance
    # (checked against PoB 2e216b1 exports, e.g. Arc 900 -> 9). Later sets add the base value.
    for key, raw in (("AttackCritChance", entry["attack_raw"]), ("SpellCritChance", entry["spell_raw"])):
        if raw:
            entry["crit_raw"] = raw
            if part > 1:
                if base is None:
                    raise ValueError(f"{w}: set crit chance without a primary row")
                entry["crit_raw"] += _raw(rows[base], key, f"GrantedEffectStatSetsPerLevel[{base}]")
            break
    return entry


def project_crit(tables, levels, parts):
    """One entry per level (part 1) and per additional part."""
    out = []
    for lv in levels:
        out.append(_entry(lv["effect_id"], lv["level"], 1, lv["stat_level_row"], None, tables))
    primary = {(lv["effect_id"], lv["level"]): lv["stat_level_row"] for lv in levels}
    for p in parts:
        out.append(_entry(p["effect_id"], p["level"], p["part"], p["stat_level_row"],
                          primary[p["effect_id"], p["level"]], tables))
    return out


def capture(install, tools, supports=SUPPORTS_CATALOG):
    """The typed_damage/3 snapshot. supports: "v2" (the default, the pinned snapshot) or "v3" (typed-hit/8: supports read by
    the stat id grammar, with the client stat text where a scope word needs it)."""
    if supports not in ("v2", "v3"):
        raise ValueError(f"unknown support catalog {supports!r}")
    inputs = read_tables(install, tools, typed3=True)
    data = build(inputs, "catalog.typed_damage/3")
    tables = inputs[-1]["tables"]
    client = None
    if supports == "v3":
        from . import client_stats
        client = client_stats.load(client_stats.capture(install, tools))
    data["supports"] = project_supports(tables, catalog=supports, client=client)
    data["parts"] = project_parts(tables, data["levels"])
    data["crit"] = project_crit(tables, data["levels"], data["parts"])
    data["supports_catalog"] = supports
    return data


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
