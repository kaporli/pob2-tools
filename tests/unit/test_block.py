"""Block, deflection, evasion caps, Runic Ward and Parry (#372, opt-in): the snapshot, the client formulas of `combat.block` and
`ClientScorer.score_block`. The snapshots are the committed ones (Steam build 27491293); the scorer runs on the synthetic engine of
test_client_score. Every expected value is worked out in the test."""
import json
import math
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(Path(__file__).resolve().parent)]
from test_client_rules import EVASION, GRAPH, scorer as rules_scorer  # noqa: E402,F401
from test_client_score import attack_engine, build, profile, wear  # noqa: E402

from pob2opt.catalog import block as catalog  # noqa: E402
from pob2opt.catalog import stun as stun_catalog  # noqa: E402
from pob2opt.combat import block as model, client_rules as rules, conditions, incoming, modifiers  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402


def _load(module, path):
    raw = json.loads((ROOT / "docs" / "evidence" / path).read_text(encoding="utf-8"))
    return module.load(raw, content_hash(raw))


SNAP = _load(catalog, "BLOCK-372/block-snapshot.json")
STUN = _load(stun_catalog, "stun/stun-snapshot.json")
BUCKLER, TOWER = "test/buckler", "test/tower"
SNAP = {**SNAP, "offhand": {**SNAP["offhand"], BUCKLER: "Buckler", TOWER: "TowerShield", "test/focus": "Focus"}}
KW = {"shield_block": {BUCKLER: 20, TOWER: 26}, "block_max_base": 50, "ward": {"regen_pct_per_s": 5, "low_pct": 35}}
OFF = "item:Weapon 2:m"
NONE = {"shield": False, "dual": False, "staff": False, "claws": False, "focus": False, "action": None}


def rows(*pairs, source="declared"):
    return [(source, s, v) for s, v in pairs]


def read(*pairs, state=NONE, scenario=model.Scenario(), **kw):
    return model.read(rows(*pairs), state, scenario, **kw)


# ---- the snapshot ------------------------------------------------------------------------------------------------------------------

def test_the_snapshot_holds_the_client_values():
    assert SNAP["constants"] == {"BasePercentDamageDeflected": 40, "ParryBaseDamageTakenPluspercentFinalMagnitude": 50, "ParryBaseDurationMS": 2000}
    assert SNAP["actions"]["parry"]["action_ms"] == 750 and SNAP["actions"]["raise"]["action_ms"] == 550
    assert SNAP["actions"]["parry"]["stun_threshold_+%_final_while_performing_action"] == -40
    assert ["KillingPalmPlayer", 1] in SNAP["skills"]["global_always_hit"] and ["HeraldOfChayulaPlayer", 2] in SNAP["skills"]["global_always_hit"]
    assert ["FangsOfFrostPlayer", 1] in SNAP["skills"]["consume_parried_on_hit"]
    assert set(SNAP["stats"]) == set(model.STATS)
    with pytest.raises(ValueError):
        catalog.load(SNAP, "0" * 64)


def test_a_popup_that_drops_a_rule_refuses_the_snapshot():
    popups = dict(catalog.POPUPS)
    actions = {k: {"effect": "x", "action_ms": 1} for k in catalog.ACTIONS}
    args = dict(stat_ids=[*model.STATS, *catalog.ACTION_STATS, *catalog.SKILL_LISTS], offhand={"a": "Buckler", "b": "Targe"}, actions=actions,
                skills={s: [] for s in catalog.SKILL_LISTS}, csd_text="")
    assert catalog.build(SNAP["constants"], popups, **args)["schema"] == catalog.SCHEMA
    with pytest.raises(ValueError, match="Ward"):
        catalog.build(SNAP["constants"], {**popups, "Ward": catalog.text_hash("another text")}, **args)
    with pytest.raises(ValueError, match="Deflect"):
        catalog.build({**SNAP["constants"], "BasePercentDamageDeflected": 45}, popups, **args)
    with pytest.raises(ValueError, match="missing"):
        catalog.build(SNAP["constants"], popups, **{**args, "stat_ids": ["additional_block_%"]})


# ---- block chance ------------------------------------------------------------------------------------------------------------------

def test_block_adds_the_bases_then_scales_rounds_and_caps():
    shield = {**NONE, "shield": True}
    local = [(OFF, "local_additional_block_chance_%", 8), (OFF, "local_block_chance_+%", 20)]
    inp = model.read(local + rows(("additional_block_%", 1), ("block_chance_+%", 10)), shield, model.Scenario())
    got = model.block_chance(inp, shield, "strike", 25, 50)      # (25 + 8) x 1.2 = 39.6 -> 39; (39 + 1) x 1.1 = 44
    assert (got["chance"], got["maximum"], got["uncapped"]) == (44, 50, 44)
    # A projectile adds its own base and increases before the rounding: (39 + 1 + 6) x (1 + 0.1 + 0.2) = 59.8 -> 60, capped at 50 + 3.
    inp = model.read(local + rows(("additional_block_%", 1), ("block_chance_+%", 10), ("additional_block_chance_against_projectiles_%", 6),
                                  ("block_chance_+%_against_projectiles", 20), ("additional_maximum_block_%", 3)), shield, model.Scenario())
    got = model.block_chance(inp, shield, "projectile", 25, 50)
    assert (got["uncapped"], got["chance"]) == (60, 53)
    assert model.block_chance(inp, shield, "strike", 25, 50)["chance"] == 44


def test_the_companion_increase_is_not_in_the_projectile_formula():
    sc = model.Scenario(conditions=frozenset({"companion_in_presence"}))
    inp = read(("additional_block_%", 20), ("block_chance_+%_while_companion_in_presence", 50), scenario=sc)
    assert [model.block_chance(inp, NONE, k, None, 50)["chance"] for k in ("strike", "projectile")] == [30, 20]


MANY = (("additional_block_%", 45), ("additional_maximum_block_%", 5))  # with a shield of 25: 70, at most 55


@pytest.mark.parametrize("stats, expected", [
    ([(OFF, "local_additional_block_chance_%", 5), (OFF, "local_block_chance_+%", 20), *rows(("additional_block_%", 10), ("block_chance_+%", 50),
                                                                                             ("additional_maximum_block_%", 5))], (55, 14)),
    ([(OFF, "local_additional_block_chance_%", 8), (OFF, "local_block_chance_+%", 20)], (39, 0)),
    (rows(("additional_block_%", 45), ("additional_maximum_block_%", 5), ("block_chance_+%_final", -10)), (55, 8)),
    (rows(*MANY, ("maximum_block_chance_override", 75)), (70, 0)),
    (rows(*MANY, ("maximum_block_chance_override", 60), ("override_maximum_block_%_from_bulwark_link", 65)), (60, 10)),
    (rows(*MANY, ("override_maximum_block_%_from_bulwark_link", 65)), (65, 5)),
    (rows(*MANY, ("maximum_block_modifiers_apply_to_maximum_resistances_instead", 1)), (50, 20)),
    (rows(*MANY, ("unique_merit_of_service_block_%_override", 40)), (40, 15)),
    (rows(*MANY, ("unique_merit_of_service_block_%_override", 40), ("override_block_%_from_bulwark_link", 60)), (60, 15)),
    (rows(*MANY, ("cannot_block", 1)), (55, 15)),
    (rows(("block_chance_from_equipped_shield_is_%", 35)), (35, 0)), (rows(("block_chance_%_while_holding_shield", 10)), (35, 0)),
    (rows(("additional_block_%", -40)), (-15, 0)), (rows(("override_block_%_from_bulwark_link", 125)), (125, 0)),  # the client keeps no bounds
    (rows(("block_chance_+%", 10)), (28, 0)), ([(OFF, "local_no_block_chance", 1)], (0, 0))])
def test_the_condition_facts_and_this_model_agree(stats, expected):
    """#357 counts block for "per 1% Chance to Block" with `ClientScorer._block`: the same formula on the stats both read."""
    b, kw = held(BUCKLER), {**KW, "shield_block": {BUCKLER: 25}}
    shield = {**NONE, "shield": True}
    got = model.block_chance(model.read(stats, shield, model.Scenario()), shield, "strike", 25, 50)
    assert (got["chance"], max(0, got["uncapped"] - got["maximum"])) == expected == cs.ClientScorer._block(b, stats, kw)


def test_the_overrides_of_the_chance_and_of_the_maximum():
    def chance(*pairs):
        got = model.block_chance(read(("additional_block_%", 70), ("additional_maximum_block_%", 5), *pairs), NONE, "strike", None, 50)
        return got["chance"], got["maximum"], got["effective"]
    top, link = ("maximum_block_chance_override", 60), ("override_maximum_block_%_from_bulwark_link", 65)
    assert chance() == (55, 55, 55) and chance(link) == (65, 65, 65) and chance(link, top) == (60, 60, 60)
    merit, held = ("unique_merit_of_service_block_%_override", 40), ("override_block_%_from_bulwark_link", 80)
    assert chance(merit) == (40, 55, 40) and chance(merit, held) == (80, 55, 80)
    assert chance(("cannot_block", 1)) == (55, 55, 0)


def test_block_flags_and_the_state_a_chance_needs():
    shield, dual = {**NONE, "shield": True}, {**NONE, "dual": True}
    pairs = (("shield_block_%", 4), ("block_while_dual_wielding_%", 12))
    assert model.block_chance(read(*pairs, state=shield), shield, "strike", 20, 50)["chance"] == 24
    assert model.block_chance(read(*pairs, state=dual), dual, "strike", None, 50)["chance"] == 12
    assert model.block_chance(read(("block_chance_from_equipped_shield_is_%", 35), state=shield), shield, "strike", 20, 50)["chance"] == 35
    assert model.block_chance(read(("maximum_block_chance_override", 30), ("additional_block_%", 90)), NONE, "strike", None, 50)["chance"] == 30
    moved = read(("maximum_block_modifiers_apply_to_maximum_resistances_instead", 1), ("additional_maximum_block_%", 9), ("additional_block_%", 90))
    assert model.block_chance(moved, NONE, "strike", None, 50)["chance"] == 50
    assert model.block_chance(read(("cannot_block", 1), ("additional_block_%", 40)), NONE, "strike", None, 50)["effective"] == 0
    # 40 percent: lucky 1 - 0.6^2 = 64, unlucky 0.4^2 = 16
    assert model.block_chance(read(("base_block_chance_luck", 1), ("additional_block_%", 40)), NONE, "strike", None, 50)["effective"] == 64
    assert model.block_chance(read(("base_block_chance_luck", -1), ("additional_block_%", 40)), NONE, "strike", None, 50)["effective"] == 16


def test_a_need_that_is_not_met_skips_the_stat():
    inp = read(("block_chance_+%_while_surrounded", 30), ("additional_attack_block_%_per_endurance_charge", 2), ("shield_block_%", 3))
    assert not inp.rows and len(inp.skipped) == 3
    sc = model.Scenario(conditions=frozenset({"surrounded"}), charges=(("endurance", 3),))
    inp = read(("block_chance_+%_while_surrounded", 30), ("additional_attack_block_%_per_endurance_charge", 2), scenario=sc)
    assert inp["inc"] == 30 and inp["base"] == 6
    for bad in (dict(hit_kind="laser"), dict(conditions=frozenset({"x"})), dict(active_every=-1), dict(charges=(("rage", 1),)),
                dict(active_wait_s=-1), dict(current_mana_pct=101), dict(missing_energy_shield=-1)):
        with pytest.raises(ValueError):
            model.Scenario(**bad)


def test_at_maximum_until_a_block():
    # One hit after a block at 20 percent, then 50: a block every 1 / 0.2 ... E = 1 + 0.8 / 0.5 = 2.6 hits.
    assert model.renewal(0.2, 0.5, 1) == pytest.approx(1 / 2.6)
    assert model.renewal(0.2, 0.5, 0) == 0.5
    assert model.renewal(0.3, 0.3, 4) == pytest.approx(0.3)
    assert model.renewal(0.0, 0.5, 3) == pytest.approx(1 / 5)
    assert model.renewal(0.0, 0.0, 3) == 0.0


# ---- deflection and evasion ----------------------------------------------------------------------------------------------------------

def test_deflection_is_one_pool_scaled_once():
    inp = read(("base_deflection_rating_%_of_evasion_rating", 25), ("base_deflection_rating_%_of_armour", 10), ("additional_deflection_rating", 50),
               ("deflection_rating_+%", 20))
    got = model.deflection(inp, 1001, 500, 1000)                   # (250 + 50 + 50) x 1.2 = 420
    assert got["rating"] == 420
    # 1.5 x (1 - 1000 / (1000 + 0.12 x 420)) = 7.2 percent
    assert got["chance"] == 7
    lucky = model.deflection(read(("additional_deflection_rating", 50000), ("keystone_glancing_blows", 1)), 0, 0, 10000)
    assert lucky["chance"] == 56 and lucky["effective"] == int(100 * (1 - (1 - 0.5625) ** 2))


def test_evasion_caps_and_the_unlucky_roll():
    def chance(*pairs, luck=0):
        return model.evasion_chance(read(*pairs), lambda cap, rolls: 100 * rules.rolled(min(60, cap or 95) / 100, rolls), luck)
    assert chance() == 60 and chance(("maximum_chance_to_evade_is_50%", 1)) == 50 and chance(("base_cannot_evade", 1)) == 0
    assert chance(("keystone_glancing_blows", 1)) == pytest.approx(36) and chance(luck=1) == pytest.approx(84)
    assert chance(("keystone_glancing_blows", 1), luck=1) == 60  # they cancel
    assert chance(("keystone_glancing_blows", 1), ("maximum_chance_to_evade_is_50%", 1)) == 25


@pytest.mark.parametrize("stat,conditions,evade", [(None, (), 77), (rules.EVADE_50, (), 50), (rules.CANNOT_EVADE, (), 0),
                                                   (rules.EVADE_LUCKY_STEALTH, (rules.STEALTH_BROKEN,), 100 * (1 - (1 - 0.76623) ** 2))])
def test_the_cap_and_the_rolls_of_the_community_score_are_not_counted_twice(rules_scorer, stat, conditions, evade):
    """The defences already carry them (#388, `client_rules.rolls`)."""
    sc = rules_scorer
    sc.stun, sc.block, sc.conditions = STUN, SNAP, KW
    b = build(nodes=((GRAPH[stat],) if stat else ()) + (EVASION,), conditions=frozenset(conditions))
    got = sc.score_block(b, profile(), model.Scenario(hit_kind="strike"))
    plain = got.community.survival
    assert got.status == "scored" and got.defence["evade"] == pytest.approx(evade, rel=1e-4)
    assert got.survival["hits"] / got.survival["total_hits"] == pytest.approx(plain["hits"] / plain["total_hits"], rel=1e-4)
    unlucky = sc.score_block(b, profile(), model.Scenario(hit_kind="strike", stats=rows(("keystone_glancing_blows", 1))))
    assert unlucky.survival["total_hits"] <= got.survival["total_hits"]


def test_glancing_blows_makes_evasion_unlucky_once(rules_scorer, monkeypatch):
    """With the defence stats the defences already carry the unlucky roll of the keystone, which the block score reads from its row."""
    sc, real = rules_scorer, rules.rolls
    sc.stun, sc.block, sc.conditions = STUN, SNAP, KW
    monkeypatch.setattr(rules, "rolls", lambda got, flags, conds, deflection=True: real(got, flags | {"evade_unlucky"}, conds, deflection))
    got = sc.score_block(build(nodes=(EVASION,)), profile(), model.Scenario(hit_kind="strike", stats=rows(("keystone_glancing_blows", 1))))
    assert got.community.survival["rolls"] == {"evade_rolls": -1}
    assert got.defence["evade"] == pytest.approx(76.623 ** 2 / 100, rel=1e-4)
    assert got.survival["hits"] / got.survival["total_hits"] == pytest.approx(1 - 0.76623 ** 2, rel=1e-4)


# ---- Parry -------------------------------------------------------------------------------------------------------------------------

def test_the_parried_debuff():
    assert model.debuff(SNAP, read())[:2] == (50, 2.0)
    assert model.debuff(SNAP, read(("parried_magnitude_+%", 25), ("parry_skill_effect_duration_+%", 50), ("parry_duration_ms_+", 500),
                                   ("additional_parry_duration_seconds", 1)))[:2] == (63, 5.25)  # 62.5 rounds away from zero; 3.5 s x 1.5

    def seconds(*pairs, counts=None):
        return model.debuff(SNAP, read(*pairs), rows(*pairs), counts)[1]
    # the increases every duration shares stop at -99 before Parry's own are added; the final multiplier comes after (0x27313e0, 0x281c450)
    assert seconds(("skill_effect_duration_+%", -150), ("parry_skill_effect_duration_+%", 49)) == 1.0
    assert seconds(("skill_effect_duration_+%", 50), ("support_more_duration_skill_effect_duration_+%_final", 20)) == 3.6
    assert seconds(("parry_skill_effect_duration_+%_per_10_tribute", 5), counts={"tribute": 39}) == 2.3
    assert seconds(("additional_parry_duration_seconds", -2), ("parry_duration_ms_+", 500)) == 0  # no debuff without a base


def test_the_share_of_time_parried():
    # Hits every 1 s, parry every 2nd: 0.75 s lost, 1.25 s left, all of it Parried.
    assert model.active_plan(2, 1.0, 0.75, 50, 2.0, 1.0, 0.5, False) == pytest.approx(1.25 * 1.5 / 2)
    assert model.active_plan(3, 1.0, 0.75, 50, 2.0, 1.0, 0.5, False) == pytest.approx((0.25 + 2 * 1.5) / 3)
    assert model.active_plan(3, 1.0, 0.75, 50, 2.0, 1.2, 0.5, False) == pytest.approx((0.25 + 2 * 1.5 * 1.2) / 3)
    assert model.active_plan(3, 1.0, 0.75, 50, 2.0, 1.0, 0.5, True) == pytest.approx((1.75 + 0.5 * 1.5) / 3)  # consumed by the first use
    assert model.active_plan(1, 2.0, 0.75, 50, 2.0, 1.0, 0.5, False) is None
    # a use of 3 s does not fit in the 2 s of Parried, so its hit gets nothing
    assert model.active_plan(9, 1.0, 0.75, 50, 2.0, 1.0, 3.0, False) == model.active_plan(9, 1.0, 0.75, 0, 2.0, 1.0, 3.0, False)


def test_the_number_of_parries_is_the_best_of_all():
    """Against every n one by one. A bar that one Parry fills, a bar that never empties and a long debuff are among the cases."""
    sc = scorer()
    seen = set()
    for stats in ((), (("stun_threshold_+", 50),), (("parried_magnitude_+%", 300),), (("parry_skill_effect_duration_+%", 300),),
                  (("stun_threshold_+", 100), ("parry_skill_effect_duration_+%", 200)), (("parried_magnitude_+%", 100), ("stun_threshold_+", 20))):
        every = [(float(score(*stats, base=BUCKLER, sc=sc, active_every=n).dps), n) for n in (0, *range(2, 60), 120, 400)]
        got = score(*stats, base=BUCKLER, sc=sc)
        assert float(got.dps) == pytest.approx(max(every)[0]), stats
        seen.add(got.active.get("every"))
    assert None in seen and len(seen) > 2 and max(n for n in seen if n) > 5
    unknown = ("skill_effect_duration_+%_per_10_tribute", 10)
    assert "tribute" in next(r[3] for r in score(unknown, ("stun_threshold_+", 100), base=BUCKLER, sc=sc).skipped if r[1] == unknown[0])
    # the peak behind the part of the bar that is searched one by one: every block Stuns for 3 s, the debuff is worth 3.1 s

    def plan(n):
        return {"every": n, "multiplier": (1 + 3.1 / n) * (1 - 3 / n), "downtime": 3 / n}
    assert model.best_every(plan, 1.0, 3.1, 2.0, 0.5, 20.0)["every"] == max(range(20, 2000), key=lambda n: plan(n)["multiplier"])
    assert model.best_every(lambda n: {**plan(n), "multiplier": (1 + 2.9 / n) * (1 - 3 / n)}, 1.0, 2.9, 2.0, 0.5, 20.0) is None


def test_ward_stands_behind_life():
    ward = {"maximum": 100, "regen_per_s": 5.0, "spend_per_s": 0}
    assert model.ward_as_life(None, 10, 1) == 0
    assert model.ward_as_life(ward, 200, 1) == 100               # one hit takes it all
    assert model.ward_as_life(ward, 10, 1) == pytest.approx(10 * 95 / 5)  # 5 back between hits
    assert model.ward_as_life(ward, 4, 1) == math.inf


# ---- the score ---------------------------------------------------------------------------------------------------------------------

def scorer():
    engine, costs = attack_engine()
    out = cs.ClientScorer(engine, costs, None, {"damage": "t"}, F(0), stun=STUN)
    out.block, out.conditions = SNAP, KW
    return out


def held(base):
    return build(items=(wear("Weapon 1", "bow1"), {"slot": "Weapon 2", "base_id": base, "mods": ()}))


def score(*pairs, base=None, sc=None, enemy=None, source="declared", **kw):
    sc = sc or scorer()
    return sc.score_block(held(base) if base else build(), enemy or profile(),
                          model.Scenario(**{"hit_kind": "strike", **kw, "stats": tuple(rows(*pairs, source=source))}))


def test_without_a_stat_the_score_is_the_community_one():
    got = score()
    assert got.status == "scored" and got.dps == pytest.approx(float(got.community.dps)) and not got.consumed
    assert got.survival["total_hits"] == pytest.approx(got.community.survival["total_hits"], rel=1e-6)
    assert got.active["action"] is None and got.parried is None and len(got.digest) == 64


def test_block_multiplies_the_hits_and_only_for_the_kinds_the_client_blocks():
    plain, half = score(), score(("additional_block_%", 50))
    assert half.survival["total_hits"] > 1.9 * plain.survival["total_hits"]
    assert ("declared", "additional_block_%", 50) in half.consumed
    for kind in ("spell", "other_attack"):
        got = score(("additional_block_%", 50), hit_kind=kind)
        assert got.survival == score(hit_kind=kind).survival and not got.consumed
    assert score(("additional_block_%", 50), blockable=False).survival == plain.survival
    part = score(("additional_block_%", 50), ("base_block_%_damage_taken", 40))
    assert part.defence["damage_kept"]["fire"] == pytest.approx(0.7)
    assert part.defence["blocked_share"]["fire"] == pytest.approx(0.6) and half.defence["blocked_share"]["fire"] == 1
    # blocks per second: half of the enemy's hits that are not evaded
    lands = 1 - half.defence["evade"] / 100
    assert half.defence["blocks_per_s"] == pytest.approx(0.5 * lands * float(profile().hit.hit_rate))
    assert plain.defence["blocks_per_s"] == 0
    assert plain.survival["total_hits"] < part.survival["total_hits"] < half.survival["total_hits"]
    elemental = score(("additional_block_%", 50), ("block_%_damage_taken_from_elemental", 40)).defence["damage_kept"]
    assert elemental["cold"] == pytest.approx(0.7) and elemental["physical"] == elemental["chaos"] == pytest.approx(0.5)


def test_gains_on_block_ward_and_deflection_reach_the_survival():
    half = score(("additional_block_%", 50))
    for stat, value in (("life_gained_on_block", 20), ("recover_X_life_on_block", 20), ("recover_%_of_maximum_life_on_block", 3)):
        assert score(("additional_block_%", 50), (stat, value)).survival["total_hits"] > half.survival["total_hits"], stat
    plain = score()
    warded = score(("base_maximum_ward", 200))
    assert warded.ward["maximum"] == 200 and warded.survival["total_hits"] > plain.survival["total_hits"]
    assert ("declared", "base_maximum_ward", 200) in warded.consumed
    off = score(("base_maximum_ward", 200), ("damage_cannot_be_taken_from_ward", 1))
    assert off.ward is None and off.survival == plain.survival
    flat = ("additional_deflection_rating", 5000)
    deflected = score(flat)
    assert deflected.defence["deflect"]["prevented"] == 40 and deflected.survival["total_hits"] > plain.survival["total_hits"]
    assert score(flat, ("base_damage_%_deflected", 10)).survival["total_hits"] > deflected.survival["total_hits"]
    rare = score(flat, ("base_damage_%_deflected_if_you_have_not_deflected_recently", 10)).defence["deflect"]["prevented"]
    assert 40 < rare < 50
    assert 40 < score(flat, ("base_damage_%_deflected_vs_crit", 20)).defence["deflect"]["prevented"] < 60
    assert score(flat, hit_kind="spell").survival == score(hit_kind="spell").survival


def test_parry_is_used_when_it_pays_and_its_stats_count():
    got = score(base=BUCKLER)
    act = got.active
    assert act["action"] == "ParryPlayer" and got.parried["helps"]
    if "every" not in act:
        assert got.dps == pytest.approx(float(got.community.dps))
    strong = score(("parried_magnitude_+%", 100), ("parry_skill_effect_duration_+%", 100), ("base_cannot_be_stunned", 1), ("stun_threshold_+", 10 ** 6),
                   base=BUCKLER)
    # The best cadence by hand: 100 percent more for 4 s, 0.75 s per parry, hits every 0.7 s (the bar never fills).
    sure = 1 / (float(strong.community.hit_pct) / 100)
    best = max((0.7 * n - 0.75 - min(4, 0.7 * n - 0.75) + min(4, 0.7 * n - 0.75) * 2 * strong_sure(strong)) / (0.7 * n) for n in range(2, 10))
    assert strong.active["multiplier"] == pytest.approx(best) and sure >= 1
    assert strong.dps > got.dps and strong.active["downtime"] == 0
    assert {"parried_magnitude_+%", "parry_skill_effect_duration_+%"} <= {s for _, s, _ in strong.consumed}
    assert strong.survival["total_hits"] > score(base=BUCKLER, active_every=0).survival["total_hits"]
    never = score(("parried_magnitude_+%", 100), base=BUCKLER, active_every=0)
    assert float(never.dps) == pytest.approx(float(never.community.dps)) and not any(s == "parried_magnitude_+%" for _, s, _ in never.consumed)
    spell = score(("parry_applies_spell_damage_debuff_instead", 1), base=BUCKLER)  # an attack gets nothing from the spell debuff
    assert "every" not in spell.active


def strong_sure(got):
    """Damage of a sure hit over a hit that can miss, with the crit checked against the hit chance too (no armour: linear)."""
    probe = {}
    scorer()._score(held(BUCKLER), profile(), probe)
    from pob2opt.evaluation.block_score import certain
    ratio = certain(probe, profile(), scorer().rules)
    assert ratio >= 100 / got.community.hit_pct - 1e-9
    return ratio


def test_the_stun_bar_is_counted_block_by_block():
    """Against a run of the bar event by event: the peak after a block Stuns, not the mean of the bar."""
    player = {"modifier": 500, "modifier_s": 14.0, "duration_s": 3.0, "decay_per_s": 50}
    action = {"active_skill_heavy_stun_decay_after_action_delay_ms": 2000}

    def run(per, gap, events=60_000):
        bar, last, stunned, until, harder = 0.0, None, 0.0, -1.0, -1.0
        for k in range(1, events):
            t = k * gap
            if t < until - 1e-9:
                continue
            if last is not None:
                bar = max(bar - 50 * max(t - last - 2.0, 0.0), 0.0)
            bar, last = bar + per / (6.0 if t < harder - 1e-9 else 1.0), t
            if bar >= 100 - 1e-9:
                stunned, until, harder, bar, last = stunned + 3.0, t + 3.0, t + 14.0, 0.0, None
        return stunned / (events * gap)
    for per in (5, 40, 80, 99, 100, 102.6, 150, 400, 700):
        for gap in (0.7, 1.4, 2.1, 4.2, 9.0):
            assert model.stun_bar(player, per, gap, 0, action)["downtime"] == pytest.approx(run(per, gap), abs=2e-3), (per, gap)
    assert model.stun_bar(player, 102.6, 4.2, 0, action)["downtime"] == pytest.approx(3 / 16.8)  # each block after 14 s Stuns
    assert model.stun_bar(player, 99, 4.2, 0, action)["cycle_s"] is None                         # empties in the 4.2 s between two
    assert model.stun_bar(player, 0, 1.0, 0, action)["downtime"] == 0


def test_the_stun_bar_limits_parry():
    weak, strong = (score(("stun_threshold_+", n), ("parried_magnitude_+%", 200), base=BUCKLER, active_every=2) for n in (0, 10 ** 6))
    assert weak.active["downtime"] > 10 * strong.active["downtime"] and weak.dps < strong.dps  # parried every 1.4 s the bar never empties
    eased = score(("parried_magnitude_+%", 200), ("parry_stun_threshold_+%_during_parry", 100), base=BUCKLER, active_every=2)
    assert weak.active["downtime"] > eased.active["downtime"] and eased.dps > weak.dps
    assert "parry_stun_threshold_+%_during_parry" in {s for _, s, _ in eased.consumed}


def test_raise_shield_is_only_used_when_declared():
    idle, up = score(base=TOWER), score(base=TOWER, active_every=3)
    assert "every" not in idle.active and idle.active["action"] == "ShieldBlockPlayer" and idle.parried is None
    assert up.dps < idle.dps and up.survival["total_hits"] > idle.survival["total_hits"]
    assert score(active_every=2).status == "refused"                     # nothing worn blocks actively
    assert score(base=BUCKLER, active_every=1).status == "refused"       # 0.75 s of every 0.7 s


def test_a_skill_that_always_hits_loses_the_miss_chance():
    sc = scorer()
    sc.block = {**SNAP, "skills": {**SNAP["skills"], "global_always_hit": [["fire", 1]]}}
    got = score(sc=sc)
    assert got.defence["always_hits"] and got.community.hit_pct < 100
    assert float(got.dps) == pytest.approx(float(got.community.dps) * strong_sure(got))


def test_refusals_and_the_declared_kind():
    sc = scorer()
    assert score(sc=sc, hit_kind=None).status == "refused"
    enemy = replace(profile(), hit=incoming.sourced(profile().hit, "projectile"))
    pair = ("additional_block_chance_against_projectiles_%", 30)
    assert score(pair, enemy=enemy, hit_kind=None).defence["block"]["chance"] == 30
    assert score(pair).defence["block"]["chance"] == 0
    sc.block = None
    with pytest.raises(ValueError, match="snapshots"):
        score(sc=sc)


def test_the_claims_are_the_stats_the_model_reads():
    modeled, partial = model.claims(), model.partial_claims()
    assert not set(modeled) & set(partial) and set(partial) <= set(model.VOCAB)
    assert "block_chance_+%" in modeled and "block_chance_+%_while_surrounded" in partial


def test_the_stats_of_worn_items_and_their_units_are_read():
    sc = scorer()
    for name, stat in (("own", "local_additional_block_chance_%"), ("wide", "additional_block_%")):
        sc.gear[name] = {"id": name, "level": 1, "granted": False, "stats": [[stat, [1, 30]]]}
    b = build(items=(wear("Weapon 1", "bow1"), wear("Weapon 2", BUCKLER, ("own", [10]), ("wide", [6]))))
    got = sc.score_block(b, profile(), model.Scenario(hit_kind="strike", active_every=0))
    assert got.defence["block"]["chance"] == 36                   # 20 + 10 on the shield, 6 from the global stat
    assert {("item:Weapon 2:own", "local_additional_block_chance_%", 10), ("item:Weapon 2:wide", "additional_block_%", 6)} == set(got.consumed)
    assert len(got.moved) == 2 and got.coverage > got.community.coverage


def test_per_two_percent_block_multiplies_before_it_divides():
    # the client: 3 x 55 / 2 = 82 (0x26b0100, 0x265ff70); per 5%: 55 / 5 = 11 steps, x 3 = 33; 54 / 5 = 10 steps
    def value(wording, count, v):
        why, factor = modifiers.resolve({"requires": (wording,), "value": v}, frozenset(), {wording: count})
        assert why == ""
        return v * factor

    two = "per 2% Chance to Block Attack Damage"
    assert value(two, 55, 3) == 82 and type(value(two, 55, 3)) is int
    assert value("per 2% Chance to Block", 1, 2) == 1  # 1 x 2 / 2, where whole steps give 0
    assert value(two, 55, -3) == -82  # truncated towards 0
    assert value("per 5% Chance to Block", 11, 3) == 33
    got = 3
    got *= modifiers.resolve({"requires": (two,), "value": 3}, frozenset(), {two: 55})[1]
    assert got == 82
    for block, n in ((55, 11), (54, 10)):
        info = conditions.classify("per 5% Chance to Block Attack Damage")
        assert conditions.derive(info, conditions.Facts({}, pools={"Block": block}), None, None, 4)[2]["count"] == n


def test_a_small_count_is_multiplied_too_and_a_declared_one_warns():
    two = "per 2% Chance to Block"
    for block, value in ((2, 5), (3, 7)):   # the factor reads as 1 step: 5 x 3 / 2 = 7
        factor = modifiers.resolve({"requires": (two,), "value": 5}, frozenset(), {two: block})[1]
        assert factor == 1 and isinstance(factor, modifiers.Share) and 5 * factor == value
    with pytest.warns(UserWarning, match="percent"):
        scorer().score(build(counts={two: 27}), profile())


def test_the_count_and_the_row_agree_on_the_multiply_first_wordings():
    """`conditions.derive` gives the whole block chance exactly for the wordings whose row divides by it."""
    for n in (1, 2, 3, 5, 10, 20):
        for tail in ("", " Attack Damage"):
            for w in (f"per {n}% Chance to Block{tail}", f"per {n}% chance to block{tail}".lower()):
                assert (conditions.classify(w)[2:] == conditions.MULTIPLY_FIRST_POOL) == bool(modifiers.MULTIPLY_FIRST.match(w)) == (n == 2)


def test_skill_stats_that_miss_some_of_their_skills_are_partial():
    assert set(model.skill_claims()) == {"global_always_hit", "consume_parried_on_hit"} and not set(model.skill_claims()) & set(model.claims())
    assert all(why for _, why in model.skill_claims().values())


SWEEP = {"additional_block_%": 100, "block_chance_+%": 300, "additional_maximum_block_%": 50, "base_deflection_rating_%_of_evasion_rating": 200,
         "base_deflection_rating_%_of_armour": 200, "deflection_rating_+%": 200, "base_damage_%_deflected": 60, "parried_magnitude_+%": 400,
         "parry_skill_effect_duration_+%": 300, "parry_duration_ms_+": 4000, "parry_stun_threshold_+%_during_parry": 300,
         "base_maximum_ward": 1000, "maximum_ward_+%": 300, "ward_regeneration_rate_+%": 300, "life_gained_on_block": 100,
         "recover_%_of_maximum_life_on_block": 20, "energy_shield_gained_on_block": 100, "base_block_chance_luck": 1,
         "max_chance_to_block_attacks_if_not_blocked_recently": 1, "additional_maximum_block_%_if_blocked_with_active_block_recently": 50,
         "parry_heavy_stun_poise_decay_rate_+%_if_youve_successfully_parried_recently": 200}


@pytest.mark.parametrize("every", [None, 0, 3])
def test_more_of_a_helpful_stat_never_lowers_the_score(every):
    """dps never falls. The hits survived fall only where another number of Parries gives more dps, never at the number used before."""
    sc, base = scorer(), (("additional_block_%", 30), ("base_deflection_rating_%_of_evasion_rating", 30), ("base_maximum_ward", 100))
    for stat, top in SWEEP.items():
        before = None
        for v in sorted({top * k // 10 for k in range(11)}):
            got = score(*base, (stat, v), base=BUCKLER, sc=sc, active_every=every)
            if before and float(got.survival["total_hits"]) < before[1] * (1 - 1e-9):
                assert every is None and got.active["every"] != before[2], (stat, v)
                same = score(*base, (stat, v), base=BUCKLER, sc=sc, active_every=before[2] or 0)
                assert same.dps >= before[0] * (1 - 1e-9) and same.survival["total_hits"] >= before[1] * (1 - 1e-9), (stat, v)
            now = (float(got.dps), float(got.survival["total_hits"]), got.active.get("every"))
            if before:
                assert now[0] >= before[0] * (1 - 1e-9), (stat, v)
            before = now
