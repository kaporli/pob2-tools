"""The Life and Energy Shield a skill pays (#353, `combat.paid_pools`) and the recovery options turned on together: each rule counts once.
Synthetic snapshots; the expected value of every test is calculated in it."""
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as TS  # noqa: E402
import test_sustain as TSU  # noqa: E402
from test_chayula_engine import HANDS, two_bows  # noqa: E402

from pob2opt.catalog import action_stats, sustain as sustain_catalog  # noqa: E402
from pob2opt.catalog.leech import VOCAB as LEECH  # noqa: E402
from pob2opt.combat import block, defence_taken, flasks, incoming, paid_pools as pp, resource_pace, skill_timing_mods as tm  # noqa: E402
from pob2opt.combat.damage_replay import DamageReplay  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

AS_LIFE, PLUS_ES, LIFE_FINAL = "base_skill_cost_life_instead_of_mana_%", "base_skill_gain_es_cost_%_of_mana_cost", "blood_magic_skill_life_cost_+%_final"
REGEN = "base_life_regeneration_rate_per_minute"


# ---------------------------------------------------------------- the module

def report(life=0.0, shield=0.0, life_drain=0, shield_drain=0):
    return {"life_cost_per_second": life, "energy_shield_cost_per_second": shield, "life_drain_per_minute": life_drain,
            "energy_shield_drain_per_minute": shield_drain}


def test_what_a_skill_pays_follows_the_pace():
    assert pp.of(report(), 2) is None
    assert pp.of(report(30, 8), 2) == pp.Paid(30, 8, 2, 2)
    assert pp.of(report(30), 2, F(1, 2)) == pp.Paid(15, 0, 1, 0)
    assert pp.of(report(30, 8, shield_drain=480), 2) == pp.Paid(30, 8, 2, float("inf"))


def test_the_recharge_runs_only_after_its_delay_in_each_use_interval():
    rates = {"life": 5.0, "mana": 1.0, "energy_shield": 2.0}
    # a use every 4 s restarts a delay of 1 s: 3 of 4 s are left; a delay of 5 s never ends, nor under a cost per minute
    paid = pp.Paid(7, 3, 0, 0.25)
    assert paid.flow(rates, 100, 1.0) == ({"life": -2.0, "mana": 1.0, "energy_shield": -1.0}, 75)
    assert rates == {"life": 5.0, "mana": 1.0, "energy_shield": 2.0}
    assert paid.flow(rates, 100, 5.0)[1] == 0 and pp.Paid(0, 3, 0, float("inf")).flow(rates, 100, 0.1)[1] == 0
    assert pp.Paid(7, 0, 2, 0).flow(rates, 100, 1.0)[1] == 100  # Life paid leaves the Energy Shield recharge alone
    out = pp.sustain(paid, rates, 100, 1.0)
    assert out["energy_shield_sustain"] == {"gain_per_s": 77, "cost_per_s": 3, "ratio": 77 / 3, "sustains": True}
    assert out["life_sustain"]["sustains"] is False and pp.sustain(None, rates, 100, 1.0) == {}


def test_the_plan_takes_the_cost_and_each_pool_restarts_its_own_recharge():
    plan = TSU.run(events={**TSU.EVENTS, "kill": 0.0, "crit_kill": 0.0})[2]
    plan = replace(plan, recharge=40.0, life_recharge=60.0, delay_s=1.0)
    got = pp.Paid(10, 4, 0.5, 0.25).plan(plan)
    assert (got.life, got.energy_shield, got.recharge, got.life_recharge) == (plan.life - 10, plan.energy_shield - 4, 30, 30)
    assert replace(got, life=plan.life, energy_shield=plan.energy_shield, recharge=40.0, life_recharge=60.0) == plan


# ---------------------------------------------------------------- one reader per stat

def test_no_stat_is_read_by_two_of_the_recovery_and_cost_models():
    on_block = {s for s, spec in sustain_catalog.VOCAB.items() if "block" in s}
    assert len(on_block) >= 6 and not on_block & set(block.VOCAB)
    assert not set(sustain_catalog.VOCAB) & set(LEECH)
    assert not set(tm.VOCAB) & (set(resource_pace.FREE_USE) | set(resource_pace.NO_COST))
    assert not set(pp.STATS) & (set(sustain_catalog.VOCAB) | set(LEECH) | set(block.VOCAB))
    assert set(pp.claims()) == set(pp.STATS) and set(action_stats.COST) == {AS_LIFE, PLUS_ES, LIFE_FINAL}


def test_the_defence_model_leaves_the_on_block_recovery_to_the_timeline():
    # the lexicon's names of the on-block stats of `combat.sustain`, and one the defence model does read
    row = {"source": "passive:1", "stat": "x", "damage_types": None, "tags_required": (), "keywords_required": (), "requires": ("when you Block",), "value": 30}
    names = (("text:percent:damage_blocked_is_recouped_as_mana", "PERCENT"), ("text:recover:your_armour_as_life_over_1_second", "RECOVER"),
             ("text:chance:for_energy_shield_recharge_to_start", "CHANCE"), ("text:recover:your_maximum_energy_shield", "RECOVER"),
             ("text:gain_from:guard_for_4_seconds_from_damage_blocked", "GAIN_FROM"))
    got = defence_taken.split([{**row, "name": n, "kind": k} for n, k in names])
    assert got.applied == [] and len(got.rest) == len(names) and got.mitigation == defence_taken.Mitigation()
    assert defence_taken.split([{**row, "name": "LifeOnBlock", "kind": "BASE", "requires": ()}]).mitigation.gain["Life"] == 30


# ---------------------------------------------------------------- the options together

def engine():
    snap = {"effect_id": "fire", "level": 1, "part": 1, "attack_raw": 0, "spell_raw": 0, "crit_raw": None}
    args = TS.sets(attack=True, mut=lambda d: d.update(schema="catalog.typed_damage/3", supports_catalog="v3", supports=list(TS.ALL_V3), crit=[snap])
                   or d["weapons"].append({**TS.BOW, "base_id": "bow2", "weapon_row": 1, "base_row": 4}))
    pas, gears = TS.passive_snapshot(*TS.NODES), TS.gear2()
    return DamageReplay(*args, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)), conversions=TS.conversions2(),
                        class_base=TS.class_with(TS.camp.SNAPSHOT), round3=True, defence_stats=True), args[0]


def scorer(monkeypatch, *stats, support=(), life=10_000, shield=0, block=50, bypass=(), **kw):
    """Mana, leech, flasks, sustain, defence and support cost stats on. The character has the pools given, 1000 Armour, no resistance, no
    evasion and `block` percent block chance."""
    replay, costs = engine()
    s = cs.ClientScorer(replay, costs, None, {"damage": "t"}, cs.THRESHOLD, **{"mana": True, "sustain": TSU.SNAP, **kw})
    rows, real = s.raw_stats, cs.defences

    def patched(*a, **k):
        d = real(*a, **k)
        return {**d, "Life": life, "Mana": 5000, "EnergyShield": shield, "Armour": 1000, "Evasion": 0,
                "resistances": {n: {**v, "capped": 0} for n, v in d["resistances"].items()},
                "mitigation": {**d["mitigation"], "fields": {"block": (("strike", block),), **({"bypass": bypass} if bypass else {})}}}
    monkeypatch.setattr(cs, "defences", patched)
    monkeypatch.setattr(s, "raw_stats", lambda b: rows(b) + TSU.rows(*stats))
    s.actions = {"schema": action_stats.SCHEMA, "rules": {}, "stats": [], "effects": {"SupMore": {"parts": {"1": {"constants": dict(support), "levels": {}}}}}}
    return s


def foe(damage=400.0, window=10.5):
    return replace(TS.profile(), hit=incoming.SourcedHit((("fire", damage),), 800, hit_rate=1.0, source="strike"), window_s=window)


def test_every_option_together_by_hand(monkeypatch):
    stats = ((REGEN, 600), ("base_life_gain_per_target", 7), ("base_life_leech_from_physical_attack_damage_permyriad", 1000),
             ("damage_taken_goes_to_life_over_4_seconds_%", 25), ("regenerate_%_armour_as_life_over_1_second_on_block", 4))
    s = scorer(monkeypatch, *stats, support=((AS_LIFE, 100), (LIFE_FINAL, 6000)))
    b = TS.build(enemy_level=30, supports=(("SupMore", 1),), flasks=(TSU.worn("life"),), flask_scenario=flasks.Scenario(kill_rate=1.0))
    got = s._score(b, foe())
    assert got.status == "scored", got.reasons
    v, rec = got.survival, got.survival["recovery"]
    uses, hits = float(got.rate), float(got.rate) * got.hit_pct / 100
    # 3 Mana per use, all of it as Life for the support, with its 6000% more
    assert v["mana"]["cost_per_use"] == 0 and v["mana"]["life_cost_per_use"] == 3 + 180
    cost = 183 * uses
    assert rec["life_sustain"]["cost_per_s"] == pytest.approx(cost)
    flask, leech = v["flasks"]["life_per_s"], rec["leech"]["life"]["rate"]
    gain = 10 + 7 * hits + leech + flask  # 600 per minute, 7 per hit, one leech instance, the flask
    assert flask > 0 and leech > 0 and rec["life_per_s"] == pytest.approx(gain) and gain < cost
    # 400 Fire at 50% block is 200 per hit. Hits land at 1..10 s, the window ends at 10.5 s. 25% of 200 over 8 s: 6.25 per second and hit, for
    # 8, 8, 7.5, 6.5 .. 0.5 s. 4% of 1000 Armour for half of the hits over a second: 20 per hit, the last for half a second.
    recoup, on_block = 6.25 * (8 + 8 + sum(7.5 - n for n in range(8))), 20 * 9.5
    assert v["mitigation"]["block_chance"] == 50 and rec["sustain"]["recouped"]["life"] == pytest.approx(recoup)
    want = 10_000 - 10 * 200 + 10.5 * (gain - cost) + recoup + on_block
    assert rec["timeline"]["life_left"] == pytest.approx(want) and v["survives"] is True


def test_energy_shield_paid_and_its_recharge_by_hand(monkeypatch):
    # 100 Energy Shield, no enemy damage worth naming (1 per hit, blocked by half): 3 x 1000% = 30 per use drains it and never lets it recharge
    s = scorer(monkeypatch, (PLUS_ES, 1000), shield=100)
    got = s._score(TS.build(enemy_level=30), foe(1.0)).survival
    assert got["mana"]["energy_shield_cost_per_use"] == 30 and got["recovery"]["energy_shield_sustain"]["sustains"] is False
    assert got["recovery"]["energy_shield_sustain"]["gain_per_s"] == 0 and got["recovery"]["timeline"]["energy_shield_left"] == 0
    free = scorer(monkeypatch, shield=100)._score(TS.build(enemy_level=30), foe(1.0)).survival
    assert free["recovery"]["timeline"]["energy_shield_left"] > 90 and got["survives"] and free["survives"]


@pytest.mark.parametrize("on", ["leech", "sustain"])
def test_damage_that_bypasses_energy_shield_beside_a_cost_by_hand(monkeypatch, on):
    # 200 Fire per hit after the block, half of it past Energy Shield (#423): 100 from each pool at 1..10 s, and 3 Life per use
    s = scorer(monkeypatch, (AS_LIFE, 100), shield=2000, bypass=(("fire", 50),), **({"sustain": None, "leech": TSU.LEECH} if on == "leech" else {}))
    got = s._score(TS.build(enemy_level=30), foe())
    left = got.survival["recovery"]["timeline"]
    assert left["energy_shield_left"] == pytest.approx(2000 - 10 * 100)
    assert left["life_left"] == pytest.approx(10_000 - 10 * 100 - 10.5 * 3 * float(got.rate))


@pytest.mark.parametrize("on", ["leech", "sustain"])
def test_the_pace_takes_the_life_cost_once(monkeypatch, on):
    # 3 Life per use of 31 Life: the pace (`score_mana`) pays for a part of the uses. The survival takes that part and nothing beside it.
    s = scorer(monkeypatch, (AS_LIFE, 100), life=31, block=0, **({"sustain": None, "leech": TSU.LEECH} if on == "leech" else {}))
    b, e = TS.build(enemy_level=30), foe(1.0, 10.0)
    seen = []
    real = s._score
    monkeypatch.setattr(s, "_score", lambda b, e, probe=None: seen.append((b.extra_life_per_s, (probe or {}).get("pace"))) or real(b, e, probe))
    got = s.score_mana(b, e)
    rate = float(got.community.rate)
    assert got.status == "scored" and got.share == F(30, 1) / F(repr(3 * rate * 10)).limit_denominator(10 ** 6) and got.share < 1
    assert seen == [(0.0, None), (0.0, got.share)]  # no second payment through `extra_life_per_s`
    rec = got.survival["recovery"]
    assert rec["life_sustain"]["cost_per_s"] == pytest.approx(3.0) == got.survival["life_spent_per_s"]  # 30 Life in 10 s
    # 1 damage per second and 3 Life per second from 31 Life: at 1 Life after 7.5 s, and the next hit kills
    assert got.survival["survives"] is False and rec["timeline"]["died_at_s"] == pytest.approx(8.0)
    assert got.community.survival["recovery"]["life_sustain"]["cost_per_s"] == pytest.approx(3 * rate)


def test_the_paced_uses_recover_by_the_same_part(monkeypatch):
    s = scorer(monkeypatch, (AS_LIFE, 100), ("base_life_gain_per_target", 1), life=31)
    got = s.score_mana(TS.build(enemy_level=30), foe(0.001, 10.0))
    full, paced = (x["recovery"]["on_hit"]["life"] for x in (got.community.survival, got.survival))
    assert 0 < got.share < 1 and paced == pytest.approx(full * float(got.share))


@pytest.mark.parametrize("on", ["leech", "sustain"])
@pytest.mark.parametrize("pool", [2000, 0])
def test_a_skill_paced_by_mana_alone_recovers_at_the_paced_rate(monkeypatch, on, pool):
    # no Life or Energy Shield is paid: 50 Life per hit and 600 Life per minute; only the first follows the pace. No Mana: no use, no hit
    s = scorer(monkeypatch, ("base_mana_cost_efficiency_+%", -99), **({"sustain": None, "leech": TSU.LEECH} if on == "leech" else {}))
    b = TS.build(enemy_level=30, extra_stats=(("passive:9", "base_life_gain_per_target", 50), ("passive:9", REGEN, 600)))
    real = cs.defences
    monkeypatch.setattr(cs, "defences", lambda *a, **k: {**real(*a, **k), "Mana": pool})
    got = s.score_mana(b, foe(400.0, 10.0))
    share, full, paced = float(got.share), got.community.survival["recovery"], got.survival["recovery"]
    assert (share == 0 if not pool else 0 < share < 1) and full["on_hit"]["life"] > 0
    assert paced["on_hit"]["life"] == pytest.approx(full["on_hit"]["life"] * share)
    assert paced["life_per_s"] == pytest.approx(10 + full["on_hit"]["life"] * share) and "life_spent_per_s" not in got.survival
    assert paced["timeline"]["life_left"] <= full["timeline"]["life_left"]


def test_the_pace_reaches_the_recovery_of_a_scorer_without_the_mana_option(monkeypatch):
    # 3 Life per use of 31 Life go through `extra_life_per_s`; the 1 Life per hit follows the pace all the same, and is reported before the cost
    s = scorer(monkeypatch, (AS_LIFE, 100), life=31, block=0, mana=False, sustain=None, leech=TSU.LEECH)
    got = s.score_mana(TS.build(enemy_level=30, extra_stats=(("passive:9", "base_life_gain_per_target", 1),)), foe(1.0, 10.0))
    full, paced = got.community.survival["recovery"], got.survival["recovery"]
    assert 0 < got.share < 1 and full["on_hit"]["life"] > 0 and got.survival["life_spent_per_s"] > 0 and paced["life_per_s"] == pytest.approx(paced["on_hit"]["life"]) == pytest.approx(full["on_hit"]["life"] * float(got.share))


def test_another_life_payment_adds_to_the_cost(monkeypatch):
    # `Build.extra_life_per_s` is what other skills pay or recover (Blood Sacrifice): beside the cost of the scored skill, not instead of it
    s = scorer(monkeypatch, (AS_LIFE, 100))
    b, e = TS.build(enemy_level=30), foe(0.001)
    one, two = s._score(b, e), s._score(replace(b, extra_life_per_s=-5.0), e)
    left = [x.survival["recovery"]["timeline"]["life_left"] for x in (one, two)]
    assert left[0] == pytest.approx(10_000 - 10.5 * 3 * float(one.rate), abs=0.1) and left[0] - left[1] == pytest.approx(5 * 10.5)


def test_a_cost_never_kills_by_itself(monkeypatch):
    s = scorer(monkeypatch, (AS_LIFE, 100), support=((LIFE_FINAL, 10 ** 6),), shield=50, block=100)
    got = s._score(TS.build(enemy_level=30, supports=(("SupMore", 1),)), foe(10.0)).survival  # every hit is blocked
    assert got["mana"]["life_cost_per_second"] > 10_000 and got["survives"] is True
    assert got["recovery"]["timeline"]["died_at_s"] is None and got["recovery"]["timeline"]["life_left"] == 1


@pytest.mark.parametrize("stat, value, life, shield, cost", [(PLUS_ES, 1000, 150, 4300, 30), (AS_LIFE, 100, 4250, 0, 3)])
def test_the_ascendancy_rules_do_not_hide_a_cost_that_kills(monkeypatch, stat, value, life, shield, cost):
    # 400 a second for 10.5 s take 4200 of 4450 (4250). The cost takes 630 Energy Shield or 63 Life beside them
    from test_ascendancy import SNAP
    seen = {}
    for paying in (False, True):
        for on in (False, True):
            with monkeypatch.context() as m:
                s = scorer(m, *(((stat, value),) if paying else ()), life=life, shield=shield, block=0)
                if on:
                    s.ascendancy = SNAP
                got = s._score(TS.build(enemy_level=30), foe())
            assert got.status == "scored" and ("ascendancy" in got.survival) is on
            assert not paying or cost * float(got.rate) * 10.5 == (630 if shield else 63)
            seen[paying, on] = got.survival["survives"]
    assert seen == {(False, False): True, (False, True): True, (True, False): False, (True, True): False}


@pytest.mark.parametrize("on", ["leech", "sustain"])
def test_two_hands_pay_and_recover_once_per_cycle(on):
    engine_, costs = TS.attack_engine()
    s = cs.ClientScorer(engine_, costs, None, {"damage": "t"}, cs.THRESHOLD, mana=True, **{on: TSU.LEECH if on == "leech" else TSU.SNAP})
    own = (("item:Weapon 2:M", "local_life_gain_per_target", 6), ("passive:9", AS_LIFE, 100))
    b, e = two_bows(hands=HANDS, enemy_level=30, extra_stats=own), TS.profile()
    probe = {}
    got = s._score(b, e, probe)
    assert got.status == "scored", got.reasons
    # one use of 3 Mana as Life at the cycle's rate; the second weapon's 6 Life for its own half of the uses that hit
    assert got.survival["mana"]["life_cost_per_second"] == pytest.approx(3 * float(got.rate))
    hits = [float(p["breakdown"].hit_pct) / 100 for _, p, _ in probe["hands"]]
    assert got.survival["recovery"]["on_hit"]["life"] == pytest.approx(6 * float(got.rate) / 2 * hits[1])
    # the share of time of a hand times its own rate is its share of the cycle
    assert [float(share * p["rate"]) for _, p, share in probe["hands"]] == [pytest.approx(float(got.rate) / 2)] * 2


def test_more_recovery_never_lowers_the_life_left_of_a_skill_that_pays(monkeypatch):
    for stat in (REGEN, "life_leech_amount_+%_if_consumed_frenzy_charge_recently", "base_life_gain_per_target", "damage_taken_goes_to_life_over_4_seconds_%",
                 "regenerate_%_armour_as_life_over_1_second_on_block", "life_cost_efficiency_+%"):
        left = []
        for value in (0, 5, 20, 80):
            with monkeypatch.context() as m:
                s = scorer(m, (AS_LIFE, 100), ("base_life_leech_from_physical_attack_damage_permyriad", 800), *(((stat, value),) if value else ()),
                           support=((LIFE_FINAL, 6000),))
                left.append(s._score(TS.build(enemy_level=30, supports=(("SupMore", 1),)), foe()).survival["recovery"]["timeline"]["life_left"])
        assert left == sorted(left), (stat, left)
