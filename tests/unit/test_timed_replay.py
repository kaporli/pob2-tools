from dataclasses import replace

import pytest

from pob2opt.combat.encounter import Action, Actor, Target
from pob2opt.combat.timed_replay import TimedReplay, TimedRequest
from pob2opt.domain.identity import content_hash

ROW = {"cast_us": 1_000_000, "attack_time_raw": 0, "attack_speed_multiplier_raw": 0,
       "cooldown_us": 0, "stored_uses": 0, "cooldown_paused_while_active": False,
       "cooldown_group_raw": 66, "cooldown_bypass_raw": 5}
MANA = {"type_row": 0, "type_id": "Mana", "amount": 3, "divisor": 1}
RATE = {"type_row": 1, "type_id": "ManaPerMinute", "amount": 600, "divisor": 60}
LIMIT = 10_000_000


def build(comps=(MANA,), cast_us=500_000, extra_row=None, tamper=None):
    cost = {"schema": "catalog.skill_costs/1", "patch_verified": False, "sources": {"steam_build": "fixture"},
            "links": [{"effect_row": 0, "effect_id": "fire", "support": False}],
            "levels": [{"effect_id": "fire", "effect_row": 0, "level": 1, "level_row": 7,
                        "components": [dict(c) for c in comps]}]}
    cost["levels_sha256"] = content_hash(cost["levels"])
    ch = content_hash(cost)
    row = {**ROW, "effect_id": "fire", "effect_row": 0, "level": 1, "level_row": 7,
           "cast_us": cast_us}
    tim = {"schema": "catalog.skill_timing/1", "sources": {"steam_build": "fixture"}, "cost_snapshot_sha256": ch,
           "levels": [row] + ([extra_row] if extra_row else [])}
    if tamper:
        tamper(tim)
    tim["levels_sha256"] = content_hash(tim["levels"])
    profiles = {"schema": "catalog.action_profiles/1", "sources": cost["sources"],
                "profiles": [{"effect_row": 0, "effect_id": "fire", "active_row": 1,
                              "active_id": "a", "gem": True, "manual": True, "tags": ["Spell"]}]}
    return cost, ch, tim, content_hash(tim), profiles, content_hash(profiles)


def act(at=0, **kw):
    return Action(at, "fire", "t", 10, kw.pop("duration_us", 0), **kw)


def go(args, reqs, mana=30):
    return TimedReplay(*args).run(Actor(mana), (Target("t", 1000),), reqs, LIMIT)


def test_modeled_upfront_cost_and_timing():
    out = go(build(), [TimedRequest(act(), 1, "cast")])
    assert out.status == "modeled"
    assert out.result.actor.mana == 27 and out.result.actor.ready_us == 500_000
    assert [x.kind for x in out.result.trace][0] == "cast"


def test_no_overlap():
    out = go(build(), [TimedRequest(act(0), 1, "cast"), TimedRequest(act(100_000), 1, "cast")])
    assert [x.kind for x in out.result.trace][:2] == ["cast", "skip"]


def test_rate_drain_requires_explicit_flag():
    args = build((RATE,), cast_us=2_000_000)
    assert go(args, [TimedRequest(act(), 1, "cast")]).status == "unsupported"
    out = go(args, [TimedRequest(act(delay_us=900_000), 1, "cast", drain_during_action=True)])
    assert out.status == "modeled" and out.result.actor.mana == 10


@pytest.mark.parametrize("comp", [{**MANA, "divisor": 2}, {**RATE, "divisor": 1}])
def test_unsupported_divisors(comp):
    assert go(build((comp,)), [TimedRequest(act(), 1, "cast")]).status == "unsupported"


@pytest.mark.parametrize("a,level", [(replace(act(), cost=1), 1), (replace(act(), cooldown_us=5), 1),
                                    (act(duration_us=5), 1), (replace(act(), skill="nope"), 1), (act(), 9)])
def test_unsupported_requests(a, level):
    out = go(build(), [TimedRequest(a, level, "cast")])
    assert out.status == "unsupported" and out.result is None and out.bindings == ()


def test_invalid_profile_unsupported():
    out = go(build(cast_us=0), [TimedRequest(act(), 1, "cast")])
    assert out.status == "unsupported"


def test_constructor_rejections():
    c, ch, t, th, p, ph = build()
    dup = build(extra_row=dict(t["levels"][0]))
    with pytest.raises(ValueError):
        TimedReplay(c, "0" * 64, t, th, p, ph)
    with pytest.raises(ValueError):
        TimedReplay(c, ch, t, "0" * 64, p, ph)
    with pytest.raises(ValueError):
        TimedReplay(*dup)
    with pytest.raises(ValueError):
        TimedReplay(*build(tamper=lambda s: s.update(cost_snapshot_sha256="f" * 64)))
    with pytest.raises(ValueError):
        TimedReplay(*build(tamper=lambda s: s.update(sources=[{"x": 1}])))
    with pytest.raises(ValueError):
        TimedReplay(*build(tamper=lambda s: s.pop("sources")))


def with_tags(args, *tags):
    profiles = args[-2]
    profiles["profiles"][0]["tags"] = list(tags)
    return (*args[:-1], content_hash(profiles))


def test_attack_serial_recovery_and_mixed_costs():
    def edit(t):
        t["levels"][0].update(attack_speed_multiplier_raw=25, cooldown_us=2_000_000, stored_uses=2)
    args = with_tags(build((MANA, RATE), tamper=edit), "Attack", "Channel")
    reqs = [TimedRequest(act(t), 1, "attack", weapon_us=500_000, recovery_pct=200,
                         drain_during_action=True) for t in (0, 400_000, 800_000, 1_000_000)]
    report = go(args, reqs)
    assert report.rule == "base-timed-mana/1" and report.profile_hash == args[-1]
    assert report.bindings[0].duration_us == 400_000
    assert [r.time_us for r in report.result.trace if r.kind == "cast"] == [0, 400_000, 1_000_000]
    assert report.result.actor.mana == 9
    assert report.result.drained_units == 12 * 60_000_000


@pytest.mark.parametrize("tags", [("Attack",), ("Spell", "Instant"), ("Triggered", "Spell"),
                                  ("Spell", "HasReservation"), ("Attack", "Spell"), ()])
def test_wrong_or_unresolved_kind(tags):
    assert go(with_tags(build(), *tags), [TimedRequest(act(), 1, "cast")]).status == "unsupported"


def test_rehashed_link_mismatch_and_stale_sources():
    with pytest.raises(ValueError):
        TimedReplay(*build(tamper=lambda t: t["levels"][0].update(level_row=8)))
    args = build()
    args[-2]["sources"] = {"steam_build": "stale"}
    with pytest.raises(ValueError):
        TimedReplay(*args[:-1], content_hash(args[-2]))


def test_invalid_rate_fails_before_first_payment():
    args = build((MANA, RATE))
    out = go(args, [TimedRequest(act(), 1, "cast", drain_during_action=True),
                    TimedRequest(act(1_000_000), 1, "cast")])
    assert out.status == "unsupported" and out.bindings == () and out.result is None


def test_recharge_and_event_budget_integration():
    from pob2opt.combat.events import EventLimitExceeded
    args = build(tamper=lambda t: t["levels"][0].update(cooldown_us=1_000_000, stored_uses=1))
    requests = [TimedRequest(act(t), 1, "cast", recovery_pct=200)
                for t in (0, 527_999, 528_000)]
    r = go(args, requests)
    assert [x.kind for x in r.result.trace if x.kind != "impact"] == ["cast", "skip", "cast"]
    with pytest.raises(EventLimitExceeded):
        TimedReplay(*args).run(Actor(10), (Target("t", 100),), requests, LIMIT, max_events=3)


def test_timed_replay_rejects_profile_tampering():
    args = build()
    engine = TimedReplay(*args)
    args[-2]["profiles"][0]["tags"].append("Triggered")
    assert engine.run(Actor(10), (Target("t", 100),), [TimedRequest(act(), 1, "cast")], LIMIT).result
    with pytest.raises(ValueError):
        TimedReplay(*args)
