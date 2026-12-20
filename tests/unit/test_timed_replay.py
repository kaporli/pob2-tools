from dataclasses import replace

import pytest

from pob2opt.combat.encounter import Action, Actor, Target
from pob2opt.combat.timed_replay import TimedReplay, TimedRequest
from pob2opt.domain.identity import content_hash

from timed_fixtures import LIMIT, MANA, RATE, build, with_tags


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


def test_cost_multiplier_pays_the_mana_cost_and_the_drain_that_many_times():
    # Eldritch Battery (#276): the bound cost is the paid cost.
    plain = go(build(), [TimedRequest(act(), 1, "cast")])
    double = go(build(), [TimedRequest(act(), 1, "cast", cost_mult=2)])
    assert plain.bindings[0].amount == 3 and double.bindings[0].amount == 6
    assert double.result.actor.mana == 24 and plain.result.actor.mana == 27
    args = build((RATE,), cast_us=2_000_000)
    rate = go(args, [TimedRequest(act(delay_us=900_000), 1, "cast", drain_during_action=True)]).bindings[0].rate_per_minute
    doubled = go(args, [TimedRequest(act(delay_us=900_000), 1, "cast", drain_during_action=True, cost_mult=2)])
    assert doubled.bindings[0].rate_per_minute == 2 * rate
    for bad in (0, -1, 1.5, True):
        assert go(build(), [TimedRequest(act(), 1, "cast", cost_mult=bad)]).status == "unsupported"


def test_cost_percent_multiplies_first_and_rounds_down_once():
    # Support catalog v4: two supports at 130 percent each are a product of 169 percent, then one floor (3 x 1.69 = 5.07).
    from fractions import Fraction
    product = Fraction(130) * Fraction(130) / 100
    assert go(build(), [TimedRequest(act(), 1, "cast", cost_pct=product)]).bindings[0].amount == 5
    # Floors between the steps would give 3 (3 x 1.3 = 3.9, then 3 x 1.3 again).
    assert go(build(), [TimedRequest(act(), 1, "cast", cost_pct=130)]).bindings[0].amount == 3
    assert go(build(), [TimedRequest(act(), 1, "cast", cost_pct=100)]).bindings[0].amount == 3
    for bad in (0, -1, 1.5, True):
        assert go(build(), [TimedRequest(act(), 1, "cast", cost_pct=bad)]).status == "unsupported"


def test_pays_mana_reads_the_cost_components():
    replay = TimedReplay(*build())
    assert replay.pays_mana("fire", 1) and not replay.pays_mana("fire", 99) and not replay.pays_mana("none", 1)
