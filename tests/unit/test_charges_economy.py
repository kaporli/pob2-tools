"""Charges and resource economy (#363): the /4 charge sources snapshot, Rage, the new charge rules and the coverage claims.
Synthetic snapshots; expected values stated in each test."""
import math
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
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
    assert up.classify("for Every Rage", 4) == ("count", "rage", 1)
    assert up.classify("for Every 10 Rage", 4) == ("count", "rage", 10)
    assert up.classify("per 5 Rage", 4) == ("count", "rage", 5)
    assert up.classify("while at maximum Rage", 4) == ("max", "rage")
    assert up.classify("while not at maximum Rage", 4) == ("below_max", "rage")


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
    assert old.rage is None and "for every rage" in old.not_modelled
    plain = rage_scorer(None)
    assert sc4.score(b, bare()).digest == plain.score(b, bare()).digest == sc3.score(b, bare()).digest


# ---------------------------------------------------------------- the coverage claims

def test_every_claim_is_a_stat_the_snapshot_reads_and_none_is_both():
    modeled, partial = charge_economy.claims(), charge_economy.partial_claims()
    assert not set(modeled) & set(partial)
    assert set(modeled) | set(partial) <= set(chs.STATS)
    assert modeled["max_power_charges"] == charge_economy.READER and modeled["gain_x_rage_on_melee_hit"] == rage.READER
    assert "declared" in partial["chance_to_gain_endurance_charge_on_block_%"][1]
    assert "consumes charges" in partial["charge_skip_consume_chance_%"][1]
    assert "keystone_druidic_rage" not in modeled and "keystone_druidic_rage" not in partial
