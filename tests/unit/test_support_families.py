import pytest

from pob2opt.combat.support_families import conflicts, refuse, repeated

FAMILIES = {"AreaI": ["Area"], "AreaII": ["Area"], "SealArea": ["Seal", "Area"], "Echo": ["Seal"], "Bare": [], "Bare2": []}


def test_a_shared_family_conflicts():
    assert conflicts(FAMILIES, ["AreaI", "Echo", "AreaII"]) == [("AreaI", "AreaII", "Area")]


def test_one_of_two_families_is_enough():
    assert conflicts(FAMILIES, ["AreaI", "SealArea", "Echo"]) == [("AreaI", "SealArea", "Area"), ("SealArea", "Echo", "Seal")]


def test_the_same_support_twice_conflicts_with_or_without_a_family():
    assert conflicts(FAMILIES, ["Bare", "Bare"]) == [("Bare", "Bare", None)]
    assert conflicts(FAMILIES, ["AreaI", "AreaI"]) == [("AreaI", "AreaI", None)]


def test_no_family_and_unknown_supports_do_not_conflict():
    assert conflicts(FAMILIES, ["Bare", "Bare2", "Unknown", "AreaI"]) == []
    assert conflicts(FAMILIES, []) == []


def test_two_shared_families_are_listed_once():
    assert conflicts({"A": ["x", "y"], "B": ["y", "x"]}, iter(["A", "B"])) == [("A", "B", "x")]


def test_the_shared_refusal_names_the_copy_or_the_category():
    assert repeated(iter(["b", "a", "b", "c", "a"])) == ["a", "b"] and repeated(["a"]) == []
    categories = {"Area": ["AreaI", "AreaII"], "Seal": ["Echo"]}
    refuse(categories, ["AreaI", "Echo", "Unknown"])
    with pytest.raises(ValueError, match="one support of the category Area: AreaI, AreaII"):
        refuse(categories, ["AreaII", "Echo", "AreaI"])
    with pytest.raises(ValueError, match="Unknown: listed twice"):
        refuse({}, ["Unknown", "Unknown"])
