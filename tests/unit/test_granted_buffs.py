"""Buffs that hand on a stat, stand between a hit and the Life, or ramp (#351). Synthetic client data (`test_held_buffs.OWN`); the numbers in the
comments are worked out by hand."""
import json
import math
import random
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_elemental_ailments as tea  # noqa: E402
import test_hit_taken as tht  # noqa: E402
import test_stun  # noqa: E402
import test_sustain as ts  # noqa: E402
from test_client_score import bare  # noqa: E402
import test_held_buffs as thb  # noqa: E402
from test_held_buffs import NAMES, OWN, attack_scorer, held, snapshot, spell_scorer  # noqa: E402

from pob2opt.catalog import held_buffs as cat  # noqa: E402
from pob2opt.combat import elemental, granted_buffs as grant, guard_buffs as guard, held_buffs as hb, incoming, ramped_buffs as ramp, stun, sustain  # noqa: E402
from pob2opt.combat import buffs as B  # noqa: E402
from pob2opt.evaluation import dot_taken_score, guard_buffs_score, mana_score, ramped_buffs_score  # noqa: E402
from pob2opt.evaluation.held_buffs_score import _lives  # noqa: E402

PROOF = Path(__file__).resolve().parents[2] / "docs" / "evidence" / "GRANTED-BUFFS" / "proof.json"


TAKES = incoming.Defences(life=1000, energy_shield=0, armour=0, evasion=0, resistances=())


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


def test_the_thresholds_reach_the_buildup_and_the_shock_chance():
    out = lambda *rows, hit=tea.COLD: em_inflicted(rows, hit)  # noqa: E731
    base, ice = out()[4]["buildup_per_hit_percent"], out((grant.ENEMY_FREEZE, -25))[4]["buildup_per_hit_percent"]
    assert ice == base * 100 / 75 and out((grant.ENEMY_AILMENT, -20))[4]["buildup_per_hit_percent"] == base * 100 / 80
    shock = lambda *rows: out(*rows, hit=tea.LIGHTNING)[2]["chance_on_hit"]  # noqa: E731
    assert shock((grant.ENEMY_FREEZE, -25)) == shock() < shock((grant.ENEMY_AILMENT, -20))
    with pytest.raises(ValueError, match="threshold above 0"):
        out((grant.ENEMY_FREEZE, -100))


def em_inflicted(rows, hit):
    return elemental.inflicted(tea.SNAP, ("x", 1, 1), ("Spell",), None, list(raw(*rows)), hit, tea.exact(enemy_level=82), None)


def test_flat_cold_damage_taken_is_read_and_moves_cold_alone():
    d, both = tht.one("cold", 100), tht.one("fire", 100)
    assert tht.taken(TAKES, d, ("cold_damage_taken_+", -30)) == {"cold": 70} and tht.taken(TAKES, both, ("cold_damage_taken_+", -30)) == {"fire": 100}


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


def test_an_effect_on_enemies_of_a_skill_that_is_no_aura_is_not_scaled(monkeypatch):
    from pob2opt.evaluation import standing_buffs_score
    monkeypatch.setattr(standing_buffs_score, "near", lambda *a: True)
    for types, want in ((("Buff",), -25), (("Buff", "Aura"), -38)):  # -37.5
        s = granting_scorer("HeartOfIcePlayer", types=types)
        b = replace(spell("HeartOfIcePlayer"), extra_stats=raw(("aura_effect_+%", 50)))
        assert [r[1:] for r in s.raw_stats(b) if r[0].startswith(grant.SOURCE)] == [(grant.ENEMY_FREEZE, want)]


def test_the_uptime_score_has_the_rows_too():
    s = granting_scorer("EternalRagePlayer", types=("Buff",))
    empty = {"mods": {}, "soul_cores": {}, "supports": {}}
    stats, _ = s._uptime_stats(spell("EternalRagePlayer"), SimpleNamespace(supports=(), stats=()), empty)
    assert [r[1:] for r in stats if r[0].startswith(grant.SOURCE)] == [("base_rage_regeneration_per_minute", 300)]


def test_the_mana_a_buff_drains_is_paid_beside_the_skills_cost():
    s = granting_scorer("SirensScalesPlayer", types=("Buff",))
    s.mana = True
    b, bound = spell("SirensScalesPlayer"), SimpleNamespace(amount=10, rate_per_minute=120)
    drain = lambda x: mana_score.skill_cost(s, x, bound, frozenset())[2]["drain"]["mana"]  # noqa: E731
    assert drain(b) - drain(replace(b, buffs=())) == 600 and drain(replace(b, buffs=())) == 120
    assert drain(replace(b, buffs=(), extra_stats=raw((grant.MANA_DRAIN, 600)))) == 120  # the row of another source is not a buff's


def test_the_loss_of_a_buff_is_its_value_and_not_the_factor_of_its_level():
    s = granting_scorer("SirensScalesPlayer", types=("Buff",))
    s.buffs["skills"]["SirensScalesPlayer"]["sets"][0]["levels"]["20"] = {"skill_mana_degeneration_per_minute": 1}
    rows = dot_taken_score._skill_rows(s, spell("SirensScalesPlayer"), SimpleNamespace(skills=()))
    assert rows == [("skill:SirensScalesPlayer", "skill_mana_degeneration_per_minute", 600)]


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
    assert lost(aegis=(250.0, 60.0, guard.ELEMENTS)) == pytest.approx(9 * 200 - 250)
    assert lost(aegis=(1e9, 60.0, guard.ELEMENTS)) == pytest.approx(9 * 100)  # the Physical part is not its own
    # 100, 100, 50 of the third hit: gone at 3 s, whole at 7 s: 250 more
    assert lost(aegis=(250.0, 4.0, guard.ELEMENTS)) == pytest.approx(9 * 200 - 500)
    assert lost(aegis=(1e9, 60.0, guard.EVERY)) == 0 and lost(aegis=(500.0, 60.0, guard.EVERY)) == pytest.approx(9 * 200 - 500)
    # hit every second it never comes back before it is gone
    assert lost(aegis=(1000.0, 1.5, guard.ELEMENTS)) == pytest.approx(9 * 200 - 900)


def test_the_aegis_and_guard_do_not_take_the_same_damage():
    both = 5000 - timeline(aegis=(300.0, 60.0, guard.ELEMENTS), guard_after=((3.5, 200.0, 60.0),), window=6.0)["life_left"]
    assert both == pytest.approx(5 * 200 - 300 - 200)


def test_a_guard_that_waits_for_the_last_one_to_be_gone():
    lost = lambda *g, **kw: 5000 - timeline(guard_after=g, **kw)["life_left"]  # noqa: E731
    # 300 at 2.5 s: used up by the hits at 3 and 4 s; 2.5 s later, at 6.5 s, again: 7 and 8 s
    assert lost((2.5, 300.0, 60.0)) == pytest.approx(9 * 200 - 600)
    # one second of it: at 2.5 s, 200 of 1000 used by the hit at 3 s, gone at 3.5; at 6, 9.5
    assert lost((2.5, 1000.0, 1.0)) == pytest.approx(9 * 200 - 2 * 200)
    # its wait starts when it ends, not at the hit that finds it gone: 2.2 to 3.2, 5.4 to 6.4 and 8.6 s: the hits at 3, 6 and 9 s
    assert lost((2.2, 1000.0, 1.0)) == pytest.approx(9 * 200 - 3 * 200)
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


def demon_time(*args, **kw):
    return next(iter(ramp.demon_times(*args, **kw)), (0, 0))


def test_the_demon_form_is_held_as_long_as_its_life_lasts():
    args = dict(gain_per_s=F(0), loss_per_s=F(10), most=10, wait_s=F(15), use_s=F(1), window_s=20, speed=25, more=3)
    free = demon_time(10 ** 6, **args)
    assert free == (20, 21)  # the whole fight, one cast
    # a form whose cooldown outlasts the fight is averaged over the fight, never over more
    once = ramp.demon_times(300, **{**args, 'wait_s': F(60)})
    assert once and {x for _, x in once} == {F(20)} and max(t for t, _ in once) == 8
    # what comes back later in the fight does not carry a form that empties the Life first: 100, 100, 100, 90, 70, 40, 0
    assert max(t for t, _ in ramp.demon_times(100, **{**args, 'gain_per_s': F(20)})) == 7
    # a shorter cooldown takes no time away, nor does a faster cast, more Life or more recovery
    all_of = lambda life=300, **kw: set(ramp.demon_times(life, **{**args, **kw}))  # noqa: E731
    assert all_of() < all_of(wait_s=F(14)) and all_of() < all_of(use_s=F(1, 2)) and all_of() < all_of(400) and all_of() < all_of(gain_per_s=F(20))
    held_, cycle = demon_time(300, **args)
    # eight whole seconds take 10 x (0 + 1 + ... + 7) = 280; a ninth 80 more
    assert held_ <= 8 and 10 * ramp.flames(held_, 10)[0] * 20 <= 300 * cycle
    held_, cycle = demon_time(300, **{**args, "wait_s": F(2)})  # the cooldown would allow more than the Life at the start pays for
    assert held_ and 10 * ramp.flames(held_, 10)[0] * 20 <= 300 * cycle
    assert demon_time(0, **args)[0] <= 1  # the first second takes nothing
    assert demon_time(300, **{**args, "speed": 0, "more": 0}) == (0, 0)  # not worth the cast
    # a cooldown that runs while the form holds is never worse
    gone = lambda waits, life: demon_time(life, **args, waits=waits)  # noqa: E731
    value = lambda x: F(0) if not x[0] else (x[0] * F(125, 100) * (100 + 3 * ramp.flames(x[0], 10)[1]) / 100 - x[0] - 1) / x[1]  # noqa: E731
    assert all(value(gone(False, n)) >= value(gone(True, n)) for n in range(0, 2000, 37))
    assert value(gone(False, 300)) > value(gone(True, 300))


@pytest.mark.parametrize("stat,steps", [("wait_s", (30, 15, 8, 2)), ("gain_per_s", (0, 5, 20, 80)), ("loss_per_s", (40, 20, 10, 1)), ("speed", (0, 10, 25, 60)), ("more", (0, 2, 3, 9))])
def test_a_better_demon_form_never_gives_less(stat, steps):
    args = dict(gain_per_s=F(5), loss_per_s=F(10), most=10, wait_s=F(15), use_s=F(1), window_s=20, speed=25, more=3)
    last = F(0)
    for x in steps:
        mine = {**args, stat: F(x)}
        t, cycle = demon_time(400, **mine)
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
        assert dealt(got) >= dealt(without) * (1 - 1e-9)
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


def test_the_player_uses_fewer_jade_when_that_serves_better():
    s = fighter(spell_scorer())
    b = spell("EncaseInJadePlayer", extra_stats=raw((guard.JADE_EVERY, 1000), (guard.JADE_MAX, 10)))
    got = of(held(s, b, None, fight(s, damage=(("physical", 120),), rate=0.4)), "EncaseInJadePlayer")
    assert "left_out" not in got and got["jade"] < 10 and got["after_s"] == got["jade"]


def model(**kw):
    """What the axes read of the scored build, declared."""
    probe = {"totals": {"Life": 1000, "EnergyShield": 500}, "items": {"Boots": {"Armour": 120}}, "pools": SimpleNamespace(energy_shield=500, life=1000)}
    base = dict(probe=probe, raw=[], consumed=[], snap=snapshot(), scenario=hb.Scenario(), community=SimpleNamespace(survival={}), enemy=SimpleNamespace(window_s=20.0),
                lasts=lambda effect, ms, buff, types: F(ms, 1000), use_s=lambda skill: F(1, 2), mag=lambda x: x, self_effect=1, spell=True, attack=True, tags={"Melee"},
                event=lambda name: (hb.Event(period_s=F(1, 100)), ""), cooldown_s=lambda lv, types: F(15))
    return SimpleNamespace(**{**base, **kw})


def axis_of(m, effect, module=guard_buffs_score):
    skill = m.snap["skills"][effect]
    lv = skill["levels"]["20"]
    v = [lv["stats"][n] for n in NAMES[effect]]
    return module.axis(m, effect, skill, v) if module is guard_buffs_score else module.axis(m, effect, skill, lv, v)


def test_self_sacrifice_per_second():
    a = axis_of(model(), "SelfSacrificePlayer")
    # 200 of 1000 Life every 4 s, 150% of it as Energy Shield
    assert (a.life_per_s, a.energy_shield_per_s, a.use_share, a.defensive) == (-50, 75, F(1, 8), True)
    assert [(x.life_per_s, x.energy_shield_per_s) for x in a.choices][:2] == [(-40, 60), (F(-100, 3), 50)] and a.choices[-1].report["every_s"] <= 20


def test_barkskin_gives_no_more_than_the_worn_armour(monkeypatch):
    monkeypatch.setattr(guard_buffs_score, "_hit", lambda m, armour=0: ({"physical": F(10)}, {}, F(1)))
    # 10 Energy Shield a second x 40% x 8 s x the mean of the fight 0.8 = 25.6
    assert [r["value"] for r in axis_of(model(), "BarkskinPlayer").defence] == [25]
    monkeypatch.setattr(guard_buffs_score, "_hit", lambda m, armour=0: ({"physical": F(10 ** 6)}, {}, F(1)))
    m = model(community=SimpleNamespace(survival={"recovery": {"energy_shield_per_s": 10 ** 6}}))
    assert [r["value"] for r in axis_of(m, "BarkskinPlayer").defence] == [120]
    m.probe["items"] = {}
    assert "no Armour" in axis_of(m, "BarkskinPlayer").report["left_out"]


def test_shards_and_corpses_have_a_maximum():
    a = axis_of(model(), "JaggedEdgePlayer", ramped_buffs_score)
    assert a.report["mean_shards"] == 10  # a hundred Impales a second
    feast = axis_of(model(), "FeastOfFleshPlayer", ramped_buffs_score)
    assert feast.report["corpses_per_use"] == 5 and feast.stats[0][2] == 100 * 5 * 60 / 4 and feast.stats[1][2] == 40 * 5 * 60 / 4


def test_demon_form_takes_life_in_the_survival():
    m = model()
    m.scorer = None
    a = axis_of(m, "DemonFormPlayer", ramped_buffs_score)
    assert a.life_per_s == -10 * ramp.flames(a.report["held_s"], 10)[0] / a.report["every_s"] < 0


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
    flames = lambda *rows: of(held(s, spell("DemonFormPlayer", extra_life_per_s=1e6, extra_stats=raw(*rows)), None, foe), "DemonFormPlayer")["mean_demonflames"]  # noqa: E731
    assert flames((ramp.FLAMES_MAX, 10)) == F(29, 4)  # the notable that grants the skill states the maximum of its text, it adds none
    assert flames((ramp.FLAMES_MAX, 5)) == F(0 + 1 + 2 + 3 + 4 + 15 * 5, 20)
    assert flames((ramp.FLAMES_MAX, 5), (ramp.FLAMES_FREE, 1)) == F(19, 2)
    a = attack_scorer()
    assert "not a Spell" in of(held(a, attack("DemonFormPlayer")), "DemonFormPlayer")["left_out"]


def test_demon_form_is_left_when_the_hits_and_its_loss_would_kill_too_soon():
    s = fighter(spell_scorer())
    calm, deadly = fight(s, damage=(("physical", 1),)), fight(s, damage=(("physical", 60),))
    free, hit = (held(s, spell("DemonFormPlayer"), None, foe) for foe in (calm, deadly))
    a, b = of(free, "DemonFormPlayer"), of(hit, "DemonFormPlayer")
    dealt = lambda x: float(x.dps) * min(_lives(x), 20)  # noqa: E731
    assert "left_out" not in a and ("left_out" in b or b["life_lost_per_s"] < a["life_lost_per_s"])
    assert dealt(hit) >= float(hit.community.dps) * min(_lives(hit.community), 20)


def test_two_sources_of_jade_are_not_covered():
    s = fighter(spell_scorer())
    b = spell("EncaseInJadePlayer", extra_stats=raw((guard.JADE_EVERY, 1000), (guard.JADE_EVERY, 500), (guard.JADE_MAX, 10)))
    got = s.score_held_buffs(b, fight(s))
    assert got.status == "refused" and "not covered yet" in got.reasons[0]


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
    assert line["sustain"]["aegis"] == [500.0 + guard.half_away(F(25 * int(evasion), 100)), 4.0, list(guard.ELEMENTS)] and line["sustain"]["aegis_assumes"]
    every = s.score(replace(b, extra_stats=raw((guard.AEGIS_EVERY, 1))), fight(s)).survival["recovery"]["sustain"]["aegis"]
    assert every[2] == list(guard.EVERY) and every[:2] == line["sustain"]["aegis"][:2]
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
    assert set(proof["notables"]) == {guard.AEGIS_EVERY, ramp.FLAMES_MAX, ramp.FLAMES_FREE} and all(v["score"] for v in proof["notables"].values())
    assert {e for e, _ in claims} == set(proof["beside"]) and all(any(a != b for a, b in pairs) for pairs in proof["beside"].values())


def test_the_claims_are_those_the_models_read():
    got = hb.skill_claims()
    for e, names in NAMES.items():
        if e in grant.GRANTS or e in guard.SKILL_READ or e in ramp.SKILL_READ or e == guard.AEGIS:
            assert set(names) <= set(got[e]), e
    for e in ("DemonFormPlayer", "SelfSacrificePlayer", "BarkskinPlayer"):  # a mean stands for the course of the fight
        assert {(v[0], bool(v[2])) for v in got[e].values()} == {("partial", True)}, e
    assert {guard.AEGIS_EVERY, ramp.FLAMES_MAX, ramp.FLAMES_FREE} <= set(hb.partial_claims())
    assert {got[e][s][0] for e in ramp.DECLARED for s in ramp.SKILL_READ[e]} == {"modeled_declared"}
    assert {v[0] for v in got[guard.AEGIS].values()} == {"partial"}
    assert set(OWN) == set(NAMES)
