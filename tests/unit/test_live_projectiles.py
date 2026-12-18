import pytest
from fractions import Fraction as F

from pob2opt.chayula.live_projectiles import projectile_cases
from pob2opt.chayula.live_ownership import reconcile


def test_per_volley_vs_per_projectile_discriminator_saturated():
    # n=2, 50% double, 3 targets (saturated when doubled: 4 > 3).
    # Per-volley: 1/2*2 + 1/2*3 = 5/2.
    # Per-projectile (independent): 1/4*2 + 1/2*3 + 1/4*3 = 11/4.
    c = projectile_cases(2, 50, 3)
    assert c["no_overlap"]["expected_distinct_primary_contacts"] == F(5, 2)
    assert c["no_overlap"]["expected_distinct_primary_contacts"] != F(11, 4)
    assert c["expected_projectiles_fired"] == 3
    assert c["expected_procs_per_volley"] == F(1, 2)
    assert c["single_target_overlap_upper"]["expected_hits_on_one_target"] == 3
    assert "chain_from_bleeding" not in c


def test_fully_saturated_targets_contacts_flat():
    c = projectile_cases(2, 50, 2, chain_from_bleeding=True)
    assert c["no_overlap"]["expected_distinct_primary_contacts"] == 2
    ch = c["chain_from_bleeding"]
    assert ch["expected_extra_chain_destinations"] == 0
    assert ch["expected_total_distinct_targets"] == 2


def test_chain_bounded_by_eligible_targets():
    c = projectile_cases(2, 50, 3, chain_from_bleeding=True)["chain_from_bleeding"]
    assert c["expected_extra_chain_destinations"] == F(1, 2)
    assert c["expected_total_distinct_targets"] == 3


def test_inactive_double_and_float_pct():
    c = projectile_cases(3, 0, 10)
    assert c["expected_projectiles_fired"] == 3
    assert c["no_overlap"]["expected_distinct_primary_contacts"] == 3
    assert projectile_cases(1, 12.5, 5)["expected_procs_per_volley"] == F(1, 8)


@pytest.mark.parametrize("args,exc", [
    ((True, 10, 1), TypeError), ((1.5, 10, 1), TypeError),
    ((0, 10, 1), ValueError), ((1001, 10, 1), ValueError),
    ((1, -1, 1), ValueError), ((1, 101, 1), ValueError),
    ((1, float("nan"), 1), ValueError), ((1, "5", 1), TypeError),
    ((1, True, 1), TypeError), ((1, 10, 0), ValueError),
])
def test_projectile_malformed(args, exc):
    with pytest.raises(exc):
        projectile_cases(*args)


def test_projectile_chain_flag_must_be_bool():
    with pytest.raises(TypeError):
        projectile_cases(1, 10, 1, chain_from_bleeding="yes")


def E(skill="Spark", group=1, level=5, active=True, source="Item:10"):
    return {"skill": skill, "group": group, "level": level,
            "active": active, "source": source}


def G(skill="Spark", source="Item:10"):
    return {"skill": skill, "source": source}


def test_bound_resolved_with_item_suffix_stripped():
    r = reconcile([E(source="Item:10:Weapon")], [G()])["skills"]["Spark"]
    assert r["bindings"] == [{"group": 1, "source": "Item:10", "bound": True}]
    assert r["unresolved"] is False and r["levels"] == [5]


def test_grant_ambiguity_unbound_source():
    r = reconcile([E(source="Item:12")], [G(source="Item:10"), G(source="Item:11")])["skills"]["Spark"]
    assert r["unbound_sources"] == ["Item:12"]
    assert r["verified_sources"] == ["Item:10", "Item:11"]
    assert r["unresolved"] is True


def test_grant_ambiguity_two_active_groups_and_duplicate_grant():
    out = reconcile([E(group=2), E(group=1)], [G(), G()])["skills"]["Spark"]
    assert out["active_groups"] == [1, 2]
    assert "duplicate_grant:Item:10" in out["issues"]
    assert out["unresolved"] is True


def test_duplicate_group_skipped():
    r = reconcile([E(), E(level=9)], [G()])["skills"]["Spark"]
    assert r["active_groups"] == [] and r["issues"] == ["duplicate_group:1"]
    assert r["unresolved"] is True


@pytest.mark.parametrize("bad", [
    E(level=0), E(group=True), E(active="yes"), E(source=None),
    E(source="Item:0"), E(source="Gem:3"), "junk",
])
def test_malformed_effect_rejected(bad):
    res = reconcile([bad], [G()])
    assert res["rejected"] == [{"kind": "effect", "index": 0}]
    if isinstance(bad, dict):
        assert res["skills"]["Spark"]["unresolved"] is True
        assert res["skills"]["Spark"]["issues"] == ["malformed_effect:0"]


def test_malformed_grants_rejected():
    grants = [G(source="Item:10:x"), G(skill=" "), "x", G(source="Tree:5")]
    res = reconcile([], grants)
    assert [x["index"] for x in res["rejected"]] == [0, 1, 2]
    assert res["skills"]["Spark"]["verified_sources"] == ["Tree:5"]


def test_inactive_effect_not_active_not_unresolved():
    r = reconcile([E(group=2, active=False)], [G()])["skills"]["Spark"]
    assert r["inactive_groups"] == [2] and r["active_groups"] == []
    assert r["bindings"] == [] and r["unresolved"] is False


def test_empty_source_and_non_list_inputs():
    r = reconcile([E(source="")], [])["skills"]["Spark"]
    assert r["bindings"] == [{"group": 1, "source": "", "bound": False}]
    assert r["unresolved"] is False
    assert reconcile(None, "x") == {"skills": {}, "rejected": []}
