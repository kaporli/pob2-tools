"""Opt-in item quality and the Marked enemy state (#305)."""
from fractions import Fraction

import pytest

from pob2opt.catalog import item_quality, mark_effects
from pob2opt.combat import modifiers, round3
from pob2opt.combat.defences import item_defences
from pob2opt.combat.mitigation import Enemy
from pob2opt.domain.identity import content_hash

WORDING = "for each of its enemies within 6 metres of it"
MARKS = {"WolfPounceMarkPlayer": {"per_enemy": 3, "cap": 45, "wording": WORDING}}
MAXIMA = {"weapon": 20, "armour": 20}


def test_weapon_physical_quality_is_a_multiplier_after_the_local_increase():
    block = {"added": {}, "physical_increase": 25}
    base = {"physical": (54, 90)}
    assert modifiers.local_ranges(base, block)["physical"] == (68, 113)
    assert modifiers.local_ranges(base, {**block, "quality": 20})["physical"] == (81, 135)
    assert modifiers.local_ranges(base, {**block, "quality": 7})["physical"] == (72, 120)
    assert modifiers.local_ranges(base, {"added": {}, "physical_increase": 0, "quality": 20})["physical"] == (65, 108)


def test_armour_quality_is_a_multiplier_and_needs_the_maximum():
    base = {"armour": 270, "evasion": 0, "energy_shield": 0}
    rows = [{"name": "Armour", "kind": "BASE", "value": 20}, {"name": "Armour", "kind": "INC", "value": 50}]
    assert item_defences(base, rows, 20, 20)["Armour"] == 522
    assert item_defences(base, rows, 13, 20)["Armour"] == 492
    for bad in (21, -1, True, 1.0):
        with pytest.raises(ValueError, match="quality"):
            item_defences(base, rows, bad, 20)
    with pytest.raises(ValueError, match="must be 0"):
        item_defences(base, rows, 20)


def test_item_quality_snapshot_load_and_check():
    snap = {"schema": item_quality.SCHEMA, "sources": {}, "max_quality": dict(MAXIMA)}
    assert item_quality.load(snap, content_hash(snap)) == MAXIMA
    with pytest.raises(ValueError):
        item_quality.load({**snap, "max_quality": {"weapon": 20, "armour": 99}}, content_hash(snap))
    assert item_quality.check(MAXIMA, "weapon", 20) == 20
    for bad in (21, -1, True):
        with pytest.raises(ValueError):
            item_quality.check(MAXIMA, "weapon", bad)
    assert item_quality.read_max("Quality\n{\n\tmax_quality = 20\n}") == 20
    assert item_quality.read_max("nothing") is None


def test_mark_effects_snapshot_load():
    snap = {"schema": mark_effects.SCHEMA, "sources": {}, "effects": MARKS}
    assert mark_effects.load(snap, content_hash(snap)) == MARKS
    with pytest.raises(ValueError):
        mark_effects.load(snap, "0" * 64)


def test_marked_forms_are_checked():
    assert round3.check_states((("Marked", 24),)) == {"Marked": 24}
    assert round3.check_states((("Marked", "WolfPounceMarkPlayer"),))["Marked"] == "WolfPounceMarkPlayer"
    for bad in (("Marked", -1), ("Marked", 1.5), ("Marked", ""), ("Marked",)):
        with pytest.raises(ValueError):
            round3.check_states((bad,))
    with pytest.raises(ValueError):
        round3.check_states((("Marked", 1), ("Marked", 2)))


def enemy_of(states, counts=None, marks=MARKS):
    got = round3.take([], {"Hit"}, False, counts=counts or {}, states=states)
    return got.enemy(Enemy(100, (), 0), None, marks)


def test_marked_from_the_skill_is_per_enemy_up_to_the_cap():
    assert enemy_of((("Marked", "WolfPounceMarkPlayer"),), {WORDING: 8}).taken_pct == 24
    assert enemy_of((("Marked", "WolfPounceMarkPlayer"),), {WORDING: 30}).taken_pct == 45
    assert enemy_of((("Marked", "WolfPounceMarkPlayer"),), {WORDING: 0}).taken_pct == 0


def test_marked_from_the_caller_and_same_bucket_as_intimidated():
    assert enemy_of((("Marked", 24),)).taken_pct == 24
    both = enemy_of((("Marked", 24), ("Intimidated", 10)))
    assert both.taken_pct == Fraction(34)


def test_marked_by_skill_refuses_without_snapshot_count_or_known_effect():
    with pytest.raises(ValueError, match="snapshot"):
        enemy_of((("Marked", "WolfPounceMarkPlayer"),), {WORDING: 8}, marks=None)
    with pytest.raises(ValueError, match="counts"):
        enemy_of((("Marked", "WolfPounceMarkPlayer"),))
    with pytest.raises(ValueError, match="unknown mark"):
        enemy_of((("Marked", "Nope"),), {WORDING: 1})


def test_replay_applies_weapon_quality_only_when_opted_in():
    from test_client_score import attack_engine, wear, LIMIT
    from pob2opt.combat.encounter import Actor, Target
    from pob2opt.combat.damage_replay import HitRequest

    engine, _ = attack_engine()

    def run(quality):
        item = {**wear("Weapon 1", "bow1"), **({"quality": quality} if quality is not None else {})}
        req = HitRequest(0, "fire", 1, "t", character=("Ranger", 50), items=(item,), rewards=None)
        return engine.run(Actor(30), (Target("t", 10 ** 6),), [req], LIMIT)

    def total(rep):
        assert rep.status == "modeled", rep.gaps
        return sum(dict(rep.hits[0].breakdown.after).values(), Fraction(0))

    base = total(run(None))
    assert total(run(20)) == base  # quality is ignored without the opt-in
    engine.item_quality = MAXIMA
    on = run(20)
    assert on.rule.endswith("+quality") and total(on) > base
    assert total(run(0)) == base
    assert run(21).status == "unsupported" and "quality" in run(21).gaps[0]


GEAR = {"MaxPlus": {"stats": [["local_maximum_quality_+", [20, 25]]]}, "MaxSet": {"stats": [["local_maximum_quality_is_%", [40, 40]]]},
        "NoDamage": {"stats": [["local_quality_does_not_increase_damage", [1, 1]]]}}


def worn(slot, base, quality, *mods):
    return {"slot": slot, "base_id": base, "quality": quality,
            "mods": [{"mod_id": m, "values": [v]} for m, v in mods]}


def test_limit_groups_maxima_and_refusals():
    ids = {"W"}
    assert item_quality.limit(worn("Weapon 1", "W", 20), ids, MAXIMA, GEAR) == ("weapon", 20, 20)
    assert item_quality.limit(worn("Body Armour", "A", 20), ids, MAXIMA, GEAR) == ("armour", 20, 20)
    assert item_quality.limit(worn("Weapon 2", "S", 5), ids, MAXIMA, GEAR)[0] == "armour"  # a shield
    assert item_quality.limit(worn("Body Armour", "A", 45, ("MaxPlus", 25)), ids, MAXIMA, GEAR)[2] == 45
    assert item_quality.limit(worn("Body Armour", "A", 40, ("MaxSet", 40)), ids, MAXIMA, GEAR)[2] == 40
    for bad in (worn("Body Armour", "A", 21), worn("Ring 1", "R", 1), worn("Amulet", "R", 20),
                worn("Weapon 1", "W", 20, ("NoDamage", 1)), worn("Body Armour", "A", -1)):
        with pytest.raises(ValueError):
            item_quality.limit(bad, ids, MAXIMA, GEAR)
    assert item_quality.limit(worn("Ring 1", "R", 0), ids, MAXIMA, GEAR)[1] == 0


def test_replay_and_defences_refuse_jewellery_quality_and_excess():
    from test_client_score import attack_engine, wear, LIMIT
    from pob2opt.combat.damage_replay import HitRequest
    from pob2opt.combat.encounter import Actor, Target
    engine, _ = attack_engine()
    engine.item_quality = MAXIMA
    for extra in ({"slot": "Ring 1", "base_id": "r", "quality": 1, "mods": []},):
        req = HitRequest(0, "fire", 1, "t", character=("Ranger", 50), items=(wear("Weapon 1", "bow1"), extra), rewards=None)
        rep = engine.run(Actor(30), (Target("t", 10 ** 6),), [req], LIMIT)
        assert rep.status == "unsupported" and "item class" in rep.gaps[0]


def test_defences_checks_every_worn_item():
    import test_armour_bases as t
    from pob2opt.combat.defences import defences

    def run(items):
        return defences(t.index(), "Witch", 50, (), tuple(items), t.PASSIVES, t.GEAR, weapons=t.WEAPONS, armour=t.idx(),
                        item_quality=MAXIMA)

    helmet = t.wear("Helmet", "Metadata/H1")
    assert run([{**helmet, "quality": 20}])["Armour"] > run([helmet])["Armour"]
    with pytest.raises(ValueError, match="whole item"):
        run([{**helmet, "quality": 21}])
    with pytest.raises(ValueError, match="item class"):
        run([helmet, {"slot": "Amulet", "base_id": "a", "mods": [], "quality": 3}])
