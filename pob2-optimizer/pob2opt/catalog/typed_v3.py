"""Typed damage snapshot with base critical chance columns per level and part (typed_damage/3)."""
from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .damage_levels import _get, _table
from .hit_supports import project_supports
from .stat_sets import project_parts
from .typed_damage import build

SUPPORTS_CATALOG = "v3"


def _raw(row, key, what, signed=False):
    # Later sets store offsets to the primary value, which can be negative.
    v = _get(row, key, what)
    if type(v) is not int or (v < 0 and not signed):
        raise ValueError(f"{what}: {key} must be a nonnegative int")
    return v


def _entry(effect_id, level, part, own, base, tables):
    """Raw columns in hundredths of a percent and the skill critical strike chance.

    Primary set: AttackCritChance when nonzero. Later sets: base plus set AttackCritChance
    when the set's own value is nonzero. SpellCritChance is recorded and not read.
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
    # The skill crit chance is AttackCritChance when nonzero, else SpellCritChance
    # (e.g. Arc 900 -> 9). Later sets add the base value.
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


def capture(install, tools, supports=SUPPORTS_CATALOG, links2=False):
    """The typed_damage/3 snapshot. supports: "v3" (typed-hit/8, supports read by the stat id grammar and the client stat text) or
    "v4" (opt-in: v3 plus usage conditions, distance ramps and cost multipliers, docs/specs/client-score.md). "v1" and "v2" are retired.
    links2 (#313): catalog.typed_damage/4, /3 with the additional effects of gems (`gem_links2`) in levels, requirements and parts."""
    if supports in ("v1", "v2"):
        raise ValueError(f"support catalog {supports} is retired; use 'v3'")
    if supports not in ("v3", "v4"):
        raise ValueError(f"unknown support catalog {supports!r}")
    inputs = read_tables(install, tools, typed3=True, links2=links2)
    data = build(inputs, "catalog.typed_damage/4" if links2 else "catalog.typed_damage/3", links2=links2)
    tables = inputs[-1]["tables"]
    from . import client_stats
    client = client_stats.load_support(client_stats.capture(install, tools), client_stats.capture_support(install, tools))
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
