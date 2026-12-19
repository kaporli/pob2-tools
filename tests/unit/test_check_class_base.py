"""The class base audit on a synthetic world."""
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
from pob2opt.combat.damage_replay import DamageReplay  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from hit4_fixtures import NODES, conversions2, damage, gear_snapshot, passive_snapshot  # noqa: E402
from test_class_base import index, snapshot  # noqa: E402
import check_class_base as audit  # noqa: E402
import check_typed_v5 as v5  # noqa: E402
from test_check_typed_v4 import pob_scenario  # noqa: E402


def setup():
    args = damage(True)
    pas, gears = passive_snapshot(*NODES), gear_snapshot()
    engine = DamageReplay(*args, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)),
                          conversions=conversions2(), class_base=snapshot())
    costs, _, _, _, profiles, _, data, _ = args
    return v5.make_world(costs, profiles, data, pas, gears), engine


def scenario(accuracy, **kw):
    return pob_scenario(hit={"Accuracy": accuracy}, **{"class": "Ranger", "level": 50, **kw})


def test_accuracy_matches_class_level_and_rows():
    world, engine = setup()
    res = audit.compare_accuracy(world, engine, scenario(384), {})
    assert res["status"] == "ok", res
    assert [f[0] for f in res["fields"]] == ["hit_chance", "accuracy"]
    assert audit.compare_accuracy(world, engine, scenario(385), {})["status"] == "mismatch"


def test_attribute_nodes_reach_the_accuracy():
    world, engine = setup()
    res = audit.compare_accuracy(world, engine, scenario(384 + 6 * 10, nodes=[16]), {})
    assert res["status"] == "mismatch"  # node 16 is Strength, not Dexterity
    assert audit.compare_accuracy(world, engine, scenario(384, nodes=[16]), {})["status"] == "ok"


def test_unknown_class_is_refused():
    world, engine = setup()
    assert audit.compare_accuracy(world, engine, scenario(384, **{"class": "Templar"}), {})["status"] == "refused"


def test_naked_rows_are_compared_exactly():
    rows = [{"class": "Witch", "class_id": 1, "level": 1, "Life": 65, "Mana": 67, "EnergyShield": 0, "Str": 7,
             "Dex": 7, "Int": 15, "Evasion": 7, "Armour": 0, "Spirit": 100}]
    assert audit.naked_failures(index(), rows) == ([], {"Witch"})
    bad = [{**rows[0], "Life": 66, "class_id": 2}, {**rows[0], "class": "Templar"}]
    out, _ = audit.naked_failures(index(), bad)
    assert len(out) == 3 and any("IntegerId" in x for x in out) and any("Life: PoB 66" in x for x in out)


def test_constants_and_unarmed_checks():
    snap, _ = snapshot()
    assert audit.constants_failures(snap) == []
    snap["classes"][0]["base_life"] = 28
    assert len(audit.constants_failures(snap)) == 1
    assert audit.unarmed_failures(index(), set(index())) == []
    snap, _ = snapshot()
    snap["classes"][3]["unarmed_max"] = 5  # Warrior is 2 to 8
    idx = {r["name"]: r for r in snap["classes"]}
    assert len(audit.unarmed_failures(idx, set(idx))) == 1
    assert audit.unarmed_failures(idx, {"Witch"}) == []  # legacy or unlisted classes are not compared
