"""Synthetic snapshots for the typed-hit tests."""
from pob2opt.catalog import passives as passive_catalog
from damage_fixtures import BOW, sets
from hand_stat_text import snapshot_text, stat_text

SLOT = "Weapon 1"
GEAR_MODS = {
    "AddPhys": [("local_minimum_added_physical_damage", (4, 6)), ("local_maximum_added_physical_damage", (8, 10))],
    "AddFire": [("local_minimum_added_fire_damage", (1, 2)), ("local_maximum_added_fire_damage", (3, 5))],
    "PhysInc": [("local_physical_damage_+%", (40, 49))],
    "AtkSpeed": [("local_attack_speed_+%", (5, 7))],
    "CritBase": [("local_critical_strike_chance", (101, 150))],
    "CritInc": [("local_critical_strike_chance_+%", (10, 15))],
    "Acc": [("local_accuracy_rating", (11, 20))],
    "RingFire": [("fire_damage_+%", (10, 20))],
    "Hybrid": [("base_cast_speed_+%", (5, 9)), ("base_maximum_mana", (10, 20))],
    "BadHybrid": [("local_accuracy_rating", (3, 4)), ("some_new_stat", (1, 2))],
    "WeaponCritMult": [("base_critical_strike_multiplier_+", (15, 25))],
    "WeaponAcc": [("accuracy_rating", (30, 40))],
    "Life": [("base_maximum_life", (10, 20))],
}


def passive_snapshot(*nodes, extra=None):
    return {"schema": passive_catalog.SCHEMA, "nodes": [
        {"graph_id": g, "id": f"n{g}", "name": f"Node {g}", "stats": [list(s) for s in stats]}
        for g, stats in nodes], "stat_text": snapshot_text(nodes, extra)}


def gear_snapshot():
    """A catalog.gear_mods/2 snapshot of GEAR_MODS: stat text from the hand-stat fixture (a stat it lacks is refused)."""
    stats = {s for v in GEAR_MODS.values() for s, _ in v}
    return {"schema": "catalog.gear_mods/2", "mods": [
        {"id": k, "level": 1, "granted": False, "stats": [[s, list(r)] for s, r in v]}
        for k, v in GEAR_MODS.items()], "stat_text": stat_text(stats)}


def wear(slot, base, *mods):
    return {"slot": slot, "base_id": base, "mods": [{"mod_id": m, "values": v} for m, v in mods]}


def crit_row(crit=None):
    return {"effect_id": "fire", "level": 1, "part": 1, "attack_raw": 0, "spell_raw": 0, "crit_raw": crit}


def damage(attack, crit=None, supports=(), spell=None):
    def conv(d):
        d["schema"] = "catalog.typed_damage/3"
        d["supports_catalog"] = "v2"
        d["crit"] = [crit_row(crit)]
        d["supports"] = list(supports)
        d["weapons"].append({**BOW, "base_id": "bow2", "weapon_row": 1, "base_row": 4})
    return sets(attack=attack, mut=conv, **({"spell": spell} if spell else {}))


NODES = (
    (1, [("damage_+%", 30)]), (2, [("fire_damage_+%", 10)]), (3, [("elemental_damage_+%", 20)]),
    (4, [("physical_damage_+%", 5)]), (5, [("attack_damage_+%", 15)]), (6, [("spell_damage_+%", 25)]),
    (7, [("elemental_damage_with_attack_skills_+%", 12)]), (8, [("critical_strike_chance_+%", 40)]),
    (9, [("spell_critical_strike_chance_+%", 50)]), (10, [("base_critical_strike_multiplier_+", 20)]),
    (11, [("accuracy_rating", 80)]), (12, [("accuracy_rating_+%", 10)]), (13, [("attack_speed_+%", 20)]),
    (14, [("base_cast_speed_+%", 30)]), (15, [("skill_speed_+%", 10)]), (16, [("base_strength", 10)]),
    (17, [("some_unknown_stat", 3), ("damage_+%", 1)]), (18, [("base_maximum_life", 5)]),
)


def conversions(*rows):
    """(snapshot, digest) of catalog.skill_conversions/1 with rows (effect_id, level, part, stat)."""
    from pob2opt.domain.identity import content_hash
    snap = {"schema": "catalog.skill_conversions/1", "sources": {},
            "rows": [{"effect_id": e, "level": lv, "part": pt, "stats": [st]} for e, lv, pt, st in rows]}
    return snap, content_hash(snap)


def conversions2(*rows, area=False):
    """(snapshot, digest) of catalog.skill_conversions/2 with rows (effect_id, level, part, mods, refused[, area]).

    The primary level of "fire" is added with `area` unless a row names it.

    mods: [(stat id, value)] mapped through the real stat map; refused: [(stat id, reason)].
    """
    from pob2opt.catalog.skill_conversions import STAT_MAP
    from pob2opt.domain.identity import content_hash
    rows = list(rows)
    if not any(r[:3] == ("fire", 1, 1) for r in rows):
        rows.append(("fire", 1, 1, [], [], area))
    snap = {"schema": "catalog.skill_conversions/2", "sources": {}, "rows": [
        {"effect_id": e, "level": lv, "part": pt, "area": (x[0] if x else area),
         "stats": sorted([s for s, _ in mods] + [s for s, _ in refused]),
         "mods": [{"stat": s, "name": STAT_MAP[s], "value": v} for s, v in sorted(mods)],
         "refused": [{"stat": s, "reason": r} for s, r in sorted(refused)]}
        for e, lv, pt, mods, refused, *x in rows]}
    return snap, content_hash(snap)
