"""Model-tier clear and boss workloads (#132 item 2, #89 item 1): definitions, thresholds, result tier, sensitivity."""
import json
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

from client_constants_fixture import RULES
from workload_fixtures import MID, MONSTERS, NOVA, STRONG, VARIETIES, WEAK, client_data, for_workload, monsters, strong_results, varieties

from pob2opt.catalog import monster_stats, monster_varieties
from pob2opt.combat import ailments, geometry, incoming
from pob2opt.combat.buffs import apply_enemy
from pob2opt.combat.mitigation import mitigate
from pob2opt.domain.identity import content_hash
from pob2opt.evaluation import workloads as w

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
BENCH = ROOT / "benchmarks" / "p09-model-v1" / "workloads.json"
EVIDENCE = ROOT / "docs" / "evidence" / "P09-MODEL"
DATA = client_data()
HASHES = {
    "p09-model-clear-dense": "725c866050d39db6f77701a3a446ab7f90ec49b50161d36cfc4202409b06b649",
    "p09-model-clear-spread": "6119ee5d567a244296e208388407cd5ef062f78bd3e03faea7b0375e9d7b40ce",
    "p09-model-boss-open": "86950f19492cdd0b68bbf2d604a56c722a8f21b1b75a6dd89fc1ca04c959021e",
    "p09-model-boss-phased": "b96e07b3c5ece0b3ddaaa06c084d87f3441625e92134c5b915a2043d5829cf6b",
}
SET_HASH = "fd80e0b081f0da3240d91685410becadb3c5cb76a4bc08360feeb77b2283e347"
DENSE, SPREAD, OPEN, PHASED = (w.BY_ID[i] for i in HASHES)
S = 1_000_000
UNKILLABLE = incoming.Defences(10 ** 9)


def result(wl, build=STRONG, **kw):
    return w.run(wl, build, DATA, RULES, **kw)


def route_of(wl, data, pre):
    p = wl.value
    layout = w._layout(wl, w.life(wl, data))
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
    snap, digest = monsters()
    assert digest == w.MONSTER_STATS_SHA256 and snap["schema"] == monster_stats.SCHEMA
    assert snap["sources"]["steam_build"] == "27491293"
    vsnap, vdigest = varieties()
    assert vdigest == w.MONSTER_VARIETIES_SHA256 and vsnap["schema"] == monster_varieties.SCHEMA
    assert vsnap["sources"]["steam_build"] == "27491293"
    assert b"\r" not in MONSTERS.read_bytes() and b"\r" not in VARIETIES.read_bytes()


def test_a_snapshot_with_another_hash_is_refused():
    snap, _ = monsters()
    other = {**snap, "levels": [dict(r) for r in snap["levels"]]}
    other["levels"][0]["life"] += 1
    with pytest.raises(ValueError, match="monster stats"):
        w.load_data((other, content_hash(other)), varieties())
    with pytest.raises(ValueError, match="monster varieties"):
        w.load_data(monsters(), (varieties()[0], "0" * 64))
    vsnap, _ = varieties()
    changed = {**vsnap, "varieties": [list(r) for r in vsnap["varieties"]]}
    changed["varieties"][0][2] += 1
    with pytest.raises(ValueError, match="monster varieties"):
        w.load_data(monsters(), (changed, content_hash(changed)))
    with pytest.raises(ValueError, match="stale"):
        monster_varieties.load(vsnap, "0" * 64)
    short = {**vsnap, "resistances": [{**r, "fire": r["fire"][:4]} for r in vsnap["resistances"]]}
    with pytest.raises(ValueError, match="invalid row"):
        monster_varieties.load(short, content_hash(short))


# ---------------------------------------------------------------- client values reach the workload

def test_life_armour_evasion_and_hit_damage_come_from_the_client_tables():
    row = DATA.levels[80]
    pre = w.preset(DENSE, DATA, RULES)
    v = w.variety(DENSE, DATA)  # Any: life 100, damage 100, attack 830
    assert (v.life_multiplier, v.damage_multiplier, v.attack_speed) == (100, 100, 830)
    assert pre.enemy.armour == row.armour and pre.enemy.evasion == row.evasion
    layout = w._layout(DENSE, w.life(DENSE, DATA))
    assert {p.hp for p in layout.places} == {row.life} and len(layout.places) == 24
    hits = w._hits(DENSE, DATA, pre, route_of(DENSE, DATA, pre))
    assert dict(hits[0].hit.damage) == {"physical": float(row.damage)} and hits[0].hit.accuracy == row.accuracy
    assert hits[0].interval_us == 830_000  # the variety's AttackSpeed as milliseconds
    boss = w.variety(OPEN, DATA)
    brow = DATA.levels[80]
    assert (boss.life_multiplier, boss.damage_multiplier, boss.attack_speed) == (250, 250, 1500)
    assert w.life(OPEN, DATA) == brow.life * 250 // 100
    bpre = w.preset(OPEN, DATA, RULES)
    assert dict(w._hits(OPEN, DATA, bpre, route_of(OPEN, DATA, bpre))[0].hit.damage) == {"physical": float(brow.damage * F(5, 2))}


def test_resistances_of_the_frozen_sets_are_the_first_value_of_the_stated_tier():
    pre = w.preset(SPREAD, DATA, RULES)  # a fire resist 5 row, tier 4
    assert dict(pre.enemy.resistances) == {"fire": 15} and w.resistances(SPREAD, DATA)["fire"] == 15
    assert w.resistances(SPREAD.variant("resistance_tier", 1), DATA)["fire"] == 30
    assert dict(w.preset(PHASED, DATA, RULES).enemy.resistances) == {"cold": 30, "lightning": -15}  # a major cold resist and a minor lightning vulnerability
    assert dict(w.preset(OPEN, DATA, RULES).enemy.resistances) == {}
    for wl in w.WORKLOADS_3:  # the unique value at level 0, not at the level of the monster
        assert w.resistances(wl, DATA) == w.resistances(wl.with_rarity("unique"), DATA) == w.resistances(w.BY_ID[wl.id], DATA)
    with pytest.raises(ValueError, match="rarity"):
        DATA.tables.resistances_of(w.variety(SPREAD, DATA), 6, 0)


def _select(tables, life, damage, speed, boss, resist, prefix="Metadata/Monsters/"):
    for v in tables.varieties:
        if (v.id.startswith(prefix) and (v.life_multiplier, v.damage_multiplier, v.attack_speed, v.boss) == (life, damage, speed, boss)
                and (resist is None or tables.types[v.type]["resistances"] == resist)):
            return v


def test_pinned_variety_rows_match_their_selection_rule_in_the_snapshot():
    t = DATA.tables
    assert t.varieties[0].id == "Any" and w.ANY["index"] == 0
    rules = {"FIRE_SKELETON": (100, 100, 1500, False, [5]), "HUMANOID": (110, 100, 1500, False, [0]),
             "BOSS_250": (250, 250, 1500, True, [0]), "BOSS_288": (288, 250, 1500, True, [0]),
             "BOSS_375": (375, 285, 1500, True, None), "BOSS_PHASED": (288, 283, 1500, True, [2, 11]),
             "BOSS_SLOW": (300, 313, 6000, True, None)}
    for name, args in rules.items():
        pin = getattr(w, name)
        assert _select(t, *args).index == pin["index"] and t.variety(pin["index"], pin["id"]), name
    with pytest.raises(ValueError, match="is not"):
        t.variety(5, w.FIRE_SKELETON["id"])


def test_variety_alternatives_are_other_client_rows_that_resolve_in_the_snapshot():
    for wl in w.WORKLOADS:
        a = wl.assumptions["variety"]
        for row in [a["value"]] + a["alternatives"]:
            assert DATA.tables.variety(row["index"], row["id"]).id == row["id"] and row["rule"]
        assert len({r["index"] for r in [a["value"]] + a["alternatives"]}) == 3
    # a different variety changes the client values the run reads
    alt = SPREAD.variant("variety", SPREAD.assumptions["variety"]["alternatives"][0])
    assert w.interval_us(alt, DATA) != w.interval_us(SPREAD, DATA)


def test_rarity_is_the_only_life_multiplier_left_as_an_assumption():
    assert w.life(DENSE.variant("rarity_life_pct", 150), DATA) == w.life(DENSE, DATA) * 3 // 2
    assert "rarity" in w.NOT_MODELED[2] and "no rarity" in w.NOT_MODELED[2]
    assert "variety" not in {k for k in DENSE.assumptions if k.startswith("life")}


def test_dense_and_spread_use_the_geometry_presets():
    dense, spread = w._layout(DENSE, 1), w._layout(SPREAD, 1)
    assert {(p.x, p.y) for p in dense.places} >= {(0, 0), (12, 0), (0, 12)}  # a grid
    assert {p.y for p in spread.places} == {0} and [p.x for p in spread.places][:3] == [0, 60, 120]  # a line


def test_the_resolved_layout_positions_are_in_the_hash(monkeypatch):
    from pob2opt.combat import geometry
    assert DENSE.to_dict()["layout_positions"][:2] == [["t0", 0, 0], ["t1", 12, 0]]
    before = DENSE.hash
    real = geometry.dense_layout
    monkeypatch.setattr(geometry, "dense_layout", lambda n, sp, hp, prefix="t": real(n, sp + 1, hp, prefix))
    assert DENSE.hash != before
    monkeypatch.setattr(geometry, "spread_layout", lambda n, sp, hp, prefix="t": real(n, sp, hp, prefix))
    assert SPREAD.hash != w.BY_ID["p09-model-clear-spread"].variant("route_stops", 1).hash  # sanity: other fields differ too
    assert DENSE.positions() != [["t0", 0, 0]]


def test_boss_windows_are_absolute_from_the_arrival_and_the_slam_is_a_second_stream():
    pre = w.preset(PHASED, DATA, RULES)
    boss = w._layout(PHASED, w.life(PHASED, DATA)).places[0]
    arrive = 2 * S  # 200 units at 100 units a second
    assert boss.windows == ((arrive, arrive + 20 * S), (arrive + 30 * S, arrive + 50 * S), (arrive + 60 * S, arrive + 300 * S))
    hits = w._hits(PHASED, DATA, pre, route_of(PHASED, DATA, pre))
    assert len(hits) == 2 and {h.interval_us for h in hits} == {1_500_000, 6_000_000}
    assert dict(hits[1].hit.damage) == {"fire": float(DATA.levels[83].damage * 4)}


def test_invulnerability_windows_make_the_boss_time_longer_than_its_damage_alone():
    slow = w.BuildInputs(UNKILLABLE, NOVA, "area", 300_000, 700)  # outlasts the first 20 s window
    r = result(PHASED, slow)
    r2 = result(PHASED.variant("targetable_windows_s", [[0, 300]]), slow)
    assert r["geometry"]["wait_us"] > 0 and r2["geometry"]["wait_us"] == 0
    assert r["proxy_boss_time_us"] > r2["proxy_boss_time_us"]


# ---------------------------------------------------------------- thresholds

def test_strong_build_passes_all_four_and_weak_build_fails_all_four():
    for wl in w.WORKLOADS:
        r = result(wl, for_workload(wl))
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
    r = result(OPEN, w.BuildInputs(UNKILLABLE, NOVA, "area", 300_000, 1))  # one damage a hit: still alive when the window closes
    assert r["complete"] is False and r["proxy_boss_time_us"] is None and r["pass"] is False
    assert any("incomplete" in x for x in r["reasons"])


# ---------------------------------------------------------------- opt-in mana sustain

def mana_build(pool, gain, cost, damage=15_000):
    return w.BuildInputs(STRONG.defences, NOVA, "area", 300_000, damage, mana=w.ManaInputs(pool, gain, cost))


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
    assert result(OPEN, mana_build(1000, 0, 10, 1_800), mana_sustain=True)["checks"]["mana"] is True
    assert result(OPEN, mana_build(100, 0, 10, 1_800), mana_sustain=True)["checks"]["mana"] is False


def test_mana_sustain_refusals():
    with pytest.raises(ValueError, match="needs BuildInputs.mana"):
        result(DENSE, STRONG, mana_sustain=True)
    mom = w.BuildInputs(incoming.Defences(9000, mana=500, mana_share=100), NOVA, "area", 300_000, 15_000,
                        mana=w.ManaInputs(500, 10, 5))
    with pytest.raises(ValueError, match="Mind Over Matter"):
        result(DENSE, mom, mana_sustain=True)


def test_mind_over_matter_is_refused_first_through_from_score():
    from pob2opt.evaluation import client_score as cs
    base = {"life": 9000, "energy_shield": 0, "armour": 0, "evasion": 0, "resistances": ()}
    mom = {"mana": 500, "mind_over_matter": True, "cost_resource": "mana", "gain": 10.0, "cost_per_use": 5}
    plain = {"mana": 500, "mind_over_matter": False, "cost_resource": "mana", "gain": 10.0, "cost_per_use": 5}

    def score(mana):
        return cs.Score("scored", (), True, F(1), F(5000), None, F(10, 3), 100, {**base, "mana": mana})
    b = w.BuildInputs.from_score(score(mom), NOVA, "area")
    assert b.mana is None and b.defences.mana_share == 100 and b.defences.mana == 500
    with pytest.raises(ValueError, match="Mind Over Matter"):  # not "needs BuildInputs.mana"
        result(DENSE, b, mana_sustain=True)
    ok = w.BuildInputs.from_score(score(plain), NOVA, "area")
    assert ok.mana == w.ManaInputs(500, 10.0, 5) and result(DENSE, ok, mana_sustain=True)["checks"]["mana"] is not None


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
        rows = w.sensitivity(wl, for_workload(wl), DATA, RULES)
        want = sum(len(a["alternatives"]) for a in wl.assumptions.values())
        assert len(rows) == 1 + want and rows[0]["key"] is None and rows[0]["pass"] is True
        assert {r["key"] for r in rows[1:]} == set(wl.assumptions)  # every assumption has an alternative tested
        assert any(not r["pass"] for r in rows[1:]) and any(r["pass"] for r in rows[1:])


def test_sensitivity_can_rescore_the_build_for_each_variant():
    seen = []

    def build(wl):
        seen.append(wl.value("monster_level"))
        return STRONG
    w.sensitivity(DENSE, build, DATA, RULES)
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
        score = scorer.score(tcs.build(nodes=(1,)), w.enemy_profile(wl, DATA, RULES))
        assert score.status == "scored"
        b = w.BuildInputs.from_score(score, NOVA, "area", scored_against=wl.hash)
        assert b.damage_per_hit >= 1 and b.defences.life == score.survival["life"]
        out[wl.id] = w.run(wl, b, DATA, RULES)
    assert set(out) == set(HASHES)
    for r in out.values():
        assert r["gameplay_validated"] is False and r["tier"] == "G3M" and isinstance(r["pass"], bool)
        assert r["build"]["damage_scored_against"] == r["workload"]["hash"]


def test_a_refused_score_is_not_turned_into_inputs():
    import test_client_score as tcs
    score = tcs.scorer().score(tcs.build(skill="nope"), w.enemy_profile(DENSE, DATA, RULES))
    assert score.status == "refused"
    with pytest.raises(ValueError, match="refused"):
        w.BuildInputs.from_score(score, NOVA, "area")


HASHES_3 = {
    "p09-model-clear-dense": "dcec4afe93fdfb8a62bbeb529c3d9ab34a33d1831792fcc2926e34b3bdfff8e6",
    "p09-model-clear-spread": "a33e4f6d3641322b1aec4ff395267bf75ff0b0d46a26442b7732a37d88028a33",
    "p09-model-boss-open": "0c9edb03b6ad88fb8dc200870fcfec7cd5b54df5494110fd358225d9ec9b2820",
    "p09-model-boss-phased": "9e7b2612d759c1f0ebeca1c66951b8edaac1427cd622282a60a94711d1eb84c9",
}


def test_set_3_hashes_are_pinned_and_rarity_changes_life_and_damage():
    s = w.workload_set(w.SET_VERSION_3)
    assert s["hashes"] == HASHES_3
    assert s["set_hash"] == "c691296eb479c95d95e52666f43f40569ce4e80be08a02848f083c71845bb0fb"
    normal = w.BY_ID_3["p09-model-clear-dense"]
    assert w.life(normal.with_rarity("rare"), DATA) == w.life(normal, DATA) * 8
    assert w.life(normal.with_rarity("unique"), DATA) == w.life(normal, DATA) * 29
    assert w._multiplier(normal.with_rarity("unique"), DATA) == w._multiplier(normal, DATA) * F(65, 100)


HASHES_4 = {
    "p09-model-clear-dense": "09e752a9a1a5feb5d9bc56008b5d4ad258b725bcad9f820fb38063dff4af50c2",
    "p09-model-clear-spread": "3c03e82217568c8f64ac9adb10492f3c6ae7e5737fa3e938e3f93d3cb702cd42",
    "p09-model-boss-open": "f9fb4a7d6c27a668f6d8ef886c6279d118d15c0079ccf53bbc5f056dcff2a470",
    "p09-model-boss-phased": "554349552b8a5dc7e7fe167a96ebbcdbdd888cde3ce1558218e469c6577e1ec8",
}
SPREAD_4, PHASED_4 = w.BY_ID_4["p09-model-clear-spread"], w.BY_ID_4["p09-model-boss-phased"]


def _res(wl):
    return {e: v for e, v in w.resistances(wl, DATA).items() if v}


def test_set_4_hashes_are_pinned_and_only_the_resistances_differ_from_set_3():
    s = w.workload_set(w.SET_VERSION_4)
    assert s["version"] == w.DEFAULT_SET_VERSION == "p09-model-workloads/4" and s["hashes"] == HASHES_4
    for wl in w.WORKLOADS_4:
        new = {"resistance_tier", "resistance_between_levels"}
        assert {k: v for k, v in wl.assumptions.items() if k not in new} == {k: v for k, v in w.BY_ID_3[wl.id].assumptions.items() if k not in new}
        assert wl.value("rarity") == "normal" and wl.assumptions["resistance_tier"]["alternatives"] == [4, 3, 1]
    with pytest.raises(ValueError, match="resistance_between_levels"):
        w.WorkloadDef("x", "clear", "dense", w.WORKLOADS_3[0].assumptions, w.SET_VERSION_4)


def test_set_4_reads_the_resistances_of_the_rarity_at_the_monster_level():
    assert _res(SPREAD_4) == {"fire": 30} and _res(PHASED_4) == {"cold": 75, "lightning": -30}
    assert [_res(PHASED_4.with_rarity(r))["cold"] for r in ("magic", "rare", "unique")] == [60, 50, 90]
    assert _res(PHASED_4.variant("resistance_tier", 3))["cold"] == 50 and _res(PHASED_4.variant("resistance_tier", 4))["cold"] == 90
    unique = SPREAD_4.with_rarity("unique")
    assert _res(unique) == _res(unique.variant("resistance_between_levels", "step")) == {"fire": 45}
    low = unique.variant("monster_level", 75)  # between the levels 64 (20) and 76 (45)
    assert _res(low) == {"fire": 43} and _res(low.variant("resistance_between_levels", "step")) == {"fire": 20}


def test_the_monster_maximum_applies_after_exposure():
    enemy = w.preset(PHASED_4.with_rarity("unique"), DATA, RULES).enemy
    assert dict(enemy.resistances) == {"cold": 90, "lightning": -15}
    for exposure, through in ((0, 25), (15, 25), (30, 40)):
        exposed = apply_enemy(enemy, (("cold", exposure),))
        assert mitigate({"cold": F(100)}, exposed, RULES) == {"cold": through}, exposure
        assert ailments.enemy_multiplier("cold", exposed, RULES, 0)[0] == F(through, 100), exposure


@pytest.mark.parametrize("tier", [0, -1, 5, "unique"])
@pytest.mark.parametrize("wl", [w.BY_ID["p09-model-boss-phased"], PHASED_4], ids=["set 2", "set 4"])
def test_an_unknown_resistance_tier_is_refused(wl, tier):
    with pytest.raises(ValueError, match="resistance_tier"):
        _res(wl.variant("resistance_tier", tier))


def test_every_set_4_workload_and_its_sensitivity_runs():
    for wl in w.WORKLOADS_4:
        build = for_workload(wl)
        assert w.run(wl, build, DATA, RULES)["workload"]["set_version"] == w.SET_VERSION_4
        rows = w.sensitivity(wl, build, DATA, RULES)
        assert {"resistance_tier", "resistance_between_levels"} <= {r["key"] for r in rows}
