import copy

import client_constants_fixture as cc

from pob2opt.combat.damage_replay import DamageReplay, HitRequest
from pob2opt.combat.encounter import Actor, Target
from pob2opt.domain.identity import content_hash
from timed_fixtures import LIMIT, build, with_tags

BOW = {"weapon_row": 0, "base_row": 3, "base_id": "bow1", "class_row": 5, "class_id": "Bow",
       "speed_us": 500_000, "damage_min": 10, "damage_max": 20, "crit_raw": 500, "implicit_rows": []}
REQ = {"effect_id": "fire", "effect_row": 0, "active_row": 1, "requirement_row": 2,
       "requirement_id": "Bow", "allowed": [{"wield_row": 0, "class_row": 5, "class_id": "Bow", "two_slots": True}]}
NULL_REQ = {**REQ, "requirement_row": None, "requirement_id": None, "allowed": []}
LEVEL = {"effect_id": "fire", "effect_row": 0, "level": 1, "level_row": 7, "set_row": 4, "set_id": "s",
         "stat_level_row": 9, "multiplier_bp": 15000, "additional_sets": 0, "spell": {}}


def make(tags=("Attack",), req=REQ, mut=None, **level):
    args = with_tags(build(), "Hit", *tags)
    dmg = {"schema": "catalog.base_damage/1", "sources": copy.deepcopy(args[0]["sources"]),
           "weapons": [dict(BOW)], "requirements": [copy.deepcopy(req)],
           "levels": [{**copy.deepcopy(LEVEL), **level}]}
    if mut:
        mut(dmg)
    return (*args, dmg, content_hash(dmg))


def go(args, weapon_id="bow1", reqs=None, **kw):
    reqs = reqs or [HitRequest(0, "fire", 1, "t")]
    return DamageReplay(*args, constants=cc.PAIR).run(Actor(30), (Target("t", 1000),), reqs, LIMIT, weapon_id=weapon_id, **kw)


def spell(**kw):
    return make(("Spell",), NULL_REQ, **{"multiplier_bp": 10000, **kw})


def part(n=2, **kw):
    return {"effect_id": "fire", "level": 1, "part": n, "set_row": 5 + n, "set_id": f"s{n}", "label": f"Set {n}",
            "use_set_attack_multi": True, "ignored": [], "stat_level_row": 10 + n, "multiplier_bp": 12000,
            "spell": {}, "status": "ok", **kw}


def sets(*parts, attack=False, mut=None, **level):
    """typed_damage/2 snapshot whose level carries one additional set per entry in parts."""
    def conv(d):
        d.update(schema="catalog.typed_damage/2", supports=[], implicits=[], parts=copy.deepcopy(list(parts)),
                 offsets=[{"effect_id": "fire", "level": 1, "level_row": 7, "offset_ms": 0, "prohibited": False}])
        d["levels"][0]["additional_sets"] = len(parts)
        if mut:
            mut(d)
    if attack:
        return make(mut=conv, **level)
    return make(("Spell",), NULL_REQ, mut=conv, **{"multiplier_bp": 10000, **level})
