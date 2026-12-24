"""Two step damage conversion, gain as extra and penetration (#376, opt-in). The numbers are worked from the client's formulas
(docs/specs/damage-conversion.md); the snapshots are synthetic."""
import copy
import json
import sys
from dataclasses import dataclass, replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import campaign_fixture as camp  # noqa: E402
from client_constants_fixture import RULES  # noqa: E402
from damage_fixtures import LIMIT  # noqa: E402
from hit4_fixtures import NODES, conversions2, damage, gear_snapshot, passive_snapshot, wear  # noqa: E402
from test_class_base import snapshot as class_snapshot  # noqa: E402

from pob2opt.catalog import damage_conversion as dc, debuffs as debuff_catalog  # noqa: E402
from pob2opt.catalog import skill_conversions  # noqa: E402
from pob2opt.combat import conversion, damage_matrix as dm, debuffs, mitigation, modifiers  # noqa: E402
from pob2opt.combat.damage_replay import DamageReplay, HitRequest  # noqa: E402
from pob2opt.combat.encounter import Actor, Target  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.combat.round3 import PenEnemy  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

HIT = dm.Hit(frozenset({"Hit", "Attack", "Melee"}), weapon=True, slot="Weapon 1", level=50)
SPELL = dm.Hit(frozenset({"Hit", "Spell"}))


def read(*stats, own=(), hit=HIT, **changes):
    if changes:
        changes = {k: frozenset(v) if k in ("tags", "conditions") else v for k, v in changes.items()}
        hit = replace(hit, **changes)
    return dm.read([("passive:1", s, v) for s, v in stats], hit, [("skill:x", s, v) for s, v in own])


def out(got, **base):
    return {t: lo for t, (lo, _) in got.ranges({t: (v, v) for t, v in base.items()}).items()}


# ---------------------------------------------------------------- conversion and gain

def test_skill_step_feeds_the_other_step():
    """The skill turns 60% of physical into cold, a node then turns half of the cold into fire."""
    got = read(("non_skill_base_cold_damage_%_to_convert_to_fire", 50), own=[("active_skill_base_physical_damage_%_to_convert_to_cold", 60)])
    assert out(got, physical=100) == {"physical": 40, "cold": 30, "fire": 30}


def test_each_step_has_its_own_hundred_percent():
    got = read(("non_skill_base_physical_damage_%_to_convert_to_fire", 100), own=[("active_skill_base_physical_damage_%_to_convert_to_cold", 80)])
    assert out(got, physical=100) == {"cold": 80, "fire": 20}


def test_over_a_hundred_is_scaled_and_rounded_and_keeps_nothing():
    got = read(*((f"non_skill_base_physical_damage_%_to_convert_to_{t}", 40) for t in ("fire", "cold", "lightning")))
    assert out(got, physical=100) == {"fire": 33, "cold": 33, "lightning": 33}
    two = read(("non_skill_base_physical_damage_%_to_convert_to_fire", 100), ("non_skill_base_physical_damage_%_to_convert_to_cold", 60))
    assert out(two, physical=100) == {"fire": 63, "cold": 38}  # 62.5 and 37.5, each rounded away from zero


def test_the_default_engine_keeps_one_percent_of_three_forties():
    """The default (typed-hit/5) rounds and then keeps 100 less the rounded sum. The client keeps nothing. The default is unchanged."""
    rows = [(f"SkillPhysicalDamageConvertTo{t}", 40) for t in ("Fire", "Cold", "Lightning")]
    assert conversion.apply({"physical": (100, 100)}, rows)["physical"] == (1, 1)


def test_gain_reads_the_damage_before_the_same_step_converts_it():
    """Both steps: gain and conversion read the same damage. Non-skill gain reads what the skill step left."""
    got = read(("non_skill_base_all_damage_%_to_gain_as_fire", 20), ("non_skill_base_physical_damage_%_to_convert_to_cold", 50))
    assert out(got, physical=100) == {"physical": 50, "cold": 50, "fire": 20}
    own = read(own=[("active_skill_base_physical_damage_%_to_gain_as_fire", 20), ("active_skill_base_physical_damage_%_to_convert_to_cold", 50)])
    assert out(own, physical=100) == {"physical": 50, "cold": 50, "fire": 20}
    # the default engine lets the skill's gain read what the skill converted: the physical gain sees half
    assert conversion.apply({"physical": (100, 100)}, [("PhysicalDamageGainAsFire", 20), ("SkillPhysicalDamageConvertToCold", 50)])["fire"] == (10, 10)


def test_gain_from_a_type_reads_only_that_type_after_the_skill_step():
    got = read(("non_skill_base_cold_damage_%_to_gain_as_chaos", 50), ("non_skill_base_elemental_damage_%_to_gain_as_lightning", 10),
               own=[("active_skill_base_physical_damage_%_to_convert_to_cold", 100)])
    assert out(got, physical=100, fire=100) == {"cold": 100, "fire": 100, "chaos": 50, "lightning": 20}


def test_negative_percents():
    assert dm.scaled({"fire": -20, "cold": 50}) == ({"fire": 0, "cold": 50}, 50)
    got = read(("non_skill_base_all_damage_%_to_gain_as_fire", -20))
    assert out(got, physical=100) == {"physical": 100}  # a cell below 0 counts as 0


def test_gain_as_cold_instead():
    got = read(("all_damage_gained_as_cold_instead", 1), ("non_skill_base_all_damage_%_to_gain_as_fire", 20),
               ("non_skill_base_all_damage_%_to_gain_as_cold", 10), ("non_skill_base_physical_damage_%_to_convert_to_fire", 50))
    assert out(got, physical=100) == {"physical": 50, "fire": 50, "cold": 30}


def test_gain_as_cold_instead_moves_the_skills_own_gain_too():
    got = read(("all_damage_gained_as_cold_instead", 1), own=(("active_skill_all_damage_%_as_fire_if_heat_is_consumed", 20),),
               conditions=("for Skills consuming Heat",))
    assert out(got, physical=100) == {"physical": 100, "cold": 20}


def test_scaling_is_in_32_bit_floats():
    # 90 x 100 / 144 is exactly 62.5; the client's float product is just below it.
    assert dm.scaled({"fire": 90, "cold": 54}) == ({"fire": 62, "cold": 38}, 0)


def test_capped_and_counted_once():
    capped, once = "gain_%_of_damage_as_physical_per_20_life_cost_up_to_40_%", "damage_penetrates_x%_of_elemental_resistances_per_glory_skill_used_in_last_6_seconds"
    words = {s: dc.VOCAB[s][0].requires[0] for s in (capped, once)}
    for n, total in ((1, 15), (2, 30), (3, 40)):
        assert out(read((capped, 15), counts={words[capped]: n}), fire=100) == {"physical": total, "fire": 100}
    for n, total in ((0, 0), (1, 20), (3, 20)):
        assert read((once, 20), counts={words[once]: n}).pen.get("fire", 0) == total


def test_either_of_two_skill_kinds_counts_once():
    stat = "wolf_and_ice_fragment_non_skill_base_all_damage_%_to_convert_to_lightning"
    for tags in (("Wolf",), ("IceFragment",), ("Wolf", "IceFragment")):
        assert out(read((stat, 40), tags=tags), cold=100) == {"cold": 60, "lightning": 40}


def test_random_element_is_a_third_each():
    got = read(("non_skill_base_all_damage_%_to_gain_as_random_element", 30))
    assert out(got, physical=100) == {"physical": 100, "fire": 10, "cold": 10, "lightning": 10}
    assert dc.claims(lambda w: True, lambda w: False, lambda w: False)["non_skill_base_all_damage_%_to_gain_as_random_element"][0] == "partial"


def test_scopes():
    attacks, spells = ("non_skill_base_all_damage_%_to_gain_as_fire_with_attacks", 10), ("non_skill_base_all_damage_%_to_gain_as_cold_with_spells", 10)
    assert out(read(attacks, spells), physical=100) == {"physical": 100, "fire": 10}
    got = read(attacks, spells, hit=SPELL)
    assert out(got, physical=100) == {"physical": 100, "cold": 10} and got.unapplied[0][4] == "scope: needs Attack"
    mace = ("unique_mace_fire_damage_with_mace_skills_%_to_convert_to_cold", 100)
    assert read(mace).unapplied and out(read(mace, hit=dm.Hit(HIT.tags, "Mace", True, "Weapon 1")), fire=10) == {"cold": 10}
    assert dm.weapon_skill(["One Hand Mace", "Two Hand Mace"]) == "Mace" and dm.weapon_skill(["Two Hand Mace", "Warstaff"]) == ""
    wolf = ("wolf_and_ice_fragment_non_skill_base_all_damage_%_to_convert_to_lightning", 100)
    for tag in ("Wolf", "IceFragment"):
        assert out(read(wolf, hit=dm.Hit(frozenset({"Hit", tag}))), physical=5, lightning=5) == {"lightning": 10}


def test_conditions_counts_and_level():
    stat = ("non_skill_base_all_damage_%_to_gain_as_fire_while_shapeshifted", 10)
    assert read(stat).unapplied[0][4] == "requires while Shapeshifted"
    held = dm.Hit(HIT.tags, conditions=frozenset({"while Shapeshifted"}))
    got = read(stat, hit=held)
    assert out(got, physical=100)["fire"] == 10 and got.enabled[0][4] == ("while Shapeshifted",)
    charge = ("non_skill_cold_damage_%_to_gain_as_chaos_per_frenzy_charge", 4)
    assert read(charge).unapplied[0][4] == "count required"
    assert out(read(charge, hit=dm.Hit(HIT.tags, counts={"per Frenzy Charge": 3})), cold=100) == {"cold": 100, "chaos": 12}
    assert out(read(("non_skill_base_physical_damage_%_to_convert_to_chaos_per_level", 1)), physical=100) == {"physical": 50, "chaos": 50}
    capped = ("gain_%_of_damage_as_physical_per_20_life_cost_up_to_40_%", 15)
    assert out(read(capped, hit=dm.Hit(HIT.tags, counts={"per 20 Life cost, up to 40%": 9})), fire=100)["physical"] <= 40


def test_a_condition_is_recorded_only_when_the_scope_fits():
    stats = (("non_skill_base_all_damage_%_to_gain_as_fire_while_shapeshifted", 10), ("cold_penetration_%_vs_chilled_enemies", 10),
             ("spells_penetrates_elemental_resist_%_while_on_low_ward", 10), ("non_skill_base_physical_damage_%_to_convert_to_chaos_per_level", 1))
    with modifiers.record_requires() as asked:
        read(*stats)
    assert asked == {"while Shapeshifted", "against Chilled Enemies"}


def test_keystones_share_the_second_step():
    class Flags:
        flags = {"damage_75_to_fire", "fire_spell_fire_to_chaos"}
    got = read(own=[("active_skill_base_physical_damage_%_to_convert_to_cold", 100)], hit=SPELL)
    dm.keystones(got, Flags, {"Spell", "Fire"})
    assert out(got, physical=100, fire=10) == {"cold": 25, "fire": 75, "chaos": 10}


# ---------------------------------------------------------------- penetration and ignored resistances

def met(got, res, crit=False, kind="fire", enemy=None):
    seen = mitigation.for_hit(got.enemy(enemy or Enemy(resistances=((kind, res),))), crit)
    return 100 - mitigation.mitigate({kind: 100}, seen, RULES)[kind]


def test_penetration_adds_up_and_stops_at_zero():
    got = read(("base_reduce_enemy_fire_resistance_%", 10), ("reduce_enemy_elemental_resistance_%", 5), ("base_attack_damage_penetrates_elemental_resist_%", 5),
               ("base_reduce_enemy_cold_resistance_%", 50))
    assert met(got, 40) == 20 and met(got, 15) == 0 and met(got, -10) == -10
    assert met(got, 40, kind="chaos") == 40


def test_penetration_floor():
    got = read(("base_reduce_enemy_fire_resistance_%", 60), ("elemental_penetration_can_go_down_to_override", 1))
    assert met(got, 40) == -20 and met(got, 0) == -50 and met(got, -60) == -60


def test_weapon_penetration_needs_the_weapon_that_hits():
    stats = [("item:Weapon 1:m", "local_elemental_penetration_%", 20), ("item:Weapon 2:m", "local_fire_penetration_%", 7)]
    main, off = dm.read(stats, HIT), dm.read(stats, dm.Hit(HIT.tags, weapon=True, slot="Weapon 2"))
    assert met(main, 40) == 20 and met(off, 40) == 33
    assert met(dm.read(stats, SPELL), 40) == 40
    assert met(read(("reduce_enemy_chaos_resistance_with_weapons_%", 10)), 40, kind="chaos") == 30


def test_critical_and_other_hits_apart():
    got = read(("non_critical_strikes_penetrate_elemental_resistances_%", 10), ("critical_strikes_ignore_elemental_resistances", 1))
    assert met(got, 40) == 30 and met(got, 40, crit=True) == 0 and met(got, -30, crit=True) == 0
    keeps = read(("critical_strikes_ignore_positive_elemental_resistances", 1))
    assert met(keeps, 40, crit=True) == 0 and met(keeps, -30, crit=True) == -30 and met(keeps, 40) == 40


def test_order_of_the_rules():
    """Resisted by X first, then ignored, then penetrated."""
    fixed = ("hits_treat_enemy_fire_resistance_as_x%", 25)
    pen, ignore = ("base_reduce_enemy_fire_resistance_%", 30), ("hits_ignore_enemy_fire_resistance", 1)
    assert met(read(fixed, pen, ignore), 75) == 25
    assert met(read(pen, ignore), 75) == 0
    cannot = ("cannot_penetrate_or_ignore_elemental_resistances", 1)
    assert met(read(pen, ignore, cannot), 75) == 75 and met(read(fixed, pen, cannot), 75) == 25
    assert met(read(ignore, fixed, own=[(fixed[0], 20)]), 75) == 45  # the client sums the stat (0x2806430)
    chaos = ("hits_treat_enemy_chaos_resistance_as_x%", 20)
    assert met(read(chaos, own=[chaos]), 75, kind="chaos") == 40  # 0x2806fd0
    assert met(read((fixed[0], 25), own=[(fixed[0], -25)]), 75) == 75


def test_cannot_penetrate_alone_drops_the_penetration_of_other_sources():
    enemy = PenEnemy(resistances=(("fire", 60), ("chaos", 60)), penetration=(("chaos", 10), ("fire", 10)), crit_penetration=(("fire", 5),),
                     plain_penetration=(("fire", 7),))
    got = read(("cannot_penetrate_or_ignore_elemental_resistances", 1))
    assert met(got, 0, enemy=enemy) == met(got, 0, crit=True, enemy=enemy) == 60 and met(got, 0, kind="chaos", enemy=enemy) == 50
    ignored = debuffs.DebuffedEnemy(resistances=(("fire", 60),), resist_as=(("fire", 0),), unpenetrated=("fire",))
    assert met(got, 0, enemy=ignored) == 60 and met(got, 0, enemy=replace(ignored, resist_as=(("fire", 20),))) == 20


def test_ignoring_a_negative_resistance_lowers_the_damage():
    """Popup IgnoreResistances: the resistance changes the damage in no way. The stats that say "non-negative" or "positive" keep it."""
    assert met(read(("hits_ignore_enemy_fire_resistance", 1)), -30) == 0
    frozen = read(("hits_ignore_elemental_resistances_vs_frozen_enemies", 1), hit=replace(HIT, conditions=frozenset({"against Frozen Enemies"})))
    assert met(frozen, -30) == -30 and met(frozen, 30) == 0


def test_inverted_resistance():
    always = read(("treat_enemy_resistances_as_negated_on_elemental_damage_hit_%_chance", 100))
    assert met(always, 40) == -40 and met(always, -40) == 40 and met(always, 40, kind="chaos") == 40
    half = read(("treat_enemy_resistances_as_negated_on_elemental_damage_hit_%_chance", 50), ("base_reduce_enemy_fire_resistance_%", 20))
    assert met(half, 40) == F(-40 + 20, 2)


def test_one_chance_negates_the_three_elements_together():
    chance = "treat_enemy_resistances_as_negated_on_elemental_damage_hit_%_chance"
    got = read((chance, 30), own=[(chance, 20)]).enemy(Enemy(resistances=(("cold", 20), ("fire", 40))))
    assert got.negate_pct == 50 and [p for p, _ in got.negations()] == [F(1, 2), F(1, 2)]
    assert [s.negated for _, s in got.negations()] == [(), tuple(sorted(debuffs.ELEMENTS))]
    assert mitigation.mitigate({"fire": 100, "cold": 100}, got, RULES) == {"fire": 100, "cold": 100}
    asked = replace(got, negate_pct=None)  # the debuff score holds the state: a hit does not negate again
    assert read((chance, 100)).enemy(asked).negate_pct in (None, 0) and met(read((chance, 100)), 0, enemy=asked) == 40


def test_the_enemy_keeps_what_round_three_gave_it():
    enemy = PenEnemy(resistances=(("fire", 60),), penetration=(("fire", 10),), exposure=(("fire", 5),), taken_pct=F(10))
    got = read(("base_reduce_enemy_fire_resistance_%", 20)).enemy(enemy)
    assert dict(got.penetration) == {"fire": 30} and got.exposure == enemy.exposure
    assert mitigation.mitigate({"fire": 100}, got, RULES)["fire"] == F(100 - 25) * F(110, 100)
    assert read(("non_skill_base_all_damage_%_to_gain_as_fire", 1)).enemy(enemy) is enemy


def test_an_enemy_with_debuffs_keeps_its_state():
    broken = debuffs.DebuffedEnemy(resistances=(("fire", 50),), armour_steps=(0, 500), reduction=F(-15), type_taken=(("fire", 25),),
                                   penetration=(("fire", 5),), resist_as=(("cold", 20),), unpenetrated=("cold",), taken_pct=F(10))
    got = read(("base_reduce_enemy_fire_resistance_%", 15), ("hits_treat_enemy_cold_resistance_as_x%", 20)).enemy(broken)
    assert got == replace(broken, penetration=(("fire", 20),), resist_as=(("cold", 40),))
    assert mitigation.mitigate({"fire": 100}, got, RULES)["fire"] == 70 * F(135, 100)
    assert read(("non_skill_base_all_damage_%_to_gain_as_fire", 10)).enemy(broken) is broken

    @dataclass(frozen=True)
    class Other(PenEnemy):
        unknown: int = 0
    with pytest.raises(ValueError, match="unknown"):
        read(("base_reduce_enemy_fire_resistance_%", 15)).enemy(Other())


# ---------------------------------------------------------------- the engine

EXTRA = ((101, [("non_skill_base_all_damage_%_to_gain_as_fire", 20)]), (102, [("base_reduce_enemy_fire_resistance_%", 15)]),
         (103, [("non_skill_base_physical_damage_%_to_convert_to_cold", 50)]), (104, [("some_unknown_stat", 3), ("reduce_enemy_elemental_resistance_%", 5)]),
         *((105 + n, [("hits_treat_enemy_fire_resistance_as_x%", 20)]) for n in range(2)),
         *((107 + n, [("treat_enemy_resistances_as_negated_on_elemental_damage_hit_%_chance", 50)]) for n in range(2)),
         (109, [("hits_ignore_enemy_fire_resistance", 1)]), (110, [("cannot_penetrate_or_ignore_elemental_resistances", 1)]))
FIRE_ADDED = {"effect_id": "Added", "level": 1, "stats": [["non_skill_base_all_damage_%_to_gain_as_fire", 25]], "cost_pct": 120, "allowed": [],
              "excluded": ["Spell"], "mods": [{"stat": "x_final", "name": "Damage", "kind": "MORE", "value": -50, "types": ["cold", "lightning"],
                                               "tags": [], "requires": [], "part": None, "source": "text"}]}


def snap(*skills, supports=(), families=None):
    data = {"schema": dc.SCHEMA, "sources": {}, "skills": [{"effect_id": e, "level": lv, "part": p, "stats": [list(s) for s in st]}
                                                         for e, lv, p, st in skills], "supports": list(supports), "families": families or {}}
    return dc.load(data, content_hash(data))


def engine(snapshot=None, conv=None, attack=True, **kw):
    pas, gears = passive_snapshot(*NODES, *EXTRA), gear_snapshot()
    classes, _ = class_snapshot()
    classes = {**classes, "campaign_rewards": camp.SNAPSHOT, "campaign_rewards_sha256": content_hash(camp.SNAPSHOT)}
    eng = DamageReplay(*damage(attack), passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)),
                       conversions=conv or conversions2(), class_base=(classes, content_hash(classes)), **kw)
    if snapshot is not None:
        eng.enable_conversion(snapshot)
    return eng


def run(eng, **kw):
    req = HitRequest(0, "fire", 1, "t", character=("Ranger", 50), **{"items": (wear("Weapon 1", "bow1"),), **kw})
    return eng.run(Actor(1000), (Target("t", 10 ** 6),), [req], LIMIT)


def ranges(rep):
    assert rep.status == "modeled", rep.gaps
    return {k: hi for k, _, hi in rep.hits[0].breakdown.ranges}


def test_the_default_engine_is_unchanged():
    plain = run(engine(), nodes=(101, 102, 103))
    assert plain.rule == "typed-hit/6" and ranges(plain) == ranges(run(engine()))


def test_the_opt_in_reads_nodes_the_other_consumers_refuse():
    base = ranges(run(engine()))
    rep = run(engine(snap()), nodes=(101, 103, 104))
    phys = base["physical"]
    got = ranges(rep)
    assert rep.rule == "typed-hit/6+conv" and got["cold"] == phys / 2 == got["physical"]
    assert got["fire"] == base.get("fire", 0) + sum(base.values()) * F(1, 5)
    b = rep.hits[0].breakdown
    assert ("passive:101", "non_skill_base_all_damage_%_to_gain_as_fire", "GAIN", 20) in b.applied
    left = {(s, st) for s, st, *_ in b.refused} | {(s, x) for s, sts in b.partial for x in sts}
    assert ("passive:104", "some_unknown_stat") in left and not any(st in dc.VOCAB for _, st in left)


def test_round_three_does_not_apply_a_stat_twice():
    enemy = Enemy(resistances=(("fire", 50),))
    a = run(engine(snap()), nodes=(101, 102), enemy=enemy).hits[0].breakdown
    b = run(engine(snap(), round3=True), nodes=(101, 102), enemy=enemy).hits[0].breakdown
    assert a.after == b.after and len({x[:2] for x in b.applied}) == len(b.applied)
    assert dict(a.after)["fire"] == dict(a.before)["fire"] * F(65, 100)


def test_a_refused_skill_stat_is_settled():
    stats = [("blade_vortex_spectral_blades_gain_damage_%_as_chaos", 50), ("exploit_debuff_attack_damage_to_convert_to_magnitude_%", 30)]
    conv = conversions2(("fire", 1, 1, [("active_skill_base_physical_damage_%_to_convert_to_cold", 100)],
                         [(s, skill_conversions.refusal(s)) for s, _ in stats]))
    assert run(engine(conv=conv)).status == "unsupported"
    eng = engine(snap(("fire", 1, 1, [("active_skill_base_physical_damage_%_to_convert_to_cold", 100), stats[0]])), conv=conv)
    rep = run(eng)
    assert "physical" not in ranges(rep) and "chaos" not in ranges(rep)
    assert rep.hits[0].breakdown.unapplied[-1][4] == "requires for Spectral blades"
    assert dc.settle([("minion_x_convert", "minion modifier")]) == [("minion_x_convert", "minion modifier")]


def test_a_skill_without_a_row_falls_back_to_the_conversions_snapshot():
    conv = conversions2(("fire", 1, 1, [("active_skill_base_physical_damage_%_to_convert_to_cold", 50)], []))
    got = ranges(run(engine(snap(), conv=conv), nodes=(103,)))
    base = ranges(run(engine()))["physical"]
    assert got["physical"] == base / 4 and got["cold"] == base * F(3, 4)  # half in the skill step, half of the rest in the other


def test_rows_of_an_empowering_skill_join_the_second_step_once():
    """`HitRequest.extra_gain` (#329): the gain reads every type, the conversion what the skill's own conversion leaves, with either engine."""
    conv = conversions2(("fire", 1, 1, [("active_skill_base_physical_damage_%_to_convert_to_cold", 50)], []))
    base = ranges(run(engine()))["physical"]
    for eng in (engine(snap(), conv=conv), engine(conv=conv)):
        assert ranges(run(eng, extra_gain=(("DamageGainAsFire", 50),))) == {"physical": base / 2, "cold": base / 2, "fire": base / 2}
        assert ranges(run(eng, extra_gain=(("SkillPhysicalDamageConvertToFire", 100),))) == {"cold": base / 2, "fire": base / 2}


def test_a_support_only_these_stats_kept_out():
    base, eng = ranges(run(engine())), engine(snap(supports=[FIRE_ADDED]))
    rep = run(eng, supports=(("Added", 1),))
    assert ranges(rep)["fire"] == base.get("fire", 0) + sum(base.values()) * F(1, 4)
    assert run(engine(), supports=(("Added", 1),)).status == "unsupported"
    assert eng.has_support("Added", 1) and not engine().has_support("Added", 1)  # `score_dot` leaves it to the hit
    barred = engine(snap(supports=[{**FIRE_ADDED, "excluded": ["Attack"]}]))
    assert "does not support" in run(barred, supports=(("Added", 1),)).gaps[0]


def test_two_supports_of_a_category_are_refused():
    two = snap(supports=[FIRE_ADDED, {**FIRE_ADDED, "effect_id": "Second"}], families={"Fam": ["Added", "Second", "Catalog"]})
    assert run(engine(two), supports=(("Added", 1),)).status == "modeled"
    for other in ("Second", "Catalog"):  # "Catalog": whoever reads the other one
        assert "one support of the category Fam: " in run(engine(two), supports=(("Added", 1), (other, 1))).gaps[0]


# ---------------------------------------------------------------- with the enemy debuffs (#378)

RAW = json.loads((Path(__file__).resolve().parents[2] / "docs" / "evidence" / "enemy-debuffs" / "snapshot.json").read_text(encoding="utf-8"))
PEN_SUPPORT, WEAK = ("SupportFirePenetrationPlayerTwo", 1), Enemy(armour=1000, resistances=(("fire", 60),))


def both(nodes=(), supports=(), stats=(), enemy=WEAK, on=True):
    """`score_debuffs` of a fire hit (node 101) with the conversion model on."""
    from pob2opt.combat import incoming
    s = cs.ClientScorer(engine(snap() if on else None), damage(True)[0], None, {}, F(0))
    s.debuffs = debuff_catalog.load(RAW, content_hash(RAW))
    build = cs.Build(class_name="Ranger", level=50, skill="fire", skill_level=1, items=(wear("Weapon 1", "bow1"),), rewards=None,
                     nodes=(101, *nodes), supports=supports)
    profile = cs.EnemyProfile("bare", enemy, incoming.Hit((("physical", 10.0),), 100, hit_rate=1.0), 10.0)
    out = s.score_debuffs(build, profile, debuffs.Scenario("rare", tuple(("declared", *r) for r in stats)))
    assert out.status == "scored", out.reasons
    return out


def fire(resistance):
    return Enemy(armour=1000, resistances=(("fire", resistance),))


def test_penetration_works_with_a_costed_support_and_armour_break():
    broken = (("apply_X_armour_break_on_hit", 100),)
    assert both((102,), stats=broken).dps == both(enemy=fire(45), stats=broken).dps > both(stats=broken).dps > both().dps
    assert RAW["supports"][PEN_SUPPORT[0]]["stats"] == {"hits_ignore_enemy_fire_resistance": 1}
    got = both((102,), (PEN_SUPPORT,), broken)
    assert got.dps == both(enemy=fire(0), stats=broken).dps and got.cost["supports_pct"] == 120
    assert both((102, 110), (PEN_SUPPORT,)).dps == both().dps  # "cannot penetrate or ignore" also drops the support's


def test_a_stat_both_models_read_counts_once():
    assert both((105,)).dps == both(enemy=fire(20)).dps and both((105, 106)).dps == both(enemy=fire(40)).dps
    treated = (("hits_treat_enemy_fire_resistance_as_x%", 20),)
    assert both((105,), stats=treated).dps == both(enemy=fire(40)).dps
    assert both((109, 102)).dps == both(enemy=fire(0)).dps and both((109, 110)).dps == both().dps
    seen = [r[:2] for r in both((105, 106)).consumed + both((105, 106)).community.applied]
    assert sorted(seen) == sorted(set(seen))


def test_the_debuff_score_leaves_only_stats_this_model_reads():
    assert len(debuffs.HIT_RULES) == 5 and set(debuffs.HIT_RULES) <= set(dc.VOCAB)


def test_the_negation_is_one_state_of_the_debuffs():
    negated = both((107, 108))
    assert negated.dps == both(enemy=fire(-60)).dps
    half = both((107,), stats=(("apply_X_armour_break_on_hit", 100),))
    assert half.debuffs["negated_resistances"] == {"chance": 0.5}
    ends = [both(enemy=fire(r), stats=(("apply_X_armour_break_on_hit", 100),)).dps for r in (60, -60)]
    assert float(half.dps) == pytest.approx(float(sum(ends) / 2))


def test_the_damage_of_an_armour_break_meets_the_conversion_models_penetration():
    share = (("armour_break_fire_damage_%_dealt_as_armour_break", 10),)
    a, b = both(stats=share), both((102,), stats=share)
    assert b.debuffs["armour_break"]["uptime"] > a.debuffs["armour_break"]["uptime"] > 0


def test_score_counts_the_stats_once():
    eng, costs = engine(snap()), damage(True)[0]
    build = cs.Build(class_name="Ranger", level=50, skill="fire", skill_level=1, items=(wear("Weapon 1", "bow1"),), rewards=None, nodes=(101, 104))
    from pob2opt.combat import incoming
    enemy = cs.EnemyProfile("bare", Enemy(), incoming.Hit((("physical", 10.0),), 100, hit_rate=1.0), 10.0)
    got = cs.ClientScorer(eng, costs, None, {}, F(0)).score(build, enemy)
    old = cs.ClientScorer(engine(), costs, None, {}, F(0)).score(build, enemy)
    assert got.status == old.status == "scored", (got.reasons, old.reasons)
    assert got.dps > old.dps and got.coverage > old.coverage and got.rule.endswith("+conversion")
    seen = [(x[0], x[1]) for x in got.applied + got.unapplied + got.refused]
    assert len(seen) == len(set(seen)) and ("passive:104", "some_unknown_stat") in seen


# ---------------------------------------------------------------- vocabulary and snapshot

def test_the_snapshot_is_pinned():
    data = {"schema": dc.SCHEMA, "sources": {}, "skills": [{"effect_id": "a", "level": 1, "part": 1, "stats": [["base_reduce_enemy_fire_resistance_%", 5]]}],
            "supports": [], "families": {"F": ["a", "b"]}}
    assert dc.load(data, content_hash(data)).families == {"F": ("a", "b")}
    assert dc.load(data, content_hash(data)).skills["a", 1, 1] == (("base_reduce_enemy_fire_resistance_%", 5),)
    bad = copy.deepcopy(data)
    bad["skills"][0]["stats"] = [["life", 5]]
    for snapshot, digest in ((data, "0" * 64), (bad, content_hash(bad))):
        with pytest.raises(ValueError):
            dc.load(snapshot, digest)


def test_claims_follow_the_conditions():
    got = dc.claims(lambda w: w != "per Rage", lambda w: w == "for Empowered Attacks", lambda w: w == "while on Low Mana")
    assert got["non_skill_base_all_damage_%_to_gain_as_fire"][0] == "modeled"
    assert got["non_skill_physical_damage_%_to_gain_as_fire_per_rage"][0] == "conditional"
    assert got["non_skill_base_all_damage_%_to_gain_as_cold_with_empowered_attacks"][0] == "modeled_declared"
    assert got["lightning_penetration_%_while_on_low_mana"][0] == "partial"
    assert got["unique_sword_physical_damage_with_sword_skills_%_to_convert_to_chaos"][0] == "partial"
    assert set(got) == set(dc.VOCAB) | set(dc.TAKEN_AS)
    assert dc.PRESENCE_ONLY | dc.TEXT_ONLY <= set(dc.VOCAB) and not dc.PRESENCE_ONLY & dc.TEXT_ONLY
    every = dc.claims(lambda w: True, lambda w: False, lambda w: False)
    for stat, (status, _, reason) in every.items():  # a rule read off the text says so
        assert status != "modeled" or (reason == dc.FROM_TEXT) == (stat in dc.PRESENCE_ONLY | dc.TEXT_ONLY), stat


def test_the_stats_of_socketed_cores_reach_the_hit():
    from pob2opt.catalog import socketables
    raw = json.loads((Path(__file__).resolve().parents[1] / "socketables_subset.json").read_text(encoding="utf-8"))
    core, bow = "Metadata/Items/SoulCores/RuneFire", "Metadata/Items/Weapons/TwoHandWeapons/Bows/FourBow1"
    raw["cores"][core]["rows"] = [{"category": "Martial Weapon", "stats": [["local_elemental_penetration_%", 25]],
                                   "bonded": [["base_reduce_enemy_lightning_resistance_%", 10]]}]
    raw["bases"]["bow1"] = raw["bases"][bow]
    eng = engine(snap())
    eng._gear.socketables = socketables.load(raw, content_hash(raw))
    worn = {**wear("Weapon 1", "bow1"), "soul_cores": [core]}
    hit = run(eng, nodes=(101,), items=(worn,), enemy=WEAK).hits[0].breakdown
    source = f"item:Weapon 1:socket0:{core}"
    assert (source, "local_elemental_penetration_%", "PEN", 25) in hit.applied
    assert not any(r[0].startswith(source) for r in hit.refused)
    assert not any("lightning" in r[1] for r in hit.applied)  # Bonded: no node unlocks it


def test_every_role_has_a_consumer():
    for stat, leaves in dc.VOCAB.items():
        for leaf in leaves:
            hit = dm.Hit(frozenset(leaf.tags), leaf.weapon_skill[0] if leaf.weapon_skill else "", True, "Weapon 1", 50, frozenset(leaf.requires),
                         {w: 100 for w in leaf.requires if modifiers.is_counted(w)})
            got = dm.read([("item:Weapon 1:m", stat, 10)], hit)
            assert got.applied, stat
            enemy = Enemy(resistances=tuple((t, 40) for t in ("fire", "cold", "lightning", "chaos")))
            if leaf.role in ("convert", "gain", "gain_random", "physical_form"):
                assert got.ranges({t: (100, 100) for t in dm.TYPES}) != {t: (100, 100) for t in dm.TYPES}, stat
            elif leaf.role not in ("instead_cold", "no_pen", "floor"):
                assert got.enemy(enemy) != enemy, stat


def test_damage_taken_as_reaches_the_survival_model():
    """The claimed stat ids, by the row name their text gives, move that share of the damage taken."""
    from pob2opt.combat import defence_taken
    for stat in dc.TAKEN_AS:
        src, dst = stat.split("_hit_and_dot_damage_%_taken_as_")
        row = {"name": f"text:percent:{src}_damage_taken_as_{dst}_damage", "kind": "PERCENT", "value": 20, "source": "passive:1", "stat": stat,
               "requires": (), "tags_required": (), "tags_excluded": (), "keywords_required": ()}
        assert defence_taken.split([row]).mitigation.shift == {src: {dst: 20}}
