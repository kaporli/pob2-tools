"""The offerings of the minion score (#351, #330, opt-in): `combat.offerings` and `evaluation.offering_score`, on the synthetic player and the
committed client snapshots of test_minion_score."""
import dataclasses
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_minion_score import DATA, ENEMY, MODEL, REACH, SCORER, WARRIOR, ZOMBIE, build, ms  # noqa: E402

from pob2opt.combat import incoming, leech, minion_mods as mm, offerings as of  # noqa: E402
from pob2opt.combat.buffs import BuffSkill  # noqa: E402
from pob2opt.evaluation import offering_score  # noqa: E402

WARRIORS = "SummonSkeletalWarriorsPlayer"
QUIET = dataclasses.replace(ENEMY, hit=dataclasses.replace(ENEMY.hit, damage=(("physical", 0.1),)))  # no minion dies of it


def offer(*names, level=20, stats=(), skill=WARRIORS, variety=WARRIOR, enemy=ENEMY, supports=(), status="scored", **kw):
    kw.setdefault("count", 10)
    b = build(buffs=tuple(BuffSkill(n, level, supports) for n in names))
    out = SCORER.score_minions(b, enemy, ms.Scenario(skill, 10, variety, enemy_level=20, stats=tuple(("d", k, v) for k, v in stats), **kw))
    assert out.status == status, out.reasons
    return out


def spell(monkeypatch):
    monkeypatch.setattr(ms, "_tags", lambda *a: frozenset({"Spell"}))


def test_the_buffs_are_the_client_values_at_the_level():
    got = {n: offer(n, other_skeletons=True).offerings["skills"][n] for n in of.READ}
    assert got[of.PAIN]["buff"] == {of.SPEED: 29, of.DAMAGE: 58} and got[of.SOUL]["buff"] == {of.SPELL: 77}
    assert got[of.BONE]["buff"] == {of.GUARD: -25, of.AFTER: -25, of.THRESHOLD: 5, of.LINGER: 3000}
    assert [(got[n]["stands_s"], got[n]["use_s"]) for n in (of.PAIN, of.SOUL, of.BONE)] == [(6, F(3, 5)), (6, 1), (8, F(3, 5))]
    assert offer(of.PAIN, level=1, other_skeletons=True).offerings["skills"][of.PAIN]["buff"] == {of.SPEED: 20, of.DAMAGE: 20}


def test_pain_offering_is_increased_damage_and_speed_of_the_minions():
    """The same number as those increases on the parent, less the player's time for the use."""
    got, plain = offer(of.PAIN, other_skeletons=True), offer()
    same = offer(stats=(("minion_damage_+%", 58), ("minion_attack_speed_+%", 29)))
    assert float(got.minion_dps) == pytest.approx(float(same.minion_dps)) and got.minion_dps > plain.minion_dps
    assert float(got.player_dps) == pytest.approx(float(plain.player_dps) * 0.9)  # 0.6 s of every 6
    assert got.offerings["dps"][of.PAIN] == {"uses_per_s": F(1, 6), "uptime": 1, "player_share": F(1, 10), "skeletons_away": 0}


def test_the_buff_of_the_minions_is_not_the_players(monkeypatch):
    shares = (("minion_damage_increases_and_reductions_also_affects_you", 1), ("minion_damage_+%", 40))
    assert offer(of.PAIN, stats=shares, other_skeletons=True).player["increased_damage"] == offer(stats=shares).player["increased_damage"] == 40


def test_soul_offering_reaches_the_players_spell_only(monkeypatch):
    assert offer(of.SOUL, other_skeletons=True).offerings["dps"][of.SOUL]["uptime"] == 0  # the synthetic player attacks
    assert any("Soul Offering is not used" in n for n in offer(of.SOUL, other_skeletons=True).notes)
    spell(monkeypatch)
    got, plain = offer(of.SOUL, other_skeletons=True), offer()
    assert got.offerings["dps"][of.SOUL]["uptime"] == 1 and got.player_dps > plain.player_dps and got.minion_dps == plain.minion_dps
    probe = {}
    buffed = SCORER._score(dataclasses.replace(build(), extra_increased=((77, None),)), ENEMY, probe).dps
    assert float(got.player_dps) == pytest.approx(float(buffed) * 5 / 6)  # 1 s of every 6
    alone = offer(of.SOUL, other_skeletons=True, count=0)
    assert float(alone.dps) == pytest.approx(float(got.player_dps)) and alone.minion_dps == 0


def test_the_impaled_skeleton_is_out_of_the_fight():
    """While the spike stands and for its revive time: 1 + 7.5 / 6 Skeletons at a use every 6 s."""
    got = offer(of.PAIN)
    assert got.offerings["dps"][of.PAIN]["skeletons_away"] == 1 + F(15, 2) / 6 and got.dps < offer(of.PAIN, other_skeletons=True).dps
    faster = offer(of.PAIN, stats=(("minion_resummon_speed_+%", 50),))
    assert faster.offerings["dps"][of.PAIN]["skeletons_away"] == 1 + F(5) / 6
    # with few of them the buff is not worth one of them that often
    few = offer(of.PAIN, count=2)
    assert few.offerings["dps"][of.PAIN]["uptime"] < 1 and few.dps >= offer(count=2).dps
    zombies = offer(of.PAIN, skill="RaiseZombiePlayer", variety=ZOMBIE, count=3)
    assert zombies.offerings is None and "no reviving Skeletons" in zombies.notes[-1]
    assert zombies.dps == offer(skill="RaiseZombiePlayer", variety=ZOMBIE, count=3).dps


def test_a_use_that_costs_more_than_it_gives_is_never_made_unless_forced(monkeypatch):
    spell(monkeypatch)
    weak = offer(of.SOUL, level=1, other_skeletons=True, count=0, stats=(("offering_spells_effect_+%", -60),))  # 8% for a sixth of the time
    assert weak.offerings["dps"][of.SOUL]["uptime"] == 0 and weak.dps == pytest.approx(offer(count=0).dps)
    forced = offer(of.SOUL, level=1, other_skeletons=True, count=0, force_offerings=True, stats=(("offering_spells_effect_+%", -60),))
    assert forced.offerings["dps"][of.SOUL]["uptime"] == 1 and forced.dps < weak.dps
    assert "more Skeletons than there are" in offer(of.PAIN, count=2, force_offerings=True, status="refused").reasons[0]


def test_two_offerings_at_once_are_the_state_a_stat_asks_for():
    two = (("minion_damage_+%_while_you_have_at_least_two_different_active_offerings", 200),)
    names = of.PAIN, of.BONE
    got = offer(*names, stats=two, other_skeletons=True)
    assert got.dps > offer(*names, other_skeletons=True).dps and got.offerings["dps"][of.BONE]["uptime"] == 1
    assert offer(of.PAIN, stats=two, other_skeletons=True).dps == offer(of.PAIN, other_skeletons=True).dps
    same = offer(stats=(("minion_damage_+%", 258), ("minion_attack_speed_+%", 29)))
    assert float(got.minion_dps) == pytest.approx(float(same.minion_dps))


def test_two_offerings_cannot_be_declared_when_the_build_decides():
    kw = dict(stats=(("minion_damage_+%_while_you_have_at_least_two_different_active_offerings", 100),), other_skeletons=True, conditions=frozenset({mm.OFFERINGS}))
    for names in ((of.PAIN,), (of.PAIN, of.BONE)):
        assert "the offerings of the build decide" in offer(*names, status="refused", **kw).reasons[0]
    assert offer(**kw).dps > offer().dps  # without an offering in the build it is a declared state, as before


def test_the_spike_of_bone_offering_shields_itself():
    hit = dataclasses.replace(ENEMY, hit=dataclasses.replace(ENEMY.hit, damage=(("physical", 330.0),)))
    kw = dict(other_skeletons=True, offerings_hit=True, enemy=hit)
    every = 1 / 0.71  # seconds between two hits that are not evaded
    got = offer(of.BONE, **kw).offerings["skills"][of.BONE]
    # 871 life: the first hit is absorbed, two come 25% lower within the 3 s after it, the fifth kills
    assert got["spike_life"] == 871 and got["spike_dies_after_s"] == pytest.approx(5 * every)
    weak = offer(of.BONE, stats=(("offering_spells_effect_+%", -100),), **kw).offerings["skills"][of.BONE]  # absorbed, then three whole ones
    assert weak["spike_dies_after_s"] == pytest.approx(4 * every)


def test_a_negative_effect_leaves_nothing_of_a_buff():
    stats = dict(DATA.skill(of.PAIN).level_stats)[20]
    values = {**dict(DATA.skill(of.PAIN).constants), **dict(stats)}
    assert of.buff(of.PAIN, values, -300) == of.buff(of.PAIN, values, -100) == {of.SPEED: 0, of.DAMAGE: 0}


def test_the_skeletons_away_do_not_share_the_deaths(monkeypatch):
    """The share alive is that of the Skeletons left in the fight, not of all of them."""
    seen, real = [], ms.uptime
    monkeypatch.setattr(ms, "uptime", lambda count, *a: seen.append(count) or real(count, *a))
    got = offer(of.PAIN, count=10, force_offerings=True)
    away = got.offerings["dps_attacked"][of.PAIN]["skeletons_away"]
    assert away == F(9, 4) and int(10 - away) in seen
    assert offer(of.PAIN, other_skeletons=True, force_offerings=True).offerings["dps_attacked"][of.PAIN]["skeletons_away"] == 0


def test_a_forced_bone_offering_is_never_worse_for_a_longer_spike():
    for damage in (10.0, 200.0, 600.0):
        enemy = dataclasses.replace(ENEMY, hit=dataclasses.replace(ENEMY.hit, damage=(("physical", damage),)))
        last = 0
        for v in (0, 10, 25, 50, 100, 200, 400):
            got = offer(of.BONE, stats=(("offering_duration_+%", v),), other_skeletons=True, force_offerings=True, enemy=enemy)
            assert got.dps_attacked >= last * F(999999, 1000000) and got.offerings["dps_attacked"][of.BONE]["uptime"] == 1, (damage, v)
            last = got.dps_attacked


def test_more_minion_life_can_keep_the_shield_from_absorbing():
    """The client's threshold: a hit of 5% of the life or less is not absorbed, and the notes say so."""
    assert die(100, life=1500) > 0 and die(60, life=1000, period=1.0) is None  # 51 a hit is above 5% of 1000
    assert die(60, life=1100, period=1.0) is not None  # and not above 5% of 1100
    got = offer(of.BONE, other_skeletons=True)
    assert any("more minion life can lower dps_attacked" in n for n in got.notes)
    assert not any("absorbs only" in n for n in offer(of.BONE, other_skeletons=True, enemy=QUIET).notes)


def test_the_spike_can_be_destroyed():
    whole, hit = (offer(of.PAIN, other_skeletons=True, offerings_hit=x).offerings["skills"][of.PAIN] for x in (False, True))
    assert whole["stands_s"] == 6 and "spike_life" not in whole and 0 < hit["stands_s"] < 6
    tough = offer(of.PAIN, other_skeletons=True, offerings_hit=True, stats=(("offering_life_+%", 100),))
    assert tough.offerings["skills"][of.PAIN]["spike_life"] == 2 * hit["spike_life"] and tough.dps > offer(of.PAIN, other_skeletons=True, offerings_hit=True).dps
    safe = offer(of.PAIN, other_skeletons=True, offerings_hit=True, stats=(("offerings_cannot_be_damaged_if_created_recently", 1),))
    assert safe.offerings["skills"][of.PAIN]["stands_s"] == min(6, hit["stands_s"] + MODEL["popups"]["Recently"]["seconds"])
    assert offer(of.PAIN, other_skeletons=True, offerings_hit=True, enemy=QUIET).offerings["skills"][of.PAIN]["stands_s"] == 6


def test_offering_stats_reach_offerings_only():
    zombie = mm.read(DATA, MODEL, DATA.skill("RaiseZombiePlayer"), [("d", "offering_life_+%", 50)])
    assert not zombie.get("life_inc") and zombie.skipped
    for stat, field in (("offering_life_+%", "life_inc"), ("offering_duration_+%", "duration_inc"), ("offering_spells_effect_+%", "offering_effect")):
        assert mm.read(DATA, MODEL, DATA.skill(of.PAIN), [("d", stat, 50)]).get(field) == 50
        assert REACH.status(stat) == ("modeled", "") and set(REACH.of(stat)[1]) == set(of.READ)
        got = offer(of.PAIN, other_skeletons=True, stats=((stat, 50),))
        assert ("d", stat, 50) in got.consumed and stat not in [s[1] for s in got.skipped]
    # 20% and 28% more of 58 and 29, cut off to whole percents
    assert offer(of.PAIN, other_skeletons=True, stats=(("offering_spells_effect_+%", 20),)).offerings["skills"][of.PAIN]["buff"] == {of.SPEED: 34, of.DAMAGE: 69}


# ---- Bone Offering ---------------------------------------------------------------------------------------------------------------

BONE = {of.GUARD: -15, of.AFTER: -25, of.THRESHOLD: 5, of.LINGER: 3000}


def die(damage, bone=BONE, period=8.0, stands=8.0, life=1000, rate=1.0, rates=(0.0, 0.0), recoup=0.0, limit=600.0):
    state = lambda x: incoming.mitigated(incoming.Defences(life, 0, 0, 0, ()), taken=tuple((t, 1 + x / 100) for t in incoming.TYPES))  # noqa: E731
    hit = incoming.Hit((("fire", float(damage)),), 200, hit_rate=rate)
    return of.shield_death(state(0), state(bone[of.GUARD]), state(bone[of.AFTER]), hit, SCORER.rules, limit, rates, recoup, bone, period, stands)


def test_without_a_buff_the_shield_timeline_is_the_ordinary_one():
    none = {of.GUARD: 0, of.AFTER: 0, of.THRESHOLD: 100, of.LINGER: 0}
    for damage, rates in ((70, (0.0, 0.0)), (333, (12.0, 3.0)), (130, (40.0, 0.0))):
        p = incoming.Defences(1000, 0, 0, 0, ())
        hit = incoming.Hit((("fire", float(damage)),), 200, hit_rate=1.0)
        ordinary = leech.survives(p, hit, SCORER.rules, 600.0, {"life": rates[0] - rates[1], "mana": 0.0, "energy_shield": 0.0})["died_at_s"]
        assert die(damage, none, rates=rates) == ordinary


def test_the_shield_absorbs_one_hit_then_the_other_final_lingers():
    # 400 a hit of 1000 life: absorbed, 300, 300, 300 (3 s after the loss), then 400
    assert die(400, period=100.0, stands=100.0) == 5.0
    assert die(400, {**BONE, of.LINGER: 0}, period=100.0, stands=100.0) == 4.0  # absorbed, 400, 400, 400
    assert die(400, {**BONE, of.THRESHOLD: 50}, period=100.0, stands=100.0) == 3.0  # 340 a hit is not above half the life: none is absorbed
    assert die(400, period=1.0) is None  # a new shield before every hit
    assert die(400, period=3.0) > die(400, period=8.0)


def test_small_hits_are_reduced_while_the_spike_stands():
    # 42.5 a hit is below 5% of the life, so the shield stays: 24 hits of 42.5 instead of 20 of 50
    assert die(50, period=100.0, stands=100.0) == 24.0
    assert die(50, period=100.0, stands=0.0) == 20.0


def test_bone_offering_counts_while_the_minions_are_attacked():
    got, plain = offer(of.BONE, other_skeletons=True), offer()
    assert got.dps == pytest.approx(plain.dps) and got.offerings["dps"][of.BONE]["uptime"] == 0  # not cast when nothing attacks the minions
    assert got.dps_attacked > plain.dps_attacked and got.offerings["dps_attacked"][of.BONE]["uptime"] == 1
    quiet = offer(of.BONE, other_skeletons=True, enemy=QUIET)
    assert quiet.offerings["dps_attacked"][of.BONE]["uptime"] == 0


def test_the_shielded_minion_is_the_same_monster(monkeypatch):
    """A captured beast has the resistances of a rare monster, with and without the shield."""
    seen, real = [], ms.pools
    monkeypatch.setattr(ms, "pools", lambda *a, **kw: seen.append((a[1], kw.get("rarity"))) or real(*a, **kw))
    offer(of.BONE, skill="SummonBeastPlayer", variety="Metadata/Monsters/GoreCharger/GoreCharger", count=1, other_skeletons=True)
    beasts = {r for v, r in seen if "GoreCharger" in v}
    assert len(seen) >= 3 and beasts == {"rare"}


# ---- the search ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("stat,values", [("offering_spells_effect_+%", range(0, 101, 10)), ("offering_duration_+%", range(0, 101, 10)),
                                         ("offering_life_+%", range(0, 401, 20)), ("minion_resummon_speed_+%", range(0, 101, 20)),
                                         ("minion_maximum_life_+%", range(0, 201, 20)), ("minion_damage_+%", range(0, 201, 40))])
@pytest.mark.parametrize("own,count", [(True, 10), (True, 3), (False, 12), (False, 4)])
def test_more_of_a_helpful_stat_never_lowers_the_score(stat, values, own, count, monkeypatch):
    spell(monkeypatch)
    last = (0, 0)
    for v in values:
        got = offer(*of.READ, stats=((stat, v),), other_skeletons=own, count=count, offerings_hit=stat == "offering_life_+%")
        assert got.dps >= last[0] * F(999999, 1000000) and got.dps_attacked >= last[1] * F(999999, 1000000), v
        last = got.dps, got.dps_attacked


def test_an_offering_in_the_build_never_lowers_the_score(monkeypatch):
    spell(monkeypatch)
    for count in (0, 1, 2, 5, 10):
        for own in (False, True):
            without = offer(count=count)
            for names in ((of.PAIN,), (of.SOUL,), (of.BONE,), tuple(of.READ)):
                got = offer(*names, count=count, other_skeletons=own)
                assert got.dps >= without.dps * F(999999, 1000000) and got.dps_attacked >= without.dps_attacked * F(999999, 1000000)


def test_the_line_between_the_ends_is_not_above_the_score_itself():
    """The average number of minions and the player's free time go into the scores at both ends; in between the score itself is no lower."""
    got = offer(of.PAIN)
    use = got.offerings["dps"][of.PAIN]
    held = ms.Held({"damage_inc": 58, "attack_speed_inc": 29, "cast_speed_inc": 29}, free=1 - use["player_share"], minions=10 - use["skeletons_away"])
    real = ms._score(SCORER, build(), ENEMY, ms.Scenario(WARRIORS, 10, WARRIOR, count=10, enemy_level=20), DATA, MODEL, "", held)
    assert use["uptime"] == 1 and float(got.dps) == pytest.approx(float(real.dps), rel=1e-6)


# ---- refusals and claims ---------------------------------------------------------------------------------------------------------

def test_what_the_model_cannot_score_is_refused():
    assert "twice" in offer(of.PAIN, of.PAIN, status="refused").reasons[0]
    assert "at this level" in offer(of.PAIN, level=99, status="refused").reasons[0]
    for stat in of.REDIRECT:
        assert "who gets the buffs" in offer(of.PAIN, stats=((stat, 1),), status="refused").reasons[0]
    assert "unknown support" in offer(of.PAIN, supports=(("Nope", 1),), status="refused").reasons[0]
    b = build(buffs=(BuffSkill(of.PAIN, 20, uptime=0.5),))
    assert "uses come from the score" in SCORER.score_minions(b, ENEMY, ms.Scenario(WARRIORS, 10, WARRIOR, count=3)).reasons[0]


def test_a_spike_that_stands_for_no_time_is_never_made():
    got = offer(of.PAIN, other_skeletons=True, stats=(("offering_duration_+%", -100),))
    assert got.offerings["dps"][of.PAIN]["uptime"] == 0 and got.dps == pytest.approx(offer().dps)
    short = of.Spike(of.PAIN, {}, F(1, 5), F(3, 5))  # shorter than its use: a new one as soon as the player can
    assert short.at(short.periods()[-1]) == (F(1, 3), 1, 0)


def test_a_score_without_offerings_is_as_before():
    out = offer()
    assert out.offerings is None and "offerings" not in out.as_dict() and "+offerings" not in out.rule
    assert "offerings" in offer(of.PAIN).as_dict() and offer(of.PAIN).rule.endswith("+minions+offerings")


def test_every_claimed_stat_of_the_offerings_is_one_their_skill_has():
    for effect, stats in of.skill_claims().items():
        s = DATA.skill(effect)
        has = {k for k, _ in s.constants} | set(s.implicit) | {k for _, row in s.level_stats for k, _ in row}
        assert set(stats) <= has and {k for k, v in stats.items() if v[0] == "modeled"} == {*of.READ[effect], of.DURATION}
    assert set(offering_score.NAMES) == set(of.READ)


def test_bone_offering_keeps_a_skeleton_for_the_whole_period():
    s = of.Spike(of.BONE, {}, F(8), F(3, 5), F(15, 2))
    assert s.at(F(20)) == (F(2, 5), F(3, 100), F(55, 40)) and s.at(F(5)) == (1, F(3, 25), F(5, 2)) and s.at(None) == (0, 0, 0)
    assert s.full() == 8 and dataclasses.replace(s, stands_s=F(30)).periods() == s.periods()
    assert of.Spike(of.PAIN, {}, F(6), F(3, 5), F(15, 2)).at(F(12)) == (F(1, 2), F(1, 20), F(9, 8))


def test_pain_offering_speeds_up_casts():
    mages = dict(skill="SummonSkeletalFrostMagesPlayer", variety=None, count=4)
    got, same = offer(of.PAIN, other_skeletons=True, **mages), offer(stats=(("minion_damage_+%", 58), ("minion_cast_speed_+%", 29)), **mages)
    assert float(got.minion_dps) == pytest.approx(float(same.minion_dps))


def test_what_minions_do_with_the_players_skill_waits_for_the_players_time():
    """The Fire Djinn strikes with the uses of the player's skill, and Supporting Fire on a command: an offering takes time from both."""
    for skill, free in (("SummonFireDjinnPlayer", F(1, 10)), ("SupportingFirePlayer", F(1, 100))):
        whole, less = (ms._score(SCORER, build(), ENEMY, ms.Scenario(skill, 10, None, count=1, enemy_level=20), DATA, MODEL, "", ms.Held(free=f)) for f in (F(1), free))
        assert 0 < less.minion_dps < whole.minion_dps, skill
        if skill == "SummonFireDjinnPlayer":  # two uses a second of the player, in a tenth of the time
            assert less.minion["own_effects"][0]["uses_per_s"] == F(1, 5)
