"""Life regeneration, Energy Shield recharge and evasion in the survival timeline (#286). Synthetic fixtures, plus replays of
saved oracle rows (no game client, no PoB)."""
import copy
import json
import math
from pathlib import Path

import pytest

import client_constants_fixture as cc
from pob2opt.catalog import client_constants
from pob2opt.combat import incoming, recovery_model as RM
from pob2opt.combat import survival_run as sr
from pob2opt.domain.identity import content_hash

ROOT = Path(__file__).resolve().parents[2] / "docs" / "evidence" / "P09"
S = 1_000_000


def recovery_rules(delay=4000, rate=750):
    snap = cc.snapshot(**{"energy_shield_recharge_rate_per_minute_%": rate})
    snap["schema"] = client_constants.SCHEMA_RECOVERY
    snap["game_constants"]["BaseShieldRegenCooldownTimeMs"] = {"value": delay, "divisor": 1}
    return client_constants.load(snap, content_hash(snap))


RULES2 = recovery_rules()


def row(stat, name, kind, value, **kw):
    return {"source": "passive:1", "stat": stat, "name": name, "kind": kind, "value": value, "tags_required": (),
            "keywords_required": (), "requires": (), **kw}


def raw(stat, value):
    return ("passive:1", stat, value)


# ---------------------------------------------------------------- constants

def test_recovery_schema_adds_the_client_values_and_the_old_schema_is_unchanged():
    assert (RULES2.es_recharge_per_minute_percent, RULES2.es_recharge_delay_ms) == (750, 4000)
    assert (cc.RULES.es_recharge_per_minute_percent, cc.RULES.es_recharge_delay_ms) == (None, None)
    assert cc.SNAPSHOT["schema"] == "catalog.client_constants/1"
    assert cc.RULES.evade_cap == RULES2.evade_cap == 95


def test_recovery_schema_refuses_a_missing_or_malformed_value():
    for mutate in (lambda s: s["game_constants"].pop("BaseShieldRegenCooldownTimeMs"),
                   lambda s: s["game_constants"]["BaseShieldRegenCooldownTimeMs"].update(divisor=1000),
                   lambda s: s["character"]["stats"].pop("energy_shield_recharge_rate_per_minute_%")):
        snap = copy.deepcopy(cc.snapshot(**{"energy_shield_recharge_rate_per_minute_%": 750}))
        snap["schema"] = client_constants.SCHEMA_RECOVERY
        snap["game_constants"]["BaseShieldRegenCooldownTimeMs"] = {"value": 4000, "divisor": 1}
        mutate(snap)
        with pytest.raises(ValueError):
            client_constants.load(snap, content_hash(snap))


# ---------------------------------------------------------------- the model

def test_no_modifiers_give_no_life_regeneration_and_the_client_recharge():
    r = RM.report(RULES2, 1000, 800, [], [])
    assert r["life_regeneration"] == 0
    assert r["energy_shield_recharge"] == 100.0  # 800 x 750 / 6000
    assert r["energy_shield_recharge_delay_s"] == 4.0


def test_life_regeneration_flat_percent_increase_and_more():
    rows = [row("life_regeneration_rate_+%", "LifeRegen", "INC", 50), row("life_recovery_rate_+%", "LifeRecoveryRate", "INC", 50),
            row("x", "LifeRegen", "MORE", 20)]
    stats = [raw("base_life_regeneration_rate_per_minute", 600), raw("life_regeneration_rate_per_minute_%", 120)]
    r = RM.life_regeneration(1000, rows, stats)
    # (600 / 60 + 1000 x (120 / 60) / 100) = 10 + 20 = 30; x (1 + 100 / 100) x 1.2 = 72
    assert r["per_second"] == 72.0 and r["base"] == 30.0 and r["increase"] == 100 and r["more"] == pytest.approx(1.2)
    assert RM.life_regeneration(1000, rows, stats + [raw("no_life_regeneration", 1)])["per_second"] == 0


def test_life_regeneration_conditional_rows_need_their_condition():
    rows = [row("life_regeneration_rate_per_minute_%_while_stationary", "LifeRegenPercent", "RECOVER", 60,
                requires=("per second", "while stationary"), scale="1/60"),
            row("life_regeneration_rate_+%_while_moving", "LifeRegen", "INC", 20, requires=("while moving",))]
    off = RM.life_regeneration(1000, rows, [])
    assert off["per_second"] == 0 and len(off["left_out"]) == 2
    on = RM.life_regeneration(1000, rows, [], frozenset({"while stationary", "while moving"}))
    assert on["per_second"] == 12.0 and on["left_out"] == []  # 60 per minute is 1% of 1000 a second, 10, x 1.2


def test_energy_shield_recharge_rate_and_delay():
    rows = [row("energy_shield_recharge_rate_+%", "EnergyShieldRecharge", "INC", 25),
            row("energy_shield_recovery_rate_+%", "text:energy_shield_recovery_rate", "INC", 10),
            row("x", "EnergyShieldRecharge", "MORE", 40, requires=("while on Low Energy Shield",))]
    stats = [raw("energy_shield_recharge_starts_X_ms_sooner", 1000), raw("energy_shield_delay_-%", 50)]
    r = RM.energy_shield_recharge(RULES2, 800, rows, stats)
    assert r["per_second"] == 137.5 and len(r["left_out"]) == 1  # 100 x 1.25 x 1.1
    assert r["delay_s"] == pytest.approx(2.0)  # (4 - 1) / 1.5
    held = RM.energy_shield_recharge(RULES2, 800, rows, stats, frozenset({"while on Low Energy Shield"}))
    assert held["per_second"] == 192.5 and held["left_out"] == []
    assert RM.energy_shield_recharge(RULES2, 800, [], [raw("energy_shield_recharge_starts_X_ms_sooner", 9000)])["delay_s"] == 0


def test_recharge_needs_the_recovery_constants():
    with pytest.raises(ValueError, match="client_constants/2"):
        RM.energy_shield_recharge(cc.RULES, 100, [], [])


def test_unread_stats_are_listed():
    r = RM.report(RULES2, 100, 100, [], [raw("energy_shield_recharge_delay_override_ms", 1000), raw("life", 1)])
    assert r["unread"] == [("passive:1", "energy_shield_recharge_delay_override_ms")]


# ---------------------------------------------------------------- the timeline

def phys(n):
    return incoming.Hit((("physical", n),), 1)


def timeline(defences, hits, recovery=sr.Recovery(), evasion=False, end=60 * S):
    wl = sr.Workload(tuple(sr.EnemyHit(t, h) for t, h in hits))
    return sr.evaluate(sr.Scenario(defences, RULES2, wl, recovery, evasion), None, {}, {}, end, True, "")


def test_life_regeneration_between_hits():
    d = incoming.Defences(100)
    hits = [(0, phys(60)), (10 * S, phys(60))]
    assert timeline(d, hits)["died_at_us"] == 10 * S
    alive = timeline(d, hits, sr.Recovery(life_per_s=10), end=10 * S)
    assert alive["died_at_us"] is None and alive["life_left"] == 40 and alive["min_life"] == 40


def test_recharge_starts_after_the_delay_and_caps_at_the_pool():
    d = incoming.Defences(1000, energy_shield=100)
    rec = sr.Recovery(energy_shield_recharge_per_s=10, energy_shield_recharge_delay_s=4)
    one = lambda gap: timeline(d, [(0, phys(80)), (gap, phys(1))], rec, end=gap)["energy_shield_left"]
    assert one(3 * S) == pytest.approx(20.0 - 1.0)      # 20 left, no recharge yet, then 1 more
    assert one(6 * S) == pytest.approx(40.0 - 1.0)      # 2 s of recharge after the 4 s delay
    assert one(30 * S) == pytest.approx(100.0 - 1.0)    # capped at the pool


def test_a_hit_that_takes_energy_shield_restarts_the_delay():
    d = incoming.Defences(1000, energy_shield=100)
    rec = sr.Recovery(energy_shield_recharge_per_s=10, energy_shield_recharge_delay_s=4)
    r = timeline(d, [(0, phys(50)), (3 * S, phys(10)), (6 * S, phys(1))], rec, end=6 * S)
    # 50 left, 40 at 3 s (no recharge), restarted at 3 s so nothing by 6 s, then 1 more
    assert r["energy_shield_left"] == pytest.approx(39.0)


def test_mana_only_damage_does_not_restart_the_delay():
    d = incoming.Defences(1000, energy_shield=100, mana=500, mana_share=100)
    rec = sr.Recovery(energy_shield_recharge_per_s=10, energy_shield_recharge_delay_s=4)
    r = timeline(d, [(0, phys(100)), (3 * S, phys(10)), (6 * S, phys(0.001))], rec, end=6 * S)
    # the first hit empties the energy shield at 0; the 10 at 3 s goes to Mana; recharge counts from 0 so 2 s by 6 s
    assert r["energy_shield_left"] == pytest.approx(20.0 - 0.0, abs=0.01)


def test_default_result_keys_are_unchanged_and_the_opt_in_adds_its_own():
    d = incoming.Defences(100)
    base = timeline(d, [(0, phys(10))])
    assert "recovery" not in base and "avoidance" not in base and base["not_modeled"] == list(sr.NOT_MODELED)
    on = timeline(d, [(0, phys(10))], sr.Recovery(life_per_s=1, from_client=True), evasion=True)
    assert on["recovery"]["from_client"] is True and on["avoidance"]["evasion"] is True
    assert "block" in on["avoidance"] and "off" in on["avoidance"]["block"] and "off" in on["avoidance"]["deflection"]
    assert not any(n.startswith("evasion") or n.startswith("life regeneration") for n in on["not_modeled"])


def test_from_report_takes_the_model_values():
    rep = RM.report(RULES2, 1000, 800, [], [raw("base_life_regeneration_rate_per_minute", 600)])
    rec = sr.Recovery.from_report(rep, mana_per_s=2)
    assert (rec.life_per_s, rec.mana_per_s, rec.energy_shield_recharge_per_s, rec.energy_shield_recharge_delay_s,
            rec.from_client) == (10.0, 2, 100.0, 4.0, True)


def test_evasion_scales_each_hit_by_its_chance_to_land():
    d = incoming.Defences(1000, evasion=4000)
    hit = incoming.Hit((("physical", 100.0),), 100)
    chance = incoming.taken_per_hit(d, hit, rules=RULES2).evade_chance
    assert 0 < chance <= 95
    hits = [(i * S, hit) for i in range(3)]
    plain = timeline(d, hits)
    ev = timeline(d, hits, evasion=True)
    taken = 1000 - plain["life_left"]
    assert 1000 - ev["life_left"] == pytest.approx(taken * (1 - chance / 100), rel=1e-6)
    assert timeline(d, hits, evasion=False) == plain


def test_evasion_flag_is_validated():
    with pytest.raises(ValueError):
        sr.Scenario(incoming.Defences(10), RULES2, sr.Workload((sr.EnemyHit(0, phys(1)),)), evasion=1)


# ---------------------------------------------------------------- saved oracle rows

def test_pob_recovery_replay():
    """Saved engine and PoB rows of scripts/check_recovery_pob.py (PoB 0.26.0 2e216b1): every compared field agrees."""
    rows = json.loads((ROOT / "recovery" / "oracle-rows.json").read_text(encoding="utf-8"))
    assert len(rows) == 78 and {r["status"] for r in rows} == {"ok"}
    seen = {"LifeRegen": 0, "EnergyShieldRecharge": 0, "EnergyShieldRechargeDelay": set()}
    for r in rows:
        assert len(r["fields"]) == 3
        for name, want, got, ok in r["fields"]:
            assert ok and abs(want - got) < 1e-9, (r["scenario"], r["config"], name)
            if name == "EnergyShieldRechargeDelay":
                seen[name].add(round(want, 6))
            elif want:
                seen[name] += 1
    assert seen["LifeRegen"] >= 10 and seen["EnergyShieldRecharge"] >= 40
    assert {4.0, 3.0} <= seen["EnergyShieldRechargeDelay"] and len(seen["EnergyShieldRechargeDelay"]) >= 4


def test_pob_total_hits_replay_with_expected_evasion():
    """Saved PoB rows with an evade chance: the expected-value timeline kills the build in PoB's total hits (rounded up).
    PoB's TotalNumberOfHits divides its mitigated hit count by the chance to land; the timeline scales each hit by it."""
    rows = [r for r in json.loads((ROOT / "survival-run" / "oracle.json").read_text(encoding="utf-8"))["rows"]
            if r["evade_chance"] > 0 and not r["pob_batched"] and math.isfinite(r["pob_total_hits"])]
    assert len(rows) == 13
    for r in rows:
        d = incoming.Defences(r["life"], r["energy_shield"], r["armour"], r["evasion"], tuple(map(tuple, r["resistances"])))
        hit = incoming.Hit(tuple(map(tuple, r["damage"])), r["accuracy"], r["crit_chance"], r["crit_bonus"],
                           tuple(map(tuple, r["penetration"])))
        n = 400
        wl = sr.Workload((sr.EnemyHit(0, hit, count=n, interval_us=S),))
        s = sr.evaluate(sr.Scenario(d, RULES2, wl, evasion=True), None, {}, {}, n * S, True, "")
        assert s["died_at_us"] is not None, r["name"]
        got = s["died_at_us"] // S + 1
        want = math.ceil(r["pob_total_hits"] - 1e-9)
        if r["crit_chance"]:
            # PoB lowers the crit chance by the evade chance; the timeline's landed hit crits at the full chance, so it
            # kills no later and at most one hit sooner (evasion_20k_None: 61 against 62).
            assert want - 1 <= got <= want, (r["name"], got, r["pob_total_hits"])
        else:
            assert got == want, (r["name"], got, r["pob_total_hits"])


def test_evasion_counts_the_evade_chance_once_on_crits():
    d = incoming.Defences(10_000, evasion=4000)
    hit = incoming.Hit((("physical", 100.0),), 100, 50, 100)
    e = incoming.taken_per_hit(d, hit, rules=RULES2).evade_chance
    assert 0 < e < 95
    r = timeline(d, [(0, hit)], evasion=True)
    # a landed hit is 1.5x (50% crit, +100%), then the chance to land
    assert 10_000 - r["life_left"] == pytest.approx(100 * 1.5 * (1 - e / 100), rel=1e-6)
    # without evasion the default is unchanged
    assert 10_000 - timeline(d, [(0, hit)])["life_left"] == pytest.approx(100 * (1 + 0.5 * (1 - e / 100)), rel=1e-6)


def test_hit_exactly_at_the_end_of_the_delay_gains_nothing_and_restarts():
    d = incoming.Defences(1000, energy_shield=100)
    rec = sr.Recovery(energy_shield_recharge_per_s=10, energy_shield_recharge_delay_s=4)
    r = timeline(d, [(0, phys(50)), (4 * S, phys(10)), (7 * S, phys(1))], rec, end=7 * S)
    # 50 at 0; at 4 s the recharge has gained 0, then 10 taken: 40; restart at 4 s, 3 s later nothing is gained: 39
    assert r["energy_shield_left"] == pytest.approx(39.0)
    r = timeline(d, [(0, phys(50)), (4 * S, phys(10)), (9 * S, phys(1))], rec, end=9 * S)
    assert r["energy_shield_left"] == pytest.approx(40.0 + 10 - 1)  # 1 s after the restarted delay of 4 s


def test_zero_energy_shield_never_recharges():
    d = incoming.Defences(100)
    rec = sr.Recovery(energy_shield_recharge_per_s=10, energy_shield_recharge_delay_s=1)
    r = timeline(d, [(0, phys(10)), (5 * S, phys(10))], rec)
    assert r["energy_shield_left"] == 0 and r["life_left"] == 80


def test_left_values_are_at_the_end_of_the_clear():
    d = incoming.Defences(100, energy_shield=50)
    rec = sr.Recovery(life_per_s=1, energy_shield_recharge_per_s=5, energy_shield_recharge_delay_s=2)
    r = timeline(d, [(0, phys(80))], rec, end=10 * S)
    assert r["life_left"] == pytest.approx(min(100, 70 + 10)) and r["energy_shield_left"] == pytest.approx(40.0)
