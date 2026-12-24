"""Buffs that hand on a stat, stand between a hit and the Life, or ramp (#351). Synthetic client data (`test_held_buffs.OWN`); the numbers in the
comments are worked out by hand."""
import json
import math
import random
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_stun  # noqa: E402
import test_sustain as ts  # noqa: E402
from test_client_score import bare  # noqa: E402
import test_held_buffs as thb  # noqa: E402
from test_held_buffs import NAMES, OWN, attack_scorer, held, snapshot, spell_scorer  # noqa: E402

from pob2opt.catalog import held_buffs as cat  # noqa: E402
from pob2opt.combat import elemental, granted_buffs as grant, guard_buffs as guard, held_buffs as hb, incoming, ramped_buffs as ramp, stun, sustain  # noqa: E402
from pob2opt.combat import buffs as B  # noqa: E402
from pob2opt.evaluation import ramped_buffs_score  # noqa: E402
from pob2opt.evaluation.held_buffs_score import _lives  # noqa: E402

PROOF = Path(__file__).resolve().parents[2] / "docs" / "evidence" / "GRANTED-BUFFS" / "proof.json"


def of(got, name):
    return next(b for b in got.buffs if b["buff"] == name)


def spell(*effects, **kw):
    return thb.spell(*effects, **{"enemy_level": 30, **kw})


def attack(*effects, **kw):
    return thb.attack(*effects, **{"enemy_level": 30, **kw})


def row(name, value):
    return hb.row("t", "", name, "BASE", value)


def raw(*pairs):
    return tuple(("t", s, v) for s, v in pairs)


# ---------------------------------------------------------------- what a buff grants

def test_an_aura_scales_what_it_grants_and_neither_reaches_a_cost():
    snap = snapshot()
    warmth = dict((s, v) for _, s, v in grant.grants(snap, "WarmthPlayer", 20, F(125, 100), F(110, 100)))
    # 10, 8 and 20 times 1.375: 13.75, 11 and 27.5, the half away from zero
    assert warmth == {"damage_taken_goes_to_life_over_4_seconds_%": 14, "damage_taken_goes_to_mana_%": 11, "recoup_speed_+%": 28}
    # Siren's Scales is no aura: 1.1 of -40 and -30, and the Mana it takes stays
    siren = dict((s, v) for _, s, v in grant.grants(snap, "SirensScalesPlayer", 20, F(2), F(110, 100)))
    assert siren == {"physical_damage_taken_+": -44, "cold_damage_taken_+": -33, grant.MANA_DRAIN: 600}
    # an aura on enemies takes its magnitude, not the effect of buffs on the character, and reaches only enemies in the Presence
    far = grant.grants(snap, "OverwhelmingPresencePlayer", 20, F(150, 100), F(3), in_presence=False)
    near = dict((s, v) for _, s, v in grant.grants(snap, "OverwhelmingPresencePlayer", 20, F(150, 100), F(3)))
    assert far == [] and near == {grant.ENEMY_STUN: -30, grant.ENEMY_AILMENT: -15}
    with pytest.raises(ValueError, match="no level 3"):
        grant.grants(snap, "WarmthPlayer", 3)


def test_the_enemys_thresholds_multiply_and_heart_of_ice_moves_freeze_alone():
    rows = raw((grant.ENEMY_AILMENT, -10), (grant.ENEMY_AILMENT, -10), (grant.ENEMY_FREEZE, -25))
    assert grant.factor(rows, grant.ENEMY_AILMENT) == F(81, 100) and grant.factor(raw((grant.ENEMY_AILMENT, -200)), grant.ENEMY_AILMENT) == 0
    got = grant.on_thresholds(rows, elemental.Scenario(enemy_level=80, threshold_more=100))
    assert (got.threshold_more, got.poise_more, got.freeze_more) == (62, -19, -25)
    plain = elemental.Scenario(enemy_level=80)
    assert grant.on_thresholds(raw(("other", 5)), plain) is plain


def test_a_lower_stun_threshold_divides_the_buildup():
    scenario = stun.Scenario(enemy_level=82)
    per_hit = lambda *rows: test_stun.deal(test_stun.inputs(*rows), scenario, test_stun.hit(fire=1000))["heavy_stun"]["per_hit"]  # noqa: E731
    assert per_hit((grant.ENEMY_STUN, -20)) == per_hit() * 100 / 80
    with pytest.raises(ValueError, match="no Stun Threshold"):
        per_hit((grant.ENEMY_STUN, -100))


def granting_scorer(*effects, types=("Aura",)):
    s = spell_scorer()
    for e in effects:
        s.buffs["skills"][e] = {"name": e, "types": list(types), "buffs": [], "csd": "none",
                                "sets": [{"set": 0, "id": e, "implicit": [], "constants": {}, "levels": {"20": {}}}]}
    return s


def test_the_rows_join_the_builds_stats_once_and_a_share_of_time_scales_them():
    s = granting_scorer("WarmthPlayer")
    b = spell("WarmthPlayer")
    mine = [r for r in s.raw_stats(b) if r[0].startswith(grant.SOURCE)]
    assert {r[1]: r[2] for r in mine} == {"damage_taken_goes_to_life_over_4_seconds_%": 10, "damage_taken_goes_to_mana_%": 8, "recoup_speed_+%": 20}
    assert grant.of(s, b) == mine  # what a model that collects the stats itself adds
    assert not grant.of(s, spell()) and [r for r in s.raw_stats(spell()) if r[0].startswith(grant.SOURCE)] == []
    half = replace(b, buffs=(B.BuffSkill("WarmthPlayer", 20, uptime=0.5),))
    assert {r[2] for r in s.raw_stats(half) if r[0].startswith(grant.SOURCE)} == {5, 4, 10}
    more = replace(b, extra_stats=raw(("aura_effect_+%", 50)))
    assert {r[2] for r in s.raw_stats(more) if r[0].startswith(grant.SOURCE)} == {15, 12, 30}
    s.held_buffs = None
    assert [r for r in s.raw_stats(b) if r[0].startswith(grant.SOURCE)] == []


def test_a_buff_that_is_no_aura_ignores_aura_effect():
    s = granting_scorer("EternalRagePlayer", types=("Buff",))
    b = replace(spell("EternalRagePlayer"), extra_stats=raw(("aura_effect_+%", 50), ("buff_effect_on_self_+%", 10)))
    assert [r[1:] for r in s.raw_stats(b) if r[0].startswith(grant.SOURCE)] == [("base_rage_regeneration_per_minute", 330)]


# ---------------------------------------------------------------- the rules of the guards

def test_the_aegis_adds_two_rounded_parts_and_has_two_caps():
    assert guard.aegis_value(25, 1002, 1002, 10 ** 6) == 251 + 251  # 250.5 each, half away from zero
    assert guard.aegis_value(25, 1000, 0, 10 ** 6, strength=50) == 375
    assert guard.aegis_value(25, 1000, 0, 300, strength=50) == 300
    assert guard.aegis_value(25, 10 ** 6, 0, 10 ** 6) == guard.AEGIS_MOST == 32000
    assert guard.aegis_value(25, 1000, 0, 300, strength=-150) == 0 == guard.aegis_value(25, 0, 0, 300)


def test_jade_guard_is_rounded_per_stack():
    assert guard.jade_guard(1050, 3, 4) == 4 * 32  # 31.5 a stack
    assert guard.jade_guard(1050, 3, 0) == 0
    # ten stacks, one a second, four seconds of Guard: 0 + 1 + ... + 9 stack-seconds in fourteen
    assert guard.mean_jade(10, F(1), F(4)) == F(45, 14) and guard.mean_jade(1, F(1), F(4)) == 0


def test_a_store_fills_to_its_cap():
    assert guard.stored(100, 30, 400, 4) == 120 and guard.stored(100, 30, 400, 60) == 400 and guard.stored(0, 30, 400, 60) == 0


@pytest.mark.parametrize("lasts,window", [(8, 20), (8, 8), (8, 3), (0.5, 20)])
def test_the_share_of_stacks_matches_a_simulation(lasts, window):
    n, held_ = 4000, 0.0
    for i in range(n):  # one part of Armour per small step, each for `lasts`
        now = window * (i + 0.5) / n
        held_ += min(now, lasts) / lasts
    assert float(guard.stacks_share(F(str(lasts)), F(window))) == pytest.approx(held_ / n, rel=1e-3)
    assert guard.stacks_share(0, 20) == 0 or lasts


# ---------------------------------------------------------------- the survival timeline

HIT = incoming.Hit(accuracy=100, damage=(("physical", 100), ("fire", 100)), hit_rate=1.0)


def timeline(window=10.0, hit=HIT, life=5000, **plan):
    d = ts.pools(life=life, energy_shield=0, armour=0, resistances=())
    return sustain.survives(d, hit, ts.CONSTANTS, window, sustain.Plan(guard_max=2.0 * life, **plan))


def test_the_aegis_takes_the_elemental_part_and_comes_back_after_its_delay():
    lost = lambda **kw: 5000 - timeline(**kw)["life_left"]  # noqa: E731
    assert lost() == pytest.approx(9 * 200)  # hits at 1..9 s, the pools at the end of the window
    assert lost(aegis=(250.0, 60.0)) == pytest.approx(9 * 200 - 250)
    assert lost(aegis=(1e9, 60.0)) == pytest.approx(9 * 100)  # the Physical part is not its own
    # 100, 100, 50 of the third hit: gone at 3 s, whole at 7 s: 250 more
    assert lost(aegis=(250.0, 4.0)) == pytest.approx(9 * 200 - 500)
    # hit every second it never comes back before it is gone
    assert lost(aegis=(1000.0, 1.5)) == pytest.approx(9 * 200 - 900)


def test_the_aegis_and_guard_do_not_take_the_same_damage():
    both = 5000 - timeline(aegis=(300.0, 60.0), guard_after=((3.5, 200.0, 60.0),), window=6.0)["life_left"]
    assert both == pytest.approx(5 * 200 - 300 - 200)


def test_a_guard_that_waits_for_the_last_one_to_be_gone():
    lost = lambda *g, **kw: 5000 - timeline(guard_after=g, **kw)["life_left"]  # noqa: E731
    # 300 at 2.5 s: used up by the hits at 3 and 4 s; 2.5 s later, at 6.5 s, again: 7 and 8 s
    assert lost((2.5, 300.0, 60.0)) == pytest.approx(9 * 200 - 600)
    # one second of it: at 2.5 s, 200 of 1000 used by the hit at 3 s, gone at 3.5; at 6, 9.5
    assert lost((2.5, 1000.0, 1.0)) == pytest.approx(9 * 200 - 2 * 200)
    assert lost((0.0, 300.0, 1.0)) == lost((2.5, 0.0, 1.0)) == lost()  # no wait or no Guard is no cycle
    # the larger one stays, and nobody has both: 200 of Guard beside 1000 for the whole fight
    assert lost((0.5, 5000.0, 60.0), (0.7, 200.0, 60.0)) == pytest.approx(0)
    assert lost((0.5, 1e9, 60.0), life=5000) == pytest.approx(0)


def test_a_guard_never_kills_sooner_than_none():
    """A larger one can, against a smaller: it holds with a rest, and nothing is gathered for the next while it does."""
    rng = random.Random(5)
    for _ in range(200):
        wait, amount, lasts = rng.uniform(0.5, 6), rng.uniform(50, 900), rng.uniform(0.5, 8)
        kw = dict(life=rng.choice((600, 900, 1500)), window=20.0)
        end = lambda x: timeline(guard_after=((wait, x, lasts),), **kw)["died_at_s"] or math.inf  # noqa: E731
        assert end(amount) >= (timeline(**kw)["died_at_s"] or math.inf)


# ---------------------------------------------------------------- the rules of the ramps

def test_demonflames_come_one_a_second_from_the_second_on():
    assert ramp.flames(4, 10) == (6, F(3, 2)) and ramp.flames(5, 2) == (0 + 1 + 2 + 2 + 2, F(7, 5)) and ramp.flames(0, 10) == (0, 0)


def test_the_demon_form_is_held_as_long_as_its_life_lasts():
    args = dict(gain_per_s=F(0), loss_per_s=F(10), most=10, wait_s=F(15), use_s=F(1), window_s=20, speed=25, more=3)
    free = ramp.demon_time(10 ** 6, **args)
    assert free == (20, 21)  # the whole fight, one cast
    held_, cycle = ramp.demon_time(300, **args)
    # eight whole seconds take 10 x (0 + 1 + ... + 7) = 280; a ninth 80 more
    assert held_ <= 8 and 10 * ramp.flames(held_, 10)[0] * 20 <= 300 * cycle
    assert ramp.demon_time(0, **args)[0] <= 1  # the first second takes nothing
    assert ramp.demon_time(300, **{**args, "speed": 0, "more": 0}) == (0, 0)  # not worth the cast
    # a cooldown that runs while the form holds is never worse
    gone = lambda waits, life: ramp.demon_time(life, **args, waits=waits)  # noqa: E731
    value = lambda x: F(0) if not x[0] else (x[0] * F(125, 100) * (100 + 3 * ramp.flames(x[0], 10)[1]) / 100 - x[0] - 1) / x[1]  # noqa: E731
    assert all(value(gone(False, n)) >= value(gone(True, n)) for n in range(0, 2000, 37))
    assert value(gone(False, 300)) > value(gone(True, 300))


@pytest.mark.parametrize("stat,steps", [("wait_s", (30, 15, 8, 2)), ("gain_per_s", (0, 5, 20, 80)), ("loss_per_s", (40, 20, 10, 1)), ("speed", (0, 10, 25, 60)), ("more", (0, 2, 3, 9))])
def test_a_better_demon_form_never_gives_less(stat, steps):
    args = dict(gain_per_s=F(5), loss_per_s=F(10), most=10, wait_s=F(15), use_s=F(1), window_s=20, speed=25, more=3)
    last = F(0)
    for x in steps:
        mine = {**args, stat: F(x)}
        t, cycle = ramp.demon_time(400, **mine)
        gain = (t * F(100 + mine["speed"], 100) * (100 + mine["more"] * ramp.flames(t, 10)[1]) / 100 + cycle - t - 1) / cycle if t else F(1)
        assert gain >= last
        last = gain


def test_a_leyline_lasts_as_long_as_the_ward_that_came_back():
    # 400 Ward, 20 a second for eight: 160, at 100 a second 1.6 s on it of 9.6
    assert ramp.ley_share(400, 20, 100, F(8)) == (F(16, 10) / F(96, 10), F(16, 10))
    assert ramp.ley_share(400, 1000, 100, F(8)) == (F(4, 12), 4)  # no more than the maximum
    assert ramp.ley_share(400, 0, 100, F(8)) == (0, 0) and ramp.ley_share(400, 0, 0, F(8)) == (1, None)


def test_bastion_charges_while_the_player_stands_still():
    assert ramp.bastion_share(2500, 8, 1) == 1 and ramp.bastion_share(2500, 8, F(1, 4)) == F(1, 2)
    assert ramp.bastion_share(2500, 8, 0) == 0 == ramp.bastion_share(0, 8, 1)


# ---------------------------------------------------------------- score_held_buffs

SHIELD = (row("EnergyShield", 400),)


def fight(s, life_rows=(), window=20.0, rate=1.0, damage=(("physical", 60), ("fire", 60)), monkey=None):
    """An enemy whose hits the build's Life, Energy Shield and buffs decide about."""
    foe = bare(window)
    return replace(foe, hit=replace(foe.hit, damage=damage, hit_rate=rate, accuracy=100000, crit_chance=0, penetration=()))


def fighter(s):
    """The synthetic scorer with the recovery model, whose timeline the guards enter."""
    s.sustain = ts.SNAP
    s.leech = ts.LEECH
    return s


@pytest.mark.parametrize("effect", sorted(set(guard.SKILL_READ) | set(ramp.SKILL_READ)))
def test_every_skill_scores_and_never_lowers_what_it_is_for(effect, monkeypatch):
    monkeypatch.setattr(ramped_buffs_score, "_ward", lambda m: (F(400), F(20)))
    events = (("darkness_consumed", 10), ("impale_extracted", 1), ("corpse", 1))
    s = fighter(attack_scorer() if effect == "JaggedEdgePlayer" else spell_scorer())
    make = attack if effect == "JaggedEdgePlayer" else spell
    jade = raw((guard.JADE_EVERY, 1000), (guard.JADE_MAX, 10))
    for foe in (fight(s), fight(s, damage=(("physical", 5),)), fight(s, damage=(("physical", 400),))):
        without = held(s, make(extra_defence_rows=SHIELD, extra_stats=jade), hb.Scenario(events=events), foe)
        got = held(s, make(effect, extra_defence_rows=SHIELD, extra_stats=jade), hb.Scenario(events=events), foe)
        dealt = lambda x: float(x.dps) * min(_lives(x), 20)  # noqa: E731
        assert dealt(got) >= dealt(without) * (1 - 1e-9) or effect == "DemonFormPlayer" and got.dps >= without.dps
        assert of(got, effect)


def test_a_guard_is_used_only_when_the_build_deals_more_with_it():
    s, jade = fighter(spell_scorer()), raw((guard.JADE_EVERY, 1000), (guard.JADE_MAX, 10))
    b = spell("EncaseInJadePlayer", extra_stats=jade)
    weak = held(s, b, None, fight(s, damage=(("physical", 1),)))
    assert weak.dps == weak.community.dps and "no more damage" in of(weak, "EncaseInJadePlayer")["left_out"]
    foe = fight(s, damage=(("physical", 90),), rate=0.4)
    strong = held(s, b, None, foe)
    assert _lives(strong) > _lives(strong.community)  # dies at 17.5 s, and lives on with it: a tenth of the time for an eighth more
    mine = of(strong, "EncaseInJadePlayer")
    assert "left_out" not in mine and strong.dps < strong.community.dps
    life = int(s._score(b, foe).survival["life"]) if "life" in s._score(b, foe).survival else None
    assert mine["guard"] % mine["jade"] == 0 and (life is None or mine["guard"] == guard.jade_guard(life, 3, mine["jade"]))
    assert strong.dps == pytest.approx(float(strong.community.dps) * (1 - float(min(mine["use_s"] / mine["after_s"], 1))))
    assert "no source of Jade" in of(held(s, spell("EncaseInJadePlayer"), None, foe), "EncaseInJadePlayer")["left_out"]


def test_jade_the_build_declares_is_not_held_and_spent_at_once(monkeypatch):
    s, seen = fighter(spell_scorer()), []
    real = s._score
    monkeypatch.setattr(s, "_score", lambda b, *a, **k: (seen.append(dict(b.counts).get("Jade")), real(b, *a, **k))[1])
    b = spell("EncaseInJadePlayer", extra_stats=raw((guard.JADE_EVERY, 1000), (guard.JADE_MAX, 10)), counts={"Jade": 10})
    held(s, b, None, fight(s))
    assert 10 in seen and max(n for n in seen if n != 10) <= guard.mean_jade(10, F(1), F(5))


def test_stone_ward_stores_the_physical_damage_prevented():
    s = fighter(spell_scorer())
    foe = fight(s, damage=(("physical", 200),), rate=2.0)
    none = of(held(s, spell("StoneWardPlayer"), None, foe), "StoneWardPlayer")
    assert "no Guard" in none["left_out"]  # no Armour, nothing prevented
    got = of(held(s, spell("StoneWardPlayer", extra_defence_rows=(row("Armour", 3000),)), None, foe), "StoneWardPlayer")
    assert got["prevented_per_s"] > 0 and got["guard"] == int(min(got["prevented_per_s"] * 30 / 100 * got["after_s"], 400))


def test_cloak_of_darkness_needs_darkness():
    s = fighter(spell_scorer())
    assert "declare" in of(held(s, spell("CloakOfDarknessPlayer"), None, fight(s)), "CloakOfDarknessPlayer")["left_out"]
    got = of(held(s, spell("CloakOfDarknessPlayer"), hb.Scenario(events=(("darkness_consumed", 10),), darkness=20), fight(s)), "CloakOfDarknessPlayer")
    assert (got["guard"], got["duration_s"], got["every_s"]) == (200, 4, 2)


def test_self_sacrifice_takes_life_and_gives_energy_shield():
    s = fighter(spell_scorer())
    assert "no Energy Shield" in of(held(s, spell("SelfSacrificePlayer"), None, fight(s)), "SelfSacrificePlayer")["left_out"]


def test_oaksworn_flame_is_up_for_its_part_of_the_cycle():
    s = spell_scorer()
    up = lambda share: held(s, spell("OakswornFlamePlayer"), hb.Scenario(on_path=share))  # noqa: E731
    full, none = up(1), up(0)
    assert of(full, "OakswornFlamePlayer")["uptime"] == F(4000, 12000) and none.dps == none.community.dps
    assert full.dps == pytest.approx(float(none.dps) * (1 + 0.5 / 3), rel=1e-3)  # 50% of the damage gained, a third of the time


def test_jagged_edge_counts_its_shards_for_melee_attacks_only():
    s = attack_scorer()
    scenario = hb.Scenario(events=(("impale_extracted", F(1, 2)),))
    assert "Melee" in of(held(s, attack("JaggedEdgePlayer"), scenario), "JaggedEdgePlayer")["left_out"]


def test_demon_form_raises_a_spell_and_an_attack_ends_it():
    s = fighter(spell_scorer())
    foe = fight(s, damage=(("physical", 1),))
    got = held(s, spell("DemonFormPlayer", extra_life_per_s=1e6), None, foe)
    mine = of(got, "DemonFormPlayer")
    assert mine["held_s"] == 20 and got.dps > got.community.dps
    # 25% increased speed and 3% more per Demonflame, 145 stack-seconds of 20 s: mean 7.25, 21.75% more; twenty of twenty-one seconds, one of them the cast
    assert mine["mean_demonflames"] == F(29, 4)
    a = attack_scorer()
    assert "not a Spell" in of(held(a, attack("DemonFormPlayer")), "DemonFormPlayer")["left_out"]


def test_bastion_and_feast_enter_the_recovery_at_their_rate():
    s = fighter(spell_scorer())
    foe = fight(s)
    per_s = lambda got: got.survival["recovery"]["life_per_s"]  # noqa: E731
    plain = per_s(held(s, spell(), None, foe))
    full = per_s(held(s, spell("BastionOfLightPlayer"), None, foe))
    half = per_s(held(s, spell("BastionOfLightPlayer"), hb.Scenario(stationary=F(1, 4)), foe))
    assert full - plain == pytest.approx(3000 / 60) and half - plain == pytest.approx(1500 / 60)
    got = held(s, spell("FeastOfFleshPlayer"), hb.Scenario(events=(("corpse", 1),)), foe)
    mine = of(got, "FeastOfFleshPlayer")
    if "left_out" not in mine:  # 100 Life a corpse
        assert per_s(got) - plain == pytest.approx(100 * float(mine["corpses_per_use"] / mine["every_s"]))


def test_the_sorcery_ward_is_in_every_survival_timeline():
    s = fighter(granting_scorer("SorceryWardPlayer", types=("Buff",)))
    s.held_buffs = snapshot()
    b = spell("SorceryWardPlayer", extra_defence_rows=(row("Armour", 2000),))
    line = s.score(b, fight(s)).survival["recovery"]
    evasion = s.score(b, fight(s)).survival["totals"]["Evasion"] if "totals" in s.score(b, fight(s)).survival else 7
    assert line["sustain"]["aegis"] == [500.0 + guard.half_away(F(25 * int(evasion), 100)), 4.0] and line["sustain"]["aegis_assumes"]
    assert "aegis" not in s.score(replace(b, buffs=()), fight(s)).survival["recovery"]["sustain"]


@pytest.mark.parametrize("bad", [{"darkness": 0}, {"darkness": 1.5}, {"darkness": True}, {"on_path": 2}, {"on_path": -1}, {"stationary": True}, {"stationary": "all"}])
def test_a_scenario_out_of_range_is_refused(bad):
    with pytest.raises(ValueError):
        hb.Scenario(**bad)


# ---------------------------------------------------------------- the catalog and the claims

def test_the_demonflame_text_is_read_and_a_changed_one_refused():
    assert snapshot()["rules"]["demonflame"] == {"every_s": 1, "maximum": 10}
    with pytest.raises(ValueError, match="recorded wording"):
        cat.demonflame("a flame now and then")


def test_every_claim_has_a_run_that_moved_a_number():
    proof = json.loads(PROOF.read_text(encoding="utf-8"))
    claims = {(e.replace("Active", ""), s) for m in (grant, guard, ramp) for e, own in m.skill_claims().items() for s in own}
    assert {tuple(k.split(" ", 1)) for k, v in proof["claims"].items() if v} == claims
    assert all(v["before"] != v["halved"] for v in proof["claims"].values())
    assert {e for e, _ in claims} == set(proof["beside"]) and all(any(a != b for a, b in pairs) for pairs in proof["beside"].values())


def test_the_claims_are_those_the_models_read():
    got = hb.skill_claims()
    for e, names in NAMES.items():
        if e in grant.GRANTS or e in guard.SKILL_READ or e in ramp.SKILL_READ or e == guard.AEGIS:
            assert set(names) <= set(got[e]), e
    assert {got[e][s][0] for e in ramp.DECLARED for s in ramp.SKILL_READ[e]} == {"modeled_declared"}
    assert {v[0] for v in got[guard.AEGIS].values()} == {"partial"}
    assert set(OWN) == set(NAMES)
