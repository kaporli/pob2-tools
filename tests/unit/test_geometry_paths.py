"""Geometry beyond the first PR (#82): forks, chain range and paths, area modifiers, extra stat sets and radii.
Synthetic fixtures, except the two checks of the pinned evidence snapshots, which need no client or PoB."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pob2opt.catalog import skill_geometry as sg
from pob2opt.combat import geometry as g
from pob2opt.combat import geometry_model as gm
from pob2opt.combat import modifiers
from pob2opt.domain.identity import content_hash

EVIDENCE = Path(__file__).resolve().parents[2] / "docs/evidence/P07/geometry-2e216b1"
SEC = "active_skill_base_secondary_area_of_effect_radius"
TER = "active_skill_base_tertiary_area_of_effect_radius"


def snap3(effects, flags=None, parts=None, conflicts=None):
    ids = set(effects) | set(flags or ()) | set(parts or ())
    s = {"schema": sg.SCHEMA_3, "radius_units_per_metre": 10, "pathfinding_base_speed": 37, "effects": effects,
         "conflicts": conflicts or {}, "gem_levels": {k: [[1, 3]] for k in ids}, "flags": flags or {},
         "parts": parts or {}}
    return sg.load(s, content_hash(s))


EFFECTS = {
    "Bolt": {"constants": {"base_number_of_projectiles": 1}, "levels": {}},
    "ForkBolt": {"constants": {"number_of_additional_forks_base": 2}, "levels": {}},
    "Nova": {"constants": {sg.RADIUS: 32}, "levels": {}},
    "Sheet": {"constants": {sg.RADIUS: 20, "active_skill_area_of_effect_radius_+%_final": 10}, "levels": {}},
    "Arc": {"constants": {"number_of_chains": 3, "arc_chain_distance": 40, "chaining_range_+%": 50}, "levels": {}},
    "Orb": {"constants": {"number_of_chains": 2, "chaining_range_+%": 100}, "levels": {}},
    "Twin": {"constants": {"arc_chain_distance": 10, "exsanguinate_base_chain_distance": 20}, "levels": {}},
    "SupportFork": {"constants": {}, "levels": {}},
    "SupportChain": {"constants": {"number_of_chains": 1}, "levels": {}},
    "SupportMulti": {"constants": {"number_of_additional_projectiles": 2}, "levels": {}},
    "SupportOdd": {"constants": {sg.RADIUS: 5}, "levels": {}},
    "SupportGamble": {"constants": {}, "levels": {}},
    "Lance": {"constants": {"number_of_chains": 4}, "levels": {}},
    "NoChain": {"constants": {"number_of_chains": 3}, "levels": {}},
    "NoFork": {"constants": {}, "levels": {}},
    "Random": {"constants": {"chance_to_fork_extra_projectile_%": 20}, "levels": {}},
}
FLAGS = {"SupportFork": {"1": ["projectiles_fork"]}, "SupportGamble": {"1": ["projectile_randomly_fork_chain_or_pierce"]},
         "NoChain": {"1": ["base_projectiles_cannot_chain"]}, "NoFork": {"1": ["projectiles_cannot_fork"]}}
PARTS = {
    "Ball": {"count": 3, "extra": {"2": {"constants": {SEC: 26}, "levels": {}, "gem_levels": [[1, 3]]},
                                   "3": {"constants": {TER: 9}, "levels": {"2": {TER: 12}}, "gem_levels": [[1, 3]]}}},
    "Grenade": {"count": 2, "extra": {"2": {"constants": {SEC: 24}, "levels": {}, "gem_levels": [[1, 3]]}}},
    "Spear": {"count": 3, "extra": {"3": {"constants": {SEC: 15, TER: 20}, "levels": {}, "gem_levels": [[1, 3]]}}},
}
EFFECTS["Grenade"] = {"constants": {sg.RADIUS: 18}, "levels": {}}
EFFECTS["Ball"] = {"constants": {"base_number_of_projectiles": 1}, "levels": {}}
S3 = snap3(EFFECTS, FLAGS, PARTS)


def place(name, x, y=0, hp=10):
    return g.Place(name, x, y, hp)


def row(kind, value, source="n"):
    return (source, "AreaOfEffect", kind, value)


# ---- catalog (schema /3) ----

def _tables():
    names = list(sg.STATS_3) + list(sg.FLAGS)
    idx = {n: i for i, n in enumerate(names)}
    return idx, {
        "Stats": [{"Id": n} for n in names],
        "GrantedEffects": [{"Id": "A", "StatSet": 0, "AdditionalStatSets": [1, 2]}, {"Id": "B", "StatSet": 3, "AdditionalStatSets": []}],
        "GrantedEffectStatSets": [
            {"ImplicitStats": [idx["projectiles_fork"]], "ConstantStats": [idx[sg.RADIUS]], "ConstantStatsValues": [32]},
            {"ImplicitStats": [], "ConstantStats": [idx[SEC]], "ConstantStatsValues": [26]},
            {"ImplicitStats": [], "ConstantStats": [idx[TER]], "ConstantStatsValues": [9]},
            {"ImplicitStats": [], "ConstantStats": [idx["number_of_chains"]], "ConstantStatsValues": [2]}],
        "GrantedEffectStatSetsPerLevel": [
            {"StatSet": 2, "GemLevel": 1, "AdditionalStats": [idx[TER]], "AdditionalStatsValues": [9]},
            {"StatSet": 1, "GemLevel": 1, "AdditionalStats": [], "AdditionalStatsValues": []}]}


def test_project_v3_keeps_flags_parts_and_flags_a_part_conflict():
    idx, tables = _tables()
    effects, conflicts, levels, flags, parts = sg.project(tables, v3=True)
    assert effects["A"] == {"constants": {sg.RADIUS: 32}, "levels": {}}
    assert flags == {"A": {"1": ["projectiles_fork"]}}
    assert parts["A"]["count"] == 3 and parts["A"]["extra"]["2"]["constants"] == {SEC: 26}
    assert "3" not in parts["A"]["extra"] and conflicts == {"A#3": [TER]}
    assert "B" not in parts


def test_v2_projection_is_unchanged_in_shape():
    tables = {"Stats": [{"Id": n} for n in sg.STATS], "GrantedEffects": [{"Id": "A", "StatSet": 0}],
              "GrantedEffectStatSets": [{"ConstantStats": [0], "ConstantStatsValues": [32]}],
              "GrantedEffectStatSetsPerLevel": []}
    effects, conflicts, levels = sg.project(tables)
    assert effects == {"A": {"constants": {sg.RADIUS: 32}, "levels": {}}} and conflicts == {}


def test_part_lookup_and_refusals():
    assert sg.stats_at(S3, "Ball", 1, part=3) == {TER: 9}
    assert sg.stats_at(S3, "Ball", 2, part=2) == {SEC: 26}
    assert sg.geometry_parts(S3, "Ball") == [1, 2, 3] and sg.part_count(S3, "Ball") == 3
    assert sg.flags_at(S3, "SupportFork") == ("projectiles_fork",)
    with pytest.raises(ValueError, match="no part 4"):
        sg.stats_at(S3, "Ball", 1, part=4)
    with pytest.raises(ValueError, match="no part 2"):
        sg.stats_at(S3, "Nova", 1, part=2)
    with pytest.raises(ValueError, match="part is an integer"):
        sg.stats_at(S3, "Ball", 1, part=0)
    with pytest.raises(ValueError, match="no gem level"):
        sg.stats_at(S3, "Ball", 9, part=2)
    conflicted = snap3({}, parts={"X": {"count": 2, "extra": {}}}, conflicts={"X#2": [SEC]})
    with pytest.raises(ValueError, match="combination rule unknown"):
        sg.stats_at(conflicted, "X", 1, part=2)


def test_v2_snapshot_has_no_extra_parts():
    s = {"schema": sg.SCHEMA, "radius_units_per_metre": 10, "pathfinding_base_speed": 37,
         "effects": {"Nova": EFFECTS["Nova"]}, "conflicts": {}, "gem_levels": {"Nova": [[1, 3]]}}
    old = sg.load(s, content_hash(s))
    assert sg.part_count(old, "Nova") == 1 and sg.flags_at(old, "Nova") == ()
    with pytest.raises(ValueError, match="only the primary"):
        sg.stats_at(old, "Nova", 1, part=2)
    with pytest.raises(ValueError, match="/3 snapshot"):
        g.skill_geometry(old, "Nova", 1, part=1)


def test_both_pinned_snapshots_load_and_agree_on_the_primary_set():
    old = sg.load(json.loads((EVIDENCE / "skill_geometry.json").read_text(encoding="utf-8")))
    new = sg.load(json.loads((EVIDENCE / "skill_geometry_3.json").read_text(encoding="utf-8")))
    assert content_hash(old) == sg.PINNED_HASH and content_hash(new) == sg.PINNED_HASH_3
    assert old["sources"]["steam_build"] == new["sources"]["steam_build"]
    for eid, eff in old["effects"].items():
        got = new["effects"].get(eid) or {"constants": {}, "levels": {}}
        assert all(got["constants"].get(k) == v for k, v in eff["constants"].items()), eid
        assert all(got["levels"][lv].get(k) == v for lv, st in eff["levels"].items() for k, v in st.items()), eid
    tampered = json.loads((EVIDENCE / "skill_geometry_3.json").read_text(encoding="utf-8"))
    tampered["effects"]["x"] = {}
    with pytest.raises(ValueError, match="stale"):
        sg.load(tampered)


def test_a_plain_call_on_a_v3_snapshot_reads_the_primary_set_as_before():
    plain = g.skill_geometry(S3, "Nova", 1)
    assert plain.radius_units == 32 and (plain.forks, plain.chain_range_units, plain.part) == (0, None, 1)
    assert plain.contact_cap == 1


# ---- fork count ----

def test_fork_count_from_flag_additional_and_supports():
    assert g.skill_geometry(S3, "Bolt", 1, part=1).forks == 0
    assert g.skill_geometry(S3, "Bolt", 1, supports=(("SupportFork", 1),)).forks == 1
    assert g.skill_geometry(S3, "ForkBolt", 1, part=1).forks == 2
    assert g.skill_geometry(S3, "ForkBolt", 1, supports=(("SupportFork", 1),)).forks == 3
    assert g.skill_geometry(S3, "NoFork", 1, supports=(("SupportFork", 1),)).forks == 0


def test_supports_add_counts_and_unknown_support_stats_are_refused():
    geom = g.skill_geometry(S3, "Arc", 1, supports=(("SupportChain", 1), ("SupportMulti", 1)))
    assert (geom.chains, geom.projectiles) == (4, 2)  # no base count: the additional ones are all
    with pytest.raises(ValueError, match="not modeled"):
        g.skill_geometry(S3, "Bolt", 1, supports=(("SupportOdd", 1),))
    with pytest.raises(ValueError, match="random"):
        g.skill_geometry(S3, "Bolt", 1, supports=(("SupportGamble", 1),))
    with pytest.raises(ValueError, match="random"):
        g.skill_geometry(S3, "Random", 1, part=1)
    assert g.skill_geometry(S3, "NoChain", 1, supports=(("SupportChain", 1),)).chains == 0


def test_forks_raise_the_ceiling():
    base = g.SkillGeometry("x", 1, None, 2, 1, 3)
    forked = g.SkillGeometry("x", 1, None, 2, 1, 3, forks=2)
    assert base.contact_cap == 2 * 5 and forked.contact_cap == 2 * 3 * 5


def test_ceiling_path_takes_more_targets_with_forks():
    places = [place(f"t{i}", 10 * (i + 1)) for i in range(8)]
    one = g.SkillGeometry("x", 1, None, 1, 0, 0)
    forked = g.SkillGeometry("x", 1, None, 1, 0, 0, forks=2)
    assert len(g.resolve_use(places, one, "contact", (0, 0)).targets) == 1
    assert len(g.resolve_use(places, forked, "contact", (0, 0)).targets) == 3


# ---- chain range and paths ----

def test_chain_range_from_client_declared_or_refused():
    client = g.skill_geometry(S3, "Arc", 1, client_chain_range=True)
    assert (client.chain_range_units, client.chain_range_source) == (60, "client")  # 40 * 150 / 100
    declared = g.skill_geometry(S3, "Arc", 1, chain_range_units=25)
    assert (declared.chain_range_units, declared.chain_range_source) == (25, "declared")
    assert g.skill_geometry(S3, "Arc", 1, part=1).chain_range_source == "none"
    with pytest.raises(ValueError, match="not both"):
        g.skill_geometry(S3, "Arc", 1, chain_range_units=25, client_chain_range=True)
    orb = g.skill_geometry(S3, "Orb", 1, client_chain_range=True)  # only chaining_range_+%: the client default (KeywordPopups Chain)
    assert (orb.chain_range_units, orb.chain_range_source) == (80, "client")  # 4 metres = 40 units, x 200 / 100
    with pytest.raises(ValueError, match="no single client chain distance"):
        g.skill_geometry(S3, "Twin", 1, client_chain_range=True)  # two base stats
    with pytest.raises(ValueError, match="integer"):
        g.skill_geometry(S3, "Arc", 1, chain_range_units=0)


def line(n, step):
    return [place(f"t{i}", step * (i + 1)) for i in range(n)]


def test_chain_goes_to_nearest_unhit_target_within_range():
    geom = g.SkillGeometry("x", 1, None, 1, 0, 3, chain_range_units=15, chain_range_source="declared")
    # first target t0 at 10, then 22 (12 away), then 34, then 46; 100 is out of range
    places = [place("t0", 10), place("t1", 22), place("t2", 34), place("t3", 46), place("far", 100)]
    hit = g.resolve_use(places, geom, "contact", (0, 0), paths=gm.Paths()).targets
    assert hit == ("t0", "t1", "t2", "t3")


def test_chain_stops_when_nothing_is_in_range_and_boundary_is_inclusive():
    geom = g.SkillGeometry("x", 1, None, 1, 0, 3, chain_range_units=12, chain_range_source="declared")
    places = [place("a", 10), place("b", 22), place("c", 40)]
    assert g.resolve_use(places, geom, "contact", (0, 0), paths=gm.Paths()).targets == ("a", "b")
    short = g.SkillGeometry("x", 1, None, 1, 0, 3, chain_range_units=11, chain_range_source="declared")
    assert g.resolve_use(places, short, "contact", (0, 0), paths=gm.Paths()).targets == ("a",)


def test_chain_never_returns_to_a_hit_target_or_takes_another_projectiles_first_target():
    geom = g.SkillGeometry("x", 1, None, 2, 0, 2, chain_range_units=50, chain_range_source="declared")
    places = [place("a", 10), place("b", 20), place("c", 30), place("d", 40)]
    hit = g.resolve_use(places, geom, "contact", (0, 0), paths=gm.Paths()).targets
    assert hit[:2] == ("a", "b") and len(set(hit)) == len(hit) == 4


def test_chains_without_a_range_are_refused_in_the_path_model():
    geom = g.SkillGeometry("x", 1, None, 1, 0, 2)
    with pytest.raises(ValueError, match="chain range"):
        g.resolve_use(line(3, 5), geom, "contact", (0, 0), paths=gm.Paths())


def test_path_hits_never_exceed_the_ceiling():
    geom = g.SkillGeometry("x", 1, None, 2, 1, 2, forks=1, chain_range_units=1000, chain_range_source="declared")
    places = [place(f"t{i}", 3 * i + 1, (i % 3) - 1) for i in range(40)]
    paths = gm.Paths(pierce_half_width_units=5, fork_range_units=1000)
    hit = g.resolve_use(places, geom, "contact", (0, 0), paths=paths).targets
    assert len(set(hit)) <= geom.contact_cap and len(hit) == len(set(hit))


def test_few_targets_and_projectiles_follow_the_stacking_rule_in_paths():
    geom = g.SkillGeometry("x", 1, None, 3, 0, 0)
    places = [place("a", 10), place("b", 20)]
    with pytest.raises(ValueError, match="stacking"):
        g.resolve_use(places, geom, "contact", (0, 0), paths=gm.Paths())
    hit = g.resolve_use(places, geom, "contact", (0, 0), stacking="stack", paths=gm.Paths()).targets
    assert hit == ("a", "b", "a")


def test_pierce_follows_the_line_within_the_declared_width():
    geom = g.SkillGeometry("x", 1, None, 1, 2, 0)
    places = [place("a", 10), place("on1", 20), place("off", 30, 9), place("on2", 40, 1), place("past", 50)]
    with pytest.raises(ValueError, match="pierce_half_width"):
        g.resolve_use(places, geom, "contact", (0, 0), paths=gm.Paths())
    hit = g.resolve_use(places, geom, "contact", (0, 0), paths=gm.Paths(pierce_half_width_units=2)).targets
    assert hit == ("a", "on1", "on2")
    wide = g.resolve_use(places, geom, "contact", (0, 0), paths=gm.Paths(pierce_half_width_units=10)).targets
    assert wide == ("a", "on1", "off")  # the next two nearest along the line


def test_pierce_only_goes_forward_along_the_line():
    geom = g.SkillGeometry("x", 1, None, 1, 1, 0)
    places = [place("a", 10), place("behind", -5)]
    hit = g.resolve_use(places, geom, "contact", (0, 0), paths=gm.Paths(pierce_half_width_units=3)).targets
    assert hit == ("behind",)  # the nearest is behind; "a" lies off the other way, so nothing is pierced


def test_fork_sends_extra_projectiles_from_the_first_hit_within_the_declared_range():
    geom = g.SkillGeometry("x", 1, None, 1, 0, 0, forks=2)
    places = [place("a", 10), place("b", 10, 8), place("c", 10, -9), place("far", 10, 60)]
    with pytest.raises(ValueError, match="fork_range"):
        g.resolve_use(places, geom, "contact", (0, 0), paths=gm.Paths())
    hit = g.resolve_use(places, geom, "contact", (0, 0), paths=gm.Paths(fork_range_units=10)).targets
    assert hit == ("a", "b", "c")
    short = g.resolve_use(places, geom, "contact", (0, 0), paths=gm.Paths(fork_range_units=8)).targets
    assert short == ("a", "b")


def test_paths_run_in_a_simulation_and_chains_kill_a_line_in_one_cast():
    geom = g.SkillGeometry("x", 1, None, 1, 0, 3, chain_range_units=15, chain_range_source="declared")
    layout = g.Layout(tuple(place(f"t{i}", 10 + 12 * i, hp=5) for i in range(4)))
    cast = g.Cast("contact", 1_000_000, 5, paths=gm.Paths())
    out = g.simulate(g.Route((g.Stop(layout, 0),), 10), geom, cast)
    assert out.complete and out.casts == 1 and out.kills == 4
    with pytest.raises(ValueError, match="Paths"):
        g.Cast("contact", 1, 1, paths="yes")


# ---- area modifiers ----

def test_area_multiplier_adds_increases_and_multiplies_more():
    assert gm.area_multiplier([row("INC", 20), row("INC", 15)]) == (135, 100)
    num, den = gm.area_multiplier([row("INC", 20), row("MORE", 10), row("MORE", 25)])
    assert (num, den) == (120 * 110 * 125, 100 ** 3)
    assert gm.area_multiplier([]) == (100, 100)
    with pytest.raises(ValueError, match="kind"):
        gm.area_multiplier([row("BASE", 5)])


@pytest.mark.parametrize("base,rows,want", [
    (32, [("INC", 20)], 34), (32, [("MORE", 30)], 36), (32, [("INC", 20), ("INC", 15), ("MORE", 10), ("MORE", 25)], 43),
    (32, [("INC", -30)], 26), (30, [("INC", -30)], 24), (26, [("INC", 7), ("MORE", 13)], 28), (20, [], 20)])
def test_scale_radius_matches_the_reference_values(base, rows, want):
    # the want values are what the reference calculation gave on 0.26.0 (docs/evidence/P07/geometry-2e216b1/oracle_3.json)
    assert gm.scale_radius(base, [row(k, v) for k, v in rows]) == want


def test_scale_radius_edges():
    assert gm.scale_radius(None, [row("INC", 10)]) is None
    with pytest.raises(ValueError, match="not positive"):
        gm.scale_radius(10, [row("INC", -100)])


def test_area_rows_take_in_scope_rows_the_hit_leaves_unread():
    plain = {"source": "node:1", "name": "AreaOfEffect", "kind": "INC", "value": 20, "tags_required": [],
             "keywords_required": [], "damage_types": None}
    spell = {**plain, "source": "node:2", "value": 40, "keywords_required": ["Spell"]}
    gated = {**plain, "source": "node:3", "value": 50, "requires": ["while a flask is active"]}
    other = {**plain, "source": "node:4", "name": "Speed", "kind": "INC"}
    attack = modifiers.bucket([plain, spell, gated, other], {"Hit", "Attack"}, True)
    chosen = gm.area_rows(attack)
    assert chosen == [("node:1", "AreaOfEffect", "INC", 20)]
    cast = modifiers.bucket([plain, spell, gated, other], {"Hit", "Spell"}, False)
    assert gm.area_rows(cast) == [("node:1", "AreaOfEffect", "INC", 20), ("node:2", "AreaOfEffect", "INC", 40)]


def test_area_rows_also_take_applied_rows():
    b = SimpleNamespace(applied=[("a", "AreaOfEffect", "MORE", 10), ("a", "Damage", "INC", 5)], unapplied=[])
    assert gm.area_rows(b) == [("a", "AreaOfEffect", "MORE", 10)]


def test_skill_radii_scale_together_and_refusals():
    rows = [row("INC", 20)]
    nova = g.skill_geometry(S3, "Nova", 1, area_rows=rows)
    assert nova.radius_units == 34
    grenade = g.skill_geometry(S3, "Grenade", 1, part=2, area_rows=rows)
    assert (grenade.secondary_radius_units, grenade.radius_units) == (26, None)  # 24 * 1.09
    spear = g.skill_geometry(S3, "Spear", 1, part=3, area_rows=rows)
    assert (spear.secondary_radius_units, spear.tertiary_radius_units) == (16, 21)
    with pytest.raises(ValueError, match="final"):
        g.skill_geometry(S3, "Nova", 1, radius_units=20, area_rows=rows)
    # the skill's own final radius percent (10) now applies: floor(109 * 110 / 100) = 119, 20 * 119 // 100
    assert g.skill_geometry(S3, "Sheet", 1, area_rows=rows).radius_units == 23
    assert g.skill_geometry(S3, "Sheet", 1).radius_units == 20  # without rows or own_area nothing changes
    assert g.skill_geometry(S3, "Nova", 1, area_rows=[]).radius_units == 32


def test_a_modified_radius_changes_who_is_hit():
    places = [place("a", 0), place("b", 33)]
    base = g.skill_geometry(S3, "Nova", 1)
    wide = g.skill_geometry(S3, "Nova", 1, area_rows=[row("INC", 20)])
    assert g.resolve_use(places, base, "area", (0, 0)).targets == ("a",)
    assert g.resolve_use(places, wide, "area", (0, 0)).targets == ("a", "b")


# ---- extra stat sets and radii ----

def test_part_selection_and_ambiguity():
    assert g.skill_geometry(S3, "Ball", 1, part=2).secondary_radius_units == 26
    assert g.skill_geometry(S3, "Ball", 2, part=3).tertiary_radius_units == 12  # per-level value overlays the constant
    with pytest.raises(ValueError, match="declare a part"):
        g.skill_geometry(S3, "Ball", 1, area_rows=[])  # parts 2 and 3 both carry radii
    with pytest.raises(ValueError, match="declare a part"):
        g.skill_geometry(S3, "Grenade", 1, chain_range_units=5)  # primary and part 2 both carry geometry
    assert g.skill_geometry(S3, "Grenade", 1).radius_units == 18  # a plain call keeps reading the primary set
    with pytest.raises(ValueError, match="no part 5"):
        g.skill_geometry(S3, "Ball", 1, part=5)
    only_extra = g.skill_geometry(S3, "Spear", 1, chain_range_units=5)  # the only part with geometry is picked
    assert only_extra.part == 3 and only_extra.tertiary_radius_units == 20


def test_area_use_takes_the_declared_radius():
    places = [place("a", 0), place("b", 20), place("c", 22)]
    geom = g.skill_geometry(S3, "Spear", 1, part=3)
    assert g.resolve_use(places, geom, "area", (0, 0), radius="secondary").targets == ("a",)
    assert g.resolve_use(places, geom, "area", (0, 0), radius="tertiary").targets == ("a", "b")
    with pytest.raises(ValueError, match="no primary area radius"):
        g.resolve_use(places, geom, "area", (0, 0))
    with pytest.raises(ValueError, match="radius is"):
        g.resolve_use(places, geom, "area", (0, 0), radius="quaternary")
    with pytest.raises(ValueError, match="radius is"):
        g.Cast("area", 1, 1, radius="x")


def test_simulation_uses_the_cast_radius_for_aim():
    geom = g.skill_geometry(S3, "Spear", 1, part=3)
    layout = g.Layout((place("a", 0, hp=5), place("b", 20, hp=5), place("c", 50, hp=5)))
    wide = g.simulate(g.Route((g.Stop(layout, 0),), 10), geom, g.Cast("area", 1_000_000, 5, radius="tertiary"))
    narrow = g.simulate(g.Route((g.Stop(layout, 0),), 10), geom, g.Cast("area", 1_000_000, 5, radius="secondary"))
    assert wide.casts == 2 and narrow.casts == 3


def test_later_part_without_counts_refuses_contact_use_unless_inheritance_is_declared():
    effects = {"Shots": {"constants": {"base_number_of_projectiles": 10, "number_of_chains": 2}, "levels": {}}}
    parts = {"Shots": {"count": 2, "extra": {"2": {"constants": {SEC: 12}, "levels": {}, "gem_levels": [[1, 3]]}}}}
    s = snap3(effects, parts=parts)
    one = g.skill_geometry(s, "Shots", 1, part=1)
    two = g.skill_geometry(s, "Shots", 1, part=2)
    assert one.projectiles == 10 and two.counts_unlisted and two.secondary_radius_units == 12
    with pytest.raises(ValueError, match="inherit_counts"):
        g.resolve_use([place("a", 1)], two, "contact", (0, 0))
    assert g.resolve_use([place("a", 1)], two, "area", (0, 0), radius="secondary").targets == ("a",)
    inherited = g.skill_geometry(s, "Shots", 1, part=2, inherit_counts=True)
    assert (inherited.projectiles, inherited.chains, inherited.counts_unlisted) == (10, 2, False)


def test_a_part_keeps_its_own_count_over_the_primary():
    effects = {"Lance": {"constants": {"base_number_of_projectiles": 4}, "levels": {}}}
    parts = {"Lance": {"count": 2, "extra": {"2": {"constants": {"base_number_of_projectiles": 1}, "levels": {},
                                                  "gem_levels": [[1, 3]]}}}}
    assert g.skill_geometry(snap3(effects, parts=parts), "Lance", 1, part=2).projectiles == 1


def test_fixed_projectile_count_refuses_additional_projectile_supports():
    s = snap3({"Fixed": {"constants": {"number_of_projectiles_override": 3}, "levels": {}},
               "SupportMulti": EFFECTS["SupportMulti"]})
    with pytest.raises(ValueError, match="fixed projectile count"):
        g.skill_geometry(s, "Fixed", 1, supports=(("SupportMulti", 1),))
    assert g.skill_geometry(s, "Fixed", 1, part=1).projectiles == 3
