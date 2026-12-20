import copy
from dataclasses import replace

import pytest

from pob2opt.combat.catalog_replay import Binding, Replay, replay
from pob2opt.combat.encounter import Action, Actor, Target, simulate
from pob2opt.combat.events import EventLimitExceeded
from pob2opt.domain.identity import content_hash

MANA = {"type_row": 0, "type_id": "Mana", "amount": 3, "divisor": 1}
LIFE = {"type_row": 1, "type_id": "Life", "amount": 4, "divisor": 1}
LIMIT = 10_000_000


def seal(s):
    s["levels_sha256"] = content_hash(s["levels"])
    return s, content_hash(s)


def base(comps=(MANA,)):
    row = {"effect_id": "fire", "effect_row": 0, "level": 1, "level_row": 7,
           "components": [dict(c) for c in comps]}
    link = {"effect_row": 0, "effect_id": "fire", "support": False}
    return {"schema": "catalog.skill_costs/1", "patch_verified": False,
            "links": [link], "levels": [row], "levels_sha256": ""}


def act(at=0, **kw):
    return Action(at, kw.pop("skill", "fire"), "t", 10, 1000, **kw)


def run(snap_hash, reqs, mana=10, **kw):
    s, h = snap_hash
    return replay(s, kw.pop("expected", h), Actor(mana), (Target("t", 1000),), reqs, LIMIT, **kw)


def unsupported(r):
    assert r == Replay("unsupported", r.gaps, None, ())
    assert len(r.gaps) == 1 and isinstance(r.gaps[0], str) and r.gaps[0]


def test_modeled_binds_and_replaces_cost():
    a = act()
    r = run(seal(base()), [(a, 1)])
    assert r.status == "modeled" and r.gaps == ()
    assert r.bindings == (Binding("fire", 1, 7, 3),)
    want = simulate(Actor(10), (Target("t", 1000),), [replace(a, cost=3)], LIMIT)
    assert r.result == want and want.actor.mana == 7


@pytest.mark.parametrize("comps", [
    (MANA, LIFE),
    (LIFE,),
    (),
    (dict(MANA, divisor=2),),
    (dict(MANA, divisor=0),),
    (dict(MANA, amount=-1),),
    (dict(MANA, amount=1.0),),
    (dict(MANA, amount=True),),
])
def test_mixed_or_unsupported_rates(comps):
    unsupported(run(seal(base(comps)), [(act(), 1)]))


def test_stale_expected_hash():
    s, h = seal(base())
    s["levels"][0]["components"][0]["amount"] = 1
    unsupported(run((s, h), [(act(), 1)]))


def corrupt(fn):
    s = base()
    fn(s)
    return seal(s)


@pytest.mark.parametrize("fn", [
    lambda s: s["levels"].append(copy.deepcopy(s["levels"][0])),
    lambda s: s["links"][0].update(support=True),
    lambda s: s["links"][0].update(effect_id="ice"),
    lambda s: s["links"].clear(),
    lambda s: s.update(schema="catalog.skill_costs/3"),
    lambda s: s["levels"][0].pop("components"),
])
def test_rehashed_corrupt_snapshot(fn):
    unsupported(run(corrupt(fn), [(act(), 1)]))


def test_levels_digest_mismatch_even_with_valid_outer_hash():
    s, _ = seal(base())
    s["levels"][0]["components"][0]["amount"] = 1
    unsupported(run((s, content_hash(s)), [(act(), 1)]))


@pytest.mark.parametrize("req", [
    (act(), 0), (act(), -1), (act(), 2), (act(skill="ice"), 1),
    (act(cost=1), 1), (act(cost=1.5), 1), (act(cost=0.0), 1),
])
def test_invalid_request_is_atomic(req):
    unsupported(run(seal(base()), [(act(), 1), req]))


def test_cooldown_blocks_second_cast():
    reqs = [(act(0, cooldown_us=1_000_000), 1), (act(5000, cooldown_us=1_000_000), 1)]
    r = run(seal(base()), reqs)
    kinds = [x.kind for x in r.result.trace]
    assert kinds.count("cast") == 1 and kinds.count("skip") == 1
    assert r.result.actor.mana == 7 and len(r.bindings) == 2


def test_affordability_skips_when_mana_short():
    r = run(seal(base()), [(act(0), 1), (act(2000), 1)], mana=5)
    kinds = [x.kind for x in r.result.trace]
    assert kinds.count("cast") == 1 and "skip" in kinds
    assert r.result.actor.mana == 2


def test_request_cap_raises_not_masked():
    with pytest.raises(EventLimitExceeded):
        run(seal(base()), [(act(0), 1), (act(2000), 1)], max_events=1)


def test_reuse_snapshot_isolation_and_recovery():
    from pob2opt.combat.catalog_replay import CatalogReplay

    s, h = seal(base())
    catalog = CatalogReplay(s, h)
    s["levels"][0]["components"][0]["amount"] = 0
    actor = Actor(0, mana_max=5, mana_reserved=2, mana_regen_per_s=3)
    requests = [(act(999_999), 1), (act(1_000_000), 1)]
    args = actor, [Target("t", 100)], requests, 1_001_000
    result = catalog.run(*args)
    assert result == catalog.run(*args)
    assert result.snapshot_hash == h and result.rule == "base-flat-mana/1"
    assert [(r.kind, r.mana_spent) for r in result.result.trace] == [
        ("skip", 0), ("cast", 3), ("impact", 0)]
    assert result.result.actor.mana_remainder == 3000
    unsupported(replay(s, h, *args))


@pytest.mark.parametrize("mutate", [
    lambda s: s["links"][0].update(effect_row=False),
    lambda s: s["links"].append(dict(s["links"][0], support=True)),
    lambda s: s["levels"][0]["components"][0].update(type_row=True),
    lambda s: s["levels"][0]["components"][0].update(divisor=True),
    lambda s: s["levels"][0]["components"][0].update(type_id="ManaPerMinute", divisor=60),
    lambda s: s["levels"].append(dict(s["levels"][0], level=2)),
])
def test_bad_provenance_or_rate(mutate):
    unsupported(run(corrupt(mutate), [(act(), 1)]))


def test_explicit_zero_and_missing_component_are_distinct():
    result = run(seal(base([dict(MANA, amount=0)])), [(act(), 1)], mana=0)
    assert result.status == "modeled" and result.bindings[0].amount == 0
    unsupported(run(seal(base([])), [(act(), 1)], mana=0))


@pytest.mark.parametrize("duration,expected", [(100_000, 100), (200_000, 50)])
def test_resolved_action_time_applies_once(duration, expected):
    s, h = seal(base())
    script = [(replace(act(i), duration_us=duration), 1) for i in range(0, 1_000_000, 100_000)]
    result = replay(s, h, Actor(30), [Target("t", 500)], script, 1_000_000).result
    assert result.effective == expected
    assert result.actor.mana == 30 - 3 * (expected // 10)


def test_catalog_does_not_charge_again_on_refresh_ticks():
    a = act(ticks=2, interval_us=1000, tick_damage=5, effect_id="burn", effect_mode="refresh")
    r = run(seal(base()), [(a, 1), (replace(a, at_us=1000), 1)], mana=6)
    assert r.result.actor.mana == 0
    assert [(x.time_us, x.mana_spent) for x in r.result.trace if x.kind == "tick"] == [
        (2000, 0), (3000, 0)]
    assert r.result.effective == 30
    unsupported(run(seal(base()), [(a, 1), (replace(a, at_us=1000, effect_mode="stack"), 1)]))


def test_flat_catalog_cannot_inject_drain():
    unsupported(run(seal(base()), [(act(mana_per_minute=60), 1)]))
