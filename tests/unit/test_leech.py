"""Leech, regeneration and recovery on hit and on kill (#354). Synthetic snapshots; the expected value of every test is stated in it."""
import copy
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402
from test_client_score import ALL_V3, attack_engine, bare, build  # noqa: E402

from pob2opt.catalog import leech as cat  # noqa: E402
from pob2opt.combat import incoming, leech as lm  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

LEECH_TEXT = ("When you deal damage with a [Hit], {R} Leech causes you to recover an amount of {R} to a percentage of the damage dealt, "
              "over a period of one second.\r\n\r\nHits that deal more than 40,000 total damage are treated as though they only dealt 40,000 "
              "damage for this calculation.\r\n\r\nMonsters have Leech Resistance that increases with monster level, reducing how much you "
              "recover from Leech from [Hit|Hits] against them.\r\n\r\nYou can only recover from a single instance of {R} Leech at a time, "
              "and all {R} Leech is removed when {R} is filled.")
POPUPS = {"Leech": "Only one instance of Leech for each resource can provide recovery at a time.",
          "LifeLeech": LEECH_TEXT.format(R="Life"), "ManaLeech": LEECH_TEXT.format(R="Mana"),
          "EnergyShieldLeech": LEECH_TEXT.format(R="Energy Shield"),
          "ESRecharge": "Lost [EnergyShield|Energy Shield] will start Recharging at a rate of 12.5% per second after a base delay of 4 seconds.",
          "Recoup": "Recoup over 8 seconds.",
          "VaalPact": "50% more amount of Life [LifeLeech|Leeched]\r\n[LifeLeech|Leech Life] 67% less quickly\r\nCannot Recover Life other than "
                      "from [LifeLeech|Leech]\r\n[LifeLeech|Life Leech] effects are not removed when [Reservation|Unreserved] Life is Filled"}
CONSTANTS = {"EffectiveMaxDamageForLeech": (40000, 1), "BaseShieldRegenCooldownTimeMs": (4000, 1)}
CHARACTER = {"energy_shield_recharge_rate_per_minute_%": 750, "character_inherent_mana_regeneration_rate_per_minute_%": 480}
CSD = "\n".join(f"\t1 {s}\n\t\tdescription\n\t\t1 \"text of {s}\"" for s in cat.STATS)
RESIST = [0] * 40 + [5000] * 60
RARE_RESIST = [0] * 40 + [8000] * 60


def snap(**over):
    popups = {**POPUPS, **over.pop("popups", {})}
    constants = {**CONSTANTS, **over.pop("constants", {})}
    character = {**CHARACTER, **over.pop("character", {})}
    return cat.build(constants, popups, character, over.pop("resistance", RESIST), over.pop("rare", RARE_RESIST),
                     list(over.pop("stats", cat.STATS)), CSD)


SNAP = snap()
SC = lm.Scenario(enemy_level=30)          # resistance 0
SC60 = lm.Scenario(enemy_level=60)        # resistance 5000, half of the amount
POOLS = {"life": 1000, "mana": 400, "energy_shield": 300}


def raw(*rows, source="passive:1"):
    return [(source, s, v) for s, v in rows]


PHYS_ATTACK = "base_life_leech_from_physical_attack_damage_permyriad"


def leech(rows, after, hit_rate=1.0, crit=0.0, scope="attack", scenario=SC, **kw):
    return lm.hit_leech(SNAP, lm.read(SNAP, rows, kw.pop("hand", "Weapon 1"))[0], after, hit_rate, crit, scope, scenario, **kw)


# ---------------------------------------------------------------- the snapshot

def test_the_snapshot_parses_the_popups_and_checks_them_against_the_constants():
    r = SNAP["rules"]
    assert (r["leech_duration_s"], r["leech_damage_cap"], r["es_recharge_percent_per_s"], r["es_recharge_delay_s"]) == (1, 40000, 12.5, 4)
    assert r["single_instance"] and r["removed_when_full"] and (r["vaal_pact_more_amount_percent"], r["vaal_pact_slower_percent"]) == (50, 67)
    assert SNAP["regen"] == {"mana_per_minute_percent": 480, "es_recharge_per_minute_percent": 750, "es_recharge_delay_ms": 4000}
    assert SNAP["leech_resistance"][59] == 5000 and set(SNAP["stats"]) == set(cat.STATS) and set(cat.VOCAB) < set(cat.STATS)
    with pytest.raises(ValueError, match="damage cap"):
        snap(constants={"EffectiveMaxDamageForLeech": (50000, 1)})
    with pytest.raises(ValueError, match="recharge delay"):
        snap(constants={"BaseShieldRegenCooldownTimeMs": (3000, 1)})
    with pytest.raises(ValueError, match="recharge rate"):
        snap(character={"energy_shield_recharge_rate_per_minute_%": 600})
    with pytest.raises(ValueError, match="stats missing"):
        snap(stats=("base_life_leech_amount_+%",))
    with pytest.raises(ValueError, match="no longer states"):
        snap(popups={"ManaLeech": "Mana Leech recovers over a period of one second. 40,000"})
    with pytest.raises(ValueError, match="VaalPact"):
        snap(popups={"VaalPact": "50% more amount of Life Leeched. Leech Life] 67% less quickly"})
    with pytest.raises(ValueError, match="lengt"):
        snap(rare=[0])


def test_load_checks_the_schema_and_the_digest():
    from pob2opt.domain.identity import content_hash
    assert cat.load(SNAP, content_hash(SNAP)) is SNAP
    with pytest.raises(ValueError, match="stale"):
        cat.load(SNAP, "0" * 64)
    with pytest.raises(ValueError, match="stale"):
        cat.load({**SNAP, "schema": "x"}, content_hash({**SNAP, "schema": "x"}))


# ---------------------------------------------------------------- leech

def test_one_instance_recovers_the_amount_over_a_second_and_the_rate_is_capped_at_one_instance():
    # 100 damage, 5 percent: 5 per hit. Half a hit per second: half an instance alive, 2.5 per second. Three hits a second: 3 instances,
    # one recovers at a time, 5 per second, which is also the maximum rate.
    rows = raw((PHYS_ATTACK, 500))
    slow = leech(rows, {"physical": 100}, hit_rate=0.5)["life"]
    assert slow["amount_per_hit"] == 5 and slow["instances"] == 0.5 and slow["rate"] == 2.5 and slow["max_rate"] == 5
    fast = leech(rows, {"physical": 100}, hit_rate=3.0)["life"]
    assert fast["instances"] == 3 and fast["rate"] == 5 and fast["max_rate"] == 5 and fast["duration_s"] == 1


def test_the_damage_cap_keeps_the_type_ratios_and_a_scale_applies_to_the_whole_hit():
    rows = raw((PHYS_ATTACK, 500), ("life_leech_also_recovers_based_on_fire_damage", 1))
    out = leech(rows, {"physical": 60000, "fire": 20000})["life"]       # 80000 counts as 40000: 30000 physical, 10000 fire
    assert out["damage_capped"] and out["amount_per_hit"] == pytest.approx(0.05 * 40000)
    assert out["by_type"] == pytest.approx({"physical": 1500, "fire": 500})
    assert not leech(raw((PHYS_ATTACK, 500)), {"physical": 40000})["life"]["damage_capped"]


def test_the_cap_applies_to_the_normal_hit_and_the_critical_hit_apart():
    rows = raw((PHYS_ATTACK, 500))
    # normal 30000 (not capped), critical 60000 (counts as 40000), a quarter of the hits critical: 0.75 x 30000 + 0.25 x 40000 = 32500
    out = leech(rows, {"physical": 30000}, crit=0.25, crit_after={"physical": 60000})["life"]
    assert out["damage_capped"] and out["amount_per_hit"] == pytest.approx(0.05 * 32500)
    # the old rule capped the mean (0.75 x 30000 + 0.25 x 60000 = 37500) and would give 1875
    assert out["amount_per_hit"] != pytest.approx(1875)
    assert leech(rows, {"physical": 30000}, crit=0.25)["life"]["amount_per_hit"] == pytest.approx(1500)


def test_monster_leech_resistance_cuts_the_amount_by_its_level_and_rarity():
    rows = raw((PHYS_ATTACK, 500))
    assert leech(rows, {"physical": 100}, scenario=SC60)["life"]["amount_per_hit"] == 2.5
    rare = lm.Scenario(enemy_level=60, rarity="Rare")
    assert leech(rows, {"physical": 100}, scenario=rare)["life"]["amount_per_hit"] == pytest.approx(1.0)
    assert lm.resistance_permyriad(SNAP, SC60) == 5000 and lm.resistance_permyriad(SNAP, lm.Scenario(enemy_level=500)) == 5000


def test_amount_and_speed_increases_shape_the_instance():
    rows = raw((PHYS_ATTACK, 500), ("base_life_leech_amount_+%", 20), ("base_life_leech_rate_+%", 25), ("leech_rate_+%", 25))
    out = leech(rows, {"physical": 100}, hit_rate=2.0)["life"]
    assert out["amount_per_hit"] == pytest.approx(6) and out["duration_s"] == pytest.approx(1 / 1.5)
    assert out["instances"] == pytest.approx(4 / 3) and out["rate"] == pytest.approx(6 / (1 / 1.5)) == out["max_rate"]


def test_the_speed_is_at_least_one_hundredth_and_a_rate_stat_of_another_resource_is_not_read():
    out = leech(raw((PHYS_ATTACK, 500), ("base_life_leech_rate_+%", -100)), {"physical": 100})["life"]
    assert out["duration_s"] == pytest.approx(100)
    out = leech(raw((PHYS_ATTACK, 500), ("base_mana_leech_rate_+%", 100), ("base_mana_leech_amount_+%", 100)), {"physical": 100})["life"]
    assert out["duration_s"] == 1 and out["amount_per_hit"] == 5


def test_the_damage_types_an_attack_or_a_spell_leech_reads():
    assert leech(raw((PHYS_ATTACK, 500)), {"physical": 100, "fire": 100})["life"]["by_type"] == {"physical": 5}
    also = raw((PHYS_ATTACK, 500), ("life_leech_also_recovers_based_on_elemental_damage_types", 1))
    assert leech(also, {"physical": 100, "fire": 100, "cold": 40, "chaos": 50})["life"]["by_type"] == pytest.approx(
        {"physical": 5, "fire": 5, "cold": 2})
    instead = raw((PHYS_ATTACK, 500), ("life_leech_recovers_based_on_your_chaos_damage_instead_of_physical_damage", 1))
    assert leech(instead, {"physical": 100, "chaos": 50})["life"]["by_type"] == {"chaos": 2.5}
    spell = raw(("base_life_leech_from_all_spell_damage_permyriad", 100))
    assert leech(spell, {"physical": 100, "fire": 100, "chaos": 100}, scope="spell")["life"]["amount_per_hit"] == 3
    assert leech(spell, {"physical": 100}, scope="attack") == {}              # a spell stat needs a spell
    assert leech(raw((PHYS_ATTACK, 500)), {"physical": 100}, scope="spell") == {}   # an attack stat needs an attack


def test_a_local_stat_counts_only_from_the_striking_weapon():
    stat = ("local_life_leech_from_physical_damage_permyriad", 250)
    main, off = raw(stat, source="item:Weapon 1:Mod"), raw(stat, source="item:Weapon 2:Mod")
    assert leech(main, {"physical": 100})["life"]["amount_per_hit"] == 2.5
    assert leech(off, {"physical": 100}) == {}
    assert leech(off, {"physical": 100}, hand="Weapon 2")["life"]["amount_per_hit"] == 2.5
    assert leech(raw(stat, source="item:Amulet:Mod"), {"physical": 100}) == {}


def test_instant_leech_is_recovered_at_once_without_the_recovery_rate():
    rows = raw((PHYS_ATTACK, 1000), ("leech_%_is_instant", 40), ("life_recovery_rate_+%", 50))
    out = leech(rows, {"physical": 100}, hit_rate=2.0)["life"]
    # 10 per hit: 4 instant at 2 hits a second = 8; 6 over a second, 2 instances alive: 6 x 1.5 recovery = 9
    assert out["instant_share"] == 0.4 and out["instant_rate"] == pytest.approx(8) and out["over_time_rate"] == pytest.approx(9)
    local = raw(("local_life_leech_from_physical_damage_permyriad", 500), ("local_life_leech_is_instant", 1), source="item:Weapon 1:M")
    out = leech(local, {"physical": 100}, hit_rate=2.0)["life"]
    assert out["instant_share"] == 1 and out["duration_s"] == 0 and out["instances"] == 0 and out["rate"] == pytest.approx(10)
    crit = leech(raw((PHYS_ATTACK, 1000), ("base_leech_is_instant_on_critical", 1)), {"physical": 100}, crit=0.25)["life"]
    assert crit["instant_share"] == 0.25


def test_cannot_leech_and_conversion_to_energy_shield():
    rows = raw((PHYS_ATTACK, 500), ("base_mana_leech_from_physical_attack_damage_permyriad", 500), ("base_cannot_leech_mana", 1))
    assert set(leech(rows, {"physical": 100})) == {"life"}
    assert leech(raw((PHYS_ATTACK, 500), ("base_cannot_leech", 1)), {"physical": 100}) == {}
    conv = leech(raw((PHYS_ATTACK, 500), ("convert_all_life_leech_to_energy_shield_leech", 1), ("energy_shield_recovery_rate_+%", 100)),
                 {"physical": 100})
    assert set(conv) == {"energy_shield"} and conv["energy_shield"]["rate"] == pytest.approx(10)
    # Mind Over Matter: half the Mana recovery
    mana = leech(raw(("base_mana_leech_from_physical_attack_damage_permyriad", 500)), {"physical": 100}, flags=frozenset({"mana_recovery_halved"}))
    assert mana["mana"]["rate"] == 2.5


def test_vaal_pact_follows_its_client_text():
    rows = raw((PHYS_ATTACK, 500), ("keystone_vaal_pact", 1), ("life_regeneration_rate_per_minute_%", 60), ("base_life_gain_per_target", 5),
               ("base_life_gained_on_enemy_death", 4), ("recover_%_maximum_mana_on_kill", 1))
    out = leech(rows, {"physical": 100}, hit_rate=3.0)["life"]
    # 5 per hit x 1.5 more; 67 percent less quickly: the instance lasts 1 / 0.33 s
    assert out["vaal_pact"] and out["amount_per_hit"] == pytest.approx(7.5) and out["duration_s"] == pytest.approx(1 / 0.33)
    assert out["rate"] == pytest.approx(7.5 / (1 / 0.33))
    inp = lm.read(SNAP, rows)[0]
    assert lm.regeneration(SNAP, inp, POOLS)["life"]["per_second"] == 0
    hit, kill = lm.on_hit_and_kill(inp, POOLS, 2.0, "attack", 10, lm.Scenario(enemy_level=30, kill_rate=1.0))
    assert hit["life"] == 0 and kill["life"] == 0 and kill["mana"] == 4        # only Life is limited
    assert leech(raw((PHYS_ATTACK, 500)), {"physical": 100})["life"]["amount_per_hit"] == 5


def test_cannot_leech_or_regenerate_mana_blocks_the_regeneration_too():
    inp = lm.read(SNAP, raw(("cannot_leech_or_regenerate_mana", 1), ("base_mana_leech_from_physical_attack_damage_permyriad", 500)))[0]
    assert lm.regeneration(SNAP, inp, POOLS)["mana"]["per_second"] == 0
    assert lm.hit_leech(SNAP, inp, {"physical": 100}, 1.0, 0.0, "attack", SC) == {}


# ---------------------------------------------------------------- regeneration, on hit, on kill

def test_regeneration_and_recharge_use_the_client_constants_and_the_increases():
    rows = raw(("base_life_regeneration_rate_per_minute", 300), ("life_regeneration_rate_per_minute_%", 60), ("life_regeneration_rate_+%", 20),
               ("life_recovery_rate_+%", 30), ("life_and_mana_regeneration_rate_+%", 10), ("base_mana_regeneration_rate_per_minute", 120),
               ("mana_regeneration_rate_+%", 40), ("energy_shield_recharge_rate_+%", 20), ("energy_shield_recovery_rate_+%", 50),
               ("energy_shield_delay_-%", 25), ("energy_shield_recharge_starts_X_ms_sooner", 1000))
    out = lm.regeneration(SNAP, lm.read(SNAP, rows)[0], POOLS)
    assert out["life"]["per_second"] == pytest.approx((5 + 10) * 1.6)               # 5 flat + 1% of 1000, 20 + 30 + 10 percent
    assert out["mana"]["per_second"] == pytest.approx((400 * 0.08 + 2) * 1.5)       # 8 percent a second from the client constant
    assert out["energy_shield"]["per_second"] == pytest.approx(300 * 0.125 * 1.7)  # 20% and 50% add
    assert out["energy_shield"]["delay_s"] == pytest.approx(3 / 1.25)
    base = lm.regeneration(SNAP, lm.read(SNAP, [])[0], POOLS)
    assert base["life"]["per_second"] == 0 and base["mana"]["per_second"] == pytest.approx(32)
    assert base["energy_shield"]["per_second"] == pytest.approx(37.5) and base["energy_shield"]["delay_s"] == 4
    gone = lm.regeneration(SNAP, lm.read(SNAP, raw(("no_life_regeneration", 1), ("no_mana_regeneration", 1)))[0], POOLS)
    assert gone["life"]["per_second"] == 0 and gone["mana"]["per_second"] == 0
    half = lm.regeneration(SNAP, lm.read(SNAP, [])[0], POOLS, frozenset({"mana_recovery_halved"}))
    assert half["mana"]["per_second"] == pytest.approx(16)


def test_on_hit_is_per_landed_hit_and_on_kill_needs_a_declared_kill_rate():
    rows = raw(("base_life_gain_per_target", 5), ("mana_gain_per_target", 2), ("base_life_gained_on_spell_hit", 7),
               ("base_life_gained_on_enemy_death", 3), ("life_gained_on_enemy_death_per_level", 1),
               ("recover_%_maximum_life_on_kill", 1), ("recover_%_maximum_mana_on_kill", 2), ("maximum_mana_%_gained_on_kill", 1),
               ("recover_energy_shield_%_on_kill", 3), ("base_energy_shield_gained_on_enemy_death", 4))
    inp = lm.read(SNAP, rows)[0]
    hit, kill = lm.on_hit_and_kill(inp, POOLS, 2.0, "attack", 10, lm.Scenario(enemy_level=30, kill_rate=0.5))
    assert hit == {"life": 10, "mana": 4, "energy_shield": 0}                       # the spell stat is for spells only
    assert kill == {"life": (3 + 10 + 10) * 0.5, "mana": 12 * 0.5, "energy_shield": (4 + 9) * 0.5}
    assert lm.on_hit_and_kill(inp, POOLS, 2.0, "spell", 10, SC)[0]["life"] == 14
    assert lm.on_hit_and_kill(inp, POOLS, 2.0, "attack", 10, SC)[1] == {"life": 0, "mana": 0, "energy_shield": 0}


def test_stats_the_model_names_and_does_not_read_are_reported_and_the_report_needs_a_level():
    inp, unread, seen = lm.read(SNAP, raw(("life_leech_can_overcap_life", 1), ("energy_shield_recharge_delay_override_ms", 1), ("unknown", 3),
                                          (PHYS_ATTACK, 100)))
    assert unread == [("passive:1", "energy_shield_recharge_delay_override_ms"), ("passive:1", "life_leech_can_overcap_life")] and seen == [PHYS_ATTACK]
    with pytest.raises(ValueError, match="enemy_level"):
        lm.report(SNAP, [], POOLS, {"physical": 1}, 1.0, 0.0, "attack", 1, lm.Scenario())
    rep = lm.report(SNAP, raw((PHYS_ATTACK, 500), ("base_life_gain_per_target", 5), ("life_regeneration_rate_per_minute_%", 60)), POOLS,
                    {"physical": 100}, 0.5, 0.0, "attack", 1, SC)
    assert rep["per_second"]["life"] == pytest.approx(2.5 + 2.5 + 10) and rep["scenario"]["enemy_level"] == 30
    for bad in (dict(enemy_level=0), dict(rarity="Epic"), dict(kill_rate=-1), dict(kill_rate=True)):
        with pytest.raises(ValueError):
            lm.Scenario(**bad)


# ---------------------------------------------------------------- the survival timeline

def pools(life=100, es=0):
    return incoming.Defences(life, es, 0, 0, ())


def test_the_timeline_recovers_between_hits_and_matches_the_search_with_no_recovery():
    hit = incoming.Hit((("physical", 40),), 10 ** 6, hit_rate=1.0)
    rules = tcs.cc.RULES
    none = lm.survives(pools(), hit, rules, 10.0, {"life": 0, "mana": 0, "energy_shield": 0})
    assert none["survives"] is False and none["died_at_s"] == 3.0                    # 100 life, 40 a second: dead on the third hit
    heal = lm.survives(pools(), hit, rules, 10.0, {"life": 40, "mana": 0, "energy_shield": 0})
    assert heal["survives"] is True and heal["life_left"] == 100
    assert incoming.survival(pools(), hit, 10.0, rules=rules).dies_before == (not none["survives"])


def test_energy_shield_recharges_after_the_delay_and_a_hit_restarts_it():
    hit = incoming.Hit((("physical", 10),), 10 ** 6, hit_rate=0.25)                  # a hit every 4 seconds
    rules = tcs.cc.RULES
    out = lm.survives(pools(life=1000, es=100), hit, rules, 100.0, {"life": 0, "mana": 0, "energy_shield": 0}, 5.0, 2.0)
    # a hit takes 10 ES; 4 seconds later 2 seconds of recharge at 5 a second give 10 back: it stays full after every hit
    assert out["survives"] and out["energy_shield_left"] == 100
    short = lm.survives(pools(life=1000, es=100), hit, rules, 100.0, {"life": 0, "mana": 0, "energy_shield": 0}, 5.0, 5.0)
    assert short["energy_shield_left"] < 100                                        # the delay is longer than the gap: no recharge at all


# ---------------------------------------------------------------- the scorer

def with_nodes(monkeypatch, *extra):
    monkeypatch.setattr(tcs, "NODES", tcs.NODES + tuple(extra))


def scorer(monkeypatch=None, snapshot=SNAP, scenario=None, nodes=(), **kw):
    if monkeypatch is not None and nodes:
        with_nodes(monkeypatch, *nodes)
    engine, costs = attack_engine(ALL_V3, "v3")
    return cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, leech=snapshot, leech_scenario=scenario, **kw), engine


def test_the_scorer_reports_the_recovery_and_the_rule_id_and_the_default_scorer_is_unchanged(monkeypatch):
    nodes = ((19, [("base_life_leech_from_physical_attack_damage_permyriad", 500), ("base_life_gain_per_target", 3)]),
             (20, [("life_regeneration_rate_per_minute_%", 120)]))
    plain_engine, costs = attack_engine(ALL_V3, "v3")
    plain = cs.ClientScorer(plain_engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    base = plain.score(build(), bare())
    sc, _ = scorer(monkeypatch, scenario=lm.Scenario(enemy_level=30, kill_rate=0.5), nodes=nodes)
    out = sc.score(build(nodes=(19, 20)), bare())
    assert out.status == "scored" and out.rule == cs.RULE + "+leech" and "recovery" not in (base.survival or {})
    rec = out.survival["recovery"]
    # the fixture skill is a physical attack of 15 to 30 at two uses a second
    leech_row = rec["leech"]["life"]
    assert leech_row["amount_per_hit"] > 0 and leech_row["duration_s"] == 1 and rec["on_hit"]["life"] > 0
    assert rec["regeneration"]["life"]["per_second"] == pytest.approx(out.survival["life"] * 0.02)
    assert rec["life_per_s"] == pytest.approx(rec["regeneration"]["life"]["per_second"] + leech_row["rate"] + rec["on_hit"]["life"], rel=1e-9)
    assert set(rec["stats_read"]) == {"base_life_leech_from_physical_attack_damage_permyriad", "base_life_gain_per_target",
                                      "life_regeneration_rate_per_minute_%"}
    # the same build without the leech snapshot has the same hit and the same pools
    assert (out.damage, out.dps) == (base.damage, base.dps) and out.survival["life"] == base.survival["life"]
    assert plain.score(build(), bare()).digest == base.digest


def test_the_scorer_refuses_without_an_enemy_level_and_takes_the_level_and_rarity_of_the_build(monkeypatch):
    nodes = ((19, [("base_life_leech_from_physical_attack_damage_permyriad", 500)]),)
    sc, _ = scorer(monkeypatch, nodes=nodes)
    out = sc.score(build(nodes=(19,)), bare())
    assert out.status == "refused" and "enemy_level" in out.reasons[0] and out.reasons[0].startswith("leech:")
    low = sc.score(build(nodes=(19,), enemy_level=30), bare()).survival["recovery"]["leech"]["life"]["amount_per_hit"]
    high = sc.score(build(nodes=(19,), enemy_level=60), bare()).survival["recovery"]["leech"]["life"]["amount_per_hit"]
    rare = sc.score(build(nodes=(19,), enemy_level=60, rarity="Rare"), bare()).survival["recovery"]["leech"]["life"]["amount_per_hit"]
    assert high == pytest.approx(low / 2) and rare == pytest.approx(low / 5)


def test_enough_recovery_changes_the_survival_verdict(monkeypatch):
    nodes = ((19, [("life_regeneration_rate_per_minute_%", 60 * 50)]),)
    sc, _ = scorer(monkeypatch, scenario=lm.Scenario(enemy_level=30), nodes=nodes)
    plain, _engine = scorer(scenario=lm.Scenario(enemy_level=30))
    b = build(nodes=(19,))
    dead = tcs.cs.EnemyProfile("hard", bare().enemy, incoming.Hit((("physical", 10 ** 6),), 10 ** 6, hit_rate=1.0), 10.0)
    assert sc.score(b, dead).survival["survives"] is False                       # a hit above the pools is not helped by regeneration
    soft = tcs.cs.EnemyProfile("soft", bare().enemy, incoming.Hit((("physical", 30),), 1, hit_rate=1.0), 10.0)
    with_regen = sc.score(b, soft).survival
    assert with_regen["recovery"]["timeline"] is not None and with_regen["survives"] is True


def test_the_scorer_with_a_mana_pool_reports_the_sustain(monkeypatch):
    nodes = ((19, [("base_mana_leech_from_physical_attack_damage_permyriad", 500)]),)
    sc, _ = scorer(monkeypatch, scenario=lm.Scenario(enemy_level=30), nodes=nodes, mana=True)
    out = sc.score(build(nodes=(19,)), bare())
    assert out.status == "scored" and out.rule.endswith("+mana+leech")
    sus = out.survival["recovery"]["mana_sustain"]
    assert sus["cost_per_s"] == out.survival["mana"]["cost_per_second"] and sus["gain_per_s"] == out.survival["recovery"]["mana_per_s"]
    assert sus["sustains"] == (sus["gain_per_s"] >= sus["cost_per_s"])


# ---------------------------------------------------------------- the coverage claims

def test_the_coverage_claims_split_into_modeled_and_partial_and_leave_the_keystone_out():
    import coverage_map
    modeled, partial = coverage_map.leech_claims()
    assert set(modeled) | set(partial) == set(cat.VOCAB) - {"keystone_vaal_pact"} and not set(modeled) & set(partial)
    assert all("combat/leech.py" in v for v in modeled.values()) and all("combat/leech.py" in v[0] for v in partial.values())
    # regeneration, increases and the leech switches hold for any build; a stat of one scope, one hand or a kill rate is partial
    for stat in ("life_regeneration_rate_+%", "energy_shield_delay_-%", "base_life_leech_amount_+%", "base_cannot_leech_mana"):
        assert stat in modeled
    for stat in ("base_life_leech_from_physical_attack_damage_permyriad", "local_life_gain_per_target", "recover_%_maximum_life_on_kill",
                 "base_life_gained_on_spell_hit"):
        assert stat in partial
    # every vocabulary stat changes some number of a report: read alone it is listed as read
    for stat in cat.VOCAB:
        value = 1 if not stat.endswith("%") else 10
        assert lm.read(SNAP, raw((stat, value), source="item:Weapon 1:Mod"))[2] == [stat], stat
