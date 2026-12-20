"""Coverage round 3 (opt-in): gain-as, skill level, attribute choice, maximum resistance override, armour on elemental."""
from functools import partial

import pytest

from client_constants_fixture import RULES
from pob2opt.catalog import client_stats
from pob2opt.combat import incoming, round3

taken = partial(incoming.taken_per_hit, rules=RULES)


def row(name, kind, value, source="item:Body Armour:m", **extra):
    return {"source": source, "stat": "s", "name": name, "kind": kind, "value": value, "damage_types": None,
            "tags_required": (), "keywords_required": (), "requires": (), "unapplied": f"no consumer for {name}", **extra}


def test_gain_as_applies_to_attacks_only():
    gain = row("DamageGainAsLightning", "EXTRA", 10, keywords_required=("Attack",))
    hit = round3.take([gain], {"Hit", "Attack", "Melee"}, True)
    assert hit.gain == [("DamageGainAsLightning", 10)] and hit.rest == [] and len(hit.applied) == 1
    spell = round3.take([gain], {"Hit", "Spell"}, False)
    assert spell.gain == [] and spell.unapplied[0][4] == "scope: needs Attack"


def test_gain_as_condition_and_other_rows_pass_through():
    cond = row("DamageGainAsFire", "EXTRA", 5, requires=("while moving",))
    other = row("Life", "BASE", 3)
    got = round3.take([cond, other], {"Hit", "Attack"}, True)
    assert got.rest == [other] and got.unapplied[0][4].startswith("requires")
    assert round3.take([cond], {"Hit", "Attack"}, True, frozenset({"while moving"})).gain == [("DamageGainAsFire", 5)]


def test_skill_level_needs_the_tag():
    lvl = row("SkillLevel", "BASE", 2, tags_required=("Melee",))
    assert round3.take([lvl], {"Hit", "Attack", "Melee"}, True).level == 2
    miss = round3.take([lvl], {"Hit", "Spell"}, False)
    assert miss.level == 0 and miss.unapplied


def test_attribute_choice():
    node = row("AnyAttribute", "BASE", 5, source="passive:12")
    out = round3.take([node], {"Hit"}, True, choices=((12, "Dex"),))
    assert out.rest[0]["name"] == "Dex" and "unapplied" not in out.rest[0]
    none = round3.take([node], {"Hit"}, True)
    assert none.rest == [] and none.unapplied[0][4] == round3.NEEDS_CHOICE
    with pytest.raises(ValueError):
        round3.take([node], {"Hit"}, True, choices=((12, "Luck"),))
    with pytest.raises(ValueError):
        round3.choices_dict(((1, "Str"), (1, "Dex")))


def test_max_resistance_override_and_armour_rows():
    rows = [row("FireResistMax", "OVERRIDE", 80), row("ArmourAppliesToElemental", "PERCENT", 20),
            row("ArmourAppliesToElemental", "PERCENT", 30), row("Life", "BASE", 1)]
    got = round3.defence_rows(rows)
    assert got.max_resist == {"FireResistMax": 80} and got.armour_elemental == 50 and len(got.rest) == 1
    with pytest.raises(ValueError):
        round3.defence_rows([row("FireResistMax", "OVERRIDE", 80), row("FireResistMax", "OVERRIDE", 75)])
    held = round3.defence_rows([row("FireResistMax", "OVERRIDE", 80, requires=("while moving",))])
    assert held.max_resist == {} and held.ignored


def test_armour_on_elemental_damage():
    hit = incoming.Hit((("fire", 1000.0), ("physical", 0.0)), 1000)
    plain = taken(incoming.Defences(1000, armour=2000), hit).taken["fire"]
    armoured = taken(incoming.Defences(1000, armour=2000, armour_elemental=50), hit).taken["fire"]
    assert plain == 1000 and armoured < plain
    assert armoured == pytest.approx(1000 * (1 - incoming.armour_reduction(1000, 1000) / 100))
    chaos = incoming.Hit((("chaos", 1000.0),), 1000)
    assert taken(incoming.Defences(1000, armour=2000, armour_elemental=100), chaos).taken["chaos"] == 1000
    with pytest.raises(ValueError):
        incoming.Defences(1, armour_elemental=101)
    with pytest.raises(ValueError):
        incoming.max_hit(incoming.Defences(1000, armour=2000, armour_elemental=50), "fire", rules=RULES)


def test_lexicon_v2_is_opt_in():
    v1, v2 = client_stats.lexicon(1), client_stats.lexicon(2)
    assert "melee attack speed" not in v1["subjects"] and "melee attack speed" in v2["subjects"]
    assert "stat_rows" not in v1 and client_stats.lexicon(1) is v1
    entry = {"stats": ["override_maximum_damage_resistance_%"],
             "variants": [{"text": "Your Maximum Resistances are {0}%", "conds": [(None, None, None)], "modes": [], "handlers": []}]}
    row_ = {"IsLocal": False, "IsWeaponLocal": False, "Semantic": 1}
    assert client_stats.derive(entry["stats"][0], row_, entry)["templates"] is None
    got = client_stats.derive(entry["stats"][0], row_, entry, v2)
    assert [t["name"] for t in got["templates"]] == ["FireResistMax", "ColdResistMax", "LightningResistMax", "ChaosResistMax"]
    entry["variants"][0]["text"] = "Your Maximum Resistances are changed {0}%"
    assert client_stats.derive(entry["stats"][0], row_, entry, v2)["templates"] is None
    with pytest.raises(ValueError):
        client_stats.lexicon(4)


def test_penetration_rows_build_the_enemy():
    from pob2opt.combat.mitigation import Enemy
    fire = row("FirePenetration", "PENETRATE", 25)
    ele = row("ElementalPenetration", "PENETRATE", 10)
    got = round3.take([fire, ele], {"Hit", "Spell"}, False)
    assert got.pen == {"fire": 35, "cold": 10, "lightning": 10} and len(got.applied) == 2 and got.rest == []
    enemy = got.enemy(Enemy(0, (("fire", 40),)))
    assert isinstance(enemy, Enemy) and dict(enemy.penetration)["fire"] == 35
    assert round3.take([], {"Hit"}, False).enemy(Enemy()) == Enemy()
    cond = row("ColdPenetration", "PENETRATE", 5, requires=("against Chilled Enemies",))
    assert round3.take([cond], {"Hit"}, False).pen == {}


def test_penetration_in_mitigation():
    from fractions import Fraction
    from pob2opt.combat.mitigation import mitigate
    base = round3.take([row("FirePenetration", "PENETRATE", 25)], {"Hit"}, False)
    enemy = base.enemy(round3.Enemy(0, (("fire", 40), ("cold", 40))))
    out = mitigate({"fire": Fraction(100), "cold": Fraction(100)}, enemy, RULES)
    assert out == {"fire": Fraction(85), "cold": Fraction(60)}
    # never below zero, unless the floor row lowers it; negative resistance is not penetrated
    over = round3.take([row("FirePenetration", "PENETRATE", 60)], {"Hit"}, False).enemy(round3.Enemy(0, (("fire", 40),)))
    assert mitigate({"fire": Fraction(100)}, over, RULES) == {"fire": Fraction(100)}
    floor = round3.take([row("FirePenetration", "PENETRATE", 60), row("PenetrationFloorElemental", "OVERRIDE", -50)], {"Hit"}, False)
    assert mitigate({"fire": Fraction(100)}, floor.enemy(round3.Enemy(0, (("fire", 40),))), RULES) == {"fire": Fraction(120)}
    neg = round3.take([row("FirePenetration", "PENETRATE", 10)], {"Hit"}, False).enemy(round3.Enemy(0, (("fire", -30),)))
    assert mitigate({"fire": Fraction(100)}, neg, RULES) == {"fire": Fraction(130)}
    higher = round3.take([row("FirePenetration", "PENETRATE", -20)], {"Hit"}, False).enemy(round3.Enemy(0, (("fire", 40),)))
    assert mitigate({"fire": Fraction(100)}, higher, RULES) == {"fire": Fraction(40)}


def test_penetration_stat_rows_need_the_exact_client_text():
    lex = client_stats.lexicon(2)
    stat = "base_reduce_enemy_fire_resistance_%"
    texts = ["Damage Penetrates {0}% Fire Resistance", "Your Hits treat Fire Resistance as {0}% higher than actual value"]
    entry = {"stats": [stat], "variants": [{"text": t, "conds": [c], "modes": [], "handlers": h} for t, c, h in zip(texts, ((1, None, None), (None, -1, None)), ({}, {"negate": [1]}))]}
    r_ = {"IsLocal": False, "IsWeaponLocal": False, "Semantic": 1}
    assert client_stats.derive(stat, r_, entry)["templates"] is None
    got = client_stats.derive(stat, r_, entry, lex)
    assert [t["name"] for t in got["templates"]] == ["FirePenetration"]
    entry["variants"][1]["text"] = "changed"
    assert client_stats.derive(stat, r_, entry, lex)["templates"] is None


def test_negative_penetration_only_raises_resistance_within_the_cap():
    from fractions import Fraction
    from pob2opt.combat.mitigation import mitigate
    higher = round3.take([row("FirePenetration", "PENETRATE", -20)], {"Hit"}, False)
    assert mitigate({"fire": Fraction(100)}, higher.enemy(round3.Enemy(0, (("fire", -30),))), RULES) == {"fire": Fraction(110)}
    capped = mitigate({"fire": Fraction(100)}, higher.enemy(round3.Enemy(0, (("fire", 70),))), RULES)
    assert capped == {"fire": Fraction(100 - RULES.monster_max_resist)}


def test_fully_broken_armour_state_scales_with_the_effect_rows():
    from fractions import Fraction
    from pob2opt.combat.mitigation import mitigate
    effect = row("SunderedArmourEffect", "INC", 40)
    without = round3.take([effect], {"Hit"}, True)
    assert without.unapplied[0][4] == round3.NEEDS_STATE and not without.sundered
    got = round3.take([effect], {"Hit"}, True, states=(round3.FULLY_BROKEN,))
    assert got.sundered and got.effect == {round3.FULLY_BROKEN: 40} and len(got.applied) == 1
    enemy = got.enemy(round3.Enemy(), BASE)
    assert enemy.physical_taken_pct == Fraction(35)
    assert mitigate({"physical": Fraction(100)}, enemy, RULES) == {"physical": Fraction(135)}
    with pytest.raises(ValueError):
        got.enemy(round3.Enemy(), None)
    with pytest.raises(ValueError):
        round3.take([], {"Hit"}, True, states=("Exposed",))


BASE = {"fully_broken_armour_physical_taken_pct": 25, "withered_max_stacks": 10}


def test_enemy_state_inputs_are_checked():
    ok = round3.check_states((round3.FULLY_BROKEN, ("Exposure", (("fire", 20), ("cold", 10))), ("Intimidated", 10), ("Withered", 5, 4)))
    assert ok["Exposure"] == (("cold", 10), ("fire", 20)) and ok["Withered"] == (5, 4) and ok["Intimidated"] == 10
    assert round3.check_states((("Withered", 5),))["Withered"] == (5, 5)  # the client's 5% per stack (KeywordPopups Withered)
    for bad in (("Exposure", ()), ("Exposure", (("chaos", 5),)), ("Exposure", (("fire", -1),)), ("Intimidated", 1.5), ("Withered",),
                ("Intimidated", 5, 5), (round3.FULLY_BROKEN, 1), "Intimidated", ("Frozen", 1),
                (("Intimidated", 5), ("Intimidated", 6))):
        with pytest.raises(ValueError):
            round3.check_states((bad,) if not (isinstance(bad, tuple) and isinstance(bad[0], tuple)) else bad)


def test_state_effect_rows_scale_the_given_magnitude_and_need_the_state():
    from fractions import Fraction
    from pob2opt.combat.mitigation import mitigate
    rows = [row("ExposureEffect", "INC", 50), row("IntimidateEffect", "INC", 100), row("WitheredEffect", "INC", 50)]
    bare = round3.take(rows, {"Hit"}, True)
    assert [u[4] for u in bare.unapplied] == [round3.NEEDS_STATE] * 3 and not bare.applied
    states = (("Exposure", (("fire", 20),)), ("Intimidated", 10), ("Withered", 5, 4))
    got = round3.take(rows, {"Hit"}, True, states=states)
    assert len(got.applied) == 3 and got.effect == {"Exposure": 50, "Intimidated": 100, "Withered": 50}
    enemy = got.enemy(round3.Enemy(0, (("fire", 40), ("chaos", 0))), BASE)
    assert dict(enemy.exposure) == {"fire": 30} and enemy.taken_pct == 20 and enemy.chaos_taken_pct == 30
    out = mitigate({"fire": Fraction(100), "chaos": Fraction(100), "physical": Fraction(100)}, enemy, RULES)
    assert out["fire"] == Fraction(100) * Fraction(100 - 10, 100) * Fraction(120, 100)
    assert out["chaos"] == Fraction(100) * Fraction(150, 100)
    assert out["physical"] == Fraction(120)
    with pytest.raises(ValueError):
        round3.take([], {"Hit"}, True, states=(("Withered", 11, 1),)).enemy(round3.Enemy(), BASE)
    with pytest.raises(ValueError):
        round3.take([], {"Hit"}, True, states=(("Withered", 1, 1),)).enemy(round3.Enemy(), None)


def test_exposure_comes_before_penetration_and_the_cap():
    from fractions import Fraction
    from pob2opt.combat.mitigation import mitigate
    state = round3.take([row("FirePenetration", "PENETRATE", 25)], {"Hit"}, False, states=(("Exposure", (("fire", 20),)),))
    enemy = state.enemy(round3.Enemy(0, (("fire", 40),)))
    assert mitigate({"fire": Fraction(100)}, enemy, RULES) == {"fire": Fraction(100)}  # 40 - 20 = 20, penetration 25 stops at 0
    low = round3.take([], {"Hit"}, False, states=(("Exposure", (("fire", 300),)),)).enemy(round3.Enemy(0, (("fire", 40),)))
    assert mitigate({"fire": Fraction(100)}, low, RULES) == {"fire": Fraction(300)}  # the floor is -200


def _engine(mods, nodes=(), round3=True, **kw):
    import client_constants_fixture as cc
    from pob2opt.catalog import gear
    from pob2opt.domain.identity import content_hash
    from hand_stat_text import entry, stat_text
    from hit4_fixtures import gear_snapshot
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).parent))
    from test_typed_hit6 import engine
    snap = gear_snapshot()
    snap = {**snap, "mods": snap["mods"] + [{"id": k, "level": 1, "granted": False, "stats": [[s, [v, v]]]} for k, (s, v, *_t) in mods.items()]}
    extra = {s: entry(s, *t[2]) for _k, t in mods.items() for s in [t[0]]}
    gears = {**snap, "schema": gear.SCHEMA2, "stat_text": stat_text({s for m in snap["mods"] for s, _ in m["stats"]}, extra)}
    eng = engine(gears=gears, constants=(cc.SNAPSHOT, cc.HASH), round3=round3, **kw)
    eng._tags["fire"] = frozenset({"Attack", "Hit", "Melee"})
    return eng


def _run(eng, mod, enemy=None, value=1, **req):
    from pob2opt.combat.damage_replay import HitRequest
    from pob2opt.combat.encounter import Actor, Target
    from damage_fixtures import LIMIT
    from hit4_fixtures import wear
    items = (wear("Weapon 1", "bow1", (mod, [value])),) if mod else (wear("Weapon 1", "bow1"),)
    kw = {**req, **({} if enemy is None else {"enemy": enemy})}
    return eng.run(Actor(30), (Target("t", 10 ** 6),), [HitRequest(0, "fire", 1, "t", accuracy=700, items=items, **kw)], LIMIT,
                   weapon_id="bow1")


def test_gem_level_missing_from_the_snapshots_refuses_the_hit():
    eng = _engine({"MeleeLvl": ("melee_skill_gem_level_+", 1, ["{0:+d} to Level of all [Melee|Melee] Skills"])})
    out = _run(eng, "MeleeLvl")
    assert out.status == "unsupported" and "unresolved primary stat level" in out.gaps[0]
    assert out.rule.endswith("+r3")


def test_penetration_with_a_request_enemy_that_is_not_an_enemy_is_a_clean_refusal():
    texts = ["Damage Penetrates {0}% Fire Resistance", "Your Hits treat Fire Resistance as {0}% higher than actual value"]
    eng = _engine({"Pen": ("base_reduce_enemy_fire_resistance_%", 10, texts)})
    out = _run(eng, "Pen", enemy=object(), value=10)
    assert out.status == "unsupported" and "need an Enemy" in out.gaps[0]


def _states_snapshot(**changes):
    from pob2opt.catalog import enemy_states
    from pob2opt.domain.identity import content_hash
    snap = {"schema": enemy_states.SCHEMA, "sources": {}, "constants": {"fully_broken_armour_physical_taken_pct": 25, "withered_max_stacks": 10}}
    snap = {**snap, **changes}
    return snap, content_hash(snap)


def test_a_stale_or_edited_enemy_states_snapshot_is_refused():
    from pob2opt.catalog import enemy_states
    snap, digest = _states_snapshot()
    assert enemy_states.load(snap, digest)["withered_max_stacks"] == 10
    with pytest.raises(ValueError):
        enemy_states.load(snap, "0" * 64)  # stale: not the pinned hash
    edited = {**snap, "constants": {**snap["constants"], "fully_broken_armour_physical_taken_pct": 50}}
    with pytest.raises(ValueError):
        enemy_states.load(edited, digest)  # hand-edited
    for bad in ({"constants": {"withered_max_stacks": 10}}, {"constants": {**snap["constants"], "withered_max_stacks": "10"}},
                {"schema": "other"}):
        other, other_digest = _states_snapshot(**bad)
        with pytest.raises(ValueError):
            enemy_states.load(other, other_digest)


def test_states_need_round3_in_the_engine_the_request_and_the_scorer_hash():
    from pob2opt.combat.damage_replay import DamageReplay
    from pob2opt.evaluation import client_score
    snap = _states_snapshot()
    with pytest.raises(ValueError):
        _engine({}, round3=False, enemy_states=snap)
    out = _run(_engine({}, round3=False), None, enemy_states=(round3.FULLY_BROKEN,))
    assert out.status == "unsupported" and "round3" in out.gaps[0]
    with pytest.raises(ValueError, match="needs round3"):
        client_score.from_client(None, None, {"enemy_states": "0" * 64})
    assert DamageReplay  # the gate is in the constructor and the request, tested above


def test_no_state_gives_the_same_result_with_and_without_round3():
    plain = _run(_engine({}, round3=False), None)
    on = _run(_engine({}, round3=True), None)
    empty = _run(_engine({}, round3=True), None, enemy_states=())
    assert plain.status == on.status == empty.status == "modeled"
    assert plain.hits[0].breakdown == on.hits[0].breakdown == empty.hits[0].breakdown
    assert plain.result == on.result == empty.result
    assert on.rule == plain.rule + round3.SUFFIX and empty.rule == on.rule


def test_cold_exposure_leaves_a_fire_hit_untouched():
    from fractions import Fraction
    from pob2opt.combat.mitigation import mitigate
    enemy = round3.Enemy(0, (("fire", 40), ("cold", 40)))
    cold = round3.take([], {"Hit"}, False, states=(("Exposure", (("cold", 20),)),)).enemy(enemy)
    plain = mitigate({"fire": Fraction(100), "cold": Fraction(100)}, enemy, RULES)
    got = mitigate({"fire": Fraction(100), "cold": Fraction(100)}, cold, RULES)
    assert got["fire"] == plain["fire"] and got["cold"] == Fraction(80)


def test_withered_reports_the_fire_line_it_does_not_apply():
    got = round3.take([], {"Hit"}, False, states=(("Withered", 5, 4),))
    assert [(u[0], u[1], u[3]) for u in got.unapplied] == [("enemy_state:Withered", "FireDamageTakenFromHits", 20)]
    assert got.unapplied[0][4] == round3.WITHERED_FIRE
    assert round3.take([], {"Hit"}, False, states=(("Intimidated", 10),)).unapplied == []
    snap = _states_snapshot()
    out = _run(_engine({}, enemy_states=snap), None, enemy_states=(("Withered", 5, 4),))
    assert out.status == "modeled"
    assert any(u[1] == "FireDamageTakenFromHits" for u in out.hits[0].breakdown.unapplied)


def test_a_reduced_effect_below_minus_100_cannot_make_a_magnitude_negative():
    rows = [row("IntimidateEffect", "INC", -150), row("ExposureEffect", "INC", -300)]
    got = round3.take(rows, {"Hit"}, True, states=(("Intimidated", 10), ("Exposure", (("fire", 20),))))
    enemy = got.enemy(round3.Enemy(0, (("fire", 40),)))
    assert enemy.taken_pct == 0 and dict(enemy.exposure) == {"fire": 0}


def test_crit_penetration_applies_to_the_crit_part_only():
    from fractions import Fraction
    from pob2opt.combat import typed_hit
    from pob2opt.combat.mitigation import mitigate
    crit_row = row("CritElementalPenetration", "PENETRATE", 10, requires=("while affected by Zealotry",))
    # the caller's condition: without it the row stays unapplied
    assert round3.take([crit_row], {"Hit", "Spell"}, False).crit_pen == {}
    got = round3.take([crit_row, row("FirePenetration", "PENETRATE", 5)], {"Hit", "Spell"}, False, frozenset({"while affected by Zealotry"}))
    assert got.crit_pen == {"fire": 10, "cold": 10, "lightning": 10} and got.pen == {"fire": 5} and got.rest == []
    enemy = got.enemy(round3.Enemy(0, (("fire", 40),)))
    # a non-crit hit meets 35% fire resistance, a crit hit 25%; the expected hit weighs them by the crit chance
    assert mitigate({"fire": Fraction(100)}, enemy, RULES) == {"fire": Fraction(65)}
    crit = typed_hit.CritInput(100, Fraction(50), Fraction(2))
    before, after, effective = typed_hit.expected({"fire": Fraction(100)}, enemy, crit, RULES)
    assert effective == 50 and after["fire"] == Fraction(1, 2) * 65 + Fraction(1, 2) * 150
    # no crit: the non-crit hit only
    never = typed_hit.CritInput(100, Fraction(0), Fraction(2))
    assert typed_hit.expected({"fire": Fraction(100)}, enemy, never, RULES)[1]["fire"] == 65


def test_non_crit_penetration_and_floor():
    from fractions import Fraction
    from pob2opt.combat import typed_hit
    plain = round3.take([row("NonCritElementalPenetration", "PENETRATE", 20)], {"Hit"}, False)
    assert plain.plain_pen["cold"] == 20 and plain.crit_pen == {}
    enemy = plain.enemy(round3.Enemy(0, (("cold", 30),)))
    crit = typed_hit.CritInput(100, Fraction(25), Fraction(3))
    _, after, _ = typed_hit.expected({"cold": Fraction(100)}, enemy, crit, RULES)
    # non-crit (75%): 30 - 20 = 10% resistance; crit (25%): 300 damage at 30%
    assert after["cold"] == Fraction(3, 4) * 90 + Fraction(1, 4) * 210


def test_hit_penetration_stat_rows_read_the_client_text():
    lex = client_stats.lexicon(2)
    stat = "critical_strikes_penetrates_%_elemental_resistances_while_affected_by_zealotry"
    text = "[Critical|Critical Hits] Penetrate {0}% of Enemy Elemental Resistances while affected by Zealotry"
    entry = {"stats": [stat], "variants": [{"text": text, "conds": [(None, None, None)], "modes": [], "handlers": {}}]}
    r_ = {"IsLocal": False, "IsWeaponLocal": False, "Semantic": 1}
    assert client_stats.derive(stat, r_, entry)["templates"] is None  # version 1 does not read it
    got = client_stats.derive(stat, r_, entry, lex)
    assert [t["name"] for t in got["templates"]] == ["CritElementalPenetration"] and got["requires"] == ("while affected by Zealotry",)
    entry["variants"][0]["text"] = text.replace("Zealotry", "Wrath")
    assert client_stats.derive(stat, r_, entry, lex)["templates"] is None


def test_intimidated_removes_enemy_damage_dealt():
    assert round3.take([], {"Hit"}, False).intimidated_pct == 0
    assert round3.take([], {"Hit"}, False, states=(("Intimidated", 10),)).intimidated_pct == 10
    effect = row("IntimidateEffect", "INC", 50)
    got = round3.take([effect], {"Hit"}, False, states=(("Intimidated", 10),))
    assert got.intimidated_pct == 15 and got.enemy(round3.Enemy()).taken_pct == 15
    # a very large effect cannot remove more than all of the damage
    big = round3.take([row("IntimidateEffect", "INC", 5000)], {"Hit"}, False, states=(("Intimidated", 10),))
    assert big.intimidated_pct == 100
    assert round3.take([effect], {"Hit"}, False).intimidated_pct == 0


def test_reduced_enemy_damage_in_survival():
    pools = incoming.Defences(1000, resistances=(("fire", 40),))
    hit = incoming.Hit((("fire", 100.0), ("physical", 50.0)), 100)
    less = incoming.Hit(hit.damage, 100, reduced_pct=10)
    full, cut = taken(pools, hit), taken(pools, less)
    assert cut.taken["fire"] == pytest.approx(full.taken["fire"] * 0.9) and cut.expected == pytest.approx(full.expected * 0.9)
    a = incoming.survival(pools, incoming.Hit(hit.damage, 100, hit_rate=1.0), 10, rules=RULES)
    b = incoming.survival(pools, incoming.Hit(hit.damage, 100, hit_rate=1.0, reduced_pct=10), 10, rules=RULES)
    # hits to die rise, and EHP counts in the declared hit: it rises by 1 / 0.9
    assert b.hits > a.hits and b.ehp == pytest.approx(a.ehp / 0.9, rel=0.02)
    for bad in (-1, 101):
        with pytest.raises(ValueError):
            incoming.Hit(hit.damage, 100, reduced_pct=bad)
