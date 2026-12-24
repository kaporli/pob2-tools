"""The recovery model (#332, #352, #354, opt-in): recoup, conditional recovery, Guard and the wider flask stats in the survival timeline.
Synthetic snapshots (the flask bases are those of the flask evidence); the expected value of every test is stated in it."""
import json
import math
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
from test_client_score import ALL_V3, attack_engine, bare, build  # noqa: E402
from test_condition_uptime import snap as uptime_snap  # noqa: E402
from test_leech import SNAP as LEECH, cat as LEECH_CAT  # noqa: E402

from pob2opt.catalog import sustain as cat  # noqa: E402
from pob2opt.combat import flasks, incoming, leech, sustain  # noqa: E402
from pob2opt.combat import uptime as up  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402
from pob2opt.evaluation import sustain_score  # noqa: E402

FLASKS = json.loads((Path(__file__).resolve().parents[2] / "docs" / "evidence" / "flasks-332" / "flasks-snapshot.json").read_text(encoding="utf-8"))
# Synthetic texts with only the phrases the parser reads.
POPUPS = {"Recoup": "x over 8 seconds", "Overflow": "x up to 1.5 times x", "Guard": "single Guard buff at a time, higher magnitude will be kept, equal to 200% of your maximum Life",
          "LifeRecharge": "rate of 12.5% per second after a base delay of 4 seconds, loss of Life resets, will also apply to Life Recharge",
          "LowLife": "35% of its Maximum Life or less", "EternalYouth": "x instead of x 50% less Life Recovery", "Oasis": "Cannot use x 30% more Recovery",
          "Recently": "past 4 seconds", "ZealotsOath": "Excess Life x does not Recharge",
          "ScarredFaith": "5% of Physical Damage prevented x does not [ESRecharge|Recharge] x from Regeneration x to above [Armour]"}
IDS = list(cat.STATS)


def snapshot(popups=POPUPS, ids=IDS, mods=()):
    return cat.build(popups, ids, list(mods), "", LEECH, FLASKS)


BODY = snapshot()
SNAP = cat.load(BODY, content_hash(BODY))
RULES = SNAP.rules
MAX = {"life": 1000.0, "mana": 400.0, "energy_shield": 300.0}
HIT = incoming.Hit(accuracy=100, damage=(("physical", 150), ("fire", 100), ("cold", 50), ("lightning", 50), ("chaos", 50)), hit_rate=1.0)
CONSTANTS = attack_engine(ALL_V3, "v3")[0].inputs[3]
EVENTS = {"kill": 0.5, "crit_kill": 0.3, "corpse_3s": 1 / 3, "use": 2.0, "cast": 1.0, "mana_2000": 0.2, "use_mana_flask": 0.2, "use_charm": 0.2,
          "use_life_flask": 0.1, "use_flask": 0.3}


def rows(*stats, source="passive:1"):
    return [(source, s, v) for s, v in stats]


def pools(**kw):
    return incoming.Defences(**{**dict(life=1000, energy_shield=300, armour=500, evasion=0, resistances=(("fire", 40), ("chaos", 20))), **kw})


def run(*stats, conditions=(), counts=(), static=lambda w, s: 1, flask=None, window=10.0, hit=HIT, d=None, flags=frozenset(), events=EVENTS,
        active=True, scope="attack"):
    """(timeline, report, plan) of a build with the raw stats, all four recoveries alive."""
    d = d or pools()
    t = sustain.terms(rows(*stats), sustain.weigher(conditions, dict(counts), None, static))
    rep = leech.report(LEECH, rows(*stats), MAX, {"physical": 400.0, "chaos": 100.0}, 2.0, 0.25, scope, 50, leech.Scenario(30, kill_rate=events["kill"]), flags,
                       crit_after={"physical": 800.0, "chaos": 200.0}, adjust=sustain.adjust(t))
    rates = dict(rep["per_second"])
    p, report = sustain.plan(t, rep, rates, MAX, d.armour, RULES, LEECH["regen"], events, flask, active, flags)
    return sustain.survives(d, hit, CONSTANTS, window, p), report, p


# ---------------------------------------------------------------- the snapshot

def test_the_rules_are_read_from_the_glossary_and_a_changed_text_is_refused():
    assert RULES == {"recoup_s": 8, "overflow": 1.5, "guard_max_life_percent": 200, "life_recharge_percent_per_s": 12.5, "life_recharge_delay_s": 4,
                     "low_life_percent": 35, "eternal_youth_less_flask_percent": 50, "oasis_more_flask_percent": 30, "scarred_faith_percent_per_power": 5,
                     "recently_s": 4}
    with pytest.raises(ValueError, match="recoup time"):
        snapshot({**POPUPS, "Recoup": "Recoup heals you."})
    with pytest.raises(ValueError, match="stats missing"):
        snapshot(ids=IDS[1:])
    with pytest.raises(ValueError, match="stale"):
        cat.load(BODY, "0" * 64)


def test_the_item_domain_flask_lines_resolve_beside_the_flask_domain():
    ids = IDS + ["local_flask_amount_to_recover_+%", "additional_strength", "charm_duration_+%"]
    row = {f"Stat{n}": None for n in range(1, 9)} | {f"Stat{n}Value": [0, 0] for n in range(1, 9)}
    mods = [{**row, "Id": "Uniq", "Domain": 1, "GenerationType": 3, "Level": 1, "Stat1": ids.index("local_flask_amount_to_recover_+%"), "Stat1Value": [50, 60]},
            {**row, "Id": "Str", "Domain": 1, "GenerationType": 2, "Level": 1, "Stat1": ids.index("additional_strength")},
            {**row, "Id": "Belt", "Domain": 1, "GenerationType": 2, "Level": 1, "Stat1": ids.index("charm_duration_+%")},
            {**row, "Id": "Other", "Domain": 5, "GenerationType": 3, "Level": 1, "Stat1": ids.index("local_flask_amount_to_recover_+%")}]
    body = snapshot(ids=ids, mods=mods)
    assert [m["id"] for m in body["flask_mods"]] == ["Uniq"]  # a belt's global charm line is not a flask line
    index = cat.load(body, content_hash(body)).flasks
    base = next(b["id"] for b in FLASKS["bases"] if b["kind"] == "life" and not b["implicit_mods"])
    assert flasks.from_mods(index, base, [("Uniq", [55])]).stats == (("local_flask_amount_to_recover_+%", 55),)


# ---------------------------------------------------------------- the timeline

def test_with_no_stat_of_the_model_the_timeline_is_the_one_of_the_leech_model():
    for d in (pools(), pools(evasion=900, mana=400, mana_share=100), pools(life=5000)):
        for stats in ((), (("life_regeneration_rate_per_minute_%", 300), ("recover_%_maximum_life_on_kill", 4), ("energy_shield_delay_-%", 50))):
            got, _, p = run(*stats, d=d)
            old = leech.survives(d, HIT, CONSTANTS, 10.0, {"life": p.life, "mana": p.mana, "energy_shield": p.energy_shield}, p.recharge, p.delay_s)
            assert {k: got[k] for k in old} == pytest.approx(old)


def test_recoup_recovers_its_share_of_the_damage_that_reached_the_pools_over_eight_seconds():
    hit = incoming.Hit(accuracy=100, damage=(("physical", 80),), hit_rate=1.0)
    d = pools(energy_shield=0, armour=0, resistances=())
    got, _, p = run(("damage_taken_goes_to_life_over_4_seconds_%", 50), hit=hit, d=d)
    assert p.recoup == (("taken", cat.TYPES, "life", 0.5),) and p.recoup_s["life"] == 8
    # hits at 1..9 s, each starting 5 Life per second until the window ends: 5 x (9 + 8 (capped at 8) + 7 + ... + 1)
    assert got["recouped"]["life"] == pytest.approx(5 * (8 + 8 + 7 + 6 + 5 + 4 + 3 + 2 + 1))
    assert got["life_left"] == pytest.approx(1000 - 9 * 80 + 220)


def test_recoup_speed_shortens_the_time_and_a_type_row_reads_only_its_type():
    fast, _, p = run(("damage_taken_goes_to_life_over_4_seconds_%", 50), ("recoup_speed_+%", 100))
    slow, _, _ = run(("damage_taken_goes_to_life_over_4_seconds_%", 50))
    assert p.recoup_s["life"] == 4 and fast["recouped"]["life"] > slow["recouped"]["life"]
    _, _, p = run(("chance_%_for_life_mana_recoup_speed_+%_from_stat", 50), ("life_mana_recoup_speed_+%_from_chance", 100))
    assert p.recoup_s == {"life": 8 / 1.5, "mana": 8 / 1.5, "energy_shield": 8}  # half the time twice as fast: 50% on average
    one, _, _ = run(("cold_damage_taken_goes_to_life_over_4_seconds_%", 100), d=pools(energy_shield=0))
    all_, _, _ = run(("damage_taken_goes_to_life_over_4_seconds_%", 100), d=pools(energy_shield=0))
    assert 0 < one["recouped"]["life"] < all_["recouped"]["life"] / 4


def test_damage_prevented_is_what_armour_and_resistance_took_off():
    d = pools()
    inc = incoming.taken_per_hit(d, HIT, rules=CONSTANTS)
    got = sustain.prevented(d, HIT, inc)
    assert got["fire"] == pytest.approx(40) and got["chaos"] == pytest.approx(10) and got["cold"] == 0
    assert got["physical"] == pytest.approx(150 * inc.physical_reduction / 100)
    gone = incoming.immune(d, ("chaos",))  # an immunity is none of armour, reduction and resistance
    assert sustain.prevented(gone, HIT, incoming.taken_per_hit(gone, HIT, rules=CONSTANTS)) == {**got, "chaos": 0}


def test_overflow_lets_only_its_own_source_pass_the_maximum():
    tiny = incoming.Hit(accuracy=100, damage=(("physical", 1),), hit_rate=1.0)
    regen = ("life_regeneration_rate_per_minute_%", 600)  # 10% per second
    assert run(regen, hit=tiny)[0]["life_left"] <= 1000
    over = run(regen, ("life_regeneration_can_overcap_life", 1), hit=tiny)[0]["life_left"]
    assert 1490 < over <= 1500  # 1.5 times the maximum


def test_zealots_oath_moves_excess_regeneration_to_energy_shield_and_stops_the_recharge():
    only_es = incoming.Hit(accuracy=100, damage=(("fire", 20),), hit_rate=1.0)
    d = pools(resistances=())
    _, _, p = run(("life_regeneration_rate_per_minute_%", 120), ("keystone_zealots_oath", 1), hit=only_es, d=d)
    got = run(("life_regeneration_rate_per_minute_%", 120), ("keystone_zealots_oath", 1), hit=only_es, d=d)[0]
    assert p.recharge == 0 and p.spill == pytest.approx(20)
    assert got["energy_shield_left"] == pytest.approx(300)  # 20 per second against 20 a hit


def test_damage_from_mana_first_takes_its_share_while_mana_lasts():
    hit = incoming.Hit(accuracy=100, damage=(("physical", 100),), hit_rate=1.0)
    d = pools(energy_shield=0, armour=0, resistances=())
    got = run(("base_damage_removed_from_mana_before_life_%", 40), ("no_inherent_mana_regeneration", 1), hit=hit, d=d)[0]
    assert (got["life_left"], got["mana_left"]) == pytest.approx((1000 - 9 * 60, 400 - 9 * 40))
    typed = run(("lightning_damage_%_taken_from_mana_before_life", 40), hit=hit, d=d)[0]
    assert typed["life_left"] == pytest.approx(100) and typed["mana_left"] == pytest.approx(400)


def test_guard_absorbs_before_the_pools_and_the_larger_buff_stays():
    hit = incoming.Hit(accuracy=100, damage=(("physical", 100),), hit_rate=1.0)
    d = pools(energy_shield=0, armour=0, resistances=())
    base = {"energy_shield_per_s": 0.0, "percent": [], "recoup": [], "recharge_start_per_s": 0.0, "life_flask_per_s": 0.0, "flags": []}
    got = run(hit=hit, d=d, flask={**base, "guard": [(0.25, 150, 4.0)]})[0]
    # Guard at 4 and 8 s: the hits at 4 to 7 s lose 150 of it, those at 8 and 9 s 150 again
    assert got["life_left"] == pytest.approx(1000 - 900 + 300)
    capped = run(hit=hit, d=d, flask={**base, "guard": [(1.0, 1e9, 4.0)]})[2]
    assert capped.guard_max == 2000


def test_recharge_starts_shorten_the_mean_wait_and_the_override_replaces_the_base():
    _, _, p = run(("energy_shield_recharge_delay_override_ms", 2000), ("energy_shield_recharge_starts_X_ms_sooner", 500), ("energy_shield_delay_-%", 50))
    assert p.delay_s == pytest.approx(1.0)  # (2 - 0.5) / 1.5
    _, _, p = run(("energy_shield_recharges_on_kill_%", 100))
    assert p.delay_s == pytest.approx((1 - math.exp(-0.5 * 4)) / 0.5)
    _, _, p = run(("energy_shield_delay_-%", -100))
    assert p.recharge == 0  # the executable: never with -100% or less


def test_life_recharge_adds_the_recharge_and_the_life_recovery_increases():
    got = run(("base_life_recharges_like_energy_shield", 1), ("energy_shield_recharge_rate_+%", 50), ("life_recovery_rate_+%", 20))[1]
    assert got["life_recharge_per_s"] == pytest.approx(1000 * 0.125 * 1.7)


def test_a_net_loss_of_life_does_not_kill():
    tiny = incoming.Hit(accuracy=100, damage=(("physical", 0.001),), hit_rate=0.5)
    got = run(("maximum_life_%_lost_on_kill", 90), hit=tiny, d=pools(energy_shield=0))[0]
    assert got["survives"] and 0 < got["life_left"] <= 1


def test_vaal_pact_keeps_only_leech():
    _, report, p = run(("keystone_vaal_pact", 1), ("damage_taken_goes_to_life_over_4_seconds_%", 50), ("recover_maximum_life_on_enemy_killed_chance_%", 10),
                       ("keystone_eternal_youth", 1))
    assert p.life == 0 and p.recoup == () and p.life_recharge == 0


# ---------------------------------------------------------------- weights

def test_a_condition_counts_as_declared_or_with_its_uptime():
    stat = ("life_regeneration_rate_+%_while_shapeshifted", 50)
    base = ("base_life_regeneration_rate_per_minute", 600)
    assert run(base, stat)[2].life == 10
    assert run(base, stat, conditions=["while Shapeshifted"])[2].life == 15
    w = sustain.weigher((), (), sustain.Context((("while Shapeshifted", 0.4),)))
    assert sustain.terms(rows(stat), w).leech["regen_inc"]["life"] == 20
    assert sustain.terms(rows(("life_recovered_on_kill_per_rage", 2)), sustain.weigher((), {"for Every Rage": 10})).events == [("kill", "life", "flat", 20.0)]


# ---------------------------------------------------------------- flasks

BASE = {b["kind"]: b["id"] for b in FLASKS["bases"] if b["kind"] in ("life", "mana")}
CHARM = next(b for b in FLASKS["bases"] if b["kind"] == "charm" and b["implicit_mods"])
TRIGGER = next(s for s, _ in flasks.from_mods(SNAP.flasks, CHARM["id"], []).stats if s in flasks.TRIGGERS)
SLOTS = ("belt", "local_additional_charm_slots", 3)


def worn(kind, *stats):
    base = flasks.from_mods(SNAP.flasks, BASE.get(kind, CHARM["id"]), [])
    return flasks.Item(base.base, base.stats + stats)


def freport(items, *stats, conditions=(), empty=0, events=(), kill=3.0, context=None):
    scn = flasks.Scenario(kill_rate=kill, events=((flasks.TRIGGERS[TRIGGER], 0.2), *events), stats=(SLOTS,))
    return sustain.flask_report(SNAP.flasks, tuple(items), scn, rows(*stats), sustain.weigher(conditions, {}, context), RULES, context, empty)


def test_a_loadout_without_the_stats_reports_as_the_flask_model():
    items = (worn("life"), worn("mana"), worn("charm"))
    scn = flasks.Scenario(kill_rate=3.0, events=((flasks.TRIGGERS[TRIGGER], 0.2),), stats=(SLOTS,))
    got = freport(items)
    extra = got.pop("sustain")
    assert got == flasks.report(SNAP.flasks, items, scn) and extra["guard"] == [] and extra["energy_shield_per_s"] == 0


def test_flask_multipliers_and_oasis_and_eternal_youth():
    life = freport([worn("life")])["rates"]["life_per_s"]
    amount = lambda *s, **k: freport([worn("life")], *s, **k)["flasks"][0]["amount"]  # noqa: E731
    base = amount()
    assert amount(("unique_body_armour_life_flask_life_recovery_+%_final", 40)) == pytest.approx(base * 1.4)
    assert amount(("keystone_oasis", 1)) == pytest.approx(base * 1.3) and amount(("keystone_eternal_youth", 1)) == pytest.approx(base * 0.5)
    assert amount(("life_recovery_+%_from_flasks_while_on_low_life", 20)) == base
    assert amount(("life_recovery_+%_from_flasks_while_on_low_life", 20), conditions=["while on Low Life"]) == pytest.approx(base * 1.2)
    assert life > 0 and freport([worn("life")], ("base_life_flasks_do_not_recover_life", 1))["rates"]["life_per_s"] == 0
    assert freport([worn("charm")], ("keystone_oasis", 1))["uptime"]["charm"] == 0


def test_a_flask_that_always_applies_recovers_its_amount_every_recovery_time_and_is_never_used():
    rep = freport([worn("life", ("local_flask_always_drinking", 1))], kill=0.0)
    r = rep["flasks"][0]
    assert rep["rates"]["life_per_s"] == pytest.approx(r["amount"] / r["recovery_time_s"]) and rep["uptime"]["life"] == 1
    assert rep["rates"]["uses_per_s"]["life"] == pytest.approx(0)


def test_recovery_given_to_another_resource():
    mana = freport([worn("mana")])["rates"]["mana_per_s"]
    assert freport([worn("mana")], ("mana_recovery_from_flasks_also_recovers_life_%", 25))["rates"]["life_per_s"] == pytest.approx(mana / 4)
    assert freport([worn("mana")], ("life_mana_flasks_restore_mana_life", 1))["rates"]["life_per_s"] == pytest.approx(mana)
    assert freport([worn("mana", ("local_flask_removes_%_of_mana_recovery_from_life_on_use", 10))])["rates"]["life_per_s"] == pytest.approx(-mana / 10)
    life = freport([worn("life")])["rates"]["life_per_s"]
    assert freport([worn("life")], ("life_recovery_from_flasks_also_recovers_energy_shield", 1))["sustain"]["energy_shield_per_s"] == pytest.approx(life)


def test_charges_granted_between_flasks_and_charms_settle():
    items = [worn("life"), worn("charm")]
    base = freport(items)["flasks"]
    got = freport(items, ("charm_charges_used_%_granted_to_life_flasks", 50))["flasks"]
    used = got[1]["uses_per_s"] * got[1]["charges_used"]
    assert used > 0 and got[0]["gain"]["per_s"] == pytest.approx(base[0]["gain"]["per_s"] + used / 2)
    both = freport(items, ("charm_charges_used_%_granted_to_life_flasks", 50), ("life_flask_charges_used_%_granted_to_charms", 50))["flasks"]
    assert both[1]["gain"]["per_s"] == pytest.approx(base[1]["gain"]["per_s"] + both[0]["uses_per_s"] * both[0]["charges_used"] / 2)


def test_guard_and_charges_from_flask_uses():
    rep = freport([worn("mana")], ("using_mana_flask_grants_%_recovery_amount_as_guard_for_4s", 50))
    r = rep["flasks"][0]
    assert rep["sustain"]["guard"] == [(r["uses_per_s"], r["amount"] / 2, 4.0)]
    rep = freport([worn("life", ("local_flask_gain_endurance_charges_on_use", 2))])
    sources, events = sustain_score.charge_sources(rep)
    assert [s[:3] for s in sources] == [("endurance", "use_flask_slot_0", 100)] * 2 and events["use_flask_slot_0"] == rep["flasks"][0]["uses_per_s"]


# ---------------------------------------------------------------- leech in the timeline, block

PM = "base_life_leech_from_physical_attack_damage_permyriad"


def test_leech_against_a_kind_of_enemy_counts_with_its_weight_and_reads_the_added_types():
    stat, fire = "base_life_leech_from_physical_attack_damage_permyriad_vs_ignited_enemies", ("life_leech_also_recovers_based_on_fire_damage", 1)
    leeched = lambda *s, **kw: run(*s, **kw)[2].leech_gap  # noqa: E731
    assert leeched((stat, 200)) == ()
    some = leeched((stat, 200), conditions={cat.IGNITED})[0][1]
    assert some > 0 and leeched((stat, 200), fire, conditions={cat.IGNITED})[0][1] == pytest.approx(some)  # the hit has no fire damage
    assert leeched((PM, 200))[0][1] == pytest.approx(some)
    inp = leech.read(LEECH, rows(fire))[0]
    sustain.adjust(sustain.terms(rows((stat, 200)), sustain.weigher({cat.IGNITED})))(inp)
    assert leech.shares(LEECH["rules"], inp, "life", "attack", "life") == {"physical": 0.02, "fire": 0.02}


def test_the_life_flask_leech_increase_reaches_every_resource():
    t = sustain.terms(rows(("leech_amount_+%_if_used_life_flask_in_past_8_seconds", 30)), sustain.weigher({cat.LIFE_FLASK}))
    assert t.leech["amount_inc"] == {"life": 30, "mana": 30, "energy_shield": 30}


def test_leech_per_spell_cast_is_one_more_instance():
    stat = "life_leech_%_maximum_life_on_spell_cast"
    p = run((stat, 1), scope="spell")[2]
    assert p.life == pytest.approx(10)  # 10 per cast over a second, one cast a second
    slow = run((stat, 1), scope="spell", events={**EVENTS, "cast": 0.25})[2]
    assert slow.life == pytest.approx(2.5)
    assert run((stat, 1), ("base_life_leech_amount_+%", 25), scope="spell")[2].life == pytest.approx(13)  # 12.5 rounds up
    assert run((stat, 1), ("convert_all_life_leech_to_energy_shield_leech", 1), ("base_life_leech_amount_+%", 25), scope="spell")[2].energy_shield == pytest.approx(10)
    hits = run((PM, 300))[2].life
    assert run((PM, 300), (stat, 1))[2].life == pytest.approx(max(hits, 10)) and run((stat, 1), events={**EVENTS, "cast": 0.0})[2].life == 0


def test_leech_is_gone_after_a_hit_on_a_full_pool_until_the_next_own_hit():
    plain = run((PM, 300), window=1.5)
    assert plain[2].leech_gap == (("life", pytest.approx(plain[2].life), 0.25),)  # two hits a second: half of 0.5 s
    kept = run((PM, 300), ("base_life_leech_does_not_stop_at_full_life", 1), window=1.5)
    assert kept[2].leech_gap == () and kept[0]["life_left"] - plain[0]["life_left"] == pytest.approx(plain[2].life * 0.25)
    assert run((PM, 300), ("life_leech_can_overcap_life", 1))[2].leech_gap == ()


def test_a_vampiric_strike_leeches_the_client_share_of_its_physical_damage():
    every, timed = "your_strikes_are_vampirically_boosted", "local_weapon_implicit_strikes_are_vampirically_boosted_once_every_x_ms"
    share = sustain.vampiric_share
    assert share([(every, "x", 1)], True, 2.0) == 1 and share([(every, "x", 1)], False, 2.0) == 0 and share([], True, 2.0) == 0
    assert share([(timed, "item:Weapon 1:M", 4000)], True, 2.0) == 1 / 8 and share([(timed, "item:Weapon 1:M", 4000)], True, 0.2) == 1
    assert share([(timed, "item:Weapon 1:M", 4000)], True, 1.3) == 1 / 6  # the sixth strike is the first after 4 s
    assert all(share([(timed, "item:Weapon 1:M", 1000)], True, rate) * rate <= 1 for rate in (1, 1.01, 1.5, 2, 2.5, 3))
    inp = leech.read(LEECH, [])[0]
    sustain.adjust(sustain.Terms(), 0.5, LEECH["constants"][LEECH_CAT.VAMPIRIC])(inp)
    assert leech.shares(LEECH["rules"], inp, "life", "attack", "life") == {"physical": 0.15}


BLOCK = dict(block=(("strike", 40),))
STRIKE = incoming.sourced(HIT, "strike")


def blocks(*stats, **kw):
    return run(*stats, d=incoming.MitigatedDefences(life=1000, energy_shield=300, armour=500, evasion=0, resistances=(), **BLOCK), hit=STRIKE,
               events={**EVENTS, "block": 0.4}, **kw)


def test_recovery_over_seconds_on_block_runs_once():
    assert sustain._active([1.0], 4.0, 0.4, 1.0, 2.0) == pytest.approx(0.4)
    assert sustain._active([1.0, 2.0], 4.0, 0.4, 2.0, 3.0) == pytest.approx(1 - 0.6 ** 2)
    assert sustain._active([1.0], 1.0, 0.4, 1.5, 3.0) == pytest.approx(0.4 * 0.5) and sustain._active([], 4.0, 0.4, 0.0, 1.0) == 0
    es, life = "recover_energy_shield_equal_to_%_of_armour_rating_over_4_seconds_on_block", "regenerate_%_armour_as_life_over_1_second_on_block"
    assert blocks((es, 20))[2].block_over == (("energy_shield", 4.0, 25.0),) and blocks((life, 10))[2].block_over == (("life", 1.0, 50.0),)
    base = blocks(window=2.5)[0]
    assert blocks((life, 10), window=2.5)[0]["life_left"] > base["life_left"]
    assert run((life, 10), window=2.5)[0]["life_left"] == run(window=2.5)[0]["life_left"]  # a hit that declares no source is not blocked


def test_the_other_effects_of_a_block():
    base = blocks()
    assert blocks(("energy_shield_recharges_on_block_%", 50))[2].delay_s < base[2].delay_s
    assert blocks(("energy_shield_%_to_lose_on_block", 5))[2].energy_shield == pytest.approx(base[2].energy_shield - 300 * 0.05 * 0.4)
    assert blocks(("damage_blocked_%_recouped_as_mana", 50))[0]["recouped"]["mana"] > 0
    got, plain = blocks(("gain_guard_equal_to_%_of_damage_blocked_on_block", 50), window=2.5)[0], blocks(window=2.5)[0]
    assert got["life_left"] > plain["life_left"]


# ---------------------------------------------------------------- every claim reaches a number

COMPANIONS = (("life_regeneration_rate_per_minute_%", 120), ("base_life_leech_from_physical_attack_damage_permyriad", 300),
              ("base_mana_leech_from_physical_attack_damage_permyriad", 300), ("life_regeneration_rate_+%", 20), ("mana_regeneration_rate_+%", 40),
              ("damage_taken_goes_to_life_over_4_seconds_%", 10), ("base_life_gained_on_enemy_death", 5), ("chance_%_for_life_mana_recoup_speed_+%_from_stat", 50),
              ("life_mana_recoup_speed_+%_from_chance", 50), ("energy_shield_delay_-%", 60))
WORDS = {w for t in (cat.VOCAB, cat.FLASK_GLOBAL) for _, _, w in t.values() if w}
VALUE = {"energy_shield_recharge_delay_override_ms": 1000}
ALL = {k: (1, 1) for k in ("Attack", "spell", "Channel")}  # as if every skill of the kinds scored
FULL_POOL = {"life_regeneration_can_overcap_life", "life_leech_can_overcap_life", "life_leech_excess_goes_to_energy_shield", "keystone_zealots_oath"}


@pytest.mark.parametrize("stat", sorted(s for s, c in sustain.claims(kinds=ALL).items() if s in cat.VOCAB and c[0] != "partial"))
def test_every_claimed_recovery_stat_changes_the_timeline(stat):
    small = incoming.Hit(accuracy=100, damage=(("physical", 60), ("fire", 40), ("cold", 20), ("lightning", 20)), hit_rate=1.0)
    hit = incoming.Hit(accuracy=100, damage=(("physical", 400), ("fire", 90), ("lightning", 40)), hit_rate=0.24)  # slower than the recharge delay
    counts = {w: 2 for w in WORDS if up.modifiers.is_counted(w)} if hasattr(up, "modifiers") else {"for Every Rage": 2, "for Every 5 Rage": 2}
    others = tuple(c for c in COMPANIONS if c[0] != stat)
    seen = []
    for h, window in ((small, 10.0), (hit, 13.0), (small, 4.5),
                      *((incoming.Hit(accuracy=100, damage=(("physical", 330),), hit_rate=1.0), w) for w in (4.5, 5.5))):
        a = run(*others, conditions=WORDS, counts=counts, hit=h, window=window)[0]
        b = run(*others, (stat, VALUE.get(stat, 25)), conditions=WORDS, counts=counts, hit=h, window=window)[0]
        seen.append(any(a[k] != pytest.approx(b[k], rel=1e-9) if a[k] is not None and b[k] is not None else a[k] is not b[k]
                        for k in ("life_left", "energy_shield_left", "died_at_s")))
    assert any(seen), stat


@pytest.mark.parametrize("stat", sorted(s for s, c in sustain.claims(kinds=ALL).items() if s in cat.FLASK_GLOBAL and c[0] != "partial"))
def test_every_claimed_flask_stat_changes_the_report(stat):
    items = [worn("life"), worn("mana"), worn("charm"), worn("charm")]
    ctx = sustain.Context(tuple((w, 0.5) for w in WORDS), 3.0, (("crit", 0.4), ("corpse", 0.3)))
    a, b = freport(items, context=ctx), freport(items, (stat, 25), context=ctx, empty=1)
    for r in (a, b):
        r["sustain"].pop("read")
    assert a != b


@pytest.mark.parametrize("stat", sorted(cat.FLASK_LOCAL))
def test_every_flask_line_changes_the_report(stat):
    kind = "charm" if stat.startswith("charm_") else "mana" if "mana_recovery_from_life" in stat or "no_mana" in stat else "life"
    items = lambda *s: [worn("life", *(s if kind == "life" else ())), worn("mana", *(s if kind == "mana" else ())), worn("charm", *(s if kind == "charm" else ()))]  # noqa: E731
    assert freport(items()) != freport(items((stat, 25)))


# ---------------------------------------------------------------- the scorer

def scorer(monkeypatch=None, stats=(), sustained=SNAP, **kw):
    engine, costs = attack_engine(ALL_V3, "v3")
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, sustain=sustained, **kw)
    if stats:
        plain = s.raw_stats
        monkeypatch.setattr(s, "raw_stats", lambda b: plain(b) + rows(*stats))
    return s


def test_the_rule_id_names_the_opt_in_and_the_default_scorer_is_unchanged():
    engine, costs = attack_engine(ALL_V3, "v3")
    plain = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    on = scorer()
    b = build(enemy_level=30)
    x, y = plain.score(b, bare()), on.score(b, bare())
    assert y.rule == x.rule + "+sustain" and x.dps == y.dps and "recovery" not in x.survival
    assert y.survival["recovery"]["sustain"]["recoup"] == [] and "sustain" not in str(x.survival)
    old = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, leech=LEECH).score(b, bare())
    assert old.survival["recovery"]["timeline"] == y.survival["recovery"]["timeline"]


def test_the_scorer_takes_recoup_and_the_declared_conditions_into_the_survival(monkeypatch):
    b = build(enemy_level=30)
    base = scorer().score(b, bare(1.0)).survival["recovery"]  # the window ends before the second hit
    got = scorer(monkeypatch, (("damage_taken_goes_to_life_over_4_seconds_%", 40),)).score(b, bare(1.0)).survival["recovery"]
    assert got["sustain"]["recouped"]["life"] > 0 and got["timeline"] != base["timeline"]
    stats = (("base_life_regeneration_rate_per_minute", 600), ("life_regeneration_rate_+%_while_shapeshifted", 100))
    assert scorer(monkeypatch, stats).score(b, bare()).survival["recovery"]["life_per_s"] == 10
    assert scorer(monkeypatch, stats).score(build(enemy_level=30, conditions=frozenset({"while Shapeshifted"})), bare()).survival["recovery"]["life_per_s"] == 20


def test_the_averaged_survival_weights_each_condition_and_takes_the_kill_rate(monkeypatch):
    stats = (("base_life_regeneration_rate_per_minute", 600), ("life_regeneration_rate_+%_while_stationary", 100), ("recover_%_maximum_life_on_kill", 2))
    s = scorer(monkeypatch, stats, uptime=uptime_snap())
    out = s.score_uptime(build(enemy_level=30), bare(), up.Scenario(moving_share=0.75, kill_rate=0.5, duration_s=15))
    assert out.reasons == () and out.sustain["weights"]["while stationary"]["weight"] == 0.25 and out.sustain["kill_rate"] == 0.5
    avg = out.sustain["average_survival"]
    assert avg["recovery"]["life_per_s"] == pytest.approx(10 * 1.25 + avg["life"] * 0.02 * 0.5)
    assert out.as_dict()["sustain"] == out.sustain
    plain = scorer(None, (), None, leech=LEECH, uptime=uptime_snap()).score_uptime(build(enemy_level=30), bare(), up.Scenario(duration_s=15))
    assert plain.sustain is None and "sustain" not in plain.as_dict()


def test_a_per_rage_stat_counts_the_whole_steps_of_the_rage_the_build_holds(monkeypatch):
    from test_charges_economy import snap4
    stats = (("x%_damage_taken_recouped_as_life_per_5_rage", 2), ("life_recovered_on_kill_per_rage", 1))
    s = scorer(monkeypatch, stats, uptime=snap4())
    gen = (("base_gain_x_rage_on_hit", 10, "x"), ("no_inherent_rage_loss", 1, "x"), ("rage_effect_+%", 10, "x"))
    out = s.score_uptime(build(enemy_level=30), bare(), up.Scenario(stats=gen, enemy_hits=False, kill_rate=0.5))
    # at the maximum of 30 the effective Rage is 33: 6 whole steps of 5, and 33 single ones
    weights = {k: v["weight"] for k, v in out.sustain["weights"].items()}
    assert out.reasons == () and weights == {"for Every 5 Rage": pytest.approx(6), "for Every Rage": pytest.approx(33)}
    rec = out.sustain["average_survival"]["recovery"]["sustain"]
    assert rec["recoup"][0]["percent"] == pytest.approx(12) and rec["per_event"]["life"] == pytest.approx(16.5)


def test_flask_uses_feed_the_averaged_survival_and_the_charges(monkeypatch):
    stats = (("recover_%_maximum_life_on_mana_flask_use", 5), ("life_regeneration_rate_+%_if_used_life_flask_in_past_8_seconds", 100),
             ("base_life_regeneration_rate_per_minute", 600))
    s = scorer(monkeypatch, stats, uptime=uptime_snap())
    b = build(enemy_level=30, flasks=(worn("life", ("local_flask_gain_power_charges_on_use", 1)), worn("mana")))
    out = s.score_uptime(b, bare(), up.Scenario(kill_rate=2.0, duration_s=15))
    assert out.reasons == () and 0 < out.sustain["weights"]["if you've used a Life Flask in the past 8 seconds"]["weight"] < 1
    rec = out.sustain["average_survival"]["recovery"]
    assert rec["sustain"]["per_event"]["life"] == pytest.approx(out.sustain["average_survival"]["life"] * 0.05 * out.flasks["events"]["use_mana_flask"], rel=1e-6)


def test_charms_that_cannot_be_used_give_no_effect():
    items = [worn("life"), worn("charm", ("charm_defend_with_double_armour_during_effect", 1))]
    for stat in ("cannot_use_charms", "keystone_oasis"):
        rep = freport(items, (stat, 1))
        charm = next(r for r in rep["flasks"] if r["kind"] == "charm")
        assert charm["unusable"] and not charm["buff"] and not charm["during"] and rep["uptime"]["charm"] == 0
        assert "while you have an active Charm" not in flasks.condition_words(rep) and "during any Flask Effect" in flasks.condition_words(rep)
    assert "while you have an active Charm" in flasks.condition_words(freport(items))


RECOUP_FLASK = ("local_flask_damage_taken_goes_to_life_over_4_seconds_%_during_effect", 100)
RECOUP_CHARM = ("charm_x%_of_chaos_damage_from_hits_prevented_recouped_as_life_and_mana_during_effect", 100)


def test_recoup_during_a_flask_follows_the_declared_share_of_time():
    flask = freport([worn("life", RECOUP_FLASK)])["sustain"]
    own = flask["recoup"][0][-1]
    share = lambda active: sum(r["percent"] for r in run(flask=flask, active=active)[1]["recoup"])  # noqa: E731
    assert 0 < own < 1 and share(None) == pytest.approx(100 * own)  # the averaged survival
    assert [share(a) for a in (True, False, 0.25, {"flask": 0.5, "charm": 1.0})] == pytest.approx([100, 0, 25, 50])


def test_a_charm_that_cannot_be_used_recoups_nothing():
    assert freport([worn("charm", RECOUP_CHARM)])["sustain"]["recoup"]
    for stat in ("cannot_use_charms", "keystone_oasis"):
        assert freport([worn("charm", RECOUP_CHARM)], (stat, 1))["sustain"]["recoup"] == []


def test_a_blocked_hit_prevents_and_recoups_nothing():
    d = lambda chance: incoming.MitigatedDefences(life=100000, energy_shield=300, armour=500, resistances=(("fire", 40),), block=(("strike", chance),))  # noqa: E731
    hit = incoming.sourced(HIT, "strike")
    got = [run(("physical_damage_prevented_recouped_as_life_%", 100), hit=hit, d=d(c))[0]["recouped"]["life"] for c in (0, 50, 100)]
    assert got[0] > 0 and got[1] == pytest.approx(got[0] / 2) and got[2] == 0


def test_a_kill_starts_the_recharge_at_most_once():
    delay = lambda *stats: run(*stats)[2].delay_s  # noqa: E731
    stat = "energy_shield_recharges_on_kill_%"
    assert delay((stat, 60), (stat, 60)) == delay((stat, 100)) < delay((stat, 60))


def test_recovery_on_a_full_pool_is_lost():
    """docs/specs/sustain.md, "Cases where more is worse"."""
    hit = incoming.Hit(accuracy=100, damage=(("physical", 200),), hit_rate=1.0)
    d = pools(energy_shield=0, armour=0, resistances=())

    def died(mana_first):
        return run(("base_damage_removed_from_mana_before_life_%", mana_first), ("base_life_regeneration_rate_per_minute", 6000),
                   ("no_inherent_mana_regeneration", 1), hit=hit, d=d, window=60.0)[0]["died_at_s"]
    assert died(100) < died(50)


def test_hands_that_leech_differently_share_one_recovery_report(monkeypatch):
    from test_chayula_engine import HANDS, two_bows
    from test_client_score import profile, scorer as plain_scorer
    before = plain_scorer()
    engine, costs = attack_engine()
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, sustain=SNAP)
    plain = s.raw_stats
    own = [("item:Weapon 2:M", "local_life_leech_from_physical_damage_permyriad", 1000)]
    monkeypatch.setattr(s, "raw_stats", lambda b: plain(b) + own)
    b = two_bows(hands=HANDS, enemy_level=30)
    out = s.score(b, profile())
    assert out.status == "scored" and out.survival["recovery"]["leech"]["life"]["amount_per_hit"] > 0
    before = before.score(two_bows(hands=HANDS), profile())
    assert (out.dps, out.rate) == (before.dps, before.rate)


def test_a_vampiric_timer_counts_the_uses_of_both_hands(monkeypatch):
    from test_chayula_engine import HANDS, two_bows
    from test_client_score import profile
    engine, costs = attack_engine()
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, sustain=SNAP)
    plain, seen, real = s.raw_stats, [], sustain.vampiric_share
    monkeypatch.setattr(s, "raw_stats", lambda b: plain(b) + [("item:Weapon 2:M", "local_weapon_implicit_strikes_are_vampirically_boosted_once_every_x_ms", 1000)])
    monkeypatch.setattr(s.replay, "skill_tags", lambda skill: ("Attack", "Strike"))
    monkeypatch.setattr(sustain, "vampiric_share", lambda *a: seen.append((a[2], real(*a))) or seen[-1][1])
    out = s.score(two_bows(hands=HANDS, enemy_level=30), profile())
    assert out.status == "scored", out.reasons
    # the timer is the character's: the same share for each hand, of the uses of both, and at most one boost per second in all
    rate, cycle = float(out.rate), seen[-2:]  # the calls before are those of each hand alone
    assert 1 < rate and cycle == [(pytest.approx(rate), 1 / math.ceil(rate))] * 2 and cycle[0][0] * cycle[0][1] <= 1 and out.survival["recovery"]["leech"]["life"]["amount_per_hit"] > 0


def test_a_declared_flask_scenario_keeps_its_kill_rate_in_the_averaged_survival(monkeypatch):
    s = scorer(None, (), uptime=uptime_snap())
    b = build(enemy_level=30, flasks=(worn("life"),))
    kills = lambda b: s.score_uptime(b, bare(), up.Scenario(kill_rate=2.0, duration_s=15)).sustain["average_survival"]["flasks"]["life_per_s"]  # noqa: E731
    own = kills(cs.replace(b, flask_scenario=flasks.Scenario(kill_rate=0.1)))
    assert own != kills(b) == kills(cs.replace(b, flask_scenario=flasks.Scenario(kill_rate=2.0)))


def test_derived_kills_give_the_flasks_and_their_charges_the_same_result_as_the_declared_rate():
    from types import SimpleNamespace
    s = scorer(None, (), uptime=uptime_snap())
    s.monsters = {30: SimpleNamespace(life=500)}
    b = build(enemy_level=30, flasks=(worn("life", ("local_flask_gain_power_charges_on_use", 1)), worn("mana")))
    derived = s.score_uptime(b, bare(), up.Scenario(derive_kills=True, duration_s=15))
    same = s.score_uptime(b, bare(), up.Scenario(kill_rate=derived.sustain["kill_rate"], duration_s=15))
    assert derived.reasons == () and derived.sustain["kill_rate"] > 0
    assert derived.flasks == same.flasks and derived.states == same.states and derived.sustain == same.sustain


# ---------------------------------------------------------------- the coverage claims

def test_the_claims_name_what_is_partial():
    got, own = sustain.claims(kinds=ALL), sustain.claims(own=True)
    some = sustain.claims(kinds={**ALL, "Channel": (13, 50)})
    channel = "x%_of_damage_taken_while_channelling_recouped_as_life"
    assert got[channel][0] == "modeled" and some[channel][0] == "partial" and "13 of 50" in some[channel][2]
    assert got["damage_taken_goes_to_life_over_4_seconds_%"][0] == "modeled"
    for s in ("recover_%_maximum_life_on_kill", "energy_shield_recharges_on_kill_%", "on_kill_effects_occur_twice", "flask_recovery_amount_%_to_recover_instantly",
              "energy_shield_recharges_on_block_%", "damage_blocked_%_recouped_as_mana", "your_strikes_are_vampirically_boosted", "damage_taken_goes_to_mana_%", "recover_%_maximum_mana_on_kill", "deflected_hit_damage_taken_%_recouped_as_life"):
        assert got[s][0] == "partial" and got[s][2]
    for s in ("life_regeneration_rate_+%_while_stationary", "life_regeneration_rate_+%_while_on_low_life", "energy_shield_delay_-%_when_not_on_full_life"):
        assert got[s][0] == "modeled_declared"
    for s in ("recharge_flasks_on_crit", "gain_flask_charge_on_crit_chance_%_while_at_maximum_frenzy_charges", "life_flask_recovery_is_instant",
              "life_flask_recovery_is_instant_while_on_low_life"):
        assert got[s][0] == "partial" and "score_uptime" in got[s][2]
    charges = [s for s, spec in cat.FLASK_LOCAL.items() if spec[0] == "charge"]
    assert len(charges) == 5 and all(own[s][0] == "partial" for s in charges)
    assert own["local_flask_recovery_amount_%_to_recover_instantly"][0] == "partial"
    assert own["local_flask_amount_to_recover_+%"][0] == "modeled" and "flask_life_to_recover_+%" not in own
