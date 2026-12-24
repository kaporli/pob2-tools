"""The minion kinds of #330 that need more than one number of their own: minions that use the player's gems, chosen monsters, beetles, the raven flock, warded casters,
the Clerics and the explosion of Bone Offering. The minion data are the committed client snapshots, the player is the synthetic engine of test_client_score."""
import dataclasses
import json
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(Path(__file__).resolve().parent)]
from test_client_score import bare, build, wear  # noqa: E402
from test_minion_score import DATA, ENEMY, FULL_DATA, FULL_MODEL, LEFT_OUT, MODEL, MONSTERS, REACH, SKILLS, SKILLS_RAW, SUMMONS, SURVEY, make  # noqa: E402

from pob2opt.catalog import minion_skills  # noqa: E402
from pob2opt.combat import minion_effects as me, minion_kinds as mk, minion_mods as mm, offerings  # noqa: E402
from pob2opt.combat.buffs import BuffSkill  # noqa: E402
from pob2opt.combat.deployables import Socketed  # noqa: E402
from pob2opt.combat.minion_reach import Reach  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import cleric_score as cl, minion_gem_score as mg, minion_score as ms, modes  # noqa: E402

SCORER = make()
WARRIORS, SPECTRE = "SummonSkeletalWarriorsPlayer", "SummonSpectrePlayer"
GEM = (Socketed("fire", 1),)  # the synthetic engine's only hit, an attack
OPEN = dataclasses.replace(SKILLS, users={k: {**u, "allowed": [], "excluded": [], "weapons": []} for k, u in SKILLS.users.items()})  # every minion takes every gem


def run(skill, *stats, enemy=ENEMY, scorer=SCORER, player=None, **kw):
    kw.setdefault("enemy_level", 20)
    return scorer.score_minions(player or build(), enemy, ms.Scenario(skill, 10, stats=tuple(("d", k, v) for k, v in stats), **kw))


def score(skill, *stats, **kw):
    out = run(skill, *stats, **kw)
    assert out.status == "scored", out.reasons
    return out


def faster(rate, enemy=ENEMY):
    return dataclasses.replace(enemy, hit=dataclasses.replace(enemy.hit, hit_rate=rate))


# ---- snapshot ---------------------------------------------------------------------------------------------------------------------

def test_the_snapshot_is_the_pinned_one_and_a_stale_one_is_refused():
    assert content_hash(SKILLS_RAW) == modes.HASHES["minion_skills"]
    with pytest.raises(ValueError, match="stale"):
        minion_skills.load({**SKILLS_RAW, "heals": {}}, modes.HASHES["minion_skills"])


def test_what_the_scorer_had_already_wins():
    """The chosen monsters add effects; those of the player summoned varieties keep their list and their timing."""
    for skill in ("RaiseZombiePlayer", "SummonFireDjinnPlayer"):
        v = DATA.variety_of(skill)
        assert FULL_DATA.variety(v).effects == DATA.variety(v).effects
        assert all(FULL_MODEL["timing"][e] == MODEL["timing"][e] for e in DATA.variety(v).effects if e in MODEL["timing"])


# ---- minions that use the player's gems ---------------------------------------------------------------------------------------------

@pytest.fixture
def gems():
    s = make()
    s.minion_skills = OPEN
    return lambda skill, *stats, **kw: score(skill, *stats, scorer=s, sockets=GEM, enemy=bare(), **kw)


@pytest.mark.parametrize("skill", ["DemonMagusPlayer", "DeadRingerPlayer", "SpiritVesselPlayer", "ChayulaClonePlayer"])
def test_a_gem_minion_deals_the_damage_of_the_gem(gems, skill):
    plain = gems(skill)
    assert plain.minion["effect"] == "fire" and plain.minion_dps > 0
    stated = dict(DATA.skill(skill).constants).get(mg.PER_SOCKET, 0)
    own = 100 + dict(FULL_DATA.variety(REACH.possible(DATA.skill(skill))[0]).mods).get("attack_speed_+%", 0)
    for stat, value, times in (("minion_damage_+%", 50, F(3, 2)), ("minion_attack_speed_+%", 25, F(own + 25, own))):
        assert float(gems(skill, (stat, value)).minion_dps / plain.minion_dps) == pytest.approx(float(times), rel=0.03), stat
    assert gems(skill, ("minion_critical_strike_chance_+%", 100)).minion_dps > plain.minion_dps
    if stated:  # the client's multiplier per socketed skill
        s = make()
        s.minion_skills = OPEN
        s.minions = dataclasses.replace(DATA, skills={**DATA.skills, skill: dataclasses.replace(
            DATA.skill(skill), constants=tuple(x for x in DATA.skill(skill).constants if x[0] != mg.PER_SOCKET))})
        without = score(skill, scorer=s, sockets=GEM, enemy=bare())
        assert float(plain.minion_dps / without.minion_dps) == pytest.approx(1 + stated / 100, rel=0.03)


def test_the_players_own_damage_does_not_reach_the_gem_of_the_minion(gems):
    """Increases of the player are not the minion's: only stats that name minions or allies count."""
    assert gems("DemonMagusPlayer", ("damage_+%", 500), ("attack_speed_+%", 50)).minion_dps == gems("DemonMagusPlayer").minion_dps


def test_what_the_client_does_not_let_a_minion_use_is_named():
    assert any("declare Scenario.sockets" in n for n in score("HydraPlayer").notes)
    out = score("HydraPlayer", sockets=GEM, conditions=frozenset({mm.AILING}))
    assert out.minion_dps is None and any("HydraPlayer does not take fire" in n for n in out.notes)
    assert "it takes skills for" in mg.refused(SKILLS, "ChayulaClonePlayer", "x", {"Attack", "Melee", "QuarterstaffSkill"}, frozenset({"Bow"})) \
        or "do not admit" in mg.refused(SKILLS, "ChayulaClonePlayer", "x", {"Attack", "Melee"}, frozenset({"Bow"}))
    assert mg.refused(SKILLS, "DemonMagusPlayer", "x", ()) == "x is not a skill in the client"


def test_a_hydra_needs_an_enemy_with_an_ailment():
    s = make()
    s.minion_skills = OPEN
    out = score("HydraPlayer", scorer=s, sockets=GEM)
    assert out.minion_dps is None and any(mm.AILING in n for n in out.notes)


# ---- chosen monsters ----------------------------------------------------------------------------------------------------------------

def test_every_monster_a_player_can_choose_has_a_number_or_a_named_reason():
    for skill in (SPECTRE, "SummonBeastPlayer", "SoulCrystalPlayer", "AncestralSpiritsPlayer"):
        s = DATA.skill(skill)
        for v in REACH.possible(s):
            can, got, _ = REACH._monster(v, s)
            assert "damage" not in can - got or me.left_out(REACH.data, REACH.model, v), v


def test_a_chosen_monster_is_scored_and_follows_the_minion_stats():
    monsters = [v for v in REACH.possible(DATA.skill(SPECTRE)) if "damage" in REACH._monster(v, DATA.skill(SPECTRE))[1]]
    assert len(monsters) == 1582
    for v in monsters[::400]:
        plain, more = (score(SPECTRE, *st, variety=v, enemy=bare()).minion_dps for st in ((), (("minion_damage_+%", 100),)))
        assert float(more / plain) == pytest.approx(2, rel=0.05), v


def test_a_monsters_own_conversion_takes_what_the_skill_leaves():
    """The one spectre whose own stats convert physical damage: the converted share is lightning."""
    v = next(x for x in REACH.possible(DATA.skill(SPECTRE)) if x.endswith("/ExcavatorCleaver"))
    share = dict(FULL_DATA.varieties[v].mods)["non_skill_base_physical_damage_%_to_convert_to_lightning"]
    ranges = {t: hi for t, _, hi in score(SPECTRE, variety=v).minion["ranges"]}
    assert ranges["lightning"] / sum(ranges.values()) == pytest.approx(share / 100, abs=0.02)


# ---- kinds that go off, dive or stop ------------------------------------------------------------------------------------------------

def test_a_beetle_goes_off_once_per_interval():
    """The client's interval, shortened by the player's cooldown recovery; the limit of beetles changes nothing."""
    plain = score("BeetleSwarmPlayer")
    ms_ = dict(DATA.skill("BeetleSwarmPlayer").level_stats[9][1])[mk.INTERVAL]
    assert plain.minion_dps == plain.minion["steady_effects"][0]["per_hit"] * F(1000, ms_)
    assert score("BeetleSwarmPlayer", ("base_cooldown_speed_+%", 100)).minion_dps == 2 * plain.minion_dps
    assert score("BeetleSwarmPlayer", ("minion_attack_speed_+%", 100)).minion_dps == plain.minion_dps
    assert score("BeetleSwarmPlayer", count=2).minion_dps == plain.minion_dps


def test_corpse_beetles_need_corpses():
    assert score("CorpseBeetlesPlayer").minion_dps is None
    few, many, most = (score("CorpseBeetlesPlayer", counts={"corpses_per_minute": n}).minion_dps for n in (6, 12, 6000))
    assert many == 2 * few and many < most == score("CorpseBeetlesPlayer", counts={"corpses_per_minute": 60000}).minion_dps
    ms_ = dict(DATA.skill("CorpseBeetlesPlayer").level_stats[9][1])[mk.INTERVAL]
    assert score("CorpseBeetlesPlayer", counts={"corpses_per_minute": 6000}).command["uses_per_s"] <= F(1000, ms_)  # one beetle per interval


def test_the_raven_flock_deals_damage_over_time_and_more_with_ravens():
    flock = "SummonSpiralingConspiracyPlayer"
    none, ten = (score(flock, counts={"ravens": n}) for n in (0, 10))
    per = dict(FULL_DATA.effects[mk.AURA].constants)[mk.PER_RAVEN]
    area = none.minion_dps - none.command["per_hit"] * none.command["uses_per_s"]
    assert area > 0 and per > 0 and ten.minion_dps - none.minion_dps == area * F(10 * per, 100)


def test_a_warded_caster_stops_after_its_casts():
    kind, skill = "WardboundMinionsPlayer", DATA.skill("WardboundMinionsPlayer")
    casts = dict(skill.constants)[mk.CASTS]
    out = score(kind)
    assert out.damage_per_summon == casts * out.minion["per_hit"]
    s = make()
    s.minions = dataclasses.replace(DATA, skills={**DATA.skills, kind: dataclasses.replace(
        skill, constants=tuple((k, 2 * v if k == mk.CASTS else v) for k, v in skill.constants))})
    assert score(kind, scorer=s).damage_per_summon == 2 * out.damage_per_summon


def test_minions_that_take_no_damage_act_all_the_time():
    """The client's skill type or a stat of the monster: no enemy hit and no survival stat changes their share."""
    for skill in ("RavenousSwarmPlayer", "LightlessStalkerPlayer", "SupportingFirePlayer"):
        out = score(skill, enemy=faster(500.0))
        assert out.minion["uptime_attacked"] == 1 and REACH.undamageable(DATA.skill(skill)), skill
        assert skill not in REACH.of("minion_maximum_life_+%")[1]
    assert score("RaiseZombiePlayer", enemy=faster(500.0)).minion["uptime_attacked"] < 1 and not REACH.undamageable(DATA.skill("RaiseZombiePlayer"))


# ---- Clerics ------------------------------------------------------------------------------------------------------------------------

def helped(*stats, skill=WARRIORS, enemy=faster(3.0), count=None, **kw):
    return score(skill, enemy=enemy, clerics=ms.Scenario(cl.CLERICS, 10, count=count, enemy_level=20, stats=tuple(("d", k, v) for k, v in stats)), **kw)


def test_a_cleric_helps_only_while_the_enemy_attacks():
    alone, out = score(WARRIORS, enemy=faster(3.0)), helped()
    assert out.dps == alone.dps and out.dps_attacked > alone.dps_attacked == out.clerics["dps_attacked_without"]
    assert alone.clerics is None and "clerics" not in alone.as_dict() and score(cl.CLERICS).minion_dps == 0


def test_the_heal_is_the_row_of_the_clerics_level():
    rows = SKILLS.heals[cl.HEAL]
    assert cl.heal_per_minute(SKILLS, cl.HEAL, 0) == rows[0][1] and cl.heal_per_minute(SKILLS, cl.HEAL, 1000) == rows[-1][1]
    low, high = sorted(rows)[:2]
    assert cl.heal_per_minute(SKILLS, cl.HEAL, high[0]) == high[1] and cl.heal_per_minute(SKILLS, cl.HEAL, high[0] - 1) == low[1]


@pytest.mark.parametrize("stat", ["minion_cast_speed_+%", "minion_cooldown_recovery_+%", "minion_maximum_life_+%", "minion_resummon_speed_+%", "minion_skill_gem_level_+"])
def test_more_of_what_helps_a_cleric_never_lowers_the_score(stat):
    for rate in (0.5, 1.0, 3.0, 8.0):
        found = [helped((stat, v), enemy=faster(rate)).dps_attacked for v in ((1, 2, 5) if stat.endswith("+") else (5, 20, 60, 150))]
        assert found == sorted(found) and found[0] >= helped(enemy=faster(rate)).dps_attacked, rate


def test_a_cleric_revives_skeletons_only():
    zombies = helped(skill="RaiseZombiePlayer")
    assert zombies.clerics["revives_per_s"] == 0 and helped().clerics["revives_per_s"] > 0
    assert any("take no damage" in n for n in helped(skill="RavenousSwarmPlayer").notes)


def test_the_share_alive_with_revives():
    """One minion lasts 4 s and is gone for 8: a third. Every death undone at once: always there; after 1 s of 4: three quarters."""
    at = lambda revives, cast: cl.alive(1, 4.0, 8.0, 0.0, None, revives, cast)  # noqa: E731
    assert at(0, 0) == pytest.approx(ms.uptime(1, 4.0, 8.0, 0.0, None)) and at(1, 0) == pytest.approx(1) and at(1, 1) == pytest.approx(0.75)
    assert cl.alive(1, None, 8.0, 0.0, None, 0, 1) == 1
    found = [at(x / 50, 3.0) for x in range(30)]
    assert found == sorted(found)


def test_what_the_clerics_cannot_be_combined_with():
    assert run(cl.CLERICS, clerics=ms.Scenario(cl.CLERICS, 10)).status == "refused"
    assert run(WARRIORS, clerics=ms.Scenario(WARRIORS, 10)).status == "refused"
    assert run(WARRIORS, clerics=ms.Scenario(cl.CLERICS, 10), player=build(buffs=(BuffSkill(offerings.BONE, 10),))).status == "refused"


# ---- the explosion of Bone Offering -------------------------------------------------------------------------------------------------

def bone(*stats, enemy=faster(3.0), **kw):
    return score(WARRIORS, *stats, enemy=enemy, force_offerings=True, player=build(buffs=(BuffSkill(offerings.BONE, 10),)), **kw)


def test_bone_offering_explodes_with_the_spikes_own_damage():
    out = bone()
    hit = out.offerings["skills"][offerings.BONE]["explosion"]
    assert hit > 0
    assert bone(("minion_damage_+%", 50)).offerings["skills"][offerings.BONE]["explosion"] > hit
    assert bone(("damage_+%", 50)).offerings["skills"][offerings.BONE]["explosion"] == hit


def test_the_explosion_needs_a_hit_on_the_shield():
    """It adds nothing to the dps without the enemy's hits, whatever their rate."""
    out, quiet = bone(), bone(enemy=faster(0.001))
    assert out.dps == quiet.dps and out.offerings["skills"][offerings.BONE]["explosion"] == quiet.offerings["skills"][offerings.BONE]["explosion"]


def test_the_spike_has_the_players_resistances_when_a_stat_says_so():
    """minion_resistances_equal_yours: the player's -60% make the spike of an offering fall sooner."""
    light = dataclasses.replace(ENEMY, hit=dataclasses.replace(ENEMY.hit, damage=tuple((t, x / 20) for t, x in ENEMY.hit.damage), hit_rate=20.0))

    def stands(offering, *stats):
        out = score(WARRIORS, *stats, enemy=light, offerings_hit=True, player=build(buffs=(BuffSkill(offering, 10),)))
        return out.offerings["skills"][offering]["spike_dies_after_s"]
    for offering in (offerings.PAIN, offerings.BONE):
        assert stands(offering, ("minion_resistances_equal_yours", 1)) < stands(offering), offering


# ---- which kinds a stat is scored for -----------------------------------------------------------------------------------------------

def reach(survey=SURVEY, skills=SKILLS):
    return Reach(DATA, SUMMONS, MODEL, MONSTERS, LEFT_OUT, skills, survey)


def test_the_claims_of_gem_minions_follow_the_survey():
    """Damage counts once a gem is scored, a speed once every gem of that sort is."""
    kind = "SpiritVesselPlayer"
    assert kind in REACH.of("minion_damage_+%")[0] and kind not in REACH.of("minion_attack_speed_+%")[0]
    text = json.dumps(SURVEY)
    full, none = json.loads(text), json.loads(text)
    for x in full["gems"][kind]["kinds"].values():
        x["scored"] = x["admitted"]
    for x in none["gems"][kind]["kinds"].values():
        x["scored"] = 0
    assert kind in reach(full).of("minion_attack_speed_+%")[0]
    assert kind not in reach(none).of("minion_damage_+%")[0] and reach(none).status("minion_damage_+%")[0] == "partial"


def test_the_stats_of_single_kinds_are_claimed_where_they_are_read():
    for skill, stat, want in (("BeetleSwarmPlayer", mk.INTERVAL, "modeled"), ("RavenousSwarmPlayer", mk.INTERVAL, "partial"), ("WardboundMinionsPlayer", mk.CASTS, "modeled"),
                              ("DeadRingerPlayer", mg.CAST_SPEED, "modeled_declared"), ("SquireCompanionPlayer", mg.PER_USED, "modeled_declared")):
        assert REACH.skill_status(skill, stat)[0] == want, (skill, stat)


@pytest.mark.parametrize("stat", [s for s in mm.KIND_STATS if s != mg.CAST_SPEED])  # that one needs a spell: scripts/check_minion_moves.py
def test_a_stat_of_a_single_kind_changes_its_number(stat):
    """Every kind whose claim says so, with the stat doubled in the summon skill."""
    seen = 0
    for skill in REACH.kinds:
        rows = (*skill.constants, *(x for _, r in skill.level_stats for x in r))
        if stat not in dict(rows) or REACH.skill_status(skill.id, stat)[0] not in ("modeled", "modeled_declared"):
            continue
        change = lambda rs: tuple((k, 2 * v if k == stat else v) for k, v in rs)  # noqa: E731
        more, found = dataclasses.replace(skill, constants=change(skill.constants), level_stats=tuple((n, change(r)) for n, r in skill.level_stats)), []
        for kind in (skill, more):
            s = make()
            s.minion_skills, s.minions = OPEN, dataclasses.replace(DATA, skills={**DATA.skills, skill.id: kind})
            worn = (wear("Weapon 1", "bow1"),) if skill.id in mg.WORN else ()
            out = score(skill.id, scorer=s, sockets=GEM if skill.id in minion_skills.USERS else (), worn=worn, enemy=bare(), conditions=frozenset({mm.AILING}),
                        counts={"corpses_per_minute": 60, "ravens": 5})
            found.append((out.minion_dps, out.damage_per_summon))
        assert found[0][0] and found[0] != found[1], skill.id
        seen += 1
    assert seen


def test_which_kinds_a_stat_does_not_count():
    """The explosion has no stun or immobilisation; minions no hit can damage do not come back; one spectre attack is not read as an attack;
    a command without a cooldown is not faster with one."""
    scored, kinds = REACH.of("minion_hit_damage_stun_multiplier_+%")
    assert set(kinds) - set(scored) == {offerings.BONE} and offerings.BONE in REACH.of("minion_damage_+%")[0]
    back = REACH.of("minion_resummon_speed_+%")[1]
    assert len(back) == 24 and not any(REACH.undamageable(DATA.skill(k)) for k in back)
    assert SPECTRE in REACH.of("minion_attack_speed_+%")[1] and SPECTRE not in REACH.of("minion_attack_speed_+%")[0]
    ordered = REACH.of("minion_command_skill_cooldown_speed_+%")[1]  # the command of the beetles has no cooldown
    assert "CorpseBeetlesPlayer" not in ordered and set(REACH.of("minion_command_skill_cooldown_speed_+%")[0]) < set(ordered)


def test_the_survey_and_the_claims_count_the_same_monsters():
    for skill in (SPECTRE, "SummonBeastPlayer", "SoulCrystalPlayer", "AncestralSpiritsPlayer"):
        assert SURVEY["monsters"][skill]["scored"] == REACH.monsters_scored(DATA.skill(skill))[0], skill


def test_a_further_effect_of_a_chosen_monster_is_named():
    """Two effects without a cooldown: the first is used all the time, the other is named, not dropped in silence."""
    v = next(v for v in REACH.possible(DATA.skill(SPECTRE)) if any(me.OTHER in x for x in me.left_out(REACH.data, REACH.model, v)))
    assert any(me.OTHER in n for n in score(SPECTRE, variety=v).notes)
