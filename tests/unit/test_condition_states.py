"""More condition wordings (#357): enemy life, self ailments, resources, leech, counts, recent counts and scenario states.
Synthetic snapshots; each expected value is worked out in the test."""
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_condition_derivations as tcd  # noqa: E402

from pob2opt.combat import condition_states as cond_states  # noqa: E402
from pob2opt.combat import conditions as cond  # noqa: E402
from pob2opt.combat import uptime as up  # noqa: E402

KW = tcd.keywords()


def derive(w, facts, scenario=None, hit_pct=100):
    scenario = scenario or up.Scenario(10)
    rates = up.trigger_rates(1.0, hit_pct, 0, False, scenario, 1.0, facts=facts)
    return cond.derive(up.classify(w, 4), facts, rates, scenario, 10.0)


def test_snapshot_reads_the_player_and_enemy_life_rules_from_the_popups():
    assert KW["opening_blow_pct"] == {"normal": 65, "magic": 80, "rare": 90, "unique": 95}
    assert KW["player_threshold_life_share"] == 0.5 and KW["flammability"]["percent_per_threshold_percent"] == [1, 5]
    assert KW["monster_power"] == {"normal": 1, "magic": 2, "rare": 5, "unique": 20} and KW["leech_seconds"] == 1
    assert KW["player_durations"] == {"shock": 4, "chill": 2, "freeze": 2, "bleed": 5, "ignite": 5}


def test_enemy_life_shares_of_the_hits_that_kill_one_monster():
    # life 1000, hit 300: 4 hits, the monster has 1000, 700, 400, 100 before them
    f = cond.Facts(KW, monster_life=1000.0, hit_damage=300.0, rarity="Rare")
    assert derive("against Enemies that are on Full Life", f)[0] == 0.25  # the first hit
    assert derive("against Enemies that are on Low Life", f)[0] == 0.25  # only the 100 life one is at or below 350
    assert derive("for Opening Blows", f)[0] == 0.25  # Rare: 900 or more: the first hit
    normal = cond.Facts(KW, monster_life=1000.0, hit_damage=300.0, rarity="Normal")
    assert derive("for Opening Blows", normal)[0] == 0.5  # 650 or more: two hits
    assert derive("for Opening Blows", cond.Facts(KW, monster_life=1000.0, hit_damage=5000.0, rarity="Rare"))[0] == 1.0  # one hit kills
    assert derive("for Opening Blows", cond.Facts(KW))[1] == "no source"


def test_self_ailments_use_half_the_life_as_the_threshold_and_the_client_steps():
    surv = {"life": 1000, "energy_shield": 0}
    f = cond.Facts(KW, survival=surv, taken={"fire": 100.0, "lightning": 200.0}, enemy_hit_rate=1.0)
    # threshold 500: Flammability 1 percent per 5 percent dealt: 100/500/5 = 0.04 per hit; each stack lasts 8 s, so a hit a second holds 8 earlier
    # stacks: 0.04 x 9 = 0.36 per hit (up to 100 percent); the ignite lasts 5 s
    assert derive("while Ignited", f)[0] == pytest.approx(1 - 0.64 ** 5)
    # shock 1 percent per 4 percent: 200/500/4 = 0.1 per hit, 4 s
    assert derive("while Shocked", f)[0] == pytest.approx(1 - 0.9 ** 4)
    avoids = cond.Facts(KW, survival=surv, taken={"fire": 100.0}, enemy_hit_rate=1.0, stat_totals={"base_avoid_ignite_%": 50})
    assert derive("while Ignited", avoids)[0] == pytest.approx(1 - 0.82 ** 5)  # half the chance
    both = cond.Facts(KW, survival=surv, taken={"fire": 100.0}, enemy_hit_rate=1.0, stat_totals={"base_avoid_ignite_%": 50, "avoid_ignite_%": 50})
    assert derive("while Ignited", both)[0] == pytest.approx(1 - 0.82 ** 5)  # only the base stat counts: the other is derived from it
    more = cond.Facts(KW, survival=surv, taken={"fire": 100.0}, enemy_hit_rate=1.0, stat_totals={"ailment_threshold_+%": 100})
    assert derive("while Ignited", more)[0] == pytest.approx(1 - 0.82 ** 5)  # double threshold: 0.02 x 9
    slow = cond.Facts(KW, survival=surv, taken={"fire": 100.0}, enemy_hit_rate=0.1)  # no earlier stack within 8 s
    assert derive("while Ignited", slow)[0] == pytest.approx(0.02)  # half a trial in 5 s: 0.5 x 0.04
    assert derive("while Ignited", cond.Facts(KW, survival=surv, taken={"fire": 10000.0}, enemy_hit_rate=1.0))[0] == 1.0  # stacks cap at 100 percent
    assert derive("while Ignited", cond.Facts(KW, survival=surv, enemy_hit_rate=0.0))[:2] == (0.0, "sources")  # no enemy hits
    assert derive("while Shocked", cond.Facts(KW, enemy_hit_rate=1.0))[1] == "no source"  # no enemy hit data
    assert derive("while Chilled", cond.Facts(KW, survival=surv, taken={"cold": 50.0}, enemy_hit_rate=1.0))[1] == "no source"  # no elemental snapshot


def test_full_energy_shield_and_full_mana_are_floors_like_full_life():
    f = cond.Facts(KW, survival={"energy_shield": 500, "life": 100}, enemy_hit_rate=2.0)
    assert derive("while on Full Energy Shield", f)[0] == pytest.approx(0.5 / 10)  # full until the first hit, 0.5 s of 10
    assert derive("while on Full Energy Shield", cond.Facts(KW, survival={"energy_shield": 0}))[0] == 0
    assert derive("while on Full Energy Shield", cond.Facts(KW, survival={"energy_shield": 5}))[0] == 1.0  # no enemy hits
    sustained = cond.Facts(KW, survival={"mana": {"sustains": True, "cost_resource": "mana"}})
    assert derive("while on Full Mana", sustained)[0] == 1.0
    paying = cond.Facts(KW, survival={"mana": {"sustains": False, "cost_resource": "mana", "seconds_to_empty": 6.0}})
    assert derive("while on Full Mana", paying)[0] == pytest.approx(0.1)  # one use a second, 10 s window
    assert derive("while not on Low Mana", paying)[0] == pytest.approx(1 - (10 - 0.65 * 6.0) / 10)  # the complement of Low Mana
    assert derive("while on Full Mana", cond.Facts(KW))[1] == "no source"


def test_leeching_needs_a_leech_stat_and_hits_inside_one_second():
    f = cond.Facts(KW, stat_totals={"base_life_leech_from_any_attack_damage_permyriad": 200})
    assert derive("while Leeching", f, hit_pct=50)[0] == pytest.approx(0.5)  # one trial a second at 50 percent, window 1 s
    assert derive("while Leeching Life", f, hit_pct=100)[0] == 1.0
    mana = cond.Facts(KW, stat_totals={"main_hand_mana_leech_from_physical_attack_damage_permyriad": 200})
    assert derive("while Leeching", mana)[0] == 1.0 and derive("while Leeching Life", mana)[1] == "no source"
    assert derive("while Leeching", cond.Facts(KW))[1] == "no source"
    modelled = cond.Facts(KW, survival={"recovery": {"leech": {"life": {"rate": 3.0}, "mana": {"rate": 0.0}}}},
                          stat_totals={"main_hand_mana_leech_from_physical_attack_damage_permyriad": 200})
    assert derive("while Leeching Life", modelled)[0] == 1.0 and derive("while Leeching", modelled)[2]["leeching"] == ["life"]  # the leech model wins
    assert derive("while Leeching", cond.Facts(KW, survival={"recovery": {"leech": {"life": {"rate": 0.0}}}}))[1] == "no source"


def test_pool_counts_of_the_new_totals():
    f = cond.Facts(KW, pools={"Devotion": 37, "LowestAttribute": 104, "Resist:cold": 76, "ResistAbove75:cold": 1, "MinArmourEvasion": 650,
                              "Slot:Helmet:armour": 82, "Slot:Weapon 2:armour+evasion": 160})
    got = {w: derive(w, f)[2]["count"] for w in ("per 10 Devotion", "per 5 of your lowest Attribute", "per 5% Cold Resistance you have",
                                                 "per 1% Cold Resistance above 75%", "per 200 of the lowest of Armour and Evasion Rating",
                                                 "per 8 Armour on Equipped Helmet", "per 75 Item Armour and Evasion on Equipped Shield")}
    assert list(got.values()) == [3, 20, 15, 1, 3, 10, 2]
    assert derive("per 1 Item Energy Shield on Equipped Boots", f)[1] == "no source"


def test_recent_counts_follow_the_streams_of_the_window():
    kills = up.Scenario(10, kill_rate=0.75)
    assert derive("per Enemy killed Recently", cond.Facts(KW), kills)[2]["count"] == 3  # 0.75 a second, 4 s
    assert derive("per Enemy killed Recently", cond.Facts(KW))[1] == "no source"
    paying = cond.Facts(KW, survival={"mana": {"cost_resource": "mana", "cost_per_second": 100.0, "sustains": False}})
    assert derive("for each 200 total Mana you have Spent Recently", paying)[2]["count"] == 2  # 400 in 4 s
    spell = cond.Facts(KW, tags=frozenset({"Spell"}))
    assert derive("per Critical Hit you've dealt with Spells Recently", spell)[1] == "no source"  # no crit chance
    states = {"ignite": {"uptime": 0.6, "basis": "t"}, "shock": {"uptime": 0.5, "basis": "t"}}
    assert derive("for each type of Elemental Ailment on Enemy", cond.Facts(KW, states=states))[2]["count"] == 1  # 1.1 expected, rounded down


def test_states_with_no_source_are_declared_and_counts_come_from_the_scenario():
    attack, spell = cond.Facts(KW, tags=frozenset({"Attack"})), cond.Facts(KW, tags=frozenset({"Spell"}))
    assert derive("with Ambushing Skills", attack)[:2] == (0.0, "no source")
    assert derive("with Ambushing Skills", spell)[:2] == (0.0, "sources")  # an Attack-only state, the skill is a Spell
    assert derive("while Sprinting", spell)[1] == "no source"
    sc = up.Scenario(10, counts={"rage": (25, "route")})
    assert derive("for Every 10 Rage", cond.Facts(KW), sc)[1:] == ("declared", {"count": 2, "label": "route"})
    assert derive("for Every Rage", cond.Facts(KW), sc)[2]["count"] == 25
    assert derive("for Every 10 Rage", cond.Facts(KW))[1] == "no source"
    assert derive("per Power of target", cond.Facts(KW, rarity="Rare"))[2]["count"] == 5
    assert derive("per Power of target", cond.Facts(KW, rarity="Unique"))[2]["count"] == 20
    with pytest.raises(ValueError):
        up.Scenario(10, counts={"rage": (-1, "x")})


def test_spells_that_cost_life_read_the_mana_report():
    spell = cond.Facts(KW, tags=frozenset({"Spell"}), survival={"mana": {"cost_resource": "life"}})
    assert derive("with Spells that cost Life", spell)[0] == 1.0
    mana = cond.Facts(KW, tags=frozenset({"Spell"}), survival={"mana": {"cost_resource": "mana"}})
    assert derive("with Spells that cost Life", mana)[0] == 0.0
    assert derive("with Spells that cost Life", cond.Facts(KW, tags=frozenset({"Attack"})))[0] == 0.0


def test_the_new_scenario_wordings_are_scenario_only_and_the_new_recent_events_are_declared():
    for w in ("with Ambushing Skills", "while Bleeding", "for Every Rage", "if you've successfully Parried Recently"):
        assert cond.scenario_only(up.classify(w, 4)), w
    for w in ("for Opening Blows", "while Ignited", "while Leeching", "per 10 Devotion", "if you've Hit an Enemy with a Melee Attack Recently"):
        assert not cond.scenario_only(up.classify(w, 4)), w
    sc = up.Scenario(10, events={"parry": 0.5})
    facts = cond.Facts(KW)
    streams = cond.event_streams(facts, up.trigger_rates(1.0, 100, 0, False, sc, 1.0, facts=facts), sc)
    assert streams["parry"].events == 0.5 and streams["collect_infusion_fire"].kind == "none"


def test_fragments_of_one_condition_are_joined_by_the_stat_text_reader():
    from pob2opt.catalog import client_stats
    join = client_stats._join_fragments
    assert join(["against Enemies that are", "on Full Life"]) == ["against Enemies that are on Full Life"]
    assert join(["per 8 Armour", "on Equipped Helmet"]) == ["per 8 Armour on Equipped Helmet"]
    assert join(["while not", "on Low Mana"]) == ["while not on Low Mana"]
    assert join(["per Frenzy Charge", "against Enemies", "on Low Life"]) == ["per Frenzy Charge", "against Enemies on Low Life"]
    assert join(["with Bows", "while on Low Life"]) == ["with Bows", "while on Low Life"]


def test_energy_shield_recharge_started_follows_the_delay_and_the_hit_gaps():
    w = "if Energy Shield Recharge has started in the past 2 seconds"
    assert KW["es_recharge_delay_s"] == 4
    slow = cond.Facts(KW, survival={"energy_shield": 100}, enemy_hit_rate=0.2)  # a hit every 5 s: the recharge runs 1 s of each 5 s gap
    assert derive(w, slow)[0] == pytest.approx(1 / 5)
    quiet = cond.Facts(KW, survival={"energy_shield": 100}, enemy_hit_rate=0.1)  # every 10 s: 2 s of the window (6 s of recharge)
    assert derive(w, quiet)[0] == pytest.approx(2 / 10)
    assert derive(w, cond.Facts(KW, survival={"energy_shield": 100}, enemy_hit_rate=1.0))[0] == 0.0  # hits keep it from starting
    faster = cond.Facts(KW, survival={"energy_shield": 100}, enemy_hit_rate=0.5, stat_totals={"energy_shield_delay_-%": 100})  # delay 2 s, gap 2 s
    assert derive(w, faster)[0] == 0.0
    modelled = cond.Facts(KW, survival={"energy_shield": 100, "recovery": {"recharge_delay_s": 1.0}}, enemy_hit_rate=0.5)  # the leech model's delay wins
    assert derive(w, modelled)[0] == pytest.approx(1.0 / 2.0)  # gap 2 s, delay 1 s: 1 s of each gap
    assert derive(w, cond.Facts(KW, survival={"energy_shield": 0}, enemy_hit_rate=0.2))[0] == 0.0


def test_declared_pierces_and_chains_and_armour_break():
    sc = up.Scenario(10, counts={"pierced": (3, "layout"), "chained": (1, "layout"), "armour_broken_pct": (45, "build declares"),
                                 "curses_on_you": (2, "x"), "curses_on_enemy": (4, "y"), "distinct_spells": (3, "z")})
    assert derive("for each time they have Pierced", cond.Facts(KW), sc)[2]["count"] == 3
    assert derive("for each time they have Chained", cond.Facts(KW), sc)[2]["count"] == 1  # a name of its own
    assert (derive("per Curse on you", cond.Facts(KW), sc)[2]["count"], derive("per Curse on Enemy", cond.Facts(KW), sc)[2]["count"]) == (2, 4)
    assert derive("for each different Non-Instant Spell you've Cast Recently", cond.Facts(KW), sc)[2]["count"] == 3  # declared, never the main skill alone
    assert derive("for each different Non-Instant Spell you've Cast Recently", cond.Facts(KW, tags=frozenset({"Spell"})))[1] == "no source"
    assert derive("per 10% of target's Armour that is Broken", cond.Facts(KW), sc)[2]["count"] == 4
    assert cond.scenario_only(up.classify("against Enemies on Consecrated Ground", 4))


# ---------------------------------------------------------------- through ClientScorer.score_uptime

LEECH = tcd.row("SupLeech", "x_leech", 50, "while_leeching")
OPENING = tcd.row("SupOpening", "x_opening", 50, "for_opening_blows")
DEVOTION = tcd.v3_entry("SupDevotion", ("x_devotion", "Damage", "INC", 1, None, (), ("per_10_devotion",), None))
SUPPORTS = (*tcd.ALL_V3, LEECH, OPENING, DEVOTION)


def scorer():
    engine, costs = tcd.attack_engine(SUPPORTS, "v3")
    sc = tcd.cs.ClientScorer(engine, costs, None, {"damage": "t"}, tcd.cs.THRESHOLD, uptime=tcd.tcu.snap())
    sc.conditions = KW
    sc.monsters = tcd.monster_stats.load(*tcd.monsters())
    return sc


def test_leeching_weights_the_score_by_the_hit_stream_inside_one_second():
    sc = scorer()
    b = tcd.build(supports=(("SupLeech", 1),))
    stat = ("base_life_leech_from_any_attack_damage_permyriad", 200, "test")
    out = sc.score_uptime(b, tcd.bare(), up.Scenario(10, stats=(stat,)))
    c = tcd.conds(out)["while leeching"]
    off = float(sc._score(tcd.build(supports=b.supports), tcd.bare()).dps)
    assert c["basis"] == "sources" and 0 < c["uptime"] <= 1 and c["instance_s"] == 1 and c["leeching"]
    assert out.weighted_dps == pytest.approx(off * (1 + 0.5 * c["uptime"]))
    none = sc.score_uptime(b, tcd.bare(), up.Scenario(10))
    assert tcd.conds(none)["while leeching"]["basis"] == "no source" and none.weighted_dps == pytest.approx(off)


def test_opening_blows_use_the_monster_life_and_the_average_hit():
    sc = scorer()
    b = tcd.build(supports=(("SupOpening", 1),), enemy_level=50, rarity="Rare")
    out = sc.score_uptime(b, tcd.bare(), up.Scenario(10))
    c = tcd.conds(out)["for opening blows"]
    assert out.reasons == () and c["basis"] == "sources" and c["hits_to_kill"] >= 1
    n = c["hits_to_kill"]
    life, h = c["monster_life"], c["hit_damage"]
    assert life == sc.monsters[50].life and n == -(-life // h)
    assert 1 / n <= c["uptime"] <= 1
    off = float(sc._score(tcd.build(supports=b.supports, enemy_level=50), tcd.bare()).dps)
    assert out.weighted_dps == pytest.approx(off * (1 + 0.5 * c["uptime"]))
    assert tcd.conds(sc.score_uptime(tcd.build(supports=b.supports), tcd.bare(), up.Scenario(10)))["for opening blows"]["basis"] == "no source"


def test_a_counted_devotion_comes_from_the_stat_totals():
    sc = scorer()
    b = tcd.build(supports=(("SupDevotion", 1),))
    out = sc.score_uptime(b, tcd.bare(), up.Scenario(10, stats=(("base_devotion", 37, "test"),)))
    c = tcd.conds(out)["per 10 devotion"]
    assert c["count"] == 3 and c["total"] == 37 and "uptime" not in c
    on = float(sc._score(tcd.build(supports=b.supports, counts={"per 10 devotion": 3}), tcd.bare()).dps)
    assert out.weighted_dps == pytest.approx(on)


def test_the_recorded_pob_rows_agree_and_the_open_list_is_recorded():
    import json
    root = Path(__file__).resolve().parents[2] / "docs" / "evidence" / "CONDITIONS-357"
    rows = json.loads((root / "count-rows.json").read_text(encoding="utf-8"))["rows"]
    assert len(rows) == 19 and all(r["agree"] for r in rows)
    open_ = json.loads((root / "open-wordings.json").read_text(encoding="utf-8"))
    assert open_["open_wordings"] == len(open_["rows"]) == 0 and open_["open_occurrences"] == sum(r["occurrences"] for r in open_["rows"])
    assert len(open_["settled"]) == 29 and all(r["searched"] and r["settled_as"] for r in open_["settled"])
    for r in open_["settled"]:  # each settled wording is derived by the uptime model now, or filed under a scope family
        assert up.classify(r["read_as"], 4) is not None or r["settled_as"].startswith("scope: "), r["wording"]


def test_a_cap_in_the_counted_wording_stops_the_rows_total():
    from pob2opt.combat import modifiers
    row = {"requires": ("per Combo consumed, up to 40%",), "value": 5}
    assert modifiers.resolve(row, frozenset(), {"per Combo consumed, up to 40%": 3}) == ("", 3)
    assert modifiers.resolve(row, frozenset(), {"per Combo consumed, up to 40%": 30}) == ("", 8)  # 5 x 8 = 40
    dex = {"requires": ("per 20 Dexterity, up to a maximum of 12%",), "value": 1}
    assert modifiers.resolve(dex, frozenset(), {"per 20 Dexterity, up to a maximum of 12%": 20})[1] == 12
    assert modifiers.resolve({"requires": ("per Frenzy Charge",), "value": 5}, frozenset(), {"per Frenzy Charge": 30})[1] == 30  # no cap
    info = up.classify("per 20 Dexterity, up to a maximum of 12%", 4)
    assert info[:3] == ("derived", "pool", "Dex") and info[3] == 20
    f = cond.Facts(KW, pools={"Dex": 250})
    assert derive("per 20 Dexterity, up to a maximum of 12%", f)[2]["count"] == 12


def test_mana_model_wordings_are_named_for_the_coverage_map():
    for w in ("with Spells that cost Life", "while on Full Mana", "while not on Low Mana", "for each 200 total Mana you have Spent Recently"):
        assert cond_states.needs_mana_model(up.classify(w, 4)), w
    for w in ("while on Full Energy Shield", "while Leeching", "per 10 Devotion"):
        assert not cond_states.needs_mana_model(up.classify(w, 4)), w


def test_the_with_a_piece_joins_only_a_modifier_or_a_recently_clause():
    from pob2opt.catalog import client_stats
    join = client_stats._join_fragments
    assert join(["per Equipped Item", "with a Lightning Resistance Modifier"]) == ["per Equipped Item with a Lightning Resistance Modifier"]
    assert join(["if you've Blocked a Hit", "with a Blocking Skill Recently"]) == ["if you've Blocked a Hit with a Blocking Skill Recently"]
    assert join(["per 10 Strength", "with a Sword"]) == ["per 10 Strength", "with a Sword"]
    assert join(["for Minions", "with Command Skills"]) == ["for Minions", "with Command Skills"]
    assert join(["per Red Socket", "with a Bow"]) == ["per Red Socket", "with a Bow"]


def test_the_recorded_evidence_is_read_without_caring_about_line_endings():
    import json
    root = Path(__file__).resolve().parents[2] / "docs" / "evidence" / "CONDITIONS-357"
    assert json.loads((root / "count-rows.json").read_text(encoding="utf-8"))["rows"]


# Every client wording with a cap on a counted total, with the value its node, mod or soul core has in the client.
CAPPED = (
    ('per 15 Spirit, up to a maximum of 40% Other Modifiers to Movement Speed except', 1),
    ('per 20 Dexterity, up to a maximum of 12%', 1),
    ('for each time you have Hit an Enemy Recently, up to 50%', 5),
    ('per Combo consumed, up to 40%', 8),
    ('per Impale on them up to 20%', 2),
    ('for each Hazard triggered in the last 8 seconds, up to 50%', 10),
    ('for each Minion in your Presence, up to a maximum of 80%', 5),
    ('for When you Shapeshift to Human form, per second you were Shapeshifted, up to a maximum of 80%, for 8 seconds', 10),
    ('per Ignite you have inflicted Recently, up to a maximum of 200%', 10),
    ('per Impale you have extracted in the past 8 seconds, up to 40%', 4),
    ('for each Minion in your Presence, up to a maximum of 40%', 5),
    ('per Hazard Triggered in the past 8 seconds, up to 30%', 10),
    ('per Hazard Triggered in the past 8 seconds, up to 30%', 10),
    ('per 600 Evasion Rating, up to 75%', 1),
    ('for Enemies Ignited by you permanently for each second they have ever been Ignited by you, up to a maximum of 10%', 1),
    ("for each time you've been Hit by an Enemy Recently, up to 100%", 10),
    ('per 2% of maximum Runic Ward lost from Hits Recently, up to 100% more', 1),
)


def test_the_cap_is_on_the_total():
    """The client's min(count x value, cap). With every value the client has the cap is a whole number of steps, so no result moved."""
    from pob2opt.combat import modifiers
    for wording, value in CAPPED:
        cap = int(modifiers.CAP.search(wording)[1])
        for v in (value, 7, 9):
            for n in range(2 * cap):
                factor = modifiers.resolve({"requires": (wording,), "value": v}, frozenset(), {wording: n})[1]
                got = modifiers.times(v, factor)
                assert got == min(n * v, cap) and type(got) is int
        assert cap % value == 0


def test_a_capped_row_reaches_the_hit_as_an_int():
    from pob2opt.combat import modifiers
    row = {"source": "passive:1", "name": "Damage", "kind": "INC", "value": 15, "requires": ("per Combo consumed, up to 40%",), "tags_required": (),
           "tags_excluded": (), "keywords_required": (), "damage_types": None, "stat": "x"}
    b = modifiers.bucket([row], frozenset({"Hit", "Attack"}), True, counts={"per Combo consumed, up to 40%": 3})
    assert [v for v, _ in b.inc] == [40] and type(b.inc[0][0]) is int
