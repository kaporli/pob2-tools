"""A synthetic client constants snapshot with the values of the shipped client (Character.ot, Monster.ot)."""
from pob2opt.catalog import client_constants
from pob2opt.domain.identity import content_hash


def snapshot(**character):
    stats = {"life_per_level": 12, "mana_per_level": 4, "accuracy_rating_per_level": 6, "base_evasion_rating": 7,
             "maximum_physical_damage_reduction_%": 90, "base_maximum_all_resistances_%": 75,
             "base_critical_hit_damage_bonus": 100,
             "character_inherent_mana_regeneration_rate_per_minute_%": 240, **character}
    monster = {"maximum_physical_damage_reduction_%": 75, "base_maximum_all_resistances_%": 75,
               "base_critical_hit_damage_bonus": 30}
    return {"schema": client_constants.SCHEMA, "sources": {"steam_build": "0"},
            "character": {"abstract": True, "extends": "nothing", "stats": stats},
            "monster": {"abstract": True, "extends": "nothing", "stats": monster},
            "game_constants": {"DefaultMaxEvadeChancePercent": {"value": 95, "divisor": 1}},
            "max_level": 100,
            "resist_penalties": [{"id": f"P{i}", "penalty": -10 * i} for i in (0, 1, 2, 3, 4, 5, 5, 6, 6)]}


SNAPSHOT = snapshot()
HASH = content_hash(SNAPSHOT)
PAIR = (SNAPSHOT, HASH)
RULES = client_constants.load(SNAPSHOT, HASH)
