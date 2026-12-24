"""The minions' own spells, cooldown attacks and commands (#330). Each new kind is checked against a hand calculation from the client's
numbers for a level 20 minion (gem level 10): 50 base damage, exponential spell damage, 33 ms ticks."""
import dataclasses
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(Path(__file__).resolve().parent)]
from test_minion_score import DATA, ENEMY, FULL_DATA, FULL_MODEL, MODEL, REACH, SCORER, build  # noqa: E402

from pob2opt.catalog import minion_effects as ce  # noqa: E402
from pob2opt.combat import minion_effects as me, minion_mods as mm, offerings  # noqa: E402
from pob2opt.evaluation import cleric_score, minion_score as ms  # noqa: E402

FIRE = ("CommandFireDjinnLivingBombPlayer", "CommandFireDjinnFireRunesPlayer", "CommandFireDjinnMeteorPlayer", "CommandFireDjinnMassFusillade")


def run(skill, *stats, **kw):
    kw.setdefault("count", 1)
    return SCORER.score_minions(build(), ENEMY, ms.Scenario(skill, 10, stats=tuple(("d", k, v) for k, v in stats), **kw))


def score(skill, *stats, **kw):
    out = run(skill, *stats, **kw)
    assert out.status == "scored", out.reasons
    return out


def tick(ms_):
    return F(-(-ms_ // 33) * 33, 1000)


# ---- base damage of a spell -----------------------------------------------------------------------------------------------------

def by_hand(value, effectiveness, growth, level=20):
    return round(value * 3.885209 * effectiveness * (1 + 0.25 * (level - 1)) * (1 + growth) ** (level - 1))


@pytest.mark.parametrize("effect, level, want", [
    ("ArcSkeletonMageMinion", 1, (1, 9)), ("ArcSkeletonMageMinion", 20, (5, 103)), ("ArcSkeletonMageMinion", 60, (66, 1260)),
    ("FrostBoltSkeletonMageMinion", 1, (3, 5)), ("MeteorFireDjinn", 1, (8, 13)), ("ChilledGroundBurstWaterDjinn", 1, (44, 66))])
def test_the_base_damage_is_the_one_the_client_tables_show(effect, level, want):
    """The client's own resolved values of the rows of these levels."""
    (hit,), _ = tuple(ce.spell_base(MODEL, effect, level)[0].values()), None
    assert hit == want


def test_a_spell_below_one_deals_one_and_an_attack_has_no_spell_base():
    low = {"effects": {**MODEL["effects"], "spells": {"x": {"effectiveness": ["1/100", "1/4", "0"], "rows": [
        {"level": 5, "crit": 700, "damage": {"fire": {"min": "4/5", "max": "6/5"}}}]}}}}
    assert ce.spell_base(low, "x", 1) == ({"fire": (1, 1)}, 7)  # below the first row the first row counts
    assert ce.spell_base(MODEL, "MinionMelee", 20) is None


# ---- a hand calculation per kind: 50 x the monster's percent, minus and plus its spread, times the effect's percent ---------------

@pytest.mark.parametrize("skill, effect, ranges, seconds, crit", [
    # 84% of 50 is 42, spread 30%: 30 to 54, the swarm's attack is 75% of it. RavenousSwarm 100%, 0.7 s
    ("AzmerianSwarmPlayer", "AzmerianSwarmAttack", {"physical": (23, 41)}, F(970874, 10 ** 6), 5),
    ("RavenousSwarmPlayer", "RavenousSwarmAttack", {"physical": (30, 54)}, F(7, 10), 5),
    # 150% is 75, spread 20%: 60 to 90, times 300%, 70% of it chaos
    ("SummonMistRavenPlayer", "MistRavenDriveByAttack", {"physical": (54, 81), "chaos": (126, 189)}, F(1), 5),
    ("VerisiumManifestationPlayer", "MPAKalguuranManifestation", {"physical": (42, 63)}, F(1), 5),  # 35, 28 to 42, times 150%
    ("SummonAzmerianWolfPlayer", "MeleeAtAnimationSpeedWolfPackleader", {"physical": (243, 363)}, F(1), 5),  # 121, 97 to 145, times 250%
    ("SummonSkeletalStormMagesPlayer", "ArcSkeletonMageMinion", {"lightning": (by_hand(0.1, 1.2, 0.038), by_hand(1.9, 1.2, 0.038))}, F(5, 4), 9),
    ("SummonSkeletalFrostMagesPlayer", "FrostBoltSkeletonMageMinion", {"cold": (by_hand(0.8, 1.05, 0.0345), by_hand(1.2, 1.05, 0.0345))}, F(5, 4), 11)])
def test_what_a_kind_does_all_the_time(skill, effect, ranges, seconds, crit):
    out = score(skill)
    m = out.minion
    if skill == "AzmerianSwarmPlayer":  # 3 attack speed from the build's own dexterity
        assert m["attack_s"] == pytest.approx(F(1), rel=0.05)
    else:
        assert m["attack_s"] == seconds
    assert m["effect"] == effect and {t: (a, b) for t, a, b in m["ranges"]} == ranges and m["crit_pct"] == crit
    if "own_effects" not in m and skill != "RavenousSwarmPlayer":  # that one poisons
        assert out.minion_dps == m["per_hit"] / m["attack_s"]


@pytest.mark.parametrize("skill, commands, effect, ranges, use, cooldown", [
    ("SupportingFirePlayer", (), "DeathFromAboveDaemonMinion", None, F(1), 10000),
    ("SummonSandDjinnPlayer", (), "KnifeThrowSandDjinn", {"physical": (0.8, 1.2, 1.79, 0.038)}, F(4, 5), None),
    ("SummonFireDjinnPlayer", (), "LivingBombFireDjinn", {"fire": (0.8, 1.2, 2.63, 0.038)}, F(3, 5), None),
    ("SummonWaterDjinnPlayer", ("CommandWaterDjinnGroundBurstPlayer",), "ChilledGroundBurstWaterDjinn", {"cold": (0.8, 1.2, 14.25, 0.0415)}, F(6, 5), 5000),
    ("SummonSkeletalStormMagesPlayer", ("CommandSkeletalStormMagePlayer",), "DeathStormSkeletonStormMageMinion",
     {"lightning": (0.3, 1.7, 9, 0.0415)}, F(2), 5000)])
def test_what_a_kind_does_on_command(skill, commands, effect, ranges, use, cooldown):
    out = score(skill, commands=commands)
    c = out.command
    assert c["effect"] == effect and c["use_s"] == use and 0 < c["uses_per_s"] <= c["most_uses_per_s"]
    if cooldown:  # one stored use comes back on a server tick
        assert c["cooldown_s"] == tick(cooldown) and c["most_uses_per_s"] == 1 / tick(cooldown)
    if ranges:
        ((kind, (lo, hi, eff, growth)),) = ranges.items()
        got, crit = ce.spell_base(MODEL, effect, 20)
        assert got == {kind: (by_hand(lo, eff, growth), by_hand(hi, eff, growth))}
        if kind != "physical":
            assert c["per_hit"] == F(sum(got[kind]), 2) * (1 + F(crit, 100))  # a critical hit deals twice the damage; no resistance
    assert not commands or c["dps_gain"] > 0


@pytest.mark.parametrize("skill, effect, ranges", [
    # 67% of 50 is 33, spread 20%: 27 to 39, times 763% is 206.01 to 297.57
    ("SupportingFirePlayer", "DeathFromAboveDaemonMinion", {"physical": (206, 298)}),
    # 140% is 70, 56 to 84, times 450% is 252 to 378, 60% of it fire
    ("SummonFireDjinnPlayer", "FlameSliceFireDjinn", {"physical": (101, 151), "fire": (151, 227)}),
    # 60 to 90 times 1000%, 70% of it chaos
    ("SummonMistRavenPlayer", "MistRavenCommandDiveBomb", {"physical": (180, 270), "chaos": (420, 630)}),
    # 240% is 120, spread 30%: 84 to 156, times 180% is 151.2 to 280.8
    ("SummonSkeletalBrutesPlayer", "BoneshatterBruteMinion", {"physical": (151, 281)}),
    # 97 to 145 times 700%
    ("SummonAzmerianWolfPlayer", "WolfPackleaderDashAttack", {"physical": (679, 1015)})])
def test_the_hit_of_a_weapon_effect(skill, effect, ranges):
    s = DATA.skill(skill)
    hit = ms.attack(FULL_DATA, FULL_MODEL, DATA.variety_of(skill), 20, mm.read(DATA, MODEL, s, []), ENEMY.enemy, SCORER.rules, skill=s, facts={},
                    popups=MODEL["popups"], effect=effect)
    assert {t: (a, b) for t, a, b in hit["ranges"]} == ranges


def test_the_fire_djinn_strikes_with_the_player_and_its_bombs_go_off():
    """Three bombs may lie for 3 s each: one a second, 0.6 s each. The slash (450% of 50 x 140%, 60% as fire) takes 1.733 s of what is left."""
    out = score("SummonFireDjinnPlayer")
    (slash,) = out.minion["own_effects"]
    assert out.command["most_uses_per_s"] == 1 and out.command["uses_per_s"] == 1
    assert slash["effect"] == "FlameSliceFireDjinn" and slash["use_s"] == F(1733, 1000) and slash["uses_per_s"] == F(400, 1733) < 1 / tick(4000)
    assert out.minion_dps == out.command["per_hit"] + slash["per_hit"] * F(400, 1733)
    assert not any("lower bound" in n for n in out.notes)  # the client's own length of the animation


def test_the_slash_gets_the_time_the_commands_leave():
    """Forced commands fill the djinn's second: no slash. With time left it is used with the player's skill, 2/s, in the 60% the bombs leave."""
    full = score("SummonFireDjinnPlayer", commands=FIRE, force_command=True)
    assert sum(u["uses_per_s"] * u["use_s"] for u in full.command["uses"]) == 1 and "own_effects" not in full.minion
    fast = score("SummonFireDjinnPlayer", ("minion_cooldown_recovery_+%", 2000), ("minion_attack_speed_+%", 2000), commands=FIRE[:1],
                 force_command=True)
    assert SCORER._score(build(), ENEMY, {}).rate == 2 and fast.command["player_share"] == F(2, 5)
    assert fast.minion["own_effects"][0]["uses_per_s"] == 2 * F(3, 5)


# ---- attacks of its own with a cooldown ------------------------------------------------------------------------------------------

def test_a_cooldown_attack_is_used_once_per_cooldown_when_it_helps():
    out = score("SummonSkeletalBrutesPlayer")
    (own,) = out.minion["own_effects"]
    assert own["effect"] == "BoneshatterBruteMinion" and own["uses_per_s"] == 1 / tick(4000)
    per_s = out.minion_dps  # 180% of the hit in 1.75 / 1.2 s, the rest of the time the basic attack
    share = own["uses_per_s"] * F(1458334, 10 ** 6)
    assert per_s == pytest.approx(own["per_hit"] * own["uses_per_s"] + (1 - share) * out.minion["per_hit"] / out.minion["attack_s"], rel=1e-6)
    for skill in ("WildProtectorPlayer", "WolfPackPlayer"):  # their slam and leap take a time that depends on the stance and the distance
        got = score(skill)
        assert "own_effects" not in got.minion and any("depends on the distance or the stance" in n for n in got.notes)


WOLF = "SummonAzmerianWolfPlayer"


def test_a_minion_without_time_left_uses_an_attack_at_a_lower_rate():
    """550%: the dash (1 s) comes back in 1.155 s, the bite fills the rest though its cooldown allows more."""
    out = score(WOLF, ("minion_cooldown_recovery_+%", 550))
    used = {r["effect"]: r["uses_per_s"] for r in out.minion["own_effects"]}
    assert used == {"WolfPackleaderDashAttack": 1 / F(1155, 1000), "WolfPackleaderLungeBite": 1 - 1 / F(1155, 1000)}


@pytest.mark.parametrize("commands", [(), ("CommandPackleaderPlayer",)])
@pytest.mark.parametrize("level", [None, 20])
def test_more_cooldown_recovery_never_lowers_the_wolfs_dps(commands, level):
    got = [score(WOLF, ("minion_cooldown_recovery_+%", v), commands=commands, enemy_level=level).dps for v in (0, 100, 300, 400, 500, 550, 600, 650, 800, 2000)]
    assert all(b >= a * (1 - F(1, 10 ** 6)) for a, b in zip(got, got[1:])) and got[7] > got[5]


def test_the_corners_of_the_limits():
    """x <= 3, y <= 3, x + y <= 4, 2x + y <= 6: (2, 2) is where both limits are reached."""
    got = ms._corners([F(3), F(3)], [([F(1), F(1)], F(4)), ([F(2), F(1)], F(6))])
    assert got == {(0, 0), (3, 0), (0, 3), (1, 3), (2, 2)}


# ---- commands --------------------------------------------------------------------------------------------------------------------

def test_a_command_skill_names_the_nth_commandable_effect():
    variety = DATA.variety_of("SummonFireDjinnPlayer")
    assert [me.command_effect(DATA, MODEL, c, variety) for c in FIRE] == [
        "LivingBombFireDjinn", "FireRuneFireDjinn", "MeteorFireDjinn", "MassFusilladeFireDjinn"]
    for i, c in enumerate(FIRE):
        assert me.summons(DATA, MODEL, c) == ("SummonFireDjinnPlayer",)
        assert score("SummonFireDjinnPlayer", commands=(c,)).command["effect"] == me.command_effect(DATA, MODEL, c, variety)


def test_several_commands_share_the_minions_and_the_players_time():
    out = score("SummonFireDjinnPlayer", commands=FIRE)
    uses = out.command["uses"]
    assert sum(u["uses_per_s"] * u["use_s"] for u in uses) <= 1 and out.command["player_share"] == sum(u["uses_per_s"] for u in uses) * F(2, 5)
    assert out.dps >= max(score("SummonFireDjinnPlayer", commands=(c,)).dps for c in FIRE)
    many = score("SummonFireDjinnPlayer", commands=FIRE, force_command=True)
    assert many.command["player_share"] <= 1 and many.dps <= out.dps


def test_a_forced_command_without_time_is_named():
    out = score("SummonFireDjinnPlayer", ("minion_cooldown_recovery_+%", 100), commands=FIRE, force_command=True)
    idle = [u["effect"] for u in out.command["uses"] if not u["uses_per_s"]]
    assert idle and [n for n in out.notes if n.startswith("forced, but not used")][0].endswith(": " + ", ".join(idle))
    assert not any("forced, but" in n for n in score("SummonFireDjinnPlayer", commands=FIRE[:1], force_command=True).notes)


@pytest.mark.parametrize("kw, why", [
    ({"commands": (FIRE[2],)}, "commands the minions of SummonFireDjinnPlayer"),
    ({"commands": ("CommandSandDjinnHandSlamPlayer",)}, "channelled"),
    ({"commands": ("CommandSandDjinnKnifeThrowPlayer",) * 2}, "named twice"),
    ({"commands": ("RaiseZombiePlayer",)}, "is not a command skill"), ({"commands": ("NoSuchSkill",)}, ""),
    ({"command": "ExplosiveTeleportSandDjinn", "command_skill": "CommandSandDjinnKnifeThrowPlayer"}, "makes the minion use KnifeThrowSandDjinn"),
    ({"command": "FlameSliceFireDjinn"}, "is not an effect of")])
def test_a_command_the_minion_cannot_follow_is_refused(kw, why):
    out = run("SummonSandDjinnPlayer", **kw)
    assert out.status == "refused" and why in out.reasons[0]


def test_only_a_commanded_effect_is_a_command():
    out = run("SummonSkeletalBrutesPlayer", command="BoneshatterBruteMinion")
    assert out.status == "refused" and "is not an effect a command uses" in out.reasons[0]


def test_a_command_with_no_time_left_is_not_used():
    assert score("SummonFireDjinnPlayer", commands=FIRE, count=0).command is None


# ---- cast speed, cooldown recovery ------------------------------------------------------------------------------------------------

def test_a_speed_for_attacks_and_casts_counts_once():
    plain, cast, both = (score("SummonSkeletalFrostMagesPlayer", *s) for s in (
        (), (("minion_cast_speed_+%", 25),), (("minion_attack_and_cast_speed_+%", 25),)))
    assert plain.minion["attack_s"] == F(5, 4) and cast.minion["attack_s"] == both.minion["attack_s"] == 1
    assert sum(1 for c in both.consumed if c[1] == "minion_attack_and_cast_speed_+%") == 1
    assert score("SummonSkeletalFrostMagesPlayer", ("minion_attack_speed_+%", 25)).minion["attack_s"] == F(5, 4)
    zombie = score("RaiseZombiePlayer").minion["attack_s"]
    assert score("RaiseZombiePlayer", ("minion_cast_speed_+%", 25)).minion["attack_s"] == zombie


def test_added_attack_damage_does_not_reach_a_spell():
    plain = score("SummonSkeletalFrostMagesPlayer")
    more = score("SummonSkeletalFrostMagesPlayer", ("minion_attack_minimum_added_physical_damage", 50), ("minion_attack_maximum_added_physical_damage", 90))
    assert more.minion["ranges"] == plain.minion["ranges"]


@pytest.mark.parametrize("level", [None, 20])
@pytest.mark.parametrize("skill, commands, stat", [
    ("SummonSkeletalFrostMagesPlayer", (), "minion_cast_speed_+%"), ("SummonSkeletalStormMagesPlayer", ("CommandSkeletalStormMagePlayer",), "minion_cast_speed_+%"),
    ("SummonFireDjinnPlayer", FIRE, "minion_cast_speed_+%"), ("SummonFireDjinnPlayer", FIRE[1:], "minion_cooldown_recovery_+%"),
    ("SummonFireDjinnPlayer", FIRE, "minion_attack_speed_+%"), ("SummonFireDjinnPlayer", FIRE[1:], "minion_command_skill_cooldown_speed_+%"), ("SummonFireDjinnPlayer", FIRE, "minion_damage_+%"),
    ("SummonAzmerianWolfPlayer", ("CommandPackleaderPlayer",), "minion_cooldown_recovery_+%"),
    ("SummonAzmerianWolfPlayer", ("CommandPackleaderPlayer",), "minion_attack_speed_+%"),
    ("SummonSkeletalBrutesPlayer", (), "minion_cooldown_recovery_+%")])
def test_more_of_a_helpful_stat_never_lowers_the_dps(skill, commands, stat, level):
    got = [score(skill, (stat, v), commands=commands, enemy_level=level).dps for v in (0, 20, 60, 150, 400)]
    assert all(b >= a * (1 - F(1, 10 ** 6)) for a, b in zip(got, got[1:])) and got[-1] > got[0]


def test_an_effects_own_stats_reach_the_ailments():
    """The swarm's attack always poisons, the frost bolt freezes more."""
    assert score("RavenousSwarmPlayer").ailments["poison"] > 0 and score("AzmerianSwarmPlayer").ailments is None
    rows = me.own_rows(DATA, "RavenousSwarmAttack")
    assert ("effect:RavenousSwarmAttack", "base_chance_to_poison_on_hit_%", 100) in rows


# ---- what is not read --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("skill, why", [
    ("ChayulaClonePlayer", "uses the player's gems: declare Scenario.sockets"), ("SummonSkeletalClericsPlayer", "deals no damage"), ("SummonWaterDjinnPlayer", "acts on a command only")])
def test_a_kind_without_a_number_says_why(skill, why):
    out = score(skill)
    assert not out.minion_dps and any(why in n for n in out.notes)


def test_a_minion_without_a_cooldown_or_a_use_time_is_refused():
    still = dataclasses.replace(DATA, varieties={**DATA.varieties, "x": dataclasses.replace(DATA.variety(DATA.variety_of("RaiseZombiePlayer")), attack_speed=0)})
    with pytest.raises(ValueError, match="its monster has no attack time, and the client's files give no length"):
        ms.attack(still, MODEL, "x", 20, mm.read(DATA, MODEL, DATA.skill("RaiseZombiePlayer"), []), ENEMY.enemy, SCORER.rules,
                  skill=DATA.skill("RaiseZombiePlayer"), facts={}, popups=MODEL["popups"])


# ---- coverage: the claims follow the same rules ------------------------------------------------------------------------------------

def test_the_kinds_the_claims_count_get_a_number():
    """Every kind counted as scored gives a dps with nothing declared, every other kind gives none."""
    for skill in REACH.kinds:
        if DATA.variety_of(skill.id) and skill.id not in offerings.READ and skill.id != cleric_score.CLERICS:  # scored through the minions they help
            assert ((score(skill.id).minion_dps or 0) > 0) == (REACH.has_dps(skill) and not REACH._needs(skill)), skill.id


def test_a_command_is_not_used_unasked_when_other_damage_is_not_read():
    """The raven flock dives without being told. With an effect the score does not read it would only when the command is named."""
    flock, unread = "SummonSpiralingConspiracyPlayer", offerings.EXPLOSION
    ravens = DATA.variety_of(flock)
    assert me.unasked(FULL_DATA, FULL_MODEL, flock, ravens) == (("TangmazuMadFlightMinion", "CommandMadFlightPlayer"),)
    v = FULL_DATA.varieties[ravens]
    more = dataclasses.replace(FULL_DATA, varieties={**FULL_DATA.varieties, ravens: dataclasses.replace(v, effects=(*v.effects, unread))})
    assert [x.split(":")[0] for x in me.left_out(more, FULL_MODEL, ravens)] == [unread] and me.unasked(more, FULL_MODEL, flock, ravens) == ()


def test_the_status_of_speeds_cooldowns_and_the_command_index():
    count = lambda stat: tuple(map(len, REACH.of(stat)))  # noqa: E731
    assert count("skeleton_attack_speed_+%") == (5, 5) and count("skeleton_cast_speed_+%") == (3, 3)  # the Clerics cast their heal
    for stat in ("minion_cast_speed_+%", "minion_cooldown_recovery_+%", "minion_command_skill_cooldown_speed_+%"):
        assert REACH.status(stat, "modeled_declared")[0] == "partial" and 0 < count(stat)[0] < count(stat)[1]
    claim = mm.claims()[2]["command_minion_skill_index_offset"]
    got = {c: REACH.skill_status(c, "command_minion_skill_index_offset", *claim)[0] for c in DATA.skills if me.OFFSET in dict(DATA.skills[c].constants)}
    assert {c for c, st in got.items() if st == "modeled_declared"} == {
        *FIRE[1:], "CommandSandDjinnExplosiveTeleportPlayer", "CommandWaterDjinnGroundBurstPlayer"}
    assert len(got) == 11 and set(got.values()) == {"modeled_declared", "partial"}
