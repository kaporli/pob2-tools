"""`ClientScorer.score_resources` (#375, opt-in) on the synthetic scorer of test_client_score: every dps is worked out by hand from the
plain score of the same skill. The rules themselves are in test_resources.py, the client run is scripts/check_resources.py."""
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
from test_client_score import bare, build, scorer  # noqa: E402

from pob2opt.combat import resources as res, uptime  # noqa: E402
from pob2opt.evaluation.resource_score import glory_rate  # noqa: E402

ANY_HIT = ("node", res.COMBO_ANY_HIT, 1)
RULES = {"glory": {"interval_s": "0.5", "idle_loss_per_s": 2, "idle_after_s": 15}, "combo": {"decay_s": 6},
         "infusion": {"duration_s": 20, "maximum": 3}, "darkness": {"more_pct": 2, "maximum": 30, "decay_after_s": 30},
         "power": {"Normal": 1, "Magic": 2, "Rare": 5, "Unique": 20}}
GAME = {"BaseMaximumInfusionCount": 3, "BaseInfusionDurationMs": 20000, "BaseMaximumDarkness": 30, "BaseMoreDamagePerDarkness": 2,
        "BaseComboStacksDecayDelayMs": 6000}


def stat_set(constants=(), implicit=(), name="S"):
    return {"id": name, "constants": dict(constants), "implicit": list(implicit), "levels": {}}


def skill(types, *sets, use_ms=1000, cooldown=None):
    return {"types": list(types), "use_ms": use_ms, "cooldown_ms": {} if cooldown is None else {"1": cooldown}, "sets": list(sets)}


def support(**constants):
    return {"allowed": [], "excluded": [], "sets": [stat_set(constants)]}


SNAP = {"schema": "catalog.resources/1", "rules": RULES, "game": GAME, "infused": {}, "no_damage": {},
        "skills": {"fire": skill(["Attack"], stat_set({res.REQUIRED_GLORY: 40, "active_skill_generates_mp_%_glory_per_attack_hit": 50})),
                   "bomb": skill(["GeneratesInfusion"], stat_set(), cooldown=4000), "nothing": skill(["Attack"], stat_set())},
        "supports": {"Finisher": support(**{res.REQUIRED_COMBO[1]: 4, res.COMBO_MORE: 40}),
                     "Culmination": support(**{res.MAX_COMBO: 10, res.COMBO_MORE_PER: 30}),
                     "Practiced": support(**{res.COMBO_CHANCE: 100}), "Odd": support(unknown_stat=3, **{res.REQUIRED_COMBO[1]: 4}),
                     "Wrong": {**support(**{res.REQUIRED_COMBO[1]: 4}), "allowed": ["Spell"]},
                     "Hold": support(**{"support_infusion_inhibitor_damage_+%_final_if_you_have_infusion": 15})}}


@pytest.fixture(scope="module")
def engine():
    s = scorer()
    s.resources = SNAP
    return s


@pytest.fixture(scope="module")
def plain(engine):
    out = engine._score(build(), bare())
    assert out.status == "scored" and out.hit_pct == 100
    return out


def combo(supports, **kw):
    kw.setdefault("stats", (ANY_HIT,))
    return res.Scenario("combo", res.Use("fire", 1, tuple((s, 1) for s in supports)), **kw)


def test_it_needs_the_snapshot_and_leaves_the_default_score_alone(plain):
    s = scorer()
    with pytest.raises(ValueError, match="resources snapshot"):
        s.score_resources(build(), bare(), combo(["Finisher"]))
    assert s.score(build(), bare()).as_dict() == plain.as_dict() and s.resources is None


def test_a_combo_finisher_is_one_rotation(engine, plain):
    got = engine.score_resources(build(), bare(), combo(["Finisher"]))
    assert got.status == "scored", got.reasons
    # four hits build the Combo, the fifth use spends it for 40% more: the same use time throughout
    assert got.dps == pytest.approx(float(plain.rate * plain.damage * F(4 * 100 + 140, 500)), rel=1e-3)
    assert got.report["stacks"] == 4 and got.report["uses_to_build"] == 4
    assert got.community.as_dict() == plain.as_dict()
    assert got.rule.endswith("+resources") and (f"support:Finisher", res.COMBO_MORE, 40) in got.consumed


def test_more_combo_per_hit_needs_fewer_hits(engine, plain):
    got = engine.score_resources(build(), bare(), replace(combo(["Finisher"]), supports=(("Practiced", 1),)))
    assert got.report["uses_to_build"] == 2
    assert got.dps == pytest.approx(float(plain.rate * plain.damage * F(2 * 100 + 140, 300)), rel=1e-3)


def test_a_capped_spender_takes_the_best_count(engine, plain):
    # n hits, then a use of (1 + 0.3 n) damage: (n + 1 + 0.3 n) / (n + 1) grows with n, so 10
    got = engine.score_resources(build(), bare(), combo(["Culmination"]))
    assert got.report["stacks"] == 10
    assert got.dps == pytest.approx(float(plain.dps * F(14, 11)), rel=1e-3)
    assert engine.score_resources(build(), bare(), combo(["Culmination"], stacks=2)).dps == pytest.approx(float(plain.dps * F(36, 30)), rel=1e-3)


@pytest.mark.parametrize("scenario, why", [
    (combo(["Finisher"], stats=()), "not a Strike"), (combo([]), "uses no Combo"), (combo(["Wrong"]), "does not support"),
    (combo(["Missing"]), "neither the hit model"), (combo(["Finisher"], other_weapon_set=True), "other weapon set"),
    (combo(["Finisher"], stacks=2), "expends 4"), (res.Scenario("combo", res.Use("ghost", 1)), "not a skill"),
    (res.Scenario("glory", res.Use("nothing", 1)), "needs no Glory"), (res.Scenario("infusion"), "no Infusion source"),
    (res.Scenario("infusion", sources=(res.Source("fire", 1, "fire"),)), "generates Infusions"), (res.Scenario("darkness"), "no Darkness is gained"),
    (res.Scenario("darkness", ambush_share=0), "no use is an Ambushing")])
def test_what_the_model_cannot_place_is_refused_with_the_reason(engine, scenario, why):
    got = engine.score_resources(build(), bare(), scenario)
    assert got.status == "refused" and got.dps is None
    assert any(why in r for r in got.reasons), got.reasons


def test_what_a_support_also_does_is_named(engine):
    assert engine.score_resources(build(), bare(), combo(["Odd"])).unread == (("support:Odd", "unknown_stat", 3),)


def test_a_duration_support_is_read_where_the_duration_counts_and_named_elsewhere(engine):
    more = "support_more_duration_skill_effect_duration_+%_final"
    engine.resources = {**SNAP, "supports": {**SNAP["supports"], "Longer": support(**{more: 50})}}
    try:
        on_spender = engine.score_resources(build(), bare(), combo(["Finisher", "Longer"]))
        on_main = engine.score_resources(build(), bare(), replace(combo(["Finisher"]), supports=(("Longer", 1),)))
    finally:
        engine.resources = SNAP
    assert on_spender.report["lost_after_s"] == 9 and not on_spender.unread
    assert on_main.report["lost_after_s"] == 6 and on_main.unread == (("support:Longer", more, 50),)


def test_glory_from_hits_pays_for_the_spender(engine, plain):
    got = engine.score_resources(build(), bare(), res.Scenario("glory", res.Use("fire", 1)))
    assert got.status == "scored", got.reasons
    gap = res.gated_interval(1 / plain.rate, 1, F(1, 2))  # 50% of 20 Power each: 4 gains for 40 Glory
    got = engine.score_resources(build(), bare(), res.Scenario("glory", res.Use("fire", 1), always_spend=True))
    assert got.report["sources"][0]["glory"] == 10
    assert got.report["uses_per_s"] == pytest.approx(float(1 / (4 * gap + 1 / plain.rate)), rel=0.02)
    assert got.dps == pytest.approx(float(plain.dps), rel=1e-6)  # the spender is the same skill: nothing is gained or lost


def test_a_stat_set_that_deals_no_damage_is_never_scored(engine):
    engine.replay.no_damage = {"fire": [True, False, False]}  # the hit model refuses it (catalog.no_damage)
    glory = res.Scenario("glory", res.Use("fire", 1), always_spend=True)
    try:
        # the client does not say which of the other sets a use triggers: refused, with their numbers
        for scenario in (glory, combo(["Finisher"]), replace(glory, spender=res.Use("fire", 1, part=1))):
            got = engine.score_resources(build(), bare(), scenario)
            assert got.status == "refused" and "deals no damage" in str(got.reasons) and "2, 3" in str(got.reasons), got.reasons
    finally:
        engine.replay.no_damage = None


def test_a_use_takes_every_set_it_triggers_times_its_hits(engine, plain, monkeypatch):
    monkeypatch.setitem(res.USE_SETS, "fire", {1: "disk"})
    entry = skill(["Attack"], stat_set({res.REQUIRED_GLORY: 40, "active_skill_generates_mp_%_glory_per_attack_hit": 50,
                                        "base_skill_effect_duration": 3000, res.DISK_MS: 500}))
    engine.resources = {**SNAP, "skills": {**SNAP["skills"], "fire": entry}}
    try:
        got = engine.score_resources(build(), bare(), res.Scenario("glory", res.Use("fire", 1)))
        longer = engine.score_resources(build(), bare(), res.Scenario("glory", res.Use("fire", 1), stats=(("n", "skill_effect_duration_+%", 100),)))
    finally:
        engine.resources = SNAP
    assert got.report["hits"][0]["hits"] == 6 and longer.report["hits"][0]["hits"] == 12
    assert got.report["damage_per_use"] == pytest.approx(float(6 * plain.damage)) and got.dps > plain.dps


def test_glory_generation_and_rarity_change_the_rate(engine):
    def rate(**kw):
        return engine.score_resources(build(), bare(), res.Scenario("glory", res.Use("fire", 1), **kw)).report["available_per_s"]
    assert rate(stats=(("node", "glory_generation_+%", 100),)) > rate() > rate(rarity="Rare")
    assert rate(stats=(("node", res.KEEP_GLORY, 50),)) > rate()


def test_100_tribute_raises_the_glory_generation(engine):
    scenario = res.Scenario("glory", res.Use("fire", 1), stats=(("node", res.GENERATION_TRIBUTE, 50),))
    got = [engine.score_resources(replace(build(), spirit_inputs=(("tribute", n),) if n else ()), bare(), scenario).report["generation_pct"]
           for n in (0, 99, 100)]
    assert got == [0, 0, 50]


def test_a_use_that_costs_more_than_it_gives_is_not_made(engine, plain):
    # the spender is the same skill with a support that takes 40% of its damage
    engine.resources = {**SNAP, "supports": {"Weak": support(**{res.SUPPORT_MORE[0]: -40}), "Strong": support(**{res.SUPPORT_MORE[0]: 40})}}
    try:
        def run(name, **kw):
            return engine.score_resources(build(), bare(), res.Scenario("glory", res.Use("fire", 1, ((name, 1),)), **kw))
        weak, asked, strong = run("Weak"), run("Weak", always_spend=True), run("Strong")
        more = [run("Weak", stats=(("node", s, 50),)).dps for s in (res.GENERATION[0], res.KEEP_GLORY, res.RETAIN_GLORY)]
        better = [run("Strong", stats=(("node", s, 50),)).dps for s in (res.GENERATION[0], res.KEEP_GLORY, res.RETAIN_GLORY)]
    finally:
        engine.resources = SNAP
    assert weak.dps == pytest.approx(float(plain.dps)) and weak.report["uses_per_s"] == 0 < weak.report["available_per_s"]
    assert "no use" in weak.report["not_all_used"]
    assert asked.dps < weak.dps and asked.report["uses_per_s"] == asked.report["available_per_s"]
    assert strong.dps > plain.dps
    assert all(x >= weak.dps for x in more) and all(x > strong.dps for x in better)  # a helpful stat never lowers the score


def test_a_combo_rotation_below_the_main_skill_is_not_made(engine, plain):
    engine.resources = {**SNAP, "supports": {"Weak": support(**{res.REQUIRED_COMBO[1]: 4, res.COMBO_MORE: -40})}}
    try:
        off, asked = (engine.score_resources(build(), bare(), combo(["Weak"], always_spend=x)) for x in (False, True))
    finally:
        engine.resources = SNAP
    assert off.dps == pytest.approx(float(plain.dps)) and off.report["spender_uses_per_s"] == 0 and off.report["not_used"]
    assert asked.dps == pytest.approx(float(plain.dps * F(4 * 100 + 60, 500)), rel=1e-3)


@pytest.fixture
def banner(engine):
    flag = skill(["Banner"], stat_set({res.REQUIRED_GLORY: 40, "active_skill_generates_mp_%_glory_per_attack_hit": 50,
                                       "base_skill_effect_duration": 10000}, [res.WHILE_ACTIVE]), use_ms=500)
    engine.resources = {**SNAP, "skills": {**SNAP["skills"], "flag": flag}}
    yield engine
    engine.resources = SNAP


def test_a_banner_has_a_glory_rate_and_no_dps_here(banner):
    scenario = res.Scenario("glory", res.Use("flag", 1))
    assert "glory_rate" in banner.score_resources(build(), bare(), scenario).reasons[0]
    got = glory_rate(banner, build(), bare(), scenario)
    assert (got["required"], got["use_s"], got["active_s"], got["every_s"]) == (40, 0.5, 10.032, 10.532)  # the duration ends on a server tick
    assert 0 < got["uses_per_s"] <= 1 / 10.532 and got["glory_per_s"] > 0 and "dps" not in got
    slow = replace(scenario, events={"attack_hit": 0.1})
    rates = [glory_rate(banner, build(), bare(), replace(slow, stats=stats))["uses_per_s"] for stats in
             ((), (("n", res.GENERATION_BANNER, 50),), (("n", res.EXPIRY_GLORY, 50),), (("n", res.PER_S_BANNER, 2),), (("n", res.KEEP_GLORY, 50),))]
    assert all(x > rates[0] for x in rates[1:])
    assert glory_rate(banner, build(), bare(), scenario, active_s=2)["every_s"] == 2.5  # the caller knows the duration
    with pytest.raises(ValueError, match="needs no Glory"):
        glory_rate(banner, build(), bare(), res.Scenario("glory", res.Use("nothing", 1)))
    with pytest.raises(ValueError, match="Glory scenario"):
        glory_rate(banner, build(), bare(), res.Scenario("darkness"))


def test_glory_consumed_raises_attack_damage_for_six_seconds(engine, plain):
    base = engine.score_resources(build(), bare(), res.Scenario("glory", res.Use("fire", 1)))
    got = engine.score_resources(build(), bare(), res.Scenario("glory", res.Use("fire", 1), stats=(("node", res.ATTACK_PER_GLORY, 3),)))
    assert got.report["attack_damage_from_glory"]["percent"] == 60  # 3 x 40 stops at 60
    assert got.dps > base.dps


def test_a_use_that_gets_no_glory_never_comes(engine, plain):
    got = engine.score_resources(build(), bare(), res.Scenario("glory", res.Use("fire", 1), events={"attack_hit": 0}))
    assert got.report["uses_per_s"] == 0 and got.dps == pytest.approx(float(plain.dps)) and got.report["no_income"]


def test_a_skill_that_needs_glory_through_its_support_only(engine):
    engine_snap = {**SNAP, "skills": {k: v for k, v in SNAP["skills"].items() if k != "fire"},
                   "supports": {"Pride": support(**{res.REQUIRED_GLORY: 30, "active_skill_generates_mp_%_glory_per_attack_hit": 50,
                                                    res.SUPPORT_MORE[0]: 20})}}
    engine.resources = engine_snap
    try:
        got = engine.score_resources(build(), bare(), res.Scenario("glory", res.Use("fire", 1, (("Pride", 1),))))
    finally:
        engine.resources = SNAP
    assert got.status == "scored", got.reasons
    assert got.report["required"] == 30 and any("duration is not in the snapshot" in n for n in got.report["no_income"])
    assert got.dps > got.community.dps  # each paid use has 20% more damage


def test_penetration_per_glory_skill_needs_the_passive_not_only_the_stat(engine):
    base = engine.score_resources(build(), bare(), res.Scenario("glory", res.Use("fire", 1)))
    got = engine.score_resources(build(), bare(), res.Scenario("glory", res.Use("fire", 1), stats=(("node", res.PEN_PER_GLORY, 5),)))
    assert got.status == "scored" and got.dps == base.dps  # the hit model reads the build's own row, counted by the uses


def test_a_support_of_the_source_multiplies_its_remnants(engine):
    snap = {**SNAP, "skills": {**SNAP["skills"], "orb": skill(["GeneratesInfusion", "GeneratesRemnants"], stat_set(), cooldown=4000)},
            "supports": {**SNAP["supports"], "More": {"allowed": ["GeneratesRemnants"], "excluded": [], "sets": [stat_set({res.MORE_REMNANTS: 50})]}}}
    engine.resources = snap
    try:
        def pickups(*supports, name="orb"):
            got = engine.score_resources(build(), bare(), res.Scenario("infusion", sources=(res.Source(name, 1, "fire", None, supports),)))
            return got.report["supply"][0]["pickups_per_event"] if got.status == "scored" else got.reasons
        assert (pickups(), pickups(("More", 1))) == (1, F(3, 2))
        assert "does not support" in pickups(("More", 1), name="bomb")[0]
    finally:
        engine.resources = SNAP


def test_an_infusion_held_gives_the_support_its_damage(engine, plain):
    scenario = res.Scenario("infusion", supports=(("Hold", 1),), sources=(res.Source("bomb", 1, "cold"),))
    got = engine.score_resources(build(), bare(), scenario)
    assert got.status == "scored", got.reasons
    # one every 4 s, held 20 s: always up
    assert got.report["conditions"][0]["uptime"] == pytest.approx(1.0)
    assert got.dps == pytest.approx(float(plain.dps) * 1.15, rel=1e-3)
    rare = replace(scenario, sources=(res.Source("bomb", 1, "cold", 0.01),))
    up = engine.score_resources(build(), bare(), rare).report["conditions"][0]["uptime"]
    assert up == pytest.approx(uptime.streams_uptime([(uptime.Stream(0.01, "", 0.01, 1.0, "periodic"), 1.0)], 20)) and up < 1


def test_an_ambush_expends_the_darkness_gained_since_the_last_one(engine, plain):
    scenario = res.Scenario("darkness", events={"darkness_gained": float(5 * plain.rate)})
    got = engine.score_resources(build(), bare(), scenario)
    assert got.report["expended"] == pytest.approx(5, rel=1e-4) and got.report["more_pct"] == pytest.approx(10, rel=1e-4)
    assert got.dps == pytest.approx(float(plain.dps) * 1.10, rel=1e-3)
    half = engine.score_resources(build(), bare(), replace(scenario, ambush_share=0.5))  # half the uses, twice the Darkness
    assert half.dps == pytest.approx(float(plain.dps) * (0.5 + 0.5 * 1.20), rel=1e-3)
    full = engine.score_resources(build(), bare(), replace(scenario, events={"darkness_gained": 1000.0}, stats=(("node", "maximum_darkness", 10),)))
    assert full.report["expended"] == 40 and full.dps == pytest.approx(float(plain.dps) * 1.8, rel=1e-3)


def test_an_ambush_finds_no_darkness_spent_when_the_last_one_is_old(engine, plain):
    def run(per_s, *stats):
        share = min(1.0, per_s / float(plain.rate))
        return engine.score_resources(build(), bare(), res.Scenario("darkness", ambush_share=share, events={"darkness_gained": 1}, stats=stats))
    chaos = ("node", res.CHAOS_PER_DARKNESS, 1)
    assert run(1 / 16, chaos).report["chaos_damage"] == pytest.approx({"percent": 16, "uptime": 0.5, "ambush_percent": 0}, rel=1e-3)
    near = run(1 / 4, chaos).report["chaos_damage"]
    assert near["ambush_percent"] == near["percent"] in (7, 8) and near["uptime"] == 1


@pytest.mark.parametrize("kinds", [("cold", "fire"), res.TYPES])
def test_a_verisium_source_alone_infuses_a_skill_that_consumes_several_types(engine, plain, kinds):
    firestorm = "firestorm_damage_+%_final_if_consumed_fire_infusion"
    engine.resources = {**SNAP, "skills": {**SNAP["skills"], "fire": skill(["Attack"], stat_set({firestorm: 50}, [res.CONSUMES[t] for t in kinds]))}}
    try:
        def run(*stats, sources=(res.Source("bomb", 1, "verisium"),)):
            return engine.score_resources(build(), bare(), res.Scenario("infusion", sources=sources, stats=stats))
        got, implicit = run(), run(("item", res.VERISIUM_EVERY, 5), sources=())
        assert got.status == "scored", got.reasons
        assert sorted(got.report["consumes"]) == sorted(kinds)
        assert 0 < got.report["share"]["fire"] < 1
        assert got.dps == pytest.approx(float(plain.dps) * (1 + 0.5 * got.report["share"]["fire"]), rel=1e-3)
        assert implicit.dps > plain.dps
        assert run(("item", res.VERISIUM_EVERY, 5)).dps > got.dps
        assert run(("node", res.INFUSION_DURATION, -100)).dps == pytest.approx(float(plain.dps))
    finally:
        engine.resources = SNAP


def test_the_result_is_deterministic_and_carries_a_digest(engine):
    a, b = (engine.score_resources(build(), bare(), combo(["Finisher"])) for _ in range(2))
    assert a.digest and a.as_dict() == b.as_dict()
