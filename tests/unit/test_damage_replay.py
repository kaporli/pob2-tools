import copy

import pytest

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
    return DamageReplay(*args).run(Actor(30), (Target("t", 1000),), reqs, LIMIT, weapon_id=weapon_id, **kw)


def spell(**kw):
    return make(("Spell",), NULL_REQ, **{"multiplier_bp": 10000, **kw})


def test_attack_damage_floor_and_two_requests_in_order():
    out = go(make(), reqs=[HitRequest(0, "fire", 1, "t"), HitRequest(5_000_000, "fire", 1, "t")])
    assert out.status == "modeled" and out.result is not None
    assert [h.damage for h in out.hits] == [22, 22]
    assert go(make(multiplier_bp=10001)).hits[0].damage == 15


def test_spell_sums_midpoints_then_floors():
    out = go(spell(spell={"fire": [10, 21], "cold": [1, 2]}), weapon_id=None)
    assert out.status == "modeled" and out.hits[0].damage == 17


def test_spell_ignores_weapon_and_requires_basis():
    assert go(spell(spell={"fire": [10, 20]})).hits[0].damage == 15
    assert go(spell(spell={"fire": [10, 21]}), weapon_id=None).hits[0].damage == 15


def assert_atomic(out):
    assert out.status == "unsupported" and out.result is None and out.hits == ()


def test_attack_requires_matching_weapon():
    assert_atomic(go(make(), weapon_id=None))
    assert_atomic(go(make(), weapon_id="missing"))
    other = lambda d: d["weapons"][0].update(class_row=6, class_id="Staff")
    assert_atomic(go(make(mut=other)))
    wrong_id = lambda d: d["weapons"][0].update(class_id="Staff")
    assert_atomic(go(make(mut=wrong_id)))


def test_attack_with_null_requirement_unresolved():
    assert_atomic(go(make(req=NULL_REQ)))


@pytest.mark.parametrize("mut", [lambda d: d["weapons"][0].update(implicit_rows=[4]),
                                 lambda d: d["levels"][0].update(additional_sets=1)])
def test_attack_incompatibilities(mut):
    assert_atomic(go(make(mut=mut)))


def test_spell_multiplier_must_be_unity():
    assert_atomic(go(make(("Spell",), NULL_REQ, multiplier_bp=12000, spell={"fire": [10, 20]}), None))


def test_spell_unresolved_level_unsupported():
    args = spell(stat_level_row=None, multiplier_bp=None, spell={})
    assert_atomic(go(args, weapon_id=None))


def test_incompatible_request_makes_whole_run_unsupported():
    reqs = [HitRequest(0, "fire", 1, "t"), HitRequest(5_000_000, "fire", 9, "t")]
    assert_atomic(go(make(), reqs=reqs))


def test_manual_special_cases_rejected_by_timed_replay():
    args = with_tags(build(), "Attack", "Hit", "Triggered")
    dmg = make()[-2]
    assert_atomic(go((*args, dmg, content_hash(dmg))))


def test_constructor_hash_checks():
    *rest, dmg, _ = make()
    with pytest.raises(ValueError):
        DamageReplay(*rest, dmg, "0" * 64)
    dmg["levels"][0]["multiplier_bp"] = 1
    with pytest.raises(ValueError):
        DamageReplay(*rest, dmg, content_hash(make()[-2]))


@pytest.mark.parametrize("key,val", [("level_row", 8), ("effect_row", 3), ("level", 2), ("effect_id", "ice")])
def test_level_identity_mismatch_raises(key, val):
    *rest, dmg, _ = make(**{key: val})
    with pytest.raises(ValueError):
        DamageReplay(*rest, dmg, content_hash(dmg))


def test_stale_sources_raise():
    args = make(mut=lambda d: d.update(sources={"steam_build": "stale"}))
    with pytest.raises(ValueError):
        DamageReplay(*args)


def test_non_hit_and_combined_requirements_refuse():
    dmg = make()[-2]
    assert_atomic(go((*with_tags(build(), "Attack"), dmg, content_hash(dmg))))
    assert_atomic(go(make(req={**REQ, "requirement_id": "FlailShield"})))


def test_realized_damage_respects_timing_mana_and_overkill():
    e = DamageReplay(*make())
    requests = [HitRequest(t, "fire", 1, "t") for t in (0, 100_000, 500_000)]
    r = e.run(Actor(6), [Target("t", 30)], requests, LIMIT, weapon_id="bow1")
    assert (r.result.raw, r.result.effective, r.result.end_us) == (44, 30, 1_000_000)
    assert r.result.actor.mana == 0
    assert [x.kind for x in r.result.trace] == ["cast", "skip", "impact", "cast", "impact"]


def test_repeated_replay_detaches_nested_input():
    args = make()
    e = DamageReplay(*args)
    args[-2]["requirements"][0]["allowed"].clear()
    report = e.run(Actor(3), [Target("t", 100)], [HitRequest(0, "fire", 1, "t")],
                   LIMIT, weapon_id="bow1")
    assert report.result.effective == 22
    assert (report.hits[0].low_bp, report.hits[0].high_bp) == (150_000, 300_000)


@pytest.mark.parametrize("mut", [
    lambda d: d["weapons"][0].update(speed_us=True),
    lambda d: d["weapons"][0].pop("damage_min"),
    lambda d: d["requirements"][0].update(requirement_row=None),
    lambda d: d["requirements"][0]["allowed"][0].update(class_row=False),
    lambda d: d["levels"][0].update(multiplier_bp=True),
    lambda d: d["levels"][0].pop("spell"),
])
def test_malformed_rehashed_inputs_fail_closed(mut):
    with pytest.raises(ValueError):
        DamageReplay(*make(mut=mut))
