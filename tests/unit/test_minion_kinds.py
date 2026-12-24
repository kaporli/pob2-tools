"""The minion kinds of #330 that need more than one number of their own: minions that use the player's gems, chosen monsters, beetles, the raven flock, warded casters,
the Clerics and the explosion of Bone Offering. The minion data are the committed client snapshots, the player is the synthetic engine of test_client_score."""
import contextlib
import dataclasses
import json
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(Path(__file__).resolve().parent)]
from test_client_score import bare, build, wear  # noqa: E402
import test_spirit_reservation as tsr  # noqa: E402
from test_minion_score import CHOSEN, DATA, ENEMY, FULL_DATA, FULL_MODEL, LEFT_OUT, MODEL, MONSTERS, REACH, SKILLS, SKILLS_RAW, SUMMONS, SURVEY, make  # noqa: E402

from pob2opt.catalog import minion_skills  # noqa: E402
from pob2opt.combat import minion_effects as me, minion_kinds as mk, minion_mods as mm, offerings  # noqa: E402
from pob2opt.combat.buffs import BuffSkill  # noqa: E402
from pob2opt.combat.deployables import Socketed  # noqa: E402
from pob2opt.combat.minion_reach import Reach  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs, cleric_score as cl, minion_gem_score as mg, minion_score as ms, modes  # noqa: E402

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


def test_a_longer_duration_never_lowers_the_score_with_an_offering():
    for rate in (2.0, 8.0):
        found = [score("RaiseZombiePlayer", ("base_minion_duration_+%", v), enemy=faster(rate), other_skeletons=True, player=build(buffs=(BuffSkill(offerings.PAIN, 10),))).dps_attacked
                 for v in (-50, 0, 50, 100, 300)]
        assert found == sorted(found), (rate, [float(x) for x in found])


def test_only_a_minion_that_wears_items_takes_worn_ones(gems):
    """The client's texts name equipment for two of the seven gem minions."""
    worn = (wear("Weapon 1", "bow1"),)
    for skill in sorted(minion_skills.USERS):
        out = run(skill, scorer=SCORER, sockets=GEM, worn=worn, conditions=frozenset({mm.AILING}))
        refused = out.status == "refused" and "its minion wears nothing the player gives it" in out.reasons[0]
        assert refused == (skill not in mg.WORN), (skill, out.reasons)
    assert run(WARRIORS, worn=worn).status == "refused" and mg.WORN == {"SquireCompanionPlayer", "SummonMercenaryCompanionPlayer"}


def test_the_multipliers_per_socket_and_per_used_skill(monkeypatch):
    """10% per socketed skill, 5% per different skill used in 8 s: two skills of 3 s each come round, two of 5 s do not."""
    monkeypatch.setattr(mg, "refused", lambda *a: "")
    monkeypatch.setattr(mg, "actor", lambda skills, data, summon, variety, level, m, socket, tags, pools, scenario, facts, mores, speed: tuple(mores))

    class Fake:
        minion_skills, skill_dot = dataclasses.replace(SKILLS, users={k: {**u, "added": []} for k, u in SKILLS.users.items()}), None
        seen = []

        class replay:
            required_classes, skill_tags = staticmethod(lambda g: None), staticmethod(lambda g: {"Attack"})
            deploying = staticmethod(lambda *a: contextlib.nullcontext())

        def __init__(self, seconds):
            self.seconds = seconds

        def _score(self, mores, enemy, probe):
            self.seen.append(mores)
            bound = dataclasses.make_dataclass("B", ["cooldown_us", "duration_us"])(0, 10 ** 6 * self.seconds)
            probe.update(ailment_hit=((), 2, 5, None, None), bound=bound)
            return dataclasses.make_dataclass("G", ["status", "damage", "rate", "reasons", "not_covered"])("scored", F(1), F(1, self.seconds), (), None)

    def last(seconds, sockets, stats):
        Fake.seen.clear()
        _, _, notes = mg.hits(Fake(seconds), None, ms.Scenario("SquireCompanionPlayer", 10, sockets=sockets), DATA.skill("SquireCompanionPlayer"), None, 20, mm.read(
            DATA, MODEL, DATA.skill("SquireCompanionPlayer"), []), stats, DATA, ((), ()), lambda spell: 100, {})
        return Fake.seen[-1], notes

    two, stats = (Socketed("a", 1), Socketed("b", 1)), {mg.PER_SOCKET: 10, mg.PER_USED: 5}
    assert last(3, two, stats)[0] == (20, 0, 10) and last(5, two, stats)[0] == (20, 0, 5) and last(3, two[:1], stats)[0] == (10, 0, 5)
    assert last(4, two, stats)[1][0] == "2 different skills are used within 8 seconds" and last(3, two, {})[0] == (0, 0)


# ---- chosen monsters ----------------------------------------------------------------------------------------------------------------

def test_every_monster_a_player_can_choose_has_a_number_or_a_named_reason():
    for skill in (SPECTRE, "SummonBeastPlayer", "SoulCrystalPlayer", "AncestralSpiritsPlayer"):
        s = DATA.skill(skill)
        for v in REACH.possible(s):
            can, got, _ = REACH._monster(v, s)
            assert "damage" not in can - got or me.left_out(REACH.data, REACH.model, v), v


def test_a_chosen_monster_is_scored_and_follows_the_minion_stats():
    monsters = [v for v in REACH.possible(DATA.skill(SPECTRE)) if "damage" in REACH._monster(v, DATA.skill(SPECTRE))[1]]
    assert len(monsters) == 1617
    for v in monsters[::400]:
        plain, more = (score(SPECTRE, *st, variety=v, enemy=bare()).minion_dps for st in ((), (("minion_damage_+%", 100),)))
        assert float(more / plain) == pytest.approx(2, rel=0.05), v


def test_a_monsters_own_conversion_takes_what_the_skill_leaves():
    """The one spectre whose own stats convert physical damage: the converted share is lightning."""
    v = next(x for x in REACH.possible(DATA.skill(SPECTRE)) if x.endswith("/ExcavatorCleaver"))
    share = dict(FULL_DATA.varieties[v].mods)["non_skill_base_physical_damage_%_to_convert_to_lightning"]
    ranges = {t: hi for t, _, hi in score(SPECTRE, variety=v).minion["ranges"]}
    assert ranges["lightning"] / sum(ranges.values()) == pytest.approx(share / 100, abs=0.02)


def hit_with(constants=(), mods=()):
    """The Warrior's hit with more stats of its own on the effect and on the monster."""
    skill = DATA.skill(WARRIORS)
    v = DATA.variety_of(WARRIORS)
    name = me.uses(FULL_DATA, FULL_MODEL, v).default
    e, own = FULL_DATA.effects[name], FULL_DATA.variety(v)
    data = dataclasses.replace(FULL_DATA, effects={**FULL_DATA.effects, name: dataclasses.replace(e, constants=(*e.constants, *constants))},
                               varieties={**FULL_DATA.varieties, v: dataclasses.replace(own, mods=(*own.mods, *mods))})
    return ms.attack(data, FULL_MODEL, v, 60, mm.read(DATA, MODEL, skill, []), ENEMY.enemy, SCORER.rules, skill=skill, facts={}, popups=MODEL["popups"], effect=name)


def test_the_monsters_conversion_acts_on_what_the_effect_leaves():
    """60% to cold by the effect, 50% of the rest to lightning by the monster: 60, 20 and 20 of 100. Added up they would be more than all of it."""
    ranges = {t: hi for t, _, hi in hit_with((("active_skill_base_physical_damage_%_to_convert_to_cold", 60),), (("non_skill_base_physical_damage_%_to_convert_to_lightning", 50),))["ranges"]}
    whole = sum(ranges.values())
    assert [ranges[t] / whole for t in ("cold", "lightning", "physical")] == pytest.approx([0.6, 0.2, 0.2], abs=0.01)


def test_the_multipliers_and_the_critical_bonus_of_an_effect():
    plain, top = hit_with(), lambda constants=(): sum(hi for _, _, hi in hit_with(constants)["ranges"])
    for stat in ms.EFFECT_MORE:
        assert float(top(((stat, 50),)) / top()) == pytest.approx(1.5, rel=0.02), stat
    assert float(top(tuple((stat, 50) for stat in ms.EFFECT_MORE)) / top()) == pytest.approx(2.25, rel=0.02)
    crit = hit_with((("base_critical_strike_multiplier_+", 40),))
    assert crit["crit_multiplier"] - plain["crit_multiplier"] == F(40, 100) == hit_with(mods=(("base_critical_hit_damage_bonus", 40),))["crit_multiplier"] - plain["crit_multiplier"]


def test_a_spell_of_a_chosen_monster_says_what_it_could_be():
    """The client's minion damage over its monster damage of the level: what scaling the spell as a minion's attack would give."""
    s = DATA.skill(SPECTRE)
    casts = next(v for v in REACH.possible(s) if (d := me.uses(FULL_DATA, FULL_MODEL, v).default) and me.is_spell(FULL_MODEL, d))
    strikes = next(v for v in REACH.possible(s) if (u := me.uses(FULL_DATA, FULL_MODEL, v)).default and not any(me.is_spell(FULL_MODEL, e) for e in u.alone))
    out = score(SPECTRE, variety=casts)
    level = out.minion["level"]
    ratio = ms.minions._level_row(DATA, level).minion_damage / SKILLS.monster_damage[level - 1]
    assert ratio > 1 and any(f"its hits are {float(ratio):.2f} times these at this level" in n for n in out.notes)
    assert float(ms.spell_factor(DATA, SKILLS, 38)) == pytest.approx(2.1638, abs=1e-4)  # what PoB 0.26.0 multiplies by (docs/evidence/MINION-SKILLS/parity.json)
    assert not any("times these" in n for n in score(SPECTRE, variety=strikes).notes)
    assert not any("times these" in n for n in score("SummonSkeletalFrostMagesPlayer").notes)  # the player's own summons: their rows are the client's for minions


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


FLOCK = "SummonSpiralingConspiracyPlayer"


def flock(ravens, *stats, **kw):
    return score(FLOCK, *stats, counts={"ravens": ravens}, **kw)


def test_the_raven_flock_deals_damage_over_time_and_more_with_ravens():
    """5% more per raven; without ten of them there is no dive."""
    none, nine = flock(0), flock(9)
    per = dict(FULL_DATA.effects[mk.AURA].constants)[mk.PER_RAVEN]
    assert none.command["most_uses_per_s"] == nine.command["most_uses_per_s"] == 0 and any("no command is used" in n for n in nine.notes)
    assert flock(9, force_command=True).minion_dps == nine.minion_dps
    assert none.minion_dps > 0 and per > 0 and nine.minion_dps == none.minion_dps * F(100 + 9 * per, 100)


def test_the_flock_holds_what_the_client_allows():
    assert SKILLS.flock_limit == 30 and flock(30).minion_dps > flock(29).minion_dps
    assert run(FLOCK, counts={"ravens": -1}).status == "refused"
    for n in (31, 10 ** 6):
        out = run(FLOCK, counts={"ravens": n})
        assert out.status == "refused" and "the flock holds 0 to 30, and no stat raises that" in out.reasons[0], n
    out = score(FLOCK)
    assert out.minion_dps is None and any("the ravens of its flock are not known" in n for n in out.notes)


def test_a_dive_takes_its_ravens_out_of_the_flock():
    """Ten ravens leave at once and join again one by one: 55 raven intervals per dive. The dive is used when it gives more."""
    every = F(dict(DATA.skill(FLOCK).level_stats[9][1])[mk.FLOCK], 1000)
    per = F(dict(FULL_DATA.effects[mk.AURA].constants)[mk.PER_RAVEN], 100)
    area, idle, forced = flock(0).minion_dps, flock(30), flock(30, force_command=True)
    rate = forced.command["uses_per_s"]
    assert rate == 1 / (10 * every) and forced.minion_dps == area * (1 + per * (30 - 55 * every * rate)) + forced.command["per_hit"] * rate
    assert idle.command["uses_per_s"] == 0 and idle.minion_dps == area * (1 + 30 * per) > forced.minion_dps and any("not used: it adds no dps" in n for n in idle.notes)
    sharp = (("minion_critical_strike_chance_+%", 2000), ("minion_critical_strike_multiplier_+", 900))  # the dive only: the area does not crit
    assert flock(30, *sharp).command["uses_per_s"] == rate and flock(30, *sharp).minion_dps > idle.minion_dps
    kills = score(FLOCK, counts={"ravens": 30, mk.POWER: 600}, force_command=True)
    assert kills.command["uses_per_s"] > rate and kills.minion_dps > forced.minion_dps  # they join sooner
    kind = mk.Kind(over_time=F(10), per_raven=F(1), ravens=12, away_s=F(60))
    assert (kind.area(0), kind.area(F(1, 10)), kind.area(1)) == (22, 16, 10)


EYE = "LightlessStalkerEyeSummonPlayer"


def test_the_number_of_foul_eyes_follows_from_the_hits():
    """20% per hit for 10 s, so 3.5 hits a second keep 7; 0.25 more from each Eye double that; 60 Power killed a minute add 75% x 10 s."""
    made = {mk.EYE_ON_HIT: 20, mk.EYE_ON_KILL: 75}
    at = lambda others, own, power, limit=99: mk.eyes(made, 10, limit, F(others), F(own), power)  # noqa: E731
    assert at("7/2", 0, 0) == 7 and at("7/2", "1/4", 0) == 14 and at("7/2", "1/4", 0, 12) == 12 and at("7/2", 0, 60) == F(29, 2)
    assert at("7/2", "4/5", 0, 12) == 12 and at(0, "4/5", 0) == 0  # an Eye that makes more than one in its time: up to the limit
    share = lambda n: F(1, n)  # noqa: E731
    assert mk.between(F(3), share) == F(1, 3) and mk.between(F(5, 2), share) == (2 * F(1, 2) * F(1, 2) + 3 * F(1, 3) * F(1, 2)) / F(5, 2)


def test_the_score_names_where_the_foul_eyes_come_from():
    out, three = score(EYE), score(EYE, count=3)
    stated = dict(DATA.skill(mk.STALKER).constants)
    assert (stated[mk.EYE_ON_HIT], stated[mk.EYE_ON_KILL]) == (20, 75)
    assert out.count == 12 and any("Foul Eyes on average, of 12 at most, on a rare or unique enemy" in n and "If the game does not count the Eyes' own hits" in n for n in out.notes)
    assert out.minion_dps == 4 * three.minion_dps and any("3 Foul Eyes are declared" in n for n in three.notes)
    slow = make()
    slow.minions = dataclasses.replace(DATA, skills={**DATA.skills, mk.STALKER: dataclasses.replace(
        DATA.skill(mk.STALKER), constants=tuple((k, 2 if k == mk.EYE_ON_HIT else v) for k, v in DATA.skill(mk.STALKER).constants))})
    few = score(EYE, scorer=slow)  # 2% instead of 20%: far from the limit
    assert 0 < few.count < 12 and few.minion_dps < out.minion_dps and few.damage_per_summon == pytest.approx(three.damage_per_summon)


TIMED = ("RaiseZombiePlayer", "RagingSpiritsPlayer", "SkyfallPlayer", "AzmerianSwarmPlayer", "UnearthPlayer", "WardboundMinionsPlayer", EYE)


@pytest.mark.parametrize("skill", TIMED)
def test_a_longer_duration_never_lowers_the_score(skill):
    """The player makes the minions again as often as before; a longer duration is no longer wait."""
    for rate in (0.5, 2.0, 8.0):
        found = [score(skill, ("base_minion_duration_+%", v), ("skill_effect_duration_+%", v), enemy=faster(rate)) for v in (-30, -10, 0, 50, 100, 300)]
        attacked = [x.dps_attacked for x in found]
        assert attacked == sorted(attacked), (rate, [float(x) for x in attacked])




def test_a_warded_caster_stops_after_its_casts():
    kind, skill = "WardboundMinionsPlayer", DATA.skill("WardboundMinionsPlayer")
    casts = dict(skill.constants)[mk.CASTS]
    out = score(kind)
    assert out.damage_per_summon == casts * out.minion["per_hit"]
    hit = score(kind, enemy=faster(20.0))  # the dead are replaced when the others are gone, not after the whole duration
    acts = casts * float(hit.minion["attack_s"])
    assert acts < float(hit.duration_s) and 0 < hit.minion["uptime_attacked"] < 1
    assert hit.minion["uptime_attacked"] == pytest.approx(ms.uptime(hit.count, hit.minion["survival"]["seconds"], None, 0.0, acts))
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


def test_the_heal_counts_for_the_share_the_clerics_are_alive(monkeypatch):
    heard, lasts = [], cl.lasts
    monkeypatch.setattr(cl, "lasts", lambda pool, mine, hit, rules, facts, heal, after: heard.append(heal) or lasts(pool, mine, hit, rules, facts, heal, after))
    out = helped(enemy=faster(8.0), count=1)
    full = cl.heal_per_minute(SKILLS, cl.HEAL, out.clerics["level"])
    assert 0 < out.clerics["uptime"] < 1 and float(heard[0]) == pytest.approx(full * out.clerics["uptime"])


def test_the_clerics_get_the_spirit_the_minions_leave():
    s = make()
    s.spirit = {"terms": tsr.SNAP["terms"], "effects": {k: {"name": k, "support": False, "types": ["MultipleReservation"], "levels": {"10": [cost, 100]}, "stats": {}, "constants": {}}
                                                       for k, cost in ((WARRIORS, 50), (cl.CLERICS, 60))}}
    s._buff_raw, s._spirit = lambda b: [], lambda b, d: {"pool": 150, "skills": []}

    def both(warriors, clerics=None):
        return run(WARRIORS, scorer=s, count=warriors, clerics=ms.Scenario(cl.CLERICS, 10, count=clerics, enemy_level=20))
    assert both(1, 1).status == "scored" and not any("Spirit" in n for n in both(1, 1).notes)  # 50 + 60 of 150
    out = both(2, 1)  # 100 + 60
    assert out.status == "refused" and out.reasons[0].endswith("count 1 reserves 60 Spirit and the build has 50 free")
    assert "Clerics: count 1 reserves 60 Spirit and the build has 50 free" in both(2).notes  # nobody declared their count
    alone = run(cl.CLERICS, scorer=s, count=3)
    assert alone.status == "refused" and "3 reserves 180 Spirit and the build has 150 free" in alone.reasons[0]
    s._spirit = lambda b, d: {"pool": 150, "skills": [{"effect": WARRIORS, "reserved": 50}, {"effect": cl.CLERICS, "reserved": 60}]}  # the build has both: counted once
    assert both(1, 1).status == "scored" and both(2, 1).reasons == out.reasons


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


def test_the_shield_explodes_once_per_use():
    """One use per 10 s with three hits a second is one explosion per 10 s; a hit every 20 s is the slower of the two."""
    pool = dataclasses.make_dataclass("P", ["life"])(100)
    pools = lambda rate: (pool, ms.pools(FULL_DATA, DATA.variety_of(WARRIORS), 20, mm.read(DATA, MODEL, DATA.skill(WARRIORS), []), SCORER.rules, MODEL["popups"], facts={"evasion": 0}),  # noqa: E731
                          dataclasses.replace(ENEMY.hit, hit_rate=rate), SCORER.rules, {offerings.THRESHOLD: 0})
    evaded = offerings.incoming.taken_per_hit(pools(1.0)[1], ENEMY.hit, rules=SCORER.rules).evade_chance
    assert offerings.explosions_per_s(*pools(3.0), 10, 100) == pytest.approx(0.1)
    assert offerings.explosions_per_s(*pools(0.05), 10, 100) == pytest.approx(0.05 * (1 - evaded / 100))


@pytest.mark.parametrize("own, blast, more", [(0.0, 0.0, 0.0), (100.0, 100.0, 0.0), (100.0, 60.0, 0.0), (100.0, 130.0, 30.0)])
def test_the_explosion_adds_its_hits_for_the_minions_alive_and_the_stronger_ailment(monkeypatch, own, blast, more):
    """A tenth of an explosion a second, and of its ailment only what is above the minions' own, both for the share of the minions alive."""
    plain = ms._on_enemy
    monkeypatch.setattr(ms, "_on_enemy", lambda sc, en, sn, m, hit, rate: ({"ignite": blast if hit["effect"] == offerings.EXPLOSION else own}, *plain(sc, en, sn, m, hit, rate)[1:]))
    monkeypatch.setattr(offerings, "explosions_per_s", lambda *a: 0.0)
    without = bone()
    monkeypatch.setattr(offerings, "explosions_per_s", lambda *a: 0.1)
    out = bone()
    share = (without.dps_attacked - without.player_dps) / without.minion_dps
    assert 0 < share < 1
    hit = out.offerings["skills"][offerings.BONE]["explosion"]
    assert float(out.dps_attacked - without.dps_attacked) == pytest.approx(float(share) * (0.1 * float(hit) + more), rel=1e-3)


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
                        counts={"corpses_per_minute": 60, "ravens": 10}, force_command=stat == mk.FLOCK)
            found.append((out.minion_dps, out.damage_per_summon))
        assert found[0][0] and found[0] != found[1], skill.id
        seen += 1
    assert seen


def test_which_kinds_a_stat_does_not_count():
    """The explosion has no stun or immobilisation; minions no hit can damage do not come back; one spectre attack is not read as an attack;
    a command without a cooldown is not faster with one."""
    scored, kinds = REACH.of("minion_hit_damage_stun_multiplier_+%")
    assert set(kinds) - set(scored) == {offerings.BONE, *CHOSEN} and offerings.BONE in REACH.of("minion_damage_+%")[0]
    back = REACH.of("minion_resummon_speed_+%")[1]
    assert len(back) == 24 and not any(REACH.undamageable(DATA.skill(k)) for k in back)
    assert SPECTRE in REACH.of("minion_attack_speed_+%")[1] and SPECTRE not in REACH.of("minion_attack_speed_+%")[0]
    ordered = REACH.of("minion_command_skill_cooldown_speed_+%")[1]  # the command of the beetles has no cooldown
    assert "CorpseBeetlesPlayer" not in ordered and set(REACH.of("minion_command_skill_cooldown_speed_+%")[0]) < set(ordered)


def test_a_chosen_monster_counts_when_every_damage_it_has_is_scored():
    """One that deals none is fine. A refused one, a second effect or a spell keeps the kind out, with the number and the reason for each."""
    s = DATA.skill(SPECTRE)
    kinds = {v: REACH.sorts(s, v) for v in REACH.possible(s)}
    whole = next(v for v, x in kinds.items() if x and not any(x["damage"].values()))
    second = next(v for v, x in kinds.items() if me.OTHER in x.get("attack", {}).values())
    casts = next(v for v, x in kinds.items() if set(x.get("spell", {}).values()) == {"a spell, and whether the game scales it as a minion's is not proven"})
    none = next(v for v, x in kinds.items() if not x)

    def of(*varieties, skills=SKILLS):
        class Some:
            own, extend = MONSTERS.own, MONSTERS.extend

            @staticmethod
            def choices(skill):
                return varieties if skill.id == SPECTRE else MONSTERS.choices(skill)
        return Reach(DATA, SUMMONS, MODEL, Some(), LEFT_OUT, skills, SURVEY)
    damage, life = "minion_damage_+%", "spectre_maximum_life_+%"
    assert SPECTRE in of(whole, none).of(damage)[0] and of(whole, none).status(life)[0] == "modeled_declared"
    assert SPECTRE in of(whole).of("minion_attack_speed_+%")[0]
    for other in (second, casts):
        kind = of(whole, other)
        assert SPECTRE not in kind.of(damage)[0] and "the damage scored for 1 of 2 monsters the player can choose" in kind.reason((), (SPECTRE,), sort="damage"), other
        assert of(whole, other).status(life)[0] == "modeled_declared", other  # a monster with a scored damage lives longer with it
    assert "the spells scored for 0 of 1 monsters" in of(whole, casts).reason((), (SPECTRE,), sort="spell")
    # one without a number (here: a caster whose animation has no length) keeps the kind out of every stat; the client's own data leave none
    unread = dataclasses.replace(SKILLS, animations=dict.fromkeys(SKILLS.animations))
    refused = next(v for v in kinds if v.endswith("/EssenceSkeletonCasterFire"))
    assert of(whole, refused).status(life)[0] == "modeled_declared" and of(whole, refused, skills=unread).status(life)[0] == "partial"
    assert REACH.monsters_scored(s)[0] == REACH.monsters_scored(s)[1]


@pytest.mark.parametrize("stat, kind, values", [
    ("base_minion_duration_+%", "WardboundMinionsPlayer", (49, 147)), ("minions_chance_to_poison_on_hit_%", "RavenousSwarmPlayer", (60, 180)),
    ("minion_cast_speed_+%", "SummonSandDjinnPlayer", (50, 150)), ("minion_attack_speed_+%", "SupportingFirePlayer", (15, 45)), ("minion_attack_speed_+%", FLOCK, (15, 45))])
def test_a_stat_that_cannot_change_a_number_is_not_counted(stat, kind, values):
    """The kind is neither scored nor missing for it, with the reason, and the score agrees."""
    assert kind in REACH.held_kinds(stat) and kind not in REACH.of(stat)[1] and kind in REACH.of("minion_damage_+%")[0]
    kw = {"counts": {"ravens": 20}, "force_command": True} if kind == FLOCK else {}
    plain = score(kind, **kw)
    for v in values:
        assert score(kind, (stat, v), **kw).dps == plain.dps, v


def test_a_kind_with_a_command_without_a_cooldown_is_faster_with_one():
    assert "SummonFireDjinnPlayer" not in REACH.held_kinds("minion_cast_speed_+%") and "SummonFireDjinnPlayer" in REACH.of("minion_cast_speed_+%")[0]
    assert "WolfPackPlayer" not in REACH.held_kinds("base_minion_duration_+%")
    kind, free = "SummonSandDjinnPlayer", reach()
    (first, *_) = free._commanded(DATA.skill(kind), DATA.variety_of(kind))
    free.model = {**free.model, "timing": {**free.model["timing"], first: {**free.model["timing"][first], "cooldown_ms": 0}}}
    assert kind not in free.held_kinds("minion_cast_speed_+%")


def test_a_cast_speed_quotes_the_spells():
    status, why = REACH.status("minion_cast_speed_+%")
    assert status == "partial" and "the spells scored for 3 of" in why and "the damage scored" not in why
    assert "the cooldowns scored for 0 of" in REACH.status("minion_cooldown_recovery_+%")[1]


def test_the_survey_and_the_claims_count_the_same_monsters():
    for skill in (SPECTRE, "SummonBeastPlayer", "SoulCrystalPlayer", "AncestralSpiritsPlayer"):
        assert SURVEY["monsters"][skill]["scored"] == REACH.monsters_scored(DATA.skill(skill))[0], skill


def test_a_further_effect_of_a_chosen_monster_is_named():
    """Two effects without a cooldown: the first is used all the time, the other is named, not dropped in silence."""
    v = next(v for v in REACH.possible(DATA.skill(SPECTRE)) if any(me.OTHER in x for x in me.left_out(REACH.data, REACH.model, v)))
    assert any(me.OTHER in n for n in score(SPECTRE, variety=v).notes)
