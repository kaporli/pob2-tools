"""Banners (#333): Glory per second, the placement cycle, the score over it and the coverage claims."""
from fractions import Fraction

import pytest

from pob2opt.combat import banners as bn
from pob2opt.combat.buffs import BuffSkill
from pob2opt.evaluation import banner_score, client_score as cs

OWN = {bn.REQUIRED: 100, bn.PER_ATTACK_HIT: 100, bn.UNIQUE_FINAL: -50, bn.BASE_DURATION: 9900}


def test_glory_per_hit_is_the_monster_power_with_the_generation_increases():
    raw = [("n", "glory_generation_+%_for_banners", 20), ("n", "glory_generation_+%", 5), ("n", bn.PER_SECOND, 2)]
    assert bn.banner(OWN, [], "Normal").per_hit == 1 and bn.banner(OWN, [], "Rare").per_hit == 5
    b = bn.banner(OWN, raw, "Unique")
    assert b.per_hit == Fraction(25, 2)  # 20 power, half of it from a unique, 25% increased
    assert b.per_second == Fraction(5, 2) and b.generation == 25
    assert bn.banner({**OWN, bn.PER_ATTACK_HIT: 50}, [("n", "glory_generation_+%", 1)], "Normal").per_hit == Fraction(51, 100)


def test_duration_expiry_and_a_lower_cost():
    b = bn.banner(OWN, [("n", "banner_duration_+%", 30), ("n", "skill_effect_duration_+%", 20), ("n", bn.ON_EXPIRY, 25)], "Normal")
    assert b.duration_ms == 14850 and b.recovered == 25
    half = bn.banner({**OWN, bn.REQUIRED_FINAL: -50}, [("n", bn.ON_EXPIRY, 25)], "Normal")
    assert half.required == 50 and half.recovered == Fraction(25, 2)
    assert bn.banner(OWN, [("n", bn.REQUIRED_INC, -25)], "Normal").required == 75
    assert bn.banner({**OWN, bn.REQUIRED: 33, bn.REQUIRED_FINAL: -50}, [], "Normal").required == 16  # cut, not rounded
    with pytest.raises(ValueError):
        bn.banner({bn.BASE_DURATION: 5000}, [], "Normal")


def test_a_monster_gives_glory_once_per_interval():
    b = bn.banner(OWN, [], "Normal")
    assert bn.glory_per_second(b, 1, 1) == 1  # one use a second: every hit counts
    assert bn.glory_per_second(b, 2, 1) == 2 and bn.glory_per_second(b, 10, 1) == 2
    assert bn.glory_per_second(b, 3, 1) == Fraction(3, 2)  # every second use
    assert bn.glory_per_second(b, 3, Fraction(1, 2)) == 1  # one more use on average until a hit
    assert bn.glory_per_second(b, 2, 1, bn.Scenario(enemies=4)) == 8
    assert bn.glory_per_second(b, 0, 1) == 0
    with pytest.raises(ValueError):
        bn.glory_per_second(b, 1, 1, bn.Scenario(enemies=-1))


def test_cycle_waits_for_glory_or_follows_at_once():
    b = bn.banner(OWN, [], "Normal")  # 9.9 s, 100 Glory
    slow = bn.cycle(b, Fraction(1, 2), Fraction(2), Fraction(1))
    assert slow["off_s"] == Fraction(401, 5) and slow["cycle_s"] == Fraction(1, 2) + Fraction(99, 10) + Fraction(401, 5)
    assert slow["uptime"] == Fraction(99, 10) / slow["cycle_s"]
    fast = bn.cycle(b, Fraction(1, 2), Fraction(20), Fraction(10))
    assert fast["off_s"] == 0 and fast["uptime"] == fast["attacking"] == Fraction(99, 104)  # placed when the last one ended
    often = bn.cycle(b, Fraction(1, 2), Fraction(20), Fraction(10), 20)
    assert (often["cycle_s"], often["uptime"], often["attacking"]) == (20, Fraction(99, 200), Fraction(39, 40))
    with pytest.raises(ValueError, match="allow one every"):
        bn.cycle(b, Fraction(1, 2), Fraction(2), Fraction(1), 20)
    assert bn.cycle(b, Fraction(1, 2), Fraction(0), Fraction(0)) is None


def test_more_glory_never_lowers_the_score():
    b = bn.banner(OWN, [], "Normal")
    shares = [bn.cycle(b, Fraction(1, 2), Fraction(g, 10), Fraction(g, 10)) for g in range(1, 400, 3)]
    dps = [2 * c["uptime"] + (c["attacking"] - c["uptime"]) for c in shares]
    assert dps == sorted(dps)


class Replay:
    class _timed:
        @staticmethod
        def timing_row(skill, level):
            return {"cast_us": 500000} if skill == "WarBannerPlayer" else None

    @staticmethod
    def skill_tags(skill):
        return {"Attack"} if skill == "Strike" else set()


class Scorer:
    replay = Replay()

    def __init__(self, raw=(), gain=2):
        self.gain = gain
        level = {"constants": {k: v for k, v in OWN.items() if k != bn.BASE_DURATION}, "levels": {"1": {bn.BASE_DURATION: 9900}}}
        self.buffs = {"skills": {"WarBannerPlayer": {"types": ["Banner"], "sets": [level]}, "Haste": {"types": ["Aura"], "sets": []}},
                      "supports": {}}
        self.raw = list(raw)

    def _buff_raw(self, build):
        return self.raw

    def _score_one(self, build, enemy):
        rate = Fraction(self.gain) if build.buffs else Fraction(1)
        return cs.Score("scored", (), True, 100 * rate, Fraction(100), None, rate, 100, None, Fraction(1), cs.THRESHOLD)


def build(skill="Strike", **kw):
    return cs.Build("Witch", 50, skill, 1, (), (), (), None, **kw)


def test_score_weights_the_two_scores_by_the_cycle():
    war = BuffSkill("WarBannerPlayer", 1)
    r = banner_score.score_banner(Scorer(), build(), None, war)
    out = bn.cycle(bn.banner(OWN, [], "Normal"), Fraction(1, 2), Fraction(2), Fraction(1))
    assert r.status == "scored" and (r.dps_with, r.dps_without) == (200, 100) and r.uptime == out["uptime"]
    assert r.dps == 200 * out["uptime"] + 100 * (out["attacking"] - out["uptime"])
    more = banner_score.score_banner(Scorer([("n", bn.GENERATION[1], 50)]), build(), None, war)
    assert more.uptime > r.uptime and more.dps > r.dps and more.digest != r.digest
    assert banner_score.score_banner(Scorer([("n", bn.PER_SECOND, 5)]), build("Bolt"), None, war).status == "scored"
    none = banner_score.score_banner(Scorer(), build("Bolt"), None, war)
    assert none.dps == none.dps_without and none.uptime == 0 and "no Glory" in none.report["not_placed"]


def test_a_banner_that_gives_no_dps_is_placed_only_at_a_declared_rate():
    war, glory = BuffSkill("WarBannerPlayer", 1), [("n", bn.PER_SECOND, 50)]
    for gain in (1, Fraction(101, 100)):  # nothing, or less than the time of placing costs
        r = banner_score.score_banner(Scorer(glory, gain), build(), None, war)
        assert r.dps == r.dps_without == 100 and r.uptime == 0 and r.report["placed"] is False
    r = banner_score.score_banner(Scorer(glory, 1), build(), None, war, bn.Scenario(every_s=20))
    assert r.dps == Fraction(975, 10) and r.uptime == Fraction(99, 200) and r.report["placed"]
    assert banner_score.score_banner(Scorer(), build("Bolt"), None, war, bn.Scenario(every_s=20)).status == "refused"


def test_score_refuses_what_it_cannot_place():
    war = BuffSkill("WarBannerPlayer", 1)
    for b, banner in ((build(), BuffSkill("Haste", 1)), (build(), BuffSkill("WarBannerPlayer", 1, uptime=0.5)), (build(buffs=(war,)), war)):
        assert banner_score.score_banner(Scorer(), b, None, banner).status == "refused"
    none = Scorer()
    none.buffs = None
    assert banner_score.score_banner(none, build(), None, war).status == "refused"


def test_claims_are_partial_for_mods_and_own_numbers_only_for_the_skill():
    mods, supports, skills = bn.claims()
    assert "banner_duration_+%" in mods and all(st == "partial" and why for st, _, why in [*mods.values(), *supports.values()])
    assert set(skills) == {"WarBannerPlayer"}
