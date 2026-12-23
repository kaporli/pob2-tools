"""The recovery timeline of `score_block` and all opt-ins together (#372, #354): block chances of `combat.block`, recovery of the timelines the
community score uses. Every expected value is worked out in the test."""
import math
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_ailments  # noqa: E402
import test_ascendancy as ta  # noqa: E402
import test_charge_generators as tg  # noqa: E402
import test_crowd_control as tcc  # noqa: E402
import test_dot_taken as td  # noqa: E402
import test_elemental_ailments as te  # noqa: E402
from test_block import BUCKLER, KW, SNAP, STUN, TOWER, held, rows  # noqa: E402
from test_client_score import build, profile, wear  # noqa: E402
from test_condition_uptime import snap as uptime_snap  # noqa: E402
from test_defence_taken import RULES3  # noqa: E402
from test_sustain import CONSTANTS, SNAP as SUSTAIN, worn  # noqa: E402

from pob2opt.catalog import action_stats  # noqa: E402
from pob2opt.combat import block as model, defence_taken, elemental_taken, flasks, incoming, stun, sustain, uptime, window  # noqa: E402

REGEN = (19, [("life_regeneration_rate_per_minute_%", 120)])  # 2 percent a second
CALM = (("base_cannot_be_stunned", 1),)


def scorer(monkeypatch, sustained=True, nodes=(REGEN,)):
    with monkeypatch.context() as m:
        sc = td.scorer(m, nodes=nodes)
    sc.stun, sc.block = STUN, SNAP
    sc.conditions = {**KW, "chance_stats": {}, "always_stats": {}, "durations": {}, "skill_words": {}}
    sc.sustain = SUSTAIN if sustained else None
    return sc


def enemy(rate=4.0, size=30, window_s=60.0, kind="strike"):
    """The hit of the fixture enemy, a `size`-th of it, `rate` times a second."""
    e = profile(window=window_s)
    return replace(e, hit=incoming.sourced(replace(e.hit, hit_rate=rate, damage=tuple((k, v / size) for k, v in e.hit.damage)), kind))


def score(sc, *stats, base=None, nodes=(19,), foe=None, **kw):
    b = replace(held(base) if base else build(), nodes=nodes, extra_stats=tuple(rows(*stats)), enemy_level=30)
    out = sc.score_block(b, foe or enemy(), model.Scenario(**kw))
    assert out.status == "scored", out.reasons
    return out


def fight(life, damage, rate, regen, blocked=0.0, gain=0.0, heal=lambda t: 0.0):
    """Second of the first hit at which Life is gone: a hit every 1 / rate seconds, its mean damage and gain on block, and `regen` a second."""
    left = float(life)
    for n in range(1, 10 ** 5):
        t = n / rate
        left = min(life, left + regen / rate + heal(t))
        left -= damage * (1 - blocked)
        if left <= 0:
            return t
        left = min(life, left + gain * blocked)


# ---- one timeline ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("sustained", [False, True])
@pytest.mark.parametrize("stats", [(), (("additional_block_%", 30),), (("additional_block_%", 30), ("life_gained_on_block", 9)), (("base_maximum_ward", 90),),
                                   (("additional_block_%", 30), ("base_maximum_ward", 90), ("recover_X_ward_on_block", 3))])
def test_with_nothing_that_recovers_the_timeline_answers_as_the_hit_count(monkeypatch, sustained, stats):
    """At every window around the counted death: `aligned` holds for block, gains on block and the Ward behind Life."""
    sc = scorer(monkeypatch, sustained, nodes=((19, [("life_regeneration_rate_per_minute_%", 0)]),))
    sc._mana_regen = None
    for base in (None, TOWER):
        counted = float(score(sc, *CALM, *stats, base=base).survival["time_to_death"])
        assert math.isfinite(counted)
        for w in (counted * 0.5, counted * 0.999, counted * 1.001, counted * 2):
            got = score(sc, *CALM, *stats, base=base, foe=enemy(window_s=w)).survival
            assert got["survives"] is (counted > w), (stats, base, w)
            assert got["time_to_death"] == pytest.approx(counted)


def test_recovery_joins_the_blocks_as_a_hand_loop(monkeypatch):
    sc, foe = scorer(monkeypatch), enemy()
    for stats, blocked, gain in (((), 0.0, 0.0), ((("additional_block_%", 30),), 0.3, 0.0), ((("additional_block_%", 10), ("life_gained_on_block", 12)), 0.1, 12.0)):
        out = score(sc, *CALM, *stats, foe=foe)
        life = out.community.survival["life"]
        damage = sum(incoming.taken_per_hit(incoming.Defences(life, 0, 0, 0, tuple((t, -60) for t in ("fire", "cold", "lightning"))), foe.hit,
                                            rules=sc.rules).taken.values())
        died = fight(life, damage, 4.0, life * 0.02, blocked, gain)
        tl = out.survival["recovery"]["timeline"]
        assert tl["died_at_s"] == pytest.approx(died, abs=0.26), stats       # the counted clock takes the overkill of the last hit off
        assert out.survival["survives"] is False and score(sc, *CALM, *stats, foe=enemy(window_s=died * 0.98)).survival["survives"] is True
    assert "recovery" in score(scorer(monkeypatch, sustained=False), foe=foe).survival      # the leech model alone gives a timeline too


def test_leech_alone_and_the_recovery_model_give_one_answer(monkeypatch):
    for stats in ((), (("additional_block_%", 30), ("life_gained_on_block", 9))):
        a, b = (score(scorer(monkeypatch, s), *CALM, *stats).survival for s in (False, True))
        assert a["recovery"]["timeline"] == b["recovery"]["timeline"] and a["survives"] == b["survives"]


def test_every_recovery_on_block_follows_the_blocks_of_the_block_model(monkeypatch):
    sc = scorer(monkeypatch)
    half = ("additional_block_%", 40)
    for stat, value in (("gain_guard_equal_to_%_of_damage_blocked_on_block", 100), ("energy_shield_recharges_on_block_%", 100),
                        ("damage_blocked_%_recouped_as_mana", 100)):
        none = score(sc, *CALM, (stat, value)).survival["recovery"]
        some, bare = score(sc, *CALM, half, (stat, value)), score(sc, *CALM, half)
        assert some.survival["recovery"] != bare.survival["recovery"], stat
        if stat.startswith("energy"):
            assert none["recharge_starts_per_s"] == 0 and some.survival["recovery"]["recharge_starts_per_s"] == pytest.approx(bare.defence["blocks_per_s"])


def test_recouped_blocked_damage_is_the_share_the_block_model_prevents():
    """A hit of 800 a second: all of the blocked damage of each hit is recouped over 8 seconds."""
    pools = incoming.Defences(life=10 ** 6, energy_shield=0, armour=0, evasion=0, resistances=(), mana=10 ** 6, mana_share=100)
    hit = incoming.Hit(accuracy=100, damage=(("physical", 800),), hit_rate=1.0)
    plan = sustain.Plan(recoup=(("blocked", ("physical",), "mana", 1.0),), recoup_s={r: 8.0 for r in sustain.RESOURCES})

    def got(blocks, share):
        return sustain.survives(pools, hit, CONSTANTS, 9.0, plan, sustain.Met(blocks, {"physical": share}, (0.0, 0.0), pools, hit))["recouped"]["mana"]
    full = got(1.0, 1.0)
    assert full == pytest.approx(sum(800 * (9 - n) / 8 for n in range(1, 9)))
    assert got(0.5, 1.0) == pytest.approx(full / 2) and got(0.5, 0.6) == pytest.approx(full * 0.3) and got(0.0, 1.0) == 0


def test_the_ward_behind_life_takes_only_what_would_be_fatal():
    pools = incoming.Defences(life=1000, energy_shield=0, armour=0, evasion=0, resistances=())
    hit = incoming.Hit(accuracy=100, damage=(("physical", 300),), hit_rate=1.0)

    def died(reserve, life=0.0):
        return sustain.survives(pools, hit, CONSTANTS, 60.0, sustain.Plan(life=life), sustain.Met(0.0, {}, (0.0, 0.0), pools, hit, 0.0, reserve))["died_at_s"]
    # 1000 Life last three hits, 1000 + 500 four; Life recovery does not refill the Ward part
    assert (died(0.0), died(500.0)) == (4.0, 5.0)
    assert died(500.0, 100.0) == 7.0  # 100 a second, the first one lost on full Life: 1500 + 100 x (n - 1) - 300 x n is under 0 from n = 7.0
    # 250 a second: Life falls 50 a hit to 0 at the 15th, then the Ward 50 a hit. Ward counted as spare Life would waste recovery and end at 17
    assert died(500.0, 250.0) == 25.0
    assert window.plain_death(pools, hit, CONSTANTS, 500.0) == pytest.approx(5.0) and window.plain_death(pools, hit, CONSTANTS) == pytest.approx(10 / 3)


def test_the_time_of_a_parry_slows_what_the_skill_recovers(monkeypatch):
    """Life gained per hit: its rate falls by the part of the time the Parries take."""
    sc = scorer(monkeypatch, nodes=((19, [("base_life_gain_per_target", 3)]),))
    foe = enemy(rate=0.5, size=10, window_s=600.0)
    free, busy = (score(sc, *CALM, ("stun_threshold_+", 10 ** 6), base=BUCKLER, foe=foe, active_every=n) for n in (0, 2))
    rate = lambda out: sc._score(replace(held(BUCKLER), nodes=(19,), enemy_level=30), foe,  # noqa: E731
                                 {"pace": F(str(out.survival["recovery"]["pace"]))}).survival["recovery"]["life_per_s"]
    assert free.survival["recovery"]["pace"] == 1 and busy.survival["recovery"]["pace"] == pytest.approx((1 - 0.75 / 4) * (1 - busy.active["downtime"]))
    assert rate(busy) == pytest.approx(rate(free) * busy.survival["recovery"]["pace"])
    for out in (free, busy):
        life = out.community.survival["life"]
        died = fight(life, life / out.survival["total_hits"], 0.5, rate(out))
        assert out.survival["recovery"]["timeline"]["died_at_s"] == pytest.approx(died, abs=2.0)


# ---- every opt-in together -----------------------------------------------------------------------------------------------------------

HARD = ("stun_threshold_+%", -80)
STATS = (HARD, ("additional_block_%", 40), ("additional_block_chance_against_projectiles_%", 5), ("life_gained_on_block", 7),
         ("chance_to_gain_frenzy_charge_on_block_%", 100), ("shock_attackers_for_4_seconds_on_block_%_chance", 50))
# the same stats as the defence stat rows word them, which the synthetic text table (lexicon version 1) does not
ROWS = [{"source": "passive:60", "stat": s, "name": n, "kind": "BASE", "value": v, "damage_types": None, "tags_required": (), "keywords_required": (), "requires": ()}
        for s, n, v in (("additional_block_%", "BlockChance", 40), ("additional_block_chance_against_projectiles_%", "BlockProjectileChance", 5),
                        ("life_gained_on_block", "LifeOnBlock", 7))]


def everything(monkeypatch):
    """The scorer with defence stats, hit rules, leech, sustain, flasks, Mana, Stun by the client's functions, ailments, elemental, uptime,
    charges, ascendancy and the supports of the client."""
    sc = scorer(monkeypatch, nodes=(REGEN, (60, STATS)))
    split = defence_taken.split
    monkeypatch.setattr(defence_taken, "split", lambda got, *a: split(list(got) + ROWS, *a))
    sc.replay._defence_stats = sc.replay.hit_rules = sc.mana = True
    sc.rules = RULES3
    sc.elemental, sc.uptime, sc.charges, sc.ascendancy = te.SNAP, uptime_snap(), tg.charge_snapshot(), ta.SNAP
    sc.actions = {"schema": action_stats.SCHEMA, "rules": tcc.RULES, "stats": [], "effects": {}, "supports": {}}
    sc.ailments, sc.flasks = test_ailments.snap(), SUSTAIN.flasks
    on = ("stun", "block", "conditions", "sustain", "leech", "flasks", "elemental", "uptime", "charges", "ascendancy", "actions", "ailments")
    assert all(getattr(sc, name) is not None for name in on)
    return sc


@pytest.mark.parametrize("hands", [(), ("Weapon 1", "Weapon 2")])
def test_every_opt_in_together_counts_each_rule_once(monkeypatch, hands):
    sc, foe = everything(monkeypatch), enemy(rate=5.0, size=14, kind="projectile")
    items = (wear("Weapon 1", "bow1"), wear("Weapon 2", "bow1")) if hands else (wear("Weapon 1", "bow1"),)
    b = replace(build(items=items), nodes=(19, 60), hands=hands, enemy_level=30, supports=(("SupMore", 1),),
                flasks=(worn("life"),), flask_scenario=flasks.Scenario(kill_rate=0.5))
    probe = {}
    community = sc._score(b, foe, probe)
    assert community.status == "scored", community.reasons
    pools = (probe["hands"][0][1] if hands else probe)["pools"]
    assert dict(pools.block)["projectile"] == 45 and pools.block_gain == (7, 0, 0)                       # the community pools hold the same block already
    out = sc.score_block(b, foe)
    assert out.status == "scored", out.reasons
    # by hand: Light Stun and Freeze of the enemy's hits, from their own models on the community pools
    met = incoming.taken_per_hit(pools, foe.hit, rules=sc.rules)
    life = community.survival["life"]
    light = stun.taken(STUN, stun.read_stats(STUN, rows(HARD)), life, 0, met.taken, 5.0, met.evade_chance, False)
    lands = 1 - met.evade_chance / 100
    covered = math.ceil(float(light["duration_s"]) * 5.0 - 1e-9) - 1
    stunned = 1 - (1 - lands * float(light["chance_per_hit"])) ** covered
    ice = elemental_taken.taken(te.SNAP, elemental_taken.read_stats([]), life, 0, met.taken, 5.0 * lands * (1 - 0.45))["frozen_share"]
    assert out.defence["frozen_share"] == pytest.approx(float(ice)) and 0 < float(ice) < 1
    assert out.defence["hits_while_stunned"] == pytest.approx(stunned) and 0 < stunned < 1
    p = 0.45 * (1 - stunned) * (1 - float(ice))
    assert out.defence["passive_block"] == pytest.approx(p)
    # one block chance, one gain on block, one regeneration, one flask
    flask = community.survival["flasks"]["life_per_s"]
    assert flask > 1
    died = fight(life, sum(met.taken.values()), 5.0 * lands, life * 0.02 + flask, p, 7.0)
    assert out.survival["recovery"]["timeline"]["died_at_s"] == pytest.approx(died, abs=0.21)
    # one Shock, one block event: the dps is the community one times the Shock of 4 s windows
    full = sc.score_on_block(b, foe, uptime=uptime.Scenario(15))
    assert full.status == "scored", full.reasons
    lit = 1 - (1 - full.rates["block"] / 5.0 * 0.5) ** (5.0 * 4)
    assert full.rates["block"] == pytest.approx(5.0 * lands * p)
    assert float(full.dps) == pytest.approx(float(community.dps) * (1 + 0.2 * lit), rel=1e-6)
