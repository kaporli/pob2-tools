"""Buffs and persistent effects granted by skills (#320). Synthetic client tables; expected values stated in each test."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
from test_client_score import attack_engine, bare, build, scorer  # noqa: E402

from pob2opt.catalog import skill_buffs as sb  # noqa: E402
from pob2opt.catalog import stat_text  # noqa: E402
from pob2opt.combat import buffs as B  # noqa: E402
from pob2opt.combat import uptime as up  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

TYPES = ["Buff", "Persistent", "Aura", "Banner", "AppliesCurse", "Herald", "GeneratesRemnants", "Spell", "Chaos", "IsBlasphemy", "AND"]
SKILL_CSD = {
    "war": '''description
	1 base_skill_buff_attack_damage_+%_final_to_apply
	2
		1|# "Aura grants {0}% more [Attack] damage"
		#|-1 "Aura grants {0}% less [Attack] damage" negate 1
description
	1 base_skill_buff_banner_accuracy_+%_to_apply
	1
		# "Aura grants {0}% increased [Accuracy|Accuracy Rating]"
description
	1 base_skill_effect_duration
	1
		# "Banner duration is {0} seconds" milliseconds_to_seconds_2dp_if_required 1
''',
    "flam": '''description
	1 base_skill_buff_fire_damage_resistance_%_to_apply
	1
		# "[Curse] inflicts {0:+d}% to [Fire] Resistance"
''',
    "despair": '''description
	1 base_skill_buff_chaos_damage_resistance_%_to_apply
	1
		# "[Curse] inflicts {0:+d}% to [Chaos|Chaos] Resistance"
''',
}
GEM_CSD = '''description
	1 support_attack_damage_spirit_cost_attack_damage_+%_on_low_life
	2
		1|# "Deal {0}% increased [Attack] Damage while on [LowLife|Low Life] while a Supported Skill is active"
		#|-1 "Deal {0}% reduced [Attack] Damage while on [LowLife|Low Life] while a Supported Skill is active" negate 1
description
	1 remnant_effect_+%
	1
		# "[Remnant|Remnants] from Supported Skills have {0}% increased effect"
'''
POPUPS = {
    "FlamesOfChayula": "Flames of Chayula are Remnants that grant:\r\nRed Flames of Chayula leech Life\r\nBlue Flames of Chayula leech Mana\r\nPurple Flames of Chayula provide a stacking [Buff] granting 7% of damage as "
                       "extra [Chaos] damage for 8 seconds, and stacks up to 10 times.",
    "PurpleFlamesOfChayula": "Purple Flames of Chayula provide a stacking [Buff] granting 7% of damage as extra [Chaos] damage. Stacks up to 10 times.",
    "Curse": "Curses significantly Debuff targets. By default a target can have one Curse on them at a time.\r\n\r\n15% less Curse effect on Magic monsters / 30% less Curse effect on Rare monsters / 50% less Curse effect on Unique monsters",
    "Withered": "Withered applies 5% increased Damage Over Time Taken, and can be inflicted up to 10 times.",
}
STATS = ["breach_flame_chaos_addition_%", "remnant_effect_+%", "base_skill_buff_attack_damage_+%_final_to_apply",
         "base_skill_buff_banner_accuracy_+%_to_apply", "base_skill_effect_duration",
         "base_skill_buff_chaos_damage_resistance_%_to_apply", "support_blasphemy_curse_effect_+%_final", "curse_effect_+%",
         "support_attack_damage_spirit_cost_attack_damage_+%_on_low_life", "aura_effect_+%", "skill_withering_presence_frequency_ms",
         "breach_flame_spawn_rate_ms", "can_only_spawn_purple_flame_of_chayula_remnants", "can_only_spawn_blue_flame_of_chayula_remnants",
         "can_only_spawn_red_flame_of_chayula_remnants", "chance_%_to_create_additional_remnant",
         "created_remnants_have_%_chance_to_duplicate_pick_up_results", "breach_flame_effects_doubled", "number_of_additional_curses_allowed",
         "curse_ignores_curse_limit", "skill_curses_cannot_apply_to_targets_above_level", "base_skill_buff_fire_damage_resistance_%_to_apply",
         "war_banner_aura_effect_+%"]


def tables(breach_effect=44):
    """Tables as `read_files` decodes them: references are row numbers."""
    ix = {n: i for i, n in enumerate(STATS)}
    t = lambda *names: [TYPES.index(n) for n in names]  # noqa: E731
    sets = [  # 0 breach, 1 war banner, 2 despair, 3 withering presence, 4 blasphemy support, 5 curse effect, 6 direstrike, 7 interlude
        {"Id": "IntoTheBreachPlayer", "ImplicitStats": [], "ConstantStats": [ix["breach_flame_chaos_addition_%"]], "ConstantStatsValues": [7]},
        {"Id": "WarBannerPlayer", "ImplicitStats": [], "ConstantStats": [], "ConstantStatsValues": []},
        {"Id": "DespairPlayer", "ImplicitStats": [], "ConstantStats": [], "ConstantStatsValues": []},
        {"Id": "WitheringPresencePlayer", "ImplicitStats": [], "ConstantStats": [], "ConstantStatsValues": []},
        {"Id": "SupportBlasphemyPlayer", "ImplicitStats": [], "ConstantStats": [], "ConstantStatsValues": []},
        {"Id": "SupportCurseEffectPlayer", "ImplicitStats": [], "ConstantStats": [ix["curse_effect_+%"]], "ConstantStatsValues": [25]},
        {"Id": "SupportDirestrikePlayerTwo", "ImplicitStats": [],
         "ConstantStats": [ix["support_attack_damage_spirit_cost_attack_damage_+%_on_low_life"]], "ConstantStatsValues": [70]},
        {"Id": "SupportInterludePlayerTwo", "ImplicitStats": [], "ConstantStats": [ix["remnant_effect_+%"]], "ConstantStatsValues": [40]},
        {"Id": "FlammabilityPlayer", "ImplicitStats": [], "ConstantStats": [], "ConstantStatsValues": []},
        {"Id": "SupportAdditionalRemnantPlayer", "ImplicitStats": [], "ConstantStats": [ix["chance_%_to_create_additional_remnant"]],
         "ConstantStatsValues": [25]}]

    def level(ss, lv, **stats):
        return {"StatSet": ss, "GemLevel": lv, "AdditionalStats": [ix[k] for k in stats], "AdditionalStatsValues": list(stats.values()),
                "FloatStats": [], "FloatStatsValues": []}
    per = [level(0, 1, **{"remnant_effect_+%": 0, "breach_flame_spawn_rate_ms": 1400}),
           level(0, 18, **{"remnant_effect_+%": breach_effect, "breach_flame_spawn_rate_ms": 1230}),
           level(1, 14, **{"base_skill_buff_attack_damage_+%_final_to_apply": 25, "base_skill_buff_banner_accuracy_+%_to_apply": 50,
                           "base_skill_effect_duration": 10000}),
           level(2, 18, **{"base_skill_buff_chaos_damage_resistance_%_to_apply": -47, "base_skill_effect_duration": 9000,
                           "skill_curses_cannot_apply_to_targets_above_level": 0}),
           level(2, 10, **{"base_skill_buff_chaos_damage_resistance_%_to_apply": -41, "base_skill_effect_duration": 8400,
                           "skill_curses_cannot_apply_to_targets_above_level": 52}),
           level(8, 18, **{"base_skill_buff_fire_damage_resistance_%_to_apply": -35, "skill_curses_cannot_apply_to_targets_above_level": 0}),
           level(3, 18, skill_withering_presence_frequency_ms=1580),
           level(4, 13, **{"support_blasphemy_curse_effect_+%_final": -44}), level(4, 1, **{"support_blasphemy_curse_effect_+%_final": -50})]
    effects = [  # (id, support, set, active skill row, allowed, excluded)
        ("IntoTheBreachPlayer", False, 0, 0, [], []), ("WarBannerPlayer", False, 1, 1, [], []), ("DespairPlayer", False, 2, 2, [], []),
        ("WitheringPresencePlayer", False, 3, 3, [], []),
        ("SupportBlasphemyPlayer", True, 4, None, t("AppliesCurse"), []),
        ("SupportCurseEffectPlayer", True, 5, None, t("AppliesCurse", "IsBlasphemy"), []),
        ("SupportDirestrikePlayerTwo", True, 6, None, t("Persistent", "Buff", "AND"), []),
        ("SupportInterludePlayerTwo", True, 7, None, t("GeneratesRemnants"), []), ("FlammabilityPlayer", False, 8, 4, [], []),
        ("SupportAdditionalRemnantPlayer", True, 9, None, t("GeneratesRemnants"), [])]
    ge = [{"Id": i, "IsSupport": s, "StatSet": st, "AdditionalStatSets": [], "ActiveSkill": a, "AllowedActiveSkillTypes": al,
           "ExcludedActiveSkillTypes": ex} for i, s, st, a, al, ex in effects]
    active = [
        {"Id": "a0", "DisplayedName": "Into the Breach", "ActiveSkillTypes": t("Buff", "Persistent", "GeneratesRemnants"), "StatDescription": "breach.csd"},
        {"Id": "a1", "DisplayedName": "War Banner", "ActiveSkillTypes": t("Banner", "Buff", "Aura"), "StatDescription": "war"},
        {"Id": "a2", "DisplayedName": "Despair", "ActiveSkillTypes": t("Spell", "Chaos", "AppliesCurse"), "StatDescription": "despair"},
        {"Id": "a3", "DisplayedName": "Withering Presence", "ActiveSkillTypes": t("Buff", "Persistent", "Aura", "Chaos"), "StatDescription": "wp"},
        {"Id": "a4", "DisplayedName": "Flammability", "ActiveSkillTypes": t("Spell", "AppliesCurse"), "StatDescription": "flam"}]
    return {"Stats": [{"Id": n, "IsLocal": False, "IsWeaponLocal": False, "Semantic": 1} for n in STATS],
            "ActiveSkillType": [{"Id": n} for n in TYPES], "GrantedEffects": ge, "GrantedEffectStatSets": sets,
            "GrantedEffectStatSetsPerLevel": per, "ActiveSkills": active,
            "BuffDefinitions": [{"Id": "bloodstained_banner_buff_aura", "Name": "War Banner", "Stats": [2], "IsSkillBuff": False, "BuffLimit": 0}],
            "KeywordPopups": [{"Id": k, "Term": k, "Definition": v} for k, v in POPUPS.items()]}


def texts():
    parse = lambda c: {s: e for s, e in stat_text.parse_csd(c).items() if e}  # noqa: E731
    return {"war": parse(SKILL_CSD["war"]), "despair": parse(SKILL_CSD["despair"]), "flam": parse(SKILL_CSD["flam"]), "breach.csd": {}, "wp": {},
            sb.client_stats.SUPPORT_FILES["gem_stat_descriptions"]: parse(GEM_CSD),
            sb.client_stats.SUPPORT_FILES["meta_gem_stat_descriptions"]: {}, sb.GENERIC[0]: {}}


def snapshot(**kw):
    return sb.build(tables(**kw), texts(), POPUPS)


SNAP = snapshot()
PLAIN = F(1)


# ---------------------------------------------------------------- the snapshot

def test_snapshot_keeps_buff_skills_and_the_supports_the_client_admits():
    assert set(SNAP["skills"]) == {"IntoTheBreachPlayer", "WarBannerPlayer", "DespairPlayer", "WitheringPresencePlayer",
                                   "FlammabilityPlayer"}
    assert set(SNAP["supports"]) == {"SupportBlasphemyPlayer", "SupportCurseEffectPlayer", "SupportDirestrikePlayerTwo",
                                     "SupportInterludePlayerTwo", "SupportAdditionalRemnantPlayer"}
    banner = SNAP["skills"]["WarBannerPlayer"]
    assert banner["types"] == ["Banner", "Buff", "Aura"] and [b["id"] for b in banner["buffs"]] == ["bloodstained_banner_buff_aura"]
    assert banner["sets"][0]["levels"]["14"]["base_skill_effect_duration"] == 10000


def test_flames_and_curse_text_are_parsed_from_the_keyword_popups_and_checked_against_the_skill():
    assert SNAP["flames"] == {"per_flame": 7, "maximum": 10, "duration_s": 8, "stat": "breach_flame_chaos_addition_%",
                              "colours": ["Purple", "Blue", "Red"]}
    assert SNAP["curse_limit"] == 1
    assert SNAP["curse_rarity"] == {"Magic": 15, "Rare": 30, "Unique": 50}
    wrong = {**POPUPS, "PurpleFlamesOfChayula": POPUPS["PurpleFlamesOfChayula"].replace("7%", "9%")}
    with pytest.raises(ValueError, match="popup says 9"):
        sb.build(tables(), texts(), wrong)
    with pytest.raises(ValueError, match="recorded wording"):
        sb.build(tables(), texts(), {**POPUPS, "Curse": "Curses."})
    with pytest.raises(ValueError, match="curse limit"):
        sb.build(tables(), texts(), {**POPUPS, "Curse": POPUPS["Curse"].replace("can have one", "can have some")})


def test_load_checks_the_digest_and_the_lexicon():
    assert sb.load(SNAP, content_hash(SNAP)) is SNAP
    with pytest.raises(ValueError):
        sb.load(SNAP, "0" * 64)
    with pytest.raises(ValueError):
        sb.load({**SNAP, "lexicon_sha256": "x"}, content_hash({**SNAP, "lexicon_sha256": "x"}))


# ---------------------------------------------------------------- what a buff changes

def resolve(*buffs, raw=(), rarity="Normal"):
    return B.resolve(SNAP, buffs, raw, rarity)


def test_flames_gain_is_the_percent_of_one_flame_times_the_stacks_with_the_remnant_effect():
    # level 18: 44% remnant effect: floor(7 x 1.44) = 10 per flame
    assert resolve(B.BuffSkill("IntoTheBreachPlayer", 18, stacks=10)).gain == (("DamageGainAsChaos", 100),)
    assert resolve(B.BuffSkill("IntoTheBreachPlayer", 18, stacks=5)).gain == (("DamageGainAsChaos", 50),)
    assert resolve(B.BuffSkill("IntoTheBreachPlayer", 1, stacks=10)).gain == (("DamageGainAsChaos", 70),)
    # + Interlude II (40) + a node (20): 7 x 2.04 = 14.28 -> 14
    got = resolve(B.BuffSkill("IntoTheBreachPlayer", 18, stacks=10, supports=(("SupportInterludePlayerTwo", 1),)),
                  raw=[("passive:1", "remnant_effect_+%", 20)])
    assert got.gain == (("DamageGainAsChaos", 140),)
    assert got.report[0]["flames"]["remnant_effect_increased"] == 104 and got.report[0]["flames"]["stacks_basis"] == "declared"
    with pytest.raises(ValueError, match="at most 10"):
        resolve(B.BuffSkill("IntoTheBreachPlayer", 18, stacks=11))
    listed = {x["stat"] for x in resolve(B.BuffSkill("IntoTheBreachPlayer", 18)).report[0]["statements"]}
    assert not listed & {"breach_flame_chaos_addition_%", "remnant_effect_+%", "breach_flame_spawn_rate_ms"}  # read by the Flames rule


def flames(*buffs_args, raw=(), **kw):
    return resolve(B.BuffSkill("IntoTheBreachPlayer", kw.pop("level", 18), *buffs_args, **kw), raw=raw).report[0]["flames"]


def test_flame_supply_ceiling_comes_from_the_spawn_interval_duration_and_purple_share():
    f = flames()
    # 1000 / 1230 ms = 0.813 flames a second, a third purple (the client names three colours and gives no split), 8 s: 2.17 stacks
    assert f["spawn_interval_ms"] == 1230 and f["supply_per_s"] == pytest.approx(1000 / 1230)
    assert f["purple_share"] == pytest.approx(1 / 3) and "model choice" in f["purple_share_basis"]
    assert f["mean_stacks_ceiling"] == pytest.approx(8000 / 1230 / 3)
    assert (f["stacks"], f["stacks_basis"]) == (2, "client supply ceiling, all collected (floor of the mean)")
    assert flames(level=1)["spawn_interval_ms"] == 1400 and flames(level=1)["stacks"] == 1
    # only purple flames (a client stat): the whole supply, 6.5 stacks, and 10 never reached on average
    assert flames(raw=[("passive:2", "can_only_spawn_purple_flame_of_chayula_remnants", 1)])["stacks"] == 6
    assert flames(raw=[("passive:2", "can_only_spawn_blue_flame_of_chayula_remnants", 1)])["stacks"] == 0
    # additional remnants: +25% supply (support) and a duplicated pick up result: +20% stacks
    more = flames(supports=(("SupportAdditionalRemnantPlayer", 1),), raw=[("n", "can_only_spawn_purple_flame_of_chayula_remnants", 1)])
    assert more["supply_per_s"] == pytest.approx(1000 / 1230 * 1.25) and more["stacks"] == 8
    dup = flames(raw=[("n", "can_only_spawn_purple_flame_of_chayula_remnants", 1),
                      ("n", "created_remnants_have_%_chance_to_duplicate_pick_up_results", 20)])
    assert dup["mean_stacks_ceiling"] == pytest.approx(8000 / 1230 * 1.2) and dup["stacks"] == 7
    # doubled effect and duration on you (client text): twice the percent of a flame, twice the duration
    twice = flames(raw=[("n", "breach_flame_effects_doubled", 1)])
    assert twice["doubled"] and twice["duration_s"] == 16 and twice["per_flame_percent"] == 20


def test_collected_share_scales_the_supply_and_a_share_above_the_client_ceiling_is_refused():
    assert flames(collect=0.5, raw=[("n", "can_only_spawn_purple_flame_of_chayula_remnants", 1)])["stacks"] == 3
    assert flames(collect=0, raw=[("n", "can_only_spawn_purple_flame_of_chayula_remnants", 1)])["stacks"] == 0
    for bad in (1.01, -0.1, True):
        with pytest.raises(ValueError, match="ceiling|nonnegative|collect"):
            B.BuffSkill("IntoTheBreachPlayer", 18, collect=bad)
    with pytest.raises(ValueError):
        B.BuffSkill("IntoTheBreachPlayer", 18, collect=0.5, stacks=3)


def test_aura_rows_come_from_the_client_text_and_scale_with_aura_effect():
    got = resolve(B.BuffSkill("WarBannerPlayer", 14))
    assert [(r["name"], r["kind"], r["value"], r["tags_required"]) for r in got.rows] == [
        ("Damage", "MORE", 25, ("Attack",)), ("Accuracy", "INC", 50, ())]
    assert got.report[0]["buff_definitions"] == ["bloodstained_banner_buff_aura"]
    more = resolve(B.BuffSkill("WarBannerPlayer", 14), raw=[("passive:1", "aura_effect_+%", 20)])
    assert [r["value"] for r in more.rows] == [30, 60]  # 25 x 1.2, 50 x 1.2


def test_statements_without_a_buff_phrase_are_listed_unread():
    got = resolve(B.BuffSkill("WarBannerPlayer", 14))
    unread = [s for s in got.report[0]["statements"] if not s["read"]]
    assert [s["stat"] for s in unread] == ["base_skill_effect_duration"]
    assert "no buff phrase" in unread[0]["why"]


def test_support_on_a_buff_skill_gives_its_row_and_the_while_active_tail_is_not_a_condition():
    got = resolve(B.BuffSkill("WitheringPresencePlayer", 18, supports=(("SupportDirestrikePlayerTwo", 1),)))
    (row,) = got.rows
    assert (row["source"], row["name"], row["kind"], row["value"], row["tags_required"], row["requires"]) == (
        "buff:WitheringPresencePlayer:SupportDirestrikePlayerTwo", "Damage", "INC", 70, ("Attack",), ("while on Low Life",))
    assert row["uptime_source"] == B.TAIL_NOTE


def test_a_support_the_client_does_not_admit_is_refused():
    with pytest.raises(ValueError, match="do not admit"):
        resolve(B.BuffSkill("DespairPlayer", 18, supports=(("SupportDirestrikePlayerTwo", 1),)))
    with pytest.raises(ValueError, match="not a support of buff skills"):
        resolve(B.BuffSkill("DespairPlayer", 18, supports=(("SupportNope", 1),)))
    with pytest.raises(ValueError, match="not a buff skill"):
        resolve(B.BuffSkill("NopePlayer", 1))
    with pytest.raises(ValueError, match="no level 99"):
        resolve(B.BuffSkill("DespairPlayer", 99))


def test_curse_takes_whole_resistance_points_off_the_enemy_scaled_by_effect_and_rarity():
    despair = lambda *sup, **kw: dict(resolve(B.BuffSkill("DespairPlayer", 18, supports=sup), **kw).enemy)["chaos"]  # noqa: E731
    heightened, blasphemy = ("SupportCurseEffectPlayer", 1), ("SupportBlasphemyPlayer", 13)
    assert despair() == 47
    assert despair(heightened) == 59                              # 47 x 1.25 = 58.75
    assert despair(blasphemy) == 26                               # 47 x 0.56 = 26.32
    assert despair(rarity="Unique") == 24                         # 47 x 0.5 = 23.5, half up
    assert despair(blasphemy, heightened, rarity="Unique") == 16  # 47 x 0.56 x 1.25 x 0.5 = 16.45
    assert despair(rarity="Magic") == 40                          # 47 x 0.85 = 39.95
    with pytest.raises(ValueError, match="rarity"):
        resolve(B.BuffSkill("DespairPlayer", 18), rarity="Boss")


def test_a_buff_listed_twice_and_bad_arguments_are_refused():
    with pytest.raises(ValueError, match="twice"):
        resolve(B.BuffSkill("WarBannerPlayer", 14), B.BuffSkill("WarBannerPlayer", 14))
    for kw in ({"stacks": -1}, {"uptime": 2}, {"rate": -1}, {"stacks": 1, "uptime": 0.5}, {"expiry": "x"}, {"supports": (("A",),)}):
        with pytest.raises(ValueError):
            B.BuffSkill("WarBannerPlayer", 14, **kw)
    with pytest.raises(TypeError):
        B.resolve(SNAP, ("x",), (), "Normal")


def test_only_the_curse_limit_of_curses_apply_the_strongest_or_the_declared_ones():
    both = (B.BuffSkill("DespairPlayer", 18), B.BuffSkill("FlammabilityPlayer", 18))
    got = B.resolve(SNAP, both)
    assert dict(got.enemy) == {"chaos": 47} and got.report[0]["curse_limit"] == 1  # 47 > 35: the strongest
    assert got.report[1]["applied"] is False and "not the strongest" in got.report[1]["not_applied_because"]
    pick = B.resolve(SNAP, both, curses=("FlammabilityPlayer",))
    assert dict(pick.enemy) == {"fire": 35} and "not among the declared" in pick.report[0]["not_applied_because"]
    # an additional curse allowed (a build stat) lets both apply; the declared list may not exceed the limit
    two = B.resolve(SNAP, both, raw=[("passive:3", "number_of_additional_curses_allowed", 1)])
    assert dict(two.enemy) == {"chaos": 47, "fire": 35} and two.report[0]["curse_limit"] == 2
    with pytest.raises(ValueError, match="at most 1"):
        B.resolve(SNAP, both, curses=("DespairPlayer", "FlammabilityPlayer"))
    with pytest.raises(ValueError, match="name each curse"):
        B.resolve(SNAP, both, curses=("WarBannerPlayer",))

def test_a_curse_level_cap_is_checked_against_the_enemy_level():
    low = B.BuffSkill("DespairPlayer", 10)
    with pytest.raises(ValueError, match="declare enemy_level"):
        B.resolve(SNAP, (low,))
    assert dict(B.resolve(SNAP, (low,), enemy_level=52).enemy) == {"chaos": 41}
    over = B.resolve(SNAP, (low,), enemy_level=53)
    assert over.enemy == () and "above the curse's level cap 52" in over.report[0]["not_applied_because"]
    assert dict(B.resolve(SNAP, (B.BuffSkill("DespairPlayer", 18),), enemy_level=90).enemy) == {"chaos": 47}  # cap 0: none
    assert B.duration_s(SNAP, low) == 8.4 and B.duration_s(SNAP, B.BuffSkill("DespairPlayer", 18)) == 9
    with pytest.raises(ValueError, match="enemy_level"):
        B.resolve(SNAP, (low,), enemy_level=0)


# ---------------------------------------------------------------- uptime

def test_states_of_always_on_buffs_are_one_state():
    (st,) = B.states(SNAP, (B.BuffSkill("WarBannerPlayer", 14), B.BuffSkill("DespairPlayer", 18)))
    assert st.probability == 1 and len(st.buffs) == 2


def test_timed_buff_is_on_for_its_client_duration_after_each_use_and_declared_share_is_used_as_given():
    on, off = B.states(SNAP, (B.BuffSkill("WarBannerPlayer", 14, rate=0.05),))
    assert on.probability == pytest.approx(1 - 2.718281828459045 ** -0.5)  # 10 s x 0.05 per second, duration from the client stat
    assert on.probability + off.probability == pytest.approx(1) and off.buffs == ()
    on, off = B.states(SNAP, (B.BuffSkill("WarBannerPlayer", 14, uptime=0.25),))
    assert (on.probability, off.probability) == (0.25, 0.75)
    assert B.duration_s(SNAP, B.BuffSkill("DespairPlayer", 18)) == 9


def test_flame_stacks_are_a_capped_poisson_count_over_the_client_duration():
    rate = 1000 / 1230 / 3 * 0.75  # supply x purple share x the declared share collected
    states = B.states(SNAP, (B.BuffSkill("IntoTheBreachPlayer", 18, collect=0.75),))
    pmf = up.distribution(rate, 0.0, 8.0, 10, "independent")
    assert [s.buffs[0].stacks for s in states] == list(range(11))
    assert [s.probability for s in states] == pytest.approx(pmf) and sum(s.probability for s in states) == pytest.approx(1)
    states = B.states(SNAP, (B.BuffSkill("IntoTheBreachPlayer", 18, collect=0.75, expiry="shared"),))
    assert states[0].probability == pytest.approx(up.distribution(rate, 0.0, 8.0, 10, "shared")[0])
    dup = B.states(SNAP, (B.BuffSkill("IntoTheBreachPlayer", 18, collect=1),), raw=[("n", "created_remnants_have_%_chance_to_duplicate_pick_up_results", 20)])
    assert [s.probability for s in dup] == pytest.approx(up.distribution(1000 / 1230 / 3, 0.2, 8.0, 10, "independent"))


def test_joint_states_multiply_and_too_many_are_refused(monkeypatch):
    assert len(B.states(SNAP, (B.BuffSkill("IntoTheBreachPlayer", 18, collect=1.0),))) == 11
    buffs = (B.BuffSkill("WarBannerPlayer", 14, uptime=0.5), B.BuffSkill("DespairPlayer", 18, uptime=0.5),
             B.BuffSkill("WitheringPresencePlayer", 18, uptime=0.5))
    assert len(B.states(SNAP, buffs)) == 8
    monkeypatch.setattr(up, "MAX_STATES", 50)
    with pytest.raises(ValueError, match="buff states"):
        B.states(SNAP, (B.BuffSkill("IntoTheBreachPlayer", 18, collect=1.0), *buffs))


# ---------------------------------------------------------------- the enemy

def test_apply_enemy_adds_points_to_exposure_and_keeps_an_enemy_without_points():
    e = Enemy(10, (("chaos", 0),), 5)
    assert B.apply_enemy(e, ()) is e
    pen = B.apply_enemy(e, (("chaos", F(24)),))
    assert dict(pen.exposure) == {"chaos": 24} and pen.armour == 10
    assert dict(B.apply_enemy(pen, (("chaos", F(6)),)).exposure) == {"chaos": 30}


# ---------------------------------------------------------------- in the score (opt-in, defaults unchanged)

def buff_scorer(snap=SNAP, **kw):
    engine, costs = attack_engine(**kw)
    return cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, buffs=snap)


def test_without_buffs_the_score_and_its_digest_are_unchanged_and_the_rule_names_the_opt_in():
    plain = scorer().score(build(), bare())
    with_snapshot = buff_scorer().score(build(), bare())
    assert plain.rule + "+buffs" == with_snapshot.rule
    assert {**plain.as_dict(), "rule": "", "digest": ""} == {**with_snapshot.as_dict(), "rule": "", "digest": ""}
    assert "buffs" not in plain.as_dict() and "buffs" not in with_snapshot.as_dict()


def test_a_build_with_buffs_needs_the_snapshot():
    out = scorer().score(build(buffs=(B.BuffSkill("WarBannerPlayer", 14),)), bare())
    assert out.status == "refused" and "no skill buffs snapshot" in out.reasons[0]


def test_war_banner_more_attack_damage_scales_the_dps_by_25_percent():
    s = buff_scorer()
    base = s.score(build(), bare())
    got = s.score(build(buffs=(B.BuffSkill("WarBannerPlayer", 14),)), bare())
    assert got.status == "scored" and got.rule.endswith("+buffs")
    assert got.damage / base.damage == F(125, 100)
    assert ("buff:WarBannerPlayer", "Damage", "MORE", 25) in got.applied
    assert got.buffs["rows"][0][:4] == ["buff:WarBannerPlayer", "Damage", "MORE", 25]


def test_flames_gain_as_chaos_adds_chaos_damage_and_a_curse_removes_chaos_resistance():
    s = buff_scorer()
    base = s.score(build(), bare())
    with_flames = s.score(build(buffs=(B.BuffSkill("IntoTheBreachPlayer", 18, stacks=10),)), bare())
    assert with_flames.damage > base.damage  # 100% of the fire hit again as chaos
    assert with_flames.buffs["skills"][0]["flames"]["gain_as_chaos_percent"] == 100
    resist = cs.EnemyProfile("r", Enemy(0, (("chaos", 60),)), bare().hit, 10.0)
    plain_chaos = s.score(build(buffs=(B.BuffSkill("IntoTheBreachPlayer", 18, stacks=10),)), resist)
    cursed = s.score(build(buffs=(B.BuffSkill("IntoTheBreachPlayer", 18, stacks=10), B.BuffSkill("DespairPlayer", 18))), resist)
    assert cursed.damage > plain_chaos.damage
    assert cursed.buffs["enemy_resistance_points"] == [["chaos", "47"]]


def test_direstrike_needs_low_life_to_apply_and_its_uptime_is_the_declared_condition():
    s = buff_scorer()
    sup = (B.BuffSkill("WitheringPresencePlayer", 18, supports=(("SupportDirestrikePlayerTwo", 1),)),)
    off = s.score(build(buffs=sup), bare())
    low = s.score(build(buffs=sup, conditions=frozenset({"while on Low Life"})), bare())
    base = s.score(build(), bare())
    assert off.damage == base.damage and low.damage == base.damage * F(170, 100)


def test_buff_states_mix_the_score_by_probability():
    import test_condition_uptime as tcu
    s = buff_scorer()
    s.uptime = tcu.snap()
    scenario = up.Scenario(10.0)
    on = s.score_uptime(build(buffs=(B.BuffSkill("WarBannerPlayer", 14),)), bare(), scenario)
    off = s.score_uptime(build(), bare(), scenario)
    half = s.score_uptime(build(buffs=(B.BuffSkill("WarBannerPlayer", 14, uptime=0.5),)), bare(), scenario)
    assert half.weighted_dps == pytest.approx((on.weighted_dps + off.weighted_dps) / 2)
    assert [p["probability"] for p in half.buff_states] == [0.5, 0.5] and "buff_states" in half.as_dict()
    assert "buff_states" not in off.as_dict()
    # a timed buff takes its duration from the client stat: 10 s at 0.05 uses per second
    timed = s.score_uptime(build(buffs=(B.BuffSkill("WarBannerPlayer", 14, rate=0.05),)), bare(), scenario)
    u = 1 - 2.718281828459045 ** -0.5
    assert timed.weighted_dps == pytest.approx(u * on.weighted_dps + (1 - u) * off.weighted_dps)
