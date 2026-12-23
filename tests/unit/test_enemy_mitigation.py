from dataclasses import FrozenInstanceError
from fractions import Fraction as F

import pytest

from functools import partial

from client_constants_fixture import RULES
from pob2opt.combat import mitigation
from pob2opt.combat.mitigation import Enemy

mitigate = partial(mitigation.mitigate, rules=RULES)

ALL = {"physical": F(10), "fire": F(20), "cold": F(30), "lightning": F(40), "chaos": F(50)}


def test_neutral_enemy_changes_nothing():
    assert mitigate(ALL, Enemy()) == ALL


def test_input_not_mutated_and_empty_damage():
    damage = dict(ALL)
    mitigate(damage, Enemy(100, (("fire", 50),)))
    assert damage == ALL
    assert mitigate({}, Enemy(5)) == {}


def test_enemy_is_frozen():
    with pytest.raises(FrozenInstanceError):
        Enemy().armour = 1  # type: ignore[misc]


def test_armour_reduction():
    assert mitigate({"physical": F(100)}, Enemy(1000)) == {"physical": F(50)}


def test_armour_cap_boundary_and_beyond():
    assert mitigate({"physical": F(10)}, Enemy(300)) == {"physical": F(5, 2)}
    assert mitigate({"physical": F(10)}, Enemy(10**9)) == {"physical": F(5, 2)}
    assert mitigate({"physical": F(10)}, Enemy(299))["physical"] > F(5, 2)


def test_zero_physical_damage_stays_zero():
    assert mitigate({"physical": F(0)}, Enemy(0)) == {"physical": F(0)}


def test_armour_ignored_by_elements():
    elems = {k: v for k, v in ALL.items() if k != "physical"}
    assert mitigate(elems, Enemy(10**6)) == elems


@pytest.mark.parametrize(
    ("res", "expected"), [(0, 100), (75, 25), (-200, 300), (-50, 150)]
)
def test_resistance_boundaries(res, expected):
    assert mitigate({"fire": F(100)}, Enemy(0, (("fire", res),))) == {"fire": F(expected)}


def test_mixed_components_are_independent():
    enemy = Enemy(200, (("fire", 50), ("cold", -20), ("chaos", 75)))
    damage = {
        "physical": F(40),
        "fire": F(30),
        "cold": F(10),
        "lightning": F(7),
        "chaos": F(8),
    }
    assert mitigate(damage, enemy) == {
        "physical": F(80, 3),
        "fire": F(15),
        "cold": F(12),
        "lightning": F(7),
        "chaos": F(2),
    }


def test_int_damage_accepted_and_returns_fractions():
    out = mitigate({"fire": 10}, Enemy(0, (("fire", 25),)))
    assert out == {"fire": F(15, 2)}
    assert type(out["fire"]) is F


@pytest.mark.parametrize(
    ("kwargs", "exc"),
    [
        ({"armour": True}, TypeError),
        ({"armour": 1.0}, TypeError),
        ({"armour": F(1)}, TypeError),
        ({"armour": -1}, ValueError),
        ({"resistances": [("fire", 1)]}, TypeError),
        ({"resistances": ("fire",)}, TypeError),
        ({"resistances": (("fire", 1, 2),)}, TypeError),
        ({"resistances": ((1, 1),)}, TypeError),
        ({"resistances": (("fire", True),)}, TypeError),
        ({"resistances": (("fire", 1.5),)}, TypeError),
        ({"resistances": (("physical", 10),)}, ValueError),
        ({"resistances": (("light", 10),)}, ValueError),
        ({"resistances": (("fire", 1), ("fire", 2))}, ValueError),
        ({"resistances": (("fire", -201),)}, ValueError),
        ({"resistances": (("fire", 201),)}, ValueError),
    ],
)
def test_enemy_validation(kwargs, exc):
    with pytest.raises(exc):
        Enemy(**kwargs)


@pytest.mark.parametrize(
    ("damage", "exc"),
    [
        ({"holy": F(1)}, ValueError),
        ({"fire": F(-1)}, ValueError),
        ({"physical": -1}, ValueError),
        ({"fire": 1.5}, TypeError),
        ({"fire": True}, TypeError),
        ({"fire": "1"}, TypeError),
        ([("fire", F(1))], TypeError),
    ],
)
def test_damage_validation(damage, exc):
    with pytest.raises(exc):
        mitigate(damage, Enemy())


def test_enemy_type_validation():
    with pytest.raises(TypeError):
        mitigate({"fire": F(1)}, None)  # type: ignore[arg-type]
