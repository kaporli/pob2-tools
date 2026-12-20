"""Scenario geometry and proxy clear time (#82): synthetic fixtures, no client or PoB access."""
import pytest

from pob2opt.catalog import skill_geometry as sg
from pob2opt.combat import geometry as g
from pob2opt.domain.identity import content_hash


def snap(effects, conflicts=None):
    s = {"schema": sg.SCHEMA, "radius_units_per_metre": 10, "pathfinding_base_speed": 37,
         "effects": effects, "conflicts": conflicts or {},
         "gem_levels": {k: [[1, 3]] for k in list(effects) + list(conflicts or {})}}
    return sg.load(s, content_hash(s)), s


EFFECTS = {
    "Nova": {"constants": {sg.RADIUS: 32}, "levels": {}},
    "Bolt": {"constants": {"projectile_base_number_of_targets_to_pierce": 1},
             "levels": {"1": {"base_number_of_projectiles": 2}, "2": {"base_number_of_projectiles": 3}}},
    "Arc": {"constants": {"number_of_chains": 5}, "levels": {}},
}
SNAP, RAW = snap(EFFECTS)


def clear(route, geom, cast):
    return g.simulate(route, geom, cast)


# ---- catalog projection ----

def test_project_reads_constants_and_levels_and_flags_conflicts():
    tables = {
        "Stats": [{"Id": sg.RADIUS}, {"Id": "base_number_of_projectiles"}, {"Id": "other"}] + [
            {"Id": n} for n in sg.STATS[1:] if n != "base_number_of_projectiles"],
        "GrantedEffects": [{"Id": "A", "StatSet": 0}, {"Id": "B", "StatSet": 1}, {"Id": "C", "StatSet": 2}],
        "GrantedEffectStatSets": [
            {"ConstantStats": [0, 2], "ConstantStatsValues": [32, 9]},
            {"ConstantStats": [2], "ConstantStatsValues": [1]},
            {"ConstantStats": [0], "ConstantStatsValues": [24]}],
        "GrantedEffectStatSetsPerLevel": [
            {"StatSet": 1, "GemLevel": 1, "AdditionalStats": [1], "AdditionalStatsValues": [4]},
            {"StatSet": 2, "GemLevel": 1, "AdditionalStats": [0], "AdditionalStatsValues": [0]}],
    }
    effects, conflicts, gem_levels = sg.project(tables)
    assert gem_levels == {"A": [], "B": [[1, 1]], "C": [[1, 1]]}
    assert effects["A"] == {"constants": {sg.RADIUS: 32}, "levels": {}}
    assert effects["B"]["levels"] == {"1": {"base_number_of_projectiles": 4}}
    assert conflicts == {"C": [sg.RADIUS]} and "C" not in effects


def test_conflicting_effect_is_refused():
    snapshot, _ = snap({}, {"C": [sg.RADIUS]})
    with pytest.raises(ValueError, match="combination rule unknown"):
        g.skill_geometry(snapshot, "C", 1)


def test_unit_and_speed_parsers():
    csd = f"description\n\t2 {sg.RADIUS} quality_x\n\t2\n\t\t10 # \"metre\" divide_by_ten_1dp_if_required 1\n\tlang \"French\"\n"
    assert sg.radius_units_per_metre(csd) == 10
    with pytest.raises(ValueError):
        sg.radius_units_per_metre(csd.replace("divide_by_ten_1dp_if_required", "x"))
    with pytest.raises(ValueError):
        sg.radius_units_per_metre(csd.replace("metre", "unit"))
    assert sg.base_speed("Pathfinding\n{\n\tbase_speed = 37\n}\n") == 37


def test_stale_snapshot_refused():
    with pytest.raises(ValueError):
        sg.load(RAW, "0" * 64)


def test_skill_geometry_counts():
    nova = g.skill_geometry(SNAP, "Nova", 1)
    assert (nova.radius_units, nova.projectiles, nova.contact_cap) == (32, 1, 1)
    assert g.skill_geometry(SNAP, "Bolt", 2).contact_cap == 3 * 2
    assert g.skill_geometry(SNAP, "Arc", 1).contact_cap == 6
    assert g.skill_geometry(SNAP, "Nova", 1, radius_units=50).radius_units == 50


def test_unknown_effect_and_missing_level_refused():
    with pytest.raises(ValueError, match="unknown granted effect"):
        g.skill_geometry(SNAP, "Nvoa", 1)
    with pytest.raises(ValueError, match="no gem level 4"):
        g.skill_geometry(SNAP, "Nova", 4)
    with pytest.raises(ValueError, match="no gem level 0"):
        g.skill_geometry(SNAP, "Nova", 0)


def test_pinned_hash_is_the_default():
    with pytest.raises(ValueError):
        sg.load(RAW)  # not the pinned snapshot
    assert len(sg.PINNED_HASH) == 64


# ---- layout ----

def test_presets_and_validation():
    d, s = g.dense_layout(9, 5, 10), g.spread_layout(9, 50, 10)
    assert {(p.x, p.y) for p in d.places} == {(x * 5, y * 5) for x in range(3) for y in range(3)}
    assert [p.x for p in s.places] == [i * 50 for i in range(9)]
    with pytest.raises(ValueError):
        g.Layout((g.Place("a", 0, 0, 1), g.Place("a", 1, 1, 1)))
    with pytest.raises(ValueError):
        g.Place("a", 0, 0, 1, windows=((5, 3),))
    with pytest.raises(ValueError):
        g.Place("a", 0, 0, 1, windows=((0, 5), (4, 8)))


# ---- overlap and caps ----

def test_area_hits_follow_overlap():
    geom = g.skill_geometry(SNAP, "Nova", 1)  # radius 32
    places = (g.Place("a", 0, 0, 5), g.Place("b", 32, 0, 5), g.Place("c", 33, 0, 5), g.Place("d", 0, 32, 5))
    h = g.resolve_use(places, geom, "area", (0, 0))
    assert h.targets == ("a", "b", "d") and h.cap is None  # boundary inclusive, 33 outside
    h = g.resolve_use(places, geom, "area", (20, 0), center="primary")  # nearest to (20, 0) is b at (32, 0)
    assert h.targets == ("a", "b", "c")


@pytest.mark.parametrize("effect,level", [("Nova", 1), ("Bolt", 1), ("Bolt", 2), ("Arc", 1)])
@pytest.mark.parametrize("n", [1, 3, 8, 30])
def test_contact_never_exceeds_cap(effect, level, n):
    geom = g.skill_geometry(SNAP, effect, level)
    h = g.resolve_use(g.dense_layout(n, 3, 5).places, geom, "contact", (0, 0), stacking="stack")
    assert len(set(h.targets)) == min(n, geom.contact_cap)
    assert len(h.targets) == max(min(n, geom.contact_cap), geom.projectiles)


def test_contact_nearest_first_and_untargetable_not_selectable():
    geom = g.skill_geometry(SNAP, "Bolt", 1)  # cap 4
    places = tuple(g.Place(f"t{i}", i * 10, 0, 5) for i in range(6))
    assert g.resolve_use(places, geom, "contact", (0, 0)).targets == ("t0", "t1", "t2", "t3")
    places = (g.Place("boss", 0, 0, 5, windows=((100, 200),)),) + places[1:]
    assert "boss" not in g.resolve_use(places, geom, "contact", (0, 0), t_us=0).targets


def test_shotgun_on_few_targets_is_refused_or_stacked():
    geom = g.skill_geometry(SNAP, "Bolt", 2)  # 3 projectiles, pierce 1: cap 6
    one = g.dense_layout(1, 3, 5).places
    with pytest.raises(ValueError, match="stacking"):
        g.resolve_use(one, geom, "contact", (0, 0))
    assert g.resolve_use(one, geom, "contact", (0, 0), stacking="stack").targets == ("t0", "t0", "t0")
    two = g.dense_layout(2, 3, 5).places
    assert g.resolve_use(two, geom, "contact", (0, 0), stacking="stack").targets == ("t0", "t1", "t0")
    # damage counts every stacked hit and a kill is counted once
    r = g.simulate(g.Route((g.Stop(g.Layout(one), 0),), 100), geom, g.Cast("contact", 100_000, 3, stacking="stack"))
    assert r.complete and r.casts == 1 and r.damage == 9 and r.kills == 1 and r.max_targets_in_a_use == 1


def test_hit_exactly_at_window_end_is_blocked_and_start_is_open():
    boss = g.Place("b", 0, 0, 10, windows=((100, 200),))
    assert boss.targetable(100) and boss.targetable(199) and not boss.targetable(200) and not boss.targetable(99)


def test_area_without_radius_refused():
    with pytest.raises(ValueError):
        g.resolve_use((g.Place("a", 0, 0, 1),), g.skill_geometry(SNAP, "Arc", 1), "area", (0, 0))


# ---- clear time ----

NOVA = g.skill_geometry(SNAP, "Nova", 1)
CAST = g.Cast("area", interval_us=500_000, damage_per_hit=10)


def test_movement_contributes_to_clear_time():
    layout = g.dense_layout(1, 5, 10)
    base = clear(g.Route((g.Stop(layout, 0),), 100), NOVA, CAST)
    walk = clear(g.Route((g.Stop(layout, 250),), 100), NOVA, CAST)
    fast = clear(g.Route((g.Stop(layout, 250),), 200), NOVA, CAST)
    assert walk.travel_us == 2_500_000 and fast.travel_us == 1_250_000
    assert walk.clear_time_us == base.clear_time_us + 2_500_000
    assert walk.clear_time_us - fast.clear_time_us == 1_250_000
    assert clear(g.Route((g.Stop(layout, 1),), 3), NOVA, CAST).travel_us == 333_334  # rounds up


def test_dense_clears_faster_than_spread():
    dense = clear(g.Route((g.Stop(g.dense_layout(9, 8, 30), 0),), 100), NOVA, CAST)
    spread = clear(g.Route((g.Stop(g.spread_layout(9, 100, 30), 0),), 100), NOVA, CAST)
    assert dense.complete and spread.complete
    assert dense.casts < spread.casts == 9 * 3
    assert dense.max_targets_in_a_use > 1 and spread.max_targets_in_a_use == 1
    assert dense.clear_time_us < spread.clear_time_us


def test_contact_cap_bounds_each_use_in_a_run():
    geom = g.skill_geometry(SNAP, "Bolt", 1)  # cap 4
    r = clear(g.Route((g.Stop(g.dense_layout(10, 3, 10), 0),), 100), geom, g.Cast("contact", 100_000, 10))
    assert r.complete and r.max_targets_in_a_use == 4 and all(len(u[2]) <= 4 for u in r.uses)
    assert r.casts == 3 and r.kills == 10  # 4 + 4 + 2 in nearest-first order with one hit each


def test_invulnerable_boss_takes_no_damage_and_only_windows_count():
    boss = g.Place("boss", 0, 0, 30, windows=((2_000_000, 2_400_000),))
    minion = g.Place("m", 1, 0, 10)
    cast = g.Cast("area", interval_us=500_000, damage_per_hit=10)
    r = clear(g.Route((g.Stop(g.Layout((boss, minion)), 0),), 100), NOVA, cast)
    # the minion dies on the first cast while the boss is inside the area and invulnerable
    assert r.uses[0] == (0, 0, ("m",), ("boss",)) and r.blocked_hits == 1
    # nothing else lands before the window opens; the actor waits from 0.5 s to 2.0 s
    assert r.wait_us == 1_500_000 and all(u[1] >= 2_000_000 for u in r.uses[1:])
    # window [2.0, 2.4) allows casts at 2.0 only (next would be 2.5): 10 damage, not enough for 30 hp
    assert r.damage == 10 + 10 and not r.complete
    assert r.reason == "remaining targets are never targetable again" and r.clear_time_us is None


def test_boss_dies_across_two_windows():
    boss = g.Place("boss", 0, 0, 30, windows=((1_000_000, 1_600_000), (4_000_000, 4_600_000)))
    r = clear(g.Route((g.Stop(g.Layout((boss,)), 0),), 100), NOVA, g.Cast("area", 250_000, 10, hit_delay_us=100_000))
    # hits land at 1.0 s and 1.25 s and 1.5 s (window 1), then 4.0 s would be the next: 30 damage needs three
    assert r.complete and r.casts == 3 and r.damage == 30
    assert [u[1] for u in r.uses] == [1_000_000, 1_250_000, 1_500_000] and r.clear_time_us == 1_500_000
    assert r.wait_us == 900_000


def test_label_and_survival_scope():
    d = clear(g.Route((g.Stop(g.dense_layout(1, 5, 10), 10),), 100), NOVA, CAST).to_dict()
    assert d["label"] == "proxy clear time" and d["note"] == "not actual map clear time"
    assert d["survival"]["modeled"] is False and d["survival"]["practical_gate"] is False


def test_max_casts_stops_a_stalled_fight():
    r = clear(g.Route((g.Stop(g.dense_layout(1, 5, 10**9), 0),), 100), NOVA,
              g.Cast("area", 1, 1, max_casts=5))
    assert not r.complete and r.casts == 5 and r.reason == "max_casts reached"


def test_inputs_validated():
    with pytest.raises(ValueError):
        g.Cast("area", 0, 1)
    with pytest.raises(ValueError):
        g.simulate(g.Route((g.Stop(g.dense_layout(1, 1, 1), 0),), 0), NOVA, CAST)
    with pytest.raises(ValueError):
        g.Cast("sweep", 1, 1)
