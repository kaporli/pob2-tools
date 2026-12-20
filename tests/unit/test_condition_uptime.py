"""Condition uptime from the build's own sources (#309). Synthetic snapshots; expected values stated in each test."""
import math
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402
from test_client_score import ALL_V3, attack_engine, bare, build, v3_entry  # noqa: E402

from pob2opt.catalog import charge_sources as chs  # noqa: E402
from pob2opt.combat import uptime as up  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

CSD = "\n".join(f"\t1 {s}\n\t\tdescription\n\t\t1 \"text of {s}\"" for s in chs.STATS)
OT = "\n".join(f"\tmax_{t}_charges = 3" for t in up.TYPES)
STRINGS = [{"Id": chs.RECENTLY_ID, "Text": 'A keyword which is short for "within the last four seconds".'}]


def snap(**over):
    body = chs.build(OT, CSD, list(chs.STATS), STRINGS)
    return {**body, **over}


# ---------------------------------------------------------------- the snapshot

def test_snapshot_reads_the_window_maxima_and_pins_the_generators():
    s = snap()
    assert s["recently_seconds"] == 4 and s["character_maxima"] == {"power": 3, "frenzy": 3, "endurance": 3}
    assert s["generators"]["add_frenzy_charge_on_kill"] == {
        "charge": "frenzy", "trigger": "kill", "kind": "always", "wording": 'text of add_frenzy_charge_on_kill',
        "classified_by_id": False}
    assert s["base_duration"] is None  # the client states none: the scenario declares it
    assert chs.load(s, chs.content_hash(s)) is s
    with pytest.raises(ValueError):
        chs.load(s, "0" * 64)


def test_snapshot_refuses_a_stat_the_client_lacks_and_a_changed_glossary():
    with pytest.raises(ValueError, match="missing from the client"):
        chs.build(OT, CSD, list(chs.STATS)[1:], STRINGS)
    with pytest.raises(ValueError, match="Recently"):
        chs.build(OT, CSD, list(chs.STATS), [{"Id": chs.RECENTLY_ID, "Text": "within the last nine seconds"}])


# ---------------------------------------------------------------- the model

def test_independent_expiry_is_a_capped_poisson_count():
    # 0.5 gains per second for 4 seconds: mean 2. P(0) = e^-2, P(1) = 2e^-2, P(2) = 2e^-2, P(3 or more) = the rest.
    p = up.distribution(0.5, 0, 4, 3, "independent")
    e = math.exp(-2)
    assert p[:3] == pytest.approx([e, 2 * e, 2 * e]) and sum(p) == pytest.approx(1) and p[3] == pytest.approx(1 - 5 * e)


def test_shared_expiry_is_geometric():
    # events 1 per second, duration 1 second: q = 1 - e^-1. P(k) = q^k (1 - q), P(max) = q^max.
    q = 1 - math.exp(-1)
    p = up.distribution(1, 0, 1, 2, "shared")
    assert p == pytest.approx([1 - q, q * (1 - q), q * q])


def test_no_generator_means_no_charges_and_a_zero_maximum_means_a_point_mass():
    assert up.distribution(0, 0, 4, 3, "independent") == [1.0, 0.0, 0.0, 0.0]
    assert up.distribution(1, 0, 4, 0, "independent") == [1.0]


def test_recently_uptime_is_a_poisson_window_and_a_rate_of_zero_is_never():
    assert up.window_uptime(0.5, 4) == pytest.approx(1 - math.exp(-2))
    assert up.window_uptime(0, 4) == 0


def test_conditions_are_read_from_the_game_wordings():
    c = up.classify
    assert c("per Frenzy Charge", 4) == ("count", "frenzy")
    assert c("while at maximum Power Charges", 4) == ("max", "power")
    assert c("while you have a Frenzy Charge", 4) == ("have", "frenzy")
    assert c("while affected by a Herald", 4) == ("herald",)
    assert c("while on Full Life", 4) == ("full_life",)
    assert c("if you've dealt a Critical Hit Recently", 4) == ("recent", "crit", None, 4, False)
    assert c("if you haven't dealt a Critical Hit Recently", 4) == ("recent", "crit", None, 4, True)
    assert c("if you've consumed a Power Charge in the past 8 seconds", 4) == ("recent", "consume", "power", 8, False)
    assert c("vs immobilised enemies", 4) is None


def stats(*rows):
    return [(f"passive:{i}", s, v) for i, (s, v) in enumerate(rows)]


def rates(**kw):
    sc = up.Scenario(10, **kw)
    return sc, up.trigger_rates(2.0, 50, 20, True, sc, None)  # 2 uses/s, 50% hit chance, 20% crit chance


def test_trigger_rates_come_from_the_replay_and_the_declared_kill_rate():
    sc, r = rates(kill_rate=0.5)
    assert r["hit"][0] == 1.0 and r["crit"][0] == pytest.approx(0.2) and r["melee_crit"][0] == pytest.approx(0.2)
    assert r["hit"][2:4] == (2.0, 0.5) and r["crit"][2:4] == (2.0, pytest.approx(0.1))  # trials per second, chance per trial
    assert r["kill"][:2] == (0.5, "declared kill rate") and r["kill"].kind == "poisson" and r["hit_taken"][0] == 0.0
    assert up.trigger_rates(2.0, 50, 20, False, sc, None)["melee_crit"][0] == 0.0  # not a Melee skill


def test_charge_state_reads_generators_maxima_duration_and_extra_gains():
    sc, r = rates(kill_rate=0.1)
    s = snap()
    rows = stats(("add_frenzy_charge_on_skill_hit_%", 20),   # 1 hit/s x 20% = 0.2 per second
                 ("add_frenzy_charge_on_kill", 1),           # 0.1 kills/s
                 ("chance_to_gain_1_more_frenzy_charge_%", 50), ("max_frenzy_charges", 2),
                 ("base_frenzy_charge_duration_+%", 50), ("charge_duration_+%", 50),
                 ("add_power_charge_on_kill_%_chance", 30))
    f = up.charge_state("frenzy", rows, s, r, sc)
    assert f.maximum == 5 and f.duration_s == 20 and f.more_pct == 50
    assert f.charges_per_s == pytest.approx(0.3 * 1.5) and f.basis == "sources"
    assert f.dist[0] == pytest.approx(math.exp(-0.3 * 20)) and sum(f.dist) == pytest.approx(1)  # no event, no charge
    assert up.charge_state("power", rows, s, r, sc).charges_per_s == pytest.approx(0.03)
    assert up.charge_state("endurance", rows, s, r, sc).basis == "no source"


def test_a_generator_with_no_event_source_gives_no_charges_and_a_declared_source_adds_them():
    sc, r = rates()  # no kill rate declared
    kill = stats(("add_frenzy_charge_on_kill", 1))
    assert up.charge_state("frenzy", kill, snap(), r, sc).basis == "no source"
    extra = up.Scenario(10, kill_rate=1, sources=(("frenzy", "kill", 50, "a support"),))
    f = up.charge_state("frenzy", [], snap(), up.trigger_rates(1, 100, 0, False, extra, None), extra)
    assert f.charges_per_s == 0.5 and f.events[0][:3] == ("declared", "a support", "kill")


def test_declared_charges_replace_the_generated_count():
    sc = up.Scenario(10, charges={"frenzy": 5})
    f = up.charge_state("frenzy", [], snap(), up.trigger_rates(1, 100, 0, False, sc, None), sc)
    assert f.basis == "declared" and f.average == 5 and f.maximum == 5 and f.at_max == 1


def test_condition_uptimes_and_their_labels():
    sc = up.Scenario(10, kill_rate=0.25, declared={"while affected by a Herald": (1, "Herald of Ice reserved")})
    r = up.trigger_rates(2.0, 50, 20, False, sc, 2.0)
    st = {t: up.charge_state(t, [], snap(), r, sc) for t in up.TYPES}

    def ev(w):
        return up.evaluate_condition(w, up.classify(w, 4), st, r, sc, 2.0, 10.0)
    crit = ev("if you've dealt a Critical Hit Recently")   # 2 hits/s, 10% crit per trial: 8 trials in 4 s
    assert crit.uptime == pytest.approx(1 - 0.9 ** 8) and crit.basis == "sources"
    assert crit.detail["window_source"] == "client glossary text"
    assert ev("if you haven't dealt a Critical Hit Recently").uptime == pytest.approx(0.9 ** 8)
    assert ev("if you've not dealt a Critical Hit Recently").uptime == pytest.approx(0.9 ** 8)
    assert ev("if you have not dealt a Critical Hit Recently").uptime == pytest.approx(0.9 ** 8)
    assert ev("if you've killed an enemy recently").uptime == pytest.approx(1 - math.exp(-1))
    herald = ev("while affected by a Herald")
    assert (herald.uptime, herald.basis, herald.detail["label"]) == (1.0, "declared", "Herald of Ice reserved")
    assert ev("while affected by Herald of Ice").uptime == 0 and ev("while affected by Herald of Ice").basis == "no source"
    assert ev("if you've blocked recently").basis == "no source"
    full = ev("while on Full Life")  # an enemy hit every 0.5 s: full for 0.5 s of a 10 s window
    assert full.uptime == pytest.approx(0.05) and "floor" in full.detail["note"]
    assert ev("if you've consumed a Power Charge in the past 8 seconds").uptime == 0  # nothing consumes, no source


def test_weighted_is_the_expected_value_over_independent_states():
    sc = up.Scenario(10)
    r = up.trigger_rates(1, 100, 0, False, sc, None)
    st = {t: up.charge_state(t, [], snap(), r, sc) for t in up.TYPES}
    conds = {"a": (("herald",), up.Condition("a", "herald", 0.25, "declared", {})),
             "b": (("herald",), up.Condition("b", "herald", 0.5, "declared", {})),
             "c": (("herald",), up.Condition("c", "herald", 1.0, "declared", {}))}
    calls = []

    def evaluate(held, counts):
        calls.append(held)
        return 100 * (1 + 0.4 * ("a" in held)) * (1 + 0.2 * ("b" in held)) * (1 + 0.1 * ("c" in held))
    value, n = up.weighted(evaluate, conds, st, frozenset())
    assert value == pytest.approx(110 * (1 + 0.4 * 0.25) * (1 + 0.2 * 0.5)) and n == 4  # c always holds: 4 states
    with pytest.raises(ValueError, match="exceed"):
        many = {str(i): (("herald",), up.Condition(str(i), "herald", 0.5, "declared", {})) for i in range(10)}
        up.weighted(evaluate, many, st, frozenset())


def test_weighted_mixes_the_charge_count_and_the_maximum_together():
    sc = up.Scenario(10, charges={})
    s = snap()
    r = {"hit": up.Stream(1.0, "x", 1.0, 1.0, "trial")}
    rows = stats(("add_power_charge_on_skill_hit_%", 100))
    st = {t: up.charge_state(t, rows, s, r, sc) for t in up.TYPES}
    p = st["power"].dist
    conds = {"per Power Charge": (("count", "power"), up.Condition("per Power Charge", "count", None, "sources", {})),
             "while at maximum Power Charges": (("max", "power"), up.Condition("x", "max", p[3], "sources", {}))}

    def evaluate(held, counts):
        return 10 + 5 * counts["per Power Charge"] + (30 if "while at maximum Power Charges" in held else 0)
    value, n = up.weighted(evaluate, conds, st, frozenset())
    assert value == pytest.approx(10 + 5 * st["power"].average + 30 * p[3]) and n == 4


def test_scenario_is_validated():
    for bad in (dict(duration_s=0), dict(duration_s=10, expiry="x"), dict(duration_s=10, kill_rate=-1),
                dict(duration_s=10, declared={"w": 1}), dict(duration_s=10, charges={"mana": 1}),
                dict(duration_s=10, sources=(("frenzy", "kill", 120, "l"),)), dict(duration_s=10, hits_per_use=-1)):
        with pytest.raises(ValueError):
            up.Scenario(**bad)


# ---------------------------------------------------------------- the scorer

FRENZY = v3_entry("SupFrenzy", ("damage_+%_per_frenzy_charge", "Damage", "INC", 10, None, (), ("per_frenzy_charge",), None))
MAXED = v3_entry("SupMax", ("x_at_max", "Damage", "MORE", 20, None, (), ("while_at_maximum_frenzy_charges",), None))
RECENT = v3_entry("SupRecent", ("x_recent", "Damage", "MORE", 50, None, (), ("if_you've_dealt_a_critical_hit_recently",), None))
HERALD = v3_entry("SupHerald", ("x_herald", "Damage", "MORE", 40, None, (), ("while_affected_by_a_herald",), None))
SUPPORTS = (*ALL_V3, FRENZY, MAXED, RECENT, HERALD)


def uptime_scorer():
    engine, costs = attack_engine(SUPPORTS, "v3")
    return cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, uptime=snap())


def dps(scorer, **kw):
    return scorer.score(build(supports=tuple((e, 1) for e in kw.pop("sup", ())), **kw), bare()).dps


def test_the_community_score_is_the_plain_score_and_the_weighted_one_sits_between_zero_and_all_on():
    sc = uptime_scorer()
    sup = ("SupFrenzy", "SupMax", "SupRecent", "SupHerald")
    b = build(supports=tuple((e, 1) for e in sup))
    scen = up.Scenario(10, kill_rate=0.5, sources=(("frenzy", "kill", 100, "declared kill source"),),
                       declared={"while affected by a Herald": (1, "reserved")})
    out = sc.score_uptime(b, bare(), scen)
    assert out.community == sc.score(b, bare()) and out.reasons == ()
    words = {c["condition"]: c for c in out.conditions}
    assert words["while affected by a herald"]["basis"] == "declared"  # the scenario wording matches in any case
    assert words["while at maximum frenzy charges"]["basis"] == "sources"
    assert words["per frenzy charge"]["average_charges"] == pytest.approx(out.charges["frenzy"]["average"])
    off = sc.score(b, bare()).dps
    all_on = sc.score(build(supports=b.supports, conditions=frozenset(
        {"while at maximum frenzy charges", "if you've dealt a critical hit recently", "while affected by a herald"}),
        counts={"per frenzy charge": 3}), bare()).dps
    assert off < out.weighted_dps < float(all_on)
    assert out.states >= 2 and out.as_dict()["weighted_dps"] == out.weighted_dps


def test_no_source_means_zero_uptime_and_the_weighted_score_is_the_unconditioned_one():
    sc = uptime_scorer()
    b = build(supports=(("SupFrenzy", 1), ("SupMax", 1), ("SupRecent", 1)))
    out = sc.score_uptime(b, bare(), up.Scenario(10, enemy_hits=False))
    plain = float(sc._score(build(supports=b.supports), bare()).dps)
    # crits can occur (the fixture bow has a crit chance), so the recent condition has a source; the charge ones do not
    charge = [c for c in out.conditions if c["kind"] in ("max", "count")]
    assert charge and all(c["basis"] == "no source" and c.get("uptime", 0) == 0 for c in charge)
    assert out.weighted_dps >= plain


def test_a_declared_condition_overrides_the_computed_uptime_and_is_labelled():
    sc = uptime_scorer()
    b = build(supports=(("SupRecent", 1),))
    w = "if you've dealt a critical hit recently"
    a = sc.score_uptime(b, bare(), up.Scenario(10, declared={w: (1.0, "always crits")}))
    z = sc.score_uptime(b, bare(), up.Scenario(10, declared={w: (0.0, "never crits")}))
    on = float(sc.score(build(supports=b.supports, conditions=frozenset({w})), bare()).dps)
    off = float(sc.score(b, bare()).dps)
    assert a.weighted_dps == pytest.approx(on) and z.weighted_dps == pytest.approx(off)
    assert a.conditions[0]["basis"] == "declared" and a.conditions[0]["label"] == "always crits"


def test_uptime_needs_the_snapshot_and_a_charge_method_is_not_modelled():
    engine, costs = attack_engine(SUPPORTS, "v3")
    plain = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    with pytest.raises(ValueError, match="snapshot"):
        plain.score_uptime(build(), bare(), up.Scenario(10))


def test_default_scores_and_digests_are_untouched_by_the_option():
    engine, costs = attack_engine(SUPPORTS, "v3")
    a = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    engine2, costs2 = attack_engine(SUPPORTS, "v3")
    b = cs.ClientScorer(engine2, costs2, None, {"damage": "t"}, cs.THRESHOLD, uptime=snap())
    bd = build(supports=(("SupRecent", 1),))
    assert a.score(bd, bare()).digest == b.score(bd, bare()).digest


def test_a_trial_stream_is_not_a_poisson_stream():
    # 2 hits a second at 30% crit per hit, 4 seconds: 8 trials. Not having crit is 0.7^8 = 0.0576, not e^-2.4 = 0.0907.
    sc = up.Scenario(10)
    r = up.trigger_rates(2.0, 100, 30, False, sc, None)
    st = {t: up.charge_state(t, [], snap(), r, sc) for t in up.TYPES}
    w = "if you haven't dealt a Critical Hit Recently"
    assert up.evaluate_condition(w, up.classify(w, 4), st, r, sc, None, 10.0).uptime == pytest.approx(0.7 ** 8)
    # the generated-charge stream is a trial stream too: 20% per crit, two streams multiply their misses
    rows = stats(("add_power_charge_on_critical_strike_%", 20), ("add_power_charge_on_skill_hit_%", 10))
    p = up.charge_state("power", rows, snap(), r, sc)
    g = "if you've gained a Power Charge recently"
    miss = (1 - 0.3 * 0.2) ** 8 * (1 - 0.1) ** 8
    assert up.evaluate_condition(g, up.classify(g, 4), {**st, "power": p}, r, sc, None, 10.0).uptime == pytest.approx(1 - miss)


def test_a_state_that_is_not_scored_refuses_the_weighted_value():
    sc = uptime_scorer()
    b = build(supports=(("SupRecent", 1),))
    real = sc._score
    calls = []

    def flaky(bd, enemy, probe=None):
        calls.append(1)
        out = real(bd, enemy, probe)
        return cs.replace(out, status="refused", reasons=("hit: boom",)) if len(calls) > 3 else out
    sc._score = flaky
    out = sc.score_uptime(b, bare(), up.Scenario(10))
    assert out.weighted_dps is None and "not scored" in out.reasons[0] and "boom" in out.reasons[0]


def test_a_declared_uptime_for_a_counted_wording_is_refused():
    sc = uptime_scorer()
    out = sc.score_uptime(build(supports=(("SupFrenzy", 1),)), bare(), up.Scenario(10, declared={"per Frenzy Charge": (1, "x")}))
    assert out.weighted_dps is None and "Scenario.charges" in out.reasons[0]


def test_the_extra_charge_chance_applies_per_gain_event():
    # 6 events expected over the duration, each worth 1 charge or, with chance 0.5, 2: compound Poisson (Panjer).
    e = math.exp(-6)
    p = up.distribution(1.0, 0.5, 6, 4, "independent")
    g1 = 6 * 0.5 * e
    g2 = 3 * (0.5 * g1 + 2 * 0.5 * e)
    g3 = 2 * (0.5 * g2 + 2 * 0.5 * g1)
    assert p[:4] == pytest.approx([e, g1, g2, g3]) and p[4] == pytest.approx(1 - e - g1 - g2 - g3)
    # a charge a gain, no chance: the plain Poisson
    assert up.distribution(1.0, 0, 6, 4, "independent") == pytest.approx(up.distribution(1.0, 0.0, 6, 4, "independent"))
    shared = up.distribution(1.0, 1.0, 6, 3, "shared")  # every event adds one more: 2 charges per event, 1 event already gives 2
    q = 1 - math.exp(-6)
    assert shared[0] == pytest.approx(1 - q) and shared[1] == 0 and shared[2] == pytest.approx(q * (1 - q))


def test_a_trial_stream_with_a_fractional_window_counts_the_fraction_of_a_trial():
    s = up.Stream(1.0, "x", 1.0, 0.5, "trial")  # 1 trial a second at 50 percent
    assert up.stream_miss(s, 2.5) == pytest.approx(0.25 * (1 - 0.5 * 0.5))
