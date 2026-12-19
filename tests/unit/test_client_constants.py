"""Client constants snapshot: .ot parsing, validation and how the engine takes them."""
import copy

import pytest

import client_constants_fixture as cc
from pob2opt.catalog import client_constants
from pob2opt.combat.damage_replay import DamageReplay
from pob2opt.combat.mitigation import Enemy, mitigate
from pob2opt.domain.identity import content_hash
from hit4_fixtures import damage

OT = 'version 3\r\nabstract\r\nextends "nothing"\r\n\r\nStats\r\n{\r\n\tlevel = 1\r\n\t// note\r\n' \
     '\tlife_per_level = 12\r\n\tflag = true\r\n\tname = "x"\r\n\tratio = 0.5\r\n\tneg = -15\r\n}\r\n\r\nPositioned\r\n{\r\n\tlevel = 9\r\n}\r\n'


def test_parse_ot_reads_the_stats_block_only():
    out = client_constants.parse_ot(OT)
    assert out == {"abstract": True, "extends": "nothing",
                   "stats": {"level": 1, "life_per_level": 12, "flag": True, "name": "x", "ratio": 0.5, "neg": -15}}


@pytest.mark.parametrize("text", [
    OT.replace('"nothing"', '"Metadata/Other"'),
    OT.replace("\tneg = -15\r\n", "\tlevel = 2\r\n"),
    OT.replace("}\r\n\r\nPositioned", "\r\n\r\nPositioned").replace("\tneg = -15\r\n", "\tneg = -15\r\n"),
    OT.replace("flag = true", "flag = maybe"),
    OT.replace("Stats\r\n{", "Stats\r\nx"),
    "version 3\r\nextends \"nothing\"\r\n",
])
def test_parse_ot_refuses_unsupported_files(text):
    with pytest.raises(ValueError):
        client_constants.parse_ot(text)


def test_load_returns_the_client_values():
    r = cc.RULES
    assert (r.life_per_level, r.mana_per_level, r.accuracy_rating_per_level, r.base_evasion_rating) == (12, 4, 6, 7)
    assert (r.player_physical_cap, r.monster_physical_cap, r.player_max_resist, r.monster_max_resist) == (90, 75, 75, 75)
    assert (r.player_crit_bonus, r.monster_crit_bonus, r.evade_cap, r.max_level) == (100, 30, 95, 100)
    assert r.resist_penalties == (0, -10, -20, -30, -40, -50, -60)


def test_load_refuses_stale_or_incomplete_snapshots():
    with pytest.raises(ValueError):
        client_constants.load(cc.SNAPSHOT, "0" * 64)
    for mutate in (lambda s: s["character"]["stats"].pop("life_per_level"),
                   lambda s: s["monster"]["stats"].update({"base_critical_hit_damage_bonus": "30"}),
                   lambda s: s["game_constants"].clear(),
                   lambda s: s.update(resist_penalties=[]),
                   lambda s: s["character"].update(extends="x")):
        snap = copy.deepcopy(cc.SNAPSHOT)
        mutate(snap)
        with pytest.raises(ValueError):
            client_constants.load(snap, content_hash(snap))


def test_values_change_what_the_engine_computes():
    high = client_constants.load(*(lambda s: (s, content_hash(s)))(cc.snapshot(life_per_level=13)))
    assert high.life_per_level == 13
    snap = cc.snapshot()
    snap["monster"]["stats"]["maximum_physical_damage_reduction_%"] = 50
    rules = client_constants.load(snap, content_hash(snap))
    from fractions import Fraction as F
    assert mitigate({"physical": F(10)}, Enemy(10**9), rules) == {"physical": F(5)}
    assert mitigate({"physical": F(10)}, Enemy(10**9), cc.RULES) == {"physical": F(5, 2)}


@pytest.mark.parametrize("value", (76, 101))
def test_enemy_resistance_above_the_monster_cap_is_refused(value):
    with pytest.raises(ValueError):
        mitigate({"fire": 1}, Enemy(0, (("fire", value),)), cc.RULES)


def test_typed_replay_needs_client_constants(monkeypatch):
    monkeypatch.setattr(DamageReplay, "__init__", DamageReplay.__wrapped_init__)
    with pytest.raises(ValueError, match="client constants"):
        DamageReplay(*damage(True))
    DamageReplay(*damage(True), constants=cc.PAIR)
