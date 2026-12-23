"""Who meets a hit and what it costs (#372): the shares and times of `combat.block` against a run of the fight event by event."""
import random
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
from test_block import BUCKLER, SNAP, held, rows, scorer, strong_sure  # noqa: E402
from test_client_score import profile  # noqa: E402

from pob2opt.combat import block as model, on_block, uptime  # noqa: E402

ROLL = {"lock_end_ms": 350, "animation_ms": 600}
CALM = (("base_cannot_be_stunned", 1), ("stun_threshold_+", 10 ** 6))
HALF = ("additional_block_%", 50)
DEFLECT = ("base_deflection_rating_%_of_evasion_rating", 100)


def score(*pairs, rate=1.0, calm=CALM, base=BUCKLER, movement=ROLL, **kw):
    sc = scorer()
    sc.movement = {"dodge_roll": movement, "armour_permyriad": {}}
    foe = profile()
    foe = replace(foe, hit=replace(foe.hit, hit_rate=rate, accuracy=3))     # so that evasion and deflection count
    return sc.score_block(held(base), foe, model.Scenario(**{"hit_kind": "strike", **kw, "stats": tuple(rows(*calm, *pairs))}))


def simulate(rate, unable, every, roll, cost, dodged, blocked, deflected, prevented, more, sure, lasts, bar=(0.0, 0.0), hits=200_000, seed=11):
    """{"damage", "block", "roll", "active", "dps", "parried"}: per enemy hit, and per second of the fight. The player is unable to act for one
    part of the fight. In the other part the hits come one by one: an action waits for the one before it, and the skill fills the time between
    them. bar: percent of the Heavy Stun bar one active block builds, and percent it empties between two of them."""
    rng, out = random.Random(seed), dict.fromkeys(("damage", "block", "roll", "active", "dps", "parried"), 0.0)

    def passively(can_block, factor=1.0):
        if rng.random() < dodged:
            return
        if can_block and rng.random() < blocked:
            out["block"] += 1
            return
        out["damage"] += factor * (1 - prevented * (rng.random() < deflected))
    off = round(hits * unable)
    for _ in range(off):
        passively(False)
    out["dps"] = off / rate
    free = parried_to = down = harder = -1e9
    free, since, filled = 0.0, 0, 0.0
    pick = (1 / roll["every"]) / (1 - (1 / every if every else 0)) if roll else 0.0

    def attack(start, end):
        if end > start:
            helped = max(min(end, parried_to) - start, 0.0)
            out["dps"] += end - start + helped * ((1 + more / 100) * sure - 1)
            out["parried"] += helped
    for k in range(1, hits - off + 1):
        t = k / rate
        since += 1
        due = every and since >= every
        since = 0 if due else since
        if t < down - 1e-9:                                  # Heavy Stunned: an active block due now does not happen
            out["damage"] += 1
            continue
        if due:
            attack(free, t)
            free = max(free, t) + cost
            parried_to = free + lasts
            out["active"] += 1
            out["block"] += 1
            filled = max(filled - bar[1], 0.0) + bar[0] / (2.0 if t < harder - 1e-9 else 1.0)
            if filled >= 100 - 1e-9:
                down, harder, filled, free = t + 3.0, t + 10.0, 0.0, max(free, t + 3.0)
        elif roll and rng.random() < pick:
            attack(free, t)
            free = max(free, t) + roll["cost_s"]
            out["roll"] += 1
            if roll["kept"]:
                passively(True, roll["kept"])
        else:
            passively(True)
    attack(free, (hits - off) / rate)
    return {k: v / (hits / rate if k in ("dps", "parried") else hits) for k, v in out.items()}


BULWARK = (model.BULWARK, 1)
CASES = {
    "parry": dict(active_every=2), "roll": dict(roll_every=2, active_every=0), "parry and roll": dict(active_every=3, roll_every=4),
    "every hit answered": dict(active_every=2, roll_every=2), "wait": dict(active_every=4, roll_every=3, active_wait_s=0.7),
    "frozen": dict(active_every=3, roll_every=4, frozen_share=0.4), "always frozen": dict(active_every=3, roll_every=4, frozen_share=1),
    "bulwark": dict(active_every=3, roll_every=3, pairs=(BULWARK,)), "bulwark frozen": dict(active_every=0, roll_every=2, frozen_share=0.5, pairs=(BULWARK,)),
    "long debuff": dict(active_every=8, roll_every=3, rate=2.0), "Heavy Stun": dict(active_every=3, roll_every=5, frozen_share=0.2, calm=CALM[:1]),
}


@pytest.mark.parametrize("name", CASES)
def test_the_shares_and_times_are_those_of_a_fight(name):
    case = dict(CASES[name])
    pairs, rate = case.pop("pairs", ()), case.pop("rate", 1.0)
    got = score(HALF, DEFLECT, *pairs, rate=rate, **case)
    assert got.status == "scored", got.reasons
    d, act, unable = got.defence, got.active, case.get("frozen_share", 0.0)
    plain = score(HALF, DEFLECT, rate=rate, active_every=0).defence                     # the chances of a hit nothing else meets
    assert 10 < plain["evade"] < 90 and 10 < plain["deflect"]["effective"] < 90
    every, roll = case["active_every"], d["dodge_roll"]
    p = plain["block"]["effective"] / 100
    if act.get("every") and act["gap_s"] <= model.RECENTLY_S:
        p = d["block"]["effective"] / 100
    bar = (0.0, 0.0)
    if act.get("downtime"):
        bar = act["per_block_pct"], 50 * max(act["gap_s"] - 2.0, 0.0)                    # empties half a second after 2 s without a block
    run = simulate(rate, unable, every, roll, 0.75 + case.get("active_wait_s", 0.0), plain["evade"] / 100, p, plain["deflect"]["effective"] / 100,
                   plain["deflect"]["prevented"] / 100, got.parried["more_pct"], strong_sure(got), got.parried["duration_s"], bar)
    s, lands = d["shares"], 1 - d["evade"] / 100
    assert sum(s[k] for k in ("unable", "heavy", "active", "avoided", "passive")) == pytest.approx(1)
    assert d["damage_kept"]["physical"] * lands == pytest.approx(run["damage"], abs=0.006)
    assert d["blocks_per_s"] / rate == pytest.approx(run["block"], abs=0.006)
    assert (s["active"], s["rolled"]) == (pytest.approx(run["active"], abs=0.006), pytest.approx(run["roll"], abs=0.006))
    assert float(got.dps / got.community.dps) == pytest.approx(run["dps"], rel=0.015)
    if s["active"]:
        free = act["gap_s"] - act["cost_s"] - act["roll_s"]
        attacking = (1 - unable) * (1 - act["downtime"]) * free / act["gap_s"] / act["attack_share"]
        assert on_block.parried_share(act, got.parried["duration_s"], 0.5, False) * attacking == pytest.approx(run["parried"], rel=0.015)
    assert ("downtime" in act and act["downtime"] > 0.05) == (name == "Heavy Stun")


def test_a_player_who_cannot_act_neither_blocks_nor_rolls_nor_loses_time():
    """Frozen for a share of the time: that share is a player without any active defence, the rest the one that is never Frozen."""
    for kw in (dict(active_every=3), dict(active_every=0, roll_every=3), dict(active_every=3, roll_every=3), dict()):
        free, half, always = (score(HALF, frozen_share=u, **kw) for u in (0, 0.5, 1))
        idle = score(active_every=0, frozen_share=1)
        assert always.defence["active_share"] == always.defence["shares"]["rolled"] == always.defence["blocks_per_s"] == 0
        assert float(always.dps) == pytest.approx(float(always.community.dps)) and always.survival["total_hits"] == idle.survival["total_hits"]
        assert "every" not in always.active and always.parried is not None
        assert float(half.dps) == pytest.approx((float(free.dps) + float(always.dps)) / 2)
        for share in ("active", "rolled", "passive"):
            assert half.defence["shares"][share] == pytest.approx(free.defence["shares"][share] / 2)
    assert free.active["every"] == half.active["every"]


def test_an_avoided_hit_does_not_stun():
    kw = dict(rate=2.5, calm=(("stun_threshold_+%", -80),), active_every=0)              # a Light Stun covers the next hit only
    free, rolled = (score(**kw, roll_every=n).defence["hits_while_stunned"] for n in (0, 2))
    assert 0 < rolled == pytest.approx(free / 2)
    assert score(**kw, roll_every=2, hit_kind="spell").defence["hits_while_stunned"] > 0


def test_intimidate_on_block_takes_the_blocks_of_the_block_score():
    from test_debuffs import SNAP as DEBUFFS, scenario
    sc = scorer()
    sc.debuffs, sc.movement = DEBUFFS, {"dodge_roll": ROLL, "armour_permyriad": {}}
    stat = ("intimidate_enemy_on_block_for_duration_ms", 4000)
    fight = model.Scenario(hit_kind="strike", active_every=4, stats=tuple(rows(*CALM, HALF)))
    foe = profile()
    rate = sc.score_block(held(BUCKLER), foe, fight).defence["blocks_per_s"]
    alone = sc.score_debuffs(held(BUCKLER), foe, scenario(stat))
    got = sc.score_debuffs(held(BUCKLER), foe, replace(scenario(stat), block=fight))
    assert "intimidated" not in alone.debuffs and rate > 0                               # the community pools hold no block
    assert got.debuffs["intimidated"]["uptime"] == pytest.approx(uptime.window_uptime(rate, 4))
    assert got.dps > alone.dps and got.survival["time_to_death"] > alone.survival["time_to_death"]
    refused = sc.score_debuffs(held(BUCKLER), foe, replace(scenario(stat), block=replace(fight, active_every=1)))
    assert refused.status == "refused" and "no time left" in refused.reasons[0]


def test_the_times_of_parries_and_rolls_add_up():
    slow = ("dodge_roll_speed_+%", -80)
    both = dict(active_every=2, active_wait_s=0.7)
    assert score(slow, **both).status == score(slow, active_every=0, roll_every=2).status == "scored"
    out = score(slow, **both, roll_every=2)                                              # 1.45 s and 0.78 s of every 2 s
    assert out.status == "refused" and "no time left" in out.reasons[0]
    got = score(**both, roll_every=2)                                                    # 1.45 s and 0.35 s of every 2 s
    assert got.active["roll_s"] == pytest.approx(0.35) and float(got.dps / got.community.dps) == pytest.approx(0.1, rel=2e-3)  # no use fits in 0.2 s of Parried
    out = score(active_every=1, roll_every=9)                                            # a hit that is parried is not rolled
    assert out.status == "refused" and "than enemy hits" in out.reasons[0]
    out = score(rate=3.0, active_every=0, roll_every=1)                                  # 0.35 s of every 0.33 s
    assert out.status == "refused" and "takes longer" in out.reasons[0]


def test_a_roll_takes_its_hit_from_the_passive_block_not_from_the_parries():
    got = score(HALF, active_every=2, roll_every=2).defence                              # every hit has an answer
    assert got["blocks_per_s"] == pytest.approx(0.5, abs=2e-3) and got["damage_kept"]["physical"] == pytest.approx(0, abs=2e-3)
    free, rolled = (score(HALF, active_every=0, roll_every=n).defence for n in (0, 4))
    assert rolled["blocks_per_s"] == pytest.approx(0.75 * free["blocks_per_s"])          # an avoided hit is not blocked
    held_up = score(HALF, BULWARK, active_every=0, roll_every=4).defence
    assert held_up["blocks_per_s"] == pytest.approx(free["blocks_per_s"])                # with Bulwark it lands, so it can be


def test_the_automatic_parry_leaves_the_rolled_hits_alone():
    for rate in (0.2, 0.5, 1.0, 2.0):
        for every in (2, 3):
            tried = [score(HALF, rate=rate, roll_every=every, active_every=n) for n in (0, *range(1, 30))]
            best = max(float(o.dps) for o in tried if o.status == "scored")
            got = score(HALF, rate=rate, roll_every=every)
            assert got.status == "scored" and float(got.dps) == pytest.approx(best), (rate, every)
    assert score(HALF, rate=0.2, roll_every=2).active["every"] == 2                      # alone it would parry every hit
    assert "every" not in score(HALF, roll_every=1).active                               # no hit is left


def test_the_best_parry_with_rolls_and_a_stun_bar():
    seen = set()
    for magnitude, duration, threshold, rate in ((150, 150, 0, 1.0), (150, 150, -70, 1.0), (150, 400, -85, 2.0), (50, 50, -60, 2.0), (300, 0, -50, 0.7)):
        calm = (("base_cannot_be_stunned", 1), ("parried_magnitude_+%", magnitude), ("parry_skill_effect_duration_+%", duration), ("stun_threshold_+%", threshold))
        tried = [(float(o.dps), n) for n in (0, *range(2, 120)) for o in [score(calm=calm, rate=rate, roll_every=3, active_every=n)] if o.status == "scored"]
        got = score(calm=calm, rate=rate, roll_every=3)
        assert float(got.dps) == pytest.approx(max(tried)[0]), (magnitude, duration, threshold, rate)
        seen.add(got.active.get("every"))
    assert len(seen) > 3


def test_a_block_fills_the_ward_at_most_once():
    pool = {"maximum": 100, "regen_per_s": 0.0, "spend_per_s": 0.0, "on_block": 1000}
    # 10 of the 100 come back per hit of 50: 100 = n x 40 + 10
    assert model.ward_as_life(pool, 50, 1.0, 0.1) == pytest.approx(112.5) == model.ward_as_life({**pool, "on_block": 100}, 50, 1.0, 0.1)
    more = [model.ward_as_life({**pool, "on_block": n}, 50, 1.0, 0.1) for n in range(0, 300, 20)]
    assert more == sorted(more) and more[0] == 100
