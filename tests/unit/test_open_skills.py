"""Weapon bases and skills the hit takes only with the open skills snapshot (#391). Synthetic snapshots only; the client run is in
docs/evidence/OPEN-SKILLS/README.md."""
import copy
import json
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(Path(__file__).resolve().parent)]
import refused_skills as census  # noqa: E402
from damage_fixtures import BOW, part as stat_set, sets  # noqa: E402
from hit4_fixtures import NODES, conversions2, passive_snapshot, wear  # noqa: E402
from test_client_score import bare, build, class_with  # noqa: E402
from test_typed_hit6 import gear2  # noqa: E402
import campaign_fixture as camp  # noqa: E402

from pob2opt.catalog import open_skills as catalog  # noqa: E402
from pob2opt.catalog.implicits import weapon_ranges  # noqa: E402
from pob2opt.combat import modifiers  # noqa: E402
from pob2opt.combat.damage_replay import DamageReplay  # noqa: E402
from pob2opt.combat.charges import ChargeMethod  # noqa: E402
from pob2opt.combat.open_skills import BASE_STATS, FRENZY, MARTIAL, NOT_COUNTED, NOT_DAMAGE, OPTIONAL_CHARGES, OWN_SPEED, REPEATS, STATES, UNSETTLED, Open, claims, later_set, reload_ms  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

DISPLAY, DEFLECT, LUCKY = "SpearDisplay", "base_damage_%_deflected", "physical_damage_is_lucky"
FIRE = "local_weapon_implicit_hidden_%_base_damage_is_fire"


def snapshot(stats=("some_skill_stat",), own=(), ignored=(), **more):
    return {"schema": catalog.SCHEMA, "sources": {}, "display_only": [DISPLAY], "lucky_rolls": 2,
            "skills": {"fire": [["s", sorted(stats), []], ["s2", sorted(own), sorted(ignored)]]},
            "values": {}, "ammo": {}, "reload_ms": {}, "free": [], "forms": {}, "talisman_forms": ["Wolf"], "grenades": [], "combos": {}, **more}


def scorer(implicits=((DISPLAY,),), opened=None, parts=(), **weapon):
    """implicits: per implicit mod (mod id, (stat, value), ...). parts: the later stat sets (`damage_fixtures.part`)."""
    def conv(d):
        d.update(schema="catalog.typed_damage/3", supports_catalog="v2")
        d["crit"] = [{"effect_id": "fire", "level": 1, "part": n, "attack_raw": 0, "spell_raw": 0, "crit_raw": None}
                     for n in range(1, len(parts) + 2)]
        d["implicits"] = [{"mod_row": i, "mod_id": m, "granted": False, "stats": [{"stat_id": s, "min": v, "max": v} for s, v in st]}
                          for i, (m, *st) in enumerate(implicits)]
        d["weapons"] = [{**BOW, "implicit_rows": list(range(len(implicits))), **weapon}]
        if "class_id" in weapon:
            d["requirements"][0].update(requirement_id=weapon["class_id"], allowed=[
                {"wield_row": 0, "class_row": weapon["class_row"], "class_id": weapon["class_id"], "two_slots": True}])
    args = sets(*parts, attack=True, mut=conv)
    pas, gears = passive_snapshot(*NODES), gear2()
    engine = DamageReplay(*args, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)), conversions=conversions2(*(("fire", 1, q["part"], [], []) for q in parts)), class_base=class_with(camp.SNAPSHOT))
    s = cs.ClientScorer(engine, args[0], None, {"damage": "t"})
    if opened:
        s.open_skills = engine.open_skills = Open(opened)
    return s


def score(s, enemy=None):
    return s.score(build(items=(wear("Weapon 1", "bow1"),)), enemy or bare())


def test_a_display_only_implicit_is_refused_by_default_and_read_when_opened():
    before = score(scorer())
    assert before.status == "refused" and "no stats" in before.reasons[0] and before.gaps is None and "gaps" not in before.as_dict()
    after, plain = score(scorer(opened=snapshot())), score(scorer(implicits=()))
    assert after.status == "scored" and after.dps == plain.dps and after.coverage == plain.coverage


def test_only_the_named_display_mods_are_skipped():
    s = score(scorer(implicits=(("OtherMod",),), opened=snapshot()))
    assert s.status == "refused" and "no stats" in s.reasons[0]
    with pytest.raises(ValueError, match="no stats"):
        weapon_ranges({"damage_min": 1, "damage_max": 2, "implicit_rows": [0]},
                      {0: {"mod_row": 0, "mod_id": DISPLAY, "granted": False, "stats": []}})


def test_a_skipped_base_stat_is_listed_and_lowers_the_coverage():
    s = score(scorer(implicits=((DISPLAY,), ("Deflect", (DEFLECT, 6))), opened=snapshot()))
    plain = score(scorer(implicits=()))
    assert s.status == "scored" and s.dps == plain.dps and s.coverage < 1
    assert ("base:bow1", DEFLECT, BASE_STATS[DEFLECT]) in [tuple(r) for r in s.refused]


def test_a_base_stat_that_is_not_known_stays_refused():
    s = score(scorer(implicits=(("Speed", ("skill_speed_+%", 5)),), opened=snapshot()))
    assert s.status == "refused" and "skill_speed_+%" in s.reasons[0]


def test_lucky_physical_damage_is_the_mean_of_the_better_of_two_rolls():
    lucky, plain = score(scorer(implicits=(("Lucky", (LUCKY, 1)),), opened=snapshot())), score(scorer(implicits=()))
    # bow1 deals 10 to 20: the mean of one roll is 15, of the better of two 10 + 10 * 2/3.
    assert F(lucky.dps) / F(plain.dps) == (10 + F(20, 3)) / 15
    assert ("base:bow1", LUCKY, "FLAG", 1) in [tuple(r) for r in lucky.applied]


def test_every_worn_base_is_read():
    mods = {0: {"stats": [{"stat_id": LUCKY}]}, 1: {"stats": [{"stat_id": DEFLECT}, {"stat_id": FIRE}]}}
    worn = [{"base_id": "a", "implicit_rows": [1]}, {"base_id": "b", "implicit_rows": [0]}]
    o = Open(snapshot())
    assert o.lucky(worn, mods) == {"physical": 2} and o.lucky(worn[:1], mods) == {} == o.lucky([], mods)
    assert o.base_rows(worn, mods) == ([("base:b", LUCKY, "FLAG", 1)], [("base:a", DEFLECT, BASE_STATS[DEFLECT])])


def test_a_damage_range_that_starts_at_zero_is_kept_only_when_opened():
    assert score(scorer(implicits=(), damage_min=0)).status == "refused"
    opened = score(scorer(implicits=(), damage_min=0, opened=snapshot()))
    assert opened.status == "scored" and F(opened.dps) / F(score(scorer(implicits=())).dps) == F(10, 15)
    assert score(scorer(implicits=(), damage_min=0, damage_max=0, opened=snapshot())).status == "refused"
    ranges = {"lightning": (0, 1330000), "physical": (100000, 200000)}
    assert set(modifiers.local_ranges(ranges, modifiers.NO_LOCAL)) == {"physical"}
    assert set(modifiers.local_ranges(ranges, modifiers.NO_LOCAL, True)) == {"lightning", "physical"}


def test_a_stat_the_default_skips_is_no_row_so_a_ranked_base_stays_ranked():
    sockets = ("Sockets", ("local_item_max_sockets_+", 1))
    default, opened = score(scorer(implicits=(sockets,))), score(scorer(implicits=(sockets,), opened=snapshot()))
    assert default.ranked and opened.ranked and opened.coverage == default.coverage == 1 and opened.dps == default.dps


@pytest.mark.parametrize("stat", ["local_weapon_implicit_strikes_are_ancestral_boosted_once_every_x_ms", "repeat_last_step_of_combo_attack"])
def test_a_base_stat_that_adds_hits_stays_refused(stat):
    s = score(scorer(implicits=(("More", (stat, 1)),), opened=snapshot()))
    assert s.status == "refused" and stat in s.reasons[0]


def test_an_attack_whose_weapons_the_tables_do_not_settle_is_refused():
    assert Open(snapshot()).check("MeleeSpearPlayer") is None
    for skill in UNSETTLED:
        with pytest.raises(ValueError, match="do not say which weapons"):
            Open(snapshot()).check(skill)


def test_gaps_name_the_stats_of_the_skill_the_hit_does_not_read():
    s = score(scorer(opened=snapshot(("some_skill_stat", "base_deal_no_damage"))))
    assert s.gaps == {"skill": "fire", "part": 1, "set": "s", "unread": ["some_skill_stat"]} and s.as_dict()["gaps"] == s.gaps
    o = Open(snapshot(("a_stat", "b_stat"), own=("c_stat",), ignored=("a_stat",)))
    assert o.gaps("fire", 2)["unread"] == ["b_stat", "c_stat"]
    assert o.gaps("unknown", 1)["note"]


# --- skills the default refuses ---------------------------------------------------------------------------------------------------

KEY = ("fire", 1)


def values(**stats):
    """`values` of the snapshot for the first stat set of the skill, each a constant."""
    return {"fire": {"1": {k: {"base": v, "levels": {}} for k, v in stats.items()}}}


def opened(tags=(), cost=None, group=None, conversions=(), manual=True, weapon=None, implicits=(), parts=(), **snap):
    """A scorer whose skill has more client types, another cost row, cooldown group, refused conversion stats or weapon class."""
    s = scorer(implicits=implicits, parts=parts, opened=snapshot(**snap), **({"class_id": weapon, "class_row": 9} if weapon else {}))
    engine, timed = s.replay, s.replay._timed
    engine._tags["fire"] |= set(tags)
    timed._profiles = {"fire": (manual, timed._profiles["fire"][1] | set(tags))}
    if cost:
        timed._costs = {KEY: cost}
    if group:
        timed._timing = {KEY: {**timed._timing[KEY], "cooldown_group_raw": group}}
    if conversions:
        engine._conv, engine._conv_mods = {("fire", 1, 1): True}, {("fire", 1, 1): ([], [(c, "why") for c in conversions])}
    return s


def off(s):
    s.open_skills = s.replay.open_skills = None
    return s


PLAIN = score(scorer(implicits=()))  # 0.5 s per attack


def test_a_skill_whose_cost_list_is_empty_is_free_only_when_the_snapshot_says_so():
    s = score(opened(cost="missing payment components", free=["fire"]))
    assert s.status == "scored" and s.dps == PLAIN.dps
    assert "missing payment" in score(opened(cost="missing payment components")).reasons[0]
    assert "missing payment" in score(off(opened(cost="missing payment components", free=["fire"]))).reasons[0]
    assert "unsupported cost" in score(opened(cost="unsupported cost type, unit or amount", free=["fire"])).reasons[0]


def test_a_shared_cooldown_group_changes_nothing_for_one_skill():
    assert score(opened(group=52)).dps == PLAIN.dps
    assert "cooldown profile" in score(off(opened(group=52))).reasons[0]


def test_a_minimum_use_time_holds_after_speed_and_a_leap_takes_its_longest_distance():
    # 500 ms of the weapon and 300 ms for the distance; the shortest use is 700 ms, then 900 ms.
    for shortest, time in ((700, 800), (900, 900)):
        s = score(opened(values=values(skill_minimum_use_time_ms=shortest, skill_added_attack_time_by_distance_ms=300)))
        assert s.rate == F(1000, time) and s.average_hit == PLAIN.average_hit


def test_a_bear_attack_takes_the_slower_stance():
    o = Open(snapshot(values=values(bear_skills_additional_base_attack_time_when_performing_from_default_stance=400)))
    assert o.base_time_us("fire", 1) == (0, 400_000)
    o = Open(snapshot(values=values(bear_skills_additional_base_attack_time_when_performing_from_standing_stance=-333)))
    assert o.base_time_us("fire", 1) == (0, 0)


def test_the_added_time_of_the_level_counts_beside_a_time_that_replaces_the_weapon():
    s = opened(values=values(active_skill_base_attack_time_override=300))
    s.replay._meta["fire", 1] = {**s.replay._meta["fire", 1], "offset_ms": 650}
    assert score(s).rate == F(1000, 950)


@pytest.mark.parametrize("pct", [15, -40])
def test_the_own_attack_speed_of_a_stat_set_multiplies_the_speed_and_marks_no_combo(pct):
    s = score(opened(stats=(OWN_SPEED,), values=values(**{OWN_SPEED: pct})))
    assert float(s.rate) == pytest.approx(float(PLAIN.rate) * (100 + pct) / 100, rel=1e-5) and s.average_hit == PLAIN.average_hit


def test_unearth_hits_without_a_corpse():
    tags = frozenset({"TargetsDestructibleCorpses"})
    o = Open(snapshot())
    assert o.needs("UnearthPlayer", 1, tags, None, None) == []
    assert o.needs("DetonateDeadPlayer", 1, tags, None, None) == ["it needs a corpse"]


@pytest.mark.parametrize("stat, repeats", [
    ("thunderstorm_storm_base_hit_interval_ms", True), ("ball_lightning_base_hit_frequency_ms", True),
    ("orb_of_storms_base_bolt_frequency_ms", True), ("solar_orb_base_pulse_frequency_ms", True),
    ("overcharged_spear_base_frequency_ms", False), ("ball_lightning_infused_burning_ground_interval_ms", False)])
def test_a_hit_that_comes_again_while_the_use_lasts_is_refused(stat, repeats):
    assert bool(REPEATS.search(stat)) == repeats
    assert (score(opened(stats=(stat,))).status == "scored") != repeats


def test_crystals_that_need_a_push_are_refused():
    assert "damaged or pushed" in score(opened(stats=("is_ice_crystal_explosion",))).reasons[0]


def test_a_talisman_attack_hits_with_the_talisman_in_a_form_it_gives():
    s = score(opened(weapon="Talisman", forms={"fire": "Wolf"}))
    assert s.status == "scored" and s.dps == PLAIN.dps
    assert "missing weapon" in score(opened(weapon="Talisman", forms={"fire": "PrimalAvatar"})).reasons[0]
    assert "missing weapon" in score(opened(weapon="TrapTool", forms={"fire": "Wolf"})).reasons[0]
    assert "missing weapon" in score(off(opened(weapon="Talisman", forms={"fire": "Wolf"}))).reasons[0]


def crossbow(bolts=4, more=0, reload=800, **kw):
    ammo = {"load": {"1": {"base_number_of_crossbow_bolts": {"base": bolts, "levels": {}}, "active_skill_reload_speed_+%_final": {"base": more, "levels": {}}}}}
    return opened(weapon="Crossbow", manual=False, values=ammo, ammo={"fire": "load"}, reload_ms={"bow1": reload}, **kw)


def test_a_crossbow_shot_carries_its_share_of_the_reload():
    # Each shot takes 500 ms; 800 ms of reload over 4 bolts add 200 ms, over 5 bolts 160 ms.
    assert score(crossbow()).rate == F(1000, 700) and score(crossbow()).average_hit == PLAIN.average_hit
    assert score(crossbow(implicits=(("More", ("base_number_of_crossbow_bolts", 1)),))).rate == F(1000, 660)
    assert score(crossbow(more=-20)).rate == F(1000, 750)
    assert "no bolts" in score(crossbow(bolts=0)).reasons[0]
    assert "missing weapon" in score(off(crossbow())).reasons[0]


def test_the_reload_time_follows_attack_speed_and_rounds_like_the_client():
    assert reload_ms(800, F(1)) == 800 and reload_ms(800, F(5, 4)) == 640 and reload_ms(800, F(1), -30) == 1143
    times = [reload_ms(850, F(100 + n, 100), -20) for n in range(0, 200, 7)]
    assert times == sorted(times, reverse=True)  # more attack speed never makes the reload longer
    assert reload_ms(800, F(0)) == 80_000  # at least -99%


def test_more_bolts_and_more_attack_speed_never_lower_the_score():
    by_bolts = [score(crossbow(bolts=n)).dps for n in (1, 2, 5, 20)]
    assert by_bolts == sorted(by_bolts) and by_bolts[-1] < PLAIN.dps
    b = build(items=(wear("Weapon 1", "bow1"),))
    by_speed = [crossbow().score(replace(b, speed_pct=p), bare()).dps for p in (100, 110, 150)]
    assert by_speed == sorted(set(by_speed))


FRENZY_TYPES = ("ConsumesCharges", FRENZY)


def charged(n, need=0, maxima=True, tags=(), counts=None, **kw):
    s = opened(tags=(*FRENZY_TYPES, *tags), values=values(active_skill_requires_X_frenzy_charges=need), **kw)
    if maxima:
        s.replay._timed._charges = {"character_maxima": {"max_frenzy_charges": 3}, "effects": {}}
    return s.score(build(items=(wear("Weapon 1", "bow1"),), charges=None if n is None else ChargeMethod("test", n), counts=counts or {}), bare())


def test_frenzy_charges_are_the_callers_and_never_free():
    assert "pass an explicit charge method" in charged(None).reasons[0]
    assert "needs 2 Frenzy Charge(s)" in charged(1, need=2).reasons[0]
    assert "snapshot" in charged(0, maxima=False).reasons[0]
    none, two = charged(0), charged(2, need=2)
    assert none.dps == two.dps == PLAIN.dps and two.charges["charge_type"] == "Frenzy" and two.charges["charges"] == 2


def test_the_charges_of_a_frenzy_skill_count_under_their_own_wording():
    assert charged(2, counts={"per Frenzy Charge": 2, "per Power Charge": 1}).status == "scored"
    assert "count of Frenzy Charges differs" in charged(2, counts={"per Frenzy Charge": 1}).reasons[0]
    asked = []
    s = opened(tags=FRENZY_TYPES)
    s.replay._timed._charges = {"character_maxima": {"max_frenzy_charges": 3}, "effects": {}}
    run = s.replay.run
    s.replay.run = lambda *a, **k: (asked.extend(dict(r.counts) for r in a[2]), run(*a, **k))[1]
    assert s.score(build(items=(wear("Weapon 1", "bow1"),), charges=ChargeMethod("test", 2)), bare()).status == "scored"
    assert asked and all(c == {"per Frenzy Charge": 2} for c in asked)


def test_more_charges_than_the_client_base_maximum_are_taken_and_named():
    assert "above the client base maximum" not in charged(3).charges["note"]
    many = charged(30)
    assert many.dps == PLAIN.dps and "above the client base maximum" in many.charges["note"]


def test_a_use_condition_is_met_only_by_the_charges_the_client_asks_for():
    condition = {"tags": ("HasUsageCondition",)}
    assert charged(2, need=2, **condition).status == "scored"
    for s in (charged(2, **condition), score(opened(**condition))):
        assert "state that is not declared" in s.reasons[0]
    assert score(off(opened(**condition))).dps == PLAIN.dps


def test_a_conversion_stat_that_is_no_damage_is_skipped_and_an_uncounted_gain_is_an_unread_unit():
    stun, gain = sorted(NOT_DAMAGE)[0], sorted(NOT_COUNTED)[0]
    s = score(opened(conversions=(stun,)))
    assert s.dps == PLAIN.dps and s.coverage == PLAIN.coverage
    s = score(opened(conversions=(stun, gain)))
    assert s.dps == PLAIN.dps and s.coverage < PLAIN.coverage and ("skill:fire", gain, NOT_COUNTED[gain]) in [tuple(r) for r in s.refused]
    assert "some_gain" in score(opened(conversions=(stun, "some_gain"))).reasons[0]
    assert "conversion refused" in score(off(opened(conversions=(stun,)))).reasons[0]


@pytest.mark.parametrize("kw, why", [
    ({"tags": ("Channel",)}, "channelled"), ({"stats": ("x_hit_interval_ms",)}, "hits again"),
    ({"stats": ("action_attack_or_cast_time_uses_animation_length",)}, "animation"), ({"stats": ("active_skill_requires_X_glory",)}, "Glory"),
    ({"stats": ("statset_index_for_final_animation_combo_index",)}, "combo"), ({"stats": ("shield_charge_base_movement_speed",)}, "travels")])
def test_a_skill_whose_hits_or_time_are_open_is_refused(kw, why):
    s = score(opened(group=52, **kw))
    assert s.status == "refused" and "not settled" in s.reasons[0] and why in s.reasons[0]
    if "stats" in kw:  # also one the default takes, whose own weapon base is the only thing opened
        for implicits in ((), ((DISPLAY,),)):
            assert why in score(opened(implicits=implicits, **kw)).reasons[0]
        assert score(off(opened(**kw))).dps == PLAIN.dps


@pytest.mark.parametrize("tag, why", [("TargetsDestructibleCorpses", "corpse"), ("RequiresReadiedStance", "Ready Stance"), ("ActiveBlock", "answer to an enemy"),
                                      ("DualWieldOnly", "two weapons")])
def test_what_a_use_needs_and_no_input_declares_refuses_it(tag, why):
    s = opened(tags=(tag,))
    assert why in score(s).reasons[0] and score(off(s)).dps == PLAIN.dps


def test_a_state_only_the_text_names_and_a_channel_of_the_default():
    o = Open(snapshot())
    for skill in STATES:
        with pytest.raises(ValueError, match="not settled"):
            o.settled(skill, 1, 1, frozenset(), None, None)
    o.settled("fire", 1, 1, frozenset({"Channel"}), None, "Weapon 1", opened=False)  # the default has rules for both


def test_a_later_stat_set_of_an_opened_skill_needs_to_be_known():
    o = Open(snapshot())
    with pytest.raises(ValueError, match="do not say when stat set 2 hits"):
        o.settled("fire", 1, 2, frozenset(), None, None)
    with pytest.raises(ValueError, match="needs 1 Frenzy"):
        o.settled("SpearThrowPlayer", 1, 2, frozenset(), ChargeMethod("test", 0), None)
    o.settled("SpearThrowPlayer", 1, 2, frozenset(), ChargeMethod("test", 1), None)
    o.settled("RollingSlamPlayer", 1, 2, frozenset(), None, None)  # the first slam of every use
    with pytest.raises(ValueError, match="stat set 3"):
        o.settled("RollingSlamPlayer", 1, 3, frozenset(), None, None)
    with pytest.raises(ValueError, match="two weapons"):
        o.settled("fire", 1, 1, frozenset(), None, "Weapon 1")


def test_a_stat_set_that_shows_no_hit_damage_is_refused_only_when_opened():
    s = opened(stats=("display_statset_no_hit_damage",))
    assert "no hit damage" in score(s).reasons[0] and score(off(s)).dps == PLAIN.dps


def test_a_use_stat_counts_for_the_skill_whose_score_reads_it():
    least, bolts, own = "skill_minimum_use_time_ms", "base_number_of_crossbow_bolts", OWN_SPEED
    row = {"before": {"1": {"scored": []}, "2": {"hit: x": []}}, "after": "as before", "role": "primary"}
    no = {"before": {"1": {"hit: x": []}}, "after": "as before", "role": "primary"}
    got = claims({"a": {**row, "use": {least: [1], own: [1, 2]}}, "b": {**no, "use": {least: [1]}}, "load": {**no, "use": {bolts: [1]}, "loads": ["a"]},
                  "empty": {**no, "use": {bolts: [1]}, "loads": ["b"]}, "later": {**row, "use": {own: [2]}}})
    assert {k: {s: c[0] for s, c in v.items()} for k, v in got.items()} == {"a": {least: "partial", own: "modeled"}, "load": {bolts: "modeled"}}
    steps = {**row, "use": {STEP2: [1], catalog.STEP_STATS[1]: [1], LAST: [1]}}
    assert set(claims({"a": {**steps, "steps": [1, 1, 2]}})["a"]) == {STEP2, LAST}  # the third of three steps is the last one
    assert set(claims({"a": {**steps, "steps": [1, 1, 1, 2]}})["a"]) == {STEP2, catalog.STEP_STATS[1], LAST}
    assert not claims({"a": steps, "b": {**steps, **no, "steps": [1, 2]}})


def test_a_claim_of_a_shot_names_the_second_opt_in_and_one_of_a_skill_no_player_gets_is_dropped():
    bolts, own, need = "base_number_of_crossbow_bolts", OWN_SPEED, "active_skill_requires_X_frenzy_charges"
    row = {"before": {"1": {"scored": []}}, "after": "as before", "role": "primary"}
    shot = {**row, "role": "additional"}  # an additional effect of its gem: only the links2 snapshots hold it
    load = {"before": {"1": {"hit: x": []}}, "after": "as before", "role": "primary", "use": {bolts: [1], "active_skill_reload_speed_+%_final": [1]}, "loads": ["shot"]}
    got = claims({"shot": shot, "load": load, "both": {**load, "loads": ["shot", "main"]}, "main": row,
                  "gone": {**row, "use": {own: [1]}, "out": "unused"}, "own": {**shot, "use": {own: [1]}}, "wind": {**row, "use": {need: [1]}}})
    assert set(got) == {"load", "both", "own", "wind"}
    assert {c[0] for c in got["load"].values()} == {"partial"} == {got["own"][own][0]} and all("links2" in c[2] for c in got["load"].values())
    assert {c[0] for c in got["both"].values()} == {"modeled"}
    assert got["wind"][need][0] == "partial" and "does not change" in got["wind"][need][2]  # it only gates the use


def test_every_shot_of_the_census_is_an_additional_effect():
    skills = json.loads((ROOT / "docs/evidence/OPEN-SKILLS/census.json").read_text(encoding="utf-8"))["skills"]
    got = claims(skills)
    assert not [e for e in got if "out" in skills[e]]
    kinds = {e: {c[0] for c in got[e].values()} for e in got if "loads" in skills[e]}
    assert len(kinds) > 9 and kinds.pop("UnloadAmmoPlayer") == {"modeled"}  # it loads the basic shot, a main effect
    assert all(k == {"partial"} for k in kinds.values())


def mod(mid, family, stat=None, granted=()):
    return {"Id": mid, "Families": family, "GrantedEffectsPerLevel": list(granted), **{f"Stat{n}": stat if n == 1 else None for n in range(1, 9)}}


def tables(**over):
    t = {"Stats": [{"Id": x} for x in ("a", "b", "c")], "ModFamily": [{"Id": catalog.FAMILY}, {"Id": "Other"}],
         "Mods": [mod("Show", [0]), mod("Real", [1], 0)], "BaseItemTypes": [{"Id": "spear", "Implicit_Mods": [1, 0]}],
         "WeaponTypes": [{"BaseItemType": 0}], "ModGrantedSkills": [],
         "GemEffects": [{"GrantedEffect": 0, "AdditionalGrantedEffects": [1]}],
         "GrantedEffects": [{"Id": "Strike", "IsSupport": False, "StatSet": 0, "AdditionalStatSets": [1]},
                            {"Id": "Sup", "IsSupport": True, "StatSet": 0, "AdditionalStatSets": []}],
         "GrantedEffectStatSets": [{"Id": "one", "ImplicitStats": [0], "ConstantStats": [], "IgnoredStats": []},
                                   {"Id": "two", "ImplicitStats": [], "ConstantStats": [2], "IgnoredStats": [0]}],
         "GrantedEffectStatSetsPerLevel": [{"StatSet": 0, "FloatStats": [1], "AdditionalStats": [], "AdditionalFlags": []}]}
    return {**t, **over}


def test_the_catalog_reads_costs_ammunition_forms_and_use_values():
    kinds = ["Attack", catalog.AMMO, catalog.SHOT]
    effect = {"IsSupport": False, "AdditionalStatSets": []}
    t = {"Stats": [{"Id": "base_number_of_crossbow_bolts"}, {"Id": "other"}], "ActiveSkillType": [{"Id": k} for k in kinds],
         "ShapeShiftForms": [{"Id": "Human"}, {"Id": "Wolf"}], "CharacterShapeShiftBasicSkills": [{"ShapeShiftForm": 1}],
         "ActiveSkills": [{"ActiveSkillTypes": [1], "ShapeShiftForm": None, "Description": ""}, {"ActiveSkillTypes": [2], "ShapeShiftForm": None, "Description": ""},
                          {"ActiveSkillTypes": [0], "ShapeShiftForm": 1, "Description": "[DNT-UNUSED] x"}],
         "GrantedEffects": [{**effect, "Id": "Load", "StatSet": 0, "ActiveSkill": 0, "CostTypes": []}, {**effect, "Id": "Shot", "StatSet": 1, "ActiveSkill": 1, "CostTypes": [0]},
                            {**effect, "Id": "Old", "StatSet": 1, "ActiveSkill": 2, "CostTypes": []}],
         "GrantedEffectsPerLevel": [{"GrantedEffect": 0, "CostAmounts": []}, {"GrantedEffect": 1, "CostAmounts": [5]}],
         "GemEffects": [{"GrantedEffect": 0, "AdditionalGrantedEffects": [1]}, {"GrantedEffect": 2, "AdditionalGrantedEffects": []}],
         "GrantedEffectStatSets": [{"ConstantStats": [0, 1], "ConstantStatsValues": [2, 9]}, {"ConstantStats": [], "ConstantStatsValues": []}],
         "GrantedEffectStatSetsPerLevel": [{"StatSet": 0, "GemLevel": 3, "AdditionalStats": [0], "AdditionalStatsValues": [4]}],
         "BaseItemTypes": [{"Id": "xbow"}, {"Id": "axe"}], "WeaponTypes": [{"BaseItemType": 0, "ReloadTime": 800}, {"BaseItemType": 1, "ReloadTime": 0}]}
    assert catalog.use_values(t) == {"Load": {"1": {"base_number_of_crossbow_bolts": {"base": 2, "levels": {"3": 4}}}}}
    assert catalog.use_facts(t) == {"talisman_forms": ["Wolf"], "ammo": {"Shot": "Load"}, "reload_ms": {"xbow": 800}, "free": ["Load"], "forms": {"Old": "Wolf"},
                                    "grenades": []}
    t["ActiveSkillType"].append({"Id": catalog.GRENADE})
    t["ActiveSkills"].append({"ActiveSkillTypes": [0, 3], "ShapeShiftForm": None, "Description": ""})
    t["GrantedEffects"].append({**effect, "Id": "Lob", "StatSet": 1, "ActiveSkill": 3, "CostTypes": [0]})
    t["GemEffects"].append({"GrantedEffect": 3, "AdditionalGrantedEffects": []})
    t["GrantedEffectsPerLevel"].append({"GrantedEffect": 3, "CostAmounts": [5]})
    assert catalog.use_facts(t)["grenades"] == ["Lob"]


def test_the_catalog_lists_display_implicits_and_stat_sets():
    assert catalog.display_only(tables()) == ["Show"]
    assert catalog.skill_sets(tables()) == {"Strike": [["one", ["a", "b"], []], ["two", ["c"], ["a"]]]}


@pytest.mark.parametrize("over", [{"Mods": [mod("Show", [1]), mod("Real", [1], 0)]}, {"Mods": [mod("Show", [0], granted=[3]), mod("Real", [1], 0)]},
                                  {"ModGrantedSkills": [{"Mod": 0}]}])
def test_an_implicit_without_stats_that_does_more_than_print_stops_the_capture(over):
    with pytest.raises(ValueError, match="not display only"):
        catalog.display_only(tables(**over))


def test_the_snapshot_is_pinned():
    snap = snapshot()
    assert catalog.load(snap, content_hash(snap)) is snap
    bad = copy.deepcopy(snap)
    bad["lucky_rolls"] = 1
    for s, h in ((snap, "0" * 64), (bad, content_hash(bad))):
        with pytest.raises(ValueError, match="stale"):
            catalog.load(s, h)


# --- combos, grenades, timed hits, later sets ---------------------------------------------------------------------------------------

STEP2, LAST = catalog.STEP_STATS[0], catalog.FINAL_STAT


def combo(steps=(1, 1, 2), bp=12000, flag=True, speed=None, **kw):
    """fire (15 * 1.5 per hit, 0.5 s) with a second stat set of multiplier `bp`; speed: the final attack speed of that set."""
    own = {} if speed is None else {"values": {"fire": {"2": {OWN_SPEED: {"base": speed, "levels": {}}}}}, "own": (OWN_SPEED,)}
    return opened(parts=(stat_set(2, multiplier_bp=bp, use_set_attack_multi=flag),), combos={"fire": list(steps)}, stats=(LAST,), **own, **kw)


def test_a_combo_scores_the_whole_chain_of_its_steps():
    # 22.5 a hit in the first set, 18 in the second (whole client numbers: the score rounds each hit as it does alone).
    s, first = combo(), score(opened())
    alone = s._score_one(replace(build(items=(wear("Weapon 1", "bow1"),)), part=2), bare(), step=True)
    got = score(s)
    assert alone.average_hit < first.average_hit and got.average_hit == F(2 * first.average_hit + alone.average_hit, 3)
    assert got.rate == first.rate == 2 and got.dps == F(2 * first.dps + alone.dps, 3) and got.gaps["steps"] == [1, 1, 2]
    assert got.dps == got.damage * got.rate
    assert score(s, bare()).dps == s.score(build(items=(wear("Weapon 1", "bow1"),), part=2), bare()).dps  # the same chain from any step


def test_each_step_of_a_combo_takes_its_own_time():
    # Steps of 500, 500 and 500 / 0.5 ms: 3 uses in 2 s.
    slow, plain = score(combo(speed=-50)), score(combo())
    assert slow.rate == F(3, 2) and slow.average_hit == plain.average_hit and slow.dps == plain.dps * F(3, 4)
    by_speed = [score(combo(speed=n)).dps for n in (-50, -10, 0, 40)]
    by_hit = [score(combo(bp=n)).dps for n in (5000, 12000, 30000)]
    assert by_speed == sorted(set(by_speed)) and by_hit == sorted(set(by_hit))


def test_a_combo_is_refused_by_the_default_with_a_bad_step_and_with_two_weapons():
    assert "combo, stat set 2" in score(opened(parts=(stat_set(2, status="no stat level", stat_level_row=None, multiplier_bp=None),), combos={"fire": [1, 2]})).reasons[0]
    with pytest.raises(ValueError, match="two weapons"):
        Open(snapshot(combos={"fire": [1, 1]})).settled("fire", 1, 1, frozenset(), None, "Weapon 1", opened=False)
    s = combo()
    assert "two weapons" in s._score_one(build(items=(wear("Weapon 1", "bow1"),)), bare(), hand="Weapon 1").reasons[0]
    assert score(off(combo())).dps == PLAIN.dps  # without the snapshot the first set, as before


def test_a_report_that_reads_one_hit_of_a_combo_gets_the_weakest_step():
    s, probe = combo(speed=-50), {}
    s._score_one(build(items=(wear("Weapon 1", "bow1"),)), bare(), probe)
    alone = {}
    s._score_one(build(items=(wear("Weapon 1", "bow1"),), part=2), bare(), alone, step=True)
    assert probe["steps"] == (1, 1, 2) and probe["rate"] == F(3, 2) and probe["breakdown"] == alone["breakdown"]


def test_a_combo_gives_one_recovery_report_at_the_rate_of_its_chain(monkeypatch):
    from pob2opt.combat.leech import Scenario as LeechScenario
    from test_leech import SNAP as LEECH
    s, seen = combo(speed=-50), []
    monkeypatch.setattr(s, "leech", LEECH)
    monkeypatch.setattr(s, "leech_scenario", LeechScenario(enemy_level=30))
    real = s._leech
    s._leech = lambda b, d, strikes, rate, *a, **k: seen.append((len(strikes), rate)) or real(b, d, strikes, rate, *a, **k)
    got = score(s)
    assert got.status == "scored", got.reasons
    assert seen[-1] == (3, F(3, 2))  # the mean of the three steps


def test_the_coverage_of_a_combo_is_that_of_its_worst_step(monkeypatch):
    s, b = combo(), build(items=(wear("Weapon 1", "bow1"),))
    real = s._score_one
    monkeypatch.setattr(s, "_score_one", lambda build, *a, step=False, **k: replace(real(build, *a, step=step, **k), **({"coverage": F(1, build.part)} if step else {})))
    got = s.score(b, bare())
    assert got.coverage == F(1, 2) and not got.ranked and "below threshold" in got.reasons[0]


def test_combo_lengths_reads_chains_templates_and_blocks():
    text = '''animations { // a = b then c;
      Slash = Slash1 speed 2; then Slash2;
        then Slash3;
      One = Slash1; /* then Slash2; */
      Template::Two = X; then Y;
      Mixed = Template::Two; then "then"; 
      dual { Slash = A; then B; } }'''
    got = catalog.combo_lengths(text)
    assert got["Slash"] == {1: {3}, 2: {2}} and got["One"] == {1: {1}} and got["Mixed"] == {1: {3}}


def test_the_stat_set_of_each_step_follows_the_client_rule():
    controllers = {None: "a { Three = A; then B; then C; Two = A; then B; pair { Three = A; then B; } }", "Wolf": "a { Three = A; then B; then C; then D; }"}
    t = {"Animation": [{"Id": "Three"}, {"Id": "Two"}, {"Id": "Gone"}], "GemEffects": [{"GrantedEffect": i, "AdditionalGrantedEffects": []} for i in range(5)],
         "GrantedEffects": [{"Id": n, "IsSupport": False, "Animation": a, "AdditionalStatSets": [1, 2][:k]} for n, a, k in
                            (("End", 0, 2), ("Short", 1, 2), ("Pack", 0, 1), ("None", 2, 2), ("Plain", 0, 2))]}
    v = {n: {"1": {k: {"base": x, "levels": {}} for k, x in row.items()}} for n, row in
         {"End": {STEP2: 1, LAST: 2}, "Short": {STEP2: 1, LAST: 2}, "Pack": {STEP2: 1, LAST: 2}, "None": {LAST: 1}}.items()}
    got = catalog.combos(t, controllers, v, {"Pack": "Wolf"})
    # Short has two steps, so the last one follows the first; Pack has one later set, which its index 2 falls back to; None has no such animation.
    assert got == {"End": [1, 2, 3], "Short": [1, 3], "Pack": [1, 2, 1, 2]}


def test_a_later_set_of_an_attack_adds_to_the_multiplier_of_the_first():
    row = {"status": "ok", "use_set_attack_multi": False, "multiplier_bp": 12000}
    assert later_set(row, 15000)["multiplier_bp"] == 17000 and later_set({**row, "use_set_attack_multi": True}, 15000)["multiplier_bp"] == 12000
    empty = later_set({**row, "status": "no damage evidence", "multiplier_bp": 10000}, 15000)
    assert (empty["status"], empty["multiplier_bp"]) == ("ok", 15000)
    assert later_set({**row, "status": "no stat level", "multiplier_bp": None}, 15000)["status"] == "no stat level"
    b = build(items=(wear("Weapon 1", "bow1"),), part=2)
    own, added = (combo(flag=f, steps=(2, 2)).score(b, bare()) for f in (True, False))
    assert float(added.average_hit / own.average_hit) == pytest.approx(17 / 12, abs=0.05)


def test_a_grenade_is_thrown_with_the_crossbow_and_a_martial_attack_with_any_of_its_weapons():
    assert score(opened(weapon="Crossbow", grenades=["fire"])).dps == PLAIN.dps and score(opened(weapon="Crossbow")).status == "refused"
    def asks(name):
        s = opened()
        s.replay._reqs[("fire",)]["requirement_id"] = name  # the list of classes it takes still holds the bow
        return s
    assert score(asks(MARTIAL)).dps == PLAIN.dps
    for s in (off(asks(MARTIAL)), asks("Any Other Thing")):
        assert score(s).status == "refused" and "weapon" in score(s).reasons[0]


def test_a_charge_that_changes_no_hit_is_not_asked_for(monkeypatch):
    monkeypatch.setattr("pob2opt.combat.open_skills.OPTIONAL_CHARGES", OPTIONAL_CHARGES | {"fire"})
    s = opened(tags=("ConsumesCharges",))
    assert score(s).dps == PLAIN.dps and "charge method" in score(off(s)).reasons[0]
    monkeypatch.undo()
    assert "charge method" in score(opened(tags=("ConsumesCharges",))).reasons[0]


def pulsing(monkeypatch, every=300, most=2, lasts=2000, **kw):
    monkeypatch.setitem(catalog.PULSES, "fire", ("x_hit_interval_ms", "x_most"))
    return opened(stats=("x_hit_interval_ms",), **kw, values=values(x_hit_interval_ms=every, x_most=most, **{catalog.DURATION: lasts}))


def test_a_placed_object_hits_after_each_interval_and_is_replaced_after_its_last_hit(monkeypatch):
    # 2000 // 300 = 6 hits a use, the last after 1.8 s, 2 objects at once: one use every 0.9 s.
    s = score(pulsing(monkeypatch))
    assert s.average_hit == PLAIN.average_hit and s.rate == F(10, 9) and s.dps == PLAIN.damage * 6 * F(10, 9)
    assert score(pulsing(monkeypatch, lasts=2099)).damage == s.damage  # no part of a hit
    assert score(pulsing(monkeypatch, lasts=300, most=9)).rate == PLAIN.rate  # never faster than it can be used
    for bad in ({"every": 0}, {"every": -5}, {"most": 0}):
        assert "no interval or no limit" in score(pulsing(monkeypatch, **bad)).reasons[0]
    for short in (299, 0, -5):
        assert "ends before its first hit" in score(pulsing(monkeypatch, lasts=short)).reasons[0]
    by_limit = [score(pulsing(monkeypatch, most=n)).dps for n in (1, 2, 3, 9)]
    assert by_limit == sorted(by_limit)
    monkeypatch.undo()
    assert "hits again" in score(opened(stats=("x_hit_interval_ms",))).reasons[0]


def with_stats(s, *stats, **kw):
    return s.score(replace(build(items=(wear("Weapon 1", "bow1"),)), extra_stats=tuple(("t", st, v) for st, v in stats), **kw), bare())


def test_the_wait_for_the_hits_of_an_object_is_no_use_time(monkeypatch):
    s, probe, plain = pulsing(monkeypatch), {}, {}
    s._score(build(items=(wear("Weapon 1", "bow1"),)), bare(), probe)
    off(s)._score(build(items=(wear("Weapon 1", "bow1"),)), bare(), plain)
    assert probe["bound"].duration_us == plain["bound"].duration_us and probe["bound"].wait_us == 900_000 and plain["bound"].wait_us == 0


def test_duration_modifiers_set_the_hits_and_the_life_of_an_object(monkeypatch):
    s, name = pulsing(monkeypatch), "skill_effect_duration_+%"
    longer = with_stats(s, (name, 50))
    assert longer.damage == PLAIN.damage * 10 and longer.rate == F(2, 3)  # 3 s: ten hits, the next use after 1.5 s
    assert longer.gaps["object"]["lasts_ms"] == 3000 and longer.gaps["object"]["read"] == [["t", name, 50]]
    assert with_stats(s, (name, -50)).damage == PLAIN.damage * 3
    assert "ends before its first hit" in with_stats(s, (name, -90)).reasons[0]
    final = with_stats(s, ("support_reduced_duration_skill_effect_duration_+%_final", -50))
    assert final.damage == PLAIN.damage * 3
    got = [with_stats(s, (name, v)) for v in range(-84, 200, 7)]
    assert all(a.dps <= b.dps and a.rate >= b.rate for a, b in zip(got, got[1:]))  # never less damage, never more uses to pay
    tribute = ("skill_effect_duration_+%_per_10_tribute", 5)
    more = ("orb_skill_limit_+", 1)
    assert with_stats(s, tribute, more).gaps["object"]["unread"] == [["t", *tribute], ["t", *more]]  # no count of Tribute is declared, the limit is the base
    monkeypatch.undo()
    assert "object" not in with_stats(opened(), (name, 50)).gaps


def test_the_next_object_of_a_totem_is_not_timed(monkeypatch):
    assert score(pulsing(monkeypatch)).status == "scored"
    s = score(pulsing(monkeypatch, tags=("UsedByTotem",)))
    assert s.status == "refused" and "when a totem uses it again" in s.reasons[0]


def test_the_duration_is_read_only_of_a_skill_whose_hits_follow_it(monkeypatch):
    stats = (catalog.DURATION, "some_skill_stat")
    assert Open(snapshot(stats)).gaps("fire", 1)["unread"] == sorted(stats)
    monkeypatch.setitem(catalog.PULSES, "fire", ("a", "b"))
    assert Open(snapshot(stats)).gaps("fire", 1)["unread"] == ["some_skill_stat"]
    row = {"before": {"1": {"scored": []}}, "after": "as before", "use": {catalog.DURATION: [1]}, "role": "primary"}
    assert not claims({"a": row})


def test_the_skills_no_count_may_hold():
    from pob2opt.combat import skill_kinds
    none = "base_deal_no_damage"
    o = Open(snapshot(ammo={"shot": "load"}, free=["idle"], skills={"a": [["s", [none], []], ["t", [], []]], "b": [["s", [none], []], ["t", [], [none]]], "c": []}))
    assert skill_kinds.left_out(o, {"old"}) == {"unused": ["old"], "ammunition": ["load"], "no_cost": ["idle"], "no_damage": ["a"]}


def test_a_combo_has_no_action_timing():
    s = combo()
    t = s.score_timing(build(items=(wear("Weapon 1", "bow1"),)), bare())
    assert t.status == "refused" and "no use timing" in " ".join(t.reasons)


# --- what the coverage map counts ---------------------------------------------------------------------------------------------------

def test_the_coverage_map_counts_the_skills_a_stat_can_apply_to(monkeypatch, tmp_path):
    import coverage_map as cm
    ok, no, still = {"scored": []}, {"hit: x": []}, {"hit: stat set 1 deals no damage (base_deal_no_damage)": []}
    rows = {"a": {"before": {"1": ok}, "after": "as before"}, "b": {"before": {"1": no}, "after": {"1": ok}}, "c": {"before": {"1": still, "2": ok}, "after": "as before"},
            "d": {"before": {"1": ok, "2": no}, "after": "as before"}, "e": {"before": {"1": still}, "after": "as before"}, "f": {"before": {"1": no}, "after": "as before", "out": "unused"}}
    kinds = {"kinds": {"spell": {"scored": ["aPlayer"], "open": ["bPlayer"], "skills": 2}},
             "left_out": {"unused": ["fPlayer"], "ammunition": ["loadPlayer"], "no_cost": ["bPlayer"], "no_damage": ["ePlayer"]}}
    for name, record in (("OPEN_SKILLS", {"skills": rows}), ("SKILL_KINDS", kinds), ("MOVING_SKILLS", {"moves": {"a": ["x"], "b": ["x"]}})):
        (tmp_path / name).write_text(json.dumps(record), encoding="utf-8")
        monkeypatch.setattr(cm, name, tmp_path / name)
    assert cm.scored_skills() == ({"a", "b", "c"}, {"b"}, {"f"})  # e has no part to score, d one that is refused
    ramp = "movement_speed_acceleration_+%_per_second_while_performing_action"
    penalty = "movement_speed_penalty_+%_while_performing_action"
    claims_, *_, own = cm.movement_claims([{"id": k, "stats": [ramp]} for k in "acf"])
    assert claims_[penalty][0] == "modeled_declared" and {k: v["x"][0] for k, v in own.items()} == {"a": "modeled_declared", "b": "partial"}  # f does not count
    assert cm.movement_claims([{"id": k, "stats": [ramp]} for k in "abc"])[0][penalty][0] == "partial"  # b needs a second opt-in
    skills = [{"id": k + "Player", "types": ["Attack"]} for k in ("a", "b", "c", "e", "f", "load")]
    assert cm.skill_kind_counts(skills)["Attack"] == (2, 3)
    cost = cm.defence3_claims(skills)["attack_mana_cost_+%"]
    assert cost[0] == "partial" and "scored for 1 of 3 Attack skills" in cost[2]  # a, c and e: b costs nothing


def test_a_gem_that_scores_only_when_opened_is_a_second_opt_in(monkeypatch):
    import check_gem_levels as g
    from types import SimpleNamespace as N
    from pob2opt.evaluation import gem_claims
    sc = N(replay=N(open_skills=None), open_skills=None)
    monkeypatch.setattr(g, "try_gem", lambda sc, *a, hosts: ("main skill", "") if sc.open_skills == sc.replay.open_skills == "snap" and not hosts else ("", "no"))
    assert g.try_open(sc, None, "x", {}, "snap") == "open skill" and g.try_open(sc, None, "x", {}, None) == ""
    assert sc.open_skills is None is sc.replay.open_skills and gem_claims.SECOND["open skill"] == "open skills"


# --- the committed census ---------------------------------------------------------------------------------------------------------

def test_the_census_summary_follows_from_its_rows():
    data = json.loads((ROOT / "docs/evidence/OPEN-SKILLS/census.json").read_text(encoding="utf-8"))
    assert data["schema"] == census.SCHEMA
    assert json.loads(json.dumps(census.summary(data))) == data["summary"]
    for when in ("before", "after"):
        s = data["summary"][when]
        assert s["skills_scored"] + sum(g["count"] for g in s["skills"].values()) == data["summary"]["total_skills"] == len(data["skills"]) - data["summary"]["left_out"]["skills"]
        assert s["bases_scored"] + sum(s["bases"].values()) == data["summary"]["total_bases"] == len(data["bases"])
    spears = [r for r in data["bases"].values() if r["class"] == "Spear"]
    assert spears and all(r["before"] != "scored" for r in spears)
    assert {r["after"].split()[-1] for r in spears if r["after"] != "scored"} == {
        "local_weapon_implicit_strikes_are_ancestral_boosted_once_every_x_ms", "repeat_last_step_of_combo_attack"}
    assert not data["summary"]["bases_no_longer_ranked"]
    assert {census.group_of(r["before"]) for r in spears} == {"weapon base: no stats", "invalid base weapon"}  # one starts at 0


def test_the_always_hit_claim_states_the_census_counts():
    from pob2opt.combat.block import SKILL_STATS
    n = json.loads((ROOT / "docs/evidence/OPEN-SKILLS/census.json").read_text(encoding="utf-8"))["summary"]["always_hit"]
    assert f"{n['default']} of {n['parts']} gem skill parts" in SKILL_STATS["global_always_hit"]


def test_the_group_table_simulates_only_the_records():
    import open_skill_groups as g
    row = {"before": {"1": {"hit: x": []}}, "after": "as before"}
    old = {"skills": {"aPlayer": {**row, "after": {"1": {"hit: skill is not settled: it needs a corpse; two": []}}}, "bPlayer": row, "cPlayer": {**row, "out": "unused"},
                      "dPlayer": row, "ePlayer": {**row, "after": {"1": {"scored": []}}}}}
    types = {"aPlayer": ["Spell"], "bPlayer": ["Attack"], "dPlayer": ["Persistent"]}
    assert g.groups(old, types) == {"it needs a corpse": ["aPlayer"], "x": ["bPlayer"]}
    kinds = {"kinds": {"spell": {"scored": [], "open": ["bPlayer"], "skills": 2}}, "left_out": {"unused": [], "ammunition": []}}
    stats = {"aPlayer": [g.OWN[0], "other"]}
    c, k, m = g.world(old, kinds, {"moves": {"bPlayer": ["x"]}}, types, stats, ["aPlayer"], ["bPlayer"])
    assert k["kinds"]["spell"]["open"] == ["aPlayer"] and m["moves"] == {"aPlayer": [g.OWN[0]]}
    assert g.main_reason(c["skills"]["aPlayer"]["after"]) == "scored" and g.main_reason(c["skills"]["bPlayer"]["after"]) == "refused"
    assert kinds["kinds"]["spell"]["open"] == ["bPlayer"]  # the records themselves stay
    assert g.compare({1: ("partial", "a"), 2: ("partial", "scored for 1 of 4 x"), 3: ("partial", "c"), 4: ("partial", "for 1 of the 2 y")},
                     {1: ("modeled", ""), 2: ("partial", "scored for 3 of 4 x"), 3: ("partial", "c"), 4: ("partial", "for 2 of the 2 y, 1 more")}) == (1, 2, 3, 1)


def test_the_census_groups_drop_the_ids():
    assert census.group_of("hit: mod[1993]: no stats") == "weapon base: no stats"
    assert census.group_of("hit: stat set 2 deals no damage (x); without that flag: 1") == "the stat set deals no damage"
    assert census.group_of("hit: skill damage conversion refused: x (y)") == "skill damage conversion refused"
    assert census.group_of("hand Weapon 1: hit: skill is not settled: x; y; hand Weapon 2: hit: skill is not settled: x; y") == "skill is not settled"
    assert census.main_reason({"1": {"hit: a": ["Bow"], "hit: b": ["Claw", "Spear"]}}) == "b"
    assert census.main_reason({"1": {"hit: a": []}, "2": {"scored": []}}) == "scored"
