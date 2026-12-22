"""Movement and travel (#370, opt-in): the capture, the speed rules, moving while using a skill, the ways to travel and
`ClientScorer.score_movement`. The snapshot is built from synthetic tables; the scorer runs on the synthetic engine of test_client_score."""
import math
import re
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402
import test_condition_derivations as tcd  # noqa: E402
from test_client_score import build, profile  # noqa: E402

from pob2opt.catalog import movement as catalog  # noqa: E402
from pob2opt.combat import movement as model  # noqa: E402
from pob2opt.combat import uptime  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import movement_score  # noqa: E402

OT = "Pathfinding\n{\n\tbase_speed = 37\n}\nStats\n{\n\tbase_presence_radius = 40\n\tsprint_movement_speed_+% = 50\n}\n"
WORDS = {"increased": "{0}% increased Movement Speed "}


def sample(stat):
    """A client line that fits the wording pattern of a vocabulary stat."""
    role, scope, pattern = catalog.VOCAB[stat]
    text = re.sub(r"\((\w+)\|\w+\)", r"\1", pattern).replace("metres?", "metre").replace(".*Killed.*", "if you've Killed")
    return text.replace("\\", "").strip("^$")


def csd(change=()):
    lines = []
    for stat in catalog.VOCAB:
        lines += ["description", f"\t1 {stat}", "\t1", f'\t\t# "{dict(change).get(stat, sample(stat))}"']
    return "\n".join(lines) + "\n"


STATS = list(dict.fromkeys((*catalog.VOCAB, *catalog.EFFECT_STATS, catalog.MOVES)))
N = {s: i for i, s in enumerate(STATS)}


def tables():
    def stat_set(const, flags=()):
        return {"ImplicitStats": [N[f] for f in flags], "ConstantStats": [N[s] for s in const], "ConstantStatsValues": list(const.values())}

    def effect(name, ref, cast=1000, still=False, more=()):
        return {"Id": name, "StatSet": ref, "AdditionalStatSets": list(more), "CastTime": cast, "CooldownNotRecoverDuringActive": still}
    return {
        "Stats": [{"Id": s} for s in STATS],
        "KeywordPopups": [{"Id": "ArmourPenalties", "Definition": "Players will have a less Movement Speed penalty"},
                          {"Id": "Sprint", "Definition": "Sprinting grants 50% increased Movement Speed by default."},
                          {"Id": "Presence", "Definition": "By default this has a 4 metre radius."}],
        "BaseItemTypes": [{"Id": "plate"}, {"Id": "robe"}],
        "ArmourTypes": [{"BaseItemType": 0, "IncreasedMovementSpeed": -500}, {"BaseItemType": 1, "IncreasedMovementSpeed": 0}],
        "GrantedEffects": [effect("fire", 0), effect("DodgeRollPlayer", 1, 750), effect("blink", 2, 700), effect("charge", 3),
                           effect("mobility", 4), effect("other", 5), effect("free", 6)],
        "GrantedEffectsPerLevel": [{"GrantedEffect": 2, "Level": 1, "StoredUses": 1, "Cooldown": 4000},
                                   {"GrantedEffect": 3, "Level": 1, "StoredUses": 0, "Cooldown": 0},
                                   {"GrantedEffect": 0, "Level": 1, "StoredUses": 0, "Cooldown": 0}],
        "GrantedEffectStatSets": [stat_set({catalog.ACTION: -70, catalog.RAMP: 160, catalog.LOCK: 50}, (catalog.MOVES,)),
                                  stat_set({catalog.ROLL: 46}), stat_set({}), stat_set({catalog.CHARGE[0]: 90, catalog.CHANNEL: 500}),
                                  stat_set({catalog.SUPPORT_PENALTY[0]: -25}), stat_set({}), stat_set({}, (catalog.MOVES,))],
        "GrantedEffectStatSetsPerLevel": [{"StatSet": 2, "GemLevel": 1, "FloatStats": [], "BaseResolvedValues": [],
                                           "AdditionalStats": [N[catalog.BLINK]], "AdditionalStatsValues": [40]}]}


def snapshot():
    snap = catalog.build(tables(), OT, csd())
    return catalog.load(snap, content_hash(snap))


SNAP = snapshot()


def got(*pairs):
    return model.collect([("t", s, v) for s, v in pairs])


# ---- the snapshot ---------------------------------------------------------------------------------------------------------------

def test_the_snapshot_holds_speeds_penalties_and_the_effects_that_carry_a_movement_stat():
    assert (SNAP["base_speed"], SNAP["sprint_pct"], SNAP["armour_permyriad"]) == (37, 50, {"plate": -500})
    assert set(SNAP["effects"]) == {"fire", "DodgeRollPlayer", "blink", "charge", "mobility", "free"}
    assert SNAP["effects"]["blink"]["uses"] == {"1": [4000, 1]} and "uses" not in SNAP["effects"]["fire"]
    assert catalog.stats_at(SNAP, "fire", 1) == ({catalog.ACTION: -70, catalog.RAMP: 160, catalog.LOCK: 50}, True)
    assert catalog.stats_at(SNAP, "free", 1) == ({}, True)  # usable while moving, with no slow
    assert catalog.stats_at(SNAP, "blink", 1) == ({catalog.BLINK: 40}, False) and catalog.stats_at(SNAP, "other", 1) == ({}, False)


def test_a_changed_client_refuses_the_capture():
    with pytest.raises(ValueError, match="does not match its role"):
        catalog.build(tables(), OT, csd({"base_movement_velocity_+%": "{0}% more Movement Speed"}))
    with pytest.raises(ValueError, match="base_speed"):
        catalog.build(tables(), OT.replace("base_speed", "speed"), csd())
    with pytest.raises(ValueError, match="Sprint popup"):
        catalog.build(tables(), OT.replace("= 50", "= 40"), csd())
    with pytest.raises(ValueError, match="ten units per metre"):
        catalog.build(tables(), OT.replace("= 40", "= 30"), csd())
    with pytest.raises(ValueError, match="stale"):
        catalog.load(SNAP, "0" * 64)


def test_windows_line_endings_change_nothing():
    crlf = catalog.build(tables(), OT.replace("\n", "\r\n"), csd().replace("\n", "\r\n"))
    assert content_hash(crlf) == content_hash(SNAP)


# ---- walking speed --------------------------------------------------------------------------------------------------------------

def test_increases_add_and_final_multipliers_round_to_a_whole_percent():
    total, parts = model.total_percent(got(("base_movement_velocity_+%", 30), ("vivisection_movement_speed_+%_final", -10)), {}, {}, -650)
    # 0.9 x 0.935 = 0.8415: -15.85 rounds to -16; 130 x 0.84 = 109.2 rounds to 109
    assert parts["final"] == -16 and total == 9 and parts["rounded"]


def test_half_away_from_zero():
    assert [model.half_away(F(x, 2)) for x in (-5, -3, 3, 5)] == [-3, -2, 2, 3]
    assert model.total_percent({}, {}, {}, -650)[0] == -7  # 5% body armour and 1.5% shield: -6.5


def test_a_condition_counts_for_its_uptime_and_a_charge_for_its_average():
    g = got(("movement_velocity_+%_when_on_low_life", 20), ("movement_velocity_+%_per_frenzy_charge", 4))
    total, parts = model.total_percent(g, {"when on Low Life": 0.25, "per Frenzy Charge": 1.5}, {})
    assert total == 11 and not parts["rounded"]
    assert model.conditions(g) == {"when on Low Life", "per Frenzy Charge"}


def test_ignoring_armour_and_the_base_floor():
    assert model.total_percent(got(("ignore_armour_movement_penalties", 1)), {}, {}, -500)[0] == 0
    slow = ("base_movement_velocity_+%", -20)
    assert model.total_percent(got(slow), {}, {})[0] == -20
    assert model.total_percent(got(slow, ("movement_speed_cannot_be_reduced_below_base", 1)), {}, {})[0] == 0


def test_evasion_steps_cap_at_75():
    g = got(("movement_velocity_+1%_per_X_evasion_rating", 100))
    assert [model.total_percent(g, {}, {"Evasion": e})[0] for e in (199, 5000, 50_000)] == [1, 50, 75]


def test_the_single_modifiers_ignore_everything_but_sprinting():
    g = got(("movement_speed_is_only_base_+1%_per_x_evasion_rating", 600), ("base_movement_velocity_+%", 30))
    assert model.total_percent(g, {}, {"Evasion": 6100}, -500)[0] == 35
    assert model.total_percent(g, {}, {"Evasion": 10 ** 6}, -500)[0] == 75
    assert model.total_percent(g, {}, {"Evasion": 6100}, -500, 50)[0] == 85
    spirit = got(("abyss_socketable_movement_speed_is_only_base_+%_per_15_spirit_up_to_+40%", 2))
    assert [model.total_percent(spirit, {}, {"Spirit": s})[0] for s in (44, 1000)] == [4, 40]


def test_sprinting_adds_to_the_sum_of_increases():
    assert model.total_percent(got(("base_movement_velocity_+%", 30), ("sprint_movement_speed_+%", 10)), {}, {}, 0, 50)[0] == 90


# ---- moving while using a skill ---------------------------------------------------------------------------------------------------

def test_penalty_modifiers_scale_the_skills_own_slow():
    g = got(("movement_speed_penalty_+%_while_performing_action", -20), ("movement_speed_penalty_+%_while_performing_fire_skills", -10),
            ("deadeye_movement_speed_penalty_+%_final_while_performing_action", -25))
    assert model.action_multiplier(-70, {}, (), ()) == (F(3, 10), 0)
    assert model.action_multiplier(-70, g, (), ()) == (1 - F(7, 10) * F(60, 100), -40)
    assert model.action_multiplier(-70, g, (), ("Fire",))[1] == -48  # 0.7 x 0.75 = 0.525: -47.5 rounds away from zero
    assert model.action_multiplier(-70, {}, (30,), ())[0] == 1 - F(7, 10) * F(130, 100)
    assert model.action_multiplier(-100, {}, (30,), ())[0] == 0


def test_the_average_multiplier_follows_the_ramp_and_the_lock():
    assert model.average_multiplier(0.3, 0, None, 1, 1) == pytest.approx(0.3)
    assert model.average_multiplier(0.3, 0, 50, 1, 1) == pytest.approx(0.65)
    # down from 1 to 0.3 in 0.4375 s, held to 1 s, back up in 0.4375 s, at full speed to 2 s
    want = (0.65 * 0.4375 + 0.3 * (1 - 0.4375) + 0.65 * 0.4375 + (1 - 0.4375)) / 2
    assert model.average_multiplier(0.3, 160, 50, 2, 2) == pytest.approx(want)
    assert model.average_multiplier(0.3, 160, None, 1, 1) == pytest.approx(0.3)  # never released: the slow holds
    assert model.average_multiplier(0.3, 160, 50, 0.5, 2) > model.average_multiplier(0.3, 160, 50, 2, 2)


# ---- ways to travel ---------------------------------------------------------------------------------------------------------------

def test_a_leg_is_faster_while_the_kill_is_recent():
    pace = model.Pace(40, 20, 4)
    assert pace.time(0, 80) == 2 and pace.time(0, 200) == 4 + 2 and pace.distance(3, 2) == 60
    assert model.Pace(0, 0).time(0, 10) == math.inf


def test_dodge_roll_distance_and_time_scale_with_the_root_of_speed():
    t, d = model.roll_time(46, {}, 46, 800, 0, True)
    assert t == pytest.approx(0.8) and d["first_roll"]["units"] == 46
    t, d = model.roll_time(200, {}, 46, 800, 44, True)
    assert d["first_roll"] == {"units": 55, "seconds": pytest.approx(0.8 / 1.2)} and d["rolls"] == 4
    fast = model.roll_time(46, got(("dodge_roll_speed_+%", 21)), 46, 800, 0, True)[0]
    assert fast == pytest.approx(0.8 / 1.1)
    fresh = got(("dodge_roll_travel_distance_+_if_not_dodge_rolled_recently", 10))
    assert model.roll_time(56, fresh, 46, 800, 0, True)[1]["rolls"] == 1 and model.roll_time(56, fresh, 46, 800, 0, False)[1]["rolls"] == 2


def test_blinks_are_used_when_ready_and_the_rest_is_walked():
    walk = model.Pace(20, 20)
    assert model.blink_time(100, walk, 40, 0.5, 4, 1, 1, True) == (pytest.approx(3.5), 1)
    # ready again 4 s after the first use started (3.5 s of walking, 70 units), a second blink covers the rest
    assert model.blink_time(150, walk, 40, 0.5, 4, 1, 1, True) == (pytest.approx(4.5), 2)
    assert model.blink_time(150, walk, 40, 0.5, 4, 1, 1, False)[0] == pytest.approx(5.0)
    assert model.blink_time(100, walk, 40, 0.5, 4, 1, 0, True)[1] == 1  # after 4 s of walking 20 units are left: 0.5 s beats 1 s
    assert model.blink_time(40, walk, 40, 3, 4, 1, 1, True) == (2, 0)  # slower than walking
    assert model.blink_time(120, walk, 40, 0.5, 4, 3, 3, True) == (pytest.approx(1.5), 3)


def test_a_route_counts_the_leg_the_fight_and_the_distance_the_skill_does_not_cover():
    r = model.route(1000, 100, 5, 0, 0, 20)
    assert r["route_dps"] == pytest.approx(1000 / 15) and r["contact_share"] == pytest.approx(10 / 15)
    r = model.route(1000, 100, 5, 60, 4, 20)
    assert r["moving_apart_s"] == pytest.approx(1) and r["moved_while_attacking_units"] == 40
    assert model.route(1000, 100, 5, 0, 0, 20, 400)["fight_s"] == 6
    with pytest.raises(ValueError, match="no damage"):
        model.route(1000, 0, 5, 0, 0, 20)


@pytest.mark.parametrize("bad", [dict(leg_units=0), dict(leg_units=1.5), dict(mode="fly"), dict(mode="blink"), dict(mode="roll"),
                                 dict(roll_ms=700), dict(charge_hits=1), dict(skill=("blink", 1)), dict(life=0), dict(fight_units=-1)])
def test_a_scenario_is_validated(bad):
    with pytest.raises(ValueError):
        model.Scenario(**{"leg_units": 60, **bad})


# ---- the scorer -----------------------------------------------------------------------------------------------------------------

def scorer(movement=SNAP):
    s = tcd.scorer()
    s.movement = movement
    return s


def stats(*pairs, **kw):
    return uptime.Scenario(stats=tuple((s, v, "t") for s, v in pairs), **kw)


ROUTE = model.Scenario(60, life=20_000)
HASTE = ("base_movement_velocity_+%", 30)


def run(scenario=ROUTE, *pairs, up=None, **kw):
    return scorer().score_movement(build(**kw), profile(), replace(scenario, uptime=up or stats(*pairs)))


def test_score_movement_needs_its_snapshots_and_changes_nothing_else():
    with pytest.raises(ValueError, match="movement, uptime and conditions"):
        scorer(None).score_movement(build(), profile(), ROUTE)
    assert scorer().score(build(), profile()).digest == tcd.scorer().score(build(), profile()).digest


def test_movement_speed_raises_the_route_dps_and_is_counted():
    plain, fast = run(), run(ROUTE, HASTE)
    assert plain.status == "scored" and plain.rule.endswith("+movement") and plain.speed["units_per_s"] == 37
    assert plain.route["leg_s"] == pytest.approx(60 / 37)
    assert plain.dps == pytest.approx(20_000 / (60 / 37 + 20_000 / float(plain.community.dps)))
    assert fast.dps > plain.dps and [c[1] for c in fast.consumed] == ["base_movement_velocity_+%"]
    assert fast.digest == run(ROUTE, HASTE).digest and fast.as_dict()["schema"] == "evaluation.movement_score/1"


def test_a_stat_that_changes_nothing_is_skipped():
    out = run(ROUTE, HASTE, ("movement_speed_+%_while_surrounded", 20), ("ignore_armour_movement_penalties", 1),
              ("movement_speed_penalty_+%_while_performing_action", -20), ("sprint_movement_speed_+%", 20))
    assert [c[1] for c in out.consumed] == ["base_movement_velocity_+%"] and len(out.skipped) == 4


def test_killed_recently_holds_for_the_first_seconds_of_a_leg():
    kill = ("movement_speed_+%_if_enemy_killed_recently", 100)
    short, long = run(ROUTE, kill), run(replace(ROUTE, leg_units=370), kill)
    assert short.route["leg_s"] == pytest.approx(60 / 74) and long.route["leg_s"] == pytest.approx(4 + (370 - 296) / 37)
    declared = run(ROUTE, up=stats(kill, declared={model.KILLED: (0.5, "t")}))
    assert declared.route["leg_s"] == pytest.approx(60 / (37 * 1.5))


def test_a_state_without_a_source_is_declared():
    stealth = ("movement_speed_+%_while_in_stealth", 50)
    assert run(ROUTE, stealth).dps == run().dps
    assert run(ROUTE, up=stats(stealth, declared={"while in Stealth": (1.0, "t")})).speed["total_percent"] == 50


def test_low_life_and_charges_take_their_uptime_from_the_uptime_model():
    low = run(ROUTE, ("movement_velocity_+%_when_on_low_life", 20))
    assert 0 < low.conditions[0]["uptime"] < 1 and low.dps > run().dps
    frenzy = run(ROUTE, up=stats(("movement_velocity_+%_per_frenzy_charge", 4), duration_s=15, charges={"frenzy": 3}))
    assert frenzy.speed["total_percent"] == 12


def test_moving_while_attacking_matters_only_when_the_fight_asks_for_it():
    less = ("movement_speed_penalty_+%_while_performing_action", -50)
    fight = replace(ROUTE, fight_units=100_000)
    assert run(ROUTE, less).dps == run().dps
    slow, eased = run(fight), run(fight, less)
    assert eased.dps > slow.dps and eased.action["average_multiplier"] > slow.action["average_multiplier"]
    assert [c[1] for c in eased.consumed] == [less[0]]
    helped = run(fight, up=uptime.Scenario(supports=("mobility",)))
    assert helped.action["penalty_change_percent"] == -25 and helped.action["target_multiplier"] == 1 - F(7, 10) * F(3, 4)
    still = {**SNAP, "effects": {k: v for k, v in SNAP["effects"].items() if k != "fire"}}
    s = scorer(still).score_movement(build(), profile(), fight)
    assert s.dps < slow.dps and s.action["usable_while_moving"] is False


def test_each_way_to_travel_uses_its_own_stats():
    sprint = run(replace(ROUTE, mode="sprint"), ("sprint_movement_speed_+%", 20))
    assert sprint.route["leg_s"] == pytest.approx(60 / (37 * 1.7)) and [c[1] for c in sprint.consumed] == ["sprint_movement_speed_+%"]
    roll = run(replace(ROUTE, mode="roll", roll_ms=750), ("dodge_roll_speed_+%", 20))
    assert roll.travel["rolls"] == 2 and [c[1] for c in roll.consumed] == ["dodge_roll_speed_+%"]
    blink = run(replace(ROUTE, mode="blink", skill=("blink", 1)))
    assert blink.travel["uses_per_leg"] == 1 and blink.route["leg_s"] == pytest.approx(0.7 + 20 / 37)
    charge = run(replace(ROUTE, mode="charge", skill=("charge", 1)), HASTE)
    assert charge.route["leg_s"] == pytest.approx(60 / (90 * 1.3))
    assert run(replace(ROUTE, leg_units=9, mode="charge", skill=("charge", 1))).route["leg_s"] == 0.5  # the least channel time


def test_a_blink_recovers_faster_with_cooldown_recovery():
    far = replace(ROUTE, leg_units=600, mode="blink", skill=("blink", 1))
    quick = run(far, ("base_cooldown_speed_+%", 50))
    assert quick.dps > run(far).dps and [c[1] for c in quick.consumed] == ["base_cooldown_speed_+%"]


def test_a_charge_can_land_a_hit():
    s = scorer()
    snap = {**SNAP, "effects": {**SNAP["effects"], "fire": {**SNAP["effects"]["charge"]}}}
    s.movement = snap
    move = replace(ROUTE, mode="charge", skill=("fire", 1))
    none, one = (s.score_movement(build(), profile(), replace(move, charge_hits=n)) for n in (0, 1))
    assert one.dps > none.dps and one.travel["damage_per_hit"] == one.community.damage


def test_worn_armour_slows_and_can_be_ignored():
    s = scorer()
    s.armour = {"plate": {"id": "plate", "name": "Plate", "item_class": "Body Armour", "armour": 100, "evasion": 0, "energy_shield": 0, "ward": 0}}
    items = (*build().items, {"slot": "Body Armour", "base_id": "plate", "mods": []})
    worn = s.score_movement(build(items=items), profile(), ROUTE)
    assert worn.status == "scored", worn.reasons
    assert worn.speed["units_per_s"] == pytest.approx(37 * 0.95) and worn.speed["armour"] == [("Body Armour", "plate", -500)]
    free = s.score_movement(build(items=items), profile(), replace(ROUTE, uptime=stats(("ignore_armour_movement_penalties", 1))))
    assert free.speed["units_per_s"] == 37 and [c[1] for c in free.consumed] == ["ignore_armour_movement_penalties"]


def test_dual_wield_is_scored_and_holds_its_condition():
    from test_chayula_engine import HANDS, two_bows
    out = scorer().score_movement(two_bows(hands=HANDS), profile(), replace(ROUTE, uptime=stats(("movement_speed_+%_while_dual_wielding", 10))))
    assert out.status == "scored", out.reasons
    assert out.speed["total_percent"] == 10 and out.conditions[0]["basis"] == "sources"


def test_socketed_movement_stats_are_read_with_the_items_effect():
    class Soc:
        bases, effect, gate_nodes = {"boots": "Boots"}, {"Rune": "local_rune_effect_+%"}, frozenset({7})
        cores = {"core": {"type": "Rune"}}

        def rows_for(self, core, cls):
            return [{"stats": [HASTE, ("other", 1)], "bonded": [("sprint_movement_speed_+%", 10)]}]

    class Gear(dict):
        socketables = Soc()
    s = type("S", (), {"gear": Gear(m={"stats": [("local_rune_effect_+%", 0)]})})()
    item = {"slot": "Boots", "base_id": "boots", "mods": [{"mod_id": "m", "values": (50,)}], "soul_cores": ("core",)}
    src = "item:Boots:socket0:core"
    assert movement_score.socketed_rows(s, build(items=(item,), nodes=())) == [(src, HASTE[0], 45)]
    assert movement_score.socketed_rows(s, build(items=(item,), nodes=(7,)))[1] == (src, "sprint_movement_speed_+%", 15)


def test_refusals_say_why():
    assert "is no blink skill" in run(replace(ROUTE, mode="blink", skill=("charge", 1))).reasons[0]
    assert "cannot sprint" in run(replace(ROUTE, mode="sprint"), ("cannot_sprint", 1)).reasons[0]
    assert "cannot move" in run(ROUTE, ("base_movement_velocity_+%", -100)).reasons[0]
    assert "no life declared" in run(replace(ROUTE, life=None)).reasons[0]
    assert run(replace(ROUTE, life=None), enemy_level=50).status == "scored"


def test_the_claims_cover_the_vocabulary_and_keep_scenario_stats_partial():
    claims = model.claims()
    assert set(claims) == set(catalog.VOCAB)
    assert claims["base_movement_velocity_+%"][0] == claims["movement_velocity_+%_per_frenzy_charge"][0] == "modeled"
    assert claims["movement_speed_+%_while_in_stealth"][0] == claims["movement_speed_+%_while_surrounded"][0] == "modeled_declared"
    assert claims["movement_speed_penalty_+%_while_performing_action"][0] == claims["dodge_roll_speed_+%"][0] == "partial"
    assert set(model.skill_claims()) >= {catalog.ACTION, catalog.RAMP, catalog.LOCK, catalog.BLINK}
