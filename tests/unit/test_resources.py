"""Glory, Combo, Infusions and Darkness (#375, opt-in). The model is checked by hand and against simulations, the snapshot on synthetic
tables. The client run is scripts/check_resources.py, its evidence docs/evidence/RESOURCES/README.md."""
import random
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts")]
from pob2opt.catalog import resources as cat  # noqa: E402
from pob2opt.combat import resources as res, uptime  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

IDLE = dict(idle_after_s=15, idle_loss_per_s=2)


# ---------------------------------------------------------------- Glory

def test_the_glory_a_skill_needs_is_truncated():
    assert res.glory_required(100) == 100
    assert res.glory_required(100, 0, [-50]) == 50
    assert res.glory_required(33, 10, [-50]) == 18  # 33 x 1.1 x 0.5 = 18.15


def test_glory_of_an_event_is_rounded_to_a_hundredth():
    assert res.glory_gain(2000, 0) == 20
    assert res.glory_gain(100, 25) == F(5, 4)
    assert res.glory_gain(333, 50) == F(500, 100)  # 499.5 rounds away from zero
    assert res.glory_gain(100, -150) == 0


@pytest.mark.parametrize("trial, p, gate", [(F(3, 10), F(1), F(1, 2)), (F(1, 5), F(3, 4), F(1, 2)), (F(1), F(1, 2), F(1, 2)), (F(1, 2), F(1), F(1, 2))])
def test_the_interval_of_a_gated_event_matches_a_simulation(trial, p, gate):
    rng = random.Random(1)
    last, gains, t = None, 0, F(0)
    n = 40000
    for _ in range(n):
        t += trial
        if rng.random() < p and (last is None or t - last >= gate):
            gains, last = gains + 1, t
    assert float(t / gains) == pytest.approx(float(res.gated_interval(trial, p, gate)), rel=0.02)


def test_an_event_without_a_chance_never_comes():
    assert res.gated_interval(F(1), 0, F(1, 2)) is None


def income(amount, every, clock="main"):
    return res.Income("s", F(amount), F(every), clock)


def test_a_trace_with_one_source_and_no_idle_loss():
    # 20 Glory every 5 s of main skill time, 40 needed, 1 s to use it: 10 s of building and 1 s of use
    got = res.glory_trace(40, [income(20, 5)], 1, **IDLE)
    assert got["uses_per_s"] == F(1, 11)
    assert got["first_use_s"] == 10 and got["wasted"] == 0


def test_glory_above_the_maximum_is_lost_unless_the_skill_stores_double():
    assert res.glory_trace(30, [income(20, 5)], 0, **IDLE)["uses_per_s"] == F(1, 10)
    assert res.glory_trace(30, [income(20, 5)], 0, maximum=60, **IDLE)["uses_per_s"] == pytest.approx(F(20, 30 * 5), rel=0.02)


def test_glory_is_lost_after_the_idle_time():
    # one gain every 20 s: 5 s of the wait lose 2 per second, so each gain adds 10 net
    got = res.glory_trace(40, [income(20, 20)], 0, horizon_s=6000, **IDLE)
    assert got["first_use_s"] == 60  # 20, 10 + 20 = 30, 20 + 20 = 40
    # one every 25 s loses all it gave
    assert res.glory_trace(40, [income(20, 25)], 0, **IDLE)["uses"] == 0


def test_kept_glory_and_the_expiry_refund_shorten_the_wait():
    assert res.glory_trace(40, [income(10, 1)], 0, kept=F(1, 2), **IDLE)["uses_per_s"] == F(1, 2)
    slow = res.glory_trace(100, [income(10, 1)], 0, active_s=5, gain_while_active=True, **IDLE)
    fast = res.glory_trace(100, [income(10, 1)], 0, active_s=5, gain_while_active=True, expiry_refund=F(30), **IDLE)
    assert slow["uses_per_s"] == F(1, 10) and fast["uses_per_s"] == F(1, 7)


def test_a_running_instance_blocks_the_gain_unless_it_may_not():
    blocked = res.glory_trace(20, [income(10, 1)], 0, active_s=10, **IDLE)
    free = res.glory_trace(20, [income(10, 1)], 0, active_s=10, gain_while_active=True, **IDLE)
    assert free["uses_per_s"] == F(1, 2)
    assert blocked["uses_per_s"] == F(1, 11)  # the gain at the 10 s mark is the first that counts


def test_a_cooldown_holds_the_use_back():
    assert res.glory_trace(10, [income(10, 1)], 0, cooldown_s=4, **IDLE)["uses_per_s"] == F(1, 4)


# ---------------------------------------------------------------- Combo

def simulate_combo(stacks, p, chance, extra, use_s, delay_s, cycles=6000):
    rng = random.Random(2)
    uses = 0
    for _ in range(cycles):
        held, last, t = 0, 0.0, 0.0
        while held < stacks:
            t += use_s
            uses += 1
            if held and t - last > delay_s + 1e-9:
                held = 0
            if rng.random() < p:
                held += 1 + extra + (rng.random() < chance / 100)
                last = t
    return uses / cycles


@pytest.mark.parametrize("stacks, p, chance, extra, use_s, delay_s", [
    (6, 1.0, 0, 0, 0.5, 6), (8, 0.8, 50, 0, 0.5, 6), (10, 0.9, 25, 1, 1.0, 3), (4, 0.5, 0, 0, 1.0, 2), (3, 0.6, 0, 0, 1.5, 6)])
def test_the_uses_to_build_combo_match_a_simulation(stacks, p, chance, extra, use_s, delay_s):
    got = res.combo_uses(stacks, F(p).limit_denominator(100), res.combo_gain(chance, extra), F(use_s), F(delay_s))
    assert float(got) == pytest.approx(simulate_combo(stacks, p, chance, extra, use_s, delay_s), rel=0.03)


def test_combo_is_never_built_when_a_use_takes_longer_than_the_delay():
    assert res.combo_uses(2, F(1), {1: F(1)}, F(7), F(6)) is None
    assert res.combo_uses(1, F(1), {1: F(1)}, F(7), F(6)) == 1  # one gain is enough
    assert res.combo_uses(3, F(0), {1: F(1)}, F(1), F(6)) is None


def test_the_combo_delay_and_gain():
    assert res.combo_delay_ms(6000) == 6000
    assert res.combo_delay_ms(6000, -60) == 9600
    assert res.combo_delay_ms(6000, 0, 25) == 7500
    assert res.combo_gain(0, 0) == {1: 1}
    assert res.combo_gain(50, 1) == {2: F(1, 2), 3: F(1, 2)}
    assert res.combo_gain(150, 0) == {2: 1}


# ---------------------------------------------------------------- Infusions

def simulate_infusion(maximum, vmax, own, verisium, use_s, duration, keep, uses=60000):
    """own, verisium: Poisson gains per second. Every Infusion ages alone."""
    rng = random.Random(3)
    held = {"own": [], "ver": []}
    t, share = 0.0, 0
    due = {k: rng.expovariate(r) if r else float("inf") for k, r in (("own", own), ("ver", verisium))}
    for _ in range(uses):
        t += use_s
        for k, rate, cap in (("own", own, maximum), ("ver", verisium, vmax)):
            while due[k] <= t:
                held[k] = [x for x in held[k] if x > due[k]]
                if len(held[k]) < cap:
                    held[k].append(due[k] + duration)
                due[k] += rng.expovariate(rate)
            held[k] = [x for x in held[k] if x > t]
        if held["own"] or held["ver"]:
            share += 1
            if rng.random() >= keep:
                (held["own"] or held["ver"]).pop(0)
    return share / uses


@pytest.mark.parametrize("own, verisium, use_s, keep", [(0.2, 0.0, 1.0, 0.0), (0.5, 0.0, 1.0, 0.3), (0.2, 0.2, 1.0, 0.0), (0.1, 0.0, 0.7, 0.5)])
def test_the_share_of_infused_uses_matches_a_simulation(own, verisium, use_s, keep):
    def pairs(rate):
        return [(uptime.Stream(rate, "", None, None, "poisson"), 1.0, 1)] if rate else []

    def gap(duration):
        got = res.infusion_chain(3, 3, pairs(own), pairs(verisium), use_s, duration, keep)["share"]
        return got - simulate_infusion(3, 3, own, verisium, use_s, duration, keep)
    assert abs(gap(2000)) < 0.005  # with no expiry to speak of the chain is exact
    assert -0.035 < gap(20) < 0.005  # each Infusion ages at random (as the charges of combat.uptime do): a little low, never high


def test_more_infusions_than_uses_infuse_every_use():
    stream = uptime.Stream(5.0, "", 5.0, 1.0, "periodic")
    assert res.infusion_chain(3, 3, [(stream, 1.0, 1)], [], 1.0, 20, 0.0)["share"] == pytest.approx(1.0)


def test_a_mean_above_one_gives_whole_gains_and_a_chance():
    assert res._pairs("s", F(5, 2), 1) == [("s", 1.0, 1), ("s", 1.0, 1), ("s", 0.5, 1)]
    assert res._pairs("s", F(1, 4), 4) == [("s", 0.25, 4)]
    assert res._pairs("s", 0, 1) == []
    assert res.infusion_maximum(3, 1, 2) == 6 and res.infusion_maximum(3, 0, -5) == 0


# ---------------------------------------------------------------- Darkness

def test_darkness_income_spending_and_damage():
    assert res.darkness_income(180, 2, 0) == 5
    assert res.darkness_income(180, 2, 20) == 6
    assert res.darkness_spent(5, 2, 30) == 10 and res.darkness_spent(5, 60, 30) == 30
    assert res.darkness_more(30, 2) == 60
    assert res.darkness_more(30, 2, 20, [-30]) == F(2 * 30 * 120 * 70, 10000)
    assert res.darkness_more(30, 2, 0, [-200]) == 0


# ---------------------------------------------------------------- the scenario

@pytest.mark.parametrize("change", [
    {"resource": "ward"}, {"resource": "glory", "spender": None}, {"rarity": "Boss"}, {"monsters": 0}, {"pickup": 1.5}, {"stacks": 0},
    {"events": {"kill": -1}}, {"events": {"kill": float("nan")}}, {"rares_in_presence": -1}])
def test_a_scenario_that_makes_no_sense_is_refused(change):
    base = {"resource": "combo", "spender": res.Use("X", 1)}
    res.check(res.Scenario(**base))
    with pytest.raises(ValueError):
        res.check(res.Scenario(**{**base, **change}))


# ---------------------------------------------------------------- the snapshot

POPUPS = {
    "Glory": "actions generate Glory equal to the monster's [Power]. each Skill can only generate Glory once every 0.5 seconds per monster. "
             "Skills lose 2 Glory per second if they haven't gained Glory in the past 15 seconds. You cannot gain Glory for a Skill while any "
             "instance of that Skill is active unless that Skill is a [Banner], but",
    "Combo": "Skills gain Combo when you [Strike] Enemies, and lose all Combo if they do not gain any Combo for 6 seconds.",
    "ElementalInfusion": "Picking up the [Remnant] grants you the Infusion for 20 seconds or until it is Consumed by another Skill. "
                         "You can have up to 3 of each Infusion by default.",
    "VerisiumInfusion": "A Verisium Infusion can be used instead of any of the [ElementalInfusion|Elemental Infusions]. Skills will "
                        "prioritise using non-Verisium Infusions.",
    "Darkness": "[Ambushing] [Attack|Attacks] expend all of your Darkness to deal 2% more damage per Darkness expended. By default you have 30 "
                "maximum Darkness, and Darkness only decays if you do not gain any for 30 seconds.",
    "Power": "Normal: 1 Magic: 2 Rare: 5 Unique monsters always have 20 Power."}
GAME = {"BaseMaximumInfusionCount": 3, "BaseInfusionDurationMs": 20000, "InfusionRemnantBaseDuration": 12000, "BaseMaximumDarkness": 30,
        "BaseDarknessDecayDelayMs": 30000, "BaseDarknessLossPerMinute": 300, "BaseMoreDamagePerDarkness": 2, "BaseDarknessFromRemnants": 3,
        "BaseComboStacksDecayDelayMs": 6000}
VOCAB = ("need", "chance")


def tables(**change):
    names = sorted(cat.INFUSED_SETS)
    sets = [{"Id": "Support", "ConstantStats": [0, 2], "ConstantStatsValues": [6, 40], "ImplicitStats": []},
            {"Id": "Bell", "ConstantStats": [0, 2, 3], "ConstantStatsValues": [4, 9, 6000], "ImplicitStats": [1]}]
    effects = [{"Id": "SupportXPlayer", "IsSupport": True, "StatSet": 0, "AdditionalStatSets": [], "ActiveSkill": None, "CastTime": 0,
                "AllowedActiveSkillTypes": [0], "ExcludedActiveSkillTypes": []},
               {"Id": "BellPlayer", "IsSupport": False, "StatSet": 1, "AdditionalStatSets": [], "ActiveSkill": 0, "CastTime": 800,
                "AllowedActiveSkillTypes": [], "ExcludedActiveSkillTypes": []},
               {"Id": "MonsterBell", "IsSupport": False, "StatSet": 1, "AdditionalStatSets": [], "ActiveSkill": 0, "CastTime": 800,
                "AllowedActiveSkillTypes": [], "ExcludedActiveSkillTypes": []}]
    for name in names:
        first = len(sets)
        ids = [name + "Base"] + [set_id for set_id, _ in cat.INFUSED_SETS[name].values()]
        sets += [{"Id": i, "ConstantStats": [], "ConstantStatsValues": [], "ImplicitStats": []} for i in ids]
        effects.append({"Id": name, "IsSupport": False, "StatSet": first, "AdditionalStatSets": list(range(first + 1, len(sets))),
                        "ActiveSkill": 1, "CastTime": 1000, "AllowedActiveSkillTypes": [], "ExcludedActiveSkillTypes": []})
    out = {"Stats": [{"Id": s} for s in ("need", "chance", "other", "base_skill_effect_duration")],
           "ActiveSkillType": [{"Id": "Strike"}, {"Id": cat.CONSUMES}],
           "ActiveSkills": [{"Id": "bell", "ActiveSkillTypes": [0]}, {"Id": "spell", "ActiveSkillTypes": [1]}],
           "GrantedEffects": effects, "GrantedEffectStatSets": sets,
           "GrantedEffectStatSetsPerLevel": [{"StatSet": 1, "GemLevel": 2, "AdditionalStats": [1, 2], "AdditionalStatsValues": [7, 8]}],
           "GrantedEffectsPerLevel": [{"GrantedEffect": 1, "Level": 2, "Cooldown": 500}],
           "GameConstants": [{"Id": k, "Value": v, "Divisor": 1} for k, v in GAME.items()],
           "KeywordPopups": [{"Id": k, "Definition": v} for k, v in POPUPS.items()]}
    return {**out, **change}


def test_the_snapshot_keeps_the_player_skills_of_the_vocabulary():
    snap = cat.build(tables(), VOCAB)
    assert set(snap["skills"]) == {"BellPlayer", *cat.INFUSED_SETS}
    bell = snap["skills"]["BellPlayer"]
    assert bell["cooldown_ms"] == {"2": 500} and bell["use_ms"] == 800 and bell["types"] == ["Strike"]
    assert cat.at_level(bell, 2) == {"need": 4, "chance": 8, "base_skill_effect_duration": 6000}
    assert cat.at_level(bell, 3) == {"need": 4, "chance": 1, "base_skill_effect_duration": 6000}
    # a support keeps every stat, so what the model does not read can be named
    assert cat.at_level(snap["supports"]["SupportXPlayer"], 1) == {"need": 6, "other": 40}
    assert snap["infused"]["CometPlayer"] == {"fire": {"part": 2, "how": "replaces"}}
    assert snap["rules"]["power"]["Unique"] == 20 and snap["rules"]["glory"]["interval_s"] == "0.5"


def test_the_snapshot_refuses_a_client_that_no_longer_says_so():
    with pytest.raises(ValueError, match="stat ids"):
        cat.build(tables(), (*VOCAB, "gone"))
    for name, old, new in (("Glory", "2 Glory per second", "Glory slowly"), ("Combo", "Strike", "Slam"), ("Darkness", "2% more", "2% increased")):
        popups = {**POPUPS, name: POPUPS[name].replace(old, new)}
        with pytest.raises(ValueError, match=name):
            cat.build(tables(KeywordPopups=[{"Id": k, "Definition": v} for k, v in popups.items()]), VOCAB)
    game = {**GAME, "BaseMaximumDarkness": 40}
    with pytest.raises(ValueError, match="Darkness maximum"):
        cat.build(tables(GameConstants=[{"Id": k, "Value": v, "Divisor": 1} for k, v in game.items()]), VOCAB)


def test_load_checks_the_pin():
    snap = cat.build(tables(), VOCAB)
    assert cat.load(snap, content_hash(snap)) is snap
    with pytest.raises(ValueError, match="stale"):
        cat.load(snap, "0" * 64)
