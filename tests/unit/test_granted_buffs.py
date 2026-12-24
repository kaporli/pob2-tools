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
from pob2opt.combat.player_line import Stacks, Use, alone, ready_at  # noqa: E402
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

def test_the_client_floors_what_overwhelming_presence_takes():
    got = {st: v for _, st, v in grant.grants(snapshot(), "OverwhelmingPresencePlayer", 20, magnitude=F(8))}
    assert got == {grant.ENEMY_STUN: -90, grant.ENEMY_AILMENT: -80}  # -160 and -80
    assert grant.grants(snapshot(), "HeartOfIcePlayer", 20, magnitude=F(4))[0][2] == -100  # no reader of its stat is known, so no floor


def test_gem_quality_adds_whole_numbers_to_the_skills_own_stat():
    of_ = lambda q: grant.grants(snapshot(), "WarmthPlayer", 20, quality=q)[0][2]  # noqa: E731
    assert [of_(q) for q in (0, 1, 2, 19, 20)] == [10, 10, 11, 19, 20]
    s = granting_scorer("WarmthPlayer")
    assert [r[2] for r in s.raw_stats(spell(buffs=(B.BuffSkill("WarmthPlayer", 20, quality=20),))) if r[0].startswith(grant.SOURCE)][0] == 20
    s = fighter(spell_scorer())
    got = s.score(spell(buffs=(B.BuffSkill("TrinityPlayer", 20, quality=20),)), bare())
    assert got.status == "refused" and "not covered yet" in got.reasons[0]
    with pytest.raises(ValueError, match="quality"):
        B.BuffSkill("WarmthPlayer", 20, quality=-1)


def test_quality_that_raises_an_auras_magnitude_reaches_what_it_grants():
    s = granting_scorer("OverwhelmingPresencePlayer")
    s.held_buffs = json.loads(json.dumps(s.held_buffs))
    s.held_buffs["skills"]["OverwhelmingPresencePlayer"]["quality"] = [["aura_effect_+%", 1000]]
    of_ = lambda q: {r[1]: r[2] for r in s.raw_stats(spell(buffs=(B.BuffSkill("OverwhelmingPresencePlayer", 20, quality=q),))) if r[0].startswith(grant.SOURCE)}  # noqa: E731
    assert of_(0) == {grant.ENEMY_STUN: -20, grant.ENEMY_AILMENT: -10} and of_(20) == {grant.ENEMY_STUN: -24, grant.ENEMY_AILMENT: -12}


def test_no_granted_stat_is_one_the_minion_score_reads_for_minions():
    """The minions' own model passes on the stats it reads; a granted one among them would reach a minion beside the player."""
    from pob2opt.combat import minion_mods
    assert not {granted for own in grant.GRANTS.values() for _, granted, _ in own} & {*minion_mods.READS, *minion_mods.PASSED}
    rows = granting_scorer("TransiencePlayer").raw_stats(spell("TransiencePlayer"))
    assert [r[2] for r in rows if r[1] == "base_cooldown_speed_+%"] == [OWN["TransiencePlayer"][0]]  # once, for the interval of Beetle Swarm


def test_the_drain_that_empties_the_mana_is_named():
    assert grant.assumed(spell("SirensScalesPlayer")) == (grant.EMPTY_POOL,) and grant.assumed(spell("WarmthPlayer")) == ()
    s = granting_scorer("SirensScalesPlayer", types=("Buff",))
    named = lambda *e: grant.EMPTY_POOL in held(s, spell(*e)).not_modelled  # noqa: E731
    assert named("SirensScalesPlayer") and not named()


def test_heart_of_ice_leaves_electrocute_alone():
    one = elemental.Scenario(enemy_level=82, rarity="rare")
    ice = grant.on_thresholds([("b", grant.ENEMY_FREEZE, -25)], one)
    assert (ice.poise_more, ice.threshold_more) == (one.poise_more, one.threshold_more) and ice.freeze_more == F(100 + one.freeze_more) * F(3, 4) - 100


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


def test_the_freeze_factor_does_not_reach_the_electrocute_buildup():
    can = ("base_lightning_damage_can_electrocute", 1)
    buildup = lambda *rows: em_inflicted((can, *rows), tea.LIGHTNING)[5]["buildup_per_hit_percent"]  # noqa: E731
    assert buildup((grant.ENEMY_FREEZE, -25)) == buildup() != buildup((grant.ENEMY_AILMENT, -25))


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


# ---------------------------------------------------------------- the survival timeline

HIT = incoming.Hit(accuracy=100, damage=(("physical", 100), ("fire", 100)), hit_rate=1.0)


def timeline(window=10.0, hit=HIT, life=5000, **plan):
    d = ts.pools(life=life, energy_shield=0, armour=0, resistances=())
    return sustain.survives(d, hit, ts.CONSTANTS, window, sustain.Plan(guard_max=2.0 * life, **plan))


def waits(after, amount, lasts, cast=0.0, **kw):
    """A Guard the player gives itself `after` seconds after the last one is gone."""
    return Use("guard", cast, hold_s=lasts, gathers_s=after, guard=(amount, lasts), **kw)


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
    both = 5000 - timeline(aegis=(300.0, 60.0, guard.ELEMENTS), uses=(waits(3.5, 200.0, 60.0),), window=6.0)["life_left"]
    assert both == pytest.approx(5 * 200 - 300 - 200)


def test_a_guard_that_waits_for_the_last_one_to_be_gone():
    lost = lambda *g, **kw: 5000 - timeline(uses=tuple(waits(*x) for x in g), **kw)["life_left"]  # noqa: E731
    # 300 at 2.5 s: used up by the hits at 3 and 4 s; 2.5 s later, at 6.5 s, again: 7 and 8 s
    assert lost((2.5, 300.0, 60.0)) == pytest.approx(9 * 200 - 600)
    # one second of it: at 2.5 s, 200 of 1000 used by the hit at 3 s, gone at 3.5; at 6, 9.5
    assert lost((2.5, 1000.0, 1.0)) == pytest.approx(9 * 200 - 2 * 200)
    # its wait starts when it ends, not at the hit that finds it gone: 2.2 to 3.2, 5.4 to 6.4 and 8.6 s: the hits at 3, 6 and 9 s
    assert lost((2.2, 1000.0, 1.0)) == pytest.approx(9 * 200 - 3 * 200)
    # with a cast of half a second it is ready at the same time, and one cast at a time puts the other off: ready at 2.5, 3.0 and so on
    assert lost((2.5, 300.0, 60.0, 0.5)) == lost((2.5, 300.0, 60.0))
    # the larger one stays, and nobody has both: 200 of Guard beside 1000 for the whole fight
    assert lost((0.5, 5000.0, 60.0), (0.7, 200.0, 60.0)) == pytest.approx(0)
    # no Guard is larger than 200 percent of maximum Life, one the player waited for included: 300 of 9 x 200
    small = sustain.survives(ts.pools(life=5000, energy_shield=0, armour=0, resistances=()), HIT, ts.CONSTANTS, 10.0, sustain.Plan(guard_max=300.0, uses=(waits(0.5, 1e9, 60.0, times=1),)))
    assert 5000 - small["life_left"] == pytest.approx(9 * 200 - 300)


def test_a_guard_that_is_ready_as_the_hit_lands_stands_before_it():
    for cast in (0.3, 0.285715, 0.272728, 0.214286, 0.1):  # their sums miss the whole second by a rounding error, on either side
        got = timeline(uses=(waits(1.0, 200.0, 60.0, cast),))
        assert got["life_left"] == 5000, cast


def test_the_player_can_stop_using_a_buff():
    a = axis_of(model(), "SelfSacrificePlayer")
    assert {x.uses[0].times for x in (a, *a.choices) if x.report["every_s"] == 5} == {1, 2, 3, 4}


def test_a_use_gives_only_for_the_life_it_could_take():
    # 400 of 401 Life can be spared when the cast starts; 200 go on something else during it, so half of it is there at its end
    use = Use("u", 1.5, every_s=60.0, hold_s=4.0, takes=(("life", 400.0),), flows=(("energy_shield", 100.0, 0.0, 4.0),))
    other = Use("v", first_s=0.5, every_s=60.0, pays=(("life", 200.0),))
    d = ts.pools(life=401, energy_shield=5000, armour=0, resistances=())
    left = lambda *uses: sustain.survives(d, HIT, ts.CONSTANTS, 9.5, sustain.Plan(uses=uses))  # noqa: E731
    assert (left(use)["life_left"], left(use, other)["life_left"]) == (1, 1)
    assert left(use)["energy_shield_left"] == pytest.approx(5000 - 9 * 200 + 400) and left(use, other)["energy_shield_left"] == pytest.approx(5000 - 9 * 200 + 200)


def test_a_guard_never_kills_sooner_than_none():
    """A larger one can, against a smaller: it holds with a rest, and nothing is gathered for the next while it does."""
    rng = random.Random(5)
    for _ in range(200):
        wait, amount, lasts = rng.uniform(0.5, 6), rng.uniform(50, 900), rng.uniform(0.5, 8)
        kw = dict(life=rng.choice((600, 900, 1500)), window=20.0)
        end = lambda x: timeline(uses=(waits(wait, x, lasts),), **kw)["died_at_s"] or math.inf  # noqa: E731
        assert end(amount) >= (timeline(**kw)["died_at_s"] or math.inf)


def test_a_use_is_paid_when_it_starts_and_gives_nothing_before_its_cast_ends():
    pay = lambda at, **kw: timeline(window=at, hit=replace(HIT, hit_rate=0.01), life=1000, uses=(Use("u", 2.0, every_s=50.0, **kw),))["life_left"]  # noqa: E731
    assert pay(0.5, pays=(("life", 300.0),)) == 700 and pay(1.9, takes=(("life", 300.0),)) == 1000 and pay(2.1, takes=(("life", 300.0),)) == 700
    flow = (("life", -100.0, 0.0, 3.0),)
    assert pay(1.9, hold_s=3.0, flows=flow) == 1000 and pay(3.0, hold_s=3.0, flows=flow) == pytest.approx(900) and pay(9.0, hold_s=3.0, flows=flow) == pytest.approx(700)
    assert pay(9.0, pays=(("life", 1000.0),)) == 1000  # it cannot spare that, so there is no use
    assert timeline(uses=(Use("u", 2.0, every_s=4.0, times=2),))["done"] == [[0, 0.0, 2.0, 2.0], [0, 4.0, 6.0, 6.0]]


def test_one_cast_at_a_time_and_a_form_ends_at_one_life():
    two = timeline(uses=(Use("a", 2.0, every_s=50.0), Use("b", 1.0, every_s=50.0), Use("c", 0.0, every_s=50.0)))["done"]
    assert sorted(two) == [[0, 0.0, 2.0, 2.0], [1, 2.0, 3.0, 3.0], [2, 0.0, 0.0, 0.0]]
    # 100 a second from the first second on: 399 after 4.99 s, and it is back after its rest of three seconds
    form = Use("f", 1.0, every_s=2.0, hold_s=60.0, rest_s=3.0, ends_at_one=True, flows=(("life", -100.0, 0.0, 60.0),))
    got = timeline(window=9.5, hit=replace(HIT, damage=(("physical", 1e-6),)), life=400, uses=(form,))
    assert got["survives"] and got["life_left"] == pytest.approx(1, abs=1e-4)
    assert got["done"][0] == [0, 0.0, 1.0, pytest.approx(4.99)] and got["done"][1][1] == pytest.approx(7.99)


def test_a_use_that_is_no_spell_ends_the_form():
    form = Use("f", 1.0, every_s=60.0, hold_s=60.0, ends_at_one=True)
    ends = lambda **kw: timeline(window=9.5, hit=replace(HIT, damage=(("physical", 1e-6),)), uses=(form, Use("u", 1.0, first_s=5.0, every_s=60.0, **kw)))["done"][0][3]  # noqa: E731
    assert ends(ends_form=True) == 5.0 and ends() == 61.0


def test_which_uses_end_the_form():
    snap = snapshot()
    for effect in ("SelfSacrificePlayer", "EncaseInJadePlayer"):
        for types, ended in ((["Buff", "Duration"], True), (["Buff", "Duration", "Spell"], False)):
            snap["skills"][effect]["types"] = types
            a = axis_of(model(snap=snap, raw=raw((guard.JADE_EVERY, 1000), (guard.JADE_MAX, 10))), effect)
            assert {u.ends_form for x in (a, *a.choices) for u in x.uses} == {ended}
    s = fighter(spell_scorer())
    foe = fight(s, damage=(("physical", 1),))
    both = held(s, spell("DemonFormPlayer", "BlessingOfLunarisPlayer", **ALONE), None, foe)
    assert "ends the form" in of(both, "DemonFormPlayer")["left_out"] and both.dps == held(s, spell("BlessingOfLunarisPlayer", **ALONE), None, foe).dps


def test_a_death_at_the_last_moment_is_a_death():
    # hits of 200 at 1, 2, ... s and a form that takes 100 a second: 1000 Life is gone with the hit at 4 s, without the form at 5 s
    form = Use("f", 0.0, every_s=60.0, hold_s=60.0, flows=(("life", -100.0, 0.0, 60.0),), ends_at_one=True)
    with_, without = timeline(life=1000, uses=(form,)), timeline(life=1000)
    assert (with_["survives"], with_["died_at_s"]) == (False, 4.0) and (without["survives"], without["died_at_s"]) == (False, 5.0)
    assert timeline(life=1000, window=4.5)["survives"] and not timeline(life=1000, window=4.5, uses=(form,))["survives"]


def test_barkskin_stacks_grow_with_the_energy_shield_a_hit_removes():
    def left(damage, **kw):
        d = ts.pools(life=5000, energy_shield=3000, armour=0, resistances=())
        got = sustain.survives(d, incoming.Hit(accuracy=100, damage=damage, hit_rate=1.0), ts.CONSTANTS, 3.5, sustain.Plan(stacks=Stacks(**{**dict(percent=50.0, seconds=8.0, most=1e6), **kw})))
        return 3000 - got["energy_shield_left"]
    armour = lambda value, damage: sum(incoming.taken_per_hit(ts.pools(life=5000, armour=value, resistances=()), incoming.Hit(accuracy=100, damage=damage, hit_rate=1.0), rules=ts.CONSTANTS).taken.values())  # noqa: E731
    phys = (("physical", 400),)
    first = armour(0, phys)
    second = armour(int(first * 0.5), phys)
    assert left(phys) == pytest.approx(first + second + armour(int((first + second) * 0.5), phys))
    assert left(phys, seconds=0.5) == pytest.approx(3 * first) and left(phys, most=0.0) == pytest.approx(3 * first)
    assert left(phys, scale=2.0) == pytest.approx(first + armour(int(first * 0.5 * 2), phys) + armour(int((first + armour(int(first), phys)) * 0.5 * 2), phys))
    # Chaos damage removes twice as much Energy Shield, and that is what the stacks count: 100 + 2 x 200
    both = (("physical", 100), ("chaos", 200))
    one = armour(0, both[:1]) + 400
    two = armour(int(one * 0.5), both[:1]) + 400
    assert left(both) == pytest.approx(one + two + armour(int((one + two) * 0.5), both[:1]) + 400)


def test_a_use_does_not_wait_for_the_end_of_what_the_last_one_gives():
    flow = (("life", 10.0, 0.0, 4.0),)
    got = timeline(life=5000, uses=(Use("u", 0.0, first_s=2.0, every_s=2.0, hold_s=4.0, flows=flow),))
    assert [x[1] for x in got["done"]] == [2.0, 4.0, 6.0, 8.0, 10.0]
    assert 5000 - got["life_left"] == pytest.approx(9 * 200 - 10 * (4 + 4 + 4 + 2))  # the rest of the last recovery runs on beside the next


# ---------------------------------------------------------------- the rules of the ramps

def test_demonflames_come_one_a_second_from_the_second_on():
    assert [ramp.flames(s, 3) for s in range(6)] == [0, 1, 2, 3, 3, 3]


def test_the_player_can_cast_the_form_when_its_cooldown_allows():
    plans = lambda wait=F(15), cast=F(1), window=20, **kw: set(ramp.demon_plans(wait, cast, window, **kw))  # noqa: E731
    assert {t for t, *_ in plans()} == set(range(1, 21)) and {n for *_, n in plans()} == {1, 2}
    assert min(every for t, every, n in plans() if n == 2 and t == 3) == 19  # one second of cast, three of the form, fifteen of cooldown
    assert min(every for t, every, n in plans(waits=False) if n == 2 and t == 3) == 15
    # a shorter cooldown or a faster cast takes no time away
    assert plans() < plans(F(14)) < plans(F(2)) and plans() < plans(cast=F(1, 2))
    assert ready_at(F(3, 10), F(1)) == [0, F(1, 5), F(7, 10)] and ready_at(F(1), F(1)) == [0]


def test_a_leyline_takes_the_ward_of_the_start_and_then_what_came_back():
    # 400 Ward at 100 a second: 4 s; then 20 a second for eight: 160, 1.6 s
    assert ramp.ley_spans(400, 20, 100, F(8), 20) == [(0, 4), (12, F(136, 10))]
    assert ramp.ley_spans(400, 1000, 100, F(8), 20) == [(0, 4), (12, 16)]  # no more than the maximum
    assert ramp.ley_spans(400, 0, 100, F(8), 20) == [(0, 4)] and ramp.ley_spans(400, 0, 0, F(8), 20) == [(0, 20)] and ramp.ley_spans(0, 5, 100, F(8), 20) == []


def test_a_path_is_there_for_its_part_of_the_cycle():
    assert [ramp.path_share(*x) for x in ((4, 8), (4, 0), (0, 8))] == [F(1, 3), 1, 0]


@pytest.mark.parametrize("per_s,lasts,most", [(F(1), F(8), 10), (F(1), F(8), 5), (F(1, 3), F(2), 10), (F(5, 2), F(3), 6), (F(1, 2), F(5), 10)])
def test_shards_match_a_simulation(per_s, lasts, most):
    spans = ramp.shard_spans(per_s, lasts, most, 20)
    for n in range(400):
        now = F(n, 20) + F(1, 40)
        came = [k / per_s for k in range(1, 200) if k / per_s <= now]
        assert sum(x for a, b, x in spans if a <= now < b) == min(sum(1 for x in came if now < x + lasts), most), now


def test_bastion_charges_while_the_player_stands_still():
    assert ramp.bastion_every(2500, 1) == 4 and ramp.bastion_every(2500, F(1, 4)) == 16 and ramp.bastion_every(2500, 0) is None is ramp.bastion_every(0, 1)


def test_the_times_between_two_uses_reach_the_end_of_the_fight():
    short, long = guard_buffs_score.seconds_from(F(3, 2), 20), guard_buffs_score.seconds_from(F(3), 300)
    assert short == [F(3, 2), F(8, 5), F(17, 10), F(9, 5), F(19, 10), *(F(n, 2) for n in range(4, 10)), *range(5, 21)] and max(b - a for a, b in zip(long, long[1:])) <= 30 and long[-1] > 270
    assert set(guard_buffs_score.seconds_from(F(3, 2), 60)) < set(guard_buffs_score.seconds_from(F(129, 100), 60))  # a faster cast keeps every choice
    assert ramp.steps(1, 20, 1, 10) == list(range(1, 21)) and ramp.steps(F(1, 2), 20, F(1, 2), 20)[-1] == 20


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
    cast, until = float(mine["use_s"]), min(_lives(strong), 20)
    assert strong.dps == pytest.approx(float(strong.community.dps) * (1 - sum(min(cast, until - float(x)) for x in mine["used_at_s"]) / until))
    assert "no source of Jade" in of(held(s, spell("EncaseInJadePlayer"), None, foe), "EncaseInJadePlayer")["left_out"]


def test_the_player_uses_fewer_jade_when_that_serves_better():
    s = fighter(spell_scorer())
    b = spell("EncaseInJadePlayer", extra_stats=raw((guard.JADE_EVERY, 1000), (guard.JADE_MAX, 10)))
    whole = held(s, b, None, fight(s, damage=(("physical", 120),), rate=0.4))
    got = of(whole, "EncaseInJadePlayer")
    assert "left_out" not in got and got["jade"] < 10 and got["after_s"] == got["jade"]
    uses = len(got["used_at_s"])
    assert uses > 1 and whole.mana["uses"]["mana_per_s"] == pytest.approx(15 * uses / min(_lives(whole), 20))
    assert _lives(whole) > _lives(whole.community) and whole.mana["uses"]["rate_ratio"] == whole.mana["uses"]["dps_ratio"] < 1  # it costs time and nothing else, per second lived


def test_two_buffs_are_chosen_together():
    """Neither pays alone: six seconds of the form need the Guard to live through, and the Guard alone only costs its cast."""
    s = fighter(spell_scorer())
    s.held_buffs = json.loads(json.dumps(s.held_buffs))
    s.held_buffs["skills"]["EncaseInJadePlayer"]["types"].append("Spell")
    b = spell("DemonFormPlayer", "EncaseInJadePlayer", extra_stats=raw((guard.JADE_EVERY, 1000), (guard.JADE_MAX, 10)))
    foe = fight(s, damage=(("physical", 30),))
    for one in b.buffs:
        alone_ = held(s, replace(b, buffs=(one,)), None, foe)
        assert alone_.dps == alone_.community.dps and "left_out" in alone_.buffs[0]
    got = held(s, b, None, foe)
    assert _lives(got) == math.inf == _lives(got.community) and got.dps > got.community.dps  # never at the price of its life
    assert (of(got, "DemonFormPlayer")["held_s"], of(got, "EncaseInJadePlayer")["used_at_s"]) == (6, [9])
    # without the Guard this form would deal more and die at the last moment
    other = held(s, replace(b, extra_defence_rows=(row("Life", 500),)), None, fight(s, damage=(("physical", 70),), rate=0.5))
    assert _lives(other) == math.inf == _lives(other.community) and all("left_out" not in x for x in other.buffs)


def model(**kw):
    """What the axes read of the scored build, declared."""
    probe = {"totals": {"Life": 1000, "EnergyShield": 500}, "items": {"Boots": {"Armour": 120}}, "pools": SimpleNamespace(energy_shield=500, life=1000)}
    base = dict(probe=probe, raw=[], consumed=[], snap=snapshot(), scenario=hb.Scenario(), community=SimpleNamespace(survival={}), enemy=SimpleNamespace(window_s=20.0),
                holds_s=lambda effect, ms, buff, types: F(ms, 1000), use_s=lambda skill: F(1, 2), mag=lambda x: x, self_effect=1, spell=True, attack=True, tags={"Melee"},
                event=lambda name: (hb.Event(period_s=F(1, 100)), ""), cooldown_s=lambda lv, types: F(15), pays=(), armour_per_base=lambda base: 1.5,
                regained=lambda life=0, mana=0: tuple((r, float(v) / 60) for r, v in (("life", life), ("mana", mana)) if v))
    return SimpleNamespace(**{**base, **kw})


def axis_of(m, effect, module=guard_buffs_score):
    skill = m.snap["skills"][effect]
    lv = skill["levels"]["20"]
    v = [lv["stats"][n] for n in NAMES[effect]]
    return module.axis(m, effect, skill, v) if module is guard_buffs_score else module.axis(m, effect, skill, lv, v)


def test_self_sacrifice_takes_life_at_the_cast_and_gives_energy_shield_over_its_time():
    a = axis_of(model(), "SelfSacrificePlayer")
    use = a.uses[0]
    assert a.defensive and use.takes == (("life", 200.0),) and use.flows == (("energy_shield", 75.0, 0.0, 4.0),) and use.every_s == 4
    every = [x.uses[0].every_s for x in (a, *a.choices)]
    assert min(every) == 4 and max(every) == 20  # not again while the last one recovers


def test_barkskin_gives_no_more_than_the_worn_armour():
    m = model()
    assert axis_of(m, "BarkskinPlayer").uses == (Stacks(40.0, 8.0, 120.0, 1.5),)
    m.probe["items"] = {}
    assert "no Armour" in axis_of(m, "BarkskinPlayer").report["left_out"]


def test_nobody_holds_more_than_ten_jade():
    m = model(raw=list(raw((guard.JADE_EVERY, 1000), (guard.JADE_MAX, 15))))
    a = axis_of(m, "EncaseInJadePlayer")
    assert a.report["jade"] == 10 and list(dict.fromkeys(x.report["jade"] for x in a.choices)) == list(range(10, 0, -1))
    m.raw = list(raw((guard.JADE_EVERY, 1000), (guard.JADE_MAX, 4)))
    assert axis_of(m, "EncaseInJadePlayer").report["jade"] == 4


def test_shards_and_corpses_have_a_maximum():
    a = axis_of(model(), "JaggedEdgePlayer", ramped_buffs_score)
    assert a.report["most_shards"] == 10 and a.cycle[-1][2][0]["value"] == 2 * 10  # a hundred Impales a second
    feast = axis_of(model(), "FeastOfFleshPlayer", ramped_buffs_score)
    assert feast.report["corpses_per_use"] == 5 and feast.uses[0].flows == (("life", 125.0, 0.0, 4.0), ("mana", 50.0, 0.0, 4.0))
    # one corpse a second: used every two seconds it eats two, and the recovery of four seconds runs beside the next
    slow = axis_of(model(event=lambda name: (hb.Event(F(1), F(1)), "")), "FeastOfFleshPlayer", ramped_buffs_score)
    every = {x.report["every_s"]: x for x in (slow, *slow.choices)}
    assert every[2].report["corpses_per_use"] == 2 and every[2].uses[0].flows[0] == ("life", 50.0, 0.0, 4.0) and every[2].uses[0].first_s == 1.5
    assert every[12].report["corpses_per_use"] == 5


def test_demon_form_takes_life_every_second_by_its_demonflames():
    a = axis_of(model(), "DemonFormPlayer", ramped_buffs_score)
    longest = next(x for x in (a, *a.choices) if x.report["held_s"] == 20)
    flows = longest.uses[0].flows  # 10 a second per Demonflame
    assert sum(-per_s * (b - x) for _, per_s, x, b in flows) == 10 * (sum(range(11)) + 9 * 10)
    assert flows[0] == ("life", -10.0, 1.0, 2.0) and longest.uses[0].ends_at_one and longest.uses[0].rest_s == 15
    assert [p[2][-1]["value"] for p in longest.phases] == [25, *(3 * n for n in range(1, 11))]
    assert a.defensive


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
    up = lambda share: held(s, spell("OakswornFlamePlayer"), hb.Scenario(on_path=share), bare(12.0))  # noqa: E731
    full, none, half = up(1), up(0), up(F(1, 2))
    # there 4 s of every 12, and the fight begins at any moment of that cycle: 50% of the damage gained, a third of the time, however soon the death
    assert of(full, "OakswornFlamePlayer")["uptime"] == F(1, 3) and none.dps == none.community.dps
    assert full.dps == pytest.approx(float(none.dps) * (1 + 0.5 / 3), rel=1e-3) and half.dps - none.dps == pytest.approx(float(full.dps - none.dps) / 2)


def test_leylines_count_the_declared_share_of_time_on_them(monkeypatch):
    monkeypatch.setattr(ramped_buffs_score, "_ward", lambda m: (F(400), F(20)))
    s = spell_scorer()
    foe = replace(bare(20.0), hit=replace(bare().hit, damage=(("physical", 0.001),)))
    on = lambda share: held(s, spell("LeylinesPlayer"), hb.Scenario(on_path=share), foe)  # noqa: E731
    # 30% more for the 4 s of the Ward at the start and the 1.6 s of what came back
    assert of(on(1), "LeylinesPlayer")["uptime"] == F(56, 200) and on(1).dps == pytest.approx(float(on(1).community.dps) * (1 + 0.3 * 0.28), rel=1e-3)
    assert of(on(F(1, 2)), "LeylinesPlayer")["uptime"] == F(28, 200) and on(F(1, 2)).dps == pytest.approx(float(on(1).community.dps) * (1 + 0.3 * 0.14), rel=1e-3)


def test_jagged_edge_counts_its_shards_for_melee_attacks_only():
    s = attack_scorer()
    scenario = hb.Scenario(events=(("impale_extracted", F(1, 2)),))
    assert "Melee" in of(held(s, attack("JaggedEdgePlayer"), scenario), "JaggedEdgePlayer")["left_out"]


ALONE = {"extra_life_per_s": 1e6}


def test_demon_form_raises_a_spell_and_an_attack_ends_it():
    s = fighter(spell_scorer())
    foe = fight(s, damage=(("physical", 1),))
    dps = lambda *rows, **kw: held(s, spell("DemonFormPlayer", extra_stats=raw(*rows), **{**ALONE, **kw}), None, foe)  # noqa: E731
    got = dps()
    mine = of(got, "DemonFormPlayer")
    assert mine["held_s"] == 19 and mine["used_at_s"] == [0] and mine["uptime"] == F(19, 20)
    # one second of cast, then 25% increased speed and 3% more per Demonflame: 0 to 9 in ten seconds, ten in the other nine
    by_hand = lambda flames: 1.25 * sum(1 + 0.03 * n for n in flames) / 20  # noqa: E731
    base = float(got.community.dps)
    assert float(got.dps) == pytest.approx(base * by_hand([*range(10), *[10] * 9]), rel=1e-6)
    assert dps((ramp.FLAMES_MAX, 10)).dps == got.dps  # the notable that grants the skill states the maximum of its text, it adds none
    assert float(dps((ramp.FLAMES_MAX, 5)).dps) == pytest.approx(base * by_hand([*range(5), *[5] * 14]), rel=1e-6)
    assert float(dps((ramp.FLAMES_MAX, 5), (ramp.FLAMES_FREE, 1)).dps) == pytest.approx(base * by_hand(range(19)), rel=1e-6)
    a = attack_scorer()
    assert "not a Spell" in of(held(a, attack("DemonFormPlayer")), "DemonFormPlayer")["left_out"]


def test_a_form_that_is_not_ready_before_the_death_gives_nothing():
    s = fighter(spell_scorer())
    for rate, size in ((2.0, 1e6), (1 / 0.9, 1e6), (0.5, 1e6)):  # dead after half a second, 0.9 and 2 s; the cast takes one
        foe = fight(s, damage=(("physical", size),), rate=rate)
        got = held(s, spell("DemonFormPlayer"), None, foe)
        assert got.dps == got.community.dps and "left_out" in of(got, "DemonFormPlayer")  # one second of it is worth less than its cast


def test_the_ramp_counts_up_to_the_death():
    s = fighter(spell_scorer())
    foe = fight(s, damage=(("physical", 1e6),), rate=1 / 8)  # dead at 8 s
    got = held(s, spell("DemonFormPlayer"), None, foe)
    until = _lives(got)
    seconds = [max(min(until - 1 - n, 1.0), 0.0) for n in range(10)]
    assert until == pytest.approx(_lives(got.community))
    assert float(got.dps) == pytest.approx(float(got.community.dps) * 1.25 * sum(x * (1 + 0.03 * n) for n, x in enumerate(seconds)) / until, rel=1e-6)


def test_the_form_never_kills_a_build_that_lives_without_it():
    s = fighter(spell_scorer())
    lived = died = 0
    for size in (1, 2, 4, 6, 8, 10, 12, 15, 20, 30, 60, 120):
        got = held(s, spell("DemonFormPlayer"), None, fight(s, damage=(("physical", size),)))
        mine, without, with_ = of(got, "DemonFormPlayer"), _lives(got.community), _lives(got)
        if without == math.inf:
            assert with_ == math.inf and got.survival["survives"]
            lived += "left_out" not in mine
            if "left_out" in mine and "kills it" in mine["left_out"]:
                died += 1
        elif with_ < without:
            told = mine["dies_sooner"]
            assert told["died_at_s"] == pytest.approx(with_) and told["without_it"] == pytest.approx(without)
        assert float(got.dps) * min(with_, 20) >= float(got.community.dps) * min(without, 20) * (1 - 1e-9)
    assert lived


def test_a_use_that_kills_at_the_end_is_told_and_not_made():
    s = fighter(spell_scorer())
    b = spell("DemonFormPlayer", extra_defence_rows=(row("Life", 200),))
    got = held(s, b, None, fight(s, damage=(("physical", 40),)))  # the form would take the last Life at 20 s, the end of the fight
    assert got.survival["survives"] and got.dps == got.community.dps
    assert of(got, "DemonFormPlayer")["left_out"] == "the build lives without it, and the use that deals the most damage kills it after 20 s"


def test_a_build_that_dies_anyway_may_die_sooner_for_more_damage():
    s = fighter(spell_scorer())
    got = held(s, spell("DemonFormPlayer", extra_defence_rows=(row("Life", 600),)), None, fight(s, damage=(("physical", 70),), rate=2.0))
    assert of(got, "DemonFormPlayer")["dies_sooner"] == {"died_at_s": F(17, 2), "without_it": 9} and not got.survival["survives"]
    assert float(got.dps) * 8.5 > float(got.community.dps) * 9


def test_the_time_of_death_counts_also_where_the_survival_says_it_lives():
    score = lambda **kw: SimpleNamespace(survival={"time_to_death": 9.0, **kw})  # noqa: E731
    assert _lives(score(survives=True, recovery={"timeline": {"died_at_s": 7.0}})) == 7.0
    assert _lives(score(survives=True, recovery={"timeline": {"died_at_s": None}})) == math.inf and _lives(score(survives=False)) == 9.0


def test_uses_need_the_recovery_model():
    got = spell_scorer().score_held_buffs(spell("DemonFormPlayer"), bare())
    assert got.status == "refused" and "recovery model" in got.reasons[0]


def test_a_use_costs_its_mana():
    s = fighter(spell_scorer())
    foe = fight(s, damage=(("physical", 1),))
    b = spell("DemonFormPlayer", extra_defence_rows=(row("Mana", 1000),), **ALONE)
    got = held(s, b, None, foe)
    uses = got.mana["uses"]
    assert uses["uses_of"] == ["DemonFormPlayer"] and uses["mana_per_s"] == F(65, 20) and uses["dps_ratio"] == got.dps / got.community.dps
    dear = held(s, replace(b, extra_stats=raw(("base_mana_cost_+%", 100))), None, foe)
    assert dear.mana["uses"]["mana_per_s"] in (F(65, 20), F(130, 20))  # the stat is one of the build's own cost modifiers when the scorer reads it
    pace, plain = mana_score.score_mana(s, b, foe), mana_score.score_mana(s, replace(b, buffs=()), foe)
    # the form makes the skill faster: 19 s at 1.25 times the uses, one second without any
    faster = 19 * 1.25 / 20
    assert float(uses["rate_ratio"]) == pytest.approx(faster) and pace.mana["buff_uses"] == uses
    assert pace.mana["cost_per_s"] == pytest.approx(65 / 20 + plain.mana["cost_per_s"] * faster) and plain.mana["cost_per_s"] > 0
    assert float(pace.rate) == pytest.approx(float(pace.community.rate * pace.share) * faster)
    assert float(pace.dps) == pytest.approx(float(pace.community.dps * pace.share * uses["dps_ratio"]))
    assert "buff_uses" not in plain.mana
    poor = held(s, replace(b, extra_defence_rows=(row("Mana", -10 ** 6),)), None, foe)
    assert "costs more mana" in of(poor, "DemonFormPlayer")["left_out"]


def test_uses_the_mana_cannot_pay_for_are_not_made(monkeypatch):
    monkeypatch.setattr(mana_score, "_mana_gain", lambda *a: (0.0, 0.0))
    s = fighter(spell_scorer())
    foe = fight(s, damage=(("physical", 1),))
    s.held_buffs = json.loads(json.dumps(s.held_buffs))
    s.held_buffs["skills"]["DemonFormPlayer"]["levels"]["20"]["cost"] = {"Mana": 250}
    seen = set()
    for extra in (0, 1000):
        b = spell("DemonFormPlayer", extra_defence_rows=(row("Mana", extra),), **ALONE)
        got, plain = mana_score.score_mana(s, b, foe), mana_score.score_mana(s, replace(b, buffs=()), foe)
        if "buff_uses" in got.mana:
            out = "left_out" in got.mana["buff_uses"]
            seen.add(out)
            assert (got.dps, got.rate, got.mana["cost_per_s"]) == (plain.dps, plain.rate, plain.mana["cost_per_s"]) if out else got.dps > plain.dps
            assert (mana_score.WITH_USES[0] in got.not_modelled) is not out
    assert seen == {True, False}


@pytest.mark.parametrize("without_s,only,used", [(9, False, True), (11, False, False), (11, True, True)])
def test_the_mana_choice_counts_the_damage_up_to_the_death(monkeypatch, without_s, only, used):
    s = fighter(spell_scorer())
    foe, b = fight(s, damage=(("physical", 1),)), spell("DemonFormPlayer", **ALONE)
    monkeypatch.setattr(mana_score, "_mana_gain", lambda *a: (0.0, 0.0))
    plain = mana_score.score_mana(s, replace(b, buffs=()), foe)
    per_s = plain.mana["pool"] / 10 - plain.mana["cost_per_s"]  # empty after half of the fight
    uses = {"uses_of": ["DemonFormPlayer"], "mana_per_s": F(repr(per_s)), "life_per_s": F(0), "dps_ratio": F(1), "rate_ratio": F(1), "lived_s": F(20), "lived_without_s": F(without_s), "lives_only_with": only}
    monkeypatch.setattr(mana_score, "buff_uses", lambda *a: (["DemonFormPlayer"], uses, ""))
    got = mana_score.score_mana(s, b, foe)
    assert plain.share == 1 and float(got.share) == pytest.approx(0.5 if used else 1.0) and ("left_out" in got.mana["buff_uses"]) is not used


def test_two_sources_of_jade_are_not_covered():
    s = fighter(spell_scorer())
    b = spell("EncaseInJadePlayer", extra_stats=raw((guard.JADE_EVERY, 1000), (guard.JADE_EVERY, 500), (guard.JADE_MAX, 10)))
    got = s.score_held_buffs(b, fight(s))
    assert got.status == "refused" and "not covered yet" in got.reasons[0]


def test_bastion_and_feast_recover_at_their_rate():
    s = fighter(spell_scorer())
    foe = fight(s, damage=(("physical", 1),))
    flows = {}

    def used(b, scenario=None):
        got = held(s, b, scenario, foe)
        return got.survival["recovery"]["sustain"].get("uses", [])
    assert [round(x[1], 6) for x in used(spell("BastionOfLightPlayer"))] == [4, 8, 12, 16, 20]  # 2500 a second of 10000, the buff running or not
    assert [round(x[1], 6) for x in used(spell("BastionOfLightPlayer"), hb.Scenario(stationary=F(1, 4)))] == [16]
    real = ramped_buffs_score.axis

    def spy(m, effect, *a):
        flows[effect] = real(m, effect, *a)
        return flows[effect]
    ramped_buffs_score.axis = spy
    try:
        held(s, spell("BastionOfLightPlayer"), None, foe)
        assert flows["BastionOfLightPlayer"].uses[0].flows == (("life", pytest.approx(3000 / 60), 0.0, 4.0),)
        held(s, spell("BastionOfLightPlayer", extra_stats=raw(("buff_effect_on_self_+%", 100), ("skill_effect_duration_+%", -75))), None, foe)
        assert flows["BastionOfLightPlayer"].uses[0].flows == (("life", pytest.approx(2 * 3000 / 60), 0.0, 2.0),)
        for more in (0, 100):  # no duration modifier reaches a skill without the client type Duration: 5 x 100 Life in 4 s
            held(s, spell("FeastOfFleshPlayer", extra_stats=raw(("skill_effect_duration_+%", more))), hb.Scenario(events=(("corpse", 5),)), foe)
            assert flows["FeastOfFleshPlayer"].uses[0].flows[0] == ("life", pytest.approx(125), 0.0, 4.0)
    finally:
        ramped_buffs_score.axis = real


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
    whole = line["sustain"]["aegis"][0]
    barrier = lambda b2: s.score(b2, fight(s)).survival["recovery"]["sustain"]["aegis"][0]  # noqa: E731
    assert barrier(replace(b, buffs=(B.BuffSkill("SorceryWardPlayer", 20, uptime=0.5),))) == whole / 2
    assert barrier(replace(b, extra_stats=raw((guard.AEGIS_STRENGTH, 50)))) == guard.half_away(F(3, 2) * int(whole))
    assert barrier(replace(b, extra_stats=raw((guard.AEGIS_FLAT, 100)))) == whole + 100
    assert barrier(replace(b, buffs=(B.BuffSkill("SorceryWardPlayer", 20, quality=20),))) > whole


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
    for e in ("SirensScalesPlayer", "SelfSacrificePlayer", "FeastOfFleshPlayer", guard.AEGIS, "DemonFormPlayer", "EncaseInJadePlayer", "StoneWardPlayer", "StoneWardActivePlayer"):  # an assumption or a gap
        assert {(v[0], bool(v[2])) for v in got[e].values()} == {("partial", True)}, e
    assert {guard.AEGIS_EVERY, ramp.FLAMES_MAX, ramp.FLAMES_FREE} <= set(hb.partial_claims())
    assert {got[e][s][0] for e in ramp.DECLARED for s in ramp.SKILL_READ[e]} == {"modeled_declared"}
    assert {v[0] for v in got[guard.AEGIS].values()} == {"partial"}
    assert set(OWN) == set(NAMES)
