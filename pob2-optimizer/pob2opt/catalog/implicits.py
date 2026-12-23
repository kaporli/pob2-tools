from __future__ import annotations

import math
from typing import Any

from .weapons import _field, _idx, _int, _row, _str, _table

__all__ = ["project_implicits", "weapon_ignored_stats", "weapon_ranges"]

_STAT_COUNT = 8
_PREFIX = "local_weapon_implicit_hidden_%_base_damage_is_"
_ELEMENTS = ("fire", "cold", "lightning", "chaos")
_CONVERSIONS = {f"{_PREFIX}{e}": e for e in _ELEMENTS}

# Applied: fixed hidden added pairs, the only added form the engine reads.
_ADDED = {f"local_weapon_implicit_hidden_added_{end}_{e}_damage": (end, e)
          for e in _ELEMENTS for end in ("minimum", "maximum")}
# Plain pairs occur only on Storm Blade bases at 0..0 and the engine ignores them.
_PLAIN_ADDED = frozenset(f"local_{end}_added_{e}_damage"
                         for e in _ELEMENTS for end in ("minimum", "maximum"))

# Neutral: cannot change the base hit range of one connected, unconditional hit
# (range, stun, leech, ward, block, spirit, sockets, ailment and on-kill chances,
# aura grants, display). Recorded on the result, never applied.
_NEUTRAL = frozenset({
    "local_+%_weapon_range",
    "local_hit_damage_stun_multiplier_+%",
    "local_life_leech_from_physical_damage_permyriad",
    "dummy_display_stat_bejewelled_base",
    "local_item_max_sockets_+",
    "base_maximum_ward",
    "additional_block_%",
    "base_spirit_from_equipment",
    "local_maim_on_hit_%",
    "local_projectile_speed_+%",
    "faster_burn_%",
    "faster_bleed_%",
    "parry_duration_ms_+",
    "local_refresh_bleeding_duration_on_hit_%_chance",
    "local_chance_to_inflict_bleeding_%_with_ambushing_skills",
    "local_weapon_purifies_corpse_on_killing_blow_chance_%",
    "chance_to_intimidate_enemies_in_presence_on_killing_blow_%",
    "base_life_gained_on_enemy_death",
    "local_aura_grant_%_base_attack_damage_to_nearby_allies",
    "local_has_X_sockets",  # X is part of the client stat id
    "gain_X_glory_when_an_enemy_is_killed",
})

# Known hit modifiers not modeled: refused so the base is excluded, not mis-scored.
_CRIT = frozenset({"local_critical_strike_multiplier_+"})
_UNMODELED = frozenset({
    "attack_area_of_effect_+%",
    "local_additional_attack_chain_chance_%",
    "chance_to_fire_1_additional_projectile_%_with_rollover_with_bow_attacks",
    "local_damage_lucky_with_ambushing_skills",
    "local_weapon_implicit_strikes_are_vampirically_boosted_once_every_x_ms",
    "local_weapon_implicit_strikes_are_ancestral_boosted_once_every_x_ms",
    "buried_blade_is_ancestrally_boosted",
    "ambushing_strikes_are_lunaris_boosted",
    "repeat_last_step_of_combo_attack",
    "melee_splash",
    "empowered_slam_aftershock_chance_%",
    "base_damage_%_deflected",
    # Lower enemy mitigation for later hits, which the replay models.
    "local_crush_on_hit",
    "local_apply_X_armour_break_on_hit",
})


# Opt-in, derived from the skill's client tags: a weapon base stat that only affects skills with a tag cannot change a hit of a
# skill without it. The implicit "Projectile Attacks Chain an additional time" is the chain stat; a melee strike has no Projectile tag.
NEEDS_TAG = {"local_additional_attack_chain_chance_%": "Projectile"}


def neutral_for(skill_tags) -> frozenset:
    """The weapon stat ids (in `_UNMODELED`) that a skill with these client tags cannot be affected by."""
    return frozenset(stat for stat, tag in NEEDS_TAG.items() if tag not in skill_tags)


def _sint(v: Any, ctx: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{ctx}: expected integer, got {v!r}")
    return v


def _list(v: Any, ctx: str) -> list:
    if not isinstance(v, (list, tuple)):
        raise ValueError(f"{ctx}: must be a list")
    return list(v)


def _project_mod(mods: list, stats: list, row: int) -> dict:
    ctx = f"Mods[{row}]"
    mod = _row(mods, row, "Mods")
    mod_id = _str(_field(mod, "Id", ctx), ctx + ".Id")
    granted = _list(_field(mod, "GrantedEffectsPerLevel", ctx), ctx + ".GrantedEffectsPerLevel")
    for g in granted:
        _int(g, ctx + ".GrantedEffectsPerLevel")
    out = []
    for n in range(1, _STAT_COUNT + 1):
        ref = _field(mod, f"Stat{n}", ctx)
        if ref is None:
            continue
        sctx = f"{ctx}.Stat{n}"
        srow = _idx(ref, len(stats), sctx)
        stat_id = _str(_field(_row(stats, srow, "Stats"), "Id", f"Stats[{srow}]"), f"Stats[{srow}].Id")
        rng = _list(_field(mod, f"Stat{n}Value", ctx), sctx + "Value")
        if len(rng) != 2:
            raise ValueError(f"{sctx}Value: expected [min, max]")
        lo, hi = _sint(rng[0], sctx + "Value"), _sint(rng[1], sctx + "Value")
        if hi < lo:
            raise ValueError(f"{sctx}Value: invalid range {lo}..{hi}")
        out.append({"stat_id": stat_id, "min": lo, "max": hi})
    return {"mod_row": row, "mod_id": mod_id, "granted": bool(granted), "stats": out}


def project_implicits(tables: dict, weapons: list) -> list:
    mods = _table(tables, "Mods")
    stats = _table(tables, "Stats")
    if not isinstance(weapons, (list, tuple)):
        raise ValueError("weapons must be a list")
    rows: set = set()
    for i, w in enumerate(weapons):
        ctx = f"weapons[{i}]"
        for r in _list(_field(w, "implicit_rows", ctx), ctx + ".implicit_rows"):
            rows.add(_idx(r, len(mods), ctx + ".implicit_rows"))
    return [_project_mod(mods, stats, r) for r in sorted(rows)]




# Weapon implicit mods the client gives no stats: they only display a line (the trap tool names its trap skill).
DISPLAY_ONLY = ("TrapImplicitDisplay",)


def _resolve(weapon: dict, mods: dict, neutral=frozenset(), display=frozenset()) -> tuple:
    ctx = "weapon"
    dmin = _int(_field(weapon, "damage_min", ctx), ctx + ".damage_min")
    dmax = _int(_field(weapon, "damage_max", ctx), ctx + ".damage_max")
    if dmax < dmin:
        raise ValueError(f"{ctx}: invalid damage range {dmin}..{dmax}")
    rows = [_int(r, ctx + ".implicit_rows") for r in _list(_field(weapon, "implicit_rows", ctx), ctx + ".implicit_rows")]
    if len(set(rows)) != len(rows):
        raise ValueError(f"{ctx}: duplicate implicit mod")
    percent = None
    element = None
    added: dict = {}
    ignored: list = []
    for row in rows:
        if not isinstance(mods, dict) or row not in mods:
            raise ValueError(f"{ctx}: unknown implicit mod {row}")
        mod = mods[row]
        mctx = f"mod[{row}]"
        if _field(mod, "mod_row", mctx) != row or isinstance(mod["mod_row"], bool):
            raise ValueError(f"{mctx}: mod_row mismatch")
        granted = _field(mod, "granted", mctx)
        if not isinstance(granted, bool):
            raise ValueError(mctx + ".granted must be a bool")
        if granted:
            raise ValueError(f"{mctx}: granted effects unsupported")
        stats = _list(_field(mod, "stats", mctx), mctx + ".stats")
        if not stats:
            if str(mod.get("mod_id", "")).startswith(DISPLAY_ONLY) or mod.get("mod_id") in display:
                continue  # a trap tool's implicit names its trap skill in the item text and has no stat (#333)
            raise ValueError(f"{mctx}: no stats")
        for x in stats:
            stat_id = _str(_field(x, "stat_id", mctx), mctx + ".stat_id")
            lo = _sint(_field(x, "min", mctx), mctx + ".min")
            hi = _sint(_field(x, "max", mctx), mctx + ".max")
            if hi < lo:
                raise ValueError(f"{mctx}: invalid range {lo}..{hi}")
            if stat_id in _CONVERSIONS:
                if element is not None:
                    raise ValueError(f"{mctx}: multiple base damage conversions unsupported")
                if lo != hi:
                    raise ValueError(f"{mctx}: ambiguous roll {lo}..{hi}")
                if not 1 <= lo <= 100:
                    raise ValueError(f"{mctx}: percent {lo} outside 1..100")
                element, percent = _CONVERSIONS[stat_id], lo
            elif stat_id in _ADDED:
                end, kind = _ADDED[stat_id]
                if lo != hi or lo < 0:
                    raise ValueError("ambiguous local added damage")
                if (kind, end) in added:
                    raise ValueError(f"{mctx}: duplicate added {kind} damage")
                added[(kind, end)] = lo
            elif stat_id in _PLAIN_ADDED:
                raise ValueError(f"{mctx}: plain added damage is not read")
            elif stat_id in _NEUTRAL or stat_id in neutral:
                ignored.append(stat_id)
            elif stat_id in _CRIT:
                raise ValueError(f"{mctx}: crit modifier deferred to #232")
            elif stat_id in _UNMODELED:
                raise ValueError(f"{mctx}: unmodeled hit modifier stat {stat_id}")
            else:
                raise ValueError(f"{mctx}: unknown stat {stat_id}")
    out = {"physical": (dmin, dmax)}
    if element is not None:
        # Double arithmetic, so 29% of 100 floors to 28.
        rest, part = 1 - min(percent / 100, 1), percent / 100
        out = {"physical": (math.floor(dmin * rest), math.floor(dmax * rest)),
               element: (math.floor(dmin * part), math.floor(dmax * part))}
    for kind in _ELEMENTS:
        pair = [added.get((kind, end)) for end in ("minimum", "maximum")]
        if pair == [None, None] or pair == [0, 0]:  # a zero value is not a pair
            continue
        if None in pair or pair[0] > pair[1]:
            raise ValueError("ambiguous local added damage")
        base = out.get(kind, (0, 0))
        out[kind] = (base[0] + pair[0], base[1] + pair[1])
    return out, tuple(ignored)


def weapon_ranges(weapon: dict, mods: dict, neutral=frozenset(), display=frozenset()) -> dict:
    """The base hit ranges. neutral (opt-in): stat ids the caller declares cannot change this hit, skipped like `_NEUTRAL` ones.
    display (#391, opt-in): ids of mods without stats that only print a line (`catalog.open_skills`)."""
    return _resolve(weapon, mods, neutral, display)[0]


def weapon_ignored_stats(weapon: dict, mods: dict) -> tuple:
    """Neutral stat ids skipped for the base hit, in mod order."""
    return _resolve(weapon, mods)[1]
