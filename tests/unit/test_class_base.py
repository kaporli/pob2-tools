"""Character base stats from class and level (#244)."""
import copy

import pytest

import campaign_fixture as camp
import client_constants_fixture as cc

from pob2opt.catalog import class_base
from pob2opt.combat.damage_replay import DamageReplay, HitRequest, hit_chance
from pob2opt.combat.encounter import Actor, Target
from pob2opt.combat.mitigation import Enemy
from pob2opt.domain.identity import content_hash
from damage_fixtures import LIMIT
from hit4_fixtures import conversions, conversions2, damage, gear_snapshot, passive_snapshot

# name, integer id, Str, Dex, Int. Bases 16 and 30 are the constant terms of PoB's 12 * level + 16 and 4 * level + 30.
CLASSES = (("Witch", 1, 7, 7, 15), ("Ranger", 2, 7, 15, 7), ("Duelist", 3, 11, 11, 7), ("Warrior", 6, 15, 7, 7))
# PoB 0.26.0 naked characters (runs/base-excerpt/class_stats.json): (class, level) -> (Life, Mana).
PINNED = {("Witch", 1): (65, 67), ("Witch", 30): (431, 189), ("Witch", 60): (809, 315), ("Witch", 90): (1187, 441),
          ("Witch", 100): (1313, 483), ("Ranger", 1): (65, 50), ("Ranger", 100): (1313, 466),
          ("Duelist", 1): (74, 50), ("Duelist", 100): (1321, 466), ("Warrior", 1): (82, 50),
          ("Warrior", 100): (1329, 466)}


def snapshot(classes=CLASSES):
    rows = [{"id": f"Metadata/{n}", "name": n, "integer_id": i, "base_life": 16, "base_mana": 30, "strength": s,
             "dexterity": d, "intelligence": t, "unarmed_min": 2, "unarmed_max": {1: 5, 2: 5, 3: 6, 6: 8}[i],
             "unarmed_speed": 606}
            for n, i, s, d, t in classes]
    snap = {"schema": class_base.SCHEMA, "sources": {},
            "client_constants": cc.SNAPSHOT, "client_constants_sha256": cc.HASH,
            "constants": {k: v for k, (v, _) in class_base.UNSOURCED.items()},
            "campaign_rewards": camp.SNAPSHOT, "campaign_rewards_sha256": camp.HASH, "classes": rows}
    return snap, content_hash(snap)


def index():
    return class_base.load(*snapshot())


def row(name, value, kind="BASE", **kw):
    return {"source": "t", "name": name, "kind": kind, "value": value, "tags_required": (),
            "keywords_required": (), **kw}


@pytest.mark.parametrize("key", PINNED)
def test_naked_life_and_mana_match_pob(key):
    out = class_base.character(index(), *key)
    assert (out["Life"], out["Mana"]) == PINNED[key]
    assert (out["EnergyShield"], out["Armour"], out["Evasion"], out["Spirit"]) == (0, 0, 7, 100)


def test_pob_rounding_is_half_up():
    # Ranger 100: (16 + 1200 + 14 + 20) * 1.05 = 1312.5 rounds up.
    assert class_base.character(index(), "Ranger", 100)["Life"] == 1313


def test_attributes_do_not_scale_with_level_and_accuracy_does():
    for level in (1, 50, 100):
        out = class_base.character(index(), "Ranger", level)
        assert (out["Str"], out["Dex"], out["Int"]) == (7, 15, 7)
        assert out["Accuracy"] == 6 * (level - 1) + 6 * 15


def test_pob_scenario_accuracy():
    assert class_base.accuracy(index(), "Warrior", 50) == 336
    assert class_base.accuracy(index(), "Ranger", 50) == 384


def test_attribute_rows_feed_life_mana_and_accuracy():
    rows = [row("Str", 10), row("Dex", 4), row("Dex", 50, "INC"), row("Int", 3), row("Int", 10, "MORE")]
    out = class_base.character(index(), "Witch", 1, rows)
    assert (out["Str"], out["Dex"], out["Int"]) == (17, 17, 20)  # 11 * 1.5 = 16.5, 18 * 1.1 = 19.8
    assert out["Life"] == round((16 + 12 + 34 + 20) * 1.05)
    assert out["Mana"] == round((30 + 4 + 40) * 1.05)
    assert out["Accuracy"] == 6 * 17
    assert class_base.accuracy(index(), "Witch", 1, rows) == 6 * 17


def test_attribute_results_are_not_negative_and_other_rows_are_ignored():
    out = class_base.attributes(index(), "Witch", [row("Str", -100), row("Life", 50), row("Accuracy", 5)])
    assert out == {"Str": 0, "Dex": 7, "Int": 15}


def test_conditional_or_unknown_attribute_rows_are_refused():
    with pytest.raises(ValueError, match="conditional"):
        class_base.attributes(index(), "Witch", [row("Str", 1, tags_required=("Attack",))])
    with pytest.raises(ValueError, match="unsupported"):
        class_base.attributes(index(), "Witch", [row("Str", 1, "OVERRIDE")])
    with pytest.raises(ValueError):
        class_base.attributes(index(), "Witch", [row("Str", True)])


def test_quest_rewards_can_be_switched_off():
    out = class_base.character(index(), "Witch", 1, rewards=None)
    assert (out["Life"], out["Mana"], out["Spirit"]) == (42, 64, 1)  # PoB keeps Spirit at least 1


@pytest.mark.parametrize("level", [0, 101, True, 1.0, "1", None])
def test_level_must_be_a_real_integer_in_range(level):
    with pytest.raises(ValueError, match="level"):
        class_base.character(index(), "Witch", level)


def test_unknown_class_is_refused():
    with pytest.raises(ValueError, match="unknown class"):
        class_base.character(index(), "Templar", 1)
    with pytest.raises(ValueError, match="unknown class"):
        class_base.character(index(), None, 1)


def test_load_refuses_stale_or_foreign_snapshots():
    snap, digest = snapshot()
    with pytest.raises(ValueError, match="stale"):
        class_base.load(snap, "0" * 64)
    other = copy.deepcopy(snap)
    other["classes"][0]["base_life"] += 1
    with pytest.raises(ValueError, match="stale"):
        class_base.load(other, digest)
    other = copy.deepcopy(snap)
    other["constants"]["life_per_level"] = 13
    with pytest.raises(ValueError, match="constants"):
        class_base.load(other, content_hash(other))
    other = copy.deepcopy(snap)
    other["classes"].append(other["classes"][0])
    with pytest.raises(ValueError, match="invalid class base row"):
        class_base.load(other, content_hash(other))


def test_project_reads_the_characters_table_and_rejects_bad_rows():
    cols = {"Id": "Metadata/A", "Name": "A", "IntegerId": 1, "BaseMaxLife": 16, "BaseMaxMana": 30,
            "BaseStrength": 7, "BaseDexterity": 7, "BaseIntelligence": 15, "MinDamage": 2, "MaxDamage": 5,
            "WeaponSpeed": 606, "MaxAttackDistance": 6}
    rows = class_base.project({"Characters": [{**cols, "Name": "B", "Id": "Metadata/B", "IntegerId": 0}, cols]})
    assert [r["name"] for r in rows] == ["B", "A"] and "MaxAttackDistance" not in rows[0]
    with pytest.raises(ValueError, match="duplicate name"):
        class_base.project({"Characters": [cols, {**cols, "Id": "Metadata/C"}]})
    with pytest.raises(ValueError, match="BaseMaxLife"):
        class_base.project({"Characters": [{**cols, "BaseMaxLife": True}]})
    with pytest.raises(ValueError, match="missing"):
        class_base.project({"Characters": [{k: v for k, v in cols.items() if k != "Name"}]})
    with pytest.raises(ValueError, match="missing Characters"):
        class_base.project({})


# the hit model

NODES = ((21, [("base_dexterity", 10)]), (22, [("dexterity_+%", 20)]), (11, [("accuracy_rating", 80)]),
         (12, [("accuracy_rating_+%", 10)]))


def engine(v5=True, classes=True, nodes=NODES):
    args = damage(True)
    pas, gear = passive_snapshot(*nodes), gear_snapshot()
    shared = dict(passives=(pas, content_hash(pas)), gear=(gear, content_hash(gear)))
    if not v5:
        return DamageReplay(*args, **shared, conversions=conversions())
    return DamageReplay(*args, **shared, conversions=conversions2(),
                        **({"class_base": snapshot()} if classes else {}))


def hit(eng, **kw):
    req = HitRequest(0, "fire", 1, "t", **kw)
    return eng.run(Actor(30), (Target("t", 10**6),), [req], LIMIT, weapon_id="bow1")


def test_hit_chance_uses_the_class_and_level_accuracy():
    enemy = Enemy(evasion=1000)
    out = hit(engine(), character=("Ranger", 50), enemy=enemy)
    assert out.status == "modeled" and out.rule == "typed-hit/5"
    assert out.hits[0].breakdown.hit_pct == hit_chance(384, 1000)
    assert out.hits[0].breakdown.hit_pct == hit(engine(), accuracy=384, enemy=enemy).hits[0].breakdown.hit_pct


def test_attribute_and_accuracy_rows_join_the_class_accuracy():
    enemy = Enemy(evasion=1000)
    b = hit(engine(), character=("Ranger", 50), nodes=(21, 22, 11, 12), enemy=enemy).hits[0].breakdown
    dex = 30  # (15 + 10) * 1.2
    assert b.hit_pct == hit_chance((6 * 49 + 6 * dex + 80) * 110 // 100, 1000)
    # typed-hit/5 still lists the attribute rows as unapplied
    assert {u[1] for u in b.unapplied} == {"Dex"}
    assert {a[1] for a in b.applied} == {"Accuracy"}


def test_character_is_refused_without_a_class_snapshot_or_under_older_rules():
    enemy = Enemy(evasion=1000)
    for eng in (engine(classes=False), engine(v5=False)):
        out = hit(eng, character=("Ranger", 50), enemy=enemy)
        assert out.status == "unsupported" and "character requires typed-hit/5" in out.gaps[0]


def test_character_and_explicit_accuracy_are_exclusive():
    out = hit(engine(), character=("Ranger", 50), accuracy=400, enemy=Enemy(evasion=1000))
    assert out.status == "unsupported" and "exclusive" in out.gaps[0]


@pytest.mark.parametrize("character", [("Templar", 50), ("Ranger", 0), ("Ranger", True), ("Ranger",),
                                       ["Ranger", 50], (1, 50)])
def test_bad_character_is_refused(character):
    out = hit(engine(), character=character, enemy=Enemy(evasion=1000))
    assert out.status == "unsupported"


def test_attack_without_character_or_accuracy_still_needs_accuracy():
    out = hit(engine(), enemy=Enemy(evasion=1000))
    assert out.status == "unsupported" and "accuracy required" in out.gaps[0]


def test_results_without_a_character_do_not_change():
    enemy = Enemy(evasion=1000)
    plain = hit(engine(classes=False), accuracy=500, nodes=(21, 11), enemy=enemy)
    withbase = hit(engine(), accuracy=500, nodes=(21, 11), enemy=enemy)
    assert plain.hits == withbase.hits and plain.result == withbase.result


def test_class_base_needs_typed_hit_5():
    with pytest.raises(ValueError, match="typed-hit/5"):
        DamageReplay(*damage(True), class_base=snapshot())


def test_constants_must_match_the_class_base_constants():
    other = cc.snapshot(life_per_level=13)
    pas, gear = passive_snapshot(*NODES), gear_snapshot()
    with pytest.raises(ValueError, match="differ"):
        DamageReplay(*damage(True), passives=(pas, content_hash(pas)), gear=(gear, content_hash(gear)),
                     conversions=conversions2(), class_base=snapshot(), constants=(other, content_hash(other)))


def test_level_cap_and_life_come_from_the_client_constants():
    snap, _ = snapshot()
    snap = copy.deepcopy(snap)
    client = cc.snapshot(life_per_level=13)
    snap["client_constants"], snap["client_constants_sha256"] = client, content_hash(client)
    idx = class_base.load(snap, content_hash(snap))
    assert class_base.character(idx, "Witch", 1)["Life"] == round((16 + 13 + 14 + 20) * 1.05 + 1e-9)
    with pytest.raises(ValueError):
        class_base.character(idx, "Witch", 101)


def test_attributes_round_in_doubles_as_pob_does():
    # Dex 15 + 10 = 25 with 82% increased: 25 * 1.82 = 45.4999..., PoB rounds to 45 (exact arithmetic gives 46).
    from fractions import Fraction as F
    assert F(25) * F(182, 100) == F(91, 2)
    out = class_base.attributes(index(), "Ranger", [row("Dex", 10), row("Dex", 82, "INC")])
    assert out["Dex"] == 45
    more = class_base.attributes(index(), "Witch", [row("Int", 5, "BASE"), row("Int", 7, "MORE"), row("Int", 9, "MORE")])
    assert more["Int"] == int(20 * ((1 + 0 / 100) * ((1 * (1 + 7 / 100)) * (1 + 9 / 100))) + 0.5)


def test_character_accuracy_floors_in_doubles():
    # (base + 80) * 1.1 in doubles, as PoB's floor(base * (1 + inc / 100) * more)
    enemy = Enemy(evasion=1000)
    b = hit(engine(), character=("Ranger", 50), nodes=(11, 12), enemy=enemy).hits[0].breakdown
    assert b.hit_pct == hit_chance(int((384 + 80) * (1 + 10 / 100)), 1000)


def test_refused_attribute_sources_are_listed_with_the_base_accuracy():
    nodes = NODES + ((31, [("base_strength_per_ten_dexterity", 1)]),)
    out = hit(engine(nodes=nodes), character=("Ranger", 50), nodes=(21, 31), enemy=Enemy(evasion=1000))
    b = out.hits[0].breakdown
    assert dict(b.base)["accuracy"] == 6 * 49 + 6 * 25
    assert dict(b.base)["incomplete"] == ("passive:31",)
    assert any(r[0] == "passive:31" for r in b.refused)
    assert hit(engine(), accuracy=500, enemy=Enemy(evasion=1000)).hits[0].breakdown.base == ()


def test_incomplete_reads_refused_and_partial_attribute_stats_only():
    refused = [("a", "base_strength_x", "why"), ("b", "other_stat", "why"), ("c", "x,intelligence_y", "why")]
    partial = [("d", ("some_stat", "all_attributes_z")), ("e", ("some_stat",))]
    assert class_base.incomplete(refused, partial) == ("a", "c", "d")
