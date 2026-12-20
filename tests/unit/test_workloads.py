"""Model-tier clear and boss workloads (#132 item 2, #89 item 1): definitions, thresholds, result tier, sensitivity."""
import json
import sys
from pathlib import Path

import pytest

from client_constants_fixture import RULES
from workload_fixtures import MONSTERS, NOVA, STRONG, WEAK, monsters, strong_results

from pob2opt.catalog import monster_stats
from pob2opt.combat import geometry, incoming
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import workloads as w

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
BENCH = ROOT / "benchmarks" / "p09-model-v1" / "workloads.json"
EVIDENCE = ROOT / "docs" / "evidence" / "P09-MODEL"
PAIR = monsters()
HASHES = {
    "p09-model-clear-dense": "4994f28b064b1820cd88f8236dfbfb9f7620f4e56a19c57bd1dcc86865254dee",
    "p09-model-clear-spread": "d49c46d46827a1a1e9151ad2b26a0721ae35393218e97a37cb6f5616c7a49095",
    "p09-model-boss-open": "a0b5334dd56e9b6573546bbec1d48c266a0d7b1bb6e60b57c4d6b799674a247b",
    "p09-model-boss-phased": "18c691aa264095bbe606193de60b36be17f7edb09345c5b3b822bd9ab04169a3",
}
SET_HASH = "1c82960f963c6f26070e8900feb92b444e3c6075f89044e9eec3b53a8fc5d7f9"
DENSE, SPREAD, OPEN, PHASED = (w.BY_ID[i] for i in HASHES)
S = 1_000_000
UNKILLABLE = incoming.Defences(10 ** 9)


def result(wl, build=STRONG, **kw):
    return w.run(wl, build, PAIR, RULES, **kw)


def route_of(wl, pre):
    p = wl.value
    layout = w._layout(wl, pre.stats)
    return geometry.Route(tuple(geometry.Stop(layout, p("route_leg_units")) for _ in range(p("route_stops"))),
                          p("route_speed_units_per_s"))


# ---------------------------------------------------------------- definitions (#132 item 2, #89 items 1 and 3)

def test_four_workloads_two_clear_two_boss_with_pinned_hashes():
    kinds = [x.kind for x in w.WORKLOADS]
    assert kinds.count("clear") == 2 and kinds.count("boss") == 2
    assert {x.id: x.hash for x in w.WORKLOADS} == HASHES and len(set(HASHES.values())) == 4
    assert w.workload_set()["set_hash"] == SET_HASH
    assert json.loads(BENCH.read_text(encoding="utf-8")) == w.workload_set()
    assert b"\r" not in BENCH.read_bytes()


def test_every_assumption_has_a_basis_and_an_alternative_and_none_is_missing():
    for wl in w.WORKLOADS:
        assert w._REQUIRED <= set(wl.assumptions)
        for key, a in wl.assumptions.items():
            assert a["basis"] and a["alternatives"] and a["value"] not in a["alternatives"], key
    with pytest.raises(ValueError, match="missing assumptions"):
        w.WorkloadDef("x", "clear", "dense", {k: v for k, v in DENSE.assumptions.items() if k != "route_speed_units_per_s"})
    with pytest.raises(ValueError, match="alternatives"):
        w.WorkloadDef("x", "clear", "dense", {**DENSE.assumptions, "route_stops": {"value": 2, "alternatives": [], "basis": "b"}})


def test_definitions_are_model_tier_and_cite_no_recording_or_encounter():
    text = json.dumps(w.workload_set()).lower()
    for banned in ("observation", "recording", "clip", "q11", "encounter name"):
        assert banned not in text
    d = DENSE.to_dict()
    assert d["tier"] == "G3M" and d["gameplay_validated"] is False
    assert d["sources"]["monster_stats_sha256"] == w.MONSTER_STATS_SHA256
    assert not hasattr(w, "Observation") and "domain.records" not in Path(w.__file__).read_text(encoding="utf-8")


def test_variant_is_a_listed_alternative_with_a_new_hash():
    v = DENSE.variant("route_speed_units_per_s", 60)
    assert v.value("route_speed_units_per_s") == 60 and v.hash != DENSE.hash and v.id != DENSE.id
    with pytest.raises(ValueError, match="not a listed alternative"):
        DENSE.variant("route_speed_units_per_s", 61)
    with pytest.raises(ValueError):
        DENSE.variant("nope", 1)


def test_monster_evidence_is_the_pinned_client_capture():
    snap, digest = PAIR
    assert digest == w.MONSTER_STATS_SHA256 and snap["schema"] == monster_stats.SCHEMA
    assert snap["sources"]["steam_build"] == "27491293"
    assert b"\r" not in MONSTERS.read_bytes()


def test_a_snapshot_with_another_hash_is_refused():
    snap, _ = PAIR
    other = {**snap, "levels": [dict(r) for r in snap["levels"]]}
    other["levels"][0]["life"] += 1
    with pytest.raises(ValueError, match="monster stats"):
        w.run(DENSE, STRONG, (other, content_hash(other)), RULES)
    with pytest.raises(ValueError):
        w.run(DENSE, STRONG, (snap, "0" * 64), RULES)


# ---------------------------------------------------------------- client values reach the workload

def test_life_armour_evasion_and_hit_damage_come_from_the_client_table():
    row = monster_stats.load(*PAIR)[80]
    pre = w.preset(DENSE, PAIR, RULES)
    assert pre.enemy.armour == row.armour and pre.enemy.evasion == row.evasion
    layout = w._layout(DENSE, pre.stats)
    assert {p.hp for p in layout.places} == {row.life} and len(layout.places) == 24
    hit = w._hits(DENSE, pre, route_of(DENSE, pre))[0].hit
    assert dict(hit.damage) == {"physical": float(row.damage)} and hit.accuracy == row.accuracy
    boss = w.preset(OPEN, PAIR, RULES)
    assert boss.stats.life * 2500 // 100 == w._layout(OPEN, boss.stats).places[0].hp
    assert dict(boss.enemy.resistances) == {"chaos": 20, "cold": 30, "fire": 30, "lightning": 30}
    assert dict(w._hits(OPEN, boss, route_of(OPEN, boss))[0].hit.damage) == {"physical": float(boss.stats.damage * 3)}


def test_dense_and_spread_use_the_geometry_presets():
    pre = w.preset(DENSE, PAIR, RULES)
    dense, spread = w._layout(DENSE, pre.stats), w._layout(SPREAD, pre.stats)
    assert {(p.x, p.y) for p in dense.places} >= {(0, 0), (12, 0), (0, 12)}  # a grid
    assert {p.y for p in spread.places} == {0} and [p.x for p in spread.places][:3] == [0, 60, 120]  # a line


def test_boss_windows_are_absolute_from_the_arrival_and_the_slam_is_a_second_stream():
    pre = w.preset(PHASED, PAIR, RULES)
    boss = w._layout(PHASED, pre.stats).places[0]
    arrive = 2 * S  # 200 units at 100 units a second
    assert boss.windows == ((arrive, arrive + 20 * S), (arrive + 30 * S, arrive + 50 * S), (arrive + 60 * S, arrive + 300 * S))
    hits = w._hits(PHASED, pre, route_of(PHASED, pre))
    assert len(hits) == 2 and {h.interval_us for h in hits} == {1_500_000, 6_000_000}
    assert dict(hits[1].hit.damage) == {"fire": float(pre.stats.damage * 4)}


def test_invulnerability_windows_make_the_boss_time_longer_than_its_damage_alone():
    r = result(PHASED)
    r2 = result(PHASED.variant("targetable_windows_s", [[0, 300]]))
    assert r["geometry"]["wait_us"] > 0 and r2["geometry"]["wait_us"] == 0
    assert r["proxy_boss_time_us"] > r2["proxy_boss_time_us"]


# ---------------------------------------------------------------- thresholds

def test_strong_build_passes_all_four_and_weak_build_fails_all_four():
    for wl in w.WORKLOADS:
        r = result(wl)
        assert r["pass"] is True and r["reasons"] == []
        weak = result(wl, WEAK)
        assert weak["pass"] is False and weak["reasons"]


def test_dying_before_the_last_kill_fails():
    r = result(DENSE, w.BuildInputs(incoming.Defences(500), NOVA, "area", 300_000, 15_000))
    assert r["complete"] and r["checks"]["alive"] is False and r["pass"] is False
    assert "before the last target dies" in r["reasons"][0]


def test_life_floor_threshold_is_stated_and_tested():
    low = w.BuildInputs(incoming.Defences(6000, 0, 6000, 3000, STRONG.defences.resistances), NOVA, "area", 300_000, 15_000)
    base = result(DENSE, low)
    assert base["pass"] is True and 0 < base["survival"]["min_life"] < 0.1 * 6000  # alive, but deep in the pool
    r = result(DENSE.variant("threshold_min_life_pct", 10), low)
    assert r["checks"]["alive"] and r["checks"]["life_floor"] is False and r["pass"] is False
    assert "percent floor" in r["reasons"][0]


def test_timeout_threshold_fails_a_slow_but_alive_clear():
    slow = w.BuildInputs(UNKILLABLE, NOVA, "area", 300_000, 300)
    assert result(DENSE, slow)["pass"] is True  # slow but within the baseline timeout of 90 s
    r = result(DENSE.variant("threshold_timeout_s", 45), slow)
    assert r["checks"]["alive"] and r["checks"]["within_timeout"] is False and r["pass"] is False
    assert "timeout" in " ".join(r["reasons"])


def test_a_clear_that_outlasts_the_declared_hits_fails_instead_of_escaping_them():
    slow = w.BuildInputs(UNKILLABLE, NOVA, "area", 300_000, 300)
    wl = w.WorkloadDef(DENSE.id, DENSE.kind, DENSE.layout, {
        **DENSE.assumptions, "threshold_timeout_s": {**DENSE.assumptions["threshold_timeout_s"], "value": 480},
        "hit_horizon_s": {**DENSE.assumptions["hit_horizon_s"], "value": 5, "alternatives": [10]}})
    r = result(wl, slow)
    assert r["checks"]["within_hit_horizon"] is False and r["pass"] is False and "declared hits" in " ".join(r["reasons"])


def test_incomplete_boss_fails_with_its_reason():
    r = result(OPEN, WEAK)
    assert r["complete"] is False and r["proxy_boss_time_us"] is None and r["pass"] is False
    assert any("incomplete" in x for x in r["reasons"])


# ---------------------------------------------------------------- opt-in mana sustain

def mana_build(pool, gain, cost):
    return w.BuildInputs(STRONG.defences, NOVA, "area", 300_000, 15_000, mana=w.ManaInputs(pool, gain, cost))


def test_mana_is_off_by_default_and_changes_nothing():
    plain, with_mana = result(DENSE), result(DENSE, mana_build(10, 0, 50))
    assert with_mana["checks"]["mana"] is None and with_mana["mana"] is None and with_mana["pass"] is plain["pass"]
    assert with_mana["proxy_clear_time_us"] == plain["proxy_clear_time_us"]


def test_mana_sustain_passes_when_regeneration_covers_the_cost_and_fails_when_the_pool_runs_dry():
    ok = result(DENSE, mana_build(200, 400, 80), mana_sustain=True)  # about 267 a second spent, 400 gained
    assert ok["checks"]["mana"] is True and ok["pass"] is True and ok["mana"]["first_short_at_us"] is None
    dry = result(DENSE, mana_build(200, 10, 80), mana_sustain=True)
    assert dry["checks"]["mana"] is False and dry["pass"] is False and dry["checks"]["alive"] is True
    assert dry["mana"]["first_short_at_us"] > 0 and "mana cannot pay" in dry["reasons"][-1]


def test_mana_pool_alone_can_carry_a_short_clear():
    assert result(OPEN, mana_build(1000, 0, 10), mana_sustain=True)["checks"]["mana"] is True
    assert result(OPEN, mana_build(100, 0, 10), mana_sustain=True)["checks"]["mana"] is False


def test_mana_sustain_refusals():
    with pytest.raises(ValueError, match="needs BuildInputs.mana"):
        result(DENSE, STRONG, mana_sustain=True)
    mom = w.BuildInputs(incoming.Defences(9000, mana=500, mana_share=100), NOVA, "area", 300_000, 15_000,
                        mana=w.ManaInputs(500, 10, 5))
    with pytest.raises(ValueError, match="Mind Over Matter"):
        result(DENSE, mom, mana_sustain=True)


# ---------------------------------------------------------------- the model tier result

def test_result_is_g3m_never_gameplay_validated_and_never_a_map_time():
    for wl in w.WORKLOADS:
        r = result(wl)
        assert (r["tier"], r["validation"], r["gameplay_validated"]) == ("G3M", "model_estimate", False)
        assert "not actual map completion time" in r["label"] and r["geometry"]["label"] == "proxy clear time"
        assert ("proxy_boss_time_us" in r) == (wl.kind == "boss") and ("proxy_clear_time_us" in r) == (wl.kind == "clear")
        assert r["assumptions"] == {k: a["value"] for k, a in sorted(wl.assumptions.items())}
        assert r["workload"]["hash"] == wl.hash and r["monster_stats_sha256"] == w.MONSTER_STATS_SHA256
        assert r["not_modeled"] and r["survival"]["modeled"] is True


def test_a_build_scored_against_another_workload_is_refused():
    tied = w.BuildInputs(STRONG.defences, NOVA, "area", 300_000, 15_000, scored_against=DENSE.hash)
    assert result(DENSE, tied)["build"]["damage_scored_against"] == DENSE.hash
    with pytest.raises(ValueError, match="another workload"):
        result(SPREAD, tied)


def test_result_is_deterministic():
    assert result(PHASED) == result(PHASED)


# ---------------------------------------------------------------- sensitivity

def test_sensitivity_runs_every_listed_alternative_and_some_flip_the_gate():
    for wl in w.WORKLOADS:
        rows = w.sensitivity(wl, STRONG, PAIR, RULES)
        want = sum(len(a["alternatives"]) for a in wl.assumptions.values())
        assert len(rows) == 1 + want and rows[0]["key"] is None and rows[0]["pass"] is True
        assert {r["key"] for r in rows[1:]} == set(wl.assumptions)  # every assumption has an alternative tested
        assert any(not r["pass"] for r in rows[1:]) and any(r["pass"] for r in rows[1:])


def test_sensitivity_can_rescore_the_build_for_each_variant():
    seen = []

    def build(wl):
        seen.append(wl.value("monster_level"))
        return STRONG
    w.sensitivity(DENSE, build, PAIR, RULES)
    assert {75, 80, 84} <= set(seen)


def test_clear_time_follows_the_route_assumption():
    base = result(DENSE)["proxy_clear_time_us"]
    assert result(DENSE.variant("route_speed_units_per_s", 60))["proxy_clear_time_us"] > base  # movement contributes (#82)


def test_dense_clears_faster_than_spread_for_an_area_build():
    assert result(DENSE)["proxy_clear_time_us"] < result(SPREAD)["proxy_clear_time_us"]


# ---------------------------------------------------------------- end to end

def test_strong_evidence_is_reproduced_by_the_fixture():
    stored = json.loads((EVIDENCE / "strong-results.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(strong_results(), sort_keys=True)) == stored
    assert b"\r" not in (EVIDENCE / "strong-results.json").read_bytes()


def test_a_scored_build_runs_all_four_workloads_without_observations_or_clips():
    import test_client_score as tcs
    scorer = tcs.scorer()
    out = {}
    for wl in w.WORKLOADS:
        score = scorer.score(tcs.build(nodes=(1,)), w.enemy_profile(wl, PAIR, RULES))
        assert score.status == "scored"
        b = w.BuildInputs.from_score(score, NOVA, "area", scored_against=wl.hash)
        assert b.damage_per_hit >= 1 and b.defences.life == score.survival["life"]
        out[wl.id] = w.run(wl, b, PAIR, RULES)
    assert set(out) == set(HASHES)
    for r in out.values():
        assert r["gameplay_validated"] is False and r["tier"] == "G3M" and isinstance(r["pass"], bool)
        assert r["build"]["damage_scored_against"] == r["workload"]["hash"]


def test_a_refused_score_is_not_turned_into_inputs():
    import test_client_score as tcs
    score = tcs.scorer().score(tcs.build(skill="nope"), w.enemy_profile(DENSE, PAIR, RULES))
    assert score.status == "refused"
    with pytest.raises(ValueError, match="refused"):
        w.BuildInputs.from_score(score, NOVA, "area")
