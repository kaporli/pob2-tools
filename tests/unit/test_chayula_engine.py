"""Dual wield, a declared neutral weapon stat, the derived Low Life condition, the Darkness catalog and the Eclipse uptime (#311).
Synthetic snapshots only."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from hit4_fixtures import wear  # noqa: E402
from test_client_score import build, profile, scorer  # noqa: E402
from test_weapon_implicits import _m, _st, _w  # noqa: E402

from pob2opt.catalog import darkness as catalog, stat_sets  # noqa: E402
from pob2opt.catalog.implicits import neutral_for, weapon_ignored_stats, weapon_ranges  # noqa: E402
from pob2opt.combat import darkness as dk  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

HANDS = ("Weapon 1", "Weapon 2")
PHYS = ("PhysInc", [45])
SPEED = ("AtkSpeed", [6])


def two_bows(**kw):
    items = (wear("Weapon 1", "bow1"), wear("Weapon 2", "bow2", PHYS, SPEED))
    return build(items=items, **kw)


# ---------------------------------------------------------------- dual wield

def test_two_weapons_are_refused_without_hands_as_before():
    got = scorer().score(two_bows(), profile())
    assert got.status == "refused" and "two weapons worn: ambiguous" in got.reasons[0]


def test_hands_score_alternating_strikes_as_one_cycle():
    s = scorer()
    dual = s.score(two_bows(hands=HANDS), profile())
    first = s.score(build(items=(wear("Weapon 1", "bow1"),)), profile())
    second = s.score(build(items=(wear("Weapon 1", "bow2", PHYS, SPEED),)), profile())
    assert dual.status == "scored" and dual.rule.endswith("+dual-wield")
    assert dual.damage == (first.damage + second.damage) / 2
    assert dual.rate == 2 / (1 / first.rate + 1 / second.rate)
    assert dual.dps == dual.damage * dual.rate
    assert second.dps > first.dps and first.dps < dual.dps < second.dps


def test_hands_need_two_distinct_weapon_slots_and_the_rows_coverage_rule():
    s = scorer()
    for hands in (("Weapon 1",), ("Weapon 1", "Weapon 1"), ("Weapon 1", "Helmet")):
        got = s.score(two_bows(hands=hands), profile())
        assert got.status == "refused" and "hands" in got.reasons[0]
    s.coverage_rule = "defence-read"
    assert "rows coverage" in s.score(two_bows(hands=HANDS), profile()).reasons[0]


def test_a_hand_without_a_weapon_is_refused():
    got = scorer().score(build(hands=HANDS), profile())
    assert got.status == "refused" and "wears no weapon" in got.reasons[0]


def test_default_score_is_unchanged_by_the_new_fields():
    s = scorer()
    plain = s.score(build(), profile())
    assert plain.rule == cs.RULE and plain.status == "scored"
    assert plain == s.score(build(hands=(), derive_weapon_neutrals=False, derive_low_life=False), profile())


# ---------------------------------------------------------------- weapon stats derived neutral from the skill's tags

CHAIN = "local_additional_attack_chain_chance_%"


def test_the_chain_stat_is_neutral_only_for_a_skill_without_the_projectile_tag():
    assert neutral_for({"Attack", "Melee", "Strike"}) == frozenset({CHAIN})
    assert neutral_for({"Attack", "Projectile"}) == frozenset()


def test_a_derived_neutral_stat_is_skipped_and_everything_else_stays_refused():
    w, mods = _w(6, 23, [0]), {0: _m(0, [_st(CHAIN, 100)])}
    with pytest.raises(ValueError, match="unmodeled hit modifier"):
        weapon_ranges(w, mods)
    assert weapon_ranges(w, mods, neutral_for({"Melee"})) == {"physical": (6, 23)}
    with pytest.raises(ValueError, match="unmodeled hit modifier"):
        weapon_ranges(w, mods, neutral_for({"Projectile"}))
    with pytest.raises(ValueError, match="unknown stat"):
        weapon_ranges(w, {0: _m(0, [_st("never_seen_stat", 1)])}, neutral_for({"Melee"}))
    mods2 = {0: _m(0, [_st("local_+%_weapon_range", 3)])}
    assert weapon_ignored_stats(w, mods2) == ("local_+%_weapon_range",)


# ---------------------------------------------------------------- derived Low Life

def test_low_life_is_derived_only_when_asked_and_only_from_the_stat():
    s = scorer()
    got = s.score(build(derive_low_life=True), profile())
    assert got.status == "scored" and got.rule == cs.RULE  # no node or item holds the stat: nothing derived


def test_low_life_stat_declares_the_player_wordings(monkeypatch):
    s = scorer()
    monkeypatch.setattr(s, "raw_stats", lambda b: [("jewel:1:x", cs.LOW_LIFE_STAT, 1)])  # a jewel holds the stat
    seen = []
    real = s._score_one

    def spy(b, enemy, probe=None, hand=None):
        seen.append(b.conditions)
        return real(b, enemy, probe, hand)

    monkeypatch.setattr(s, "_score_one", spy)
    got = s.score(build(derive_low_life=True), profile())
    assert seen == [cs.LOW_LIFE_WORDS] and got.rule == cs.RULE + "+low-life"
    assert s.score(build(), profile()).rule == cs.RULE  # not asked: not derived


# ---------------------------------------------------------------- darkness catalog

GAME = (("BaseMaximumDarkness", 30), ("BaseDarknessDecayDelayMs", 30000), ("BaseDarknessLossPerMinute", 300),
        ("DarknessPerInflictedImpaleOnEngulfedInDarknessEnemies", 1), ("MaximumDarknessPerSecondFromImpale", 5000),
        ("BaseDarknessFromRemnants", 3))
DUAL = "active_skill_damage_+%_final_while_dual_wielding_when_ambushing"
SINGLE = "active_skill_damage_+%_final_when_ambushing"


def tables(**over):
    stats = ["a", "b", "c", DUAL, SINGLE] + list(catalog.READ_STATS)
    effects = list(catalog.EFFECTS) + ["OtherPlayer"]
    sets = [{"Id": e, "ConstantStats": [0, 1], "ConstantStatsValues": [5, 7]} for e in effects]
    sets[4] = {"Id": effects[4], "ConstantStats": [3], "ConstantStatsValues": [-30]}  # MeleeDaggerDaggerPlayer
    sets[5] = {"Id": effects[5], "ConstantStats": [4], "ConstantStatsValues": [25]}  # WhirlingBladesPlayer
    t = {"Stats": [{"Id": s} for s in stats],
         "GrantedEffects": [{"Id": e, "StatSet": n, "CastTime": 750} for n, e in enumerate(effects)],
         "GrantedEffectStatSets": sets,
         "GrantedEffectStatSetsPerLevel": [{"StatSet": 0, "GemLevel": 17, "AdditionalStats": [2], "AdditionalStatsValues": [456]}],
         "GrantedEffectsPerLevel": [{"GrantedEffect": 3, "Level": 1, "Cooldown": 9000}, {"GrantedEffect": 3, "Level": 2, "Cooldown": 0}],
         "GameConstants": [{"Id": g, "Value": v, "Divisor": 1} for g, v in GAME],
         "KeywordPopups": [{"Id": "EngulfedInDarkness", "Definition": "Impaling them grants 1 Darkness up to 50 times per second."}],
         "ActiveSkills": [{"Id": "engulfed_in_darkness", "Description": "leaves a [Remnant] that grants 3 [Darkness] when collected."}]}
    t.update(over)
    return t


def test_catalog_reads_constants_levels_cooldowns_game_values_and_ambush_stats():
    snap = catalog.build(tables())
    eclipse = snap["effects"]["EclipsePlayer"]
    assert eclipse["constants"] == {"a": 5, "b": 7} and eclipse["levels"] == {"17": {"c": 456}}
    assert snap["effects"]["ShroudPlayer"]["cooldown_ms"] == {"1": 9000}
    assert snap["remnant_darkness"] == 3 and snap["game"]["BaseMaximumDarkness"] == 30 and snap["schema"] == catalog.SCHEMA
    assert snap["game"]["impale_cap_per_s"] == 50 and catalog.impale_cap_per_s(snap) == 50
    assert snap["ambush_damage"] == {"MeleeDaggerDaggerPlayer": {DUAL: -30}, "WhirlingBladesPlayer": {SINGLE: 25}}


def test_the_impale_cap_unit_is_settled_by_the_client_text_or_refused():
    bad = [{"Id": "EngulfedInDarkness", "Definition": "up to 40 times per second"}]
    with pytest.raises(ValueError, match="no longer agree"):
        catalog.build(tables(KeywordPopups=bad))
    with pytest.raises(ValueError, match="no longer agree"):
        catalog.build(tables(KeywordPopups=[]))


def test_catalog_refuses_a_changed_client():
    with pytest.raises(ValueError, match="remnant"):
        catalog.build(tables(ActiveSkills=[{"Id": "engulfed_in_darkness", "Description": "no number here"}]))
    with pytest.raises(ValueError, match="stat ids not in the client"):
        catalog.build(tables(Stats=[{"Id": "a"}]))
    with pytest.raises(ValueError, match="not found"):
        catalog.build(tables(GrantedEffects=[]))
    with pytest.raises(ValueError, match="GameConstants rows not in the client"):
        catalog.build(tables(GameConstants=[]))


def test_catalog_load_checks_schema_and_hash():
    from pob2opt.domain.identity import content_hash
    snap = catalog.build(tables())
    assert catalog.load(snap, content_hash(snap)) is snap
    with pytest.raises(ValueError, match="stale"):
        catalog.load(snap, "0" * 64)


# ---------------------------------------------------------------- Eclipse uptime

def snapshot(**const):
    eclipse = {"eclipse_duration_until_darkness_drain_starts_ms": 3000, "eclipse_darkness_drain_+%": 100,
               "eclipse_darkness_drain_update_delay_ms": 1000, "active_skill_requires_X_glory": 100,
               "active_skill_generates_%_of_darkness_gained_as_glory": 100, "darkness_gained_+%_final_from_eclipse_to_grant": -80}
    eclipse.update(const)
    game = dict(GAME)
    game["impale_cap_per_s"] = 50
    return {"game": game, "ambush_damage": {"MeleeDaggerDaggerPlayer": {DUAL: -30}, "WhirlingBladesPlayer": {SINGLE: 25}},
            "effects": {"EclipsePlayer": {"constants": eclipse, "cast_time_ms": 750,
                                          "levels": {"17": {"eclipse_base_darkness_drain_per_minute": 456}}},
                        "ShroudPlayer": {"cooldown_ms": {"1": 9000}},
                        "SupportConcealPlayer": {"constants": {"support_enter_shadow_gain_darkness_on_entering_stealth": 10}}},
            "remnant_darkness": 3}


ENGULF = {dk.ENGULF_TRIGGER_STAT: 1}


def uptime(impales, stats=None, **kw):
    kw.setdefault("ambush_attacks_per_s", 1.0)
    return dk.eclipse_uptime(snapshot(), 17, dk.Declared(impales_per_s=impales, **kw), stats or {})


def test_uptime_rises_with_the_darkness_income_and_is_deterministic():
    runs = [uptime(g).uptime for g in (5, 10, 20, 40)]
    assert runs == sorted(runs) and runs[0] < runs[-1] and 0 < runs[0] < 1
    assert uptime(20) == uptime(20)


def test_the_trace_starts_empty_and_without_spending_nothing_activates():
    got = dk.eclipse_uptime(snapshot(), 17, dk.Declared(impales_per_s=20), {})
    assert got.uptime == 0 and got.activations == 0 and got.darkness_wasted > 0 and got.darkness_spent == 0
    assert any("nothing expends Darkness" in n for n in got.notes)


def test_ambushing_attacks_spend_darkness_outside_eclipse():
    got = uptime(20)
    assert got.darkness_spent > 0 and got.activations > 0


def test_the_impale_cap_in_the_trace_is_the_clients():
    low = snapshot()
    low["game"] = {**low["game"], "impale_cap_per_s": 10, "MaximumDarknessPerSecondFromImpale": 1000}
    capped = dk.income(low, dk.Declared(impales_per_s=80), {})
    assert dict((n, v) for n, v, _ in capped[1])["impales on Engulfed targets"] == 10
    assert dk.client_params(low, 17, {}, 10.0, ())[0].impale_cap_per_s == 10


def test_conceal_comes_from_the_client_cooldown_and_amount():
    rate, parts, notes = dk.income(snapshot(), dk.Declared(shroud_on_cooldown=True), {})
    assert rate == pytest.approx(10 / 9) and dict((n, v) for n, v, _ in parts)["conceal"] == pytest.approx(10 / 9)
    assert dk.income(snapshot(), dk.Declared(), {})[0] == 0
    with pytest.raises(ValueError, match="no client cooldown"):
        dk.income(snapshot(), dk.Declared(shroud_on_cooldown=True, shroud_level=7), {})


def test_engulf_remnants_follow_the_trigger_row_and_the_chaos_hits():
    declared = dk.Declared(chaos_hits_per_s=2.0, engulfed_explosions_per_s=5.0)
    assert dk.income(snapshot(), declared, {})[0] == 0  # no trigger on the build
    rate, parts, notes = dk.income(snapshot(), declared, ENGULF)
    assert dict((n, v) for n, v, _ in parts)["engulf remnants"] == 6.0 and rate == 6.0  # 2 explosions x 3
    assert any("capped by the triggers" in n for n in notes)


def test_hit_with_chaos_skills_darkness_and_the_darkness_gained_scale():
    stats = {"gain_X_darkness_on_hit_with_chaos_skills": 1, "darkness_gained_+%": 50}
    assert dk.income(snapshot(), dk.Declared(chaos_hits_per_s=4.0), stats)[0] == 6.0


def test_impales_not_supplied_are_left_out_and_said_so():
    rate, parts, notes = dk.income(snapshot(), dk.Declared(), {})
    assert "impales on Engulfed targets" not in dict((n, v) for n, v, _ in parts) and any("#314" in n for n in notes)


def test_a_bigger_pool_from_the_build_lasts_longer():
    assert uptime(50, stats={"maximum_darkness": 10}).mean_duration_s > uptime(50).mean_duration_s


def test_every_input_is_labelled_client_build_or_scenario():
    labels = {x for _, _, b, _ in uptime(10).inputs for x in b.split("+")}
    assert labels <= {"client", "build", "scenario"} and {"client", "scenario"} <= labels


def test_retention_chance_is_spread_deterministically():
    assert dk.retention_sequence(0, 5) == (0, 0, 0, 0, 0)
    assert dk.retention_sequence(50, 4) == (0, 40, 0, 40) and dk.retention_sequence(100, 3) == (40, 40, 40)
    with pytest.raises(ValueError):
        dk.retention_sequence(101, 1)
    assert uptime(10, stats={"chance_to_retain_40%_of_glory_on_use_%": 50}).uptime >= uptime(10).uptime


def test_unmodelled_client_values_are_refused():
    with pytest.raises(ValueError, match="no client level"):
        dk.eclipse_uptime(snapshot(), 3, dk.Declared(), {})
    with pytest.raises(ValueError, match="updates every"):
        dk.eclipse_uptime(snapshot(eclipse_darkness_drain_update_delay_ms=500), 17, dk.Declared(), {})


def test_build_stats_sums_rows():
    assert dk.build_stats([("a", "x", 2), ("b", "x", 3), ("c", "y", 1)]) == {"x": 5, "y": 1}


def test_eclipse_spend_event_empties_the_pool_only_outside_eclipse():
    from pob2opt.combat import eclipse as ec
    p = ec.EclipseParams(horizon_s=20, activation_glory=10, retention_sequence=(0,) * 3, duration_s=20, darkness_drain_per_s=1,
                         active_darkness_gain_factor=1, darkness_max=50, glory_max=10, end_on_empty_darkness=True, glory_per_darkness=1,
                         count_overflow=True)
    us = 1_000_000
    ev = [ec.TraceEvent(1 * us, ec.DARKNESS, 20), ec.TraceEvent(2 * us, ec.SPEND), ec.TraceEvent(3 * us, ec.DARKNESS, 20),
          ec.TraceEvent(4 * us, ec.CAST), ec.TraceEvent(5 * us, ec.SPEND)]
    got = ec.simulate_eclipse(p, ev)
    spend = [r for r in got.trace if r.kind == ec.SPEND]
    assert [r.outcome for r in spend] == ["spent", "counted"] and got.darkness_spent == 20
    with pytest.raises(ValueError, match="no amount"):
        ec.simulate_eclipse(p, [ec.TraceEvent(1, ec.SPEND, 1)])


# ---------------------------------------------------------------- Eclipse-weighted score

class _Score:
    def __init__(self, dps, status="scored"):
        self.status, self.dps, self.digest = status, F(dps), "d"
        self.reasons = ("refused",) if status != "scored" else ()


class _Idx(dict):
    def __init__(self, **derived):
        super().__init__()
        self.derived = derived


class _Stub:
    """Scores 100, or 150 when an Ambushing wording is among the conditions; the lexicon says one stat names Ambush."""

    def __init__(self, snap):
        self.darkness = snap
        self.gear = _Idx(**{"ambushing_skill_damage_+%": {"requires": ("with Ambushing Skills",)}, "other_stat": {"requires": ("x",)}})
        self.passives = _Idx()
        self.replay = type("R", (), {"jewel_index": _Idx()})()
        self.seen = []

    def score(self, b, enemy):
        self.seen.append((b.conditions, dict(b.counts)))
        return _Score(150 if "with Ambushing Skills" in b.conditions else 100)

    def raw_stats(self, b):
        return [("item:Belt:x", dk.ENGULF_TRIGGER_STAT, 1)]


def _eclipse(snap=None, **kw):
    from pob2opt.evaluation import eclipse_score as es
    scenario = es.EclipseScenario(17, dk.Declared(impales_per_s=30, ambush_attacks_per_s=1.0), **kw)
    stub = _Stub(snap or snapshot())
    return es.score_eclipse(stub, build(conditions=frozenset({"mine"}), counts={"per x": 2}), profile(), scenario), stub


def test_eclipse_score_weights_plain_and_ambush_by_the_uptime():
    got, stub = _eclipse()
    u = F(got.model.uptime).limit_denominator(10 ** 6)
    assert got.ambush_words == ("with Ambushing Skills",) and got.reasons == ()
    assert got.weighted_dps == pytest.approx(float(u * 150 + (1 - u) * 100), rel=1e-9)
    assert 100 < got.weighted_dps < 150 and got.as_dict()["eclipse"]["uptime"] == got.model.uptime


def test_eclipse_score_keeps_the_callers_conditions_and_counts():
    got, stub = _eclipse()
    assert stub.seen[0] == (frozenset({"mine"}), {"per x": 2})
    assert stub.seen[1] == (frozenset({"mine", "with Ambushing Skills"}), {"per x": 2})


def test_ambush_outside_eclipse_is_a_scenario_share():
    base, _ = _eclipse()
    shared, _ = _eclipse(ambush_share_without_eclipse=0.5)
    u = F(base.model.uptime).limit_denominator(10 ** 6)
    assert shared.weighted_dps == pytest.approx(float(u * 150 + (1 - u) * 125), rel=1e-9)


def test_the_dual_ambush_factor_comes_from_the_client_stat_and_is_applied_once():
    from pob2opt.evaluation import eclipse_score as es
    snap = snapshot()
    assert DUAL not in stat_sets.DAMAGE_STATS and SINGLE not in stat_sets.DAMAGE_STATS  # the hit never reads them: no double count
    assert es.ambush_factor(snap, build(skill="MeleeDaggerDaggerPlayer", hands=HANDS)) == F(7, 5)  # 2 hands x (1 - 30%)
    assert es.ambush_factor(snap, build(skill="MeleeDaggerDaggerPlayer")) == 1  # one hand: the dual stat does not apply
    assert es.ambush_factor(snap, build(skill="WhirlingBladesPlayer")) == F(5, 4)
    assert es.ambush_factor(snap, build(skill="fire")) == 1
    got, _ = _eclipse()
    assert got.dual_ambush_factor == 1 and got.ambush_dps == 150  # the stub's score is not scaled when the skill has no stat


def test_eclipse_score_needs_the_snapshot_and_reports_a_refused_eclipse():
    from pob2opt.evaluation import eclipse_score as es
    with pytest.raises(ValueError, match="darkness snapshot"):
        es.score_eclipse(_Stub(None), build(), profile(), es.EclipseScenario(17, dk.Declared()))
    bad, _ = _eclipse(snap={**snapshot(), "effects": {**snapshot()["effects"], "EclipsePlayer": {
        **snapshot()["effects"]["EclipsePlayer"], "levels": {}}}})
    assert bad.weighted_dps is None and "no client level" in bad.reasons[0]


def test_extra_stats_from_client_mods_the_gear_snapshot_lacks_reach_the_model():
    from pob2opt.evaluation import eclipse_score as es
    stub = _Stub(snapshot())
    stub.raw_stats = lambda b: []
    declared = dk.Declared(chaos_hits_per_s=2.0, engulfed_explosions_per_s=1.0)
    without = es.score_eclipse(stub, build(), profile(), es.EclipseScenario(17, declared))
    held = es.score_eclipse(stub, build(), profile(), es.EclipseScenario(17, declared, extra_stats=((dk.ENGULF_TRIGGER_STAT, 1),)))
    assert without.model.income_per_s == 0 and held.model.income_per_s == 3.0
