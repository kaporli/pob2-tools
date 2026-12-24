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
import test_jewels as tj  # noqa: E402
import test_spirit_reservation as tsr  # noqa: E402
import test_stun as ts  # noqa: E402
from test_client_score import attack_engine, build, profile  # noqa: E402
from test_minions import DATA, V, ZOMBIE  # noqa: E402

from pob2opt.catalog import minion_model, minion_monsters, minion_skills  # noqa: E402
from pob2opt.combat import incoming, minion_mods as mm, minion_own, minions as mn  # noqa: E402
from pob2opt.combat.buffs import BuffSkill  # noqa: E402
from pob2opt.combat.minion_reach import Reach  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs, minion_score as ms  # noqa: E402

RAW = json.loads((ROOT / "docs/evidence/MINION-SCORE/snapshot.json").read_text(encoding="utf-8"))
DIGEST = content_hash(RAW)
MODEL = minion_model.load(RAW, DIGEST)
MONSTERS_RAW = json.loads((ROOT / "docs/evidence/MINION-MONSTERS/snapshot.json").read_text(encoding="utf-8"))
MONSTERS = minion_monsters.load(MONSTERS_RAW, content_hash(MONSTERS_RAW))
SKILLS_RAW = json.loads((ROOT / "docs/evidence/MINION-SKILLS/snapshot.json").read_text(encoding="utf-8"))
SKILLS = minion_skills.load(SKILLS_RAW, content_hash(SKILLS_RAW))
SURVEY = json.loads((ROOT / "docs/evidence/MINION-SKILLS/survey.json").read_text(encoding="utf-8"))
# The data as the scorer extends them: the chosen monsters and the animation lengths.
FULL_DATA, FULL_MODEL = SKILLS.extend(MONSTERS.extend(DATA), MODEL)
SNIPER = V + "Skeletons/PlayerSummoned/SkeletonArcherPlayerSummoned"
WARRIOR = V + "Skeletons/PlayerSummoned/SkeletonWarriorPlayerSummoned"
WOLF = V + "Wolves/WolfCompanionPlayerSummoned"
FACTS = {"max_life": 2050, "strength": 120, "dexterity": 160, "intelligence": 90, "evasion": 1000}
# A hit of every type that any minion survives a few of, so that resistances, reduction and life all show.
ENEMY = dataclasses.replace(profile(), hit=incoming.Hit(
    (("physical", 60.0), ("fire", 40.0), ("cold", 40.0), ("lightning", 40.0), ("chaos", 30.0)), 200, hit_rate=1.0))


def make():
    engine, costs = attack_engine()
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, stun=ts.SNAP, ailments=ta.snap())
    s.elemental, s.minions, s.minion_model, s.minion_monsters = te.SNAP, DATA, MODEL, MONSTERS
    s.minion_skills = SKILLS
    return s


SCORER = make()


def score(skill="RaiseZombiePlayer", variety=ZOMBIE, *stats, enemy=ENEMY, player=None, **kw):
    kw.setdefault("enemy_level", 20)
    out = SCORER.score_minions(player or build(), enemy, ms.Scenario(skill, 10, variety, stats=tuple(("d", k, v) for k, v in stats), **kw))
    assert out.status == "scored", out.reasons
    return out


def read(skill, *stats, **kw):
    kw.setdefault("facts", FACTS)
    return mm.read(DATA, MODEL, DATA.skill(skill), [("d", k, v) for k, v in stats], **kw)


# ---- snapshot -------------------------------------------------------------------------------------------------------------------

def test_the_snapshot_holds_the_client_values():
    assert DIGEST == "99ab1eba69107a2f610a19e846b8458dd9f0c3fa05afa7445918f3077591f20b"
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


def test_a_final_per_type_adds_up_before_it_multiplies():
    """7% more for each of 10 types is 70% more, not 1.07 to the tenth."""
    m = read("SummonSkeletalWarriorsPlayer", supports=("SupportMusterPlayer",), counts={"undead_reviving_types": 10})
    each = dict(MODEL["supports"]["SupportMusterPlayer"])["support_undead_minion_damage_+%_final_per_different_persistent_undead_minion"]
    assert m.lists["damage_final"] == [10 * each]
    m = read("WolfPackPlayer", ("companion_damage_+%_final_from_idol_per_different_dead_companion", 7), counts={"dead_companion_types": 10})
    assert m.lists["damage_final"] == [70]


def test_an_unknown_or_repeated_support_is_refused():
    with pytest.raises(ValueError, match="unknown support"):
        read("RaiseZombiePlayer", supports=("SupportFeedingFrenzy",))
    with pytest.raises(ValueError, match="twice"):
        read("RaiseZombiePlayer", supports=("SupportFeedingFrenzyPlayer",) * 2)
    unread = next(k for k in MODEL["support_ids"] if k not in MODEL["supports"])
    assert f"{unread}: no stat of it is read" in score(supports=(unread,)).notes


def test_the_player_stats_that_depend_on_minions():
    rows = [("d", "damage_+%_while_in_presence_of_companion", 20), ("d", "spell_damage_+%_while_companion_in_presence", 10),
            ("d", "damage_+%_per_active_minion", 2), ("d", "minion_damage_increases_and_reductions_also_affects_you", 1)]
    total, used, skipped, sharing = mm.player_rows(rows, frozenset({mm.COMPANION_NEAR}), {"active_minions": 4}, False, True)
    assert (total, len(used), skipped, sharing) == (38, 4, [], {"minion"})
    total, _, skipped, _ = mm.player_rows(rows, frozenset(), {}, True, False)
    assert total == 0 and len(skipped) == 3
    assert mm.player_rows([("d", "spell_damage_+%_if_minion_died_recently", 15)], frozenset({mm.DIED}), {}, False, True)[0] == 15


def test_every_read_support_scores_with_a_minion():
    """A support's multiplier reaches the hit as a whole percent: none is refused."""
    for effect in MODEL["supports"]:
        for skill in ("RaiseZombiePlayer", "WolfPackPlayer"):
            score(skill, None, supports=(effect,), count=1)
    plain, frenzy = score(), score(supports=("SupportFeedingFrenzyPlayer",))
    assert frenzy.minion["per_hit"] > plain.minion["per_hit"]


def test_the_scorer_names_a_row_by_the_raw_stats_source():
    """The once-only rule compares sources: a passive's, a worn mod's and a jewel's raw source leads to the row of the ordinary score."""
    b = build(nodes=(1,), items=(tcs.wear("Weapon 1", "bow1"), tcs.wear("Ring 1", "ring1", ("RingFire", [15]))))
    raw = {src for src, _, _ in SCORER.raw_stats(b)}
    assert raw == {"passive:1", "item:Ring 1:RingFire"} and raw <= {a[0] for a in SCORER.score(b, profile()).applied}
    sc, jewels = tj.scorer(), (tj.jewel(),)
    seen = {src for src, _, _ in sc.raw_stats(build(nodes=(tj.SOCKET_A, tj.SOCKET_B), jewels=jewels)) if src.startswith("jewel:")}
    assert seen and {ms._scored_source(s) for s in seen} <= {a[0] for a in tj.score(sc, list(jewels)).applied}


def test_a_state_the_build_already_declares_counts_once():
    """`Build.conditions` makes the ordinary score apply the stat; the scenario's state then adds nothing."""
    stat, words = "damage_+%_while_in_presence_of_companion", "while your Companion is in your Presence"
    assert mm.PLAYER_WORDS[stat] == words and set(mm.PLAYER_WORDS) < set(mm.PLAYER)
    rows = [("node:1", stat, 20), ("node:2", stat, 5)]
    total, used, skipped, _ = mm.player_rows(rows, frozenset({mm.COMPANION_NEAR}), {}, True, False, {("node:1", stat)})
    assert total == 5 and used == [rows[1]] and "already" in skipped[0][3]


def test_the_companion_state_counts_once_however_it_is_declared(monkeypatch):
    stat, words = "damage_+%_while_in_presence_of_companion", "while your Companion is in your Presence"
    plain = SCORER._score

    def with_stat(b, enemy, probe=None):  # the ordinary score of a build whose node 1 carries the stat
        on = words in b.conditions
        out = plain(dataclasses.replace(b, conditions=frozenset(), extra_increased=tuple(b.extra_increased) + (((20, None),) if on else ())), enemy, probe)
        return dataclasses.replace(out, applied=out.applied + ((("node:1", "Damage", "INC", 20),) if on else ()))

    monkeypatch.setattr(SCORER, "_score", with_stat)
    monkeypatch.setattr(SCORER, "raw_stats", lambda b: [("node:1", stat, 20)])
    near = dataclasses.replace(build(), conditions=frozenset({words}))
    state = {"conditions": frozenset({mm.COMPANION_NEAR}), "count": 1}
    none, one, two, both = (score("WolfPackPlayer", None, player=p, **kw).player_dps
                            for p, kw in ((build(), {"count": 1}), (near, {"count": 1}), (build(), state), (near, state)))
    assert none < one == two == both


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


SNIPE = dict(count=3, command="GasShotSkeletonSniperMinion")


def test_a_command_attack_uses_its_own_multiplier_speed_and_cooldown():
    plain = score("SummonSkeletalSnipersPlayer", None, count=3)
    out = score("SummonSkeletalSnipersPlayer", None, **SNIPE, command_skill="CommandSkeletalSniperPlayer", force_command=True)
    ticks = -(-4000 // 33) * 33
    assert out.command["cooldown_s"] == F(ticks, 1000) and out.command["uses_per_s"] == out.command["most_uses_per_s"] == F(1000, ticks)
    assert out.command["player_share"] == F(1250, ticks) and out.player_dps == plain.player_dps * (1 - F(1250, ticks))
    faster = score("SummonSkeletalSnipersPlayer", None, ("minion_command_skill_cooldown_speed_+%", 100), **SNIPE)
    assert faster.command["cooldown_s"] == F(-(-2000 // 33) * 33, 1000)
    only = score("SummonSkeletalSnipersPlayer", None, **SNIPE, supports=("SupportCommandment",))
    assert only.minion["per_hit"] == 0 and only.minion_dps == only.command["per_hit"] * only.command["uses_per_s"] > 0


def test_a_command_that_costs_dps_is_not_used():
    plain = score("SummonSkeletalSnipersPlayer", None, count=3)
    kw = dict(SNIPE, command_skill="CommandSkeletalSniperPlayer")
    out, forced = score("SummonSkeletalSnipersPlayer", None, **kw), score("SummonSkeletalSnipersPlayer", None, force_command=True, **kw)
    assert forced.dps < plain.dps == out.dps and out.command["uses_per_s"] == 0 == out.command["dps_gain"]
    assert forced.command["dps_gain"] == forced.dps - plain.dps and any("not used" in n for n in out.notes)


@pytest.mark.parametrize("command_skill", [None, "CommandSkeletalSniperPlayer"])
@pytest.mark.parametrize("supports", [(), ("SupportCommandment",)])
@pytest.mark.parametrize("level", [None, 20])
def test_more_cooldown_speed_never_lowers_the_dps(command_skill, supports, level):
    got = [score("SummonSkeletalSnipersPlayer", None, ("minion_command_skill_cooldown_speed_+%", v), **SNIPE, supports=supports,
                 command_skill=command_skill, enemy_level=level).dps for v in (0, 100, 400)]
    assert all(b >= a * (1 - F(1, 10 ** 9)) for a, b in zip(got, got[1:]))
    assert got[0] >= score("SummonSkeletalSnipersPlayer", None, count=3, supports=supports, enemy_level=level).dps


def test_the_best_rate_is_found_between_the_ends():
    assert float(ms._best_rate(lambda x: -(x - F(3, 10)) ** 2, F(1))) == pytest.approx(0.3, abs=1e-6)
    assert ms._best_rate(lambda x: x, F(1, 4)) == F(1, 4) and ms._best_rate(lambda x: -x, F(1)) == 0 == ms._best_rate(lambda x: F(1), F(1))


def test_the_commanded_minion_adds_no_basic_hit_to_the_ailments(monkeypatch):
    """The basic attacks left after the command's use time and the command's own hits ignite, shock and stun, each at its own rate."""
    rates, real = [], ms._on_enemy
    monkeypatch.setattr(ms, "_on_enemy", lambda *a: rates.append((a[4]["effect"], a[5])) or real(*a))
    out = score("SummonSkeletalSnipersPlayer", None, **SNIPE, force_command=True)
    attacks = 1 / out.minion["attack_s"]
    left = attacks * (3 - out.command["uses_per_s"] * out.command["use_s"])
    assert {("MinionMeleeBow", left), ("GasShotSkeletonSniperMinion", out.command["uses_per_s"]), ("MinionMeleeBow", 3 * attacks)} == set(rates)


def test_an_effect_with_its_own_base_damage_is_refused():
    out = SCORER.score_minions(build(), ENEMY, ms.Scenario("SummonSkeletalSnipersPlayer", 10, SNIPER, count=1, command="MinionMeleeStep"))
    assert out.status == "refused" and "not an effect of" in out.reasons[0]
    out = SCORER.score_minions(build(), ENEMY, ms.Scenario("RaiseHuskPlayer", 10, V + "Zombies/PlayerSummoned/PlayerSummonedHusk", count=1,
                                                           command="RaiseHuskTriggeredPoisonCloud"))
    assert out.status == "refused" and "deals no damage" in out.reasons[0]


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


def test_a_count_above_the_limit_is_refused():
    out = SCORER.score_minions(build(), ENEMY, ms.Scenario("RaiseZombiePlayer", 10, count=11))
    assert out.status == "refused" and "above the limit of 10" in out.reasons[0]
    assert score(count=10).count == 10


def refused(skill, variety=None, player=None, scorer=None, **kw):
    out = (scorer or SCORER).score_minions(player or build(), ENEMY, ms.Scenario(skill, 10, variety, **kw))
    assert out.status == "refused", (skill, variety, kw)
    return out.reasons[0]


def test_a_count_above_what_the_skill_allows_is_refused():
    assert refused("SummonFireDjinnPlayer", count=2) == "count 2 is above the 1 one use makes"
    assert refused("SummonBeastPlayer", count=5) == "count 5 is above the limit of 1 active minions"
    assert "limit of 1 active minions" in refused("DeadRingerPlayer", count=2)
    assert "limit of 12 active minions" in refused("SkyfallPlayer", count=13)
    assert score("SkyfallPlayer", None, count=12).count == 12 and score("SkyfallPlayer", None).count == 1
    assert any("no limit for these timed minions" in n for n in score("AzmerianSwarmPlayer", None, count=3).notes)


def test_a_count_is_bounded_by_the_free_spirit():
    raw = "Metadata/Monsters/Wolves/Wolf1"
    assert any("count 99 is not checked" in n for n in score("SummonSpectrePlayer", raw, count=99).notes)  # no Spirit pool loaded
    assert not any("not checked" in n for n in score("SummonSpectrePlayer", raw).notes)
    s = make()
    s.spirit = {"terms": tsr.SNAP["terms"],
                "effects": {k: {"name": k, "support": False, "types": ["MultipleReservation"], "levels": {"10": [cost, 100]}, "stats": {}, "constants": {}}
                            for k, cost in (("SummonSpectrePlayer", 50), ("DeadRingerPlayer", 200), ("Aura", 60))}}
    s._buff_raw = lambda b: []
    pool = {"pool": 210, "skills": [{"effect": "SummonSpectrePlayer", "reserved": 100}, {"effect": "Aura", "reserved": 60}]}
    s._spirit = lambda b, d: pool
    assert refused("SummonSpectrePlayer", raw, scorer=s, count=4) == "count 4 reserves 200 Spirit and the build has 150 free"
    assert s.score_minions(build(), ENEMY, ms.Scenario("SummonSpectrePlayer", 10, raw, count=3)).status == "scored"
    assert refused("DeadRingerPlayer", scorer=s, count=1) == "count 1 reserves 200 Spirit and the build has 50 free"  # a limit does not replace the cost
    out = s.score_minions(build(), ENEMY, ms.Scenario("DeadRingerPlayer", 10))
    assert out.status == "scored" and "count 1 reserves 200 Spirit and the build has 50 free" in out.notes  # nobody declared the count


def test_a_count_of_zero_is_no_minions():
    for skill, variety in (("RaiseZombiePlayer", None), ("SummonSpectrePlayer", "Metadata/Monsters/Wolves/Wolf1")):
        out = score(skill, variety, count=0)
        assert (out.count, out.minion, out.minion_dps, out.dps, out.dps_attacked) == (0, None, 0, out.player_dps, out.player_dps), skill
        assert any("no minion is active" in n for n in out.notes)


def test_a_duration_of_nothing_leaves_no_minion():
    for less in (-100, -150):
        out = score("RaiseZombiePlayer", None, ("base_minion_duration_+%", less))
        assert (out.count, out.duration_s, out.minion_dps) == (0, 0, 0) and any("duration is 0" in n for n in out.notes)
    assert ms.uptime(2, 1.0, None, 0.0, 0.0) == 0.0


def test_the_general_skill_duration_reaches_minions_and_shades():
    """(base + added) x (100 + own + general) / 100 x finals, rounded: the rule `combat.curses` reads too."""
    rows = [("d", "skill_effect_duration_+%", 20), ("d", "passive_mastery_more_skill_effect_duration_+%_final", 10),
            ("d", "skill_effect_duration_per_100_int", 100), ("d", "curse_skill_effect_duration_+%", 500)]
    ms_, used, skipped = ms.skill_duration(6000, rows, (), {"intelligence": 250}, {}, 30)
    assert ms_ == 10230 and len(used) == 3 and not skipped  # 6200 x 1.5 x 1.1
    assert ms.skill_duration(6000, [("d", "chaos_skill_effect_duration_+%", 50)], (), {}, {})[0] == 6000
    assert ms.skill_duration(6000, [("d", "chaos_skill_effect_duration_+%", 50)], ("Chaos",), {}, {})[0] == 9000
    assert "tribute" in ms.skill_duration(6000, [("d", "skill_effect_duration_+%_per_10_tribute", 1)], (), {}, {})[2][0][3]
    # 20 s, in whole server ticks of 33 ms
    assert score().duration_s == F(20031, 1000) and score("RaiseZombiePlayer", None, ("skill_effect_duration_+%", 50)).duration_s == F(30030, 1000)
    assert score(supports=("ProlongedDurationSupportPlayer",)).duration_s == F(26004, 1000)
    assert shaded(("skill_effect_duration_+%", 25), ("shade_duration_+%", 25)).shades["lifetime_s"] == 9
    assert shaded(supports=("ProlongedDurationSupportPlayer",)).shades["lifetime_s"] == F(78, 10)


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


def test_a_companion_gets_evasion_from_its_summoner():
    key = "companion_evasion_rating_+_per_10_summoner_evasion_rating"
    support = next(k for k, v in MODEL["supports"].items() if key in v)
    m = read("WolfPackPlayer", supports=(support,))
    assert m.get("evasion_flat") == MODEL["supports"][support][key] > 0
    one = lambda x: ms.pools(DATA, WOLF, 20, x, SCORER.rules, MODEL["popups"], facts=FACTS).evasion  # noqa: E731
    assert one(m) - one(read("WolfPackPlayer")) == 100 * m.get("evasion_flat")  # 1000 evasion: 100 steps of 10
    assert read("RaiseZombiePlayer", supports=(support,)).get("evasion_flat") == 0


def test_type_armour_evasion_and_energy_shield_make_a_minion_last_longer():
    pool = lambda v: ms.pools(DATA, v, 20, read("RaiseZombiePlayer"), SCORER.rules, MODEL["popups"], facts=FACTS)  # noqa: E731
    warrior, mage = (pool(f"Metadata/Monsters/Skeletons/PlayerSummoned/Skeleton{x}") for x in ("WarriorPlayerSummoned", "StormMagePlayerSummoned_"))
    assert (warrior.armour, warrior.energy_shield) == (221, 0)  # ratio 50: 2.5 times the 89 of a type without
    assert (mage.armour, mage.life, mage.energy_shield) == (89, 399, 70)


def test_a_companion_takes_its_share_before_the_player():
    out = score("WolfPackPlayer", WOLF)
    held = score("WolfPackPlayer", WOLF, ("companion_takes_%_damage_before_you", 30))
    assert held.player["companion_share_pct"] == 30 and held.player["time_to_death"] > out.player["time_to_death"]
    assert score("RaiseZombiePlayer", ZOMBIE, ("companion_takes_%_damage_before_you", 30)).player["companion_share_pct"] == 0


def test_the_player_beside_the_minions_dies_when_the_survival_count_says():
    # 200 a second, half of it past 3000 Energy Shield: 1000 Life lasts 10 s
    hit, pools = incoming.Hit((("physical", 200.0),), 0, hit_rate=1.0), incoming.Defences(1000, 3000)
    for bypass, seconds in (((), 20), ((("physical", 50),), 10), ((("physical", 100),), 5)):
        p = incoming.mitigated(pools, bypass=bypass)
        assert ms.player_life(p, hit, SCORER.rules) == incoming.survival(p, hit, 60.0, rules=SCORER.rules).time_to_death == seconds


def test_the_defences_of_a_player_whose_hit_is_not_scored_keep_the_bypass(monkeypatch):
    import test_hit_rules_together as together
    from hand_stat_text import entry
    extra = {together.P.ALL: entry(together.P.ALL, together.TEXT[together.P.ALL], semantic=4)}
    seen, real = [], ms.player_life
    monkeypatch.setattr(ms, "player_life", lambda p, *a, **k: seen.append(p) or real(p, *a, **k))
    monkeypatch.setattr(tcs, "NODES", (*tcs.NODES, (60, [(together.P.ALL, 30)]), (61, [("base_maximum_energy_shield", 3000)])))
    monkeypatch.setattr(tcs, "passive_snapshot", lambda *nodes: together.passive_snapshot(*nodes, extra=extra))
    s = make()
    s.replay.hit_rules = True
    monkeypatch.setattr(s, "_score", lambda *a, _real=s._score: dataclasses.replace(_real(*a[:2], {}), status="refused", reasons=("t",)))  # the probe stays empty
    out = s.score_minions(build(nodes=(60, 61)), ENEMY, ms.Scenario("RaiseZombiePlayer", 10, ZOMBIE, enemy_level=20))
    assert out.status == "scored" and seen and all(dict(p.bypass) == dict.fromkeys(together.P.TYPES, 30) for p in seen)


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
    out = score("SummonSpectrePlayer", None, ("minion_damage_+%", 50), ("minion_maximum_life_+%", 20), ("minion_resummon_speed_+%", 25),
                supports=("SupportFeedingFrenzyPlayer",))
    assert out.factors == {"damage": F(195, 100) * F(5, 4), "attack_speed": 1, "life": F(6, 5)} and out.revive_s == 6
    assert out.minion is None and out.minion_dps is None and out.dps == out.player_dps
    assert any("its monster is one of 1711 the client allows; declare Scenario.variety" in n for n in out.notes)


def test_the_client_link_gives_the_variety():
    assert score("SummonSkeletalWarriorsPlayer", None, count=2).minion["variety"] == WARRIOR
    assert score("SummonSkeletalWarriorsPlayer", None, count=2).dps == score("SummonSkeletalWarriorsPlayer", WARRIOR, count=2).dps


def test_it_needs_its_snapshots_and_changes_no_other_score():
    plain = tcs.scorer()
    with pytest.raises(ValueError, match="needs the minions"):
        plain.score_minions(build(), ENEMY, ms.Scenario("RaiseZombiePlayer", 10))
    with pytest.raises(TypeError):
        SCORER.score_minions(build(), ENEMY, None)
    assert SCORER.score(build(), profile()).digest == plain.score(build(), profile()).digest
    assert score().rule == SCORER.rule + "+minions" and score().digest == score().digest


# ---- every claim moves a result --------------------------------------------------------------------------------------------------

# The client's link gives the variety; a spectre's is an input of the build, as its gem is. A stat claimed modeled must move a result without any declared state, count,
# enemy level, command or shades.
CASES = [("SummonSkeletalFrostMagesPlayer", {"count": 2}), ("SummonSkeletalBrutesPlayer", {}), ("RaiseZombiePlayer", {}), ("WolfPackPlayer", {"count": 1}), ("SummonSkeletalWarriorsPlayer", {"count": 3}),
         ("SummonSkeletalSnipersPlayer", {"count": 3, "command": "GasShotSkeletonSniperMinion"}),
         ("SummonSpectrePlayer", {"variety": V + "Ghouls/Ghoul"}), ("RagingSpiritsPlayer", {}), ("RaiseZombiePlayer", {"shades": ("CreateShadePlayer", 1, ()), "enemy": FAST}),
         ("SummonSkeletalWarriorsPlayer", {"count": 6, "player": build(buffs=(BuffSkill("PainOfferingPlayer", 10),))}),
         ("SummonSkeletalWarriorsPlayer", {"count": 6, "player": build(buffs=(BuffSkill("PainOfferingPlayer", 10),)), "offerings_hit": True})]
HIT_SPIKES = set(mm.SPIKE_LIFE)  # move the score with the enemy input offerings_hit only
DECIDED = {"conditions": mm.CONDITIONS - {mm.OFFERINGS}}  # a build with offerings decides that one itself
HELD = {"conditions": mm.CONDITIONS, "counts": {c: 100 for c in mm.COUNTS}, "enemy_level": 20}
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
        skill, kw = CASES[case]
        o = score(skill, kw.get("variety"), *stats, **{**{k: v for k, v in kw.items() if k != "variety"}, **(HELD if held else {"enemy_level": None}), **(DECIDED if held and "player" in kw else {})})
        s = o.minion["survival"]
        _seen[key] = (o.dps, o.dps_attacked, o.damage_per_summon, o.limit, o.revive_s, s["seconds"], s["taken_per_hit"], s["life"], o.spirit,
                      o.player["time_to_death"])
    return _seen[key]


def moves(stat, held):
    """held: with every state and count, and the cases that declare a command or shades; else only what the build and its summon give."""
    beside = (WITH[stat],) if stat in WITH else ()
    cases = [c for c, (_, kw) in enumerate(CASES) if held or not {"command", "shades", *(() if stat in HIT_SPIKES else ("offerings_hit",))} & set(kw)]
    return any(result(c, beside + ((stat, v),), held) != result(c, beside, held) for v in (30, 200) for c in cases)


@pytest.mark.parametrize("which", [0, 1])
def test_every_claimed_stat_moves_a_result(which):
    """A mod (0) or support (1) stat claimed modeled moves a result of some build as it is; a declared one with its state or count."""
    dead = [k for k, (status, _) in mm.claims()[which].items() if status != "missing" and k not in DIRECT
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
        if stat in mm.COMMAND_SKILL or stat in mm.KIND_STATS:  # tests/unit/test_minion_effects.py, tests/unit/test_minion_kinds.py
            continue
        field, _ = mm.SKILL[stat]
        if stat in minion_own.SKILL_STATS:  # read by the score of the minion's own stats: tests/unit/test_minion_monsters.py
            continue
        for s in users:
            level = next((dict(row) for _, row in s.level_stats if stat in dict(row)), {})
            m = mm.read(DATA, MODEL, s, [], facts=FACTS, level_stats={**dict(s.constants), **{k: 1 for k in s.implicit}, **level})
            assert m.get(field) or m.lists.get(field), (s.id, stat)


# ---- the coverage status: every minion kind a stat reaches ------------------------------------------------------------------------

LINKED = json.loads((ROOT / "docs/evidence/MINIONS/links.json").read_text(encoding="utf-8"))["skills"]
SUMMONS = [s["id"] for s in LINKED if s["summon"]]
LEFT_OUT = json.loads((ROOT / "docs/evidence/GEM-LEVELS/reach.json").read_text(encoding="utf-8"))["left_out"]
REACH = Reach(DATA, SUMMONS, MODEL, MONSTERS, LEFT_OUT, SKILLS, SURVEY)


CHOSEN = {"SummonSpectrePlayer", "SummonBeastPlayer", "SoulCrystalPlayer", "AncestralSpiritsPlayer"}  # the player chooses the monster


def test_a_stat_is_partial_while_a_kind_it_reaches_is_not_scored():
    assert len(REACH.kinds) == 49  # 62 summons less 9 that make shades, 2 that make no minion and 2 no player can get
    # a gem minion counts for a speed once every gem of that sort is scored
    status, why = REACH.status("minion_attack_speed_+%")
    assert status == "partial" and why.startswith("scored for 24 of 32 minion kinds (4 have monsters that are not scored, 4 use gems of which the hit model refuses some); the attacks scored for 1218 of 2195 monsters")
    scored, kinds = REACH.of("minion_attack_speed_+%")
    assert set(kinds) - set(scored) == {"ChayulaClonePlayer", "SpiritVesselPlayer", "SquireCompanionPlayer", "SummonMercenaryCompanionPlayer", *CHOSEN}
    status, why = REACH.status("minion_attack_speed_+%_per_rage", "modeled_declared", "declared")
    assert status == "partial" and why.endswith("; declared")


def test_a_stat_is_modeled_when_every_kind_it_reaches_is_scored():
    """All but the kinds whose monster the player chooses: each of its monsters counts."""
    status, why = REACH.status("minion_damage_+%")
    scored, kinds = REACH.of("minion_damage_+%")
    assert status == "partial" and len(kinds) == 46 and set(kinds) - set(scored) == CHOSEN and "the damage scored for 803 of 2356 monsters" in why
    assert not {"SummonSkeletalClericsPlayer", "SoulOfferingPlayer", "PainOfferingPlayer"} & set(kinds)  # their effects deal no damage
    # a kind no hit can damage has no survival to change
    assert len(REACH.of("minion_maximum_life_+%")[1]) == 36 and not {"RavenousSwarmPlayer", "HydraPlayer"} & set(REACH.of("minion_maximum_life_+%")[1])
    status, why = REACH.status("minion_maximum_life_+%")
    assert status == "partial" and why.startswith("report-only for 3 of 36 minion kinds (SoulCrystalPlayer, SummonBeastPlayer, SummonSpectrePlayer): the damage of some of their monsters is not scored")
    assert REACH.status("temporary_minion_limit_+") == ("modeled", "")
    assert REACH.status("spectre_maximum_life_+%")[0] == "partial" and "the damage scored for 1582 of 1619 monsters" in REACH.status("spectre_maximum_life_+%")[1]
    assert REACH.status("minion_damage_+%_per_rage", "modeled_declared", "declared")[0] == "partial"
    assert REACH.status("temporary_minion_limit_+", "modeled_declared", "declared")[0] == "modeled_declared"


def test_a_stat_of_kinds_that_are_all_scored_stays_modeled():
    for stat in ("zombie_physical_damage_+%_final", "zombie_maximum_life_+", "number_of_zombies_allowed_+%", "base_number_of_zombies_allowed",
                 "reservation_efficiency_+%_of_minion_skills", "minion_damage_increases_and_reductions_also_affects_you"):
        assert REACH.status(stat) == ("modeled", ""), stat
    assert REACH.status("shade_maximum_life_+%", "modeled_declared", "x") == ("modeled_declared", "x")
    assert REACH.status("minion_accuracy_rating_+%", "missing", "x") == ("missing", "x")


def test_an_attack_stat_does_not_reach_a_kind_that_only_casts():
    kinds = REACH.of("minion_attack_speed_+%")[1]
    assert "SummonSkeletalFrostMagesPlayer" not in kinds and {"SummonFireDjinnPlayer", "SummonSpectrePlayer"} <= set(kinds)
    assert "SummonSkeletalFrostMagesPlayer" in REACH.of("minion_attack_and_cast_speed_+%")[1]


def test_a_skills_own_stat_depends_on_its_own_minion():
    for skill, stat, status in (("RaiseZombiePlayer", "base_skill_effect_duration", "modeled"), ("AncestralSpiritsPlayer", "minion_1%_damage_+%_per_X_player_strength", "modeled_declared"),
                                ("ManifestWeaponPlayer", "minion_1%_damage_+%_per_X_player_strength", "modeled"),
                                ("SquireCompanionPlayer", "active_skill_minion_damage_taken_+%_final", "modeled_declared"),
                                ("SummonSkeletalStormMagesPlayer", "skill_desired_amount_override", "modeled")):
        assert REACH.skill_status(skill, stat)[0] == status, (skill, stat)


class Harmless(Reach):
    """As if the damage of no kind were scored."""

    def has_dps(self, skill):
        return False


def test_a_level_that_sets_unscored_damage_is_partial():
    without = Harmless(DATA, SUMMONS, MODEL, MONSTERS, LEFT_OUT, SKILLS, SURVEY)
    for skill, stat in (("SquireCompanionPlayer", "mercenary_companion_level_equals_player_level_minus_1"),
                        ("SummonMercenaryCompanionPlayer", "mercenary_companion_level")):
        assert without.skill_status(skill, stat) == ("partial", "report-only: the level also sets the damage, which is not scored")
    assert without.status("zombie_maximum_life_+")[1] == "report-only for 1 of 1 minion kinds (RaiseZombiePlayer): their damage is not scored"


def test_survival_claims_rise_with_the_damage_and_a_chosen_monster_stays_declared():
    done = REACH
    assert done.status("zombie_maximum_life_+")[0] == "modeled" and "AncestralSpiritsPlayer" in done.of("minion_maximum_life_+%")[0]  # all four are scored
    assert done.skill_status("SquireCompanionPlayer", "mercenary_companion_level_equals_player_level_minus_1")[0] == "modeled_declared"  # its gems are declared
    assert done.skill_status("AncestralSpiritsPlayer", "display_modifiers_to_totem_life_effect_these_minions")[0] == "modeled_declared"
    assert done.skill_status("ManifestWeaponPlayer", "minion_1%_damage_+%_per_X_player_strength")[0] == "modeled"


def test_the_status_falls_when_a_kind_loses_its_damage():
    """The claims follow the data: without an effect of the zombie's no minion stat is modeled."""
    zombie = DATA.variety_of("RaiseZombiePlayer")
    less = dataclasses.replace(DATA, varieties={**DATA.varieties, zombie: dataclasses.replace(DATA.variety(zombie), effects=("DoLiterallyNothing",))})
    reach = Reach(less, SUMMONS, MODEL, MONSTERS, LEFT_OUT, SKILLS, SURVEY)
    assert "RaiseZombiePlayer" not in reach.of("minion_maximum_life_+%")[0] and reach.status("minion_maximum_life_+%")[0] == "partial"
    assert reach.status("zombie_maximum_life_+")[0] == "partial"


def test_a_build_from_score_gems_refuses():
    out = SCORER.score_minions(dataclasses.replace(build(), level_final=True), ENEMY, ms.Scenario("RaiseZombiePlayer", 10, ZOMBIE, enemy_level=20))
    assert out.status == "refused" and "adds the gem levels itself" in out.reasons[0]
