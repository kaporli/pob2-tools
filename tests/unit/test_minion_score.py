"""The minion score (#330, opt-in): the snapshot, the parent's modifiers and `ClientScorer.score_minions`. The minion data are the committed
client snapshots; the player is the synthetic engine of test_client_score."""
import dataclasses
import json
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(Path(__file__).resolve().parent)]
import test_ailments as ta  # noqa: E402
import test_client_score as tcs  # noqa: E402
import test_elemental_ailments as te  # noqa: E402
import test_stun as ts  # noqa: E402
from test_client_score import attack_engine, build, profile  # noqa: E402
from test_minions import DATA, SPIRIT, V, ZOMBIE  # noqa: E402

from pob2opt.catalog import minion_model  # noqa: E402
from pob2opt.combat import incoming, minion_mods as mm, minions as mn  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs, minion_score as ms  # noqa: E402

RAW = json.loads((ROOT / "docs/evidence/MINION-SCORE/snapshot.json").read_text(encoding="utf-8"))
DIGEST = content_hash(RAW)
MODEL = minion_model.load(RAW, DIGEST)
SNIPER = V + "Skeletons/PlayerSummoned/SkeletonArcherPlayerSummoned"
WARRIOR = V + "Skeletons/PlayerSummoned/SkeletonWarriorPlayerSummoned"
WOLF = V + "Wolves/WolfCompanionPlayerSummoned"
FACTS = {"max_life": 2050, "strength": 120, "dexterity": 160, "evasion": 1000}
# A hit of every type that any minion survives a few of, so that resistances, reduction and life all show.
ENEMY = dataclasses.replace(profile(), hit=incoming.Hit(
    (("physical", 60.0), ("fire", 40.0), ("cold", 40.0), ("lightning", 40.0), ("chaos", 30.0)), 200, hit_rate=1.0))


def make():
    engine, costs = attack_engine()
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, stun=ts.SNAP, ailments=ta.snap())
    s.elemental, s.minions, s.minion_model = te.SNAP, DATA, MODEL
    return s


SCORER = make()


def score(skill="RaiseZombiePlayer", variety=ZOMBIE, *stats, enemy=ENEMY, **kw):
    kw.setdefault("enemy_level", 20)
    out = SCORER.score_minions(build(), enemy, ms.Scenario(skill, 10, variety, stats=tuple(("d", k, v) for k, v in stats), **kw))
    assert out.status == "scored", out.reasons
    return out


def read(skill, *stats, **kw):
    kw.setdefault("facts", FACTS)
    return mm.read(DATA, MODEL, DATA.skill(skill), [("d", k, v) for k, v in stats], **kw)


# ---- snapshot -------------------------------------------------------------------------------------------------------------------

def test_the_snapshot_holds_the_client_values():
    assert DIGEST == "6e76c5d6c9b4f13e4b3390652580cf5778ef9d12b5302a6b7b37358d7d21fb2c"
    assert MODEL["ot"] == {"global_resummon_time_ms": 7500, "global_companion_resummon_time_ms": 15000, "base_presence_radius": 40}
    assert MODEL["constants"] == {"BaseShadeLifetimeMs": 6000, "BaseMaximumNumberOfShadesLimit": 3}
    assert MODEL["popups"]["Shade"] == {"duration_s": 6, "limit": 3}  # the popup and the constants agree
    assert MODEL["popups"]["Reviving"]["timer_s"] == 8  # and here they do not: the popup rounds 7.5 (docs/specs/minion-score.md)
    with pytest.raises(ValueError, match="stale"):
        minion_model.load({**RAW, "ot": {}}, DIGEST)


def test_a_popup_that_no_longer_states_a_number_is_an_error():
    with pytest.raises(ValueError, match="KeywordPopups lacks Reviving"):
        minion_model.popup_values({})


# ---- modifiers ------------------------------------------------------------------------------------------------------------------

def test_stats_that_scale_with_an_attribute_count_whole_steps():
    m = read("RaiseZombiePlayer", ("minion_damage_+%_per_100_max_life", 2), ("minion_damage_+%_per_5_dex", 1), ("minion_attack_speed_+%_per_50_dex", 3))
    assert m.get("damage_inc") == 2 * 20 + 32 and m.get("attack_speed_inc") == 9


def test_a_declared_state_or_count_is_needed_and_named():
    m = read("RaiseZombiePlayer", ("minion_damage_+%_if_enemy_hit_recently", 25), ("minion_damage_+%_per_10_tribute", 1))
    assert m.get("damage_inc") == 0
    assert sorted(s[3] for s in m.skipped) == ["needs the declared count 'tribute'", "needs the declared state 'hit recently'"]
    m = read("RaiseZombiePlayer", ("minion_damage_+%_if_enemy_hit_recently", 25), ("minion_damage_+%_per_10_tribute", 1),
             conditions=frozenset({mm.HIT}), counts={"tribute": 39})
    assert m.get("damage_inc") == 28 and not m.skipped
    with pytest.raises(ValueError, match="unknown condition"):
        read("RaiseZombiePlayer", conditions=frozenset({"nope"}))
    with pytest.raises(ValueError, match="counts"):
        read("RaiseZombiePlayer", counts={"nope": 1})


def test_companion_stats_reach_companions_only():
    assert read("RaiseZombiePlayer", ("companion_damage_+%", 30)).get("damage_inc") == 0
    assert read("WolfPackPlayer", ("companion_damage_+%", 30), ("minion_damage_+%", 10)).get("damage_inc") == 40


def test_the_crit_bonus_per_recent_crit_stops_at_its_cap():
    support = ("SupportViridisLeadPlayer",)
    for crits, chance, bonus in ((3, 30, 15), (50, 100, 50)):
        m = read("RaiseZombiePlayer", supports=support, counts={"recent_attack_crits": crits})
        assert (m.get("crit_chance_inc"), m.get("crit_bonus_inc")) == (chance, bonus)
    assert read("RaiseZombiePlayer", supports=support).get("crit_chance_inc") == 0


def test_finals_of_the_client_group_are_rounded_once():
    assert mm.final_percent([30, -35]) == 85 and mm.final_percent(()) == 100  # 84.5
    m = read("RaiseZombiePlayer", supports=("SupportFeedingFrenzyPlayer", "SupportMeatShieldPlayer"))
    assert ms._damage_mores(m) == [-15] and sorted(m.lists["taken_final"]) == [-35, 20]


def test_the_player_stats_that_depend_on_minions():
    rows = [("d", "damage_+%_while_in_presence_of_companion", 20), ("d", "spell_damage_+%_while_companion_in_presence", 10),
            ("d", "damage_+%_per_active_minion", 2), ("d", "minion_damage_increases_and_reductions_also_affects_you", 1)]
    total, used, skipped, sharing = mm.player_rows(rows, frozenset({mm.COMPANION_NEAR}), {"active_minions": 4}, False, True)
    assert (total, len(used), skipped, sharing) == (38, 4, [], {"minion"})
    total, _, skipped, _ = mm.player_rows(rows, frozenset(), {}, True, False)
    assert total == 0 and len(skipped) == 3
    assert mm.player_rows([("d", "spell_damage_+%_if_minion_died_recently", 15)], frozenset({mm.DIED}), {}, False, True)[0] == 15


# ---- one minion -----------------------------------------------------------------------------------------------------------------

def test_the_basic_attack_equals_the_minion_models_hit():
    """`combat.minions.hit` and the score give the same hit where both read the stats."""
    stats = [("minion_damage_+%", 40), ("minion_attack_speed_+%", 15), ("minion_physical_damage_%_to_gain_as_cold", 20)]
    c = mn.collect(DATA, stats, "ZombieMinion", DATA.skill("RaiseZombiePlayer").types)
    level = mn.minion_level(DATA, 10)
    old = mn.hit(DATA, ZOMBIE, level, c, ENEMY.enemy, SCORER.rules)
    out = score("RaiseZombiePlayer", ZOMBIE, *stats)
    assert (out.minion["per_hit"], out.minion["ranges"]) == (old.per_hit, old.ranges)
    assert out.minion["attack_s"] == F(old.attack_us, 10 ** 6)


def test_life_is_rounded_half_up_with_its_finals_together():
    v, row = DATA.variety(WOLF), DATA.levels[mn.minion_level(DATA, 10)]
    base = row.ally_life * v.life_multiplier // 100
    out = score("WolfPackPlayer", WOLF, ("minion_maximum_life_+%", 33), supports=("SupportLoyaltyPlayer",))
    assert out.minion["survival"]["life"] == int(F(base * 133 * 70, 10000) + F(1, 2))


def test_added_damage_counts_when_the_minions_are_in_presence():
    stats = (("allies_in_presence_attack_minimum_added_fire_damage", 10), ("allies_in_presence_attack_maximum_added_fire_damage", 20))
    assert score("RaiseZombiePlayer", ZOMBIE, *stats).minion["ranges"] == score().minion["ranges"]
    held = score("RaiseZombiePlayer", ZOMBIE, *stats, conditions=frozenset({mm.PRESENCE}))
    assert ("fire", 8, 15) in held.minion["ranges"]  # the zombie takes 75% of it, its variety's damage percent
    assert DATA.variety(ZOMBIE).damage_multiplier == 75
    wolf = score("WolfPackPlayer", WOLF, *stats, conditions=frozenset({mm.PRESENCE}))
    assert ("fire", 7, 14) in wolf.minion["ranges"]


def test_a_command_attack_uses_its_own_multiplier_speed_and_cooldown():
    plain = score("SummonSkeletalSnipersPlayer", SNIPER, count=3)
    out = score("SummonSkeletalSnipersPlayer", SNIPER, count=3, command="GasShotSkeletonSniperMinion", command_skill="CommandSkeletalSniperPlayer")
    ticks = -(-4000 // 33) * 33
    assert out.command["cooldown_s"] == F(ticks, 1000)
    assert out.command["player_share"] == F(1250, ticks) and out.player_dps == plain.player_dps * (1 - F(1250, ticks))
    faster = score("SummonSkeletalSnipersPlayer", SNIPER, ("minion_command_skill_cooldown_speed_+%", 100), count=3, command="GasShotSkeletonSniperMinion")
    assert faster.command["cooldown_s"] == F(-(-2000 // 33) * 33, 1000)
    only = score("SummonSkeletalSnipersPlayer", SNIPER, count=3, command="GasShotSkeletonSniperMinion", supports=("SupportCommandment",))
    assert only.minion["per_hit"] == 0 and only.minion_dps == only.command["per_hit"] * only.command["uses_per_s"]


def test_an_effect_with_its_own_base_damage_is_refused():
    out = SCORER.score_minions(build(), ENEMY, ms.Scenario("SummonSkeletalSnipersPlayer", 10, SNIPER, count=1, command="MinionMeleeStep"))
    assert out.status == "refused" and "not an effect of" in out.reasons[0]
    out = SCORER.score_minions(build(), ENEMY, ms.Scenario("RaiseHuskPlayer", 10, V + "Zombies/PlayerSummoned/PlayerSummonedHusk", count=1,
                                                           command="RaiseHuskTriggeredPoisonCloud"))
    assert out.status == "refused" and "not a weapon attack" in out.reasons[0]


# ---- counts, times and the enemy ------------------------------------------------------------------------------------------------

def test_the_temporary_limits_are_those_of_the_executable_scan():
    record = json.loads((ROOT / "docs/evidence/MINION-SCORE/exe-formulas.json").read_text(encoding="utf-8"))
    assert mm.TEMPORARY_LIMITS == set(record["temporary_limits"])
    loads = {stat for f in record["formulas"].values() if f for stat in f["reads"]}
    assert {"temporary_minion_limit_+", "number_of_zombies_allowed_+%", "minion_resummon_speed_+%"} <= loads


def test_the_temporary_limit_adds_to_the_limit_and_the_dps():
    a, b = score(), score("RaiseZombiePlayer", ZOMBIE, ("temporary_minion_limit_+", 2))
    assert (a.limit, b.limit, b.count) == (10, 12, 12) and b.minion_dps > a.minion_dps
    assert score("SummonSkeletalWarriorsPlayer", WARRIOR, ("temporary_minion_limit_+", 2)).limit is None


def test_the_revive_time_is_the_base_over_the_speed():
    assert score("SummonSkeletalWarriorsPlayer", WARRIOR).revive_s == F(15, 2)
    assert score("SummonSkeletalWarriorsPlayer", WARRIOR, ("minion_resummon_speed_+%", 50)).revive_s == 5
    assert score("WolfPackPlayer", WOLF).revive_s == 15 and score().revive_s is None


def test_the_shared_timer_adds_a_share_per_death():
    assert ms.uptime(3, None, 7.5) == 1.0
    # one minion: alive 2 s, gone 8 s
    assert ms.uptime(1, 2.0, 8.0) == pytest.approx(0.2)
    # two, killed at 2 s and 4 s: the timer runs 2 + 8 + 4 seconds
    assert ms.uptime(2, 2.0, 8.0) == pytest.approx((2 + 4) / (2 * 14))
    # the timer ends before the second death
    assert ms.uptime(2, 9.0, 8.0) == pytest.approx((9 + 17) / (2 * 17))
    assert ms.uptime(2, 2.0, None, 0.0, 10.0) == pytest.approx((2 + 4) / 20) and ms.uptime(2, 2.0) == 0.0
    assert ms.uptime(1, 2.0, 8.0, 4.0) == pytest.approx(6 / 14)  # Last Gasp: 4 s more before the revive starts


def test_dps_attacked_is_between_nothing_and_the_dps():
    out = score("SummonSkeletalWarriorsPlayer", WARRIOR, count=4)
    assert out.player_dps < out.dps_attacked < out.dps
    faster = score("SummonSkeletalWarriorsPlayer", WARRIOR, ("minion_resummon_speed_+%", 100), count=4)
    assert faster.dps == out.dps and faster.dps_attacked > out.dps_attacked


def test_immobilisation_buildup_slows_the_enemy():
    out, more = score(), score("RaiseZombiePlayer", ZOMBIE, ("minion_hit_damage_immobilisation_multiplier_+%", 100))
    assert more.effects["heavy_stun_share"] > out.effects["heavy_stun_share"] > 0
    assert more.minion["survival"]["seconds"] > out.minion["survival"]["seconds"]


def test_infernal_legion_burns_the_enemy_and_the_minion():
    out, on = score(), score(supports=("SupportInfernalLegionPlayer",))
    life = on.minion["survival"]["life"]
    assert on.minion["survival"]["burn_per_s"] == F(life * 600, 6000)
    assert on.ailments["ignite"] > 0 and on.dps - out.dps == pytest.approx(on.ailments["ignite"], rel=0.05)
    assert on.minion["survival"]["seconds"] < out.minion["survival"]["seconds"]


def test_a_companion_takes_its_share_before_the_player():
    out = score("WolfPackPlayer", WOLF)
    held = score("WolfPackPlayer", WOLF, ("companion_takes_%_damage_before_you", 30))
    assert held.player["companion_share_pct"] == 30 and held.player["time_to_death"] > out.player["time_to_death"]
    assert score("RaiseZombiePlayer", ZOMBIE, ("companion_takes_%_damage_before_you", 30)).player["companion_share_pct"] == 0


# ---- shades ---------------------------------------------------------------------------------------------------------------------

FAST = dataclasses.replace(ENEMY, hit=incoming.Hit((("fire", 25.0),), 100, hit_rate=10.0))


def shaded(*stats, supports=(), **kw):
    return score("RaiseZombiePlayer", ZOMBIE, *stats, enemy=FAST, shades=("CreateShadePlayer", 1, supports), **kw)


def test_shades_take_hits_until_their_life_or_lifetime_ends():
    out = shaded()
    assert (out.shades["limit"], out.shades["lifetime_s"]) == (3, 6)
    assert out.player["time_to_death"] > out.player["time_to_death_alone"]
    more = shaded(("shade_maximum_life_+%", 100), ("base_number_of_shades_limit_+", 1), ("shade_duration_+%", 50))
    assert more.shades["life"] == 2 * out.shades["life"] and (more.shades["limit"], more.shades["lifetime_s"]) == (4, 9)
    assert ms.with_shades(10.0, 1.0, {"limit": 3, "hits_each": 2.0, "lifetime_s": None}) == 16.0
    assert ms.with_shades(10.0, 1.0, {"limit": 3, "hits_each": 9.0, "lifetime_s": F(8)}) == 16.0
    assert any(s[3] == "needs Scenario.shades" for s in score("RaiseZombiePlayer", ZOMBIE, ("shade_maximum_life_+%", 10)).skipped)


# ---- without a variety, refusals, the default score ------------------------------------------------------------------------------

def test_without_a_variety_the_factors_times_and_limits_are_scored():
    out = score("SummonSkeletalWarriorsPlayer", None, ("minion_damage_+%", 50), ("minion_maximum_life_+%", 20), ("minion_resummon_speed_+%", 25),
                supports=("SupportFeedingFrenzyPlayer",))
    assert out.factors == {"damage": F(195, 100), "attack_speed": 1, "life": F(6, 5)} and out.revive_s == 6
    assert out.minion is None and out.minion_dps is None and out.dps == out.player_dps
    assert any("names no variety" in n for n in out.notes)


def test_it_needs_its_snapshots_and_changes_no_other_score():
    plain = tcs.scorer()
    with pytest.raises(ValueError, match="needs the minions"):
        plain.score_minions(build(), ENEMY, ms.Scenario("RaiseZombiePlayer", 10))
    with pytest.raises(TypeError):
        SCORER.score_minions(build(), ENEMY, None)
    assert SCORER.score(build(), profile()).digest == plain.score(build(), profile()).digest
    assert score().rule == SCORER.rule + "+minions" and score().digest == score().digest


# ---- every claim moves a result --------------------------------------------------------------------------------------------------

CASES = [("RaiseZombiePlayer", ZOMBIE, {}), ("WolfPackPlayer", WOLF, {"count": 1}), ("SummonSkeletalWarriorsPlayer", WARRIOR, {"count": 3}),
         ("SummonSkeletalSnipersPlayer", SNIPER, {"count": 3, "command": "GasShotSkeletonSniperMinion"}),
         ("RagingSpiritsPlayer", SPIRIT, {}), ("RaiseZombiePlayer", ZOMBIE, {"shades": ("CreateShadePlayer", 1, ()), "enemy": FAST})]
HELD = {"conditions": mm.CONDITIONS, "counts": {c: 100 for c in mm.COUNTS}}
WITH = {"minion_life_recovery_rate_+%": ("minion_life_regeneration_rate_per_minute_%", 600)}  # what a stat needs beside it
WITH.update({f"minion_base_maximum_{e}_damage_resistance_%": ("minion_elemental_resistance_%", 90) for e in mm.ELEMENTS})
WITH["minion_maximum_all_elemental_resistances_%"] = ("minion_elemental_resistance_%", 90)
WITH.update({a: (b, 50) for a, b, _ in mm.CAPPED})
WITH.update({b: (a, 5) for a, b, _ in mm.CAPPED})
WITH.update({k: ("shade_maximum_life_+%", 5000) for k in ("shade_duration_+%", "shades_do_not_expire")})  # their life ends them before
WITH.update({f"{k}_damage_increases_and_reductions_also_affects_you": ("minion_damage_+%", 50) for k in ("minion", "companion")})
# Read, but the synthetic player has too little of the attribute, or an attack where the stat asks for a spell; tested on their own above.
DIRECT = {"minion_attack_speed_+%_per_50_dex", "spell_damage_+%_while_companion_in_presence", "spell_damage_+%_if_minion_died_recently",
          "companion_evasion_rating_+_per_10_summoner_evasion_rating"}
_seen = {}


def result(case, stats, held):
    key = (case, stats, held)
    if key not in _seen:
        skill, variety, kw = CASES[case]
        o = score(skill, variety, *stats, **{**kw, **(HELD if held else {})})
        s = o.minion["survival"]
        _seen[key] = (o.dps, o.dps_attacked, o.damage_per_summon, o.limit, o.revive_s, s["seconds"], s["taken_per_hit"], s["life"], o.spirit,
                      o.player["time_to_death"], str(o.command))
    return _seen[key]


def moves(stat, held):
    """held: with every state and count, and the cases that declare a command or shades; else only what the build and its summon give."""
    beside = (WITH[stat],) if stat in WITH else ()
    cases = [c for c, (_, _, kw) in enumerate(CASES) if held or not {"command", "shades"} & set(kw)]
    return any(result(c, beside + ((stat, v),), held) != result(c, beside, held) for v in (30, 200) for c in cases)


@pytest.mark.parametrize("which", [0, 1])
def test_every_claimed_stat_moves_a_result(which):
    """A mod (0) or support (1) stat claimed modeled moves a result of some build as it is; a declared one with its state or count."""
    dead = [k for k, (status, _) in mm.claims()[which].items() if status != "missing" and k not in DIRECT and not k.startswith("spectre_")
            and not moves(k, status != "modeled")]
    assert dead == []


def test_every_stat_of_the_minion_module_moves_a_result():
    limits = {x for x, _ in DATA.minion_types.values() if x} | {"base_" + x for x, _ in DATA.minion_types.values() if x}
    dead = [k for k in mn.claims(DATA) if k not in limits and not moves(k, False)]
    assert dead == []


def test_every_claimed_skill_stat_moves_a_result():
    for stat in mm.claims()[2]:
        if mm.claims()[2][stat][0] not in ("modeled", "modeled_declared"):
            continue
        users = [s for s in DATA.skills.values() if stat in dict(s.constants) or stat in s.implicit
                 or any(stat in dict(row) for _, row in s.level_stats)]
        assert users, stat
        field, _ = mm.SKILL[stat]
        for s in users:
            level = next((dict(row) for _, row in s.level_stats if stat in dict(row)), {})
            m = mm.read(DATA, MODEL, s, [], facts=FACTS, level_stats={**dict(s.constants), **{k: 1 for k in s.implicit}, **level})
            assert m.get(field) or m.lists.get(field), (s.id, stat)


def test_the_squires_own_stats_change_how_long_it_lasts():
    """Its skill makes it take 80 percent less damage and gives 30 percent elemental resistance (the exe's flag rule)."""
    out = score("SquireCompanionPlayer", V + "Companions/SquirePlayerSummoned", count=1)
    assert dict(out.minion["survival"]["resistances"])["fire"] >= 30 and out.minion_dps == 0
    raw = sum(v for _, v in ENEMY.hit.damage)
    assert out.minion["survival"]["taken_per_hit"] < raw * 0.2
