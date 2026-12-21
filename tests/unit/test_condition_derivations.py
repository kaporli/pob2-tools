"""Conditions beyond charges, derived from the build and the scenario (#343). Synthetic snapshots; expected values stated in each test."""
import math
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_condition_uptime as tcu  # noqa: E402
from test_client_score import ALL_V3, attack_engine, bare, build, monsters, v3_entry  # noqa: E402

from pob2opt.catalog import condition_keywords as ck  # noqa: E402
from pob2opt.catalog import monster_stats  # noqa: E402
from pob2opt.combat import conditions as cond  # noqa: E402
from pob2opt.combat import modifiers  # noqa: E402
from pob2opt.combat import uptime as up  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

POPUPS = [
    {"Id": "LowLife", "Definition": "A player or monster is on Low Life if it has 35% of its Maximum Life or less."},
    {"Id": "LowMana", "Definition": "You are on Low Mana if you have 35% of your Maximum Mana or less."},
    {"Id": "Surrounded", "Definition": "You are Surrounded if there are at least 5 enemies within 3 metres of you."},
    {"Id": "Presence", "Definition": "Your Presence is an area. By default this has a 4 metre radius."},
    {"Id": "Shock", "Definition": "Shock lasts 4 seconds on players or 8 seconds on non-players by default."},
    {"Id": "Freeze", "Definition": "By default, Freeze lasts 4 seconds on non-players and 2 seconds on players."},
    {"Id": "Blind", "Definition": "Being Blinded lasts for 4 seconds unless otherwise specified."},
    {"Id": "Daze", "Definition": "Daze lasts for 8 seconds, and more."},
    {"Id": "Taunt", "Definition": "Taunt lasts for 3 seconds."},
]
STAT_IDS = [s for ids in ck.CHANCE_STATS.values() for s in ids]
TYPE_IDS = sorted({t for ts in ck.SKILL_WORDS.values() for t in ts})


def keywords():
    return ck.build(POPUPS, STAT_IDS, TYPE_IDS)


# ---------------------------------------------------------------- the snapshot

def test_snapshot_parses_thresholds_and_durations_from_the_popups():
    k = keywords()
    assert (k["low_life_pct"], k["low_mana_pct"], k["presence_metres"]) == (35, 35, 4)
    assert k["surrounded"] == {"enemies": 5, "metres": 3}
    assert {s: d["seconds"] for s, d in k["durations"].items()} == {"shock": 8, "freeze": 4, "blind": 4, "daze": 8, "taunt": 3}
    assert ck.load(k, ck.content_hash(k)) is k
    with pytest.raises(ValueError):
        ck.load(k, "0" * 64)


def test_snapshot_refuses_a_changed_popup_a_missing_stat_and_a_missing_type():
    changed = [{**p, "Definition": "Low Life is whatever."} if p["Id"] == "LowLife" else p for p in POPUPS]
    with pytest.raises(ValueError, match="LowLife"):
        ck.build(changed, STAT_IDS, TYPE_IDS)
    with pytest.raises(ValueError, match="stats missing"):
        ck.build(POPUPS, STAT_IDS[1:], TYPE_IDS)
    with pytest.raises(ValueError, match="skill types missing"):
        ck.build(POPUPS, STAT_IDS, TYPE_IDS[1:])
    with pytest.raises(ValueError, match="not found once"):
        ck.build(POPUPS[1:], STAT_IDS, TYPE_IDS)


# ---------------------------------------------------------------- classification

DERIVED = {
    "with Lightning Skills": "skill", "for Plant Skills": "skill", "against Rare or Unique Enemies": "enemy kind", "for Projectile Attack Skills": "skill", "with Warcries": "skill", "while Shapeshifted": "skill",
    "while Dual Wielding": "gear", "while holding a Shield": "gear", "while wielding a Quarterstaff": "gear",
    "while wielding a Martial Weapon": "gear", "with Maces or Sceptres": "gear", "with Unarmed Attacks": "gear",
    "while your Off Hand is empty": "gear",
    "per 10 Dexterity": "pool", "per 100 Strength you have": "pool", "per 100 of your maximum Life": "pool", "per Level": "pool",
    "per Equipped Item": "pool", "per 450 Evasion Rating": "pool",
    "while on Low Life": "life", "when on Low Life": "life", "on Low Life": "life", "while on Low Mana": "life",
    "while you have Energy Shield": "life",
    "against Bleeding Enemies": "enemy state", "against Ignited Enemies": "enemy state", "against Burning Enemies": "enemy state",
    "against Frozen enemies": "enemy state", "against Enemies affected by Elemental Ailments": "enemy state",
    "against Enemies affected by Ailments": "enemy state", "for Enemies Blinded by you": "enemy state",
    "while Surrounded": "space", "against Enemies within 2m": "space", "against Enemies further than 6m": "space",
    "while there are no Enemies within 3m": "space", "per Enemy within 2 metres": "space", "against targets in your Presence": "space",
    "while moving": "movement", "while stationary": "movement",
    "against Unique Enemies": "enemy kind", "against Rare and Unique Enemies": "enemy kind", "against Undead enemies": "enemy kind",
}
OTHER = ("for Minions", "for Allies in your Presence", "while Sprinting", "against Immobilised Enemies", "with Ambushing Skills",
         "while Ignited", "against Enemies that are", "while not", "if you've Hit an Enemy", "per Curse")
RECENT = {"if you've dealt a Melee Hit in the past eight seconds": "melee_hit", "if you've dealt a Non-Critical Hit Recently": "non_crit_hit",
          "if you've Cast a Spell Recently": "cast_spell", "if you've Attacked Recently": "attack",
          "if you've used a Movement Skill Recently": "use_movement", "if you have used a Fire Skill Recently": "use_fire",
          "if you've Ignited an Enemy Recently": "inflict_ignite", "if you've Frozen an Enemy Recently": "inflict_freeze",
          "if you've killed a Bleeding Enemy Recently": "kill_bleeding", "if you've Dodge Rolled Recently": "dodge_roll",
          "if you've Triggered a Skill Recently": "trigger", "if you have Consumed a Corpse Recently": "corpse",
          "if you have Shapeshifted to an Animal form Recently": "shapeshift", "if you haven't Dodge Rolled Recently": "dodge_roll"}


def test_every_derived_wording_classifies_into_its_family_and_the_others_do_not():
    for w, family in DERIVED.items():
        info = up.classify(w, 4)
        assert info is not None and info[:2] == ("derived", family), w
    for w in OTHER:
        assert up.classify(w, 4) is None, w
    assert up.classify("when on Full Life", 4) == ("full_life",) and up.classify("on Full Life", 4) == ("full_life",)


def test_no_charges_is_the_chance_of_a_zero_count():
    assert up.classify("while you have no Endurance Charges", 4) == ("none", "endurance")
    sc = up.Scenario(10, kill_rate=0.5, sources=(("endurance", "kill", 100, "a source"),))
    r = up.trigger_rates(1.0, 100, 0, False, sc, None)
    st = {t: up.charge_state(t, [], tcu.snap(), r, sc) for t in up.TYPES}
    w = "while you have no Endurance Charges"
    c = up.evaluate_condition(w, up.classify(w, 4), st, r, sc, None, 10.0)
    assert c.uptime == pytest.approx(math.exp(-0.5 * 10)) and c.basis == "sources"  # Poisson(rate x the 10 s declared duration) is 0
    value, n = up.weighted(lambda held, counts: 100 + 50 * (w in held), {w: (up.classify(w, 4), c)}, st, frozenset())
    assert value == pytest.approx(100 + 50 * c.uptime) and n == 2


def test_recent_wordings_name_an_event_and_a_window():
    for w, event in RECENT.items():
        info = up.classify(w, 4)
        assert info is not None and info[:2] == ("recent", event), w
    assert up.classify("if you've dealt a Melee Hit in the past eight seconds", 4)[3] == 8
    assert up.classify("if you haven't Dodge Rolled Recently", 4)[4] is True


def test_a_wording_that_classifies_evaluates_without_facts_or_with_empty_ones():
    r = up.trigger_rates(1.0, 100, 0, False, up.Scenario(10), 1.0)
    st = {t: up.charge_state(t, [], tcu.snap(), r, up.Scenario(10)) for t in up.TYPES}
    for w in [*DERIVED, *RECENT]:
        info = up.classify(w, 4)
        for facts in (None, cond.Facts()):
            rates = up.trigger_rates(1.0, 100, 0, False, up.Scenario(10), 1.0, facts=facts)
            c = up.evaluate_condition(w, info, st, rates, up.Scenario(10), 1.0, 10.0, 4, facts)
            assert c.uptime is None or 0 <= c.uptime <= 1, w


# ---------------------------------------------------------------- derivations on facts

def derive(w, facts, scenario=None, rates=None):
    scenario = scenario or up.Scenario(10)
    rates = rates or up.trigger_rates(1.0, 100, 0, False, scenario, 1.0, facts=facts)
    return cond.derive(up.classify(w, 4), facts, rates, scenario, 10.0)


def test_skill_scope_reads_the_skills_types_and_elemental_is_any_of_three():
    f = cond.Facts(keywords(), tags=frozenset({"Attack", "Projectile", "Cold"}))
    assert derive("with Cold Skills", f)[0] == 1 and derive("with Lightning Skills", f)[0] == 0
    assert derive("with Elemental Skills", f)[0] == 1 and derive("for Projectile Attack Skills", f)[0] == 1
    assert derive("with Bow Skills", f)[0] == 0
    assert derive("while Shapeshifted", f)[0] == 0
    assert derive("while Shapeshifted", cond.Facts(tags=frozenset({"Shapeshift"})))[0] == 1


def test_gear_conditions_read_the_worn_items():
    bow = cond.Facts(weapons=(("Weapon 1", "Bow"),))
    assert [derive(w, bow)[0] for w in ("while Dual Wielding", "while wielding a Martial Weapon", "with Ranged Weapons",
                                        "with Unarmed Attacks", "while your Off Hand is empty")] == [0, 1, 1, 0, 1]
    pair = cond.Facts(weapons=(("Weapon 1", "One Hand Sword"), ("Weapon 2", "One Hand Mace")), offhand_empty=False)
    assert derive("while Dual Wielding", pair)[0] == 1 and derive("with Maces or Sceptres", pair)[0] == 1
    assert derive("while Dual Wielding", cond.Facts(weapons=(("Weapon 1", "Wand"), ("Weapon 2", "Wand"))))[0] == 0  # caster weapons
    assert derive("with Unarmed Attacks", cond.Facts())[0] == 1
    assert derive("while holding a Shield", cond.Facts(shield=True, offhand_empty=False))[0] == 1
    assert derive("while wielding a Quarterstaff", cond.Facts(weapons=(("Weapon 1", "Warstaff"),)))[0] == 1
    assert derive("while wielding a Martial Weapon", cond.Facts(weapons=(("Weapon 1", "Warstaff"),)))[0] == 1


def test_pool_conditions_count_whole_units_of_the_total():
    f = cond.Facts(level=87, items=9, pools={"Dex": 237, "Life": 1250, "Str": 5})
    assert derive("per 10 Dexterity", f)[1:] == ("sources", {"count": 23, "total": 237, "per": 10,
                                                              "note": "one pass: the total of the build without the counted rows"})
    assert derive("per 100 of your maximum Life", f)[2]["count"] == 12 and derive("per 100 Strength you have", f)[2]["count"] == 0
    assert derive("per Level", f)[2]["count"] == 87 and derive("per Equipped Item", f)[2]["count"] == 9
    assert derive("per 450 Evasion Rating", f)[2]["count"] == 0  # no total of that pool: count 0, basis says so
    assert derive("per 450 Evasion Rating", f)[1] == "no source"
    assert derive("per 10 Dexterity", f)[0] is None


def test_low_life_is_the_share_of_the_window_below_the_client_threshold():
    kw = keywords()
    surv = {"life": 600, "energy_shield": 0, "total_hits": 4.0, "time_to_death": 2.0}
    f = cond.Facts(kw, survival=surv)
    u, basis, d = derive("while on Low Life", f)
    # life reaches 35 percent after 65 percent of the time to death (1.3 s of 2.0 s): 0.7 s of a 10 s window
    assert u == pytest.approx(0.07) and basis == "sources" and d["threshold_pct"] == 35
    es = cond.Facts(kw, survival={**surv, "energy_shield": 200})  # 200 + 390 of 800 taken before Low Life: 73.75 percent of 2 s
    assert derive("on Low Life", es)[0] == pytest.approx((2.0 - 0.7375 * 2.0) / 10)
    assert derive("on Low Life", cond.Facts(kw, survival={**surv, "time_to_death": float("inf")}))[0] == 0
    assert derive("on Low Life", f, up.Scenario(10, enemy_hits=False))[0] == 0
    assert derive("on Low Life", cond.Facts(kw, survival=surv, low_life_stat=True))[0] == 1
    assert derive("on Low Life", cond.Facts(survival=surv))[1] == "no source"  # no keywords snapshot, no threshold


def test_low_mana_follows_the_mana_report():
    kw = keywords()
    drain = {"sustains": False, "seconds_to_empty": 4.0, "cost_resource": "mana"}
    assert derive("while on Low Mana", cond.Facts(kw, survival={"mana": drain}))[0] == pytest.approx((10 - 0.65 * 4.0) / 10)
    assert derive("while on Low Mana", cond.Facts(kw, survival={"mana": {**drain, "sustains": True}}))[0] == 0
    assert derive("while on Low Mana", cond.Facts(kw, survival={"mana": {**drain, "cost_resource": "life"}}))[0] == 0
    assert derive("while on Low Mana", cond.Facts(kw, survival={}))[1] == "no source"


def test_enemy_states_follow_the_trial_rule_over_the_states_duration():
    kw = keywords()
    states = {"shock": {"chance": 0.25, "duration_s": 8.0, "basis": "stats"}, "bleed": {"chance": 0.5, "duration_s": 8.0, "basis": "model"},
              "ignite": {"chance": None, "reason": "ignite needs Build.enemy_level"}}
    f = cond.Facts(kw, states=states)
    sc = up.Scenario(10)
    rates = up.trigger_rates(2.0, 50, 0, False, sc, 1.0, facts=f)  # 2 uses a second, hit chance 0.5
    u, basis, d = derive("against Shocked Enemies", f, sc, rates)
    assert u == pytest.approx(1 - (1 - 0.5 * 0.25) ** 16) and basis == "sources" and d["duration_s"] == 8.0
    assert derive("against Bleeding Enemies", f, sc, rates)[0] == pytest.approx(1 - (1 - 0.5 * 0.5) ** 16)
    ign = derive("against Ignited Enemies", f, sc, rates)
    assert ign[0] == 0 and ign[1] == "no source" and "enemy_level" in ign[2]["note"]
    assert derive("against Frozen enemies", f, sc, rates)[1] == "no source"
    either = derive("against Enemies affected by Elemental Ailments", f, sc, rates)  # ignite and freeze have none: shock alone
    assert either[0] == pytest.approx(1 - (1 - 0.5 * 0.25) ** 16)
    anyone = derive("against Enemies affected by Ailments", f, sc, rates)
    assert anyone[0] == pytest.approx(1 - ((1 - 0.5 * 0.25) ** 16) * ((1 - 0.5 * 0.5) ** 16))  # shock and bleed, independent


def test_recent_events_of_the_skill_the_states_and_the_kills():
    kw = keywords()
    f = cond.Facts(kw, tags=frozenset({"Attack", "Melee", "Movement"}), states={"ignite": {"chance": 0.2, "duration_s": 5.0, "basis": "m"},
                                                                                 "bleed": {"chance": 0.5, "duration_s": 8.0, "basis": "m"}})
    sc = up.Scenario(10, kill_rate=0.5, events={"dodge_roll": 0.1})
    r = up.trigger_rates(2.0, 50, 20, True, sc, 1.0, facts=f)
    assert r["melee_hit"].events == pytest.approx(1.0) and r["projectile_attack_hit"].kind == "none"
    assert r["cast_spell"].kind == "none" and r["attack"].events == 2.0 and r["use_movement"].events == 2.0
    assert r["non_crit_hit"].p == pytest.approx(0.5 - 0.1)  # hit chance 0.5, of which 20 percent crit
    assert r["inflict_ignite"].p == pytest.approx(0.5 * 0.2) and r["inflict_shock"].kind == "none"
    u = 1 - math.exp(-(0.5 * (1 - (1 - 0.5 * 0.5) ** 16)) * 4)  # kills of Bleeding enemies: kill rate x the state's uptime, Poisson
    assert up.streams_uptime([(r["kill_bleeding"], 1.0)], 4) == pytest.approx(u)
    assert r["dodge_roll"].events == 0.1 and r["dodge_roll"].basis == "declared"
    assert up.trigger_rates(2.0, 50, 20, True, up.Scenario(10), 1.0, facts=f)["dodge_roll"].kind == "none"


def test_space_movement_and_enemy_kind_are_scenario_inputs_with_client_thresholds():
    kw = keywords()
    near = up.Scenario(10, enemy_distances=(1, 2, 2.5, 3, 3, 8), moving_share=0.3, enemy_types=("Undead",))
    f = cond.Facts(kw, distance=2.0, rarity="Rare")
    assert derive("while Surrounded", f, near)[0] == 1  # five within 3 metres (client: at least 5 within 3 metres)
    assert derive("while Surrounded", f, up.Scenario(10, enemy_distances=(1, 2, 8, 9)))[0] == 0
    assert derive("while Surrounded", f)[1] == "no source"
    assert derive("per Enemy within 2 metres", f, near)[2]["count"] == 2 and derive("while there are no Enemies within 3m", f, near)[0] == 0
    assert derive("against Enemies within 2m", f)[0] == 1 and derive("against Enemies further than 6m", f)[0] == 0
    assert derive("against targets in your Presence", f)[0] == 1 and derive("against Enemies within 2m", cond.Facts(kw))[1] == "no source"
    assert derive("while moving", f, near)[0] == pytest.approx(0.3) and derive("while stationary", f, near)[0] == pytest.approx(0.7)
    assert (derive("while moving", f)[0], derive("while stationary", f)[0]) == (0.0, 1.0)
    assert derive("against Rare and Unique Enemies", f)[0] == 1 and derive("against Rare or Unique Enemies", f)[0] == 1 and derive("against Unique Enemies", f)[0] == 0
    assert derive("against Undead enemies", f, near)[0] == 1 and derive("against Undead enemies", f)[0] == 0


def test_scenario_validates_the_new_inputs():
    for bad in (dict(moving_share=1.5), dict(enemy_distances=(-1,)), dict(enemy_types=(1,)), dict(derive_kills=True, kill_rate=1)):
        with pytest.raises(ValueError):
            up.Scenario(10, **bad)


# ---------------------------------------------------------------- through ClientScorer.score_uptime

def row(eid, stat, value, *requires):
    return v3_entry(eid, (stat, "Damage", "MORE", value, None, (), tuple(requires), None))


MARTIAL = row("SupMartial", "x_martial", 50, "while_wielding_a_martial_weapon")
SHIELD = row("SupShield", "x_shield", 50, "while_holding_a_shield")
MOVE = row("SupMove", "x_move", 50, "while_moving")
LOW = row("SupLow", "x_low", 50, "while_on_low_life")
SHOCK = row("SupShock", "x_shock", 50, "against_shocked_enemies")
DEX = v3_entry("SupDex", ("x_dex", "Damage", "INC", 1, None, (), ("per_10_dexterity",), None))
KILL = row("SupKill", "x_kill", 50, "if_you've_killed_an_enemy_recently")
SUPPORTS = (*ALL_V3, MARTIAL, SHIELD, MOVE, LOW, SHOCK, DEX, KILL)


def scorer(snapshot=True):
    engine, costs = attack_engine(SUPPORTS, "v3")
    sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, uptime=tcu.snap())
    if snapshot:
        sc.conditions = keywords()
    sc.monsters = monster_stats.load(*monsters())
    return sc


def conds(out):
    return {c["condition"]: c for c in out.conditions}


def test_gear_and_movement_conditions_weight_the_score_by_their_uptime():
    sc = scorer()
    b = build(supports=(("SupMartial", 1), ("SupShield", 1), ("SupMove", 1)))
    out = sc.score_uptime(b, bare(), up.Scenario(10, moving_share=0.25))
    assert out.reasons == () and out.not_modelled == ()
    c = conds(out)
    assert (c["while wielding a martial weapon"]["uptime"], c["while holding a shield"]["uptime"]) == (1.0, 0.0)
    assert c["while moving"]["basis"] == "declared" and c["while moving"]["label"] == "Scenario.moving_share"
    off = float(sc._score(build(supports=b.supports), bare()).dps)
    assert out.weighted_dps == pytest.approx(off * 1.5 * (1 + 0.5 * 0.25))  # martial always; moving a quarter of the time
    assert sc.score(b, bare()).dps == out.community.dps  # the community score is unchanged


def test_without_a_route_the_build_never_moves():
    out = scorer().score_uptime(build(supports=(("SupMove", 1),)), bare(), up.Scenario(10))
    off = float(scorer()._score(build(supports=(("SupMove", 1),)), bare()).dps)
    assert out.weighted_dps == pytest.approx(off) and conds(out)["while moving"]["basis"] == "no source"


def test_low_life_uses_the_survival_of_the_build():
    sc = scorer()
    b = build(supports=(("SupLow", 1),))
    out = sc.score_uptime(b, bare(), up.Scenario(10))
    surv = sc.score(b, bare()).survival
    t_low = 0.65 * surv["time_to_death"]  # no energy shield: life falls at the same pace as the time to death
    u = (surv["time_to_death"] - t_low) / 10
    off = float(sc._score(build(supports=b.supports), bare()).dps)
    assert conds(out)["while on low life"]["uptime"] == pytest.approx(u)
    assert out.weighted_dps == pytest.approx(off * (1 + 0.5 * u))


def test_an_enemy_state_from_the_chance_stats_of_the_scenario():
    sc = scorer()
    b = build(supports=(("SupShock", 1),))
    sc2 = scorer(snapshot=False)
    plain = sc2.score_uptime(b, bare(), up.Scenario(10, stats=(("base_chance_to_shock_%", 40, "declared"),)))
    assert conds(plain)["against shocked enemies"]["basis"] == "no source"  # no keywords snapshot: no duration, no state
    out = sc.score_uptime(b, bare(), up.Scenario(10, stats=(("base_chance_to_shock_%", 40, "declared"),)))
    c = conds(out)["against shocked enemies"]
    base = sc.score(b, bare())
    n = float(base.rate) * 8
    q = base.hit_pct / 100 * 0.4
    whole = math.floor(n)
    expected = 1 - (1 - q) ** whole * (1 - (n - whole) * q)
    assert c["uptime"] == pytest.approx(expected) and c["chance_per_hit"] == 0.4 and c["duration_s"] == 8.0
    off = float(sc._score(build(supports=b.supports), bare()).dps)
    assert out.weighted_dps == pytest.approx(off * (1 + 0.5 * expected))
    none = sc.score_uptime(b, bare(), up.Scenario(10))
    assert conds(none)["against shocked enemies"]["uptime"] == 0 and none.weighted_dps == pytest.approx(off)


def test_a_counted_pool_condition_is_a_fixed_count_in_every_state():
    sc = scorer()
    b = build(supports=(("SupDex", 1),))
    out = sc.score_uptime(b, bare(), up.Scenario(10))
    c = conds(out)["per 10 dexterity"]
    dex = sc.score(b, bare()).survival  # the attribute total comes from the defence model
    assert c["kind"] == "derived" and c["count"] == c["total"] // 10 and "uptime" not in c
    on = float(sc._score(build(supports=b.supports, counts={"per 10 dexterity": c["count"]}), bare()).dps)
    assert out.weighted_dps == pytest.approx(on) and dex is not None
    assert c["count"] > 0 and out.weighted_dps != pytest.approx(float(sc._score(build(supports=b.supports), bare()).dps))
    refused = sc.score_uptime(b, bare(), up.Scenario(10, declared={"per 10 dexterity": (1, "x")}))
    assert refused.weighted_dps is None and "counted wording" in refused.reasons[0]


def test_kills_derive_from_the_dps_and_the_monster_life():
    sc = scorer()
    b = build(supports=(("SupKill", 1),), enemy_level=50)
    out = sc.score_uptime(b, bare(), up.Scenario(10, derive_kills=True))
    life = sc.monsters[50].life
    dps = float(sc._score(build(supports=b.supports), bare()).dps)
    c = conds(out)["if you've killed an enemy recently"]
    assert c["events_per_s"] == pytest.approx(dps / life) and c["rate_basis"].startswith("derived: dps")
    assert c["uptime"] == pytest.approx(1 - math.exp(-dps / life * 4))
    lost = sc.score_uptime(build(supports=b.supports), bare(), up.Scenario(10, derive_kills=True))
    assert lost.weighted_dps is None and "enemy_level" in lost.reasons[0]
    declared = sc.score_uptime(b, bare(), up.Scenario(10, kill_rate=0.5))
    assert conds(declared)["if you've killed an enemy recently"]["rate_basis"] == "declared kill rate"


def test_recording_the_requires_of_a_score_changes_nothing():
    sc = scorer()
    b = build(supports=(("SupMartial", 1), ("SupDex", 1)))
    plain = sc.score(b, bare())
    with modifiers.record_requires() as seen:
        again = sc.score(b, bare())
    assert again == plain and {"while wielding a martial weapon", "per 10 dexterity"} <= seen
