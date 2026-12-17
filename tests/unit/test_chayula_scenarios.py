"""CH-02 scenario checks (#158). Offline. Expected values live only here."""

import copy
import json
import re
from fractions import Fraction

import pytest

from pob2opt.chayula import scenarios as S
from pob2opt.domain.identity import canonical_json

PATHS = sorted(S.DEV_DIR.glob("*.json"))


def dev(name):
    return S.load(S.DEV_DIR / f"{name}.json")


def test_fixture_ids():
    assert [p.stem for p in PATHS] == [
        "moving_boss_dev", "route_dev", "stationary_boss_dev", "trace_blocked_dash",
        "trace_line_100m", "trace_rare_solo", "trace_straggler", "trace_two_pack"]


def test_two_loads_give_identical_event_inputs():
    for path in PATHS:
        a, b = S.load(path), S.load(path)
        assert a == b
        for seed in S.DEV_SEEDS:
            assert S.event_inputs(a, seed) == S.event_inputs(b, seed)
    route = dev("route_dev")
    assert len({json.dumps(S.event_inputs(route, s)) for s in S.DEV_SEEDS}) == 3
    with pytest.raises(ValueError, match="seed"):
        S.event_inputs(route, 12)


def test_straight_path_times():
    sc = dev("trace_line_100m")
    a, b = sc["start"]["pos"], sc["finish"]["pos"]
    assert S.leg(sc, a, b, 5) == ("walk", 20000)
    assert S.leg(sc, a, b, 10) == ("walk", 10000)
    assert S.travel_ms((0, 0), (30, 40), 10) == 5000


def test_blocked_dash_falls_back_to_walk():
    sc = dev("trace_blocked_dash")
    a, b = (0, 0), (20, 0)
    assert S.blocked(sc, a, b, "dash") and not S.blocked(sc, a, b, "walk")
    assert S.leg(sc, a, b, 10, dash=True) == ("walk", 2000)
    clear = {**sc, "obstacles": []}
    assert S.leg(clear, a, b, 10, dash=True) == ("dash", 300)
    assert S.leg(clear, a, (40, 0), 10, dash=True) == ("walk", 4000)


def test_straggler_adds_a_detour_and_cannot_be_skipped():
    sc = dev("trace_straggler")
    ev = S.hand_trace(sc, 10, 1000)
    assert [e["kind"] for e in ev] == ["walk", "kill", "walk", "kill", "walk"]
    assert ev[-1]["t"] + ev[-1]["duration"] == 18000
    skipped = {**sc, "required": ["p1"]}
    assert sum(e["duration"] for e in S.hand_trace(skipped, 10, 1000)) == 11000
    run = dict(life_min=900, elapsed_ms=11000, max_idle_ms=0, killed=["p1"], finished=True)
    assert S.classify(sc, run) == "incomplete_kill"


def test_rare_without_adds_is_one_rare():
    sc = dev("trace_rare_solo")
    es = S.entities(sc)
    assert [(e["rarity"], e["life"]) for e in es] == [("rare", 3000)]
    assert sum(e["duration"] for e in S.hand_trace(sc, 10, 1000)) == 9000
    adds = [e for e in S.entities(dev("route_dev")) if e["pack"] == "p04"]
    assert [e["rarity"] for e in adds] == ["rare", "normal", "normal", "normal", "normal"]


def test_two_pack_trace_is_hand_solvable():
    ev = S.hand_trace(dev("trace_two_pack"), 10, 1000)
    assert [(e["id"], e["t"], e["duration"], e["kind"]) for e in ev] == [
        ("walk_p1", 0, 3000, "walk"), ("kill_p1", 3000, 2000, "kill"),
        ("walk_p2", 5000, 4000, "walk"), ("kill_p2", 9000, 3000, "kill"),
        ("walk_finish", 12000, 3000, "walk")]
    assert all(e["ref"] is None for e in ev)


def test_route_and_boss_composition():
    route = dev("route_dev")
    assert len(route["packs"]) == 10
    assert {p["kind"] for p in route["packs"]} == {"dense", "scattered", "magic", "rare_adds", "rare_solo"}
    assert {t["type"] for t in (p["trigger"] for p in route["packs"])} == {"proximity", "kill", "time"}
    assert dev("stationary_boss_dev")["packs"][0]["move"] is None
    boss = dev("moving_boss_dev")["packs"][0]
    assert S.position_at(boss, 0) == (0, 20)
    assert S.position_at(boss, 10000) == (Fraction(15), Fraction(20))
    assert S.position_at(boss, 30000) == (30, 5)
    assert S.position_at(boss, 99999) == (0, -10)


ROUTE = dict(life_min=900, elapsed_ms=100000, max_idle_ms=5000,
             killed=[f"p{i:02d}" for i in range(1, 11)], finished=True)
BOSS = dict(life_min=900, elapsed_ms=40000, max_idle_ms=2000, killed=["b1"], finished=False)


@pytest.mark.parametrize("name, run, want", [
    ("route_dev", ROUTE, "success"),
    ("route_dev", {**ROUTE, "life_min": 0}, "death"),
    ("route_dev", {**ROUTE, "life_min": 0, "elapsed_ms": 300000}, "death"),
    ("route_dev", {**ROUTE, "elapsed_ms": 240000}, "success"),
    ("route_dev", {**ROUTE, "elapsed_ms": 240001}, "overtime"),
    ("route_dev", {**ROUTE, "max_idle_ms": 30000}, "stall"),
    ("route_dev", {**ROUTE, "killed": ROUTE["killed"][:-1]}, "incomplete_kill"),
    ("route_dev", {**ROUTE, "finished": False}, "incomplete_kill"),
    ("stationary_boss_dev", BOSS, "success"),
    ("stationary_boss_dev", {**BOSS, "killed": [], "elapsed_ms": 60000}, "success"),
    ("stationary_boss_dev", {**BOSS, "killed": [], "elapsed_ms": 50000}, "incomplete_kill"),
    ("stationary_boss_dev", {**BOSS, "killed": [], "elapsed_ms": 60000, "max_idle_ms": 15000}, "stall"),
    ("stationary_boss_dev", {**BOSS, "killed": [], "elapsed_ms": 60000, "life_min": -5}, "death"),
    ("moving_boss_dev", {**BOSS, "elapsed_ms": 60001}, "overtime"),
])
def test_outcome_rules(name, run, want):
    assert S.classify(dev(name), run) == want


@pytest.mark.parametrize("key", ["score_weight", "reference_build", "winner", "expected_dps"])
def test_forbidden_keys_are_rejected(key):
    for where in (lambda s: s, lambda s: s["packs"][0], lambda s: s["start"]):
        sc = copy.deepcopy(dev("route_dev"))
        where(sc)[key] = 1
        with pytest.raises(ValueError, match="forbidden key"):
            S.validate(sc)


@pytest.mark.parametrize("edit", [
    lambda s: s["packs"].pop(),
    lambda s: s.update(seeds=[11]),
    lambda s: s.update(split="sealed"),
    lambda s: s["packs"][0]["members"].update(life=1.5),
    lambda s: s["packs"][0]["members"].update(life=True),
    lambda s: s["packs"][5]["trigger"].update(ref="p07"),
    lambda s: s["obstacles"][0].update(rect=[5, 5, 1, 1]),
    lambda s: s.update(extra=1),
    lambda s: s["units"].update(length="ft"),
])
def test_invalid_scenarios_are_rejected(edit):
    sc = copy.deepcopy(dev("route_dev"))
    edit(sc)
    with pytest.raises(ValueError):
        S.validate(sc)


def test_floats_are_rejected_at_parse():
    for raw in (b'{"a": 1.5}', b'{"a": 1e3}', b'{"a": NaN}'):
        with pytest.raises(ValueError):
            S.parse(raw)


def test_checked_in_manifest_matches_fixtures():
    S.verify()
    assert json.loads(S.MANIFEST.read_bytes())["sealed"] is not None


# ------------------------------------------------------------------- sealing

def test_sealed_bundle_is_replayable_and_avoids_development_points():
    avoid = set().union(*(S.points(S.load(p)) for p in PATHS))
    for seed in (101, 202):
        bundle = S.sealed_bundle(seed, "t01", avoid)
        assert set(bundle) == set(S.PARTS)
        for key, sc in bundle.items():
            assert S.validate(sc)["kind"] == key and not S.points(sc) & avoid
        assert bundle == S.sealed_bundle(seed, "t01", avoid)
    first = S.sealed_bundle(101, "t01", set())
    again = S.sealed_bundle(101, "t01", S.points(first["route"]))
    assert again["route"] != first["route"]


@pytest.fixture
def sealed(tmp_path):
    manifest = tmp_path / "manifest.json"
    S._write(manifest, S._skeleton())
    S.freeze(manifest)
    out = tmp_path / "private"
    S.seal(out, manifest)
    return manifest, out


def test_seal_and_verify_round_trip(sealed):
    manifest, out = sealed
    S.verify(manifest)
    S.verify(manifest, private=out)
    rows = json.loads(manifest.read_bytes())["sealed"]["variants"]
    assert len(rows) == 10
    for row in rows:
        assert all(re.fullmatch(r"[0-9a-f]{64}", v) for k, v in row.items() if k != "id")
    private = [json.loads(f.read_bytes()) for f in sorted(out.glob("variant_*.json"))]
    seeds = [v["seed"] for v in private]
    assert len(set(seeds)) == 10 and not set(seeds) & set(S.DEV_SEEDS)
    text = manifest.read_text()
    assert not any(v["nonce"] in text for v in private)


def test_freeze_and_seal_refusals(sealed, tmp_path):
    manifest, out = sealed
    with pytest.raises(ValueError, match="already frozen"):
        S.freeze(manifest)
    with pytest.raises(ValueError, match="already published"):
        S.seal(tmp_path / "again", manifest)
    fresh = tmp_path / "fresh.json"
    S._write(fresh, S._skeleton())
    with pytest.raises(ValueError, match="freeze development first"):
        S.seal(tmp_path / "early", fresh)
    S.freeze(fresh)
    with pytest.raises(ValueError, match="not empty"):
        S.seal(out, fresh)
    inside = S.ROOT / "sealed_must_not_exist"
    with pytest.raises(ValueError, match="outside the checkout"):
        S.seal(inside, fresh)
    assert not inside.exists()


def _edit_variant(out, change):
    path = out / "variant_01.json"
    v = json.loads(path.read_bytes())
    change(v)
    path.write_bytes(canonical_json(v))


def test_public_manifest_tamper_is_detected(sealed):
    manifest, _ = sealed
    m = json.loads(manifest.read_bytes())
    m["development"]["route_dev"]["geometry"] = "0" * 64
    S._write(manifest, m)
    with pytest.raises(ValueError, match="development hashes differ"):
        S.verify(manifest)


def test_private_tamper_is_detected(sealed):
    manifest, out = sealed
    def change_life(variant):
        first = variant["bundle"]["route"]["packs"][0]
        # Shuffled routes can start with a solo rare, which has no members.
        target = first["leader"] or first["members"]
        target["life"] += 1

    _edit_variant(out, change_life)
    with pytest.raises(ValueError, match="commitment mismatch"):
        S.verify(manifest, private=out)


def test_development_seed_in_sealed_set_is_rejected(sealed):
    manifest, out = sealed
    _edit_variant(out, lambda v: v.update(seed=S.DEV_SEEDS[0]))
    with pytest.raises(ValueError, match="seed ids"):
        S.verify(manifest, private=out)


def test_development_geometry_in_sealed_set_is_rejected(sealed):
    manifest, out = sealed

    def reuse(v):
        route = copy.deepcopy(dev("route_dev"))
        route.update(split="sealed", seeds=[v["seed"]], id="route_s01")
        v["bundle"]["route"] = route

    _edit_variant(out, reuse)
    with pytest.raises(ValueError, match="geometry overlap"):
        S.verify(manifest, private=out)


def test_diagonal_travel_never_rounds_down():
    assert S.travel_ms([0, 0], [1, 1], 2) == 708
    assert S.travel_ms([1, 1], [1, 1], 2) == 0
    with pytest.raises(ValueError, match="speed"):
        S.travel_ms([0, 0], [1, 1], 0)


def test_translation_and_repeated_layout_guard():
    base = dev("stationary_boss_dev")
    shifted = copy.deepcopy(base)
    shifted["start"]["pos"][0] += 100
    for pack in shifted["packs"]:
        pack["pos"][0] += 100
    for obstacle in shifted["obstacles"]:
        for i in (0, 2):
            obstacle["rect"][i] += 100
    assert S.geometry(shifted) == S.geometry(base)
    first = S.sealed_bundle(101, "t01", set())
    used = {S.geometry(sc) for sc in first.values()}
    second = S.sealed_bundle(101, "t02", set(), used)
    assert not used.intersection(S.geometry(sc) for sc in second.values())
