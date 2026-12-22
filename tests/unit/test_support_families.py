from pob2opt.combat.support_families import conflicts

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
