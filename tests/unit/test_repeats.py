"""Channelled skills and skills whose object hits again (#391): the snapshot, one rule per kind, and the score. Synthetic rows only."""
import json
import sys
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_open_skills as opens  # noqa: E402
import test_empowering as empowering  # noqa: E402
from hit4_fixtures import wear  # noqa: E402
from test_client_score import bare, build  # noqa: E402

from pob2opt.catalog import action_stats, open_skills as open_catalog, repeats as catalog  # noqa: E402
from pob2opt.combat import action_timing, ascendancy, repeats  # noqa: E402
from pob2opt.combat.catalog_replay import Binding  # noqa: E402
from pob2opt.combat.encounter import Action  # noqa: E402
from pob2opt.combat.timed_replay import TimedBinding, TimedRequest  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import empower_score, modes, refusals  # noqa: E402
from pob2opt.evaluation.curse_warcry_score import row  # noqa: E402

LOOP = {"kind": "loop", "cost_scales": 0, "start_pct": 0, "end_pct": 200, "end_permyriad": 0, "dual_speed_pct": -50, "end_ignores_dual": 1,
        "contacts": 1, "starts": False, "ends": True}
RELEASE = {"kind": "release", "cost_scales": 0, "start_pct": 0, "end_pct": 100, "end_permyriad": 0, "lock_pct": 50, "least_ms": 0, "lock_scales": 0,
           "ends": True}
SHOWN = {"kind": "shown", "cost_scales": 0, "shown_pct": 300, "hits": 3}
RECAST = {"kind": "recast", "interval_ms": 4000, "lasts_ms": 12000, "limit": 1, "most_hits": 6}
PASSES = {"kind": "passes", "interval_ms": 1000, "lasts_ms": 3000}
CHANNEL = "a channelled skill: the hits and the time of one use are not traced"
PLAIN = opens.PLAIN  # 0.5 s per attack


def score(row, tags=("Channel",), enemy=None, **snap):
    return opens.score(modes.set_mode(opens.opened(tags=tags, group=7, **snap), {"fire": row} if row else {}), enemy)


# ---------------------------------------------------------------- the snapshot

def timeline(*animations):
    return json.dumps({"animations": [{"name": n, "view": {"looping": loop, **({"inherit_animation_events": [old]} if old else {})},
                                       "events": [{"name": "contact"}] * hits + [{"name": "stomp"}]} for n, loop, old, hits in animations]})


def test_the_contacts_of_a_loop_are_those_of_the_animation_the_other_speeds_inherit():
    assert catalog.loop_of(timeline(("spin_01", True, None, 2), ("spin_02", True, "spin_01", 0), ("spin_end", False, None, 1))) == {"contacts": 2, "starts": False}
    assert catalog.loop_of(timeline(("spin_01", True, None, 1), ("spin_start", False, None, 0)))["starts"]
    for bad in ((("a", True, None, 1), ("b", True, None, 2)), (("a", True, None, 0),)):
        with pytest.raises(ValueError, match="contact"):
            catalog.loop_of(timeline(*bad))


ENDLESS = "ArcticCyclonePlayer"  # its animation names no end


def tables(level_stats=(), **changed):
    """The client rows of every skill of `SKILLS`, each stat at 7; changed: {stat: value} for all of them."""
    stats = sorted({s for fields, _ in catalog.FIELDS.values() for s in fields.values()})
    values = [changed.get(s, 7) for s in stats]
    ids = [*catalog.SKILLS, "Other"]
    return {"Stats": [{"Id": s} for s in stats], "GrantedEffects": [{"Id": i, "StatSet": 0, "Animation": int(i == ENDLESS)} for i in ids],
            "Animation": [{"Id": "Spin", "AnimationEnd": 2}, {"Id": "Whirl", "AnimationEnd": None}, {"Id": "SpinEnd", "AnimationEnd": None}],
            "GrantedEffectStatSets": [{"ImplicitStats": [], "ConstantStats": list(range(len(stats))), "ConstantStatsValues": values}],
            "GrantedEffectStatSetsPerLevel": [{"StatSet": 0, "GemLevel": 1, "FloatStats": [stats.index(s) for s in level_stats], "AdditionalStats": [],
                                               "AdditionalStatsValues": []}]}


TIMELINES = {s: timeline(("spin", True, None, 1)) for s in catalog.LOOPS}


def test_the_numbers_come_from_the_client_and_a_level_that_changes_one_is_refused():
    got = catalog.project(tables(), TIMELINES)
    assert set(got) == set(catalog.SKILLS) and got["OrbOfStormsPlayer"] == {"kind": "recast", "interval_ms": 7, "lasts_ms": 7, "limit": 7, "most_hits": 7}
    assert got["CyclonePlayer"]["contacts"] == 1 and got["CyclonePlayer"]["dual_speed_pct"] == 7
    assert {s: r["ends"] for s, r in got.items() if "ends" in r} == {s: s != ENDLESS for s, k in catalog.SKILLS.items() if k in (catalog.LOOP, catalog.RELEASE)}
    for bad in (tables(level_stats=["orb_of_storms_base_bolt_frequency_ms"]), tables(base_skill_effect_duration=0), {**tables(), "GrantedEffects": []}):
        with pytest.raises(ValueError):
            catalog.project(bad, TIMELINES)
    snap = {"schema": catalog.SCHEMA, "skills": got}
    assert catalog.load(snap, content_hash(snap)) == got
    with pytest.raises(ValueError):
        catalog.load(snap, "0" * 64)


# ---------------------------------------------------------------- one rule per kind

def test_a_release_waits_for_the_minimum_channel_time_and_plays_its_end():
    at = lambda **kw: repeats.use({**RELEASE, **kw}, 1_000_000, 500_000, 0, 200)  # noqa: E731
    assert at() == (1, 1_000_000)  # half of the base time, and a whole use after speed
    assert at(lock_scales=1) == (1, 750_000)
    assert at(least_ms=300, lock_scales=1) == (1, 900_000)  # (300 + 500) ms at twice the speed
    assert at(lock_pct=0, least_ms=0, start_pct=80) == (1, 900_000)  # the start animation plays out
    assert at(lock_pct=0, least_ms=1500, start_pct=80, end_pct=0) == (1, 2_000_000)  # no end of its own: a use
    assert at(end_permyriad=2500) == (1, 625_000)
    assert at(ends=False) == (1, 500_000)  # the animation names no end


def test_the_least_channel_time_is_in_whole_milliseconds_and_the_channel_is_the_time_before_the_release():
    assert repeats.least_ms(F(1001, 2), F(1001, 4), 50, 0, 0) == 250  # the share is cut
    assert repeats.least_ms(500, F(1000, 3), 50, 200, 1) == 300 and repeats.least_ms(500, 333, 50, 1, 1) == 167  # 167.2, to the nearest
    assert repeats.least_ms(0, 0, 50, 200, 1) == 200
    assert repeats.channel_us(RELEASE, 1_000_000, 500_000) == 500_000 and repeats.channel_us({**RELEASE, "lock_pct": 0, "start_pct": 80}, 1, 500_000) == 400_000
    assert [repeats.channel_us(row, 1_000_000, 500_000) for row in (LOOP, SHOWN, RECAST, PASSES)] == [0] * 4


def test_a_recast_object_hits_at_once_and_then_after_each_interval():
    at = lambda use, speed=100, cd=0, **kw: repeats.use({**RECAST, **kw}, 800_000, use, cd, speed)  # noqa: E731
    assert at(800_000) == (1, 800_000)
    assert at(4_000_000)[0] == 1 and at(4_000_001)[0] == 2
    assert at(800_000, cd=9_000_000)[0] == 3 and at(800_000, cd=60_000_000)[0] == 3  # its time is over
    assert at(800_000, cd=60_000_000, speed=400)[0] == 6  # an interval of 1000 ms, and no more than its hits
    assert at(800_000, limit=6)[0] == 2
    assert repeats.interval_us(RECAST, F(1000, 3)) == 1_200_000 and repeats.interval_us({"interval_ms": 1}, 900) == 1000


def test_a_channel_loses_its_end_once_in_the_window():
    """The part that hits, and the part that is channelled and paid for: the start animation is, the end is not."""
    assert repeats.loops(LOOP, 500_000, 10_000_000) == (F(9, 10), F(9, 10))
    assert repeats.loops({**LOOP, "starts": True}, 500_000, 10_000_000) == (F(17, 20), F(9, 10))
    assert repeats.loops(LOOP, 500_000, 10_000_000, dual=True) == (F(19, 20), F(19, 20))  # its end ignores the slower speed with two weapons
    for dual in (False, True):  # no end in the animation: hits and is paid for until the window closes, whatever the stats of an end say
        assert repeats.loops({**LOOP, "ends": False}, 500_000, 10_000_000, dual=dual) == (1, 1)
    assert repeats.loops(LOOP, 500_000, 1) == (F(1, 3), F(1, 3)) and repeats.loops(RELEASE, 1, 1) == repeats.loops(None, 1, 1) == (1, 1)


@pytest.mark.parametrize("row", [LOOP, {**LOOP, "starts": True}, RELEASE, {**RELEASE, "lock_scales": 1, "least_ms": 200}, SHOWN, RECAST, PASSES], ids=repr)
def test_more_speed_and_a_longer_window_never_lower_the_hits_per_second(row):
    for window in (1_000_000, 3_000_000, 10_000_000):
        last = 0
        for speed in range(50, 1500, 7):
            time = -(-100 * 900_000 // speed)
            hits, use = repeats.use(row, 900_000, time, 0, speed)
            rate = F(hits, use) * repeats.loops(row, use, window)[0]
            assert rate >= last * F(9999, 10000), speed  # the ceiling to a microsecond
            last = rate
    shares = [repeats.loops(row, 700_000, w)[0] for w in range(100_000, 12_000_000, 90_000)]
    assert shares == sorted(shares)


# ---------------------------------------------------------------- the score

def test_a_channel_is_refused_without_a_row_and_scored_with_one():
    assert CHANNEL in score(None).reasons[0]
    got = score(LOOP)
    assert got.status == "scored" and got.rate == 2 * F(9, 10) and got.average_hit == PLAIN.average_hit
    assert got.gaps["repeats"]["kind"] == "loop" and "inferred" in got.gaps["repeats"]["assumes"]
    assert score({**LOOP, "contacts": 2}).dps == 2 * got.dps


@pytest.mark.parametrize("row, rate, hits", [(RELEASE, F(4, 3), 1), (SHOWN, F(1, 2), 3), (PASSES, 2, 1), (RECAST, 2, 1)], ids=lambda x: str(x)[:20])
def test_the_hits_and_the_time_of_each_kind_reach_the_score(row, rate, hits):
    got = score(row, tags=())
    assert got.rate == rate and got.damage == hits * PLAIN.damage and got.dps == rate * got.damage
    assert (got.not_covered or {}).get("hits_err") == {"recast": None, "shown": "unknown"}.get(row["kind"], "low")


def test_a_gap_of_another_direction_leaves_the_error_unknown():
    gap = lambda errs: {"kind": refusals.NOT_COVERED, "missing": ["a"], "hits_err": errs}  # noqa: E731
    assert [refusals.with_open(gap(a), "b", b)["hits_err"] for a, b in (("low", "low"), ("high", "low"), ("low", "unknown"), ("unknown", "unknown"))] == [
        "low", "unknown", "unknown", "unknown"]
    assert refusals.with_open(None, "b", "unknown")["hits_err"] == "unknown" and refusals.with_open(None, "b")["hits_err"] == "low"


def test_the_stats_of_the_rule_are_no_longer_unread_except_those_no_score_follows():
    stats = ("channel_end_duration_as_%_of_use_time", "twister_hit_interval_ms", "some_skill_stat")
    assert score(LOOP, stats=stats).gaps["unread"] == ["some_skill_stat", "twister_hit_interval_ms"]
    assert "twister_hit_interval_ms" in score(PASSES, tags=(), stats=stats).gaps["unread"]


def test_the_binding_keeps_the_plain_use_time_beside_the_time_of_the_rule():
    """`action_timing` reports the least channel time from it, and `use_time_us` takes the shared cooldown group as the binding does."""
    s, probe = modes.set_mode(opens.opened(tags=("Channel",), group=7), {"fire": RELEASE}), {}
    s._score(build(), bare(), probe)
    assert probe["bound"].use_us == 500000 and probe["bound"].duration_us == 750000
    assert s.replay.use_time_us("fire", 1, "attack", 500000)[0] == 500000
    s.open_skills.repeats = {}
    with pytest.raises(ValueError, match="cooldown profile"):
        s.replay.use_time_us("fire", 1, "attack", 500000)


def bound(row, *, cost=None, group=7, timing=None, enemy=None, declared=(), **kw):
    """(score, bound use, scorer) of the skill with a cost row and other timing fields."""
    s, probe = modes.set_mode(opens.opened(tags=("Channel",), group=group, cost=cost), {"fire": row}), {}
    s.replay._timed._timing = {k: {**r, **(timing or {})} for k, r in s.replay._timed._timing.items()}
    s._drain = {("fire", 1): cost is not None}
    return s._score(build(**kw), enemy or bare(), probe), probe.get("bound"), s


DRAIN = Binding("fire", 1, 0, 0, 6000)  # 100 Mana per second


def test_the_cooldown_of_a_channel_starts_at_its_release():
    """The channel takes 0.25 s, the use 0.75 s, and the cooldown of about 2 s (whole server ticks) runs from the release on."""
    got, use, _ = bound(RELEASE, timing={"cooldown_us": 2_000_000, "stored_uses": 1})
    cooldown = use.cooldown_us
    assert cooldown >= 2_000_000 and use.channel_us == 250_000 and got.rate == F(10 ** 6, 250_000 + cooldown)
    assert bound(RELEASE, timing={"cooldown_us": 200_000, "stored_uses": 1})[0].rate == F(4, 3)  # over before the end animation is
    assert bound(RELEASE, timing={"cooldown_us": 2_000_000, "stored_uses": 2})[0].rate == F(1, 2)  # one use recharges during the next
    assert bound(LOOP, timing={"cooldown_us": 2_000_000, "stored_uses": 1})[1].period_us == cooldown


@pytest.mark.parametrize("cooldown", [0, 2_000_000])
def test_only_the_time_channelled_is_paid(cooldown):
    """A use channels 0.25 s of its 0.75 s: 25 Mana, whatever the cooldown adds."""
    got, use, _ = bound(RELEASE, cost=DRAIN, timing={"cooldown_us": cooldown, "stored_uses": int(cooldown > 0)})
    assert float(use.rate_per_minute / 60 / got.rate) == pytest.approx(25, rel=0.01)
    loop, use, _ = bound(LOOP, cost=DRAIN)
    assert loop.status == "scored" and use.rate_per_minute == 5400  # not in the last tenth of the window, the end animation


def test_the_simulated_use_pays_the_same_mana_and_waits_as_long_as_the_score():
    _, _, s = bound(RELEASE, cost=DRAIN, timing={"cooldown_us": 2_000_000, "stored_uses": 1})
    act, use = s.replay._timed._bind(TimedRequest(Action(0, "fire", "t", 10, 0), 1, "attack", 500_000, drain_during_action=True))
    assert act.mana_per_minute * act.duration_us == 6000 * use.channel_us and act.cooldown_us == use.period_us == use.channel_us + use.cooldown_us


def test_the_stacks_a_use_gives_come_at_the_rate_of_the_score(monkeypatch):
    """Tailwind counts the uses between two hits taken: one every 2.25 s, not every 2 s of the cooldown alone."""
    use = TimedBinding("fire", 1, 0, 0, duration_us=750_000, cooldown_us=2_000_000, channel_us=250_000)
    seen = []
    me = SimpleNamespace(numbers={"tailwind": {"maximum": 100, "evasion": 1}}, scorer=SimpleNamespace(rules=None), report={}, defence_rows=[],
                         total=lambda *_: None, assume=lambda *_: None)
    monkeypatch.setattr(ascendancy, "tailwind_stacks", lambda uses, landing, most: seen.append(uses) or 0)
    monkeypatch.setattr(ascendancy.incoming, "evade_chance", lambda *_, **__: 0)
    ascendancy.Plan._tailwind(me, SimpleNamespace(timed=SimpleNamespace(bindings=[use])), {"Evasion": 0}, bare())
    assert seen == [10 ** 6 / 2_250_000]


def test_the_cost_follows_the_speed_of_the_build_only_when_the_client_says_so():
    fast = dict(extra_rows=(row("t", "x", "Speed", "INC", 100),))
    for scales in (0, 1):
        slow, quick = (bound({**LOOP, "end_pct": 1, "cost_scales": scales}, cost=DRAIN, **kw)[1] for kw in ({}, fast))
        assert quick.duration_us * 2 == slow.duration_us
        assert quick.rate_per_minute / slow.rate_per_minute == pytest.approx(1 + scales, rel=0.01)


def test_the_client_timing_report_gives_the_least_channel_time_of_the_score():
    """The gem's own speed counts as speed, not as the base: 50% of 500 ms, then over half the speed."""
    row = {**RELEASE, "lock_scales": 1}
    got, use, s = bound(row, timing={"attack_speed_multiplier_raw": -50})
    s.actions = {"schema": action_stats.SCHEMA, "rules": {}, "stats": [], "effects": {"fire": {"support": False, "parts": {"1": {
        "constants": {"channel_start_lock_cancelling_of_attack_time_%": 50, "channel_start_lock_cancelling_scales_with_attack_speed": 1}, "levels": {}}}}}}
    told = s.score_timing(build(), bare(), action_timing.Scenario())
    assert told.status == "scored" and use.use_us == 1_000_000 and use.duration_us == 1_500_000
    assert told.timing["channel"]["minimum_ms"] == 500 == use.channel_us // 1000


def test_an_empowered_barrage_waits_for_the_whole_time_of_the_use():
    """`bound.strikes` counts hits here, not uses, so it does not divide the time: 4 x 2 s are added to the 2 s of the cooldown."""
    s = modes.set_mode(opens.opened(tags=("Channel", "Barrageable"), group=7), {"fire": SHOWN})
    got = empower_score.score_empowered(s, empowering.snapshot(), build(), empower_score.EmpoweringSkill("BarragePlayer", 1), bare(100.0), empower_score.EmpowerScenario())
    assert got.status == "scored" and got.cycle.seconds >= 10


def test_one_single_handed_weapon_is_refused_for_a_pair():
    def one(two_slots):
        s = modes.set_mode(opens.opened(tags=("Channel",), group=7), {"fire": LOOP})
        for req in s.replay._reqs.values():
            req["requirement_id"] = "Dual or Two Hand Swords"
            for choice in req["allowed"]:
                choice["two_slots"] = two_slots
        return opens.score(s)
    assert one(True).status == "scored" and "it needs two weapons" in one(False).reasons[0]


def test_a_later_stat_set_does_not_take_the_row_of_the_first():
    """Its channel stays refused as the default does, also for a skill the default takes; nor does it take the speed or the cost rule."""
    s = modes.set_mode(opens.opened(tags=("Channel",), parts=(opens.stat_set(2),)), {"fire": {**RELEASE, "cost_scales": 1}})
    assert s.score(build(), bare()).status == "scored"
    late = s.score(build(part=2), bare())
    assert late.status == "refused" and "channel duration is unresolved" in late.reasons[0]
    o = modes.set_mode(opens.opened(), {"fire": LOOP}).open_skills
    assert [o.repeat("fire", part) for part in (1, 2)] == [LOOP, None]
    assert [o.own_speed_pct("fire", part, 1, "Weapon 1") for part in (1, 2)] == [50, 100]


def test_a_later_stat_set_keeps_its_own_reasons():
    s = modes.set_mode(opens.opened(tags=("Channel",), group=7), {"fire": LOOP})
    why = s.open_skills.unsettled("fire", 1, 2, frozenset({"Channel"}), None, None)
    assert CHANNEL in why and any("stat set 2" in w for w in why)


@pytest.mark.parametrize("row, alone, totem, trigger", [(LOOP, False, True, True), (PASSES, False, True, True), (RECAST, False, False, True)],
                         ids=("loop", "passes", "recast"))
def test_a_totem_and_a_trigger_do_not_take_the_rules_of_the_players_own_use(row, alone, totem, trigger):
    o = modes.set_mode(opens.opened(tags=("Channel",), group=7), {"fire": row}).open_skills
    found = [CHANNEL in o.unsettled("fire", 1, 1, frozenset({"Channel", *tags}), None, None, triggered=by) for tags, by in (
        ((), False), (("UsedByTotem",), False), ((), True))]
    assert found == [alone, totem, trigger]


def paired(stats=(), row=LOOP):
    s = modes.set_mode(opens.opened(tags=("Channel",), group=7, stats=stats), {"fire": row})
    return s.score(build(items=(wear("Weapon 1", "bow1"), wear("Weapon 2", "bow1")), hands=("Weapon 1", "Weapon 2")), bare())


def test_two_weapons_hit_together_at_the_slower_speed_when_the_client_says_so():
    got = paired((open_catalog.BOTH_WEAPONS,))
    assert got.status == "scored" and got.damage == 2 * PLAIN.damage and got.rate == F(9, 10)  # 1 s a use, an end of 1 s in 10
    assert "two weapons are not traced" in paired().reasons[0]
    assert "two weapons are not traced" in paired((open_catalog.BOTH_WEAPONS,), RELEASE).reasons[0]


def test_a_pair_of_swords_or_a_two_handed_one():
    s = modes.set_mode(opens.opened(), {"fire": LOOP})
    o = s.open_skills
    assert o.weapon("fire", "Dual or Two Hand Swords") and not opens.opened().open_skills.weapon("fire", "Dual or Two Hand Swords")
    with pytest.raises(ValueError, match="two weapons"):
        o.check_pair("Dual or Two Hand Swords", False, None)
    o.check_pair("Dual or Two Hand Swords", False, "Weapon 1"), o.check_pair("Dual or Two Hand Swords", True, None), o.check_pair("Bow", False, None)


def test_the_cost_per_second_follows_the_attack_speed_only_when_the_client_says_so():
    assert repeats.cost_scales({**LOOP, "cost_scales": 1}) and not repeats.cost_scales(LOOP) and not repeats.cost_scales(None) and not repeats.cost_scales(RECAST)


def test_the_map_claims_a_stat_as_modeled_only_where_the_hits_are_settled_and_the_score_changes():
    import coverage_map as cm
    got = cm.open_skill_claims()
    settled = {(skill, stat) for skill in catalog.SKILLS for stat, (status, _, why) in got[skill].items() if status == "modeled" and not why}
    rows = {(skill, stat) for skill, claims in repeats.claims().items() for stat, claim in claims.items() if claim[0] == "modeled"}
    assert rows <= settled and not rows  # each kind leaves something open, and the numbers of a recast object change no score yet
    assert all(claim[2] for claims in repeats.claims().values() for claim in claims.values() if claim[0] == "partial")
    assert repeats.claims()["ArcticCyclonePlayer"][open_catalog.BOTH_WEAPONS][0] == "partial"
