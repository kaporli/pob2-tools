"""Charge-consuming skills under an explicit charge assumption (#298). Synthetic snapshots only."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import damage_fixtures  # noqa: E402
import test_client_score as tcs  # noqa: E402
from client_constants_fixture import RULES  # noqa: E402
from test_workloads import DATA, DENSE, NOVA  # noqa: E402

from pob2opt.catalog import skill_charges as sc  # noqa: E402
from pob2opt.combat import charges as ch  # noqa: E402
from pob2opt.combat import incoming  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402
from pob2opt.evaluation import workloads as w  # noqa: E402

TAGS = ("Attack", "ConsumesCharges", ch.POWER_TYPE)
LABEL = "pob-community-v2"
FIRST_US = 500_000  # the fixture bow: 500 ms, no attack speed multiplier


def snapshot(types=(ch.POWER_TYPE,), constants=None):
    const = {sc.FLICKERS: 2, sc.REPEAT_SPEED: 185} if constants is None else constants
    return {"schema": sc.SCHEMA,
            "character_maxima": {"max_power_charges": 3, "max_frenzy_charges": 3, "max_endurance_charges": 3},
            "effects": {"fire": {"types": list(types), "constants": const}}}


@pytest.fixture
def charged(monkeypatch):
    real = damage_fixtures.make

    def make(tags=("Attack",), *a, **k):
        return real(TAGS if tags == ("Attack",) else tags, *a, **k)
    monkeypatch.setattr(damage_fixtures, "make", make)


def scorer(snap=None, **kw):
    engine, costs = tcs.attack_engine()
    return cs.ClientScorer(engine, costs, None, {"damage": "t"}, charges=snap, **kw)


def score(sc_, charges=None, **kw):
    return sc_.score(tcs.build(charges=charges, **kw), tcs.bare())


# ---------------------------------------------------------------- the client projection

def tables():
    return {"Stats": [{"Id": "a"}, {"Id": sc.FLICKERS}, {"Id": sc.REPEAT_SPEED}],
            "ActiveSkillType": [{"Id": "Attack"}, {"Id": sc.TYPE}, {"Id": ch.POWER_TYPE}],
            "ActiveSkills": [{"ActiveSkillTypes": [0, 1, 2]}, {"ActiveSkillTypes": [0]}],
            "GrantedEffectStatSets": [{"ConstantStats": [0, 1, 2], "ConstantStatsValues": [9, 2, 185]}],
            "GrantedEffects": [{"Id": "Flick", "IsSupport": False, "StatSet": 0, "ActiveSkill": 0},
                               {"Id": "Plain", "IsSupport": False, "StatSet": 0, "ActiveSkill": 1},
                               {"Id": "Sup", "IsSupport": True, "StatSet": 0, "ActiveSkill": None}]}


def test_projection_keeps_only_charge_consuming_active_skills_and_the_named_stats():
    assert sc.project(tables()) == {"Flick": {"types": [ch.POWER_TYPE],
                                              "constants": {sc.FLICKERS: 2, sc.REPEAT_SPEED: 185}}}


def test_character_maxima_and_wording_are_read_from_the_text():
    ot = "\tmax_endurance_charges = 3\r\n\tmax_frenzy_charges = 3\r\n\tmax_power_charges = 4\r\n"
    assert sc.maxima(ot) == {"max_power_charges": 4, "max_frenzy_charges": 3, "max_endurance_charges": 3}
    with pytest.raises(ValueError):
        sc.maxima("max_power_charges = 3")
    csd = (f"description\n\t2 {sc.FLICKERS} {sc.REPEAT_SPEED}\n\t1\n\t\t# \"x\"\n\tlang \"French\"\n\t1\n\t\t# \"y\"\n\n"
           "description\n\t1 z\n")
    assert sc.wording(csd) == ["description", f"2 {sc.FLICKERS} {sc.REPEAT_SPEED}", "1", '# "x"']


def test_snapshot_is_hash_pinned():
    snap = snapshot()
    assert sc.load(snap, content_hash(snap)) is snap
    with pytest.raises(ValueError):
        sc.load(snap, "0" * 64)


# ---------------------------------------------------------------- the charge method

def test_method_validation():
    assert ch.ChargeMethod(LABEL, 0).charges == 0
    for bad in (("", 1), (LABEL, -1), (LABEL, True), (LABEL, 1.0), (LABEL, 101)):
        with pytest.raises(ValueError):
            ch.ChargeMethod(*bad)


def test_a_count_above_the_client_base_maximum_is_noted_in_the_score(charged):
    sc_ = scorer(snapshot())
    assert score(sc_, ch.ChargeMethod(LABEL, 5)).charges["above_client_base_maximum"] is True
    assert "above_client_base_maximum" not in score(sc_, ch.ChargeMethod(LABEL, 3)).charges


def test_power_with_requires_charges_is_accepted_and_other_types_are_not():
    assert ch.plan(snapshot((ch.POWER_TYPE, "RequiresCharges")), "fire", ch.ChargeMethod(LABEL, 1)).strikes == 3
    with pytest.raises(ValueError, match="not modelled"):
        ch.plan(snapshot((ch.POWER_TYPE, "SkillConsumesFrenzyChargesOnUse")), "fire", ch.ChargeMethod(LABEL, 1))


def test_plan_uses_the_client_constants_and_refuses_unmodelled_skills():
    use = ch.plan(snapshot(), "fire", ch.ChargeMethod(LABEL, 5))
    assert (use.strikes, use.additional_per_charge, use.repeat_speed_pct, use.client_base_maximum) == (11, 2, 185, 3)
    assert ch.plan(snapshot(), "fire", ch.ChargeMethod(LABEL, 0)).strikes == 1
    for snap, why in ((snapshot(("SkillConsumesFrenzyChargesOnUse",)), "not modelled"),
                      (snapshot(constants={}), "no strikes per charge"),
                      (None, "snapshot"), ({"effects": {}, "character_maxima": {}}, "not a charge-consuming")):
        with pytest.raises(ValueError, match=why):
            ch.plan(snap, "fire", ch.ChargeMethod(LABEL, 1))


def test_duration_is_the_first_strike_plus_each_further_strike_at_the_bonus_speed():
    use = ch.plan(snapshot(), "fire", ch.ChargeMethod(LABEL, 1))
    assert use.duration_us(FIRST_US) == -(-FIRST_US * (285 + 200) // 285) == 850_878
    assert ch.plan(snapshot(), "fire", ch.ChargeMethod(LABEL, 0)).duration_us(FIRST_US) == FIRST_US


# ---------------------------------------------------------------- the timed replay and the scorer

def test_a_charge_skill_is_refused_without_the_method_and_the_refusal_names_the_opt_in(charged):
    out = score(scorer(snapshot()))
    assert out.status == "refused" and "charge method" in out.reasons[0]
    assert "charges" not in out.as_dict()


def test_a_method_without_a_snapshot_is_refused(charged):
    out = score(scorer(None), ch.ChargeMethod(LABEL, 5))
    assert out.status == "refused" and "snapshot" in out.reasons[0] and out.rule.endswith("+charges")


def test_a_method_on_a_skill_that_consumes_no_charges_is_refused():
    out = score(scorer(snapshot()), ch.ChargeMethod(LABEL, 1))
    assert out.status == "refused" and "does not consume charges" in out.reasons[0]


def test_the_score_scales_damage_and_time_by_the_strikes(charged):
    sc_ = scorer(snapshot())
    zero = score(sc_, ch.ChargeMethod(LABEL, 0))
    five = score(sc_, ch.ChargeMethod(LABEL, 5))
    assert zero.status == five.status == "scored"
    assert zero.charges["strikes"] == 1 and five.charges["strikes"] == 11
    assert five.damage == 11 * zero.damage and five.charges["damage_per_strike"] == zero.damage
    assert five.average_hit == zero.average_hit
    assert five.rate == F(10 ** 6, ch.plan(snapshot(), "fire", ch.ChargeMethod(LABEL, 5)).duration_us(FIRST_US))
    assert five.dps == five.damage * five.rate and five.dps > zero.dps
    assert five.rule == zero.rule and five.rule.endswith("+charges")
    assert five.charges["method"] == LABEL and five.charges["charges"] == 5


def test_per_power_charge_rows_count_the_assumed_charges_and_a_conflicting_count_is_refused(charged):
    sc_ = scorer(snapshot())
    out = score(sc_, ch.ChargeMethod(LABEL, 5), counts={ch.COUNT: 3})
    assert out.status == "refused" and "differs from the charge method" in out.reasons[0]
    assert score(sc_, ch.ChargeMethod(LABEL, 5), counts={ch.COUNT: 5}).status == "scored"


def test_a_use_with_a_method_pays_its_mana_once_and_gains_on_every_strike(charged):
    """#388: the mana report and a charge method work together: one cost per use, one hit per strike."""
    gain = (("test", "mana_gain_per_target", 1),)
    zero, five = (score(scorer(snapshot(), mana=True), ch.ChargeMethod(LABEL, n), extra_stats=gain) for n in (0, 5))
    assert zero.status == five.status == "scored"
    assert five.survival["mana"]["cost_per_use"] == zero.survival["mana"]["cost_per_use"] > 0
    assert five.survival["mana"]["cost_per_second"] == pytest.approx(zero.survival["mana"]["cost_per_second"] * float(five.rate / zero.rate))
    assert five.survival["mana"]["on_hit"] == pytest.approx(zero.survival["mana"]["on_hit"] * 11 * float(five.rate / zero.rate))


def test_default_scores_are_unchanged_by_the_opt_in_code():
    plain = score(scorer())
    same = score(scorer(snapshot()))
    assert plain.status == "scored" and plain.digest == same.digest
    assert plain.charges is None and "charges" not in plain.as_dict() and "+charges" not in plain.rule


# ---------------------------------------------------------------- a P09 workload

def test_a_charge_skill_scores_and_runs_a_p09_workload_with_the_assumption_in_the_result(charged):
    sc_ = scorer(snapshot())
    enemy = w.enemy_profile(DENSE, DATA, RULES)
    five = sc_.score(tcs.build(nodes=(1,), charges=ch.ChargeMethod(LABEL, 5)), enemy)
    zero = sc_.score(tcs.build(nodes=(1,), charges=ch.ChargeMethod(LABEL, 0)), enemy)
    assert five.status == zero.status == "scored"
    with pytest.raises(ValueError, match="area mode"):
        w.BuildInputs.from_score(five, NOVA, "area")
    b = w.BuildInputs.from_score(five, NOVA, "contact", scored_against=DENSE.hash)
    assert isinstance(b, w.ChargedBuildInputs) and b.charges["strikes"] == 11 and b.charges["method"] == LABEL
    out = w.run(DENSE, b, DATA, RULES)
    assert out["build"]["charge_assumption"]["charges"] == 5 and out["tier"] == "G3M"
    assert any(line.startswith("charges:") for line in out["not_modeled"])
    assert out["build"]["damage_per_hit"] == int(five.damage)
    assert b.damage_per_hit > w.BuildInputs.from_score(zero, NOVA, "contact").damage_per_hit
    assert any("not a p09-flicker-v2 result" in line for line in out["not_modeled"])
    assert "not a p09-flicker-v2 result" in out["build"]["charge_assumption"]["scope"]
    assert any("raise the maximum" in line for line in out["not_modeled"])  # 5 charges, client base maximum 3
    assert not any("raise the maximum" in line for line in w.run(DENSE, w.BuildInputs.from_score(
        sc_.score(tcs.build(nodes=(1,), charges=ch.ChargeMethod(LABEL, 3)), enemy), NOVA, "contact"), DATA, RULES)["not_modeled"])


def test_a_workload_result_without_a_method_has_no_charge_keys():
    out = w.run(DENSE, w.BuildInputs(incoming.Defences(9000), NOVA, "area", 300_000, 15_000), DATA, RULES)
    assert "charge_assumption" not in out["build"] and not any(s.startswith("charges:") for s in out["not_modeled"])
