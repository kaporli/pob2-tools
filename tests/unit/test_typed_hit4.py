"""typed-hit/4: character modifiers (passives, gear, supports) in the connected hit."""
from fractions import Fraction as F

import pytest

from pob2opt.catalog import passives as passive_catalog
from pob2opt.catalog.hit_supports import scale
from pob2opt.combat import modifiers
from pob2opt.combat.damage_replay import DamageReplay, HitRequest, hit_chance
from pob2opt.combat.encounter import Actor, Target
from pob2opt.combat.mitigation import Enemy
from pob2opt.combat.typed_hit import FollowUp
from pob2opt.domain.identity import content_hash
from damage_fixtures import LIMIT, sets
from hit4_fixtures import conversions, NODES, SLOT, damage, gear_snapshot, passive_snapshot, wear
from hand_stat_text import synthetic

def engine(attack, nodes=NODES, v4=True, conv=(), **kw):
    args = damage(attack, **kw)
    if not v4:
        return DamageReplay(*args)
    gear = gear_snapshot()
    return DamageReplay(*args, passives=(passive_snapshot(*nodes), content_hash(passive_snapshot(*nodes))),
                        gear=(gear, content_hash(gear)), conversions=conversions(*conv))


def run(eng, attack, weapon_id=..., **kw):
    kw.setdefault("accuracy", 1000 if attack else None)
    req = HitRequest(0, "fire", 1, "t", **kw)
    return eng.run(Actor(30), (Target("t", 10**6),), [req], LIMIT,
                   weapon_id=("bow1" if attack else None) if weapon_id is ... else weapon_id)


def hit(eng, attack, **kw):
    out = run(eng, attack, **kw)
    assert out.status == "modeled", out.gaps
    assert out.rule == "typed-hit/4"
    return out.hits[0]


def total(b, key="after"):
    return sum(dict(getattr(b, key)).values())


SPELL = {"fire": [10, 20]}


# regression gate: no nodes and no items is typed-hit/3

SUPPORT = {"effect_id": "SupA", "level": 1, "effect_row": 1, "level_row": 1, "stat_level_row": 1,
           "required": [], "allowed": [], "excluded": [], "added": [], "neutral": [], "ignored": [],
           "mods": [{"stat": "support_gem_elemental_damage_+%_final", "kind": "MORE", "value": 30},
                    {"stat": "damage_+%", "kind": "INC", "value": 40}]}
QUIET = {**SUPPORT, "effect_id": "SupC", "cannot_crit": True, "implicit": ["global_cannot_crit"]}


@pytest.mark.parametrize("attack,kw", [
    (True, {}),
    (True, {"enemy": Enemy(armour=300, evasion=1000, resistances=(("fire", 25),))}),
    (True, {"accuracy": 500, "enemy": Enemy(evasion=2000), "speed_pct": 130}),
    (True, {"followups": (FollowUp("contact", "t"),)}),
    (False, {}),
    (False, {"enemy": Enemy(armour=50, resistances=(("fire", 40),)), "supports": (("SupA", 1),)}),
    (False, {"supports": (("SupC", 1),)}),
    (False, {"supports": (("SupA", 1), ("SupC", 1)), "followups": (FollowUp("contact", "t"),)}),
])
def test_empty_character_equals_typed_hit_3(attack, kw):
    old = run(engine(attack, v4=False, crit=900, spell=None if attack else SPELL,
                     supports=(SUPPORT, QUIET)), attack, **kw)
    new = run(engine(attack, nodes=(), crit=900, spell=None if attack else SPELL,
                     supports=(SUPPORT, QUIET)), attack, **kw)
    assert old.status == "modeled" and old.rule == "typed-hit/3" and new.rule == "typed-hit/4"
    assert (new.status, new.gaps, new.result, new.hits, new.timed.result) == (
        old.status, old.gaps, old.result, old.hits, old.timed.result)
    b = new.hits[0].breakdown
    assert b.applied == b.unapplied == b.refused == b.partial == b.local == ()


def test_empty_items_and_nodes_arguments_are_the_default():
    eng = engine(True)
    assert run(eng, True, nodes=(), items=()).hits == run(eng, True).hits


def test_old_rules_unchanged_and_refuse_nodes_and_items():
    for attack in (True, False):
        eng = engine(attack, v4=False, spell=None if attack else SPELL)
        assert run(eng, attack).rule == "typed-hit/3"
        for kw in ({"nodes": (1,)}, {"items": (wear(SLOT, "bow1"),)}):
            out = run(eng, attack, **kw)
            assert out.status == "unsupported" and "require typed-hit/4" in out.gaps[0]


def test_rule_needs_typed3_and_both_snapshots():
    gear = gear_snapshot()
    pas = passive_snapshot()
    only_p = DamageReplay(*damage(True), passives=(passive_snapshot(*NODES), content_hash(passive_snapshot(*NODES))),
                        conversions=conversions())
    assert hit(only_p, True, nodes=(1,)).breakdown.applied == (("passive:1", "Damage", "INC", 30),)
    out = run(only_p, True, items=(wear(SLOT, "bow1", ("PhysInc", [40])),))
    assert out.status == "unsupported" and "unknown mod" in out.gaps[0]
    only_g = DamageReplay(*damage(True), gear=(gear, content_hash(gear)), conversions=conversions())
    assert hit(only_g, True, items=(wear("Ring 1", "ring", ("RingFire", [15])),)).breakdown.applied
    out = run(only_g, True, nodes=(1,))
    assert out.status == "unsupported" and "unknown passive node" in out.gaps[0]
    with pytest.raises(ValueError, match="stale"):
        DamageReplay(*damage(True), passives=(pas, "0" * 64), gear=(gear, content_hash(gear)), conversions=conversions())
    with pytest.raises(ValueError, match="stale"):
        DamageReplay(*damage(True), passives=(pas, content_hash(pas)), gear=(gear, "0" * 64), conversions=conversions())
    with pytest.raises(ValueError, match="conversions"):
        DamageReplay(*damage(True), passives=(pas, content_hash(pas)))
    snap, digest = conversions()
    with pytest.raises(ValueError, match="stale"):
        DamageReplay(*damage(True), passives=(pas, content_hash(pas)), conversions=(snap, "0" * 64))
    older = sets(attack=True)
    eng = DamageReplay(*older, passives=(pas, content_hash(pas)), gear=(gear, content_hash(gear)))
    out = run(eng, True, accuracy=None)
    assert out.rule == "typed-hit/2"
    out = run(eng, True, accuracy=None, nodes=(1,))
    assert out.status == "unsupported" and "require typed-hit/4" in out.gaps[0]


# INC: name lists per damage type (CalcOffence.lua 57-70)

@pytest.mark.parametrize("kind,names", [
    ("physical", ("Damage", "PhysicalDamage")),
    ("fire", ("Damage", "FireDamage", "ElementalDamage")),
    ("cold", ("Damage", "ColdDamage", "ElementalDamage")),
    ("lightning", ("Damage", "LightningDamage", "ElementalDamage")),
    ("chaos", ("Damage", "ChaosDamage")),
])
def test_inc_name_lists(kind, names):
    assert modifiers.INC_NAMES[kind] == names


def test_inc_is_summed_once_per_type_across_nodes_and_items():
    # spell fire: Damage 30 + FireDamage 10 + ElementalDamage 20 + spell damage 25 = 85, one sum
    b = hit(engine(False, spell=SPELL), False, nodes=(1, 2, 3, 6)).breakdown
    assert dict(b.after)["fire"] == 15 * F(185, 100)
    assert [(a[0], a[1], a[3]) for a in b.applied] == [
        ("passive:1", "Damage", 30), ("passive:2", "FireDamage", 10),
        ("passive:3", "ElementalDamage", 20), ("passive:6", "Damage", 25)]
    assert b.unapplied == () and b.refused == ()


def test_inc_adds_to_support_inc_and_more_applies_after():
    eng = engine(False, spell=SPELL, supports=(SUPPORT,))
    b = hit(eng, False, nodes=(1, 2), supports=(("SupA", 1),)).breakdown
    # INC 30 + 10 + support 40 = 80, then MORE 30
    assert dict(b.after)["fire"] == 15 * F(180, 100) * F(130, 100)


def test_attack_and_spell_scope_of_inc_rows():
    # attack with local fire 2..4 (mean 3): physical gets Damage + Physical + attack; fire gets the
    # elemental ones, the keyword row too, and the spell row is unapplied
    items = (wear(SLOT, "bow1", ("AddFire", [2, 4])),)
    b = hit(engine(True), True, nodes=(1, 2, 3, 4, 5, 6, 7), items=items).breakdown
    after = dict(b.after)
    c = F(1, 20)  # 5% crit, x2
    w = 1 - c + c * 2
    assert after["physical"] == F(15) * F(3, 2) * F(150, 100) * w          # 30 + 5 + 15 = 50
    assert after["fire"] == F(3) * F(3, 2) * F(30 + 10 + 20 + 15 + 12 + 100, 100) * w
    assert [u[:2] for u in b.unapplied] == [("passive:6", "Damage")]
    assert b.unapplied[0][4] == "scope: needs Spell"
    spell = hit(engine(False, spell=SPELL), False, nodes=(5, 6, 7)).breakdown
    assert dict(spell.after)["fire"] == 15 * F(125, 100)                    # only the spell row
    assert {u[0] for u in spell.unapplied} == {"passive:5", "passive:7"}


def test_keyword_row_needs_the_attack_keyword():
    items = (wear(SLOT, "bow1", ("AddFire", [2, 4])),)
    on = hit(engine(True), True, nodes=(7,), items=items).breakdown
    assert dict(on.after)["fire"] == F(3) * F(3, 2) * F(112, 100) * F(21, 20)
    off = hit(engine(False, spell=SPELL), False, nodes=(7,)).breakdown
    assert dict(off.after)["fire"] == 15 and off.unapplied[0][4] == "scope: needs Attack"


# local block: Item.lua 2505-2553

def test_local_block_hand_arithmetic():
    items = (wear(SLOT, "bow1", ("AddPhys", [5, 9]), ("PhysInc", [40]), ("AddFire", [2, 4]),
                  ("AtkSpeed", [6]), ("CritBase", [120]), ("CritInc", [10])),)
    h = hit(engine(True), True, items=items)
    b = h.breakdown
    # physical (10 + 5, 20 + 9) = (15, 29), x1.4 = (21, 40.6 -> 41); fire (2, 4); then x1.5
    assert dict((k, (lo, hi)) for k, lo, hi in b.ranges) == {
        "physical": (F(63, 2), F(123, 2)), "fire": (F(3), F(6))}
    # crit (5 + 1.2) x 1.1 = 6.82
    assert b.base_crit_pct == F(682, 100)
    c = F(682, 10000)
    assert dict(b.after)["physical"] == F(93, 2) * (1 - c + 2 * c)
    assert dict(b.after)["fire"] == F(9, 2) * (1 - c + 2 * c)
    local = dict(b.local)
    assert local["slot"] == SLOT and len(local["sources"]) == 6
    # rate 2.00 x 1.06 = 2.12 per second: 471698 us
    assert local["attack_time_us"] == 471698 and local["crit_pct"] == F(682, 100)


def test_local_physical_increase_skips_the_implicit_converted_element():
    base = {"physical": (100, 100), "fire": (40, 60)}   # weapon_ranges output after a conversion
    block = {"added": {"fire": (2, 4)}, "physical_increase": 50}
    assert modifiers.local_ranges(base, block) == {"physical": (150, 150), "fire": (42, 64)}
    # zero ends are dropped, as Item.lua 2530 only keeps types with both ends positive
    assert modifiers.local_ranges({"physical": (0, 0), "fire": (0, 5)}, {"added": {}, "physical_increase": 0}) == {}


def test_local_rounding_is_floor_of_half_up():
    assert modifiers.rnd(F(5, 2)) == 3 and modifiers.rnd(F(49, 20)) == 2 and modifiers.rnd(F(-1, 2)) == 0
    assert modifiers.rnd(F(6945, 1000), 2) == F(695, 100) and modifiers.rnd(F(6944, 1000), 2) == F(694, 100)
    block = {"physical_increase": 0, "added": {}}
    assert modifiers.local_ranges({"physical": (5, 5)}, {**block, "physical_increase": 10}) == {"physical": (6, 6)}  # 5.5
    assert modifiers.local_ranges({"physical": (4, 4)}, {**block, "physical_increase": 10}) == {"physical": (4, 4)}  # 4.4


def test_local_speed_and_crit_helpers():
    assert modifiers.local_rate_us(500_000, {"attack_speed_increase": 0}) == 500_000
    assert modifiers.local_rate_us(500_000, {"attack_speed_increase": 6}) == 471698
    # base rate is rounded to 2 places first: 1000 / 833 -> 1.20 (PoB bases.lua), x1.1 = 1.32
    assert modifiers.local_rate_us(833_000, {"attack_speed_increase": 10}) == 757576
    with pytest.raises(ValueError, match="positive"):
        modifiers.local_rate_us(500_000, {"attack_speed_increase": -100})
    block = {"crit_bp": 101, "crit_increase": 10}
    assert modifiers.local_crit(500, block) == F(661, 100)       # 6.01 x 1.1 = 6.611


def test_local_attack_speed_changes_timing_like_a_faster_weapon():
    items = (wear(SLOT, "bow1", ("AtkSpeed", [6])),)
    eng = engine(True)

    def gap_ok(gap):
        reqs = [HitRequest(0, "fire", 1, "t", accuracy=1000, items=items),
                HitRequest(gap, "fire", 1, "t", accuracy=1000, items=items)]
        out = eng.run(Actor(30), (Target("t", 10**6),), reqs, LIMIT)
        return [r.kind for r in out.result.trace]

    assert gap_ok(471698) == ["cast", "impact", "cast", "impact"]
    assert gap_ok(471697) == ["cast", "skip", "impact"]


def test_local_accuracy_is_a_base_row_for_this_weapons_attacks():
    items = (wear(SLOT, "bow1", ("Acc", [20])),)
    enemy = Enemy(evasion=1000)
    plain = hit(engine(True), True, accuracy=500, enemy=enemy).breakdown
    b = hit(engine(True), True, accuracy=500, enemy=enemy, items=items).breakdown
    assert plain.hit_pct == hit_chance(500, 1000) and b.hit_pct == hit_chance(520, 1000)
    assert b.applied == (("item:Weapon 1:Acc", "Accuracy", "BASE", 20),)


def test_local_block_is_not_applied_to_spells_and_is_reported():
    items = (wear(SLOT, "bow1", ("AddPhys", [5, 9]), ("AtkSpeed", [6])),)
    b = hit(engine(False, spell=SPELL), False, items=items).breakdown
    assert dict(b.after)["fire"] == 15 and b.local == ()
    assert {u[0] for u in b.unapplied} == {"item:Weapon 1:AddPhys", "item:Weapon 1:AtkSpeed"}
    assert all(u[4] == "spell hit does not use the weapon" for u in b.unapplied)


def test_worn_weapon_selects_the_weapon_and_mismatch_is_refused():
    eng = engine(True)
    items = (wear(SLOT, "bow1", ("PhysInc", [40])),)
    assert hit(eng, True, weapon_id="bow1", items=items).weapon_id == "bow1"
    assert hit(eng, True, weapon_id=None, items=items).weapon_id == "bow1"
    swap = (wear(SLOT, "bow2", ("PhysInc", [40])),)
    out = run(eng, True, weapon_id="bow1", items=swap)
    assert out.status == "unsupported" and out.gaps == ("weapon_id disagrees with the worn weapon",)
    assert hit(eng, True, weapon_id=None, items=swap).weapon_id == "bow2"
    out = run(eng, True, weapon_id="nope", items=items)
    assert out.status == "unsupported" and "disagrees" in out.gaps[0]


def test_two_weapons_are_refused():
    items = (wear(SLOT, "bow1"), wear("Weapon 2", "bow2"))
    out = run(engine(True), True, items=items)
    assert out.status == "unsupported" and "two weapons" in out.gaps[0]


def test_no_weapon_item_keeps_the_given_weapon():
    items = (wear("Ring 1", "ring", ("RingFire", [15])),)
    b = hit(engine(True), True, items=items).breakdown
    assert b.local == () and b.applied == (("item:Ring 1:RingFire", "FireDamage", "INC", 15),)


# crit chance and multiplier

def test_global_crit_inc_scales_the_weapon_crit_with_pob_rounding_and_cap():
    # weapon 5%, local 6.01 x 1.1 = 6.61, global +40% -> 6.61 x 1.4 = 9.254 -> 9.25
    items = (wear(SLOT, "bow1", ("CritBase", [101]), ("CritInc", [10])),)
    b = hit(engine(True), True, nodes=(8,), items=items).breakdown
    assert b.base_crit_pct == F(925, 100) and b.crit_pct == F(925, 100)
    big = ((1, [("critical_strike_chance_+%", 2000)]),)
    assert hit(engine(True, nodes=big), True, nodes=(1,)).breakdown.base_crit_pct == 100
    neg = ((1, [("critical_strike_chance_+%", -300)]),)
    assert hit(engine(True, nodes=neg), True, nodes=(1,)).breakdown.base_crit_pct == 0


def test_skill_crit_replaces_the_weapon_and_the_local_block():
    items = (wear(SLOT, "bow1", ("CritBase", [101])),)
    b = hit(engine(True, crit=1000), True, nodes=(8,), items=items).breakdown
    assert b.base_crit_pct == 14                                     # 10 x 1.4, local crit ignored


def test_spell_crit_inc_uses_the_spell_scope():
    eng = engine(False, spell=SPELL, crit=900)
    b = hit(eng, False, nodes=(8, 9)).breakdown
    assert b.base_crit_pct == F(9) * F(190, 100)                    # 40 + 50, both apply to a spell
    a = hit(engine(True, crit=900), True, nodes=(8, 9)).breakdown
    assert a.base_crit_pct == F(9) * F(140, 100)
    assert [u[:2] for u in a.unapplied] == [("passive:9", "CritChance")]


def test_crit_multiplier_base_inc_and_more(monkeypatch):
    # PoB 4187-4196: 1 + (100 + BASE) / 100 x (1 + INC / 100) x MORE
    b = hit(engine(True), True, nodes=(10,)).breakdown          # catalog row is INC 20
    assert b.crit_multiplier == 1 + F(100, 100) * F(120, 100)
    synthetic(monkeypatch, "t_cm", "{0:+d} to Critical Damage Bonus")
    synthetic(monkeypatch, "t_cmm", "{0}% more Critical Damage Bonus")
    nodes = ((1, [("t_cm", 30)]), (2, [("t_cmm", 10)]), (3, [("base_critical_strike_multiplier_+", 20)]))
    b = hit(engine(True, nodes=nodes), True, nodes=(1, 2, 3)).breakdown
    assert b.crit_multiplier == F(272, 100)        # 1.716 rounds to 1.72 (PoB 4223)
    c = F(1, 20)
    assert dict(b.before)["physical"] == F(45, 2) * (1 - c + c * b.crit_multiplier)


def test_crit_extra_damage_is_rounded_to_two_places_and_floored_at_zero():
    from pob2opt.combat.modifiers import Bucket
    assert Bucket(mult_inc=7).multiplier(100) == F(207, 100)
    assert Bucket(mult_base=-1, mult_inc=-5).multiplier(100) == 1 + F(94, 100)      # 0.99 x 0.95 = 0.9405
    assert Bucket(mult_base=1, mult_inc=-5, mult_more=[-3]).multiplier(100) == F(193, 100)   # 1.01 x .95 x .97 = .9307
    assert Bucket(mult_base=-200).multiplier(100) == 1                              # floored at 0


def test_cannot_crit_support_beats_character_crit():
    eng = engine(False, spell=SPELL, crit=900, supports=(QUIET,))
    b = hit(eng, False, nodes=(8, 9), supports=(("SupC", 1),)).breakdown
    assert (b.base_crit_pct, b.crit_pct) == (0, 0)


# accuracy

def test_accuracy_base_then_inc_then_hit_chance():
    enemy = Enemy(evasion=1000)
    b = hit(engine(True), True, nodes=(11, 12), accuracy=500, enemy=enemy).breakdown
    assert b.hit_pct == hit_chance((500 + 80) * 110 // 100, 1000) == 85   # 638
    assert hit_chance(500, 1000) == 78
    odd = hit(engine(True), True, nodes=(12,), accuracy=505, enemy=enemy).breakdown
    assert odd.hit_pct == hit_chance(555, 1000)                           # 555.5 floors


def test_spell_ignores_accuracy_rows_and_reports_them():
    b = hit(engine(False, spell=SPELL), False, nodes=(11, 12)).breakdown
    assert b.hit_pct == 100
    assert {(u[0], u[4]) for u in b.unapplied} == {("passive:11", "spell hits cannot miss"),
                                                    ("passive:12", "spell hits cannot miss")}


def test_attack_still_needs_an_explicit_base_accuracy():
    out = run(engine(True), True, nodes=(11,), accuracy=None)
    assert out.status == "unsupported" and "accuracy required" in out.gaps[0]


# speed

def _spacing(eng, attack, speed_pct, nodes, gap):
    kw = dict(accuracy=1000 if attack else None, nodes=nodes, speed_pct=speed_pct)
    reqs = [HitRequest(0, "fire", 1, "t", **kw), HitRequest(gap, "fire", 1, "t", **kw)]
    out = eng.run(Actor(30), (Target("t", 10**6),), reqs, LIMIT, weapon_id="bow1" if attack else None)
    assert out.status == "modeled", out.gaps
    return [r.kind for r in out.result.trace]


def test_speed_inc_folds_into_speed_pct():
    eng = engine(True)
    # attack 500000 us at 100 + 20 + 10 = 130%: ceil(500000 / 1.3) = 384616
    assert _spacing(eng, True, 100, (13, 15), 384616) == ["cast", "impact", "cast", "impact"]
    assert _spacing(eng, True, 100, (13, 15), 384615) == ["cast", "skip", "impact"]
    # an explicit scenario speed multiplies: 150% x 120% = 180%
    assert _spacing(eng, True, 150, (13,), 277778) == ["cast", "impact", "cast", "impact"]
    assert _spacing(eng, True, 150, (13,), 277777) == ["cast", "skip", "impact"]


def test_cast_speed_applies_to_spells_only_and_attack_speed_to_attacks_only():
    spell = engine(False, spell=SPELL)
    assert _spacing(spell, False, 100, (14, 15), 384616) == ["cast", "impact", "cast", "impact"]  # 500000 / 1.4 -> 357143
    b = hit(spell, False, nodes=(13, 14)).breakdown
    assert [u[:2] for u in b.unapplied] == [("passive:13", "Speed")]
    a = hit(engine(True), True, nodes=(13, 14)).breakdown
    assert [u[:2] for u in a.unapplied] == [("passive:14", "Speed")]


def test_speed_that_is_not_a_whole_percent_or_not_positive_is_refused():
    slow = ((1, [("attack_speed_+%", -100)]),)
    out = run(engine(True, nodes=slow), True, nodes=(1,))
    assert out.status == "unsupported" and "positive whole percent" in out.gaps[0]
    out = run(engine(True), True, nodes=(13,), speed_pct=101)    # 101 x 1.2 = 121.2
    assert out.status == "unsupported" and "whole percent" in out.gaps[0]


# flat added damage and MORE rows (synthetic stats: the client tables model none)

def test_flat_added_damage_joins_before_the_multiplier_and_inc(monkeypatch):
    synthetic(monkeypatch, "t_fmin", "{0:+d} to Synthetic Fire Minimum", "FireMin")
    synthetic(monkeypatch, "t_fmax", "{0:+d} to Synthetic Fire Maximum", "FireMax")
    nodes = ((1, [("t_fmin", 3), ("t_fmax", 7)]), (2, [("fire_damage_+%", 50)]))
    b = hit(engine(False, nodes=nodes, spell=SPELL), False, nodes=(1, 2)).breakdown
    assert dict((k, (lo, hi)) for k, lo, hi in b.ranges)["fire"] == (F(39, 2), F(81, 2))
    assert dict(b.after)["fire"] == F(13 + 27, 2) * F(150, 100)
    a = hit(engine(True, nodes=nodes), True, nodes=(1,), accuracy=1000).breakdown
    # attack: physical 10..20 x 1.5 and flat fire 3..7 x 1.5 (PoB adds before the base multiplier)
    assert dict((k, (lo, hi)) for k, lo, hi in a.ranges) == {"physical": (15, 30), "fire": (F(9, 2), F(21, 2))}


def test_more_rows_apply_separately_after_inc(monkeypatch):
    synthetic(monkeypatch, "t_more", "{0}% more Fire Damage")
    nodes = ((1, [("t_more", 10)]), (2, [("t_more", 20)]), (3, [("damage_+%", 50)]))
    b = hit(engine(False, nodes=nodes, spell=SPELL), False, nodes=(1, 2, 3)).breakdown
    assert dict(b.after)["fire"] == 15 * F(150, 100) * F(110, 100) * F(120, 100)


def test_unsupported_row_kind_is_refused(monkeypatch):
    synthetic(monkeypatch, "t_bad", "{0:+d} to Damage")
    out = run(engine(False, nodes=((1, [("t_bad", 1)]),), spell=SPELL), False, nodes=(1,))
    assert out.status == "unsupported" and "unsupported Damage BASE" in out.gaps[0]


def test_negative_flat_added_damage_is_refused(monkeypatch):
    synthetic(monkeypatch, "t_neg", "{0:+d} to Synthetic Fire Minimum", "FireMin")
    out = run(engine(False, nodes=((1, [("t_neg", -15)]),), spell=SPELL), False, nodes=(1,))
    assert out.status == "unsupported" and "invalid flat added fire damage" in out.gaps[0]


# tracing

def test_trace_lists_applied_unapplied_refused_and_partial():
    items = (wear("Ring 1", "ring", ("Hybrid", [7, 15]), ("Life", [12])), wear("Helmet", "helm", ("BadHybrid", [3, 1])))
    out = run(engine(False, spell=SPELL), False, items=items)    # a local stat on a helmet is an input error
    assert out.status == "unsupported" and "non-weapon" in out.gaps[0]
    items = (wear("Ring 1", "ring", ("Hybrid", [7, 15]), ("Life", [12])),)
    b = hit(engine(False, spell=SPELL), False, nodes=(1, 16, 17, 18), items=items).breakdown
    assert dict(b.after)["fire"] == 15 * F(131, 100)             # damage 30 + 1
    assert [a[:2] for a in b.applied] == [("passive:1", "Damage"), ("passive:17", "Damage"),
                                          ("item:Ring 1:Hybrid", "Speed")]
    # A passive defence stat is a lexicon row the hit does not read (unapplied); a worn one is refused by the gear table.
    assert [(u[0], u[1], u[4]) for u in b.unapplied] == [
        ("passive:16", "Str", "attribute: no effect on the hit"),
        ("passive:18", "Life", "modifier name not used by the hit")]
    assert ("passive:17", "some_unknown_stat", "stat not in the Stats table") in b.refused
    assert ("item:Ring 1:Life", "base_maximum_life", "defence, resource or recovery") in b.refused
    assert b.partial == (("item:Ring 1:Hybrid", ("base_maximum_mana",)),)


def test_damage_reason_hybrid_is_refused_whole_and_reported():
    items = (wear(SLOT, "bow1", ("BadHybrid", [3, 1])),)
    out = hit(engine(True), True, items=items).breakdown
    assert ("item:Weapon 1:BadHybrid", "some_new_stat", "unmodeled stat") in out.refused
    assert ("item:Weapon 1:BadHybrid", "some_new_stat", "partly modeled damage mod") in out.refused
    assert out.local == (("slot", SLOT), ("sources", ()), ("ranges", (("physical", (10, 20)),)),
                         ("attack_time_us", 500000), ("crit_pct", F(5)))
    assert out.applied == ()


def test_bad_inputs_are_refused_not_dropped():
    eng = engine(True)
    for kw in ({"nodes": [1]}, {"nodes": (99999,)}, {"nodes": (True,)}, {"nodes": (1, 1)},
               {"items": [wear(SLOT, "bow1")]}, {"items": (wear("Cape", "x"),)},
               {"items": (wear(SLOT, "bow1", ("AddPhys", [99, 9])),)}):
        out = run(eng, True, **kw)
        assert out.status == "unsupported" and out.result is None and out.hits == (), kw


# combined passive + gear + support

def test_combined_passives_gear_and_support_hand_arithmetic():
    eng = engine(True, supports=(SUPPORT,))
    items = (wear(SLOT, "bow1", ("AddPhys", [5, 9]), ("PhysInc", [40]), ("AddFire", [2, 4]),
                  ("CritBase", [120]), ("CritInc", [10]), ("Acc", [20])),
             wear("Ring 1", "ring", ("RingFire", [15])))
    enemy = Enemy(armour=0, evasion=1000, resistances=(("fire", 20),))
    b = hit(eng, True, nodes=(1, 3, 8, 10, 11, 12), items=items, supports=(("SupA", 1),),
            accuracy=500, enemy=enemy).breakdown
    # accuracy (500 + 80 + 20) x 1.1 = 660
    assert b.hit_pct == hit_chance(660, 1000)
    h = F(b.hit_pct, 100)
    # crit (5 + 1.2) x 1.1 = 6.82, then x1.4 = 9.548 -> 9.55
    assert b.base_crit_pct == F(955, 100)
    m = 1 + F(120, 100)
    assert b.crit_multiplier == m
    c = F(955, 10000) * h
    # physical mean (21 + 41) / 2 x 1.5 = 46.5 ; INC 30 + support 40 ; fire mean 3 x 1.5 = 4.5 ;
    # INC 30 + elemental 20 + fire ring 15 + support 40, MORE 30 (elemental support)
    phys = F(93, 2) * F(170, 100)
    fire = F(9, 2) * F(205, 100) * F(130, 100)
    assert dict(b.before)["physical"] == h * (1 - c + c * m) * phys
    assert dict(b.before)["fire"] == h * (1 - c + c * m) * fire
    fire_hit = (1 - c) * fire * F(80, 100) + c * fire * m * F(80, 100)
    assert dict(b.after)["fire"] == h * fire_hit
    assert b.modifiers[0][:3] == ("SupA", 1, "support_gem_elemental_damage_+%_final")
    sources = {a[0] for a in b.applied}
    assert {"passive:1", "passive:3", "passive:8", "item:Ring 1:RingFire"} <= sources
    assert any(s.startswith("item:Weapon 1:AddPhys+") and s.endswith("item:Weapon 1:Acc") for s in sources)


def test_encounter_damage_matches_the_breakdown():
    h = hit(engine(False, spell=SPELL), False, nodes=(1,))
    assert h.damage == int(total(h.breakdown)) == int(15 * F(130, 100))


# scale() generalisation

RANGES = {"fire": (100, 200), "physical": (100, 200)}


def test_scale_accepts_typed_increased_and_more_and_keeps_old_forms():
    assert scale(RANGES, set(), (), {}, increased=(10, 20)) == scale(RANGES, set(), (), {}, increased=(30,))
    got = scale(RANGES, set(), (), {}, increased=(10, (20, ("fire",)), (5, None)), more=((10, ("fire",)), (20, None)))
    assert got["fire"] == (100 * F(135, 100) * F(11, 10) * F(12, 10), 200 * F(135, 100) * F(11, 10) * F(12, 10))
    assert got["physical"] == (100 * F(115, 100) * F(12, 10), 200 * F(115, 100) * F(12, 10))
    for bad in ((("x",),), ((1, 2, 3),), ((1, "fire"),), ((True, None),)):
        with pytest.raises(ValueError):
            scale(RANGES, set(), (), {}, increased=bad)
    with pytest.raises(ValueError, match="below -100"):
        scale(RANGES, set(), (), {}, increased=((-150, ("fire",)),))
    with pytest.raises(ValueError, match="more"):
        scale(RANGES, set(), (), {}, more=((-100, None),))


# skill damage conversion is refused

CONV = "active_skill_base_physical_damage_%_to_convert_to_fire"


def test_conversion_levels_and_parts_are_refused_others_are_not():
    eng = engine(True, conv=(("fire", 1, 1, CONV),))
    out = run(eng, True)
    assert out.status == "unsupported" and out.gaps == ("skill damage conversion unmodeled",)
    assert out.result is None and out.hits == () and out.rule == "typed-hit/4"
    assert run(engine(True, conv=(("fire", 2, 1, CONV), ("fire", 1, 2, CONV))), True).status == "modeled"
    # typed-hit/3 is untouched: the same snapshot without the character still models the hit
    assert run(engine(True, v4=False), True).status == "modeled"


def test_conversion_applies_with_nodes_and_items_too():
    eng = engine(False, spell=SPELL, conv=(("fire", 1, 1, "x_gain_as_cold"),))
    assert run(eng, False, nodes=(1,)).gaps == ("skill damage conversion unmodeled",)


def _tables(const=(), level=(), extra=(), set_stats=()):
    ids = ["damage_+%", CONV, "active_skill_base_fire_damage_%_to_gain_as_cold", "spell_minimum_base_fire_damage"]
    return {"Stats": [{"Id": i} for i in ids],
            "GrantedEffectStatSets": [
                {"ConstantStats": [ids.index(s) for s, _ in const], "ConstantStatsValues": [v for _, v in const],
                 "ImplicitStats": [ids.index(s) for s in set_stats]},
                {"ConstantStats": [], "ConstantStatsValues": [], "ImplicitStats": []}],
            "GrantedEffectStatSetsPerLevel": [
                {"FloatStats": [ids.index(s) for s, _ in level], "BaseResolvedValues": [v for _, v in level],
                 "AdditionalStats": [ids.index(s) for s, _ in extra], "AdditionalStatsValues": [v for _, v in extra]},
                {"FloatStats": [], "BaseResolvedValues": [], "AdditionalStats": [], "AdditionalStatsValues": []}]}


def test_projection_reads_constant_implicit_and_per_level_stats_and_skips_zero():
    from pob2opt.catalog.skill_conversions import project_conversions
    levels = [{"effect_id": "a", "level": 1, "set_row": 0, "stat_level_row": 0}]
    parts = [{"effect_id": "a", "level": 1, "part": 2, "set_row": 1, "stat_level_row": 1}]
    got = lambda **kw: project_conversions(_tables(**kw), levels, parts)  # noqa: E731
    assert got() == []
    assert got(const=[("damage_+%", 5), (CONV, 0)]) == []
    rows = got(const=[(CONV, 80)])
    assert [(r["part"], r["stats"]) for r in rows] == [(1, [CONV]), (2, [CONV])]   # parts inherit the primary
    rows = got(level=[("spell_minimum_base_fire_damage", 3), ("active_skill_base_fire_damage_%_to_gain_as_cold", 20)])
    assert rows[0]["stats"] == ["active_skill_base_fire_damage_%_to_gain_as_cold"]
    assert got(extra=[(CONV, 30)])[0]["stats"] == [CONV]
    assert got(set_stats=[CONV])[0]["stats"] == [CONV]
    only_part = project_conversions(_tables(), levels, parts[:1] and [{**parts[0], "set_row": 0}])
    assert only_part == []


def test_conversions_snapshot_validation():
    from pob2opt.catalog.skill_conversions import load
    snap, digest = conversions(("a", 1, 1, CONV))
    assert load(snap, digest) == {("a", 1, 1): (CONV,)}
    for bad in ({"schema": "x"}, {**snap, "rows": [{"effect_id": "a"}]}, {**snap, "rows": snap["rows"] * 2}):
        with pytest.raises(ValueError):
            load(bad, content_hash(bad))


# weapon-slot conditions (Item.lua 2543-2552)

def test_weapon_crit_damage_and_accuracy_apply_to_attacks_not_spells():
    worn = (wear(SLOT, "bow1", ("WeaponCritMult", [20]), ("WeaponAcc", [30])),)
    spell = hit(engine(False, spell=SPELL), False, items=worn).breakdown
    assert spell.crit_multiplier == 2
    assert {u[1]: u[4] for u in spell.unapplied} == {
        "CritMultiplier": "weapon condition: needs an attack with this weapon",
        "Accuracy": "weapon condition: needs an attack with this weapon"}
    attack = hit(engine(True), True, items=worn).breakdown
    assert attack.crit_multiplier == 2 + F(20, 100) and attack.unapplied == ()
    assert [a[1] for a in attack.applied] == ["CritMultiplier", "Accuracy"]
    # the same mods on a ring are ordinary globals and do apply to a spell
    ring = (wear("Ring 1", "ring", ("WeaponCritMult", [20])),)
    assert hit(engine(False, spell=SPELL), False, items=ring).breakdown.crit_multiplier == F(22, 10)


def test_weapon_without_mods_still_drops_zero_range_types():
    args = list(damage(True))
    dmg = args[-2]
    dmg["implicits"] = [{"mod_row": 0, "mod_id": "conv", "granted": False, "stats": [
        {"stat_id": "local_weapon_implicit_hidden_%_base_damage_is_fire", "min": 100, "max": 100}]}]
    dmg["weapons"][0]["implicit_rows"] = [0]
    args[-1] = content_hash(dmg)
    for v4 in (False, True):
        eng = DamageReplay(*args) if not v4 else DamageReplay(
            *args, passives=(passive_snapshot(), content_hash(passive_snapshot())), conversions=conversions())
        b = run(eng, True).hits[0].breakdown
        assert [k for k, _, _ in b.ranges] == (["fire"] if v4 else ["fire", "physical"])
        assert dict(b.after)["fire"] == dict(run(eng, True).hits[0].breakdown.after)["fire"]


def test_unmodeled_kind_is_listed_not_raised():
    from pob2opt.combat.modifiers import bucket
    row = {"source": "passive:1", "stat": "x", "name": "Speed", "kind": "MORE", "value": 10,
           "damage_types": None, "tags_required": (), "keywords_required": ()}
    b = bucket([row], frozenset({"Attack"}), True)
    assert b.speed_inc == 0
    assert b.unapplied == [("passive:1", "Speed", "MORE", 10, "MORE Speed not modeled")]
