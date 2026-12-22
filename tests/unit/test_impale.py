"""Impale with extraction (#314). Synthetic snapshots; the expected value of each test is stated in it."""
import math
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import client_constants_fixture as cc  # noqa: E402
from test_client_score import ALL_V3, attack_engine, bare, build, v3_entry  # noqa: E402

from pob2opt.catalog import impale as cat  # noqa: E402
from pob2opt.combat import eclipse, impale as imp  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.evaluation import client_score as cs, impale_score as isc  # noqa: E402

IMPALE_TEXT = ("Impale is a [Debuff] inflicted by [Hit|Hits], which stores 30% of the [Premitigation|Pre-mitigation] [Physical] "
               "[Hit|Hit damage] of the Impaling hit as its [BuffMagnitude|Magnitude].\r\n\r\nExtracting Impale from a "
               "[Poison|Poisoned] target erupts, dealing damage equal to 20% of the stored damage.\r\n\r\nBy default, a maximum "
               "of 20 Impale [Debuff|Debuffs] can be inflicted on a target at once.")
KEYWORDS = {
    "Impale": IMPALE_TEXT,
    "SpectralImpale": "Spectral Impales ... an explosion that deals unscalable [Chaos] damage equal to 60% of the stored "
                      "damage to the target and all other targets within 1.5 metres.",
    "ElectrifiedImpale": "Electrified Impales ... damage equal to 40% of the stored damage to the target within 1.5 metres.",
    "EngulfedInDarkness": "and [Impale|Impaling] them grants the Impaler 1 [Darkness] up to 50 times per second.",
    "Surpassing": "Surpassing 215% ...",
}
CONSTANTS = {"ImpalePercentage": (30, 100), "ImpaleMaximumStacks": (20, 1), "BaseImpaleAOERadius": (15, 1),
             "PoisonImpaleAoEDamagePercentage": (20, 100), "SpectralImpaleAoEDamagePercentage": (60, 100),
             "ElectrifiedImpaleAoEDamagePercentage": (40, 100),
             "ElectrifiedImpaleAOEMoreElectrocutionBuildup": (800, 1),
             "DarknessPerInflictedImpaleOnEngulfedInDarknessEnemies": (1, 1), "MaximumDarknessPerSecondFromImpale": (5000, 1)}


def tables(**over):
    consts = {**CONSTANTS, **over.pop("constants", {})}
    t = {"Stats": [{"Id": s} for s in ("impale_magnitude_+%", "inflict_impale_X_times_on_hit", "other", "impales_are_spectral")],
         "GameConstants": [{"Id": k, "Value": v, "Divisor": d} for k, (v, d) in consts.items()],
         "KeywordPopups": [{"Id": k, "Term": k, "Definition": v} for k, v in {**KEYWORDS, **over.pop("keywords", {})}.items()],
         "BuffDefinitions": [{"Id": "impaled_debuff", "Description": "Impaled"}, {"Id": "engulfed_in_darkness", "Description": "E"}],
         "GrantedEffects": [{"Id": "Whirl", "IsSupport": False, "StatSet": 0}, {"Id": "Sup", "IsSupport": True, "StatSet": 1}],
         "GrantedEffectStatSets": [{"Id": "WhirlSet", "ImplicitStats": [], "ConstantStats": [1, 0],
                                    "ConstantStatsValues": [1, 200]},
                                   {"Id": "LevelSet", "ImplicitStats": [3], "ConstantStats": [], "ConstantStatsValues": []}],
         "GrantedEffectStatSetsPerLevel": [
             {"StatSet": 1, "GemLevel": 1, "FloatStats": [1], "BaseResolvedValues": [3], "AdditionalStats": [],
              "AdditionalStatsValues": []},
             {"StatSet": 1, "GemLevel": 2, "FloatStats": [1], "BaseResolvedValues": [4], "AdditionalStats": [],
              "AdditionalStatsValues": []}]}
    t.update(over)
    return t


def snapshot(**over):
    return cat.build("\t1 impale_magnitude_+%\n\t\tdescription\n\t\t1 \"{0}% increased [Impale] Magnitude\"\n", tables(**over))


RULES = imp.rules(snapshot())


def src(name="a", rate=1, hit=100, physical=1000, stats=None, **kw):
    return imp.Source(name, F(rate), F(hit), F(physical), stats or imp.Stats(on_hit=1), **kw)


# ---------------------------------------------------------------- the snapshot

def test_the_snapshot_reads_the_constants_and_checks_each_number_against_its_popup():
    s = snapshot()
    assert RULES == imp.Rules(F(3, 10), 20, F(1, 5), F(3, 5), F(2, 5), F(3, 2), 1, F(50), F(800))
    assert s["stats"]["impale_magnitude_+%"] == "{0}% increased [Impale] Magnitude"
    assert s["base_duration"] is None and "no client source" in s["base_duration_note"]
    with pytest.raises(ValueError, match="ImpalePercentage"):
        snapshot(constants={"ImpalePercentage": (25, 100)})
    with pytest.raises(ValueError, match="MaximumDarknessPerSecondFromImpale"):
        snapshot(constants={"MaximumDarknessPerSecondFromImpale": (4000, 1)})
    with pytest.raises(ValueError, match="MaximumDarknessPerSecondFromImpale"):
        snapshot(constants={"MaximumDarknessPerSecondFromImpale": (3000, 1)})  # 50 a minute reading, not 50 a second
    with pytest.raises(ValueError, match="MaximumDarknessPerSecondFromImpale"):
        snapshot(constants={"MaximumDarknessPerSecondFromImpale": (50, 1)})
    assert s["darkness_cap_unit"]["divisor"] == 100 and s["constants"]["ElectrifiedImpaleAOEMoreElectrocutionBuildup"]["value"] == 800
    short = tables()
    short["KeywordPopups"] = short["KeywordPopups"][:2]
    with pytest.raises(ValueError, match="KeywordPopups missing"):
        cat.build("", short)


def test_skill_stat_sets_keep_constants_and_per_level_values():
    s = snapshot()["skills"]
    assert s["WhirlSet"] == {"effects": ["Whirl"], "constants": {"impale_magnitude_+%": 200, "inflict_impale_X_times_on_hit": 1},
                             "levels": {}}
    assert s["LevelSet"]["constants"] == {"impales_are_spectral": None}
    assert s["LevelSet"]["levels"] == {"inflict_impale_X_times_on_hit": {"1": 3, "2": 4}}
    assert isc.skill_rows(snapshot(), "LevelSet", 2) == [("skill:LevelSet", "impales_are_spectral", None),
                                                        ("skill:LevelSet", "inflict_impale_X_times_on_hit", 4)]


def test_load_refuses_a_changed_snapshot():
    s = snapshot()
    from pob2opt.domain.identity import content_hash
    assert cat.load(s, content_hash(s)) is s
    with pytest.raises(ValueError):
        cat.load({**s, "constants": {}}, content_hash(s))


# ---------------------------------------------------------------- stats

def test_stats_add_counts_and_read_magnitude_stats_and_flags():
    rows = [("skill", "inflict_impale_X_times_on_hit", 1), ("skill", "active_skill_impale_magnitude_+%_final", 200),
            ("item", "local_hits_with_this_weapon_inflict_X_impales", 5), ("node", "impale_magnitude_+%", 20),
            ("node", "impale_magnitude_+%", 30), ("node", "number_of_additional_maximum_impale_stacks", 5),
            ("node", "extract_up_to_X_additional_impale_stacks_on_hit", 1), ("item", "impales_are_spectral", None),
            ("node", "spell_impale_magnitude_+%", 100), ("node", "virtual_impale_magnitude_+%", 999),
            ("node", "impales_cannot_be_called", 1), ("node", "life", 5)]
    s = imp.read_stats(rows)
    assert (s.on_hit, s.inc_pct, s.more_pct, s.extra_stacks, s.extra_extract) == (6, 50, (F(200),), 5, 1)
    assert s.kind == "spectral" and s.unmodelled == ("impales_cannot_be_called",)
    assert imp.read_stats(rows, spell=True).inc_pct == 150  # the spell stat applies only to a spell


def test_the_conditional_magnitude_stats_follow_their_context():
    rows = [("n", "impale_inflicted_by_two_handed_weapons_magnitude_+%", 40), ("n", "pinned_enemies_have_impale_magnitude_on_self_+%", 25)]
    assert imp.read_stats(rows).inc_pct == 0
    assert imp.read_stats(rows, two_handed=True, pinned=True).inc_pct == 65


# ---------------------------------------------------------------- application

def test_magnitude_is_thirty_percent_of_the_physical_hit_with_increased_and_more():
    assert imp.magnitude(RULES, src()) == 300  # 30% of 1000
    more = imp.Stats(on_hit=1, more_pct=(F(200),))
    assert imp.magnitude(RULES, src(stats=more)) == 900  # 200% more: x3
    both = imp.Stats(on_hit=1, inc_pct=F(50), more_pct=(F(200),))
    assert imp.magnitude(RULES, src(stats=both)) == 1350  # 300 x 1.5 x 3
    two = imp.Stats(on_hit=1, more_pct=(F(100), F(50)))
    assert imp.magnitude(RULES, src(stats=two)) == 300 * 2 * F(3, 2)  # separate more stats multiply: 900


def test_a_crit_raises_the_stored_damage_by_its_chance_weighted_multiplier():
    s = src(crit_pct=F(50), crit_multiplier=F(2))
    assert imp.magnitude(RULES, s) == 450  # 1000 x (1 + 0.5 x (2 - 1)) x 30%


def test_magnitude_per_extracted_impale_is_capped_at_forty_percent():
    stat = "impale_magnitude_+%_per_impale_extracted_last_8_seconds_up_to_40%"
    st = imp.read_stats([("n", stat, 5), ("n", "impale_magnitude_+%", 10), ("n", "inflict_impale_X_times_on_hit", 1)])
    assert st.inc_per_extracted_pct == 5 and st.unmodelled == ()
    s = src(stats=st)
    assert imp.magnitude(RULES, s) == 330  # 300 x 1.1
    assert imp.magnitude(RULES, s, extracted=F(4)) == 390  # + 4 x 5%
    assert imp.magnitude(RULES, s, extracted=F(10)) == 450  # 50% is cut to 40%
    # one Impale a second, extracted a second later: after 8 s the past 8 seconds hold eight extractions (40%), so 450 each
    r = imp.simulate((src("a", stats=imp.Stats()), s), RULES, imp.Scenario(window_s=40))
    assert r.steady_dps == 450 and r.removed == 39
    fast = imp.simulate((src("a", stats=imp.Stats()), src(stats=imp.Stats(on_hit=1, inc_per_extracted_pct=F(2)))), RULES, imp.Scenario(window_s=40))
    assert fast.steady_dps == 300 * F(116, 100)  # eight extractions x 2%


def test_the_extracted_term_is_the_expectation_of_the_capped_value():
    # 20 even chances: ten expected at 4% each is 40 by the mean, E[min(4 n, 40)] = 40 - 4 E[max(10 - n, 0)] = 36.476
    exact = sum(F(math.comb(20, n), 2 ** 20) * min(4 * n, 40) for n in range(21))
    assert float(imp.extracted_term(F(4), [(0.5, 0.5)] * 20)) == pytest.approx(float(exact)) == pytest.approx(36.476, abs=1e-3)
    assert imp.extracted_term(F(4), F(10)) == 40 and imp.extracted_term(F(0), [(0.5, 0.5)]) == 0 and imp.extracted_term(F(5), []) == 0
    assert imp.extracted_term(F(5), [(0, 1)] * 7) == 35 and imp.extracted_term(F(5), [(0, 1)] * 9) == 40
    # a swing that takes up to two of three even chances, lands half the time: P(0) = 1/2 + 1/2 x 1/8, P(1) = 1/2 x 3/8, P(2) = 1/2 x 4/8
    comps = [(None, F(1, 2))] * 3
    assert imp.extract_counts(comps, F(1, 2), F(0), 2, F(0)) == pytest.approx((9 / 16, 3 / 16, 4 / 16, 0))
    assert imp.extract_counts(comps, F(1), F(1), 1, F(0)) == pytest.approx((1 / 8, 3 / 8, 3 / 8, 1 / 8))  # all of them
    # half the hits land: the simulated term stays below the capped mean, and the mean number extracted is unchanged
    per = imp.Stats(on_hit=1, inc_per_extracted_pct=F(10))
    r = imp.simulate((src("a", hit=50, stats=imp.Stats()), src(stats=per)), RULES, imp.Scenario(window_s=10))
    plain = imp.simulate((src("a", hit=50, stats=imp.Stats()), src(stats=imp.Stats(on_hit=1))), RULES, imp.Scenario(window_s=10))
    assert r.removed == plain.removed and plain.steady_dps < r.steady_dps < plain.steady_dps * F(14, 10)


def test_increased_magnitude_on_a_fresh_target_applies_in_proportion_to_the_weight_not_held():
    s = src(stats=imp.Stats(on_hit=1, inc_fresh_pct=F(100)))
    assert imp.magnitude(RULES, s, F(1)) == 600 and imp.magnitude(RULES, s, F(3, 4)) == 525 and imp.magnitude(RULES, s, F(0)) == 300
    # Two possible Impales that each exist half the time: the target holds none with probability 1/4 (not 1 - 1/2 - 1/2 = 0).
    assert imp.none_held([stack(300, F(1, 2)), stack(300, F(1, 2))]) == F(1, 4)
    assert imp.none_held([stack(300, F(1, 2)), stack(300, 1)]) == 0
    assert imp.none_held([]) == 1


def test_impales_per_swing_use_hit_chance_times_times_and_crit_variant():
    assert src(hit=80).impales_per_swing() == F(4, 5)
    s = src(hit=50, stats=imp.Stats(on_hit=2), chance_pct=F(50))
    assert s.impales_per_swing() == F(1, 2)  # 0.5 x 0.5 x 2
    crit = src(hit=100, crit_pct=F(20), stats=imp.Stats(on_hit=0, on_crit=3))
    assert crit.impales_per_swing() == F(3, 5)  # only crits impale: 0.2 x 3
    assert src(stats=imp.Stats(on_hit=1, flags=frozenset({"cannot_impale"}))).impales_per_swing() == 0


def test_the_stack_cap_drops_the_weakest_and_extra_maximum_stacks_raise_it():
    stacks = []
    for _ in range(20):
        imp.apply_hit(stacks, src(), RULES, 0, None)
    assert sum(x.weight for x in stacks) == 20
    imp.apply_hit(stacks, src(stats=imp.Stats(on_hit=1, more_pct=(F(100),))), RULES, 0, None)  # the 21st is stronger: 600
    assert (sum(x.weight for x in stacks if x.value == 300), sum(x.weight for x in stacks if x.value == 600)) == (19, 1)
    stacks = []
    plus = src(stats=imp.Stats(on_hit=1, extra_stacks=5))
    for _ in range(26):
        imp.apply_hit(stacks, plus, RULES, 0, None)
    assert sum(x.weight for x in stacks) == 25


def test_the_target_cap_is_the_largest_over_the_sources_that_impale():
    # a (20 maximum) applies 30 Impales in the first second, b (+5 maximum) one: the target holds up to 25, not 20.
    a = src("a", rate=30)
    b = src("b", rate=1, stats=imp.Stats(on_hit=1, extra_stacks=5))
    assert imp.simulate((b, a), RULES, imp.Scenario(window_s=1)).stacks_max == 25
    assert imp.simulate((a,), RULES, imp.Scenario(window_s=1)).stacks_max == 20


def test_the_duration_stat_is_applied_and_replaces_the_declared_duration():
    rows = [("skill", "impale_lasts_X_ms_instead", 5000), ("skill", "inflict_impale_X_times_on_hit", 1)]
    stats = imp.read_stats(rows)
    assert stats.duration_ms == 5000
    a = src("a", rate=F(1, 20), stats=stats)
    b = src("b", rate=F(1, 6), stats=imp.Stats(), physical=0)
    assert imp.simulate((b, a), RULES, imp.Scenario(window_s=20)).removed == 0  # gone after 5 s, no declared duration
    assert imp.simulate((b, a), RULES, imp.Scenario(window_s=20, duration_s=100)).removed == 0  # the stat wins
    plain = src("a", rate=F(1, 20))
    assert imp.simulate((b, plain), RULES, imp.Scenario(window_s=20, duration_s=100)).removed == 1


def test_a_stack_expires_after_the_declared_duration():
    # b hits at 0 s and 6 s, a hits at 0 s only. The stack from 0 s lasts 5 s, so it is gone at 6 s; without a duration it stays.
    a = src("a", rate=F(1, 20))
    b = src("b", rate=F(1, 6), stats=imp.Stats(), physical=0)
    gone = imp.simulate((b, a), RULES, imp.Scenario(window_s=20, duration_s=5))
    kept = imp.simulate((b, a), RULES, imp.Scenario(window_s=20))
    assert gone.removed == 0 and kept.removed == 1 and kept.extracted_stored == {"physical": 300}


# ---------------------------------------------------------------- extraction

def stack(value, weight=1, kind="physical"):
    return imp.Stack(F(value), F(weight), kind, None)


def test_a_hit_extracts_one_impale_the_strongest_and_adds_its_damage():
    stacks = [stack(300), stack(600), stack(100)]
    ex = imp.extract_hit(stacks, src("b", stats=imp.Stats()), RULES)
    assert (ex.removed, ex.stored, ex.explosion) == (1, {"physical": 600}, {})
    assert sorted(x.value for x in stacks) == [100, 300]


def test_additional_extractions_surpassing_chance_and_extract_all():
    four = lambda: [stack(100) for _ in range(4)]  # noqa: E731
    plus = imp.Stats(extra_extract=1)
    assert imp.extract_hit(four(), src("b", stats=plus), RULES).stored == {"physical": 200}
    sur = imp.Stats(surpassing_pct=F(215))  # 1 + 2.15 extractions
    assert imp.extract_hit(four(), src("b", stats=sur), RULES).stored == {"physical": F(315)}
    allx = imp.Stats(extract_all_pct=F(100))
    assert imp.extract_hit(four(), src("b", stats=allx), RULES).stored == {"physical": 400}
    half = imp.Stats(extract_all_pct=F(50))  # half the time all four, half the time one: 0.5 x 400 + 0.5 x 100
    assert imp.extract_hit(four(), src("b", stats=half), RULES).stored == {"physical": 250}


def test_extraction_takes_the_expected_minimum_of_the_stacks_present_and_the_budget():
    # Two Impales that each exist half the time, one extraction: E[min(N, 1)] = 1 - 1/4 = 3/4, not min(E[N] = 1, 1) = 1.
    stacks = [stack(100, F(1, 2)), stack(100, F(1, 2))]
    ex = imp.extract_hit(stacks, src("b", stats=imp.Stats()), RULES)
    assert ex.removed == F(3, 4) and ex.stored == {"physical": 75}
    assert sum(x.weight for x in stacks) == F(1, 4)  # the expected count left is 1 - 3/4
    # Strongest first: a certain 100 and a half-present 500; the 500 goes whenever it is there, the 100 otherwise.
    stacks = [stack(100), stack(500, F(1, 2))]
    assert imp.extract_hit(stacks, src("b", stats=imp.Stats()), RULES).stored == {"physical": 300}  # 500 x 1/2 + 100 x 1/2
    # A weight above one is that many certain Impales and a fractional one: 2.5 with a budget of 2 gives 2.
    assert imp.extract_hit([stack(100, F(5, 2))], src("b", stats=imp.Stats(extra_extract=1)), RULES).stored == {"physical": 200}


def test_extraction_is_limited_by_hit_chance_and_by_the_stacks_present():
    stacks = [stack(100), stack(100)]
    assert imp.extract_hit(stacks, src("b", hit=50, stats=imp.Stats()), RULES).stored == {"physical": 50}
    assert sum(x.weight for x in stacks) == F(3, 2)
    one = [stack(100, F(1, 4))]
    assert imp.extract_hit(one, src("b", stats=imp.Stats(extra_extract=5)), RULES).stored == {"physical": 25}
    assert one == []


def test_a_hit_that_can_impale_cannot_extract_and_neither_can_a_spell_or_a_flagged_skill():
    assert not src().extracts
    # A source that impales only on a crit is one that can impale: none of its Hits extract (spec choice 5).
    assert not src("c", stats=imp.Stats(on_hit=0, on_crit=1)).extracts
    assert src("b", stats=imp.Stats()).extracts
    assert not src("b", stats=imp.Stats(), attack=False, spell=True).extracts
    can = imp.Stats(flags=frozenset({"spells_can_extract_impale"}))
    assert src("b", stats=can, attack=False, spell=True).extracts
    assert not src("b", stats=imp.Stats(flags=frozenset({"cannot_extract_impale"}))).extracts
    assert imp.extract_hit([stack(300)], src(), RULES).removed == 0


def test_critical_hits_that_cannot_extract_take_the_crit_share_out():
    s = src("b", crit_pct=F(25), stats=imp.Stats(flags=frozenset({"critical_hits_cannot_extract_impale"})))
    assert imp.extract_hit([stack(100)], s, RULES).stored == {"physical": 75}


def test_spectral_and_electrified_swap_the_type_and_explode_and_poison_erupts():
    spec = imp.extract_hit([stack(300, kind="spectral")], src("b", stats=imp.Stats()), RULES)
    assert spec.stored == {"chaos": 300} and spec.explosion == {"chaos": 180}  # 60%
    ele = imp.extract_hit([stack(300, kind="electrified")], src("b", stats=imp.Stats()), RULES)
    assert ele.stored == {"lightning": 300} and ele.explosion == {"lightning": 120}  # 40%
    pois = imp.extract_hit([stack(300)], src("b", stats=imp.Stats()), RULES, poisoned=True)
    assert pois.stored == {"physical": 300} and pois.explosion == {"physical": 60}  # 20%


def test_extracted_physical_goes_through_armour_together_with_the_hit():
    # Hit 500 physical, extracted 300, armour 5000: 800 x (1 - 5000 / 13000) - 500 x (1 - 5000 / 10000) = 6400/13 - 250 = 3150/13.
    ex = imp.extract_hit([stack(300)], src("b", physical=500, stats=imp.Stats()), RULES)
    got, boom = imp.mitigated(ex, src("b", physical=500, stats=imp.Stats()), Enemy(armour=5000), cc.RULES)
    assert got == F(3150, 13) and boom == 0
    # Chaos goes through resistance only: 300 at 40% chaos resistance = 180.
    ex = imp.extract_hit([stack(300, kind="spectral")], src("b", stats=imp.Stats()), RULES)
    got, boom = imp.mitigated(ex, src("b", stats=imp.Stats()), Enemy(resistances=(("chaos", 40),)), cc.RULES)
    assert got == 180 and boom == 108  # explosion 180 at 40%


# ---------------------------------------------------------------- timed model

def test_an_impaler_and_an_extractor_in_a_window():
    # One impaling Hit a second (300 stored) and one extracting Hit a second, the extractor first at each second. Its hit at 0 s
    # finds nothing, then each of the 59 others extracts 300. Whole window 59 x 300 / 60 = 295 a second, last half 300 a second.
    b = src("b", stats=imp.Stats(), physical=0)
    r = imp.simulate((b, src("a")), RULES, imp.Scenario(window_s=60))
    assert (r.removed, r.inflicted, r.extra_dps, r.steady_dps) == (59, 60, 295, 300)
    assert r.per_source["b"]["extracted"] == 59 and r.per_source["a"]["inflicted"] == 60
    assert r.stacks_max == 1 and r.as_dict()["extra_dps"] == "295"


def test_without_an_extractor_stacks_pile_up_to_the_cap_and_nothing_is_extracted():
    r = imp.simulate((src(),), RULES, imp.Scenario(window_s=30))
    assert r.removed == 0 and r.stacks_max == 20 and r.inflicted == 30 and r.extra_dps == 0


def test_explosion_damage_counts_on_the_target_and_per_other_enemy_in_the_radius():
    spectral = imp.Stats(on_hit=1, flags=frozenset({"impales_are_spectral"}))
    b = src("b", stats=imp.Stats(), physical=0)
    r = imp.simulate((b, src("a", stats=spectral)), RULES, imp.Scenario(window_s=60, others=2))
    # 59 extractions of 300 chaos and 59 explosions of 180: (59 x 480) / 60 on the target, 59 x 180 / 60 on each other enemy.
    assert r.extra_dps == F(59 * 480, 60) and r.others_dps == F(59 * 180, 60)
    ele = imp.Stats(on_hit=1, flags=frozenset({"impales_are_electrified"}))
    r = imp.simulate((b, src("a", stats=ele)), RULES, imp.Scenario(window_s=10))
    assert any("electrocute build-up" in u and "+800%" in u for u in r.unmodelled)


def test_the_scenario_is_validated():
    for kw in ({"window_s": 0}, {"window_s": 1.5}, {"duration_s": 0}, {"others": -1}, {"sources": (1,)}):
        with pytest.raises(ValueError):
            imp.Scenario(**kw)
    with pytest.raises(ValueError):
        imp.simulate((src(),), RULES, imp.Scenario(window_s=60), Enemy())  # an enemy needs the client constants
    with pytest.raises(ValueError, match="hits in the window"):
        imp.simulate((src(rate=10 ** 6),), RULES, imp.Scenario(window_s=60))


# ---------------------------------------------------------------- Darkness

def test_darkness_counts_impales_on_an_engulfed_target_up_to_the_cap_per_second():
    r = imp.simulate((src(rate=70),), RULES, imp.Scenario(window_s=2, engulfed=True))
    assert r.darkness_bins == (50, 50) and imp.darkness_gained(r, RULES) == 100  # 70 a second, cap 5000 / 100 = 50
    r = imp.simulate((src(rate=30),), RULES, imp.Scenario(window_s=2, engulfed=True))
    assert r.darkness_bins == (30, 30)
    assert imp.simulate((src(rate=30),), RULES, imp.Scenario(window_s=2)).darkness_bins == ()  # not Engulfed


def test_fractional_impales_are_counted_in_whole_numbers_without_losing_any():
    r = imp.simulate((src(rate=1, hit=50),), RULES, imp.Scenario(window_s=10, engulfed=True))
    assert sum(r.darkness_bins) == 5 and all(n in (0, 1) for n in r.darkness_bins)  # 0.5 a second


def test_the_eclipse_replay_takes_the_events_and_has_the_same_cap():
    r = imp.simulate((src(rate=70),), RULES, imp.Scenario(window_s=2, engulfed=True))
    events = imp.eclipse_events(r)
    assert [(e.t_us, e.kind, e.amount) for e in events] == [(0, eclipse.IMPALE, 50), (1_000_000, eclipse.IMPALE, 50)]
    for e in events:
        eclipse._check_event(e, 2_000_000)
    assert imp.eclipse_cap(RULES) == 50 and eclipse.EclipseParams.__dataclass_fields__["impale_cap_per_s"].default == 50
    base = eclipse.EclipseParams(horizon_s=2.0, activation_glory=100.0, retention_sequence=(0.0,), duration_s=4.0,
                                 darkness_drain_per_s=0.0, active_darkness_gain_factor=1.0, darkness_max=100.0, glory_max=200.0,
                                 impale_cap_per_s=imp.eclipse_cap(RULES))
    one = [eclipse.TraceEvent(0, eclipse.IMPALE, 70)]
    assert eclipse.simulate_eclipse(base, one).trace[0].darkness == 50  # 70 Impales in a second, the client cap 50
    assert eclipse.simulate_eclipse(replace(base, impale_cap_per_s=60), one).trace[0].darkness == 60


# ---------------------------------------------------------------- the scorer

PHYS = v3_entry("SupPhys", ("minimum_added_physical_damage", "AddedDamage", "BASE", 100, ("physical",), (), (), "minimum"),
                ("maximum_added_physical_damage", "AddedDamage", "BASE", 200, ("physical",), (), (), "maximum"))


def scorer(snap=None):
    engine, costs = attack_engine((*ALL_V3, PHYS), "v3")
    return cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)


def test_score_impale_leaves_the_plain_score_and_reports_the_extra_damage():
    sc = scorer()
    b = build(supports=(("SupPhys", 1),))
    plain = sc.score(b, bare())
    out = isc.score_impale(sc, b, bare(), imp.Scenario(window_s=30), snapshot(), stat_set="WhirlSet")
    assert out.reasons == () and out.community == plain and out.community.digest == plain.digest
    assert out.source["can_impale"] and not out.source["extracts"]  # an impaling skill does not extract its own stacks
    assert out.result.removed == 0 and out.total_dps == plain.dps  # the skill feeds a declared extractor only
    other = src("extractor", rate=1, stats=imp.Stats(), physical=0)
    both = isc.score_impale(sc, b, bare(), imp.Scenario(window_s=30, sources=(other,)), snapshot(), stat_set="WhirlSet")
    assert both.result.removed > 0 and both.total_dps > plain.dps
    assert both.as_dict()["result"]["schema"] == "combat.impale/1"
    # stored per Impale = 30% of the skill's physical, 200% more (the stat set's `impale_magnitude_+%` is increased, not more).
    phys = F(both.source["stored_per_impale"]) / F(3, 10) / 3
    assert phys > 0


def test_a_build_without_impale_stats_is_reported_as_such_and_the_default_is_unchanged():
    sc = scorer()
    plain = sc.score(build(), bare())
    out = isc.score_impale(sc, build(), bare(), imp.Scenario(window_s=10), snapshot())
    assert not out.source["can_impale"] and out.result.inflicted == 0 and out.total_dps == plain.dps
    fresh = scorer().score(build(), bare())
    assert fresh.digest == plain.digest and "impale" not in plain.as_dict()


# ---------------------------------------------------------------- the committed snapshot

PINNED = "f7806d3cf5f4306a21edd4bb0d035cf294a976e681130b586c8368fd13e949b8"


def test_the_committed_snapshot_loads_against_its_pinned_digest():
    import json
    path = Path(__file__).resolve().parents[2] / "docs" / "evidence" / "P09-IMPALE" / "snapshot.json"
    s = cat.load(json.loads(path.read_text(encoding="utf-8")), PINNED)
    r = imp.rules(s)
    assert r == imp.Rules(F(3, 10), 20, F(1, 5), F(3, 5), F(2, 5), F(3, 2), 1, F(50), F(800))
    assert s["sources"]["steam_build"] == "27491293" and s["base_duration"] is None
    assert s["skills"]["WhirlingBladesPlayer"]["constants"] == {"active_skill_impale_magnitude_+%_final": 200,
                                                               "inflict_impale_X_times_on_hit": 1}
    assert set(s["extra_keywords"]) == {"BlackVenomImpale", "LichSkeletalBuff", "DeathsChords"}
    with pytest.raises(ValueError):
        cat.load(s, "0" * 64)
