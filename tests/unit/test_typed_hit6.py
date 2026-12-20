"""typed-hit/6: weapon-class rows and gear rows from the client stat lexicon (PoB CalcActiveSkill.lua 336-372, 527, 557-561)."""
from fractions import Fraction as F

import pytest

from pob2opt.catalog import client_stats, gear, passives
from pob2opt.combat import modifiers
from pob2opt.combat.damage_replay import DamageReplay, HitRequest
from pob2opt.combat.encounter import Actor, Target
from pob2opt.domain.identity import content_hash
import pob_oracle
from damage_fixtures import BOW, LIMIT
from hand_stat_text import HAND_TEXT, stat_text
from hit4_fixtures import GEAR_MODS, conversions, conversions2, damage, gear_snapshot, passive_snapshot, wear

SPELL = {"physical": [100, 200]}
# The hand-table stats that occur on item mods of the client (build 27491293): 58 of the 97.
GEAR_HAND_STATS = (
    "accuracy_rating", "accuracy_rating_+%", "additional_all_attributes", "additional_dexterity",
    "additional_intelligence", "additional_maximum_all_elemental_resistances_%", "additional_strength",
    "area_damage_+%", "attack_critical_strike_multiplier_+", "attack_damage_+%", "attack_speed_+%",
    "base_all_attributes", "base_cast_speed_+%", "base_chaos_damage_resistance_%", "base_cold_damage_resistance_%",
    "base_critical_strike_multiplier_+", "base_evasion_rating", "base_fire_damage_resistance_%",
    "base_lightning_damage_resistance_%", "base_maximum_chaos_damage_resistance_%",
    "base_maximum_cold_damage_resistance_%", "base_maximum_energy_shield", "base_maximum_fire_damage_resistance_%",
    "base_maximum_life", "base_maximum_lightning_damage_resistance_%", "base_maximum_mana",
    "base_physical_damage_reduction_rating", "base_resist_all_elements_%", "base_spell_critical_strike_multiplier_+",
    "base_spirit_from_equipment", "chaos_damage_+%", "cold_and_chaos_damage_resistance_%", "cold_damage_+%",
    "critical_strike_chance_+%", "damage_+%", "dexterity_+%", "elemental_damage_+%",
    "elemental_damage_with_attack_skills_+%", "evasion_rating_+%", "fire_and_chaos_damage_resistance_%",
    "fire_damage_+%", "global_armour_evasion_energy_shield_+%", "intelligence_+%",
    "lightning_and_chaos_damage_resistance_%", "lightning_damage_+%", "maximum_energy_shield_+%", "maximum_life_+%",
    "maximum_mana_+%", "melee_damage_+%", "physical_damage_+%", "physical_damage_reduction_rating_+%",
    "projectile_damage_+%", "skill_speed_+%", "spell_critical_strike_chance_+%", "spell_damage_+%", "spirit_+%",
    "strength_+%", "sword_attack_speed_+%",
)


def gear2():
    snap = gear_snapshot()
    stats = {s for v in GEAR_MODS.values() for s, _ in v}
    return {**snap, "schema": gear.SCHEMA2, "stat_text": stat_text(stats)}


def engine(nodes=(), attack=True, conv=None, gears=None, **kw):
    pas = passive_snapshot(*nodes)
    gears = gears or gear2()
    return DamageReplay(*damage(attack, **({} if attack else {"spell": SPELL})), passives=(pas, content_hash(pas)),
                        gear=(gears, content_hash(gears)), conversions=conv or conversions2(), **kw)


def run(eng, **kw):
    out = eng.run(Actor(30), (Target("t", 10**6),), [HitRequest(0, "fire", 1, "t", accuracy=700, **kw)], LIMIT,
                  weapon_id="bow1")
    assert out.status == "modeled", out.gaps
    return out


def ranges(out):
    return {k: (lo, hi) for k, lo, hi in out.hits[0].breakdown.ranges}


def _strip_hit(row):
    return {**pob_oracle.comparable(row), "tags_required": tuple(t for t in row["tags_required"] if t != "Hit")}


def test_gear_lexicon_rows_equal_the_hand_rows():
    """Every hand-table stat on an item mod: the lexicon gives the hand rows. The one difference is PoB's `Hit` tag."""
    assert len(GEAR_HAND_STATS) == 58 and set(GEAR_HAND_STATS) <= set(passives.all_templates())
    differs, hit_only = [], []
    for stat in GEAR_HAND_STATS:
        item = HAND_TEXT[stat]
        got = client_stats.rows(stat, 7, "x", client_stats.derive(stat, item["row"], item["entry"]))
        mine = passives.make_rows(stat, 7, "x")
        if sorted(map(repr, map(pob_oracle.comparable, got))) == sorted(map(repr, map(pob_oracle.comparable, mine))):
            continue
        if sorted(map(repr, map(_strip_hit, got))) == sorted(map(repr, map(_strip_hit, mine))) and all(
                "Hit" in m["tags_required"] for m in mine) and not any("Hit" in g["tags_required"] for g in got):
            hit_only.append(stat)
        else:
            differs.append(stat)
    assert differs == [] and hit_only == ["sword_attack_speed_+%"]


def test_gear_snapshot_2_selects_the_rule_and_needs_conversions_2():
    assert run(engine()).rule == "typed-hit/6"
    with pytest.raises(ValueError, match="skill conversions /2"):
        engine(conv=conversions())
    assert run(engine(gears=gear_snapshot())).rule == "typed-hit/5"


def test_weapon_flags_follow_the_client_class_and_hands():
    assert modifiers.weapon_flags("Bow", True) == {"Bow", "Weapon2H", "WeaponRanged"}
    assert modifiers.weapon_flags("Dagger", False) == {"Dagger", "Weapon1H", "WeaponMelee"}
    assert modifiers.weapon_flags("Warstaff", True) == {"Staff", "Weapon2H", "WeaponMelee"}
    assert modifiers.weapon_flags("Two Hand Mace", True) == {"Mace", "Weapon2H", "WeaponMelee"}
    with pytest.raises(ValueError, match="no PoB weapon flags"):
        modifiers.weapon_flags("FishingRod", True)


def _row(stat, value=20):
    item = HAND_TEXT[stat]
    return client_stats.rows(stat, value, "passive:1", client_stats.derive(stat, item["row"], item["entry"]))[0]


ATTACK = {"Hit", "Attack", "Projectile"}


def test_a_weapon_class_row_applies_to_a_matching_weapon_only():
    bow, dagger = _row("bow_damage_+%"), _row("dagger_damage_+%")
    one_hand = _row("damage_+%_with_one_handed_melee_weapons")
    flags = modifiers.weapon_flags("Bow", True)
    b = modifiers.bucket([bow, dagger, one_hand], ATTACK, True, weapon_flags=flags)
    assert b.applied == [("passive:1", "Damage", "INC", 20)] and b.inc == [(20, None)]
    assert [u[4] for u in b.unapplied] == ["weapon class: needs Dagger, worn Bow+Weapon2H+WeaponRanged",
                                           "weapon class: needs Weapon1H+WeaponMelee, worn Bow+Weapon2H+WeaponRanged"]


def test_a_weapon_class_row_never_applies_to_a_spell():
    b = modifiers.bucket([_row("bow_damage_+%")], {"Hit", "Spell"}, False, weapon_flags=frozenset())
    assert b.applied == [] and b.unapplied[0][4] == "weapon class: needs Bow, a spell hit has no weapon flags"


def test_without_weapon_flags_the_rows_stay_unapplied_as_before():
    b = modifiers.bucket([_row("bow_damage_+%")], ATTACK, True)
    assert b.applied == [] and b.unapplied[0][4] == "weapon class: needs Bow"


def test_the_hit_applies_the_weapon_class_rows_under_6_and_not_under_5():
    nodes = ((1, [("bow_damage_+%", 20)]), (2, [("dagger_damage_+%", 30)]))
    six = run(engine(nodes), nodes=(1, 2))
    assert six.rule == "typed-hit/6" and ranges(six) == {"physical": (F(18), F(36))}
    b = six.hits[0].breakdown
    assert [a[1:] for a in b.applied] == [("Damage", "INC", 20)] and "needs Dagger" in b.unapplied[0][4]
    five = run(engine(nodes, gears=gear_snapshot()), nodes=(1, 2))
    assert five.rule == "typed-hit/5" and ranges(five) == {"physical": (F(15), F(30))}
    assert five.hits[0].breakdown.unapplied[0][4] == "weapon class: needs Bow"


def test_a_spell_gets_no_weapon_class_rows():
    out = run(engine(((1, [("bow_damage_+%", 20)]),), attack=False), nodes=(1,))
    assert out.rule == "typed-hit/6" and ranges(out) == {"physical": (F(100), F(200))}
    assert "a spell hit has no weapon flags" in out.hits[0].breakdown.unapplied[0][4]


def test_gear_rows_come_from_the_lexicon_and_a_mod_is_not_refused_whole():
    item = wear("Weapon 1", "bow1", ("BadHybrid", [3, 1]), ("RingFire", [15]))
    old_snap = gear_snapshot()
    old = gear.item_modifiers([item], gear.load(old_snap, content_hash(old_snap)), [BOW], "hit")
    assert [r["source"] for r in old["refused_mods"]] == ["item:Weapon 1:BadHybrid"]
    assert old["local"]["Weapon 1"]["accuracy"] == 0
    snap = gear2()
    new = gear.item_modifiers([item], gear.load(snap, content_hash(snap)), [BOW], "hit")
    assert new["refused_mods"] == [] and new["partial"] == {"item:Weapon 1:BadHybrid": ["some_new_stat"]}
    assert new["local"]["Weapon 1"]["accuracy"] == 3
    assert [(r["name"], r["value"]) for r in new["rows"]] == [("FireDamage", 15)]
    assert new["refusals"][0]["reason"] == client_stats.NOT_STAT


def test_gear_snapshot_pins_the_stat_set():
    snap = gear2()
    index = gear.load(snap, content_hash(snap), {"fire_damage_+%"})
    assert index.derived["fire_damage_+%"]["templates"]
    assert index.derived["base_cast_speed_+%"]["reason"] == passives.PINNED
    assert not hasattr(gear.load(gear_snapshot(), content_hash(gear_snapshot())), "derived")
    bad = {k: v for k, v in snap.items() if k != "stat_text"}
    with pytest.raises(ValueError, match="stale"):
        gear.load(bad, content_hash(bad))


@pytest.mark.parametrize("name", ["ElementalMin", "ElementalMax", "ElementalDamageGainAsChaos"])
@pytest.mark.parametrize("attack", [True, False])
def test_named_rows_without_a_consumer_are_unapplied_not_raised(name, attack):
    row = {"source": "item:Ring 1:x", "stat": "s", "name": name, "kind": "BASE", "value": 3, "damage_types": None,
           "tags_required": (), "keywords_required": (), "requires": ()}
    flags = modifiers.weapon_flags("Bow", True) if attack else frozenset()
    b = modifiers.bucket([row], ATTACK if attack else {"Hit", "Spell"}, attack, weapon_flags=flags)
    assert b.applied == [] and b.unapplied == [("item:Ring 1:x", name, "BASE", 3, "modifier name not used by the hit")]
    marked = {**row, "unapplied": f"no consumer for {name}"}
    assert modifiers.bucket([marked], ATTACK, True).unapplied[0][4] == f"no consumer for {name}"


def _flat(name, **extra):
    return {"source": "item:Ring 1:x", "stat": "s", "name": name, "kind": "BASE", "value": 4, "damage_types": None,
            "tags_required": (), "keywords_required": (), "requires": (), "unapplied": f"no consumer for {name}", **extra}


def test_flat_added_damage_names_are_consumed_under_6_only():
    flags = modifiers.weapon_flags("Bow", True)
    rows = [_flat("FireMin"), _flat("FireMax")]
    b = modifiers.bucket(rows, ATTACK, True, weapon_flags=flags)
    assert b.flat == {"fire": [4, 4]} and len(b.applied) == 2
    old = modifiers.bucket(rows, ATTACK, True)
    assert old.flat == {} and old.unapplied[0][4] == "no consumer for FireMin"
    spell = modifiers.bucket([_flat("FireMin", tags_required=("Spell",))], ATTACK, True, weapon_flags=flags)
    assert spell.flat == {} and "scope" in spell.unapplied[0][4]
    other = modifiers.bucket([_flat("ElementalMin")], ATTACK, True, weapon_flags=flags)
    assert other.applied == [] and other.unapplied[0][4] == "no consumer for ElementalMin"


def test_a_partly_read_gear_mod_is_listed_as_partial_in_the_breakdown():
    item = wear("Weapon 1", "bow1", ("BadHybrid", [3, 1]))
    out = run(engine(), items=(item,))
    b = out.hits[0].breakdown
    assert b.partial == ((("item:Weapon 1:BadHybrid"), ("some_new_stat",)),)
    assert ("item:Weapon 1:BadHybrid", "some_new_stat", client_stats.NOT_STAT) in b.refused
    assert dict(b.local)["sources"] == ("item:Weapon 1:BadHybrid",)
