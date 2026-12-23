"""Glory, Combo, Infusions and Darkness (#375, opt-in). The model is checked by hand and against simulations, the snapshot on synthetic
tables. The client run is scripts/check_resources.py, its evidence docs/evidence/RESOURCES/README.md."""
import hashlib
import random
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts")]
from pob2opt.catalog import no_damage, resources as cat  # noqa: E402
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


def income(amount, every, clock="wall"):
    return res.Income("s", F(amount), F(every), clock)


def rate(required, incomes, use_s, **kw):
    return res.glory_uses(required, incomes, use_s, **{**IDLE, **kw})["uses_per_s"]


NOW = 1e-6  # a use that takes no time to speak of


def test_a_kept_use_leaves_all_of_its_glory():
    # the mean of the Glory kept would lose what the next gain adds above the maximum
    assert [rate(40, [income(40, 10)], NOW, keep=k) for k in (0.3, 0.5, 0.9)] == pytest.approx([1 / 7, 0.2, 1.0], rel=1e-3)
    assert rate(40, [income(10, 1)], NOW, keep=0.9) == pytest.approx(2.5, rel=1e-3)


def test_glory_builds_while_the_main_skill_is_used():
    # 20 Glory every 5 s of main skill time, 40 needed, 1 s to use it: 10 s of building and 1 s of use
    assert rate(40, [income(20, 5, "main")], 1, idle_loss_per_s=0) == pytest.approx(1 / 11)
    assert rate(40, [income(20, 5)], 1, idle_loss_per_s=0) > 1 / 11  # another source runs on during the use


def test_glory_above_the_maximum_is_lost_unless_the_skill_stores_double():
    single, double = (rate(30, [income(20, 5)], NOW, maximum=m, idle_loss_per_s=0) for m in (30, 60))
    assert single == pytest.approx(1 / 10, rel=0.01) and double == pytest.approx(1 / 7.5, rel=0.01)


def test_glory_is_lost_after_the_idle_time():
    assert rate(40, [income(20, 20)], NOW) < rate(40, [income(20, 20)], NOW, idle_loss_per_s=0)


def test_what_keeps_the_glory_from_coming():
    assert rate(20, [income(10, 1)], NOW, active_s=10, idle_loss_per_s=0) == pytest.approx(1 / 12, rel=1e-3)  # none gained for 10 s
    assert rate(20, [income(10, 1)], NOW, active_s=10, gain_while_active=True) == pytest.approx(1 / 2, rel=1e-3)
    assert rate(10, [income(10, 0.01)], NOW, every_s=4) == pytest.approx(1 / 4, rel=0.01)
    assert rate(40, [], 1) == 0 and rate(40, [], 1, keep=1) == 1


def test_the_expiry_refund_shortens_the_wait():
    slow, fast = (rate(100, [income(10, 1)], 1, active_s=5, every_s=6, gain_while_active=True, expiry_refund=x) for x in (0, 30))
    assert fast > slow


def test_a_use_needs_time():
    for use_s in (0, -1, float("inf")):
        with pytest.raises(ValueError, match="above 0"):
            rate(40, [income(10, 1)], use_s, keep=1)
    with pytest.raises(ValueError, match="above 0"):
        res.check(res.Scenario("glory", res.Use("X", 1, use_s=0)))


def simulate_glory(required, incomes, use_s, maximum=None, keep=0.0, retain=0.0, active_s=0.0, end=60000.0):
    """Every source gives at random moments; a "main" one stands still during a use."""
    rng = random.Random(4)
    top, held, t, n, busy, blocked, last = maximum or required, 0.0, 0.0, 0, 0.0, 0.0, 0.0
    due = [rng.expovariate(1 / float(i.every_s)) for i in incomes]
    while t < end:
        if held >= required - 1e-9 and t >= busy:
            n += 1
            if rng.random() >= keep:
                held -= required * (0.6 if rng.random() < retain else 1.0)
            busy = t + use_s
            blocked = busy + active_s if active_s else 0.0
            due = [d + use_s if i.clock == "main" else d for d, i in zip(due, incomes)]
        k = min(range(len(due)), key=due.__getitem__)
        to = min(due[k], busy if t < busy else float("inf"))
        held = max(0.0, held - 2 * max(0.0, to - max(t, last + 15)))
        t = to
        if to == due[k]:
            due[k] += rng.expovariate(1 / float(incomes[k].every_s))
            if t >= blocked:
                held, last = min(top, held + float(incomes[k].amount)), t
    return n / t


@pytest.mark.parametrize("required, incomes, use_s, kw", [
    (40, [income(10, 1)], 0.5, {"keep": 0.9}), (40, [income(10, 1, "main")], 0.5, {"keep": 0.5}),
    (100, [income(20, 2), income(5, 1)], 1, {"keep": 0.2, "retain": 0.5}), (40, [income(20, 5)], 0.5, {"maximum": 80, "keep": 0.3}),
    (50, [income(10, 1)], 1, {"active_s": 10}), (20, [income(5, 14)], 1, {})])
def test_the_uses_glory_pays_for_match_a_simulation(required, incomes, use_s, kw):
    assert rate(required, incomes, use_s, **kw) == pytest.approx(simulate_glory(required, incomes, use_s, **kw), rel=0.04)


def test_the_best_rate_makes_no_use_that_costs_more_than_it_gives():
    assert res.best_rate(lambda f: 10 - f, F(2)) == (0, 10)
    assert res.best_rate(lambda f: 10 + f, F(2)) == (2, 12)
    f, value = res.best_rate(lambda f: min(F(1), 4 * f) * 5 - f * f, F(2), [F(1, 4)])  # a buff that is up all the time from 1/4 on
    assert f == F(1, 4) and value == 5 - F(1, 16)
    assert res.best_rate(lambda f: f * (2 - f), F(3)) == (1, 1)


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
    def delay(*rows, counts=None):
        return res.combo_delay_ms(6000, [("x", *r) for r in rows], (), counts)[0]
    assert delay() == 6000
    assert delay((res.COMBO_FALLOFF, -60)) == 9600
    assert delay(("skill_effect_duration_+%", 25)) == 7500
    assert delay(("skill_effect_duration_+%", 25), (res.COMBO_FALLOFF, 25)) == 6000
    assert delay(("support_more_duration_skill_effect_duration_+%_final", 50), ("skill_effect_duration_+%", 20)) == 10800
    assert delay(("skill_effect_duration_per_100_int", 500), counts={"intelligence": 250}) == 7000
    assert delay(("skill_effect_duration_+%", 25), ("fixed_skill_effect_duration", 1)) == 6000
    assert res.combo_gain(0, 0) == {1: 1}
    assert res.combo_gain(50, 1) == {2: F(1, 2), 3: F(1, 2)}
    assert res.combo_gain(150, 0) == {2: 1}


# ---------------------------------------------------------------- Infusions

def poisson(rate_per_s):
    return [(uptime.Stream(rate_per_s, "", None, None, "poisson"), 1.0, 1)] if rate_per_s else []


def simulate_infusions(own, verisium, use_s, duration, keep, uses=60000):
    """{types consumed: share of the uses}. own: {type: random gains per second}; at most 3 of each. Every Infusion ages alone."""
    rng = random.Random(3)
    rates = {**own, "verisium": verisium}
    held, seen, t = {k: [] for k in rates}, {}, 0.0
    due = {k: rng.expovariate(r) if r else float("inf") for k, r in rates.items()}
    for _ in range(uses):
        t += use_s
        for k in rates:
            while due[k] <= t:
                held[k] = [x for x in held[k] if x > due[k]]
                if len(held[k]) < 3:
                    held[k].append(due[k] + duration)
                due[k] += rng.expovariate(rates[k])
            held[k] = [x for x in held[k] if x > t]
        missing = [k for k in own if not held[k]]
        rng.shuffle(missing)
        served = missing[:len(held["verisium"])]
        takes = [k if held[k] else "verisium" for k in own if held[k] or k in served]
        found = tuple(sorted(k for k in own if held[k] or k in served))
        seen[found] = seen.get(found, 0) + 1
        for k in takes:
            if rng.random() >= keep:
                held[k].pop(0)
    return {k: n / uses for k, n in seen.items()}


@pytest.mark.parametrize("own, verisium, use_s, keep", [
    ({"fire": 0.2}, 0.0, 1.0, 0.0), ({"fire": 0.5}, 0.0, 1.0, 0.3), ({"fire": 0.2}, 0.2, 1.0, 0.0), ({"cold": 0.1, "fire": 0.3}, 0.5, 0.7, 0.2),
    ({"cold": 0.1, "fire": 0.4, "lightning": 0.05}, 0.6, 0.7, 0.25), ({"cold": 0, "fire": 0, "lightning": 0}, 1.0, 1.0, 0.0)])
def test_what_the_uses_consume_matches_a_simulation(own, verisium, use_s, keep):
    def chain(duration):
        return res.infusion_chain(dict.fromkeys(own, 3), 3, {t: poisson(r) for t, r in own.items()}, poisson(verisium), use_s, duration, keep)
    seen = simulate_infusions(own, verisium, use_s, 5000, keep)
    got = chain(5000)["uses"]  # with no expiry to speak of the chain is exact
    assert sum(got.values()) == pytest.approx(1)
    for found in {*got, *seen}:
        assert got.get(found, 0) == pytest.approx(seen.get(found, 0), abs=0.012), found
    # each Infusion ages at random (as the charges of combat.uptime do): a little low, never high
    short = simulate_infusions(own, verisium, use_s, 20, keep)
    for t, share in chain(20)["share"].items():
        assert -0.05 < share - sum(p for k, p in short.items() if t in k) < 0.012


def test_verisium_infusions_serve_every_type_the_skill_consumes():
    two, three = (res.infusion_chain(dict.fromkeys(kinds, 3), 3, {t: [] for t in kinds}, poisson(50), 1.0, 20, 0.0)
                  for kinds in (("cold", "fire"), res.TYPES))
    assert two["share"] == pytest.approx({"cold": 1, "fire": 1}, abs=1e-6)
    assert three["uses"][tuple(sorted(res.TYPES))] == pytest.approx(1, abs=1e-6)
    few = res.infusion_chain(dict.fromkeys(res.TYPES, 3), 3, {t: [] for t in res.TYPES}, poisson(0.5), 1.0, 20, 0.0)
    assert few["share"]["fire"] == pytest.approx(few["share"]["cold"]) and 0.1 < few["share"]["fire"] < 0.2  # a third of one every 2 s


def test_an_infusion_that_lasts_no_time_is_never_consumed():
    got = res.infusion_chain({"fire": 3}, 3, {"fire": poisson(5)}, poisson(5), 1.0, 0, 0.0)
    assert got["uses"] == {(): 1.0} and got["share"] == {"fire": 0.0}
    with pytest.raises(ValueError, match="above 0"):
        res.infusion_chain({"fire": 3}, 3, {"fire": []}, [], 0, 20, 0.0)


def test_more_infusions_than_uses_infuse_every_use():
    stream = uptime.Stream(5.0, "", 5.0, 1.0, "periodic")
    assert res.infusion_chain({"fire": 3}, 3, {"fire": [(stream, 1.0, 1)]}, [], 1.0, 20, 0.0)["share"]["fire"] == pytest.approx(1.0)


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


def test_darkness_spent_in_the_past_8_seconds():
    assert res.spent_recently(1, 10, 4) == ((20, 1), (20, 1))  # two Ambushes in the window
    assert res.spent_recently(3, 10, 4) == ((30, 1), (30, 1))  # capped
    assert res.spent_recently(1, 10, 16) == ((0, 0), (10, F(1, 2)))  # the next Ambush finds nothing spent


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

POPUPS = {k: f"[Row|{k}] text" for k in cat.POPUPS}  # stand-ins: only their digests matter
DIGESTS = {k: hashlib.sha256(f"{k} text".encode()).hexdigest() for k in POPUPS}
GAME = {"BaseMaximumInfusionCount": 3, "BaseInfusionDurationMs": 20000, "InfusionRemnantBaseDuration": 12000, "BaseMaximumDarkness": 30,
        "BaseDarknessDecayDelayMs": 30000, "BaseDarknessLossPerMinute": 300, "BaseMoreDamagePerDarkness": 2, "BaseDarknessFromRemnants": 3,
        "BaseComboStacksDecayDelayMs": 6000}
VOCAB = ("need", "chance")


def tables(**change):
    names = sorted(cat.INFUSED_SETS)
    sets = [{"Id": "Support", "ConstantStats": [0, 2], "ConstantStatsValues": [6, 40], "ImplicitStats": [], "IgnoredStats": []},
            {"Id": "Bell", "ConstantStats": [0, 2, 3], "ConstantStatsValues": [4, 9, 6000], "ImplicitStats": [1], "IgnoredStats": []}]
    effects = [{"Id": "SupportXPlayer", "IsSupport": True, "StatSet": 0, "AdditionalStatSets": [], "ActiveSkill": None, "CastTime": 0,
                "AllowedActiveSkillTypes": [0], "ExcludedActiveSkillTypes": []},
               {"Id": "BellPlayer", "IsSupport": False, "StatSet": 1, "AdditionalStatSets": [], "ActiveSkill": 0, "CastTime": 800,
                "AllowedActiveSkillTypes": [], "ExcludedActiveSkillTypes": []},
               {"Id": "MonsterBell", "IsSupport": False, "StatSet": 1, "AdditionalStatSets": [], "ActiveSkill": 0, "CastTime": 800,
                "AllowedActiveSkillTypes": [], "ExcludedActiveSkillTypes": []}]
    for name in names:
        first = len(sets)
        ids = [name + "Base"] + [set_id for set_id, _ in cat.INFUSED_SETS[name].values()]
        sets += [{"Id": i, "ConstantStats": [], "ConstantStatsValues": [], "ImplicitStats": [], "IgnoredStats": []} for i in ids]
        effects.append({"Id": name, "IsSupport": False, "StatSet": first, "AdditionalStatSets": list(range(first + 1, len(sets))),
                        "ActiveSkill": 1, "CastTime": 1000, "AllowedActiveSkillTypes": [], "ExcludedActiveSkillTypes": []})
    out = {"Stats": [{"Id": s} for s in ("need", "chance", "other", "base_skill_effect_duration", no_damage.FLAG)],
           "ActiveSkillType": [{"Id": "Strike"}, {"Id": cat.CONSUMES}],
           "ActiveSkills": [{"Id": "bell", "ActiveSkillTypes": [0]}, {"Id": "spell", "ActiveSkillTypes": [1]}],
           "GrantedEffects": effects, "GrantedEffectStatSets": sets,
           "GrantedEffectStatSetsPerLevel": [{"StatSet": 1, "GemLevel": 2, "AdditionalStats": [1, 2], "AdditionalStatsValues": [7, 8],
                                              "AdditionalFlags": []}],
           "GrantedEffectQualityStats": [{"GrantedEffect": 1, "Stats": [2], "AltStats": []}],
           "GrantedEffectsPerLevel": [{"GrantedEffect": 1, "Level": 2, "Cooldown": 500}],
           "GameConstants": [{"Id": k, "Value": v, "Divisor": 1} for k, v in GAME.items()],
           "KeywordPopups": [{"Id": k, "Definition": v} for k, v in POPUPS.items()]}
    return {**out, **change}


def test_the_snapshot_keeps_the_player_skills_of_the_vocabulary():
    snap = cat.build(tables(), VOCAB, digests=DIGESTS)
    assert set(snap["skills"]) == {"BellPlayer", *cat.INFUSED_SETS}
    bell = snap["skills"]["BellPlayer"]
    assert bell["cooldown_ms"] == {"2": 500} and bell["use_ms"] == 800 and bell["types"] == ["Strike"]
    assert cat.at_level(bell, 2) == {"need": 4, "chance": 8, "base_skill_effect_duration": 6000}
    assert cat.at_level(bell, 3) == {"need": 4, "chance": 1, "base_skill_effect_duration": 6000}
    longer = cat.build(tables(), ("chance",), ("other",), DIGESTS)  # "other" stands for a duration stat
    assert set(longer["supports"]) == {"SupportXPlayer"} and not cat.build(tables(), ("chance",), digests=DIGESTS)["supports"]
    # a support keeps every stat, so what the model does not read can be named
    assert cat.at_level(snap["supports"]["SupportXPlayer"], 1) == {"need": 6, "other": 40}
    assert snap["infused"]["CometPlayer"] == {"fire": {"part": 2, "how": "replaces"}}
    assert snap["rules"]["power"]["Unique"] == 20 and snap["rules"]["glory"]["interval_s"] == "0.5"


def test_the_snapshot_refuses_a_client_that_no_longer_says_so():
    with pytest.raises(ValueError, match="stat ids"):
        cat.build(tables(), (*VOCAB, "gone"))
    for name in POPUPS:
        with pytest.raises(ValueError, match=f"changed.*{name}"):
            cat.build(tables(KeywordPopups=[{"Id": k, "Definition": v + "!" * (k == name)} for k, v in POPUPS.items()]), VOCAB, digests=DIGESTS)
    with pytest.raises(ValueError, match="rows not in the client"):
        cat.build(tables(KeywordPopups=[]), VOCAB, digests=DIGESTS)
    game = {**GAME, "BaseMaximumDarkness": 40}
    with pytest.raises(ValueError, match="Darkness maximum"):
        cat.build(tables(GameConstants=[{"Id": k, "Value": v, "Divisor": 1} for k, v in game.items()]), VOCAB, digests=DIGESTS)


def test_the_sets_that_deal_no_damage_come_from_the_flag_and_what_a_later_set_ignores():
    def flags(change):
        t = tables()
        change(t)
        return cat.no_damage(t)
    assert flags(lambda t: None) == {}

    def first(t, ignored=(), effect="BallLightningPlayer"):
        e = next(e for e in t["GrantedEffects"] if e["Id"] == effect)
        t["GrantedEffectStatSets"][e["StatSet"]]["ImplicitStats"] = [4]
        t["GrantedEffectStatSets"][e["AdditionalStatSets"][0]]["IgnoredStats"] = list(ignored)
    assert flags(lambda t: first(t, [4])) == {"BallLightningPlayer": {"none": [1], "sets": 2}}
    assert flags(first) == {"BallLightningPlayer": {"none": [1, 2], "sets": 2}}  # the second set keeps the flag of the first
    # nowhere else in this client: a gem level, a quality or a support that has it is refused, not passed over
    for change in (lambda t: t["GrantedEffectStatSetsPerLevel"][0]["AdditionalFlags"].append(4),
                   lambda t: t["GrantedEffectStatSetsPerLevel"][0]["AdditionalStats"].append(4),
                   lambda t: t["GrantedEffectQualityStats"][0]["Stats"].append(4),
                   lambda t: t["GrantedEffectStatSets"][0]["ImplicitStats"].append(4)):
        with pytest.raises(ValueError, match="on a gem level, a quality or a support"):
            flags(change)


def test_the_hits_of_a_stat_set_per_use():
    disk, bell = {res.DISK_MS: 150}, {res.BELL_LIMIT: 10, res.BELL_MS: 300}
    assert res.set_hits("use", 0, {}) == 1
    assert res.set_hits("disk", 10, disk) == 66 and res.set_hits("disk", F(1, 10), disk) == 0
    assert res.set_hits("bell", 6, bell) == 0  # nobody hits the Bell unless the scenario says so
    assert res.set_hits("bell", 6, bell, None, 1) == 6 and res.set_hits("bell", 6, bell, 4, 1) == 4  # a new Bell replaces the last
    assert res.set_hits("bell", 6, bell, None, 100) == 10 and res.set_hits("bell", F(3, 2), bell, None, 100) == 5  # the limit, the cooldown


def test_load_checks_the_pin():
    snap = cat.build(tables(), VOCAB, digests=DIGESTS)
    assert cat.load(snap, content_hash(snap)) is snap
    with pytest.raises(ValueError, match="stale"):
        cat.load(snap, "0" * 64)
