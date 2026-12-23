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
    assert float(gb.mean_motes(most, F(str(every)), F(str(hits)))) == pytest.approx(seen / t / 3, rel=0.03)


def test_the_edges_of_the_motes():
    assert gb.mean_motes(3, F(1), F(0)) == 3 and gb.mean_motes(0, F(1), F(1)) == 0 and gb.mean_motes(-2, F(1), F(1)) == 0
    assert gb.mean_motes(1, F(1), F(1000)) < F(1, 100)
    assert gb.mean_motes(3, F(1), F(1)) > gb.mean_motes(3, F(2), F(1)) > gb.mean_motes(3, F(2), F(2)) and gb.mean_motes(4, F(1), F(1)) > gb.mean_motes(3, F(1), F(1))
    for bad in ((3, F(0), F(1)), (gb.MOTES_MOST + 1, F(1), F(1))):
        with pytest.raises(ValueError):
            gb.mean_motes(*bad)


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


def test_the_rite_is_made_only_when_the_build_dies_without_it():
    s = spell_scorer()
    weak, strong = bare(), bare()
    lasts = held(s, spell(), enemy=weak).survival
    weak = replace(weak, window_s=lasts["time_to_death"] * 1.05)
    strong = replace(strong, window_s=lasts["time_to_death"] * 0.5)
    without, got = held(s, spell(), enemy=weak), held(s, spell(gb.RITE), None, weak)
    b = buff_of(got, gb.RITE)
    assert not without.survival["survives"] and "left_out" not in b and got.dps == without.dps * F(9, 10)  # 1 s of every 10
    assert b["mean_stages"] == 3 and b["more_defences"] == 42 and b["life_per_s"] == 3 * F(1300, 60)
    assert got.survival["survives"]
    safe = held(s, spell(gb.RITE), None, strong)
    assert "survives without it" in buff_of(safe, gb.RITE)["left_out"] and safe.dps == without.dps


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
    mean = r["mean_motes_per_type"]
    assert 0 < mean < 3 and r["increased_Life"] == hb.scaled(mean * 2, 1) and r["increased_Armour"] == r["increased_Evasion"] == r["increased_EnergyShield"] == hb.scaled(mean * 5, 1)
    assert ("t", gb.MOTES, 3) in got.consumed and got.dps == none.dps
    more = held(s, b, hb.Scenario(stats=(("t", gb.MOTES, 6),)))
    assert buff_of(more, gb.BARRIER)["mean_motes_per_type"] > mean and more.survival["ehp"] >= got.survival["ehp"] > none.survival["ehp"]


@pytest.mark.parametrize("effect", list(gb.SKILL_READ))
def test_every_claimed_stat_moves_the_score(effect, spent):
    claimed = {st for st, c in gb.skill_claims("r")[effect].items() if c[0] != "missing"}
    assert claimed == set(gb.SKILL_READ[effect])
    s = spell_scorer()
    s.held_buffs["skills"][effect]["levels"]["20"]["cooldown_ms"] = 0
    row = s.held_buffs["skills"][effect]["levels"]["20"]["stats"]
    enemy = bare()
    enemy = replace(enemy, window_s=held(s, spell(), enemy=enemy).survival["time_to_death"] * 20)
    spent.rate = F(1, 2) if effect == gb.SIGIL else 1
    scenario = stats((gb.MOTES, 6), ("base_evasion_rating", 4000), ("base_physical_damage_reduction_rating", 4000))

    def seen():
        got = held(s, spell(effect), scenario, enemy)
        return got.dps, {k: v for k, v in buff_of(got, effect).items()}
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
