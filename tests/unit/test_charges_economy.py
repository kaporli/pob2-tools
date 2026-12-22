"""Charges and resource economy (#363): the /4 charge sources snapshot, Rage, the new charge rules and the coverage claims.
Synthetic snapshots; expected values stated in each test."""
import math
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
from test_charge_skills import charged  # noqa: E402,F401
from test_client_score import attack_engine, bare, build, v3_entry  # noqa: E402

from pob2opt.catalog import charge_sources as chs  # noqa: E402
from pob2opt.combat import charge_economy, rage  # noqa: E402
from pob2opt.combat import uptime as up  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

CSD = "\n".join(f"\t1 {s}\n\t\tdescription\n\t\t1 \"text of {s}\"" for s in chs.STATS)
OT = "\n".join(f"\tmax_{t}_charges = 3" for t in up.TYPES)
STRINGS = [{"Id": chs.RECENTLY_ID, "Text": 'A keyword which is short for "within the last four seconds".'}]
RAGE_TEXT = ("Rage grants 1% more [Attack|Attack] damage per 1 Rage. By default, you have 30 maximum Rage and lose 1 Rage every 0.2 "
             "seconds. Rage loss is paused for 4 seconds upon gaining Rage, or after taking damage.\r\n\r\nOnly one [Hit] every 0.5 "
             "seconds can cause you to gain Rage.")
POPUPS = [{"Id": "Charges", "Definition": "Charges last for 15 seconds by default, refreshing whenever you gain another charge."},
          {"Id": "Rage", "Definition": RAGE_TEXT}]
GAME = [{"Id": "BaseMaximumRage", "Value": 30, "Divisor": 1}, {"Id": "BaseRageLossPerMinute", "Value": 300, "Divisor": 1},
        {"Id": "BaseRageLossDelayMs", "Value": 4000, "Divisor": 1}]


EMPTY = {"GrantedEffects": [], "GrantedEffectStatSets": [], "Mods": [], "SoulCoreStats": [], "SoulCores": [], "BaseItemTypes": []}


def snap4(game=GAME, popups=POPUPS):
    return chs.build(OT, CSD, list(chs.STATS), STRINGS, {**EMPTY, "KeywordPopups": popups, "GameConstants": game})


def raw(*rows, source="node:1"):
    return [(source, s, v) for s, v in rows]


# ---------------------------------------------------------------- the snapshot

def test_the_v4_snapshot_reads_rage_from_game_constants_and_the_keyword_popup():
    s = snap4()
    assert s["schema"] == chs.SCHEMA_RAGE and s["base_duration"]["seconds"] == 15
    r = s["rage"]
    assert (r["maximum"], r["loss_per_minute"], r["loss_delay_ms"], r["more_attack_damage_pct"], r["hit_interval_s"]) == (30, 300, 4000, 1, 0.5)
    assert r["stats"]["gain_x_rage_on_melee_hit"]["role"] == "hit" and r["stats"]["gain_x_rage_on_melee_hit"]["scope"] == "melee"
    assert s["random"]["power_frenzy_or_endurance_charge_on_kill_%"]["trigger"] == "kill"
    assert s["cannot_gain"]["cannot_gain_power_charges"]["charge"] == "power"
    assert s["no_generate"]["skill_cannot_generate_frenzy_charges"]["charge"] == "frenzy"
    assert chs.load(s, content_hash(s)) is s
    # without GameConstants the snapshot stays /3 and has no Rage
    s3 = chs.build(OT, CSD, list(chs.STATS), STRINGS, {**EMPTY, "KeywordPopups": POPUPS})
    assert s3["schema"] == chs.SCHEMA_DURATION and "rage" not in s3


def test_the_rage_popup_and_game_constants_must_agree():
    with pytest.raises(ValueError, match="disagree"):
        snap4(game=[{**g, "Value": 40} if g["Id"] == "BaseMaximumRage" else g for g in GAME])
    with pytest.raises(ValueError, match="no longer states"):
        snap4(popups=[POPUPS[0], {"Id": "Rage", "Definition": "Rage is anger."}])
    with pytest.raises(ValueError, match="GameConstants rows"):
        snap4(game=GAME[:2])


def test_a_support_flag_without_a_value_reads_as_one():
    stats = ["skill_cannot_generate_frenzy_charges", "chance_to_gain_1_more_charge_%"]
    tables = {"GrantedEffects": [{"Id": "SupFerocity", "IsSupport": True, "StatSet": 0}],
              "GrantedEffectStatSets": [{"ConstantStats": [1], "ConstantStatsValues": [30], "ImplicitStats": [0]}],
              "Mods": [], "SoulCoreStats": [], "SoulCores": [], "BaseItemTypes": []}
    out = chs.sources(stats, tables)
    assert out["supports"] == {"SupFerocity": [["chance_to_gain_1_more_charge_%", 30], ["skill_cannot_generate_frenzy_charges", 1]]}


# ---------------------------------------------------------------- the charge rules

def rates(**kw):
    base = {"hit": up.Stream(2.0, "x", 2.0, 1.0, "trial"), "kill": up.Stream(0.6, "x", None, None, "poisson"),
            "hit_taken": up.Stream(1.0, "x", None, None, "poisson")}
    return {**base, **kw}


def test_a_random_type_generator_gives_each_type_a_third_of_its_chance():
    s, sc = snap4(), up.Scenario()
    st = {t: up.charge_state(t, raw(("power_frenzy_or_endurance_charge_on_kill_%", 30)), s, rates(), sc) for t in up.TYPES}
    for t in up.TYPES:
        assert st[t].charges_per_s == pytest.approx(0.6 * 0.10) and st[t].events[0][3] == pytest.approx(10)


def test_cannot_gain_leaves_the_type_at_zero_and_keeps_the_others():
    s, sc = snap4(), up.Scenario()
    rows = raw(("add_power_charge_on_skill_hit_%", 100), ("add_frenzy_charge_on_skill_hit_%", 100), ("cannot_gain_power_charges", 1))
    power, frenzy = (up.charge_state(t, rows, s, rates(), sc) for t in ("power", "frenzy"))
    assert power.dist == [1.0, 0.0, 0.0, 0.0] and power.basis.startswith("cannot gain") and frenzy.at_least_one > 0.9


def test_a_support_that_cannot_generate_drops_the_skill_events_and_keeps_the_hits_taken():
    s, sc = snap4(), up.Scenario()
    rows = raw(("add_frenzy_charge_on_skill_hit_%", 100), ("add_frenzy_charge_when_hit_%", 50)) + raw(
        ("skill_cannot_generate_frenzy_charges", 1), source="support:SupFerocity")
    st = up.charge_state("frenzy", rows, s, rates(), sc)
    assert [g[2] for g in st.events] == ["hit_taken"] and st.charges_per_s == pytest.approx(0.5)


def test_rage_wordings_are_counts_and_the_maximum():
    assert up.classify_rage("for Every Rage") == ("count", "rage", 1)
    assert up.classify_rage("for Every 10 Rage") == ("count", "rage", 10)
    assert up.classify_rage("per 5 Rage") == ("count", "rage", 5)
    assert up.classify_rage("while at maximum Rage") == ("max", "rage")
    assert up.classify_rage("while not at maximum Rage") == ("below_max", "rage")
    assert up.classify_rage("per Frenzy Charge") is None
    # without the Rage rules a Rage wording stays the declared count of #357
    assert up.classify("for Every Rage", 4)[:2] == ("derived", "declared count")


# ---------------------------------------------------------------- the Rage model

def test_one_rage_per_gain_and_a_maximum_of_one_is_up_until_the_first_loss():
    # Every event lands at 1; the gap is exponential (rate 2): Rage stays 1 until the delay and one interval, P = 1 - e^-2(4 + 0.2).
    p = rage.distribution(1, 2.0, 1, 0.0, 0.0, 0, 300, 4.0)
    q = math.exp(-2 * 4.2)
    assert p == pytest.approx([q, 1 - q])


def test_losing_all_on_reaching_the_maximum_cycles_and_no_loss_without_events():
    # no loss: post-event levels alternate 1 and 0 (the gain to 2 empties it), each holding for an exponential gap
    assert rage.distribution(2, 1.0, 1, 0.0, 0.0, 0, 0, 4.0, lose_all=True) == pytest.approx([0.5, 0.5, 0.0])
    assert rage.distribution(30, 0.0, 5, 0.0, 0.0, 0, 300, 4.0) == [1.0] + [0.0] * 30
    # the chance to gain up to the maximum at 100 percent: always at the maximum
    assert rage.distribution(10, 1.0, 1, 1.0, 0.0, 0, 0, 4.0)[-1] == pytest.approx(1.0)


def test_the_time_average_counts_the_falling_levels():
    # M = 3, a gain of 3 each time (always 3 after an event), events at rate 1, delay 1 s, one loss per second (60 per minute).
    p = rage.distribution(3, 1.0, 3, 0.0, 0.0, 0, 60, 1.0)
    e = math.exp
    assert p[3] == pytest.approx(1 - e(-2)) and p[2] == pytest.approx(e(-2) * (1 - e(-1)))
    assert p[1] == pytest.approx(e(-3) * (1 - e(-1))) and p[0] == pytest.approx(e(-4))


def test_the_rage_state_reads_the_client_formulas_and_the_scopes():
    s = snap4()
    rows = raw(("gain_x_rage_on_melee_hit", 3), ("gain_x_rage_on_attack_hit", 2), ("base_gain_x_rage_on_hit", 1),
               ("gain_x_rage_on_hit_with_axes", 4), ("maximum_rage", 10), ("maximum_rage_+_while_wielding_axe", 5),
               ("maximum_rage_is_doubled", 1), ("rage_decay_speed_+%", 50), ("rage_loss_delay_ms_+", 1000),
               ("rage_loss_delay_recovery_rate_+%", 25), ("rage_effect_+%", 50))
    rows += raw(("local_gain_X_rage_on_hit", 7), source="item:Weapon 1:m") + raw(("local_gain_X_rage_on_hit", 9), source="item:Weapon 2:m")
    st = rage.state(rows, s, 4.0, 0.0, attack=True, melee=True, axe=True)
    assert st.maximum == (30 + 10 + 5) * 2 and st.rage_per_gain == 3 + 2 + 1 + 4 + 7
    assert st.loss_per_minute == 450 and st.delay_s == pytest.approx(4.0)  # trunc(5000 x 100 / 125) ms
    assert st.gains_per_s == pytest.approx(4 / (1 + 0.5 * 4))  # one Rage-granting Hit per 0.5 s
    assert st.effective(10) == 15 and st.more_pct(10) == 15
    spell = rage.state(rows, s, 4.0, 0.0, attack=False, melee=False, axe=False)
    assert spell.maximum == 80 and spell.rage_per_gain == 1  # only the any-Hit stat; no axe bonus
    none = rage.state(raw(("maximum_rage", 10)), s, 4.0, 1.0, True, True, False)
    assert none.basis == "no source" and none.dist[0] == 1.0 and none.expected_multiplier() == 1.0


def test_the_maximum_rage_terms_of_the_client():
    s = snap4()
    rows = raw((rage.MAX_PLUS, 5), (rage.MAX_SHAPESHIFTED, 7), (rage.MAX_GLORY, 10), ("maximum_rage_+_while_wielding_axe", 3),
               (rage.MAX_PER_SWORD, 2))
    top = lambda extra=(), **f: rage.state(rows + raw(*extra), s, 1.0, 0.0, True, True, False, facts=rage.Facts(**f)).maximum  # noqa: E731
    assert top() == 35 and top(axe=True) == 38 and top(swords=2) == 39
    assert top(states=frozenset({rage.SHAPESHIFTED})) == 42 and top(states=frozenset({rage.GLORY})) == 45
    # "Maximum Rage is Doubled" is a yes or no: two sources double once; Druidic Rage doubles again (function 0x27d5fe0)
    twice = (("maximum_rage_is_doubled", 1), ("maximum_rage_is_doubled", 1))
    assert top(twice) == 70 and top((*twice, ("keystone_druidic_rage", 1))) == 140


def test_the_facts_come_from_both_hands_the_skill_and_the_declared_states():
    weapons = [{"base_id": "axe", "class_id": "One Hand Axe"}, {"base_id": "sword", "class_id": "One Hand Sword"}]
    items = [{"slot": "Weapon 1", "base_id": "sword"}, {"slot": "Weapon 2", "base_id": "axe"}]
    got = rage.facts(items, weapons, up.Scenario(declared={rage.GLORY: (1, "rotation"), rage.SPRINTING: (0.5, "route")},
                                                 counts={rage.BLADES: (3, "x"), rage.SPENT: (40, "x")}), {"Shapeshift"})
    assert got == rage.Facts(True, 1, frozenset({rage.GLORY, rage.SHAPESHIFTED}), 3, 40, partly=frozenset({rage.SPRINTING}))
    # a state declared for a part of the time is refused when a stat reads it, and changes nothing otherwise
    assert "while Sprinting" in rage.refusal(raw((rage.REGEN_SPRINT, 600)), got) and rage.refusal(raw((rage.REGEN, 60)), got) == ""
    # a weapon that counts as all One Handed Melee Weapon Types is an axe and a sword (function 0x27d5fe0)
    mace = [{"slot": "Weapon 1", "base_id": "mace"}]
    every = [("item:Weapon 1:m", rage.ALL_ONE_HANDED, 1)]
    assert rage.facts(mace, weapons, up.Scenario(), stats=every) == rage.Facts(True, 1) and rage.facts(mace, weapons, up.Scenario()) == rage.Facts()
    assert rage.facts(items[:1], weapons, up.Scenario()) == rage.Facts(swords=1)


def test_the_rage_effect_of_the_client():
    s = snap4()
    rows = raw(("rage_effect_+%", 20), (rage.EFFECT_FINAL, 50), (rage.EFFECT_PER_BLADE, 5))
    st = rage.state(rows, s, 1.0, 0.0, True, True, False)
    assert st.effective(30) == 39  # 30 x (20 x 1.5 + 100) / 100
    st = rage.state(rows, s, 1.0, 0.0, True, True, False, facts=rage.Facts(blades=4))
    assert st.effective(30) == 48  # 30 x ((20 + 4 x 5) x 1.5 + 100) / 100


def test_rage_regeneration_counts_against_the_loss():
    s = snap4()
    # 10% of a maximum of 30 per second is 180 per minute: below the loss of 300 it lowers the loss and gives no Rage by itself
    part = rage.state(raw((rage.REGEN_PCT, 600)), s, 0.0, 0.0, True, True, False)
    assert part.regen_per_minute == 180 and part.basis == "no source" and part.dist[0] == 1.0
    hits = raw(("base_gain_x_rage_on_hit", 1))
    assert rage.state(hits + raw((rage.REGEN_PCT, 600)), s, 0.3, 0.0, True, True, False).average > rage.state(
        hits, s, 0.3, 0.0, True, True, False).average
    # as much as the loss gives nothing by itself; above it Rage sits at the maximum, as with any regeneration without an inherent loss
    assert rage.state(raw((rage.REGEN, 300)), s, 0.0, 0.0, True, True, False).basis == "no source"
    for rows in (raw((rage.REGEN, 360)), raw((rage.REGEN_PCT, 60), ("no_inherent_rage_loss", 1))):
        st = rage.state(rows, s, 0.0, 0.0, True, True, False)
        assert st.basis == "sources" and st.dist[-1] == 1.0 and st.expected_multiplier() == pytest.approx(1.3)
    assert rage.state(raw((rage.REGEN_SPRINT, 600)), s, 0.0, 0.0, True, True, False).regen_per_minute == 0
    sprint = rage.Facts(states=frozenset({rage.SPRINTING}))
    assert rage.state(raw((rage.REGEN_SPRINT, 600)), s, 0.0, 0.0, True, True, False, facts=sprint).regen_per_minute == 600
    # Druidic Rage regenerates a quarter of the Rage spent Recently per second
    druid = rage.state(raw(("keystone_druidic_rage", 1)), s, 0.0, 0.0, True, True, False, facts=rage.Facts(spent=30))
    assert druid.regen_per_minute == 450 and "regeneration_per_minute" in druid.as_dict()


WELLSPRING = ((rage.REGEN_PCT, 360), (rage.REGEN_MANA_RATE, 1), (rage.COST_ADDED, 5), (rage.MAX_PLUS, 7), ("no_inherent_rage_loss", 1))


def wellspring(*stats, hits=0.0, uses=1.0, attack=True, support=100):
    return rage.state(raw(*WELLSPRING, *stats), snap4(), hits, 0.0, attack, True, False,
                      facts=rage.Facts(uses_per_s=uses, support_cost_pct=support))


def test_a_rage_cost_is_paid_from_the_regeneration():
    # Furious Wellspring: 6% of 37 a second is 133 a minute, 2.2 a second, and a use costs 5
    drained = wellspring()
    assert (drained.maximum, drained.regen_per_minute, drained.cost_per_use) == (37, 133, 5)
    assert drained.uses_paid == pytest.approx(133 / 60 / 5, abs=1e-3) and drained.expected_multiplier() < 1.01
    assert drained.at_max == 0 and any("not reduced" in n for n in drained.notes)
    # 0.4 uses a second cost 2 a second: Rage refills between two uses and a use leaves 37 - 5
    kept = wellspring(uses=0.4)
    assert kept.uses_paid == pytest.approx(1) and kept.dist[32] == pytest.approx(1) and kept.expected_multiplier() == pytest.approx(1.32)
    # gains on Hit join the balance: simulated 29.80 at 0.9 hits a second, 1.100 and 73.8% of the uses with 3 Rage a hit
    assert wellspring(("base_gain_x_rage_on_hit", 8), hits=0.9).average == pytest.approx(29.80, abs=0.03)
    short = wellspring(("base_gain_x_rage_on_hit", 3), hits=1.0)
    assert short.average == pytest.approx(1.100, abs=0.01) and short.uses_paid == pytest.approx(0.738, abs=0.003)
    assert wellspring(uses=0.0).basis == "no source"


def test_the_rage_cost_of_the_client():
    cost = lambda attack=True, support=100, **x: rage.use_cost(  # noqa: E731
        {rage.COST_ADDED: 5, **x}, attack, rage.Facts(support_cost_pct=support))
    assert cost() == 5 and cost(support=130) == 6 and rage.use_cost({}, True, rage.Facts()) == 0  # trunc(6.5)
    assert cost(**{rage.COST_EFFICIENCY: 25}) == 4 and cost(**{rage.COST_EFFICIENCY_ATTACK: 100}) == 3  # 2.5 rounds away from zero
    assert cost(False, **{rage.COST_EFFICIENCY_ATTACK: 100}) == 5


def test_the_mana_regeneration_rate_scales_the_rage_regeneration_only_as_far_as_it_is_known():
    assert wellspring(("mana_regeneration_rate_+%", 50), ("mana_regeneration_rate_+%_while_moving", 40)).regen_per_minute == 199
    assert wellspring(("mana_regeneration_rate_+%", 50), ("mana_regeneration_rate_+%_while_moving", -40)).regen_per_minute == 146
    assert wellspring(("mana_regeneration_rate_+%_per_power_charge", -5)).regen_per_minute == 0
    assert wellspring(("mana_regeneration_rate_+%", -200)).regen_per_minute == 0


def test_rage_when_hit_and_no_inherent_loss_fill_the_maximum():
    st = rage.state(raw(("gain_x_rage_when_hit", 5), ("no_inherent_rage_loss", 1)), snap4(), 0.0, 1.0, True, False, False)
    assert st.loss_per_minute == 0 and st.dist[-1] == pytest.approx(1.0) and st.expected_multiplier() == pytest.approx(1.3)


# ---------------------------------------------------------------- the scorer

RAGE_ROW = v3_entry("SupRageRow", ("x_per_rage", "Damage", "INC", 1, None, (), ("for_every_rage",), None))


def rage_scorer(snapshot):
    engine, costs = attack_engine((RAGE_ROW,), "v3")
    return cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, uptime=snapshot)


def test_rage_raises_the_weighted_attack_dps_by_its_expected_multiplier():
    sc = rage_scorer(snap4())
    b = build()
    gen = (("base_gain_x_rage_on_hit", 10, "rage on hit"),)
    out = sc.score_uptime(b, bare(), up.Scenario(stats=gen, enemy_hits=False))
    plain = float(sc.score(b, bare()).dps)
    assert out.reasons == () and out.rage["effect_weighted"] and out.rage["attack"]
    assert out.weighted_dps == pytest.approx(plain * out.rage["expected_attack_multiplier"]) and out.weighted_dps > plain
    none = sc.score_uptime(b, bare(), up.Scenario(enemy_hits=False))
    assert none.weighted_dps == pytest.approx(plain) and none.rage is None


def test_the_new_rage_stats_change_the_weighted_score():
    sc, b = rage_scorer(snap4()), build()
    plain = float(sc.score(b, bare()).dps)
    full = (("base_gain_x_rage_on_hit", 10, "x"), ("no_inherent_rage_loss", 1, "x"))

    def dps(*stats, **kw):
        return sc.score_uptime(b, bare(), up.Scenario(stats=stats, enemy_hits=False, **kw)).weighted_dps / plain
    assert dps(*full) == pytest.approx(1.3) and dps(*full, (rage.MAX_PLUS, 10, "x")) == pytest.approx(1.4)
    glory = (rage.MAX_GLORY, 10, "x")
    assert dps(*full, glory) == pytest.approx(1.3) and dps(*full, glory, declared={rage.GLORY: (1, "x")}) == pytest.approx(1.4)
    assert dps(*full, (rage.MAX_SHAPESHIFTED, 10, "x"), declared={rage.SHAPESHIFTED: (1, "x")}) == pytest.approx(1.4)
    assert dps(*full, (rage.EFFECT_PER_BLADE, 10, "x"), counts={rage.BLADES: (2, "x")}) == pytest.approx(1.36)
    assert dps((rage.REGEN, 360, "x")) == pytest.approx(1.3)


def test_a_per_rage_row_and_the_inherent_effect_share_one_rage_axis():
    sc = rage_scorer(snap4())
    b = build(supports=(("SupRageRow", 1),))
    gen = (("base_gain_x_rage_on_hit", 10, "rage on hit"), ("no_inherent_rage_loss", 1, "no loss"))
    out = sc.score_uptime(b, bare(), up.Scenario(stats=gen, enemy_hits=False))
    # no loss and gains: Rage sits at the maximum 30, the row gives 30% increased damage and the inherent effect 30% more
    at_max = float(sc.score(build(supports=b.supports, counts={"for every rage": 30}), bare()).dps)
    assert out.rage["distribution"][-1] == pytest.approx(1.0)
    assert out.weighted_dps == pytest.approx(at_max * 1.3)
    assert any(c["condition"] == "for every rage" and c["charge"] == "rage" for c in out.conditions)
    assert "rage" not in out.charges


def test_older_snapshots_do_not_read_rage_and_the_default_score_is_unchanged():
    s3 = chs.build(OT, CSD, list(chs.STATS), STRINGS, {**EMPTY, "KeywordPopups": POPUPS})
    sc3, sc4 = rage_scorer(s3), rage_scorer(snap4())
    b = build(supports=(("SupRageRow", 1),))
    gen = (("base_gain_x_rage_on_hit", 10, "rage on hit"),)
    old = sc3.score_uptime(b, bare(), up.Scenario(stats=gen, enemy_hits=False))
    assert old.rage is None  # the Rage row stays the declared count of #357 (no source: 0)
    assert any(c["condition"] == "for every rage" and c["kind"] == "derived" for c in old.conditions)
    plain = rage_scorer(None)
    assert sc4.score(b, bare()).digest == plain.score(b, bare()).digest == sc3.score(b, bare()).digest


# ---------------------------------------------------------------- the coverage claims

def test_every_claim_is_a_stat_the_snapshot_reads_and_none_is_both():
    modeled, partial = charge_economy.claims(), charge_economy.partial_claims()
    assert not set(modeled) & set(partial)
    assert set(modeled) | set(partial) <= set(chs.STATS) | rage.EXTRA  # EXTRA: read by stat id, not through the snapshot (#388)
    assert modeled["max_power_charges"] == charge_economy.READER and modeled["base_gain_x_rage_on_hit"] == rage.READER
    assert {"gain_x_rage_on_melee_hit", "gain_x_rage_on_attack_hit", "gain_x_rage_on_hit_with_axes"} <= set(partial)
    assert "declared" in partial["chance_to_gain_endurance_charge_on_block_%"][1]
    on_kill = {s for s, (_, trigger, _) in chs.GENERATORS.items() if trigger == "kill"} | set(chs.RANDOM)
    assert "add_frenzy_charge_on_kill_%_chance" in on_kill and "power_frenzy_or_endurance_charge_on_kill_%" in on_kill
    assert all("kill rate" in partial[s][1] and "derive_kills" in partial[s][1] for s in on_kill)
    assert "consumes charges" in partial["charge_skip_consume_chance_%"][1]
    assert "keystone_druidic_rage" not in modeled and "keystone_druidic_rage" not in partial


# ---------------------------------------------------------------- the scorer, per claimed family (review of #367)

FRENZY_ROW = v3_entry("SupFrenzyRow", ("x_per_frenzy", "Damage", "INC", 10, None, (), ("per_frenzy_charge",), None))
GAINED_ROW = v3_entry("SupGainedRow", ("x_gained", "Damage", "MORE", 50, None, (), ("if_you've_gained_a_power_charge_recently",), None))
RAGE10_ROW = v3_entry("SupRage10Row", ("x_per_10_rage", "Damage", "INC", 5, None, (), ("for_every_10_rage",), None))


def charge_scorer(snapshot=None):
    engine, costs = attack_engine((FRENZY_ROW, GAINED_ROW, RAGE10_ROW), "v3")
    return cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, uptime=snapshot or snap4())


def frenzy(sc, *stats, **kw):
    b = build(supports=(("SupFrenzyRow", 1),))
    out = sc.score_uptime(b, bare(), up.Scenario(stats=tuple((s, v, "x") for s, v in stats), enemy_hits=False, **kw))
    return out, float(sc.score(b, bare()).dps)


def test_a_periodic_gain_raises_the_frenzy_count_through_the_scorer():
    sc = charge_scorer()
    out, plain = frenzy(sc, ("body_armour_implicit_gain_frenzy_charge_every_x_ms", 2000))
    gen = out.charges["frenzy"]["generators"]
    assert [g["trigger"] for g in gen] == ["periodic"] and out.charges["frenzy"]["average"] > 0 and out.weighted_dps > plain


def test_cannot_generate_removes_the_skill_events_through_the_scorer():
    sc = charge_scorer()
    on, plain = frenzy(sc, ("add_frenzy_charge_on_skill_hit_%", 100))
    off, _ = frenzy(sc, ("add_frenzy_charge_on_skill_hit_%", 100), ("skill_cannot_generate_frenzy_charges", 1))
    assert on.weighted_dps > plain and off.weighted_dps == pytest.approx(plain) and off.charges["frenzy"]["generators"] == []


def test_an_enabler_turns_the_parried_consumer_into_a_frenzy_source_through_the_scorer():
    sc = charge_scorer()
    without, plain = frenzy(sc, ("consume_parry_debuff_on_hit_to_gain_X_frenzy_charges", 1))
    with_it, _ = frenzy(sc, ("consume_parry_debuff_on_hit_to_gain_X_frenzy_charges", 1), ("virtual_hits_count_as_consuming_parry", 1))
    assert without.weighted_dps == pytest.approx(plain) and with_it.weighted_dps > plain


def test_cannot_gain_clears_the_gain_streams_for_the_recent_gain_condition():
    sc = charge_scorer()
    b = build(supports=(("SupGainedRow", 1),))
    gen = (("add_power_charge_on_skill_hit_%", 100, "x"),)
    on = sc.score_uptime(b, bare(), up.Scenario(stats=gen, enemy_hits=False))
    off = sc.score_uptime(b, bare(), up.Scenario(stats=gen + (("cannot_gain_power_charges", 1, "x"),), enemy_hits=False))
    plain = float(sc.score(b, bare()).dps)
    assert on.weighted_dps > plain and off.weighted_dps == pytest.approx(plain)
    assert off.charges["power"]["charges_per_s"] == 0 and off.charges["power"]["generators"] == []
    s = snap4()
    st = up.charge_state("power", raw(("add_power_charge_on_skill_hit_%", 100), ("cannot_gain_power_charges", 1)), s, rates(),
                         up.Scenario())
    assert st.streams == [] and st.gain_uptime(4) == 0.0


def test_cannot_gain_leaves_a_consuming_skill_without_charges(charged):
    from test_charge_generators import consuming_scorer, flicker
    sc = consuming_scorer(snap4())
    gen = ("add_power_charge_on_skill_hit_%", 100, "every strike")
    on = sc.score_uptime(flicker(3), bare(), up.Scenario(10, stats=(gen,)))
    off = sc.score_uptime(flicker(3), bare(), up.Scenario(10, stats=(gen, ("cannot_gain_power_charges", 1, "x"))))
    assert on.consuming["charges_per_use"] > 0 and off.consuming["charges_per_use"] == 0
    assert off.weighted_dps == pytest.approx(float(sc.score(flicker(0), bare()).dps))


def test_a_rage_row_per_ten_rage_reads_the_effective_rage_divided_by_ten():
    sc = charge_scorer()
    b = build(supports=(("SupRage10Row", 1),))
    gen = (("base_gain_x_rage_on_hit", 10, "x"), ("no_inherent_rage_loss", 1, "x"), ("rage_effect_+%", 50, "x"))
    out = sc.score_uptime(b, bare(), up.Scenario(stats=gen, enemy_hits=False))
    # at the maximum 30 the effective Rage is 45: the row counts 4 (5% x 4 increased) and the inherent effect is 45% more
    at = float(sc.score(build(supports=b.supports, counts={"for every 10 rage": 4}), bare()).dps)
    assert out.weighted_dps == pytest.approx(at * 1.45)
    row = next(c for c in out.conditions if c["condition"] == "for every 10 rage")
    assert row["per"] == 10 and row["charge"] == "rage"


def test_a_declared_rage_count_replaces_the_derived_one():
    sc = charge_scorer()
    b = build(supports=(("SupRage10Row", 1),))
    out = sc.score_uptime(b, bare(), up.Scenario(counts={"rage": (20, "declared")}, enemy_hits=False))
    at = float(sc.score(build(supports=b.supports, counts={"for every 10 rage": 2}), bare()).dps)
    assert out.rage["basis"] == "declared" and out.weighted_dps == pytest.approx(at * 1.2)


def test_the_rage_gate_also_holds_rage_when_hit_and_gain_to_maximum_needs_a_rage_on_hit():
    # one gain only: hits taken every 0.2 s on average, 5 Rage each, the gate makes the gaps 0.5 s plus an exponential wait
    s = snap4()
    st = rage.state(raw(("gain_x_rage_when_hit", 5)), s, 0.0, 5.0, True, False, False)
    assert st.gains_per_s == pytest.approx(1 / (0.5 + 1 / 5))
    none = rage.state(raw(("gain_max_rage_on_rage_gain_from_hit_%_chance", 100)), s, 3.0, 0.0, True, True, False)
    assert none.basis == "no source" and none.dist[0] == 1.0


def test_the_gate_lowers_rage_against_no_gate_and_the_gap_is_the_gate_plus_a_wait():
    # 0.3 hits per second, 3 Rage each: with the gate the gaps are longer, so fewer gains and less Rage than without it
    gated = rage.distribution(30, 0.3, 3, 0.0, 0.0, 0, 300, 4.0, 0.5)
    free = rage.distribution(30, 0.3, 3, 0.0, 0.0, 0, 300, 4.0, 0.0)
    avg = lambda d: sum(k * p for k, p in enumerate(d))  # noqa: E731
    assert avg(gated) < avg(free)
    # maximum 1: the delay runs from the gain, so the loss comes d + tau - 0.5 into the wait (exponential at r):
    # P(1) = (0.5 + (1 - exp(-r (d + tau - 0.5))) / r) / (0.5 + 1 / r)
    r, tau, d = 2.0, 0.2, 4.0
    p1 = (0.5 + (1 - math.exp(-r * (d + tau - 0.5))) / r) / (0.5 + 1 / r)
    assert rage.distribution(1, r, 1, 0.0, 0.0, 0, 300, d, 0.5)[1] == pytest.approx(p1)


def test_one_kill_grants_one_random_charge_a_poisson_split():
    # kills are a Poisson stream: a random type per kill splits it into three independent Poisson streams of a third each
    s = snap4()
    st = {t: up.charge_state(t, raw(("power_frenzy_or_endurance_charge_on_kill_%", 100)), s, rates(), up.Scenario()) for t in up.TYPES}
    assert sum(x.charges_per_s for x in st.values()) == pytest.approx(0.6)
    assert all(p[0].kind == "poisson" for x in st.values() for p in x.streams)


def test_shared_expiry_is_the_default():
    assert up.Scenario().expiry == "shared"


def test_losses_beyond_the_maximum_over_several_stretches_empty_the_rage():
    # Hits taken that grant no Rage split a gap into stretches; the averages of `scripts/check_rage_simulation.py` (4,000,000 s each).
    avg = lambda d: sum(k * p for k, p in enumerate(d))  # noqa: E731
    assert avg(rage.distribution(10, 0.4, 2, 0.2, 0.2, 0, 600, 1.0, 0.5)) == pytest.approx(2.192, abs=0.01)
    assert avg(rage.distribution(30, 0.3, 3, 0.0, 0.5, 0, 300, 4.0, 0.5)) == pytest.approx(27.933, abs=0.03)
    # the loss counts of a gap: the mean number of losses capped at 2 does not depend on where the count is capped
    small, large = (rage.gap_losses(m, 0.3, 0.5, False, 1.0, 0.2, 0.5)[0] for m in (2, 200))
    assert small == pytest.approx([large[0], large[1], sum(large[2:])])


def test_rage_raises_the_weighted_dps_of_a_consuming_skill(charged):
    from test_charge_generators import consuming_scorer, flicker
    sc = consuming_scorer(snap4())
    gen = ("add_power_charge_on_skill_hit_%", 100, "every strike")
    plain = sc.score_uptime(flicker(3), bare(), up.Scenario(10, stats=(gen,), enemy_hits=False))
    out = sc.score_uptime(flicker(3), bare(), up.Scenario(10, stats=(gen, ("base_gain_x_rage_on_hit", 10, "x")), enemy_hits=False))
    assert plain.rage is None and out.rage["effect_weighted"] and out.rage["average"] > 0
    assert out.consuming["charges_per_use"] == plain.consuming["charges_per_use"]
    assert out.weighted_dps == pytest.approx(plain.weighted_dps * out.rage["expected_attack_multiplier"]) and out.weighted_dps > plain.weighted_dps
    declared = sc.score_uptime(flicker(3), bare(), up.Scenario(10, stats=(gen,), counts={"rage": (20, "declared")}, enemy_hits=False))
    assert declared.weighted_dps == pytest.approx(plain.weighted_dps * 1.2)
