"""Charge generators from supports, soul cores, mods and periodic stats, the added triggers, and charge-consuming skills under
uptime (#309 follow-up). Synthetic snapshots; expected values stated in each test."""
import math
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402
from test_charge_skills import charged, snapshot as charge_snapshot  # noqa: E402,F401
from test_client_score import attack_engine, bare, build, wear  # noqa: E402
from test_condition_uptime import SUPPORTS, snap, stats  # noqa: E402

from pob2opt.catalog import charge_sources as chs  # noqa: E402
from pob2opt.combat import charges as ch  # noqa: E402
from pob2opt.combat import uptime as up  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

RIPOSTE = "consume_parry_debuff_on_hit_to_gain_X_frenzy_charges"
GREENTUSK = "local_unique_greentusk"


def rates_for(sc, **kw):
    return up.trigger_rates(2.0, 50, 20, True, sc, None, **kw)


# ---------------------------------------------------------------- the snapshot sections

def tables():
    ids = ["a", RIPOSTE, "chance_to_gain_1_more_charge_%", GREENTUSK, "max_power_charges", "charge_skip_consume_chance_%"]
    return ids, {
        "GrantedEffects": [{"Id": "SupRip", "IsSupport": True, "StatSet": 0}, {"Id": "Active", "IsSupport": False, "StatSet": 0},
                           {"Id": "SupNone", "IsSupport": True, "StatSet": 1}],
        "GrantedEffectStatSets": [{"ConstantStats": [0, 1], "ConstantStatsValues": [9, 1]},
                                  {"ConstantStats": [0], "ConstantStatsValues": [9]}],
        "Mods": [{"Id": "GreentuskUnique", **{f"Stat{k}": None for k in range(2, 6)}, "Stat1": 3,
                  **{f"Stat{k}Value": None for k in range(2, 6)}, "Stat1Value": [1, 1]},
                 {"Id": "Plain", **{f"Stat{k}": None for k in range(1, 6)}, **{f"Stat{k}Value": None for k in range(1, 6)}}],
        "SoulCoreStats": [{"SoulCore": 0, "Stats": [4, 0], "StatsValues": [1, 5]}],
        "SoulCores": [{"BaseItemType": 0}], "BaseItemTypes": [{"Id": "Metadata/Items/SoulCores/Core"}]}


def test_sources_read_supports_mods_and_soul_cores_from_the_tables():
    ids, t = tables()
    got = chs.sources(ids, t)
    assert got["supports"] == {"SupRip": [[RIPOSTE, 1]]}  # only a support, only the stats of the module
    assert got["mods"] == {"GreentuskUnique": [[GREENTUSK, [1, 1]]]}
    assert got["soul_cores"] == {"Metadata/Items/SoulCores/Core": [["max_power_charges", 1]]}
    assert chs.sources(ids, None) == {"supports": {}, "mods": {}, "soul_cores": {}}


def test_added_stats_are_in_the_pinned_lists():
    g = chs.GENERATORS
    assert g["chance_to_gain_endurance_charge_on_block_%"] == ("endurance", "block", "chance")
    assert g["add_frenzy_charge_when_hit_%"] == ("frenzy", "hit_taken", "chance")
    assert g["chance_to_gain_endurance_charge_on_bow_crit_%"] == ("endurance", "bow_crit", "chance")
    assert g["chance_to_gain_endurance_charge_on_armour_break_%"] == ("endurance", "armour_break", "chance")
    assert g["add_frenzy_charge_on_enemy_block"] == ("frenzy", "enemy_block", "always")
    assert g["add_power_charge_when_kill_shocked_enemy"] == ("power", "kill_shocked", "always")
    assert g["add_frenzy_charge_on_consuming_corpse_%_chance"] == ("frenzy", "corpse", "chance")
    assert g[RIPOSTE] == ("frenzy", "consume_parried", "count")
    assert chs.PERIODIC["body_armour_implicit_gain_frenzy_charge_every_x_ms"] == "frenzy"
    assert chs.SKIP["base_power_charge_skip_consume_chance_%"] == "power" and chs.SKIP["charge_skip_consume_chance_%"] == "all"
    assert "virtual_cannot_consume_power_frenzy_endurance_charges" in chs.CANNOT_CONSUME


# ---------------------------------------------------------------- triggers and periodic generators

def test_added_triggers_use_declared_events_and_the_weapon_for_bow_crits():
    sc = up.Scenario(10, events={"block": 0.5, "armour_break": 0.25, "corpse": 1.0})
    r = rates_for(sc)
    s = snap()
    rows = stats(("chance_to_gain_endurance_charge_on_block_%", 40), ("chance_to_gain_endurance_charge_on_armour_break_%", 100),
                 ("chance_to_gain_endurance_charge_on_bow_crit_%", 100), ("add_frenzy_charge_on_consuming_corpse_%_chance", 50),
                 ("add_frenzy_charge_on_enemy_block", 1), ("add_power_charge_when_kill_shocked_enemy", 1))
    e = up.charge_state("endurance", rows, s, r, sc)
    assert e.charges_per_s == pytest.approx(0.5 * 0.4 + 0.25)  # not a Bow attack: no bow crits
    assert up.charge_state("endurance", rows, s, rates_for(sc, bow=True), sc).charges_per_s == pytest.approx(0.45 + 0.2)
    assert up.charge_state("frenzy", rows, s, r, sc).charges_per_s == pytest.approx(0.5)  # corpse 1 per s x 50%; enemy block: no source
    assert up.charge_state("power", rows, s, r, sc).basis == "no source"


def test_periodic_generator_is_a_regular_stream():
    s = snap()
    sc = up.Scenario(10)
    rows = stats(("body_armour_implicit_gain_frenzy_charge_every_x_ms", 2000))
    f = up.charge_state("frenzy", rows, s, rates_for(sc), sc)
    assert f.charges_per_s == pytest.approx(0.5) and f.events[0][2] == "periodic"
    # one charge every 2 s: a 4 s window holds exactly 2 gains, so "gained a Frenzy Charge recently" is always true
    assert f.gain_uptime(4) == pytest.approx(1.0)
    assert f.gain_uptime(1) == pytest.approx(0.5)  # a 1 s window catches a gain half of the time (random phase)
    assert f.dist[0] == pytest.approx(math.exp(-0.5 * 10))


def test_additional_charge_chance_of_any_type_and_value_of_counted_generators():
    s = snap()
    sc = up.Scenario(10, kill_rate=1.0)
    rows = stats((RIPOSTE, 3), ("add_frenzy_charge_on_kill", 1), ("chance_to_gain_1_more_charge_%", 30))
    sc = up.Scenario(10, kill_rate=1.0, events={"consume_parried": 0.5})
    f = up.charge_state("frenzy", rows, s, rates_for(sc), sc)
    assert f.more_pct == 30 and f.charges_per_s == pytest.approx((1.0 + 0.5 * 3) * 1.3)  # 3 charges per consume


def test_skip_consume_and_the_cannot_consume_flag():
    s = snap()
    rows = stats(("base_power_charge_skip_consume_chance_%", 10), ("power_charge_skip_consume_chance_%", 15),
                 ("charge_skip_consume_chance_%", 25), ("base_frenzy_charge_skip_consume_chance_%", 40))
    keep, cannot, parts = up.skip_consume(rows, s, "power")
    assert keep == pytest.approx(0.5) and not cannot and len(parts) == 3
    assert up.skip_consume(rows, s, "frenzy")[0] == pytest.approx(0.65)
    assert up.skip_consume(rows + stats(("cannot_consume_power_frenzy_endurance_charges", 1)), s, "power")[:2] == (1.0, True)
    assert up.skip_consume(stats(("charge_skip_consume_chance_%", 80), ("charge_skip_consume_chance_%", 80)), s, "power")[0] == 1.0


# ---------------------------------------------------------------- the owner's example: Greentusk with Frenzied Riposte

def test_greentusk_and_frenzied_riposte_generate_a_frenzy_charge_on_every_hit(monkeypatch):
    # Client facts: the support SupportFrenziedRipostePlayer has the constant stat consume_parry_debuff_on_hit_to_gain_X_frenzy_charges
    # = 1 ("Consumes Parried on Hit to grant 1 Frenzy Charge"); the unique mod GreentuskUnique has local_unique_greentusk ("All Hits
    # count as Consuming the Parried Debuff while in your Main Hand"). Together every hit that lands on a Parried enemy grants one.
    real = tcs.gear2

    def gear():
        g = real()
        g["mods"].append({"id": "GreentuskUnique", "level": 1, "granted": False, "stats": [[GREENTUSK, [1, 1]]]})
        return g
    monkeypatch.setattr(tcs, "gear2", gear)
    engine, costs = attack_engine(SUPPORTS, "v3")
    s = snap(supports={"SupFrenzy": [[RIPOSTE, 1]]})
    sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, uptime=s)
    scen = up.Scenario(10)
    worn = (wear("Weapon 1", "bow1", ("GreentuskUnique", [1])),)
    with_both = sc.score_uptime(build(items=worn, supports=(("SupFrenzy", 1),)), bare(), scen)
    f = with_both.charges["frenzy"]
    gen = f["generators"][0]
    assert (gen["trigger"], gen["stat"]) == ("consume_parried", RIPOSTE) and gen["source"] == "support:SupFrenzy"
    assert gen["rate_basis"].startswith("hits count as consuming Parried") and "1.0 (assumed default" in gen["rate_basis"]
    hits = gen["events_per_s"]  # 2 uses per second at 100 percent to hit in the fixture: one Frenzy Charge per landed hit
    assert hits == pytest.approx(float(with_both.community.rate) * with_both.community.hit_pct / 100)
    assert f["basis"] == "sources" and f["average"] > 2.5  # 3 maximum; with a charge a hit the count sits near the maximum
    # The support alone (no Greentusk): nothing consumes Parried, so no charges unless the scenario declares the consumption.
    alone = sc.score_uptime(build(supports=(("SupFrenzy", 1),)), bare(), scen)
    assert alone.charges["frenzy"]["basis"] == "no source"
    declared = sc.score_uptime(build(supports=(("SupFrenzy", 1),)), bare(), up.Scenario(10, events={"consume_parried": 0.2}))
    assert declared.charges["frenzy"]["generators"][0]["events_per_s"] == pytest.approx(0.2)
    assert declared.charges["frenzy"]["generators"][0]["rate_basis"] == "declared"
    # The charges raise the damage of the per frenzy charge row: the weighted score beats the one with no source
    assert [c["condition"] for c in with_both.conditions] == ["per frenzy charge"]
    assert with_both.weighted_dps > alone.weighted_dps
    # Greentusk without the support: nothing to grant the charge.
    only_unique = sc.score_uptime(build(items=worn), bare(), scen)
    assert not only_unique.charges or only_unique.charges.get("frenzy", {}).get("basis", "no source") == "no source"


def test_soul_core_mods_and_scenario_stats_are_read_like_worn_mods(monkeypatch):
    engine, costs = attack_engine(SUPPORTS, "v3")
    s = snap(soul_cores={"core1": [["add_frenzy_charge_on_skill_hit_%", 100], ["max_frenzy_charges", 2]]})
    sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, uptime=s)
    item = {**wear("Weapon 1", "bow1"), "soul_cores": ["core1"]}
    out = sc.score_uptime(build(items=(item,), supports=(("SupFrenzy", 1),)), bare(),
                          up.Scenario(10, stats=(("max_frenzy_charges", 1, "declared jewel"),)))
    f = out.charges["frenzy"]
    assert f["maximum"] == 6 and {p[0] for p in f["maximum_parts"]} == {"Character.ot base", "soul_core:core1", "declared:declared jewel"}
    assert f["generators"][0]["source"] == "soul_core:core1"


# ---------------------------------------------------------------- a charge-consuming skill

def poisson_row(mean):
    return lambda k: ([(up.Stream(mean, "x", None, None, "poisson"), 1.0, 1)], 1, 1.0)


def test_chain_with_no_carry_over_is_the_generated_count():
    # Nothing is kept and generation does not depend on the count: the next count is Poisson(0.5) capped at 3.
    pi = up.consume_chain(3, 0.0, 15, poisson_row(0.5), 0)
    e = math.exp(-0.5)
    assert pi == pytest.approx([e, 0.5 * e, 0.125 * e, 1 - e * (1 + 0.5 + 0.125)])


def test_chain_keeps_charges_with_a_skip_chance_and_ages_them_with_the_use_time():
    base = up.consume_chain(5, 0.0, 15, poisson_row(1.0), 0)
    kept = up.consume_chain(5, 0.5, 15, poisson_row(1.0), 0)
    never = up.consume_chain(5, 1.0, 15, poisson_row(1.0), 0)
    mean = lambda p: sum(k * x for k, x in enumerate(p))  # noqa: E731
    assert mean(base) < mean(kept) < mean(never)
    # a use as long as the duration: nothing kept survives it, so keeping changes nothing
    long = up.consume_chain(5, 1.0, 1.0, lambda k: ([(up.Stream(1.0, "x", None, None, "poisson"), 1.0, 1)], 1, 1.0), 0)
    assert long == pytest.approx(up.consume_chain(5, 0.0, 1.0, lambda k: ([(up.Stream(1.0, "x", None, None, "poisson"), 1.0, 1)], 1, 1.0), 0))


def test_a_trial_per_strike_saturates_and_extra_charge_chance_adds():
    hit = up.Stream(1.0, "x", 1.0, 1.0, "trial")
    full = up.consume_chain(5, 0.0, 15, lambda k: ([(hit, 1.0, 1)], 1 + 2 * k, 0.5), 0)
    assert full == pytest.approx([0, 0, 0, 0, 0, 1.0])  # 1 + 2k strikes at 100 percent: 0 -> 1 -> 3 -> 5 and stays
    half = up.Stream(1.0, "x", 1.0, 0.5, "trial")
    a = up.consume_chain(5, 0.0, 15, lambda k: ([(half, 1.0, 1)], 1 + 2 * k, 0.5), 0)
    b = up.consume_chain(5, 0.0, 15, lambda k: ([(half, 1.0, 1)], 1 + 2 * k, 0.5), 100)
    assert sum(k * x for k, x in enumerate(b)) > sum(k * x for k, x in enumerate(a))


def consuming_scorer(uptime):
    engine, costs = tcs.attack_engine()
    return cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, charges=charge_snapshot(), uptime=uptime)


def flicker(n=3, **kw):
    return build(charges=ch.ChargeMethod("pob-community-v2", n), **kw)


def test_flicker_with_saturating_generation_equals_the_score_at_the_maximum(charged):
    sc = consuming_scorer(snap())
    scen = up.Scenario(10, stats=(("add_power_charge_on_skill_hit_%", 100, "every strike"), ("max_power_charges", 2, "more")))
    out = sc.score_uptime(flicker(3), bare(), scen)
    c = out.consuming
    at5 = sc.score(flicker(5), bare())
    assert c["maximum"] == 5 and c["charges_per_use"] == pytest.approx(5.0) and out.weighted_dps == pytest.approx(float(at5.dps))
    assert c["assumed_charges"] == 3 and c["community_dps"] == pytest.approx(float(sc.score(flicker(3), bare()).dps))
    assert [r["strikes"] for r in c["by_charges"]] == [1, 3, 5, 7, 9, 11]
    assert out.reasons == () and out.as_dict()["consuming"]["charges_per_use"] == c["charges_per_use"]


def test_flicker_without_a_generator_gets_no_charges(charged):
    sc = consuming_scorer(snap())
    out = sc.score_uptime(flicker(3), bare(), up.Scenario(10))
    assert out.consuming["charges_per_use"] == 0 and out.charges["power"]["basis"] == "no source"
    assert out.weighted_dps == pytest.approx(float(sc.score(flicker(0), bare()).dps))
    assert out.weighted_dps < out.consuming["community_dps"]


def test_flicker_skip_chance_keeps_charges_per_use_and_cannot_consume_gives_no_effect(charged):
    sc = consuming_scorer(snap())
    gen = ("add_power_charge_on_skill_hit_%", 10, "weak")
    base = sc.score_uptime(flicker(), bare(), up.Scenario(10, stats=(gen,)))
    kept = sc.score_uptime(flicker(), bare(), up.Scenario(10, stats=(gen, ("charge_skip_consume_chance_%", 50, "support"))))
    never = sc.score_uptime(flicker(), bare(), up.Scenario(10, stats=(gen, ("cannot_consume_power_frenzy_endurance_charges", 1, "x"))))
    a, b = (o.consuming["charges_per_use"] for o in (base, kept))
    assert 0 < a < b and kept.consuming["keep_charges_pct"] == 50 and base.weighted_dps < kept.weighted_dps
    assert "all or nothing" in kept.consuming["skip_consume_model"]
    # Cannot Consume Charges: the skill removes none and gets none of their effect; they still build up (held).
    assert never.consuming["cannot_consume"] is True and never.consuming["charges_per_use"] == 0
    assert never.consuming["charges_held"] > b and never.weighted_dps == pytest.approx(float(sc.score(flicker(0), bare()).dps))


def test_a_declared_charge_count_is_used_on_every_use_of_a_consuming_skill(charged):
    sc = consuming_scorer(snap())
    out = sc.score_uptime(flicker(3), bare(), up.Scenario(10, charges={"power": 2}))
    assert out.consuming["charges_per_use"] == 2 and out.consuming["count_basis"].startswith("declared")
    assert out.weighted_dps == pytest.approx(float(sc.score(flicker(2), bare()).dps))


def test_a_nearly_absorbing_chain_is_solved_not_iterated():
    # Two states. From 0 one strike at chance 1e-9 brings a charge; a charge kept (no consume) is lost with chance t / duration =
    # 2e-9 per use. The ratio of the two rates is the answer, pi = [2/3, 1/3]; an iteration from a uniform start sits at 1/2.
    hit = up.Stream(1.0, "x", 1.0, 1e-9, "trial")
    pi = up.consume_chain(1, 1.0, 2.5e8, lambda k: ([(hit, 1.0, 1)] if k == 0 else [], 1, 0.5), 0)
    assert pi == pytest.approx([2 / 3, 1 / 3], rel=1e-6)
    with pytest.raises(ValueError, match="unique"):
        up.stationary([[1.0, 0.0], [0.0, 1.0]])  # two closed classes


def test_a_slower_use_gets_fewer_charges_from_time_generators(charged):
    sc = consuming_scorer(snap())
    out = sc.score_uptime(flicker(), bare(), up.Scenario(10, kill_rate=0.5, stats=(("add_power_charge_on_kill", 1, "kills"),)))
    rate0 = out.consuming["by_charges"][0]["uses_per_s"]
    assert out.consuming["charges_per_use"] > 0
    # with k charges a use is longer, and the kill generator adds 0.5 charges per second of it
    assert out.consuming["uses_per_s"] < rate0


def test_a_support_the_hit_model_does_not_read_is_named_in_the_scenario(monkeypatch):
    engine, costs = attack_engine(SUPPORTS, "v3")
    s = snap(supports={"SupportFrenziedRipostePlayer": [[RIPOSTE, 1]]})
    sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, uptime=s)
    out = sc.score_uptime(build(supports=(("SupFrenzy", 1),)), bare(),
                          up.Scenario(10, supports=("SupportFrenziedRipostePlayer",), events={"consume_parried": 0.4}))
    gen = out.charges["frenzy"]["generators"][0]
    assert gen["source"] == "support:SupportFrenziedRipostePlayer" and gen["events_per_s"] == pytest.approx(0.4)


def test_parried_uptime_is_labelled_declared_when_given(monkeypatch):
    r = up.trigger_rates(2.0, 100, 0, False, up.Scenario(10, parried_uptime=0.5), None, enabled=("consume_parried",))
    assert r["consume_parried"].basis.endswith("Parried uptime 0.5 (declared)") and r["consume_parried"].events == pytest.approx(1.0)


def test_greentusk_counts_in_the_main_hand_only_and_declared_supports_are_listed(monkeypatch):
    real = tcs.gear2

    def gear():
        g = real()
        g["mods"].append({"id": "GreentuskUnique", "level": 1, "granted": False, "stats": [[GREENTUSK, [1, 1]]]})
        return g
    monkeypatch.setattr(tcs, "gear2", gear)
    engine, costs = attack_engine(SUPPORTS, "v3")
    s = snap(supports={"SupportFrenziedRipostePlayer": [[RIPOSTE, 1]]})
    s["enablers"][GREENTUSK]["main_hand_only"] = True
    sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, uptime=s)
    scen = up.Scenario(10, supports=("SupportFrenziedRipostePlayer",))
    main = sc.score_uptime(build(items=(wear("Weapon 1", "bow1", ("GreentuskUnique", [1])),), supports=(("SupFrenzy", 1),)), bare(), scen)
    assert main.charges["frenzy"]["basis"] == "sources"
    assert main.declared_supports[0]["declared"] is True and main.declared_supports[0]["checked"] is False
    assert main.declared_supports[0]["charge_stats"] == [[RIPOSTE, 1]] and main.as_dict()["declared_supports"][0]["effect"]
    both = [("item:Weapon 2:GreentuskUnique", GREENTUSK, 1)]
    assert up.enabled_triggers(both, s) == set()  # in the off-hand it does not make hits consume Parried
    assert up.enabled_triggers([("item:Weapon 1:GreentuskUnique", GREENTUSK, 1)], s) == {"consume_parried"}
    assert up.enabled_triggers([("support:x", "virtual_hits_count_as_consuming_parry", 1)], s) == {"consume_parried"}


def test_the_uptime_snapshot_is_schema_checked_and_missing_ids_are_reported():
    engine, costs = attack_engine(SUPPORTS, "v3")
    with pytest.raises(ValueError, match="charge_sources/2"):
        cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, uptime={"schema": "x"})
    engine, costs = attack_engine(SUPPORTS, "v3")
    sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, uptime=snap())
    item = {**wear("Weapon 1", "bow1"), "soul_cores": ["nothing"]}
    out = sc.score_uptime(build(items=(item,)), bare(), up.Scenario(10))
    assert out.weighted_dps is None and "soul core nothing" in out.reasons[0]
