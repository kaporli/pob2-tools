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

from pob2opt.catalog import darkness as catalog  # noqa: E402
from pob2opt.catalog.implicits import weapon_ignored_stats, weapon_ranges  # noqa: E402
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
    assert plain == s.score(build(hands=(), neutral_weapon_stats=frozenset(), derive_low_life=False), profile())


# ---------------------------------------------------------------- declared neutral weapon stat

CHAIN = "local_additional_attack_chain_chance_%"


def test_a_declared_neutral_stat_is_skipped_and_an_undeclared_one_stays_refused():
    w, mods = _w(6, 23, [0]), {0: _m(0, [_st(CHAIN, 100)])}
    with pytest.raises(ValueError, match="unmodeled hit modifier"):
        weapon_ranges(w, mods)
    assert weapon_ranges(w, mods, frozenset({CHAIN})) == {"physical": (6, 23)}
    with pytest.raises(ValueError, match="unmodeled hit modifier"):
        weapon_ranges(w, mods, frozenset({"another_stat"}))
    mods2 = {0: _m(0, [_st("local_+%_weapon_range", 3)])}
    assert weapon_ignored_stats(w, mods2) == ("local_+%_weapon_range",)


def test_a_declared_stat_does_not_excuse_an_unknown_one():
    w, mods = _w(6, 23, [0]), {0: _m(0, [_st("never_seen_stat", 1)])}
    with pytest.raises(ValueError, match="unknown stat"):
        weapon_ranges(w, mods, frozenset({CHAIN}))


# ---------------------------------------------------------------- derived Low Life

def test_low_life_is_derived_only_when_asked_and_only_from_the_stat():
    s = scorer()
    got = s.score(build(derive_low_life=True), profile())
    assert got.status == "scored" and got.rule == cs.RULE  # no node or item holds the stat: nothing derived


def test_low_life_stat_declares_the_player_wordings(monkeypatch):
    s = scorer()
    monkeypatch.setattr(cs.mana_model, "raw_stats", lambda *a, **k: [("item:Belt:x", cs.LOW_LIFE_STAT, 1)])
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

def tables(**over):
    stats = ["a", "b", "c"] + list(catalog.READ_STATS)
    t = {"Stats": [{"Id": s} for s in stats],
         "GrantedEffects": [{"Id": e, "StatSet": n, "CastTime": 750} for n, e in enumerate(catalog.EFFECTS)],
         "GrantedEffectStatSets": [{"Id": e, "ConstantStats": [0, 1], "ConstantStatsValues": [5, 7]} for e in catalog.EFFECTS],
         "GrantedEffectStatSetsPerLevel": [{"StatSet": 0, "GemLevel": 17, "AdditionalStats": [2], "AdditionalStatsValues": [456]}],
         "GrantedEffectsPerLevel": [{"GrantedEffect": 3, "Level": 1, "Cooldown": 9000},
                                    {"GrantedEffect": 3, "Level": 2, "Cooldown": 0}],
         "GameConstants": [{"Id": g, "Value": v, "Divisor": 1} for g, v in (("BaseMaximumDarkness", 30), ("BaseDarknessDecayDelayMs", 30000), ("BaseDarknessLossPerMinute", 300), ("DarknessPerInflictedImpaleOnEngulfedInDarknessEnemies", 1), ("MaximumDarknessPerSecondFromImpale", 5000), ("BaseDarknessFromRemnants", 3))],
         "ActiveSkills": [{"Id": "engulfed_in_darkness", "Description": "leaves a [Remnant] that grants 3 [Darkness] when collected."}]}
    t.update(over)
    return t


def test_catalog_reads_constants_levels_cooldowns_and_the_remnant_text():
    snap = catalog.build(tables())
    eclipse = snap["effects"]["EclipsePlayer"]
    assert eclipse["constants"] == {"a": 5, "b": 7} and eclipse["levels"] == {"17": {"c": 456}}
    assert snap["effects"]["ShroudPlayer"]["cooldown_ms"] == {"1": 9000}
    assert snap["remnant_darkness"] == 3 and snap["game"]["BaseMaximumDarkness"] == 30 and snap["schema"] == catalog.SCHEMA


def test_catalog_refuses_a_changed_client():
    with pytest.raises(ValueError, match="remnant"):
        catalog.build(tables(ActiveSkills=[{"Id": "engulfed_in_darkness", "Description": "no number here"}]))
    with pytest.raises(ValueError, match="stat ids not in the client"):
        catalog.build(tables(Stats=[{"Id": "a"}]))
    with pytest.raises(ValueError, match="not found"):
        catalog.build(tables(GrantedEffects=[]))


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
    game = {"BaseMaximumDarkness": 30, "BaseDarknessDecayDelayMs": 30000, "BaseDarknessLossPerMinute": 300,
            "DarknessPerInflictedImpaleOnEngulfedInDarknessEnemies": 1, "MaximumDarknessPerSecondFromImpale": 5000,
            "BaseDarknessFromRemnants": 3}
    return {"game": game, "effects": {"EclipsePlayer": {"constants": eclipse, "cast_time_ms": 750,
                                          "levels": {"17": {"eclipse_base_darkness_drain_per_minute": 456}}},
                        "SupportConcealPlayer": {"constants": {"support_enter_shadow_gain_darkness_on_entering_stealth": 10}}},
            "remnant_darkness": 3}


def uptime(per_s, stats=None, **kw):
    declared = dk.Declared(impales_per_s=per_s, **kw)
    return dk.eclipse_uptime(snapshot(), 17, declared, stats or {})


def test_uptime_rises_with_the_darkness_income_and_is_deterministic():
    runs = [uptime(g).uptime for g in (5, 10, 20, 40)]
    assert runs == sorted(runs) and runs[0] < 0.3 and 0.5 < runs[2] < 0.7 and runs[3] > 0.7
    assert uptime(20) == uptime(20)


def test_no_income_gives_one_activation_from_the_starting_glory():
    got = uptime(0)
    assert got.activations == 1 and 0 < got.uptime < 0.02 and got.income_per_s == 0


def test_client_drain_and_grace_set_the_first_window():
    # 30 Darkness, 3 s grace, then 7.6, 15.2, 22.8 per second: 7.2 are left at the third second and last 7.2 / 22.8 s (5.316 s window)
    got = uptime(0)
    assert got.mean_duration_s == pytest.approx(3 + 2 + 7.2 / 22.8, abs=0.001)


def test_build_stats_scale_the_income_and_the_pool():
    plain, boosted = uptime(10), uptime(10, stats={"darkness_gained_+%": 50, "maximum_darkness": 10})
    assert boosted.income_per_s == pytest.approx(plain.income_per_s * 1.5) and boosted.uptime > plain.uptime
    assert dict((n, b) for n, _, b, _ in boosted.inputs)["max_darkness"] == "client+build"


def test_every_input_is_labelled_client_build_or_declared():
    labels = {x for _, _, b, _ in uptime(10).inputs for x in b.split("+")}
    assert labels <= {"client", "build", "declared"} and {"client", "declared"} <= labels


def test_retention_chance_is_spread_deterministically():
    assert dk.retention_sequence(0, 5) == (0, 0, 0, 0, 0)
    assert dk.retention_sequence(50, 4) == (0, 40, 0, 40) and dk.retention_sequence(100, 3) == (40, 40, 40)
    with pytest.raises(ValueError):
        dk.retention_sequence(101, 1)
    assert uptime(10, stats={"chance_to_retain_40%_of_glory_on_use_%": 50}).uptime > uptime(10).uptime


def test_income_terms_use_the_client_amounts_and_cap_impales():
    rate, parts = dk.income(snapshot(), dk.Declared(stealth_entries_per_s=0.5, engulf_per_s=2,
                                                    impales_per_s=80, chaos_hits_per_s=4), {"gain_X_darkness_on_hit_with_chaos_skills": 1})
    assert dict((n, v) for n, v, _ in parts) == {"conceal": 5.0, "engulf remnants": 6.0,
                                                  "impales on Engulfed targets": 50, "hit with chaos skills": 4}
    assert rate == 65.0
    assert dk.income(snapshot(), dk.Declared(), {})[0] == 0.0


def test_unmodelled_client_values_are_refused():
    with pytest.raises(ValueError, match="no client level"):
        dk.eclipse_uptime(snapshot(), 3, dk.Declared(), {})
    with pytest.raises(ValueError, match="every 500 ms|updates every"):
        dk.eclipse_uptime(snapshot(eclipse_darkness_drain_update_delay_ms=500), 17, dk.Declared(), {})


def test_build_stats_sums_rows():
    assert dk.build_stats([("a", "x", 2), ("b", "x", 3), ("c", "y", 1)]) == {"x": 5, "y": 1}


# ---------------------------------------------------------------- Eclipse-weighted score

class _Score:
    def __init__(self, dps, words=(), status="scored"):
        self.status, self.dps, self.digest, self.reasons = status, F(dps), "d", ("refused",) if status != "scored" else ()
        self.unapplied = tuple(("src", "Damage", "INC", 13, "requires " + ", ".join(words)) for _ in (0,) if words)


class _Stub:
    """Scores 100 without Ambushing wordings declared, 150 with them."""

    def __init__(self, snap):
        self.darkness, self.passives, self.gear = snap, {}, {}
        self.replay = type("R", (), {"jewel_index": {}})()

    def score(self, b, enemy):
        if "with Ambushing Skills" in b.conditions:
            return _Score(150)
        return _Score(100, words=("with Ambushing Skills",))


def _eclipse(monkeypatch, snap=None, **kw):
    from pob2opt.evaluation import eclipse_score as es
    monkeypatch.setattr(es.modifiers, "options_of", lambda *a, **k: {})
    monkeypatch.setattr(es.mana_model, "raw_stats", lambda *a, **k: [])
    scenario = es.EclipseScenario(17, dk.Declared(impales_per_s=20), **kw)
    return es.score_eclipse(_Stub(snap or snapshot()), build(), profile(), scenario)


def test_eclipse_score_weights_plain_and_ambush_by_the_uptime(monkeypatch):
    got = _eclipse(monkeypatch)
    u = F(got.model.uptime).limit_denominator(10 ** 6)
    assert got.ambush_words == ("with Ambushing Skills",) and got.reasons == ()
    assert got.weighted_dps == pytest.approx(float(u * 150 + (1 - u) * 100), rel=1e-9)
    assert 100 < got.weighted_dps < 150 and got.as_dict()["eclipse"]["uptime"] == got.model.uptime


def test_ambush_outside_eclipse_is_declared_not_assumed(monkeypatch):
    base, shared = _eclipse(monkeypatch), _eclipse(monkeypatch, ambush_share_without_eclipse=0.5)
    assert shared.weighted_dps > base.weighted_dps
    assert shared.weighted_dps == pytest.approx(float(F(base.model.uptime).limit_denominator(10 ** 6) * 150
                                                      + (1 - F(base.model.uptime).limit_denominator(10 ** 6)) * 125), rel=1e-9)


def test_eclipse_score_needs_the_snapshot_and_reports_a_refused_eclipse(monkeypatch):
    from pob2opt.evaluation import eclipse_score as es
    with pytest.raises(ValueError, match="darkness snapshot"):
        es.score_eclipse(_Stub(None), build(), profile(), es.EclipseScenario(17, dk.Declared()))
    bad = _eclipse(monkeypatch, snap={**snapshot(), "effects": {**snapshot()["effects"], "EclipsePlayer": {
        **snapshot()["effects"]["EclipsePlayer"], "levels": {}}}})
    assert bad.weighted_dps is None and "no client level" in bad.reasons[0]
