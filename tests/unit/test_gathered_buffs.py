"""Buffs that grow while they are held (#351, opt-in): Sigil of Power, Rite of Restoration and Virtuous Barrier. Synthetic client data
(`test_held_buffs`); the numbers in the comments are worked out by hand."""
import random
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
from test_client_score import bare  # noqa: E402
from test_held_buffs import attack, attack_scorer, held, spell, spell_scorer  # noqa: E402

from pob2opt.combat import gathered_buffs as gb, held_buffs as hb  # noqa: E402
from pob2opt.evaluation import held_buffs_score as hbs  # noqa: E402



@pytest.fixture(autouse=True)
def spent(monkeypatch):
    """Gives the synthetic skill a Mana cost: `spent.rate` times the maximum Mana a second."""
    class Spent:
        rate = F(1)
    real = hbs._Model._event
    monkeypatch.setattr(hbs._Model, "_event", lambda m, name: real(m, name) if name != "mana" or Spent.rate is None else (
        (hb.Event(period_s=1 / F(Spent.rate)), "") if Spent.rate else (None, "the skill spends no Mana")))
    return Spent


def buff_of(got, name):
    return next(b for b in got.buffs if b["buff"] == name)


def stats(*pairs):
    return hb.Scenario(stats=tuple(("t", s, v) for s, v in pairs))


# ---------------------------------------------------------------- the rules

def test_stages_come_one_by_one_and_stay():
    assert gb.stage_shares(F(10), F(1), 4) == [(0, F(1, 10)), (1, F(1, 10)), (2, F(1, 10)), (3, F(1, 10)), (4, F(6, 10))]
    assert gb.stage_shares(F(10), F(4), 4) == [(0, F(4, 10)), (1, F(4, 10)), (2, F(2, 10))]
    assert gb.stage_shares(F(10), F(20), 4) == gb.stage_shares(F(10), None, 4) == gb.stage_shares(F(10), F(1), 0) == [(0, 1)]
    assert gb.stage_shares(F(0), F(1), 4) == []
    with pytest.raises(ValueError):
        gb.stage_shares(F(10), F(0), 4)
    last = 0
    for lasts in range(1, 30):
        mean = gb.mean_stages(gb.stage_shares(F(lasts), F(3, 2), 4))
        assert mean >= last and sum(p for _, p in gb.stage_shares(F(lasts), F(3, 2), 4)) == 1
        last = mean


@pytest.mark.parametrize("most,every,hits", [(3, 1.5, 0.5), (3, 1.5, 2.0), (2, 2.0, 0.1), (4, 1.0, 0.9)])
def test_the_motes_match_a_simulation(most, every, hits):
    rng, held_, t, seen = random.Random(7), [0, 0, 0], 0.0, 0.0
    for _ in range(300_000):
        step = rng.expovariate(1 / every + hits)
        t, seen = t + step, seen + sum(held_) * step
        if rng.random() < (1 / every) / (1 / every + hits):
            i = rng.randrange(3)
            held_[i] = min(held_[i] + 1, most)
        elif sum(held_):
            held_[rng.choices(range(3), held_)[0]] -= 1
    got = gb.mean_motes((most,) * 3, F(str(every)), F(str(hits)))
    assert got[0] == got[1] == got[2] and float(got[0]) == pytest.approx(seen / t / 3, rel=0.03)


def test_motes_with_a_maximum_of_their_own_match_a_simulation():
    most, every, hits, rng = (5, 1, 3), 1.5, 0.8, random.Random(3)
    held_, t, seen = [0, 0, 0], 0.0, [0.0] * 3
    for _ in range(300_000):
        step = rng.expovariate(1 / every + hits)
        t, seen = t + step, [x + n * step for x, n in zip(seen, held_)]
        if rng.random() < (1 / every) / (1 / every + hits):
            i = rng.randrange(3)
            held_[i] = min(held_[i] + 1, most[i])
        elif sum(held_):
            held_[rng.choices(range(3), held_)[0]] -= 1
    for x, y in zip(gb.mean_motes(most, F(str(every)), F(str(hits))), seen):
        assert float(x) == pytest.approx(y / t, rel=0.04)


def test_the_edges_of_the_motes():
    red = lambda *a: gb.mean_motes((a[0],) * 3, *a[1:])[0]  # noqa: E731
    assert red(3, F(1), F(0)) == 3 and red(0, F(1), F(1)) == 0 and gb.mean_motes((2, 0, 1), F(1), F(0)) == (2, 0, 1)
    assert red(1, F(1), F(1000)) < F(1, 100) and red(21, F(1), F(1, 10 ** 9)) > 20
    assert red(3, F(1), F(1)) > red(3, F(2), F(1)) > red(3, F(2), F(2)) and red(4, F(1), F(1)) > red(3, F(1), F(1))
    for bad in ((3, F(0), F(1)), (gb.MOTES_MOST + 1, F(1), F(1))):
        with pytest.raises(ValueError):
            red(*bad)


def test_the_most_motes_count_the_attributes_of_the_gems():
    """The skill's text: the number of skills that require the attribute, a skill with one attribute twice."""
    assert gb.most_motes(3, []) == (3, 3, 3) and gb.most_motes(0, [(100, 0, 0)]) == gb.most_motes(-2, []) == (0, 0, 0)
    assert gb.most_motes(3, [(100, 0, 0), (100, 0, 0), (0, 50, 50)]) == (7, 4, 4)
    assert gb.most_motes(3, [(25, 0, 75)]) == (4, 3, 5) and gb.most_motes(3, [(25, 0, 75)] * 2) == (4, 3, 6)  # rounded once, over all gems


def test_a_support_takes_stages_off_and_gives_the_first_ones():
    assert gb.stage_shares(F(10), F(1), 3, 1) == [(1, F(2, 10)), (2, F(1, 10)), (3, F(7, 10))]  # the first Stage gained is the one it had
    assert gb.stage_shares(F(10), None, 3, 1) == [(1, 1)] and gb.stage_shares(F(10), F(1), 1, 4) == [(1, 1)]


# ---------------------------------------------------------------- the score, by hand

def test_the_sigil_is_more_spell_damage_per_stage(spent):
    """A Stage takes half the Mana, but no less than a second: 1 s each at one full Mana a second. 10 s, then 1 s to make the next one."""
    s = spell_scorer()
    base, got = held(s, spell()), held(s, spell(gb.SIGIL))
    b = buff_of(got, gb.SIGIL)
    assert (b["stage_every_s"], b["mean_stages"], b["uptime"], got.using_share) == (1, 3, 1, F(1, 10))
    # the synthetic hit is all Spell damage: 14% more for each Stage, 0 to 4
    want = float(base.dps) * (0.1 * (1 + 1.14 + 1.28 + 1.42) + 0.6 * 1.56) * 0.9
    assert float(got.dps) == pytest.approx(want, rel=0.02)  # the hit rounds its ranges
    spent.rate = F(1, 8)
    slow = buff_of(held(s, spell(gb.SIGIL)), gb.SIGIL)
    assert slow["stage_every_s"] == 4 and slow["mean_stages"] == F(4 + 2 * 2, 10)
    spent.rate, probe = None, {}  # the skill's own cost
    s._score(spell(), bare(), probe)
    per_stage = F(int(probe["totals"]["Mana"]), 2) / (probe["bound"].amount * probe["rate"])
    assert buff_of(held(s, spell(gb.SIGIL)), gb.SIGIL)["stage_every_s"] == max(per_stage, 1)


def test_more_mana_and_cheaper_skills_slow_the_stages(spent):
    """The client's rule: a Stage takes a share of the maximum Mana, spent. The report says so."""
    s, spent.rate = spell_scorer(), None
    longer = ("skill_effect_duration_+%", 800)
    plain = held(s, spell(gb.SIGIL), stats(longer))
    mana = held(s, spell(gb.SIGIL, extra_defence_rows=(hb.row("c", "", "Mana", "INC", 50),)), stats(longer))
    cheap = held(s, spell(gb.SIGIL), stats(longer, ("base_mana_cost_-%", 50)))
    for got in (mana, cheap):
        assert got.dps < plain.dps and buff_of(got, gb.SIGIL)["stage_every_s"] > buff_of(plain, gb.SIGIL)["stage_every_s"]
        assert "slow its Stages" in buff_of(got, gb.SIGIL)["note"]


def test_a_sigil_that_gives_too_little_is_not_made(spent):
    s = spell_scorer()
    base = held(s, spell()).dps
    spent.rate = F(1, 18)
    got = held(s, spell(gb.SIGIL))  # one Stage after 9 s: 14% more for a tenth of the time, for a tenth of the time
    assert got.dps == base and buff_of(got, gb.SIGIL)["left_out"] == "using it lowers the damage per second"
    spent.rate = 0
    none = held(s, spell(gb.SIGIL))
    assert none.dps == base and "left_out" in buff_of(none, gb.SIGIL)
    spent.rate = 1
    ended = held(s, spell(gb.SIGIL), stats(("skill_effect_duration_+%", -100)))
    assert ended.dps == base and buff_of(ended, gb.SIGIL)["left_out"] == "it gathers no Stage"
    a = attack_scorer()
    strike = held(a, attack(gb.SIGIL))
    assert strike.dps == held(a, attack()).dps and "not a Spell" in buff_of(strike, gb.SIGIL)["left_out"]


@pytest.mark.parametrize("stat", ["skill_effect_duration_+%", "base_cast_speed_+%", "base_cooldown_speed_+%", "buff_effect_on_self_+%"])
def test_more_of_a_helpful_stat_never_lowers_the_sigils_score(stat, spent):
    s, last, spent.rate = spell_scorer(), 0, F(1, 3)
    for v in (0, 5, 10, 20, 50, 100, 200):
        got = held(s, spell(gb.SIGIL), stats((stat, v))).dps
        assert got >= last * F(9999, 10000), v
        last = got


def test_the_rite_costs_damage_and_raises_the_survival():
    s = spell_scorer()
    lasts = held(s, spell()).survival
    for share in (0.5, 1.05, 30):  # the build survives without it, survives with it, dies with it
        enemy = replace(bare(), window_s=lasts["time_to_death"] * share)
        without, got = held(s, spell(), enemy=enemy), held(s, spell(gb.RITE), None, enemy)
        b = buff_of(got, gb.RITE)
        assert "left_out" not in b and got.dps == without.dps * F(9, 10)  # 1 s of every 10
        assert b["mean_stages"] == 3 and b["more_defences"] == 42 and b["life_per_s"] == 3 * F(1300, 60)
        assert got.survival["ehp"] >= without.survival["ehp"] and got.survival["survives"] >= without.survival["survives"]


@pytest.mark.parametrize("window", [1.02, 1.05, 1.4])
def test_more_life_never_lowers_a_score_with_the_rite(window):
    s = spell_scorer()
    enemy = replace(bare(), window_s=held(s, spell()).survival["time_to_death"] * window)
    last = None
    for v in (0, 5, 10, 20, 40, 80, 200):
        got = held(s, spell(gb.RITE, extra_defence_rows=(hb.row("c", "", "Life", "BASE", v),) if v else ()), None, enemy)
        now = got.dps, got.survival["ehp"], got.survival["survives"]
        assert last is None or all(x >= y for x, y in zip(now, last)), (v, last, now)
        last = now


def test_the_two_sigils_share_one_limit(spent):
    """Sigil of Power stands when it raises the damage, else the Rite. Never both."""
    s = spell_scorer()
    both, sigil, rite = held(s, spell(gb.SIGIL, gb.RITE)), held(s, spell(gb.SIGIL)), held(s, spell(gb.RITE))
    assert both.dps == sigil.dps and both.survival == sigil.survival and "shares its Limit" in buff_of(both, gb.RITE)["left_out"]
    assert held(s, spell(gb.RITE, gb.SIGIL)).dps == both.dps
    spent.rate = F(1, 18)  # too few Stages to pay for the use of Sigil of Power
    both, rite = held(s, spell(gb.SIGIL, gb.RITE)), held(s, spell(gb.RITE))
    assert "left_out" in buff_of(both, gb.SIGIL) and "left_out" not in buff_of(both, gb.RITE)
    assert both.dps == rite.dps and both.survival == rite.survival


def nadir(s, **stats_):
    s.held_buffs["sigil_supports"]["SupportNadirPlayer"] = {"allowed": ["GainsStages"], "excluded": [], "levels": {"1": {
        gb.FEWER_STAGES: 1, gb.LEAST_STAGES: 1, **stats_}}}
    for e in gb.PLACED:
        s.held_buffs["skills"][e]["types"] = ["GainsStages"]


def with_supports(effect, *supports):
    b = spell(effect)
    return replace(b, buffs=tuple(replace(x, supports=supports) for x in b.buffs))


@pytest.mark.parametrize("effect", gb.PLACED)
def test_the_supports_of_a_sigil(effect):
    s = spell_scorer()
    nadir(s, **{"skill_effect_duration_+%": 100, "unread_stat": 5})
    b = buff_of(held(s, with_supports(effect, ("SupportNadirPlayer", 1))), effect)
    assert b["maximum_stages"] == 3 and b["duration_s"] == 20 and b["mean_stages"] == F(2 * 1 + 2 + 17 * 3, 20)
    assert b["not_covered_yet"] == ["SupportNadirPlayer: unread_stat"] and "not_covered_yet" not in buff_of(held(s, spell(effect)), effect)
    got = held(s, with_supports(effect, ("SupportNadirPlayer", 1)))
    assert {("SupportNadirPlayer", x) for x in (gb.FEWER_STAGES, gb.LEAST_STAGES, "skill_effect_duration_+%")} <= set(got.skill_stats)
    s.held_buffs["skills"][effect]["levels"]["20"]["stats"][gb.STAGES] = 1
    assert buff_of(held(s, with_supports(effect, ("SupportNadirPlayer", 1))), effect)["maximum_stages"] == 1  # never none


@pytest.mark.parametrize("supports,why", [((("NoSuchSupport", 1),), "not a support of the client"), ((("SupportNadirPlayer", 9),), "no level 9"),
                                          ((("SupportNadirPlayer", 1), ("SupportNadirPlayer", 1)), "twice"),
                                          ((("SupportInnervatePlayer", 1),), "not possible in the game")])
@pytest.mark.parametrize("effect", gb.PLACED)
def test_a_support_a_sigil_cannot_have_is_refused(effect, supports, why):
    s = spell_scorer()
    nadir(s)
    s.held_buffs["sigil_supports"]["SupportInnervatePlayer"]["allowed"] = ["Attack"]
    got = s.score_held_buffs(with_supports(effect, *supports), bare())
    assert got.status == "refused" and why in got.reasons[0]


def test_a_sigil_counts_for_the_share_of_time_it_stands(spent):
    """10 s of every 20: half the time without it."""
    s = spell_scorer()
    s.held_buffs["skills"][gb.SIGIL]["levels"]["20"]["cooldown_ms"] = 20000
    base, got = held(s, spell()), held(s, spell(gb.SIGIL))
    assert buff_of(got, gb.SIGIL)["uptime"] == F(1, 2) and got.using_share == F(1, 20)
    want = float(base.dps) * (0.5 + 0.5 * (0.1 * (1 + 1.14 + 1.28 + 1.42) + 0.6 * 1.56)) * 0.95
    assert float(got.dps) == pytest.approx(want, rel=0.02)


def test_the_rite_reads_its_own_time_between_stages():
    s = spell_scorer()
    s.held_buffs["skills"][gb.RITE]["levels"]["20"]["stats"]["circle_of_power_minimum_time_between_stage_increases_ms"] = 2000
    assert buff_of(held(s, spell(gb.RITE)), gb.RITE)["stage_every_s"] == 2


def test_the_barrier_raises_the_defences_by_its_mean_motes():
    s = spell_scorer()
    b = spell(gb.BARRIER)
    none = held(s, b)
    assert "left_out" in buff_of(none, gb.BARRIER) and none.survival == held(s, spell()).survival
    got = held(s, b, hb.Scenario(stats=(("t", gb.MOTES, 3),)))
    r = buff_of(got, gb.BARRIER)
    mean = r["mean_motes"]["strength"]
    assert 0 < mean < 3 and set(r["mean_motes"].values()) == {mean} and r["maximum_motes"] == dict(strength=3, dexterity=3, intelligence=3) and r["increased_Life"] == hb.scaled(mean * 2, 1) and r["increased_Armour"] == r["increased_Evasion"] == r["increased_EnergyShield"] == hb.scaled(mean * 5, 1)
    assert ("t", gb.MOTES, 3) in got.consumed and got.dps == none.dps
    more = held(s, b, hb.Scenario(stats=(("t", gb.MOTES, 6),)))
    assert buff_of(more, gb.BARRIER)["mean_motes"]["strength"] > mean and more.survival["ehp"] >= got.survival["ehp"] > none.survival["ehp"]


SLOW = replace(bare(), hit=replace(bare().hit, hit_rate=0.1), window_s=1000)  # hits so rare that the build holds most of its Motes


def test_the_gems_of_the_build_set_the_most_motes():
    s, three = spell_scorer(), ("t", gb.MOTES, 3)
    run = lambda *gems, build=spell(gb.BARRIER): held(s, build, hb.Scenario(stats=(three,), skill_gems=gems), SLOW)  # noqa: E731
    base, red, green = run(), run("AttritionPlayer"), run("MalicePlayer")
    most = lambda got: tuple(buff_of(got, gb.BARRIER)["maximum_motes"].values())  # noqa: E731
    assert (most(base), most(red), most(green)) == ((3, 3, 3), (5, 3, 3), (3, 5, 3))
    assert red.survival["ehp"] > base.survival["ehp"] and red.survival["life"] > base.survival["life"] and buff_of(green, gb.BARRIER)["increased_Armour"] > buff_of(base, gb.BARRIER)["increased_Armour"]
    own = run(build=spell(gb.BARRIER, "ArchmagePlayer"))  # a buff of the build is one of its gems, named once more or not
    assert most(own) == most(run("ArchmagePlayer", build=spell(gb.BARRIER, "ArchmagePlayer"))) == (3, 3, 5)
    refused = s.score_held_buffs(spell(gb.BARRIER), bare(), hb.Scenario(stats=(three,), skill_gems=("Nope",)))
    assert refused.status == "refused" and "not a skill gem" in refused.reasons[0]


def test_an_evaded_hit_takes_no_mote_and_the_effect_on_you_scales_the_barrier():
    s = spell_scorer()
    base = buff_of(held(s, spell(gb.BARRIER), stats((gb.MOTES, 3)), SLOW), gb.BARRIER)
    evasive = spell(gb.BARRIER, extra_defence_rows=(hb.row("c", "", "Evasion", "BASE", 20000),))
    assert buff_of(held(s, evasive, stats((gb.MOTES, 3)), SLOW), gb.BARRIER)["mean_motes"]["strength"] > base["mean_motes"]["strength"]
    plain, more = (held(s, spell(gb.BARRIER), stats((gb.MOTES, 3), ("buff_effect_on_self_+%", x)), SLOW) for x in (0, 100))
    b = buff_of(more, gb.BARRIER)
    assert b["mean_motes"] == base["mean_motes"] and b["increased_Life"] == hb.scaled(base["mean_motes"]["strength"] * 2, 2) > base["increased_Life"]
    assert more.survival["ehp"] > plain.survival["ehp"]


@pytest.mark.parametrize("effect", list(gb.SKILL_READ))
def test_every_claimed_stat_moves_the_score(effect, spent):
    """The dps or the survival of the score, not what the buff reports of itself."""
    claimed = {st for st, c in gb.skill_claims("r")[effect].items() if c[0] != "missing"}
    assert claimed == set(gb.SKILL_READ[effect])
    s = spell_scorer()
    s.held_buffs["skills"][effect]["levels"]["20"]["cooldown_ms"] = 0
    row = s.held_buffs["skills"][effect]["levels"]["20"]["stats"]
    spent.rate = F(1, 2) if effect == gb.SIGIL else 1
    build = spell(effect, extra_defence_rows=tuple(hb.row("c", "", n, "BASE", v) for n, v in (("EnergyShield", 2000), ("Evasion", 4000), ("Armour", 4000), ("Life", 2000))))
    enemy = bare()
    enemy = replace(enemy, window_s=1000)

    def seen():
        got = held(s, build, stats((gb.MOTES, 6)), enemy)
        return got.dps, got.survival
    before = seen()
    for st in gb.SKILL_READ[effect]:
        kept, row[st] = row[st], row[st] * 3
        assert seen() != before, st
        row[st] = kept


@pytest.mark.parametrize("effect", gb.PLACED)
def test_a_sigil_is_no_skill_of_the_buff_layer(effect):
    s = spell_scorer()
    s.buffs = {**s.buffs, "skills": {k: v for k, v in s.buffs["skills"].items() if k not in gb.PLACED}}
    got = held(s, spell(effect))
    assert got.community.dps == held(s, spell()).community.dps and buff_of(got, effect)["mean_stages"] == 3
    twice = s.score_held_buffs(spell(effect, effect), bare())
    assert twice.status == "refused" and "twice" in twice.reasons[0]
