"""Last pieces of #82: support eligibility from skill types, the skill's own area stats, fork angle and fork depth.
Synthetic fixtures, plus checks of the pinned /4 evidence snapshot (no client or reference calculation needed)."""
import json
from pathlib import Path

import pytest

from pob2opt.catalog import skill_geometry as sg
from pob2opt.combat import geometry as g
from pob2opt.combat import geometry_model as gm
from pob2opt.combat import support_eligibility as el
from pob2opt.domain.identity import content_hash

EVIDENCE = Path(__file__).resolve().parents[2] / "docs/evidence/P07/geometry-2e216b1"
TYPES = ["Spell", "Projectile", "Area", "Chains", "Minion", "Duration", "CannotChain", "Blades", "OR", "AND", "NOT"]


def sup(allowed=(), excluded=(), added=(), gems_only=False, ignore_minion=False):
    return {"allowed": list(allowed), "excluded": list(excluded), "added": list(added), "gems_only": gems_only,
            "ignore_minion_types": ignore_minion}


SUPPORTS = {
    "SupChain": sup(["Chains", "Projectile"], ["CannotChain"]),
    "SupArea": sup(["Area"]),
    "SupBoth": sup(["Spell", "Projectile", "AND"]),
    "SupNotArea": sup(["Spell", "Area", "NOT", "AND"]),
    "SupAddsArea": sup(["Projectile"], added=["Area"]),
    "SupNeedsArea": sup(["Area"]),
    "SupMinion": sup(["Minion"]),
    "SupIgnoreMinion": sup(["Minion"], ignore_minion=True),
    "SupExcl": sup([], ["Area"]),
    "SupAny": sup(),
    "SupGems": sup(["Spell"], gems_only=True),
    "SupBad": sup(["NOT"]),
    "SupSelf": sup(["Projectile"], ["Blades"], ["Blades"]),
}
ACTIVE = {"Bolt": ["Projectile", "Spell"], "Nova": ["Area", "Spell"], "Plain": ["Spell"], "Locked": ["Spell"],
          "NoChain": ["Projectile", "CannotChain"]}
EFFECTS = {
    "Bolt": {"constants": {"base_number_of_projectiles": 1}, "levels": {}},
    "Nova": {"constants": {sg.RADIUS: 32}, "levels": {}},
    "NovaOwn": {"constants": {sg.RADIUS: 32, "active_skill_area_of_effect_radius_+%_final": 20}, "levels": {}},
    "NovaFlat": {"constants": {sg.RADIUS: 32, "active_skill_base_radius_+": 5}, "levels": {}},
    "NovaMore": {"constants": {sg.RADIUS: 32, "active_skill_area_of_effect_+%_final": 25,
                               "base_skill_area_of_effect_+%": 40}, "levels": {}},
    "NovaZero": {"constants": {sg.RADIUS: 32, "active_skill_area_of_effect_radius_+%_final": 0}, "levels": {}},
    "Fork1": {"constants": {"number_of_additional_forks_base": 1}, "levels": {}},
    "Fork2": {"constants": {"number_of_additional_forks_base": 2}, "levels": {}},
    "SupChain": {"constants": {"number_of_chains": 1}, "levels": {}},
    "SupArea": {"constants": {"base_skill_area_of_effect_+%": 50}, "levels": {}},
    "SupConc": {"constants": {"support_concentrated_effect_skill_area_of_effect_+%_final": -50}, "levels": {}},
    "SupAny": {"constants": {"support_area_of_effect_+%_final": 20}, "levels": {}},
    "SupBoth": {"constants": {"number_of_additional_projectiles": 1}, "levels": {}},
}
for _k in ("NovaOwn", "NovaFlat", "NovaMore", "NovaZero"):
    ACTIVE[_k] = ["Area", "Spell"]
ACTIVE.update({"Fork1": ["Projectile"], "Fork2": ["Projectile"]})


def snap4(effects=EFFECTS, active=ACTIVE, supports=SUPPORTS, blocked=("Locked",)):
    ids = set(effects) | set(active) | set(supports)
    s = {"schema": sg.SCHEMA_4, "radius_units_per_metre": 10, "pathfinding_base_speed": 37, "effects": effects,
         "conflicts": {}, "gem_levels": {k: [[1, 3]] for k in ids}, "flags": {}, "parts": {},
         "skill_types": {"types": TYPES, "active": active, "supports": supports, "cannot_be_supported": list(blocked)}}
    return sg.load(s, content_hash(s))


S4 = snap4()


def ok(active, *ids, **kw):
    return {k: v[0] for k, v in el.verdicts(S4, active, list(ids), **kw).items()}


# ---- the type expression ----

def test_postfix_expression_operators():
    have = {"A", "B"}
    assert el.matches(["A"], have) and not el.matches(["C"], have)
    assert el.matches(["A", "C"], have)  # values left on the stack are OR-ed
    assert el.matches(["A", "B", "AND"], have) and not el.matches(["A", "C", "AND"], have)
    assert el.matches(["C", "B", "OR"], have) and not el.matches(["C", "D", "OR"], have)
    assert el.matches(["C", "NOT"], have) and not el.matches(["A", "NOT"], have)
    assert el.matches(["A", "C", "NOT", "AND"], have)
    assert not el.matches([], have)


def test_expression_underflow_is_refused():
    with pytest.raises(ValueError, match="NOT on an empty"):
        el.matches(["NOT"], set())
    with pytest.raises(ValueError, match="needs two"):
        el.matches(["A", "AND"], {"A"})


# ---- verdicts ----

def test_allowed_and_excluded_types_decide():
    assert ok("Bolt", "SupChain", "SupArea", "SupBoth", "SupNotArea", "SupExcl", "SupAny") == {
        "SupChain": True, "SupArea": False, "SupBoth": True, "SupNotArea": True, "SupExcl": True, "SupAny": True}
    assert ok("Nova", "SupChain", "SupArea", "SupBoth", "SupNotArea", "SupExcl") == {
        "SupChain": False, "SupArea": True, "SupBoth": False, "SupNotArea": False, "SupExcl": False}
    assert ok("NoChain", "SupChain") == {"SupChain": False}  # excluded type present
    why = el.verdicts(S4, "NoChain", ["SupChain"])["SupChain"][1]
    assert "excluded" in why and "allowed" in el.verdicts(S4, "Nova", ["SupChain"])["SupChain"][1]


def test_added_types_count_whatever_the_order():
    first = ok("Bolt", "SupAddsArea", "SupNeedsArea")
    second = ok("Bolt", "SupNeedsArea", "SupAddsArea")
    assert first == {"SupAddsArea": True, "SupNeedsArea": True} == second
    assert ok("Bolt", "SupNeedsArea") == {"SupNeedsArea": False}  # nothing adds Area without the other support
    # the added type excludes SupExcl whatever the order
    assert ok("Bolt", "SupAddsArea", "SupExcl") == {"SupAddsArea": True, "SupExcl": False}
    assert ok("Bolt", "SupExcl", "SupAddsArea") == {"SupExcl": False, "SupAddsArea": True}


def test_a_support_whose_added_type_is_on_its_own_excluded_list_is_refused():
    assert ok("Bolt", "SupSelf") == {"SupSelf": False}
    assert el.verdicts(S4, "Bolt", ["SupSelf"])["SupSelf"][1] == "excluded type present"
    assert el.verdicts(S4, "Bolt", ["SupSelf"], with_added=False)["SupSelf"][0]  # the skill's own types alone allow it


def test_minion_types_are_declared_and_can_be_ignored():
    assert ok("Plain", "SupMinion", "SupIgnoreMinion") == {"SupMinion": False, "SupIgnoreMinion": False}
    assert ok("Plain", "SupMinion", "SupIgnoreMinion", minion_types=("Minion",)) == {
        "SupMinion": True, "SupIgnoreMinion": False}
    with pytest.raises(ValueError, match="unknown minion types"):
        ok("Plain", "SupMinion", minion_types=("Nope",))


def test_unsupportable_skill_and_unknown_ids_are_refused():
    assert ok("Locked", "SupAny") == {"SupAny": False}
    with pytest.raises(ValueError, match="not a support"):
        ok("Bolt", "Nova")
    with pytest.raises(ValueError, match="not an active skill"):
        ok("SupAny", "SupAny")
    with pytest.raises(ValueError, match="gems only"):
        ok("Bolt", "SupGems")
    with pytest.raises(ValueError, match="NOT on an empty"):
        ok("Bolt", "SupBad")


def test_require_names_each_refused_support():
    el.require(S4, "Bolt", ["SupChain", "SupBoth"])
    with pytest.raises(ValueError, match=r"SupArea \(allowed types not present\)"):
        el.require(S4, "Bolt", ["SupChain", "SupArea"])


def test_eligibility_needs_a_snapshot_with_skill_types():
    s = {"schema": sg.SCHEMA_3, "radius_units_per_metre": 10, "pathfinding_base_speed": 37, "effects": EFFECTS,
         "conflicts": {}, "gem_levels": {k: [[1, 3]] for k in EFFECTS}, "flags": {}, "parts": {}}
    old = sg.load(s, content_hash(s))
    with pytest.raises(ValueError, match="/4 snapshot"):
        el.verdicts(old, "Bolt", ["SupChain"])


# ---- skill_geometry: eligibility is decided from the client on /4, declared on /3 ----

def test_ineligible_support_is_refused_on_a_v4_snapshot():
    assert g.skill_geometry(S4, "Bolt", 1, part=1, supports=(("SupChain", 1),)).chains == 1
    with pytest.raises(ValueError, match="cannot be supported by SupChain"):
        g.skill_geometry(S4, "Nova", 1, part=1, supports=(("SupChain", 1),))
    with pytest.raises(ValueError, match="cannot be supported by SupChain"):
        g.skill_geometry(S4, "NoChain", 1, part=1, supports=(("SupChain", 1),))


def test_added_types_make_a_later_support_eligible_in_a_group():
    geom = g.skill_geometry(S4, "Bolt", 1, part=1, supports=(("SupNeedsArea", 1), ("SupAddsArea", 1)))
    assert geom.projectiles == 1


def test_v3_snapshot_leaves_eligibility_to_the_caller():
    s = {"schema": sg.SCHEMA_3, "radius_units_per_metre": 10, "pathfinding_base_speed": 37, "effects": EFFECTS,
         "conflicts": {}, "gem_levels": {k: [[1, 3]] for k in EFFECTS}, "flags": {}, "parts": {}}
    old = sg.load(s, content_hash(s))
    assert g.skill_geometry(old, "Nova", 1, part=1, supports=(("SupChain", 1),)).chains == 1  # not checked
    with pytest.raises(ValueError, match="minion_types"):
        g.skill_geometry(old, "Nova", 1, part=1, minion_types=("Minion",))


def test_minion_types_pass_through_skill_geometry():
    with pytest.raises(ValueError, match="cannot be supported by SupMinion"):
        g.skill_geometry(S4, "Plain", 1, part=1, supports=(("SupMinion", 1),))


# ---- the skill's own area stats ----

def test_own_area_rows_by_kind():
    rows, more, flat = gm.own_area("n", {"base_skill_area_of_effect_+%": 40, "active_skill_area_of_effect_+%_final": 25,
                                         "support_area_of_effect_+%_final": -10, "active_skill_base_radius_+": 3,
                                         "active_skill_area_of_effect_radius_+%_final": 20})
    assert rows == [("n", "AreaOfEffect", "INC", 40), ("n", "AreaOfEffect", "MORE", 25), ("n", "AreaOfEffect", "MORE", -10)]
    assert (more, flat) == ([20], 3)
    assert gm.own_area("n", {"base_skill_area_of_effect_+%": 0, "active_skill_area_of_effect_radius_+%_final": 0}) == ([], [], 0)


def test_scale_radius_with_final_percent_and_flat_radius():
    assert gm.scale_radius(32, []) == 32
    assert gm.scale_radius(32, [], [20]) == 38  # floor(100 * 120 / 100) = 120 percent
    assert gm.scale_radius(32, [], [], 5) == 37  # the flat radius goes into the base
    assert gm.scale_radius(32, [("n", "AreaOfEffect", "INC", 20)], [10]) == 32 * (109 * 110 // 100) // 100
    assert gm.scale_radius(32, [], [20, -50]) == 32 * (100 * 120 * 50 // 10000) // 100  # final percents multiply
    assert gm.scale_radius(None, [], [20]) is None
    with pytest.raises(ValueError, match="above -100"):
        gm.scale_radius(32, [], [-100])


def test_own_area_stats_apply_only_when_asked():
    assert g.skill_geometry(S4, "NovaOwn", 1, part=1).radius_units == 32  # plain: the client base radius, as before
    assert g.skill_geometry(S4, "NovaOwn", 1, part=1, own_area=True).radius_units == 38
    assert g.skill_geometry(S4, "NovaFlat", 1, part=1, own_area=True).radius_units == 37
    assert g.skill_geometry(S4, "NovaZero", 1, part=1, own_area=True).radius_units == 32
    # increased 40 and more 25: multiplier 1.4 * 1.25 = 1.75, sqrt truncated to hundredths is 132
    assert g.skill_geometry(S4, "NovaMore", 1, part=1, own_area=True).radius_units == 32 * 132 // 100


def test_own_stats_join_area_rows_in_one_multiplier():
    rows = [("node", "AreaOfEffect", "INC", 20)]
    geom = g.skill_geometry(S4, "NovaOwn", 1, part=1, area_rows=rows)  # rows given: own stats apply too
    assert geom.radius_units == 32 * (109 * 120 // 100) // 100
    assert geom == g.skill_geometry(S4, "NovaOwn", 1, part=1, area_rows=rows, own_area=True)


def test_support_area_stats_use_the_same_rule():
    inc = g.skill_geometry(S4, "Nova", 1, part=1, supports=(("SupArea", 1),), own_area=True)
    assert inc.radius_units == 32 * 122 // 100  # 1.5, sqrt 122
    more = g.skill_geometry(S4, "Nova", 1, part=1, supports=(("SupAny", 1),), own_area=True)
    assert more.radius_units == 32 * 109 // 100  # 1.2 more, sqrt 109
    both = g.skill_geometry(S4, "NovaMore", 1, part=1, supports=(("SupArea", 1),), own_area=True)
    assert both.radius_units == 32 * 154 // 100  # increases add (40 + 50), more multiplies: 1.9 * 1.25 = 2.375, sqrt 154


def test_support_area_stat_is_refused_rather_than_ignored():
    with pytest.raises(ValueError, match="carries area stats"):
        g.skill_geometry(S4, "Nova", 1, part=1, supports=(("SupArea", 1),))
    assert g.skill_geometry(S4, "Bolt", 1, part=1, supports=(("SupBoth", 1),)).projectiles == 2  # no area stat: no refusal


def test_own_area_with_a_declared_radius_is_refused():
    with pytest.raises(ValueError, match="final"):
        g.skill_geometry(S4, "NovaOwn", 1, radius_units=20, part=1, own_area=True)


def test_secondary_and_tertiary_radii_scale_with_the_primary():
    effects = {"Ball": {"constants": {sg.RADIUS: 20, "active_skill_base_secondary_area_of_effect_radius": 10,
                                      "active_skill_base_tertiary_area_of_effect_radius": 30,
                                      "active_skill_area_of_effect_radius_+%_final": 50, "active_skill_base_radius_+": 10},
                        "levels": {}}}
    s = snap4(effects, {"Ball": ["Area"]}, {}, ())
    geom = g.skill_geometry(s, "Ball", 1, part=1, own_area=True)
    assert (geom.radius_units, geom.secondary_radius_units, geom.tertiary_radius_units) == (45, 30, 60)


# ---- fork angle and fork of forks (declared) ----

def place(name, x, y, hp=10):
    return g.Place(name, x, y, hp)


ANGLE = [place("a", 10, 0), place("c", 20, 0), place("d", 10, 10), place("e", 0, 11)]


def hit(effect, places, paths, level_part=1):
    geom = g.skill_geometry(S4, effect, 1, part=level_part)
    return g.resolve_use(places, geom, "contact", (0, 0), paths=paths)


def test_fork_angle_limits_the_direction_of_the_fork():
    far = gm.Paths(fork_range_units=20)
    assert set(hit("Fork2", ANGLE, far).targets) == {"a", "c", "d"}  # no angle: nearest first, here c and d tie at 10
    assert set(hit("Fork2", ANGLE, gm.Paths(fork_range_units=20, fork_half_angle_deg=60)).targets) == {"a", "c"}
    assert set(hit("Fork2", ANGLE, gm.Paths(fork_range_units=20, fork_half_angle_deg=90)).targets) == {"a", "c", "d"}  # inclusive
    assert set(hit("Fork2", ANGLE, gm.Paths(fork_range_units=20, fork_half_angle_deg=89)).targets) == {"a", "c"}
    assert set(hit("Fork2", ANGLE, gm.Paths(fork_range_units=20, fork_half_angle_deg=180)).targets) == {"a", "c", "d"}


def test_fork_angle_cone_is_measured_from_the_direction_of_travel():
    # e is 132.3 degrees from +x as seen from a
    places = [place("a", 10, 0), place("e", 0, 11)]
    assert hit("Fork1", places, gm.Paths(fork_range_units=20, fork_half_angle_deg=130)).targets == ("a",)
    assert hit("Fork1", places, gm.Paths(fork_range_units=20, fork_half_angle_deg=135)).targets == ("a", "e")


def test_paths_validate_angle_and_depth():
    for bad in ({"fork_half_angle_deg": 0}, {"fork_half_angle_deg": 181}, {"fork_half_angle_deg": 1.5},
                {"fork_depth": 0}, {"fork_depth": 9}, {"fork_depth": 1.5}, {"fork_depth": True}):
        with pytest.raises(ValueError):
            gm.Paths(fork_range_units=5, **bad)


LINE = [place(n, 10 * (i + 1), 0) for i, n in enumerate("abcd")]


def test_forks_of_forks_need_a_declared_depth():
    geom = g.skill_geometry(S4, "Fork1", 1, part=1)
    one = g.resolve_use(LINE, geom, "contact", (0, 0), paths=gm.Paths(fork_range_units=10))
    assert one.targets == ("a", "b") and one.cap == 2  # the merged model: a fork does not fork again
    assert gm.Paths(fork_range_units=10).fork_depth == 1
    for depth, want in ((2, ("a", "b", "c")), (3, ("a", "b", "c", "d"))):
        got = g.resolve_use(LINE, geom, "contact", (0, 0), paths=gm.Paths(fork_range_units=10, fork_depth=depth))
        assert got.targets == want and got.cap == depth + 1


def test_path_cap_grows_with_depth_and_is_never_exceeded():
    geom = g.skill_geometry(S4, "Fork2", 1, part=1)
    assert [gm.path_cap(geom, gm.Paths(fork_range_units=5, fork_depth=d)) for d in (1, 2, 3)] == [3, 7, 15]
    assert gm.path_cap(geom) == geom.contact_cap == 3
    many = [place(f"t{i}", 3 * i, (i * 7) % 5) for i in range(40)]
    for depth in (1, 2, 3):
        res = g.resolve_use(many, geom, "contact", (0, 0), paths=gm.Paths(fork_range_units=12, fork_depth=depth))
        assert len(set(res.targets)) <= res.cap


def test_fork_depth_without_forks_changes_nothing():
    geom = g.skill_geometry(S4, "Bolt", 1, part=1)
    base = g.resolve_use(LINE, geom, "contact", (0, 0), paths=gm.Paths())
    deep = g.resolve_use(LINE, geom, "contact", (0, 0), paths=gm.Paths(fork_depth=4, fork_half_angle_deg=30))
    assert base == deep and base.cap == geom.contact_cap


# ---- the pinned /4 evidence snapshot ----

@pytest.fixture(scope="module")
def real():
    return sg.load(json.loads((EVIDENCE / "skill_geometry_4.json").read_text(encoding="utf-8")))


def test_pinned_v4_snapshot_loads_and_extends_v3(real):
    new = sg.load(json.loads((EVIDENCE / "skill_geometry_3.json").read_text(encoding="utf-8")))
    assert content_hash(real) == sg.PINNED_HASH_4 and content_hash(new) == sg.PINNED_HASH_3
    assert real["sources"]["steam_build"] == new["sources"]["steam_build"] and real["schema"] == sg.SCHEMA_4
    for eid, eff in new["effects"].items():
        got = real["effects"][eid]
        assert all(got["constants"].get(k) == v for k, v in eff["constants"].items()), eid
        assert got["levels"] == eff["levels"], eid
    assert real["parts"] == new["parts"] and real["flags"] == new["flags"] and real["conflicts"] == new["conflicts"]
    assert sg.PINNED_HASH_4 not in (sg.PINNED_HASH, sg.PINNED_HASH_3)


def test_real_skill_types_decide_known_pairs(real):
    got = el.verdicts(real, "ArcPlayer", ["SupportChainPlayer", "SupportForkPlayer", "SupportMagnifiedAreaPlayer"])
    assert {k: v[0] for k, v in got.items()} == {"SupportChainPlayer": True, "SupportForkPlayer": True,
                                                 "SupportMagnifiedAreaPlayer": False}
    with pytest.raises(ValueError, match="cannot be supported by SupportMagnifiedAreaPlayer"):
        g.skill_geometry(real, "ArcPlayer", 1, part=1, supports=(("SupportMagnifiedAreaPlayer", 1),))
    assert g.skill_geometry(real, "ArcPlayer", 1, part=1, supports=(("SupportChainPlayer", 1),)).chains >= 1


def test_real_support_area_stats_are_in_the_v4_data(real):
    assert real["effects"]["SupportMagnifiedAreaPlayer"]["constants"]["base_skill_area_of_effect_+%"] == 35
    assert real["effects"]["SupportConcentratedAreaPlayer"]["constants"][
        "support_concentrated_effect_skill_area_of_effect_+%_final"] == -50
    assert set(real["skill_types"]) == {"types", "active", "supports", "cannot_be_supported"}
    assert {"OR", "AND", "NOT"} <= set(real["skill_types"]["types"])


def test_client_chain_range_default_follows_the_projectile_type():
    effects = {**EFFECTS, "ChainP": {"constants": {"chaining_range_+%": 50}, "levels": {}},
               "ChainS": {"constants": {"chaining_range_+%": 50}, "levels": {}}}
    active = {**ACTIVE, "ChainP": ["Projectile", "Spell"], "ChainS": ["Spell"]}
    snap = snap4(effects, active)
    assert g.skill_geometry(snap, "ChainP", 1, client_chain_range=True).chain_range_units == 90  # 6 m = 60 units, x 150 / 100
    assert g.skill_geometry(snap, "ChainS", 1, client_chain_range=True).chain_range_units == 60  # 4 m = 40 units, x 150 / 100
