"""Reserved and used buffs outside the buff layer (#351, opt-in): Malice, Withering Presence, Life Remnants, Ghost Dance, Scavenged Plating,
Blood Sacrifice, the Archons a player action gives, and the Presence they need. Synthetic client data (`test_held_buffs`); the numbers in the
comments are worked out by hand."""
import itertools
import random
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402
import test_held_buffs as thb  # noqa: E402
from test_client_score import bare  # noqa: E402
from test_held_buffs import attack, attack_scorer, held, rows, spell, spell_scorer  # noqa: E402

from pob2opt.catalog import held_buffs as cat  # noqa: E402
from pob2opt.combat import buffs as B, held_buffs as hb, standing_buffs as sb  # noqa: E402
from pob2opt.evaluation import standing_buffs_score as sbs  # noqa: E402

AURA = {"presence": {"metres": 4, "area_stat": "presence_area_+%", "double_stat": "unique_double_presence_radius", "source": "synthetic"}, "granted": {}}


def buff_of(got, name):
    return next(b for b in got.buffs if b["buff"] == name)


# ---------------------------------------------------------------- the rules

def test_debuff_instances_of_an_aura():
    assert sb.held(F(4), F(1, 2), 10) == 8 and sb.held(F(6), F(1, 2), 10) == 10 and sb.held(F(0), F(1, 2), 10) == 0
    with pytest.raises(ValueError):
        sb.held(F(4), F(0), 10)


def test_scavenged_plating_mean_stacks_match_a_count_over_time():
    assert sb.plating(10, F(8), F(16), 10) == 5  # ten stacks, half of the time
    assert sb.plating(5, F(8), F(4), 10) == 10 and sb.plating(5, F(8), F(5), 10) == F(2, 5) * 5 + F(3, 5) * 10  # one or two sets of five
    assert sb.plating(5, F(8), None, 10) == 0 and sb.plating(5, F(0), F(5), 10) == 0 and sb.plating(5, F(8), F(5), 0) == 0
    for stacks, lasts, period in ((2, F(8), F(3)), (5, F(10), F(7)), (1, F(8), F(1, 2))):
        times = [F(k, 97) * period for k in range(97)]  # one period in the steady state
        seen = sum(min(stacks * sum(1 for n in range(100) if t + n * period < lasts), 10) for t in times) / F(97)
        assert abs(sb.plating(stacks, lasts, period, 10) - seen) < F(1, 5)


def test_ghost_shrouds_are_lost_no_faster_than_they_come_or_hits_land():
    assert sb.shroud_uptime(F(10), F(1), 4) == F(2, 5)  # one Shroud per 10 s, 4 s of regeneration each
    assert sb.shroud_uptime(F(10), F(1, 20), 4) == F(1, 5)  # one hit per 20 s
    assert sb.shroud_uptime(F(2), F(3), 4) == 1 and sb.shroud_uptime(F(10), F(0), 4) == 0


def test_a_life_remnant_comes_with_the_first_hit_after_the_interval():
    assert sb.remnants_per_s(F(3), F(1)) == F(1, 4) and sb.remnants_per_s(F(3), F(0)) == 0
    rng, t, n = random.Random(5), 0.0, 20000
    for _ in range(n):
        t += 3 + rng.expovariate(2)
    assert float(sb.remnants_per_s(F(3), F(2))) == pytest.approx(n / t, rel=0.02)


def test_the_sacrifice_lengthens_the_buff_by_whole_hundreds():
    assert sb.sacrifice(1000, 25, 8000, 1000) == (250, 10000) and sb.sacrifice(399, 25, 8000, 1000) == (99, 8000)
    assert sb.doubled(F(100), F(130)) == 100 and sb.doubled(F(200), F(130)) == 130


# ---------------------------------------------------------------- the score, by hand

def test_malice_adds_its_mean_critical_weakness_to_the_total_crit_chance():
    s = spell_scorer()
    base, got = held(s, spell()), held(s, spell("MalicePlayer"))
    assert buff_of(got, "MalicePlayer")["mean_stacks"] == 8  # 4 s at one per 0.5 s
    probe, sure = {}, {}
    s._score(spell(), bare(), probe)
    chance, multiplier, hit = F(probe["ailment_hit"][2]) / 100, F(probe["ailment_hit"][1]), F(probe["ailment_hit"][3], 100)
    share = F(got.dps, base.dps)
    assert float(share) == pytest.approx(float((1 + (chance + F(8, 100) * hit) * (multiplier - 1)) / (1 + chance * (multiplier - 1))), abs=1e-4)
    capped = held(s, spell("MalicePlayer"), hb.Scenario(stats=tuple(rows(("skill_effect_duration_+%", 100)))))
    assert buff_of(capped, "MalicePlayer")["mean_stacks"] == 10 and capped.dps > got.dps
    # the buff duration increases and the expiry speed of buffs on the player do not reach a debuff on the enemy
    mine = held(s, spell("MalicePlayer"), hb.Scenario(stats=tuple(rows(("buff_duration_+%", 100), (hb.EXPIRE_CATEGORY, 50)))))
    assert mine.dps == got.dps


def test_blood_sacrifice_doubles_the_life_lost_up_to_its_corrupted_blood():
    s = spell_scorer()
    base, got = held(s, spell()), held(s, spell("BloodSacrificePlayer"))
    b = buff_of(got, "BloodSacrificePlayer")
    life = base.survival["life"]
    assert b["life_sacrificed"] == life // 4 and b["duration_s"] == 8 + life // 4 // 100 and b["corrupted_blood_per_s"] == F(life * 130, 100)
    share = F(1) / b["duration_s"]  # one second of use per cycle
    extra = min(base.dps, F(life * 130, 100))
    assert 0 < extra and got.using_share == share and got.dps == (base.dps + extra) * (1 - share)


def test_little_corrupted_blood_adds_its_own_rate():
    s = spell_scorer()
    s.held_buffs["skills"][sb.SACRIFICE]["levels"]["20"]["stats"][sb.SKILL_READ[sb.SACRIFICE][3]] = 1
    base, got = held(s, spell()), held(s, spell(sb.SACRIFICE))
    rate, share = F(base.survival["life"], 100), F(1) / (8 + base.survival["life"] // 4 // 100)
    assert rate < base.dps
    if (base.dps + rate) * (1 - share) > base.dps:
        assert got.dps == (base.dps + rate) * (1 - share)
    else:  # the use time costs more than it gives
        assert got.dps == base.dps and "lowers" in buff_of(got, sb.SACRIFICE)["left_out"]
    s.held_buffs["skills"][sb.SACRIFICE]["cast_ms"] = 0
    assert held(s, spell(sb.SACRIFICE)).dps == base.dps + rate


@pytest.mark.parametrize("leech", [False, True])
@pytest.mark.parametrize("sustain", [False, True])
@pytest.mark.parametrize("flask", [False, True])
def test_shield_and_life_rates_reach_the_timeline_of_every_opt_in(leech, sustain, flask):
    import test_flask_scorer as tfs
    import test_sustain as ts
    engine, costs = tcs.attack_engine(tfs.SUPPORTS, "v3")
    extra = {**({"leech": ts.LEECH} if leech else {}), **({"sustain": ts.SNAP} if sustain else {}), **({"flasks": tfs.INDEX} if flask else {})}
    s = tcs.cs.ClientScorer(engine, costs, None, {"damage": "t"}, tcs.cs.THRESHOLD, **extra)
    kw = dict(enemy_level=30, extra_defence_rows=(hb.row("t", "", "EnergyShield", "BASE", 300),))
    b = tfs.fb("Ruby Charm", **kw) if flask else tcs.build(**kw)
    preset = tcs.enemy_presets.natural(tcs.monster_stats.load(*tcs.monsters()), tcs.cc.RULES, 50)

    def alive(share, **more):
        got = s.score(replace(b, **more), tcs.cs.profile(preset, {"physical": 1}, F(share, 60), crit_chance=0, hit_rate=1))
        assert got.status == "scored", got.reasons
        return got.survival["survives"]
    lasts = {name: [alive(n, **more) for n in range(1, 61)] for name, more in
             (("plain", {}), ("shield", {"extra_energy_shield_per_s": 40.0}), ("spent", {"extra_life_per_s": -40.0}),
              ("both", {"extra_energy_shield_per_s": 40.0, "extra_life_per_s": -40.0}))}
    count = {k: sum(v) for k, v in lasts.items()}
    assert count["shield"] > count["plain"] > count["spent"] and count["shield"] >= count["both"] >= count["spent"]


def test_blood_sacrifice_costs_life_in_the_survival():
    s, seen = attack_scorer(), set()
    preset = tcs.enemy_presets.natural(tcs.monster_stats.load(*tcs.monsters()), tcs.cc.RULES, 50)
    for n in range(1, 41):
        got = held(s, attack("BloodSacrificePlayer"), enemy=tcs.cs.profile(preset, {"physical": 1}, F(n, 40), crit_chance=0, hit_rate=1))
        if got.using_share:
            seen.add((got.community.survival["survives"], got.survival["survives"]))
    assert (False, True) not in seen


def test_life_remnants_and_ghost_dance_recover():
    s = attack_scorer()
    got = held(s, attack("LifeRemnantsPlayer"))
    probe = {}
    s._score(attack(), bare(), probe)
    hits = F(probe["ailment_hit"][4]) * F(probe["ailment_hit"][3], 100)
    assert buff_of(got, "LifeRemnantsPlayer")["life_per_s"] == 400 / (3 + 1 / hits)
    half = held(s, attack("LifeRemnantsPlayer"), hb.Scenario(remnants=F(1, 2)))
    assert buff_of(half, "LifeRemnantsPlayer")["life_per_s"] * 2 == buff_of(got, "LifeRemnantsPlayer")["life_per_s"]
    none = held(s, attack("LifeRemnantsPlayer"), hb.Scenario(remnants=0))
    assert none.survival == none.community.survival

    ghost = buff_of(held(s, attack("GhostDancePlayer")), "GhostDancePlayer")
    evasion = held(s, attack()).survival["evasion"]
    assert ghost["every_s"] == 10 and ghost["uptime"] == F(4, 10) and ghost["energy_shield_per_s"] == evasion * F(2, 100) * F(4, 10)
    faster = tuple(rows(("base_cooldown_speed_+%", 100)))
    assert buff_of(held(s, attack("GhostDancePlayer"), hb.Scenario(stats=faster)), "GhostDancePlayer")["every_s"] == 5


def test_the_repeat_interval_follows_cooldown_recovery_only_with_the_skills_flag():
    s = attack_scorer()
    s.held_buffs["skills"]["TimeOfNeedPlayer"]["levels"]["20"]["stats"][sb.REPEAT_RECOVERY] = 0
    faster = hb.Scenario(stats=tuple(rows(("base_cooldown_speed_+%", 100))))
    assert buff_of(held(s, attack("TimeOfNeedPlayer"), faster), "TimeOfNeedPlayer")["every_s"] == F(81, 10)
    assert buff_of(held(attack_scorer(), attack("TimeOfNeedPlayer"), faster), "TimeOfNeedPlayer")["every_s"] == F(81, 20)


def test_energy_shield_regeneration_can_turn_a_death_into_survival():
    s, seen = attack_scorer(), set()
    preset = tcs.enemy_presets.natural(tcs.monster_stats.load(*tcs.monsters()), tcs.cc.RULES, 50)
    shield = tuple(hb.row("t", "", n, "BASE", v) for n, v in (("EnergyShield", 300),))
    for n in range(1, 41):
        enemy = tcs.cs.profile(preset, {"physical": 1}, F(n, 40), crit_chance=0, hit_rate=1)
        b = attack(extra_defence_rows=shield)
        plain, more = s._score(b, enemy, {}), s._score(replace(b, extra_energy_shield_per_s=60.0), enemy, {})
        seen.add((plain.survival["survives"], more.survival["survives"]))
    assert (False, True) in seen and (True, False) not in seen


def test_scavenged_plating_follows_the_enemys_rarity_and_the_rate_of_armour_breaks():
    s = attack_scorer()
    base = held(s, attack())
    none = held(s, attack("ScavengedPlatingPlayer"))
    assert none.survival == base.survival and "debuffs snapshot" in buff_of(none, "ScavengedPlatingPlayer")["left_out"]
    every = hb.Scenario(events=(("armour_broken", F(1, 16)),))
    unique = held(s, attack("ScavengedPlatingPlayer", rarity="Unique"), every)
    assert buff_of(unique, "ScavengedPlatingPlayer")["mean_stacks"] == 5 and buff_of(unique, "ScavengedPlatingPlayer")["more_armour"] == 20
    normal = buff_of(held(s, attack("ScavengedPlatingPlayer", rarity="Normal"), every), "ScavengedPlatingPlayer")
    assert normal["mean_stacks"] == F(1, 2)


# ---------------------------------------------------------------- the Presence

def test_an_enemy_outside_the_presence_gets_nothing():
    s = spell_scorer()
    s.auras = AURA
    base = held(s, spell())
    for effect in ("MalicePlayer", "BloodSacrificePlayer"):
        far = held(s, spell(effect, distance=5))
        assert far.dps == base.dps and buff_of(far, effect)["left_out"] == sbs.OUTSIDE
        assert held(s, spell(effect, distance=4)).dps == held(s, spell(effect)).dps
        wide = held(s, spell(effect, distance=5), hb.Scenario(stats=tuple(rows(("presence_area_+%", 60)))))
        assert wide.dps == held(s, spell(effect)).dps  # 4 m x 1.26 = 5 m
    far = held(s, spell("AttritionPlayer", rarity="Rare", distance=5))
    assert far.dps == base.dps and buff_of(far, "AttritionPlayer")["left_out"] == sbs.OUTSIDE
    s.auras = None
    got = s.score_held_buffs(spell("MalicePlayer", distance=5), bare())
    assert got.status == "refused" and "auras snapshot" in got.reasons[0]


def test_withering_presence_holds_stacks_and_the_larger_source_counts():
    part = {"constants": {sb.DURATION: 6000}, "levels": {"20": {sb.WITHER_EVERY: 1500}}}
    slow = {"constants": {sb.DURATION: 6000}, "levels": {"20": {sb.WITHER_EVERY: 3000}}}
    skills = {e: {"types": ["Buff"], "sets": [p]} for e, p in zip(sb.WITHERING, (part, slow))}
    s = SimpleNamespace(buffs={"skills": skills}, auras=AURA)
    both = tuple(B.BuffSkill(e, 20) for e in sb.WITHERING)
    assert sbs.withering(s, spell(), [])[0] == 0
    one = SimpleNamespace(buffs=both[1:], distance=None, spirit_inputs=())
    two = SimpleNamespace(buffs=both, distance=None, spirit_inputs=())
    assert sbs.withering(s, one, [])[0] == 2 and sbs.withering(s, two, [])[0] == 4
    assert sbs.withering(s, two, rows(("skill_effect_duration_+%", 50)))[0] == 6
    assert sbs.withering(s, SimpleNamespace(buffs=both, distance=9, spirit_inputs=()), []) == (0, [])
    skills[sb.WITHERING[0]]["sets"] = [{"constants": {}, "levels": {}}]
    with pytest.raises(ValueError, match="no Withered interval"):
        sbs.withering(s, two, [])


def test_the_auras_stacks_join_those_of_the_hits_up_to_the_limit():
    import test_dot_rules as tdr
    from pob2opt.combat import dot_rules as dr

    def stacks(aura, **kw):  # the hits keep two stacks up: 0.5 a second x 4 s
        inp = dr.read(tdr.rows(("withered_on_hit_for_4_seconds_%_chance", 50)), tdr.SPELL)
        return dr.withered(tdr.AIL, tdr.AIL["rules"], [(inp, tdr.HIT)], dr.Scenario(enemy_level=82, **kw), aura)[0]["stacks"]
    assert stacks(F(0)) == 2 and stacks(F(4)) == 6 and stacks(F(9)) == 10 and stacks(F(4), withered=3) == 3


# ---------------------------------------------------------------- no source lowers the score, and each counts once

HELPFUL = ("skill_effect_duration_+%", "base_cooldown_speed_+%", "base_cast_speed_+%", "presence_area_+%")


@pytest.mark.parametrize("stat", HELPFUL)
@pytest.mark.parametrize("effect", ["MalicePlayer", "BloodSacrificePlayer"])
def test_more_of_a_helpful_stat_never_lowers_the_score(effect, stat):
    s = spell_scorer()
    s.auras = AURA
    values = [held(s, spell(effect, distance=5), hb.Scenario(stats=tuple(rows((stat, n))))).dps / held(
        s, spell(distance=5), hb.Scenario(stats=tuple(rows((stat, n))))).dps for n in (0, 10, 50, 100, 200, 400)]
    assert values == sorted(values) and values[0] >= 1


def test_every_set_of_these_buffs_scores_at_least_its_parts():
    s, effects = spell_scorer(), ("MalicePlayer", "BloodSacrificePlayer", "PinnacleOfPowerPlayer", "LifeRemnantsPlayer")
    score = {}
    for n in range(len(effects) + 1):
        for own in itertools.combinations(effects, n):
            score[own] = held(s, spell(*own)).dps
    for own, value in score.items():
        for less in itertools.combinations(own, max(len(own) - 1, 0)):
            assert value >= score[less], (own, less)
    assert held(s, spell(*reversed(effects))).dps == score[effects]


# ---------------------------------------------------------------- the Archons a player action gives

def test_undeath_and_nature_come_from_their_events():
    s = spell_scorer()
    command, offering = hb.PLAYER_GAINS["undeath"]
    own = tuple(rows((command, 50)))
    none = held(s, spell(), hb.Scenario(stats=own, minion_dps=300))
    assert none.minion_dps == 300 and "declare" in buff_of(none, "archon:undeath")["left_out"]
    got = held(s, spell(), hb.Scenario(stats=own, minion_dps=300, events=(("command", F(1, 5)),)))
    assert buff_of(got, "archon:undeath")["wait_s"] == 10 and got.minion_dps == 300 * (1 + F(25, 100) * F(10, 40))
    both = held(s, spell(), hb.Scenario(stats=own + tuple(rows((offering, 100))), minion_dps=300, events=(("command", F(1, 5)), ("offering", F(1, 10)))))
    assert buff_of(both, "archon:undeath")["wait_s"] == 5 and both.minion_dps > got.minion_dps  # 1 / (0.1 + 0.1)


def test_the_archon_kinds_the_client_can_give_are_counted_from_its_stats():
    chayula = hb.SKILL_READ["ArchonOfChayulaPlayer"][0]
    given = {chayula, hb.PLANT_GAIN, *hb.PLAYER_GAINS["undeath"], *hb.GAINS}
    assert hb.archon_kinds(given) == {"chayula": True, "elemental": True, "nature": True, "undeath": False}  # Undeath: minions only
    declared, partial = hb.declared_claims(given)
    assert set(partial) == {*hb.ARCHON_WIDE, *hb.PLAYER_GAINS["undeath"]} and "3 of the 4" in partial[hb.ARCHON_DURATION][1]
    assert hb.PLANT_GAIN in declared and not set(declared) & set(partial)
    declared, partial = hb.declared_claims(given - set(hb.PLAYER_GAINS["undeath"]))
    assert set(hb.ARCHON_WIDE) <= set(declared) and set(partial) == set(hb.PLAYER_GAINS["undeath"]) and "all 3" in declared[hb.ARCHON_DURATION][0]
    more = given | {"gain_archon_fire_when_you_ignite_enemy_chance_%"}
    assert hb.archon_kinds(more)["flame"] is False
    declared, partial = hb.declared_claims(more)
    assert set(hb.ARCHON_WIDE) <= set(partial) and "3 of the 5" in partial[hb.ARCHON_DURATION][1]
    lightning = "gain_lightning_archon_after_spending_100%_of_your_maximum_mana"
    assert hb.archon_kinds({lightning}) == {"lightning": False} and hb.archon_kinds({"have_archon_undeath"}) == {}


def test_ghost_dance_reads_the_evasion_the_other_buffs_give():
    s = attack_scorer()
    base = (hb.row("t", "", "Evasion", "BASE", 1000),)
    alone, dancer = (held(s, replace(attack(name), extra_defence_rows=base)) for name in ("GhostDancePlayer", "WindDancerPlayer"))
    for order in (("GhostDancePlayer", "WindDancerPlayer"), ("WindDancerPlayer", "GhostDancePlayer")):
        both = held(s, replace(attack(*order), extra_defence_rows=base))
        ghost = buff_of(both, "GhostDancePlayer")
        assert ghost["evasion"] == dancer.survival["evasion"] == both.survival["evasion"] > alone.survival["evasion"]
        assert ghost["energy_shield_per_s"] == ghost["evasion"] * F(2, 100) * ghost["uptime"]
    assert buff_of(alone, "GhostDancePlayer")["evasion"] == alone.survival["evasion"]


def test_ghost_dance_without_energy_shield_changes_no_survival():
    s, preset, seen = attack_scorer(), tcs.enemy_presets.natural(tcs.monster_stats.load(*tcs.monsters()), tcs.cc.RULES, 50), set()
    for rate in (0.77, 1, 1.7, 3.3):
        for n in range(1, 41):
            enemy = tcs.cs.profile(preset, {"physical": 1}, F(n, 40), crit_chance=0, hit_rate=rate)
            plain, got = held(s, attack(), enemy=enemy), held(s, attack("GhostDancePlayer"), enemy=enemy)
            assert plain.survival["energy_shield"] == 0 and buff_of(got, "GhostDancePlayer")["energy_shield_per_s"] > 0
            assert got.survival["survives"] == plain.survival["survives"], (rate, n)
            seen.add(plain.survival["survives"])
    assert seen == {True, False}


def test_blood_sacrifice_shows_the_life_it_costs_per_second():
    s = spell_scorer()
    s.held_buffs["skills"][sb.SACRIFICE]["cast_ms"] = 0
    row = buff_of(held(s, spell(sb.SACRIFICE)), sb.SACRIFICE)
    assert row["life_per_s"] == -row["life_sacrificed"] / F(row["duration_s"]) and row["life_per_s"] < 0
    assert "half the enemy" in row["not_counted"]


# ---------------------------------------------------------------- the catalog, inputs and claims

def test_the_catalog_reads_the_keyword_rules_and_the_stacks_by_rarity():
    rules = thb.snapshot()["rules"]
    assert rules["critical_weakness"] == {"percent": 1, "stacks": 10} and rules["recently_s"] == 4
    assert rules["plating_stacks"] == {"normal": 1, "magic": 3, "rare": 4, "unique": 10}
    with pytest.raises(ValueError, match="Scavenged Plating"):
        cat.plating_stacks("something else")


@pytest.mark.parametrize("bad", [-0.1, 1.5, True, "all"])
def test_a_share_of_remnants_outside_0_to_1_is_refused(bad):
    with pytest.raises(ValueError, match="remnants"):
        hb.Scenario(remnants=bad)


def test_ammunition_belongs_to_the_projectile_family_and_claims_name_their_input():
    import coverage_map as cm
    assert cm.skill_family(["CrossbowAmmoSkill", "ReservesManually"], []) == ("projectiles, chain and fork", "effect")
    assert cm.skill_family(["HasReservation", "Buff"], [])[0] == "auras, buffs and reservation"
    claims = hb.skill_claims()
    assert {k[0] for k in claims["LifeRemnantsPlayer"].values()} == {"modeled_declared"}
    assert {k[0] for e in ("ScavengedPlatingPlayer", "BloodSacrificePlayer") for k in claims[e].values()} == {"partial"}
    assert {k[0] for e in ("MalicePlayer", "GhostDancePlayer", *sb.WITHERING) for k in claims[e].values()} == {"modeled"}
