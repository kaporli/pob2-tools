"""Armour Break, Exposure, Intimidate, Blind, Maim and the other debuffs of the enemy (#378, opt-in): the snapshot, the model and
`ClientScorer.score_debuffs`. The snapshot is the committed one of docs/evidence/enemy-debuffs (Steam build 27491293); the scorer runs on
the synthetic engine of test_client_score."""
import json
import math
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(Path(__file__).resolve().parent)]
from client_constants_fixture import RULES  # noqa: E402
from test_client_score import attack_engine, build, profile, v3_entry  # noqa: E402

from pob2opt.catalog import debuffs as catalog  # noqa: E402
from pob2opt.combat import buffs, debuffs as model, uptime  # noqa: E402
from pob2opt.combat.mitigation import Enemy, mitigate  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

RAW = json.loads((ROOT / "docs" / "evidence" / "enemy-debuffs" / "snapshot.json").read_text(encoding="utf-8"))
SNAP = catalog.load(RAW, content_hash(RAW))
TYPES = ("fire", "cold", "lightning", "chaos")
ALL_TYPES = v3_entry("SupAll", *((f"{side}_added_{t}_damage", "AddedDamage", "BASE", v, (t,), (), (), side)
                                 for t in TYPES for side, v in (("minimum", 20), ("maximum", 30))))
WORDED = v3_entry("SupWorded", ("damage_+%_against_enemies_with_fully_broken_armour", "Damage", "INC", 80, None, (),
                                ("against Enemies with Fully Broken Armour",), None),
                  ("damage_vs_blind", "Damage", "INC", 60, None, (), ("against Blinded Enemies",), None),
                  ("damage_vs_maimed", "Damage", "INC", 40, None, (), ("against Maimed Enemies",), None))
HIT = model.HitFacts({"physical": F(100)}, F(2), 0.1, 0.9, 2.0)
ENEMY = Enemy(armour=1000, evasion=500)


def scorer(debuffs=SNAP, supports=(ALL_TYPES, WORDED)):
    engine, costs = attack_engine(supports, "v3")
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    s.debuffs = debuffs
    return s


def scenario(*pairs, conditions=(), rarity=None, source="declared"):
    return model.Scenario(rarity, tuple((source, s, v) for s, v in pairs), frozenset(conditions))


def inputs(*pairs, **kw):
    return model.read_stats([("declared", s, v) for s, v in pairs], attack=True, **kw)


def cycle(*pairs, hit=HIT, enemy=ENEMY, rarity="rare"):
    return model.break_cycle(inputs(*pairs), hit, enemy, RULES, SNAP, rarity)


def dims(*pairs, hit=HIT, enemy=ENEMY, rarity="rare", block=0.0, conditions=frozenset()):
    return model.dimensions(inputs(*pairs, conditions=conditions), hit, enemy, RULES, SNAP, rarity, block)


# ---- the snapshot

def test_the_snapshot_holds_the_client_values():
    r = SNAP["rules"]
    assert (r["broken_seconds"], r["broken_physical_taken"], r["sundered_physical_taken"]) == (15, 25, 25)
    assert (r["exposure_points"], r["exposure_seconds"]) == (30, 4)
    assert (r["intimidate_taken"], r["intimidate_dealt"], r["blind_less"], r["maim_evasion"], r["crushed_reduction"]) == (10, 10, 20, 15, 15)
    assert SNAP["break_final"] == {"normal": 200, "magic": 100, "rare": 0, "unique": 0}
    assert SNAP["exposure_final"] == {"normal": 0, "magic": -15, "rare": -30, "unique": -50}
    with pytest.raises(ValueError):
        catalog.load(RAW, "0" * 64)


# ---- Armour Break

def test_flat_break_is_rounded_after_both_factors_and_rarity_multiplies_it():
    inp = inputs(("apply_X_armour_break_on_hit", 105), ("armour_break_amount_+%", 30))
    assert model.break_amounts(inp, HIT, ENEMY, RULES, SNAP, "rare") == (137.0, 137.0)  # 136.5, half away from zero
    assert model.break_amounts(inp, HIT, ENEMY, RULES, SNAP, "normal")[0] == 411.0
    assert model.break_amounts(inp, HIT, ENEMY, RULES, SNAP, "magic")[0] == 274.0
    more = inputs(("apply_X_armour_break_on_hit", 100), ("armour_break_+%_on_critical_strikes", 50), ("global_apply_X_armour_break_on_crit", 100))
    assert model.break_amounts(more, HIT, ENEMY, RULES, SNAP, "rare") == (100.0, 300.0)
    halves = inputs(("apply_X_armour_break_on_hit", 1), ("global_apply_X_armour_break_on_crit", 1), ("armour_break_amount_+%", 50))
    assert model.break_amounts(halves, HIT, ENEMY, RULES, SNAP, "rare") == (2.0, 4.0)  # each part is rounded
    assert model.break_amounts(inputs(("apply_X_armour_break_on_hit", 100), ("armour_break_amount_+%", -150)),
                               HIT, ENEMY, RULES, SNAP, "rare") == (0.0, 0.0)


def test_percent_break_uses_the_damage_after_the_armour():
    inp = inputs(("armour_break_physical_damage_%_dealt_as_armour_break", 50))
    dealt = float(mitigate({"physical": F(100)}, ENEMY, RULES)["physical"])
    assert model.break_amounts(inp, HIT, ENEMY, RULES, SNAP, "rare")[0] == pytest.approx(dealt / 2)


def test_percent_break_meets_the_enemy_the_other_debuffs_leave():
    hit = replace(HIT, average={"physical": F(100), "fire": F(100)})
    foe = Enemy(armour=1000, resistances=(("fire", 40),))

    def per_hit(*pairs, hit=hit):
        rows = [("support:t", s, v) for s, v in (("armour_break_damage_%_dealt_as_armour_break", 100), *pairs)]
        return model.dimensions(model.read_stats(rows, attack=True), hit, foe, RULES, SNAP, "normal")[1]["armour_break"]["per_hit"] / 3
    assert per_hit() == pytest.approx(50 + 60)  # half reduced by the armour, 40% resisted
    assert per_hit(("base_inflict_fire_exposure_on_hit_%_chance", 100)) == pytest.approx(50 + 90, rel=0.01)
    assert per_hit(("base_reduce_enemy_fire_resistance_%", 30)) == pytest.approx(50 + 90)
    assert per_hit(("chance_to_crush_on_hit_%", 100)) == pytest.approx(65 + 60, rel=0.01)
    assert per_hit(("chance_to_intimidate_on_hit_%", 100)) == pytest.approx(1.1 * 110, rel=0.01)
    own = replace(hit, own=model.DebuffedEnemy(penetration=(("fire", 10),), crit_penetration=(("fire", 20),)))
    assert per_hit(hit=own) == pytest.approx(50 + 70)


def test_the_cycle_is_the_fill_then_the_duration():
    c = cycle(("apply_X_armour_break_on_hit", 100))
    assert c["hits_to_break"] == 10 and c["fill_s"] == pytest.approx(10 / 1.8) and c["broken_s"] == 15
    assert c["uptime"] == pytest.approx(15 / (15 + 10 / 1.8))
    assert [int(a) for a in c["steps"]] == list(range(1000, 0, -100))
    assert c["tenths"] == pytest.approx(4.5)
    assert cycle(("apply_X_armour_break_on_hit", 100), ("armour_break_and_sundered_armour_duration_+%", 100))["broken_s"] == 30
    assert not cycle()["breaks"] and not cycle(("cannot_break_armour", 1), ("apply_X_armour_break_on_hit", 9))["breaks"]
    assert cycle(("apply_X_armour_break_on_hit", 100), enemy=Enemy())["hits_to_break"] == 1  # nothing to break: one hit


def test_a_long_fill_keeps_the_mean_armour():
    c = cycle(("apply_X_armour_break_on_hit", 1))
    assert c["hits_to_break"] == 1000 and len(c["steps"]) <= model.MAX_STEPS
    assert float(sum(c["steps"]) / len(c["steps"])) == pytest.approx(500.5)
    c = cycle(("apply_X_armour_break_on_hit", 100), enemy=Enemy(armour=6500))
    assert c["hits_to_break"] == 65 and len(c["steps"]) == 64  # the hits do not divide into equal groups
    assert float(sum(c["steps"]) / len(c["steps"])) == pytest.approx(3300)


def test_fully_broken_armour_gives_no_armour_and_25_percent_more_physical_damage():
    d, _ = dims(("apply_X_armour_break_on_hit", 100))
    broken = [o for o in d["armour"] if o.armour_zero]
    assert len(broken) == 1 and broken[0].type_taken == (("physical", F(25)),)
    foe = model.enemy_in(ENEMY, broken)
    assert mitigate({"physical": F(100), "fire": F(100)}, foe, RULES) == {"physical": F(125), "fire": F(100)}
    d, _ = dims(("apply_X_armour_break_on_hit", 100), ("support_hits_inflict_sundered_armour_on_hit", 1),
                ("broken_armour_and_sundered_armour_debuff_effect_+%", 20))
    assert [dict(o.type_taken)["physical"] for o in d["armour"] if o.armour_zero] == [F(30), F(60)]
    assert sum(o.p for o in d["armour"]) == pytest.approx(1)


def test_the_steps_are_the_mean_of_the_reductions():
    foe = model.DebuffedEnemy(armour_steps=(F(1000), F(0)))
    assert float(foe.physical_reduction(F(100), F(9, 10))) == pytest.approx(0.25)
    assert float(model.DebuffedEnemy(armour=0, reduction=F(-15)).physical_reduction(F(100), F(9, 10))) == pytest.approx(-0.15)


# ---- the other debuffs

def test_exposure_is_30_points_less_by_rarity_and_the_kinds_add():
    d, rep = dims(("base_inflict_fire_exposure_on_hit_%_chance", 100), ("inflict_all_exposure_on_hit", 1), rarity="unique")
    foe = model.enemy_in(Enemy(resistances=(("fire", 50), ("cold", 50))), [o[-1] for o in d.values()])
    assert dict(foe.exposure) == {"fire": 30, "cold": 15, "lightning": 15}
    d, _ = dims(("base_inflict_fire_exposure_on_hit_%_chance", 100), ("exposure_effect_+%", 20),
                ("exposure_you_inflict_lowers_affected_resistance_by_extra_%", 5), rarity="normal")
    assert dict(model.enemy_in(Enemy(), [o[-1] for o in d.values()]).exposure) == {"fire": 42}


def test_two_sources_of_one_exposure_do_not_add():
    d, _ = dims(("inflict_all_exposure_on_hit", 1), ("all_exposure_on_hit_magnitude", 20), rarity="normal")
    assert dict(model.enemy_in(Enemy(), [o[-1] for o in d.values()]).exposure) == {"fire": 30, "cold": 30, "lightning": 30}


def test_uptimes_come_from_the_uptime_model():
    _, rep = dims(("chance_to_intimidate_on_hit_%", 25))
    stream = uptime.Stream(1.8, "hits that land", 1.8, 1.0, "trial")
    assert rep["intimidated"]["uptime"] == uptime.streams_uptime([(stream, 0.25)], 4)
    d, rep = dims(("permanently_intimidate_enemy_on_block", 1))
    assert "intimidated" not in d
    d, rep = dims(("permanently_intimidate_enemy_on_block", 1), block=0.2)
    assert rep["intimidated"]["uptime"] == 1.0
    _, rep = dims(("intimidate_enemy_on_block_for_duration_ms", 4000), block=0.2)
    assert 0 < rep["intimidated"]["uptime"] < 1


def test_a_poisson_window_bounds_the_sundered_share():
    _, rep = dims(("apply_X_armour_break_on_hit", 100), ("support_hits_inflict_sundered_armour_on_hit", 1))
    lam = 1.8 * 15
    assert rep["armour_break"]["sundered_share"] == pytest.approx(1 - (1 - math.exp(-lam)) / lam)


def test_a_treated_resistance_is_not_penetrated_and_goes_before_an_ignored_one():
    foe, hit = Enemy(resistances=(("fire", 50),)), {"fire": F(100)}

    def dealt(*pairs, dimension=()):
        pen, as_ = model.fixed(model.read_stats([("support:t", s, v) for s, v in pairs]))
        return mitigate(hit, model.enemy_in(foe, dimension, pen, as_), RULES)["fire"]
    pen = ("base_reduce_enemy_fire_resistance_%", 30)
    assert dealt() == 50 and dealt(pen) == 80
    assert dealt(("hits_ignore_enemy_fire_resistance", 1), pen) == 100
    assert dealt(("hits_treat_enemy_fire_resistance_as_x%", -10), pen, ("hits_ignore_enemy_fire_resistance", 1)) == 110
    negated = (model.Option(1.0, negated=True),)
    assert dealt(dimension=negated) == 150
    assert dealt(("hits_ignore_enemy_fire_resistance", 1), dimension=negated) == 100


def test_negation_takes_the_final_resistance_and_keeps_the_maximum():
    hit = {"fire": F(100)}

    def dealt(resistance, points=0, pen=()):
        foe = model.enemy_in(Enemy(resistances=(("fire", resistance),)), (model.Option(1.0, negated=True),), pen)
        return mitigate(hit, buffs.apply_enemy(foe, (("fire", points),) if points else ()), RULES)["fire"]
    assert dealt(-80) == 25 and dealt(-200) == 25  # +75, the maximum
    assert dealt(40) == 140 and dealt(40, points=30) == 110 and dealt(20, points=30) == 90  # points taken off later count first
    assert dealt(-80, pen=(("fire", 30),)) == 55  # penetration comes after
    exposed = (model.Option(1.0, negated=True), model.Option(1.0, exposure=(("elemental", 10),)))
    assert mitigate(hit, model.enemy_in(Enemy(resistances=(("fire", 40),)), exposed), RULES)["fire"] == 130


# ---- the score

def test_it_needs_the_snapshot_and_changes_nothing_else():
    with pytest.raises(ValueError, match="debuffs"):
        scorer(None).score_debuffs(build(), profile())
    assert scorer().score(build(), profile()).digest == scorer(None).score(build(), profile()).digest


def test_without_debuffs_it_is_the_community_score():
    out = scorer().score_debuffs(build(), profile())
    assert out.status == "scored" and out.rule.endswith("+debuffs") and out.dps == out.community.dps == out.hit_dps
    assert out.survival["time_to_death"] == pytest.approx(out.community.survival["time_to_death"])
    assert out.digest == scorer().score_debuffs(build(), profile()).digest


def test_dps_is_the_mean_over_the_states():
    s, b = scorer(), build()
    out = s.score_debuffs(b, profile(), scenario(("chance_to_intimidate_on_hit_%", 50)))
    u = out.debuffs["intimidated"]["uptime"]
    assert float(out.dps / out.hit_dps) == pytest.approx(1 + 0.1 * u)
    loss = (1 - u * 0.1) / out.community.survival["time_to_death"]
    assert out.survival["time_to_death"] == pytest.approx(1 / loss, rel=0.05)  # near linear: the enemy crit and pools are the same
    assert [c[1] for c in out.consumed] == ["chance_to_intimidate_on_hit_%"]


def test_a_state_enables_its_wordings():
    b = build(supports=(("SupWorded", 1),))
    s = scorer()
    out = s.score_debuffs(b, profile(), scenario(("apply_X_armour_break_on_hit", 100)))
    plain = s.score_debuffs(build(), profile(), scenario(("apply_X_armour_break_on_hit", 100)))
    u = out.debuffs["armour_break"]["uptime"]
    assert 0 < u < 1 and out.dps > plain.dps
    assert "Damage" in [c[1] for c in out.consumed] and out.coverage > out.community.coverage


def test_consuming_broken_armour_and_a_declared_state_are_refused():
    out = scorer().score_debuffs(build(), profile(), scenario(("consume_enemy_fully_broken_armour_to_guarantee_crit", 1)))
    assert out.status == "refused" and "consumes" in out.reasons[0]
    with pytest.raises(ValueError):
        scenario(conditions=("x",))
    with pytest.raises(ValueError):
        model.Scenario("boss")


@pytest.mark.parametrize("declared", [{"conditions": frozenset({"against Enemies with Fully Broken Armour"})},
                                      {"conditions": frozenset({"against Blinded Enemies"})}, {"counts": {model.BROKEN_TENTHS: 10}}])
def test_a_condition_the_states_give_is_refused_from_the_build(declared):
    out = scorer().score_debuffs(build(supports=(("SupWorded", 1),), **declared), profile(), scenario(("apply_X_armour_break_on_hit", 100)))
    assert out.status == "refused" and "condition this model computes" in out.reasons[0]


# ---- the supports this model reads

COSTLY = {**v3_entry("SupCostly", ("fire_damage_+%", "Damage", "INC", 1, ("fire",), (), (), None)), "cost_pct": 120}


def v4_scorer(cost=100, **kw):
    engine, costs = attack_engine((COSTLY,), "v4")
    engine.skill_tags = lambda skill: {"Attack", "Hit"}
    engine._timed._costs = {k: replace(c, amount=cost) for k, c in engine._timed._costs.items()}
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, **kw)
    s.debuffs = SNAP
    return s


def test_a_support_read_here_costs_what_the_client_states():
    def cost(*supports, **kw):
        out = v4_scorer(**kw).score_debuffs(build(supports=tuple((s, 1) for s in supports)), profile())
        assert out.status == "scored", out.reasons
        return out.cost
    pen, blind = "SupportFirePenetrationPlayerTwo", "SupportBlindPlayerTwo"
    assert cost()["per_use"] == 100
    assert cost("SupCostly")["per_use"] == cost(pen)["per_use"] == 120  # the hit model's own support and one read here
    assert cost(pen, blind)["per_use"] == 132 and cost(pen, "SupCostly")["per_use"] == 144
    assert cost("SupportArmourDemolisherPlayer")["per_use"] == 100
    assert cost(pen)["per_use_without_supports"] == 100
    plain, more = cost(mana=True)["mana"], cost(pen, mana=True)["mana"]
    assert more["cost_per_second"] == pytest.approx(1.2 * plain["cost_per_second"])


def test_an_impossible_support_set_is_refused():
    def reason(*supports, prohibited=False):
        s = v4_scorer()
        s.replay.takes_supports = lambda skill, level: not prohibited
        out = s.score_debuffs(build(supports=supports), profile())
        assert out.status == "refused"
        return out.reasons[0]
    one, two, three = ("SupportArmourDemolisherPlayer", 1), ("SupportArmourDemolisherPlayerTwo", 1), ("SupportUruksSmeltingPlayer", 1)
    for pair in ((one, two), (one, three), (two, three)):
        assert "one support of the category ArmourDemolisher" in reason(*pair)
    assert "category Blind" in reason(("SupportBlindPlayer", 1), ("SupportBlindPlayerTwo", 1))  # the other one is the hit model's
    assert "cannot be supported" in reason(one, prohibited=True)
    assert "no level 2" in reason((one[0], 2))


def test_the_skill_of_the_engine_says_whether_it_takes_supports():
    engine = v4_scorer().replay
    assert engine.takes_supports("fire", 1)
    engine._meta["fire", 1] = {**engine._meta["fire", 1], "prohibited": True}
    assert not engine.takes_supports("fire", 1)


@pytest.mark.parametrize("supports", [(), (("SupportFirePenetrationPlayerTwo", 1),)])
def test_an_unknown_skill_level_is_refused_by_the_hit_model(supports):
    out = v4_scorer().score_debuffs(build(skill_level=99, supports=supports), profile())
    assert out.status == "refused" and out.reasons[0] == "community score refused"


# ---- every claimed stat moves the score

BASE = (("apply_X_armour_break_on_hit", 40), ("chance_to_crush_on_hit_%", 10), ("base_inflict_cold_exposure_on_hit_%_chance", 10),
        ("chance_to_intimidate_on_hit_%", 10), ("global_chance_to_blind_on_hit_%", 10), ("local_chance_%_to_inflict_sundered_armour_on_hit", 5))
FOE = {t: 40 for t in ("fire", "cold", "lightning")}
VALUES = {"treat": 10, "exposure_magnitude": 25, "crush_ms": 2000, "exposure_ms": 4000, "intimidate_block_ms": 4000, "demolish": 4}
MODEL_STATS = sorted(s for s in {**model.claims(), **model.declared_claims()} if s in catalog.VOCAB)


def moved(stat, role, scope):
    s = scorer()
    if scope == "spell":
        s.replay.skill_tags = lambda skill: {"Spell", "Hit"}
    p = profile()
    p = replace(p, enemy=Enemy(armour=p.enemy.armour, evasion=2000, resistances=tuple(FOE.items())))
    b = build(supports=(("SupAll", 1),))
    source = {"local": "item:Weapon 1:t", "support": "support:t"}.get(scope, "declared")
    base = [("item:Weapon 1:t", k, v) for k, v in BASE]
    value = next((v for k, v in VALUES.items() if role.startswith(k)), 30)
    conditions = frozenset(model.CONDITIONS)
    one = s.score_debuffs(b, p, model.Scenario("rare", tuple(base), conditions))
    two = s.score_debuffs(b, p, model.Scenario("rare", (*base, (source, stat, value)), conditions))
    assert one.status == two.status == "scored", (one.reasons, two.reasons)
    assert stat in [c[1] for c in two.consumed]
    return one.dps != two.dps or one.survival["time_to_death"] != two.survival["time_to_death"]


@pytest.mark.parametrize("stat", MODEL_STATS)
def test_every_claimed_stat_moves_the_score(stat):
    role, scope = catalog.VOCAB[stat]
    if role.startswith("intimidate_block"):  # the synthetic build cannot block: the model with a block rate
        assert "intimidated" in dims((stat, 4000), block=0.3)[0]
        return
    assert moved(stat, role, scope)


# ---- the coverage claims

def test_the_claims_are_disjoint_and_say_why_they_are_partial():
    modeled, declared, partial = {**model.claims(), **model.round3_claims()}, model.declared_claims(), model.partial_claims()
    assert not set(model.claims()) & set(model.PENETRATION)  # round 3 applies them, not this model
    assert not set(modeled) & set(partial) and not set(modeled) & set(declared) and not set(partial) & set(declared)
    assert all(why for _, why in partial.values())
    scoped = {s for s, (_, scope) in catalog.VOCAB.items() if scope in ("attack", "spell", "local")}
    assert scoped <= set(partial) and {"permanently_intimidate_enemy_on_block", "physical_damage_taken_+%"} <= set(partial)


def test_a_skill_the_hit_model_refuses_is_partial():
    kept = model.held(SNAP)
    skills, supports = model.skill_claims(kept), model.support_claims(kept)
    assert skills["ArmourBreakerPlayer", "apply_X_armour_break_on_hit"][0] == "modeled"
    assert skills["PrimalStrikesPlayer", "all_exposure_on_hit_magnitude"][0] == "partial"
    assert supports["SupportArmourDemolisherPlayer", "support_increased_armour_break_armour_break_amount_+%_final"][0] == "modeled"
    assert supports["SupportMaimPlayer", "maim_on_hit_%"][0] == "partial"
    assert supports["SupportExposingCryPlayer", "all_exposure_on_hit_for_duration_ms"][0] == "partial"
    assert model.skill_claims(None) == model.support_claims(None) == {}


def test_the_real_client_run_moved_every_claimed_stat():
    real = json.loads((ROOT / "docs" / "evidence" / "enemy-debuffs" / "real-score.json").read_text(encoding="utf-8"))
    assert set(real["stats"]) == {*model.claims(), *model.round3_claims(), *model.declared_claims()} and all(v["moved"] for v in real["stats"].values())
    scored = {e for e, v in real["skills"].items() if v["status"] == "scored" and v["consumed"]}
    assert scored == set(model.SCORED_SKILLS)
    assert {e for e, v in real["supports"].items() if v["status"] != "scored"} == set(model.SUPPORT_PARTIAL)
