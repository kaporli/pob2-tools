"""What blocks and parries set off (#372, opt-in): `combat.on_block` and `ClientScorer.score_on_block` on the synthetic engine of
test_condition_uptime. Every expected value is worked out in the test."""
import random
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent)]
import test_block as tb  # noqa: E402
import test_condition_uptime as tu  # noqa: E402
import test_elemental_ailments as te  # noqa: E402
from test_client_score import attack_engine, build, profile, wear  # noqa: E402

from pob2opt.combat import block, on_block, uptime  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

BLOCKED = tu.v3_entry("SupBlocked", ("x_blocked", "Damage", "MORE", 50, None, (), ("if_you've_blocked_recently",), None))
PARRIED = tu.v3_entry("SupParried", ("x_parried", "Damage", "MORE", 50, None, (), ("if_you've_successfully_parried_recently",), None))
HALF = ("additional_block_%", 50)
SURE = (("base_cannot_be_stunned", 1), ("stun_threshold_+", 10 ** 6))


def scorer(*tags):
    engine, costs = attack_engine((*tu.SUPPORTS, BLOCKED, PARRIED), "v3")
    out = cs.ClientScorer(engine, costs, None, {"damage": "t"}, F(0), stun=tb.STUN, uptime=tu.snap())
    out.block, out.conditions = tb.SNAP, {**tb.KW, "chance_stats": {}, "always_stats": {}, "durations": {}, "skill_words": {}}
    out.elemental = te.SNAP
    if tags:
        out.replay._tags = {**out.replay._tags, "fire": out.replay.skill_tags("fire") | set(tags)}
    return out


def score(*pairs, sup=(), base=None, up=None, sc=None, **kw):
    worn = {} if base is None else {"items": (wear("Weapon 1", "bow1"), {"slot": "Weapon 2", "base_id": base, "mods": ()})}
    b = build(supports=tuple((e, 1) for e in sup), **worn)
    got = (sc or scorer()).score_on_block(b, profile(), block.Scenario(**{"hit_kind": "strike", **kw, "stats": tuple(tb.rows(*pairs))}), up or uptime.Scenario(15))
    assert got.status == "scored", got.reasons
    return got


HITS = float(profile().hit.hit_rate)


def test_without_a_block_stat_the_score_is_the_block_score():
    got = score()
    assert float(got.dps) == pytest.approx(float(got.block.dps)) and got.survival == got.block.survival and not got.consumed
    assert got.rates == {"block": 0, "active_block": 0, "parry": 0} and len(got.digest) == 64


def test_blocks_are_the_event_of_charges_and_recently_rows():
    got = score(HALF, sup=("SupBlocked",))
    words = {c["condition"]: c for c in got.uptime.conditions}
    lit = words["if you've blocked recently"]
    assert got.rates["block"] == pytest.approx(got.block.defence["blocks_per_s"])
    assert lit["uptime"] == pytest.approx(uptime.window_uptime(got.rates["block"], 4)) and lit["basis"] == "sources"
    plain, most = score(sup=("SupBlocked",)), score(("additional_block_%", 75), ("additional_maximum_block_%", 25), sup=("SupBlocked",))
    # The weighted dps lies between the dps without the row and with it, at the uptime of the event.
    sc = scorer()
    b = build(supports=(("SupBlocked", 1),), conditions=frozenset({"if you've blocked recently"}))
    full = float(sc.score(b, profile()).dps)
    assert float(got.dps) == pytest.approx(float(plain.dps) + lit["uptime"] * (full - float(plain.dps)), rel=1e-6)
    assert plain.dps < got.dps < most.dps < full
    for stat, sup in (("chance_to_gain_frenzy_charge_on_block_%", "SupFrenzy"),):
        some, more = score(HALF, (stat, 20), sup=(sup,)), score(HALF, (stat, 100), sup=(sup,))
        assert score(HALF, sup=(sup,)).dps < some.dps < more.dps
        assert ("declared", stat, 20) in some.consumed
        none = score((stat, 100), sup=(sup,))
        assert none.dps == score(sup=(sup,)).dps and none.skipped[0][3] == "no block"


def test_penetration_is_read_by_the_conversion_model_only():
    """The rows of the plain hit model have no penetration: without the damage conversion snapshot the stat counts for nothing and says so."""
    from test_damage_matrix import snap as conversion_snap
    stat, off, on = (on_block.PENETRATION, 30), scorer(), scorer()
    on.replay.enable_conversion(conversion_snap())
    without, read = score(HALF, stat, sc=off), score(HALF, stat, sc=on)
    assert ("declared", *stat, "needs the damage conversion snapshot") in without.skipped and ("declared", *stat) not in without.consumed
    assert ("declared", *stat) in read.consumed
    assert on_block.claims()[on_block.PENETRATION][0] == "partial"


def test_parries_are_an_event_and_give_the_parried_share():
    got = score(("parried_magnitude_+%", 100), *SURE, base=tb.BUCKLER, sup=("SupParried",))
    act = got.block.active
    unable = got.block.defence["shares"]["unable"]                                      # Light Stunned: no Parry, and attacks without the debuff
    assert 0 < unable < 1 and act["downtime"] == 0
    assert got.rates["parry"] == got.rates["active_block"] == pytest.approx(HITS / act["every"] * (1 - unable))
    free = act["gap_s"] - act["cost_s"]
    able = (1 - unable) * free / act["gap_s"]
    assert got.effects["parried_share"] == pytest.approx(min(2.0, free) / free * able / (able + unable))
    assert {c["condition"]: c["uptime"] for c in got.uptime.conditions}["if you've successfully parried recently"] > 0
    # what score_block makes of the debuff counts once: the condition is the only other gain
    alone = score(("parried_magnitude_+%", 100), *SURE, base=tb.BUCKLER)
    assert float(alone.dps) == pytest.approx(float(alone.block.dps))


def test_the_share_of_attacks_on_a_parried_enemy():
    act = {"every": 3, "gap_s": 3.0, "cost_s": 0.75}
    assert on_block.parried_share(act, 2.0, 0.5, False) == pytest.approx(2 / 2.25)
    assert on_block.parried_share(act, 9.0, 0.5, False) == 1
    assert on_block.parried_share(act, 2.0, 0.5, True) == pytest.approx(0.5 / 2.25)
    rolling = {**act, "roll_s": 0.45, "parried_s": 1.7, "attack_share": 0.5}
    assert on_block.parried_share(rolling, 2.0, 0.5, False) == pytest.approx(1.7 / 1.8 / 2)
    assert on_block.parried_share(rolling, 2.0, 0.5, True) == pytest.approx(0.5 / 1.8 / 2)
    assert on_block.parried_share(act, 0, 0.5, True) == 0 and on_block.parried_share({}, 2.0, 0.5, False) == 0


def test_the_window_is_a_trial_per_hit():
    assert on_block.window(1.0, 0.5, 4) == pytest.approx(1 - 0.5 ** 4)
    assert on_block.window(1.0, 1, 4) == 1 and on_block.window(0, 1, 4) == 0 and on_block.window(1, 0, 4) == 0
    rng = random.Random(1)
    lit, last, n = 0, -9, 200_000
    for k in range(n):                      # a hit each second, seen just after it
        if rng.random() < 0.3:
            last = k
        lit += k - last < 4
    assert on_block.window(1.0, 0.3, 4) == pytest.approx(lit / n, abs=0.01)


def test_shock_on_block_needs_its_snapshot_and_a_block():
    shock = (on_block.SHOCK, 50)
    got, base = score(HALF, shock), score(HALF)
    chance = got.rates["block"] / HITS
    time = 1 - (1 - chance / 2) ** (4 * HITS)
    assert float(got.dps) == pytest.approx(float(base.dps) * (1 + 0.2 * time), rel=1e-6)
    assert score(HALF, shock, ("shock_effect_+%", 50)).effects["shock"]["magnitude_pct"] == pytest.approx(30)
    assert score(HALF, shock, ("shock_effect_+%", 900)).effects["shock"]["magnitude_pct"] == 50   # the maximum of any Shock
    assert score(shock).skipped == (("declared", *shock, "no block"),)
    bare = scorer()
    bare.elemental = None
    assert "snapshot" in score(HALF, shock, sc=bare).skipped[0][3]


def test_the_next_attack_after_a_parry():
    ranged, melee = on_block.NEXT
    bow = scorer("Projectile")
    base = score(*SURE, base=tb.BUCKLER, active_every=3, sc=bow)
    got = score((ranged, 40), *SURE, base=tb.BUCKLER, active_every=3, sc=bow)
    assert got.dps > base.dps and got.effects[ranged] == pytest.approx(float(got.dps / base.dps))
    # Between two parries (gap less the 0.75 s of one) there is time for free / use time attacks; one of them has the bonus.
    b = replace(build(items=(wear("Weapon 1", "bow1"), {"slot": "Weapon 2", "base_id": tb.BUCKLER, "mods": ()})), extra_rows=(
        {"source": "x", "stat": "x", "name": "Damage", "kind": "INC", "value": 40, "damage_types": None, "tags_required": ("Attack",),
         "keywords_required": (), "requires": ()},))
    alone = float(bow.score(b, profile()).dps / got.block.community.dps)
    attacks = (3 / HITS - 0.75) * float(got.block.community.rate)
    unable = got.block.defence["shares"]["unable"]
    able = (1 - unable) * (1 - 0.75 * HITS / 3)
    assert alone > 1.2 and got.effects[ranged] == pytest.approx(1 + (alone - 1) / attacks * able / (able + unable))
    fist = scorer("Melee")
    assert score((melee, 40), *SURE, base=tb.BUCKLER, active_every=3, hit_kind="projectile", sc=fist).effects[melee] > 1
    for pairs, kw in (((melee, 40), {"sc": bow}), ((ranged, 40), {}), ((ranged, 40), {"hit_kind": "projectile", "sc": bow}),
                      ((ranged, 40), {"active_every": 0, "sc": bow})):
        out = score(pairs, *SURE, **{"base": tb.BUCKLER, "active_every": 3, **kw})
        assert out.skipped and pairs[0] not in out.effects
    act = {"every": 1, "gap_s": 2.0, "cost_s": 0.75}
    assert on_block.next_attack(act, 5, 1.4) == pytest.approx(1.4) and on_block.next_attack(act, 0.5, 1.4) == pytest.approx(1.16)
    assert on_block.next_attack({}, 1, 1.4) == 1


def test_lucky_crits_against_a_parried_enemy():
    assert on_block.crit_luck(0.5, 2.0, 1, 1.0) == pytest.approx(1.75 / 1.5)
    assert on_block.crit_luck(0.5, 2.0, -1, 0.5) == pytest.approx(1 + 0.5 * (1.25 / 1.5 - 1)) and on_block.crit_luck(0.5, 2.0, 0, 1) == 1
    luck = (on_block.CRIT_LUCK, 1)
    assert score(luck, *SURE, base=tb.BUCKLER, active_every=3).dps > score(*SURE, base=tb.BUCKLER, active_every=3).dps
    assert score(luck).skipped[0][3] == "no Parried enemy"


def test_armour_of_blocks_counts_for_the_time_since_the_last_one():
    flat = (on_block.ARMOUR, 5000)
    base, got = score(HALF), score(HALF, flat)
    assert got.dps == base.dps and got.survival["total_hits"] > base.survival["total_hits"]
    assert got.effects["armour"]["uptime"] == pytest.approx(1 - (1 - got.rates["block"] / HITS) ** (4 * HITS))
    assert score(flat).survival == score().survival and score(flat).skipped


def test_events_the_model_counts_cannot_be_declared():
    sc = scorer()
    out = sc.score_on_block(build(), profile(), block.Scenario(hit_kind="strike"), uptime.Scenario(events={"block": 1.0}))
    assert out.status == "refused" and "block" in out.reasons[0]
    b = build(items=(wear("Weapon 1", "bow1"), {"slot": "Weapon 2", "base_id": tb.BUCKLER, "mods": ()}))
    out = sc.score_on_block(b, profile(), block.Scenario(hit_kind="strike"), uptime.Scenario(parried_uptime=0.5))
    assert out.status == "refused" and "Parried" in out.reasons[0]
    assert sc.score_on_block(build(), profile(), block.Scenario()).status == "refused"  # no hit kind


@pytest.mark.parametrize("stat", sorted(on_block.STATS - set(on_block.EVENT_STATS)))
def test_more_of_a_stat_never_lowers_the_score(stat):
    last = None
    for value in (0, 1, 10, 40, 100):
        got = score(HALF, (stat, value), *SURE, base=tb.BUCKLER, sup=("SupFrenzy",), sc=scorer("Projectile"))
        now = (float(got.dps), float(got.survival["total_hits"]))
        assert last is None or (now[0] >= last[0] * (1 - 1e-9) and now[1] >= last[1] * (1 - 1e-9)), (value, last, now)
        last = now


def test_the_community_score_does_not_change():
    sc, b = scorer(), build()
    assert replace(b, extra_defence_rows=()) == b and sc.score(b, profile()).digest == sc.score_on_block(
        b, profile(), block.Scenario(hit_kind="strike"), uptime.Scenario(15)).block.community.digest
