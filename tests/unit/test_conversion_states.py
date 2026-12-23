"""Conditions of the conversion, gain and penetration stats (#376): costs, Chill magnitude, Ward, Electrocute, declared states. Synthetic
snapshots; each expected value is worked out in the test."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import coverage_map as cm  # noqa: E402
import measure_conversion_digest as measure  # noqa: E402
import test_condition_derivations as tcd  # noqa: E402
import test_damage_matrix as tdm  # noqa: E402
import test_elemental_ailments as tel  # noqa: E402
from hit4_fixtures import damage, wear  # noqa: E402

from pob2opt.catalog import damage_conversion as dc  # noqa: E402
from pob2opt.combat import condition_states, conditions as cond, conversion, conversion_states as own, modifiers  # noqa: E402
from pob2opt.combat import uptime as up  # noqa: E402

KW = tcd.keywords()
COLD = "active_skill_base_physical_damage_%_to_convert_to_cold"
PER_CHILL = "non_skill_cold_damage_%_to_gain_as_fire_per_1%_chill_effect_on_enemy"
WARD, ELECTROCUTE, READIED = (
    "non_skill_base_all_damage_%_to_gain_as_fire_while_missing_ward", "physical_damage_%_to_gain_as_lightning_vs_electrocuted",
    "non_skill_base_all_damage_%_to_gain_as_physical_if_used_from_readied")


def derive(w, facts):
    scenario = up.Scenario(10)
    info = up.classify(w, 4)
    return info, cond.derive(info, facts, up.trigger_rates(1.0, 100, 0, False, scenario, 1.0, facts=facts), scenario, 10.0)


def test_costs_of_a_use_are_divided_and_the_rest_is_dropped():
    mana = {"mana": {"life_cost_per_use": 59}}
    facts = cond.Facts(KW, tags=frozenset({"Spell"}), survival=mana, ward={"cost_per_use": 149.0})
    assert derive("per 3 Life Cost", facts)[1][2]["count"] == 19
    assert derive("per 20 Life cost, up to 40%", facts)[1][2]["count"] == 2
    assert derive("per 50 Runic Ward Cost", facts)[1][2]["count"] == 2
    assert derive("for Spells which cost Life", facts)[1][0] == 1.0
    assert derive("for Spells which cost Life", cond.Facts(KW, tags=frozenset({"Attack"}), survival=mana))[1][0] == 0.0
    assert derive("for Spells which cost Life", cond.Facts(KW, tags=frozenset({"Spell"}), survival={"mana": {"life_cost_per_use": 0}}))[1][0] == 0.0


def test_costs_without_their_model_have_no_source():
    for w in ("per 3 Life Cost", "for Spells which cost Life", "per 50 Runic Ward Cost"):
        info, (u, basis, detail) = derive(w, cond.Facts(KW, tags=frozenset({"Spell"})))
        assert basis == "no source" and not u and not detail.get("count")
        assert condition_states.needs_mana_model(info) == ("Life" in w)


def test_chill_magnitude_is_weighted_by_the_time_chilled():
    chill = {"chance": 1.0, "duration_s": 8.0, "basis": "t", "magnitude_pct": 42.5}
    assert derive("per 1% Chill Magnitude on enemy", cond.Facts(KW, states={"chill": chill}))[1][2]["count"] == 42
    half = derive("per 1% Chill Magnitude on enemy", cond.Facts(KW, states={"chill": {**chill, "chance": 0.05}}))[1][2]
    assert half["count"] == int(half["uptime"] * 42.5) and 0 < half["uptime"] < 1
    assert derive("per 1% Chill Magnitude on enemy", cond.Facts(KW, states={"chill": {"chance": None, "reason": "why"}}))[1][1] == "no source"


def test_electrocuted_is_the_state_of_the_elemental_model():
    info, (u, basis, _) = derive("against Electrocuted Enemies", cond.Facts(KW, states={"electrocute": {"uptime": 0.25, "duration_s": 5.0, "basis": "t"}}))
    assert info == ("derived", "enemy state", "electrocute") and (u, basis) == (0.25, "sources")


def test_every_condition_of_the_vocabulary_is_read_or_named_with_its_owner():
    words = {w for leaves in dc.VOCAB.values() for leaf in leaves for w in leaf.requires if w != "per Level"}
    assert {w for w in words if not cm.evaluated_condition(w)} == {
        "while you have a Totem", "per Undead Minion", "per Curse on target", "for Sand Disks", "if one of your Minions has Revived Recently",
        "per Rune Socketed in Equipped Items", "for each time you've used a Skill that Requires Glory in the past 6 seconds"}
    for w in ("for Skills used while Readied", "while on Ignited Ground", "for Empowered Skills", "per Spirit Charge", "per ten percent missing Mana"):
        assert cm.declared_condition(w)
    for rx, *_ in own.COUNTS:
        assert modifiers.is_counted(rx.pattern.replace("\\", ""))
    for rx, *_ in own.STATES:
        assert not modifiers.is_counted(rx.pattern.replace("\\", ""))


def test_the_value_divides_intelligence_and_a_hundredth_is_dropped():
    hit = tdm.replace(tdm.HIT, conditions=frozenset({"with Unarmed Attacks"}), counts={"per 1 Intelligence": 199, "per ten percent missing Mana": 3})
    got = tdm.dm.read([("n", "non_skill_unarmed_damage_to_gain_as_fire_1%_per_X_intelligence", 20)], hit)
    assert got.gain["non_skill"]["physical", "fire"] == 9
    got = tdm.dm.read([("n", "non_skill_base_all_damage_%_to_gain_as_physical_per_10%_missing_mana_permyriad", 150)], hit)
    assert got.gain["non_skill"]["cold", "physical"] == 4  # trunc(3 x 150 / 100)


def test_the_conditions_weight_the_score(monkeypatch):
    """Both opt-ins on: the conversion model asks, the uptime model answers."""
    monkeypatch.setattr(tdm, "EXTRA", ((101, [(WARD, 40)]), (102, [(READIED, 30)])))
    sc = tcd.cs.ClientScorer(tdm.engine(tdm.snap()), damage(True)[0], None, {}, F(0), uptime=tcd.tcu.snap())
    sc.conditions = KW

    def build(*nodes):
        return tcd.cs.Build(class_name="Ranger", level=50, skill="fire", skill_level=1, items=(wear("Weapon 1", "bow1"),), rewards=None, nodes=nodes)

    ward = up.Scenario(10, stats=(("base_maximum_ward", 100, "test"),))
    off = float(sc.score(build(), tcd.bare()).dps)
    out = sc.score_uptime(build(101), tcd.bare(), ward)
    c = tcd.conds(out)["while missing Runic Ward"]
    assert out.reasons == () and c["basis"] == "sources" and 0 < c["uptime"] <= 1
    assert out.weighted_dps == pytest.approx(off * (1 + 0.4 * c["uptime"]))
    assert sc.score_uptime(build(101), tcd.bare(), up.Scenario(10)).weighted_dps == pytest.approx(off)
    word = "for Skills used while Readied"
    assert sc.score_uptime(build(102), tcd.bare(), up.Scenario(10)).weighted_dps == pytest.approx(off)
    held = sc.score_uptime(build(102), tcd.bare(), up.Scenario(10, declared={word: (0.5, "test")}))
    assert held.weighted_dps == pytest.approx(off * 1.15)


def test_the_chill_of_the_builds_own_hit_weights_the_score(monkeypatch):
    """From the elemental model to the weighted dps: magnitude, share of time and count are the ones of the hit."""
    monkeypatch.setattr(tdm, "EXTRA", ((103, [(PER_CHILL, 1)]), (104, [(COLD, 100)])))
    sc = tcd.cs.ClientScorer(tdm.engine(tdm.snap()), damage(True)[0], None, {}, F(0), uptime=tcd.tcu.snap())
    monkeypatch.setattr(tel, "THRESHOLD", 60)  # 22.5 cold a hit: the smallest Chill needs a threshold of 75 or less
    sc.conditions, sc.elemental = KW, tel.snap()
    seen = []
    real = sc._elemental
    monkeypatch.setattr(sc, "_elemental", lambda *a: seen.append(real(*a)) or seen[-1])

    def score(*nodes):
        b = tcd.cs.Build(class_name="Ranger", level=50, skill="fire", skill_level=1, items=(wear("Weapon 1", "bow1"),), rewards=None, nodes=nodes,
                         enemy_level=1)
        return sc.score_uptime(b, tcd.bare(), up.Scenario(10))

    word = "per 1% Chill Magnitude on enemy"
    out = score(103, 104)
    chill, c = seen[-1][3], tcd.conds(out)[word]
    assert chill["applies"] and chill["magnitude_on_hit"] > 0
    low, high = sorted((float(chill["magnitude_on_hit"]), float(chill["magnitude_on_crit"])))
    assert low <= c["magnitude_pct"] <= high and c["count"] == int(c["uptime"] * c["magnitude_pct"] + 1e-9) > 0
    assert out.weighted_dps > score(104).weighted_dps
    dry = score(103)  # no cold damage
    assert tcd.conds(dry)[word]["count"] == 0 and dry.weighted_dps == pytest.approx(score().weighted_dps)


def test_a_cost_per_minute_paid_with_life_counts_and_one_paid_with_mana_does_not():
    from pob2opt.combat import skill_timing_mods as tm

    def uptime(per_minute, *stats, flags=()):
        mods = tm.read([("passive:1", s, v) for s, v in stats], ("Spell",), False, flags)
        mana = {"mana": {"life_cost_per_use": tm.cost(0, mods)["life"], "life_drain_per_minute": tm.drain(per_minute, mods)["life"]}}
        return derive("for Spells which cost Life", cond.Facts(KW, tags=frozenset({"Spell"}), survival=mana))[1][0]
    assert (uptime(300, flags=("no_mana",)), uptime(0, flags=("no_mana",)), uptime(300)) == (1.0, 0.0, 0.0)
    assert uptime(300, ("spells_cost_life_instead_of_mana_%", 25)) == 1.0  # a share of it is enough


def test_a_ward_cost_above_the_maximum_is_named():
    for top, named in ((0, True), (100, False)):
        detail = derive("per 50 Runic Ward Cost", cond.Facts(KW, ward={"cost_per_use": 100, "maximum": top}))[1][2]
        assert detail["count"] == 2 and ("does not cover" in detail["note"]) == named


# ---------------------------------------------------------------- families and the digest measurement

@pytest.mark.parametrize("stat,want", [
    ("base_skill_cost_life_instead_of_mana_%", "skill timing: cooldown, duration, speed, cost"),
    ("base_skill_gain_es_cost_%_of_mana_cost", "skill timing: cooldown, duration, speed, cost"),
    ("maximum_life_%_to_convert_to_maximum_energy_shield", "life, mana and energy shield pools"),
    ("physical_damage_from_hits_%_taken_as_random_element", "damage taken, reflect and thorns"),
    ("damage_against_undead_+%", "damage scaling and elemental rules"),
    ("critical_strikes_penetrates_%_elemental_resistances_while_affected_by_zealotry", cm.CONVERSION),
    ("non_skill_base_all_damage_%_to_gain_as_fire", cm.CONVERSION),
    ("base_reduce_enemy_fire_resistance_%", cm.FAMILIES[0][0]),
])
def test_misfiled_stats_take_the_family_of_their_owner(stat, want):
    if stat.startswith("base_reduce"):  # not a stat of this family's words: the table must not touch it
        assert not any(rx.search(stat) for rx, _ in cm.REFILED)
    else:
        assert cm.family_of(stat)[0] == want


def test_refiled_families_exist_and_keep_real_conversion_stats():
    assert {f for _, f in cm.REFILED} <= set(cm.FAMILY_PACKAGE)
    moved = [s for s in dc.VOCAB if cm.family_of(s)[0] != cm.CONVERSION and any(rx.search(s) for rx, _ in cm.REFILED)
             and next(f for f, _, rx in cm.FAMILIES if rx.search(s)) == cm.CONVERSION]
    assert moved == []


def test_each_rule_of_the_measurement_changes_a_hit_that_uses_it():
    """The digest does not move because no case has these rows, not because the variants do nothing."""
    ranges = {"physical": (100, 100)}
    split = [(f"SkillPhysicalDamageConvertTo{t}", 40) for t in ("Fire", "Cold", "Lightning")]
    gain = [("SkillPhysicalDamageConvertToCold", 80), ("PhysicalDamageGainAsFire", 50)]
    for rows in (split, gain):
        assert measure.variant()(ranges, rows) == conversion.apply(ranges, rows)
    assert measure.variant(lost=True)(ranges, split) != measure.variant()(ranges, split)
    odd = [("SkillPhysicalDamageConvertToFire", 90), ("SkillPhysicalDamageConvertToCold", 54)]  # 90 of 144: 62 in 32 bits, 63 exact
    assert measure.variant(floats=True)(ranges, odd) != measure.variant()(ranges, odd)
    assert measure.variant(base=True)(ranges, gain) != measure.variant()(ranges, gain)
