"""Banners (#333): the duration, the placement cycle on the Glory of the resources model, the score over it and the coverage claims."""
from fractions import Fraction

import pytest

from pob2opt.combat import banners as bn
from pob2opt.combat.buffs import BuffSkill
from pob2opt.evaluation import banner_score, client_score as cs

OWN = {bn.BASE_DURATION: 9900}


def pace(required, per_s, active=0, gains_while_active=False):
    """What `glory_rate` gives for a steady income: the banner is used again once its Glory is there, 0.5 s to place."""
    wait = required / Fraction(per_s) if per_s else None
    every = None if wait is None else max(wait + (0 if gains_while_active else active + Fraction(1, 2)), active + Fraction(1, 2))
    return {"glory_per_s": Fraction(per_s), "uses_per_s": 1 / every if every else 0}


def test_duration_follows_the_general_rule():
    ms, read, left = bn.duration(OWN, [("n", "banner_duration_+%", 30), ("n", "skill_effect_duration_+%", 20)])
    assert ms == 14850 and len(read) == 2 and not left
    with pytest.raises(ValueError):
        bn.duration({}, [])


def test_cycle_waits_for_glory_or_follows_at_once():
    place, stands = Fraction(1, 2), Fraction(10)
    # 100 Glory at 2 a second under the banner, none while it stands: 50 s after it ended; at 1 a second without it, 100 s
    slow = bn.cycle(place, stands, pace(100, 2, stands), pace(100, 1, stands))
    assert slow["off_s"] == 100 and slow["cycle_s"] == Fraction(221, 2) and slow["uptime"] == Fraction(20, 221)
    # Glory that also comes while it stands: 20 of the 100 are there, the other 80 come at 1 a second
    part = bn.cycle(place, stands, {"glory_per_s": 2, "uses_per_s": Fraction(1, 50)}, {"glory_per_s": 1, "uses_per_s": 0})
    assert part["off_s"] == 2 * (50 - Fraction(21, 2))
    fast = {"glory_per_s": 50, "uses_per_s": 1 / Fraction(21, 2)}
    out = bn.cycle(place, stands, fast, fast)
    assert out["off_s"] == 0 and out["uptime"] == out["attacking"] == Fraction(20, 21)
    often = bn.cycle(place, stands, fast, fast, 20)
    assert (often["cycle_s"], often["uptime"], often["attacking"]) == (20, Fraction(1, 2), Fraction(39, 40))
    with pytest.raises(ValueError, match="allow one every"):
        bn.cycle(place, stands, pace(100, 2, stands), pace(100, 1, stands), 20)
    assert bn.cycle(place, stands, pace(100, 0), pace(100, 0)) is None
    assert bn.cycle(place, stands, pace(100, 2, stands), pace(100, 0)) is None  # nothing comes without the banner


def test_more_glory_never_lowers_the_score():
    shares = [bn.cycle(Fraction(1, 2), 10, pace(100, Fraction(g, 10), 10), pace(100, Fraction(g, 10), 10)) for g in range(1, 400, 3)]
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

    resources = {}

    def __init__(self, raw=(), gain=2):
        self.gain = gain
        level = {"constants": {}, "levels": {"1": {bn.BASE_DURATION: 9900}}}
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


@pytest.fixture
def glory(monkeypatch):
    """Glory at 1 per attack, plus `extra` a second, from a stand-in for the resources model; returns the calls."""
    calls, extra = [], {"extra": 0}

    def rate(scorer, build, enemy, scenario, active_s=None):
        calls.append((scenario, active_s))
        attack = build.skill == "Strike"
        got = pace(100, (scorer._score_one(build, enemy).rate if attack else 0) * scenario.monsters + extra["extra"], active_s)
        return {**got, "required": 100, "generation_pct": 0, "expiry_refund": 0, "keep_chance": 0, "sources": [], "no_income": [], "consumed": ()}
    monkeypatch.setattr(banner_score, "glory_rate", rate)
    return calls, extra


WAR = BuffSkill("WarBannerPlayer", 1)


def test_score_weights_the_two_scores_by_the_cycle(glory):
    calls, extra = glory
    r = banner_score.score_banner(Scorer(), build(), None, WAR)
    stands = Fraction(99, 10)
    out = bn.cycle(Fraction(1, 2), stands, pace(100, 2, stands), pace(100, 1, stands))
    assert r.status == "scored" and (r.dps_with, r.dps_without) == (200, 100) and r.uptime == out["uptime"]
    assert r.dps == 200 * out["uptime"] + 100 * (out["attacking"] - out["uptime"])
    # the resources model is asked with the time and the duration of this banner, with and without its buff
    assert [c[1] for c in calls] == [stands, stands]
    assert calls[0][0].spender.skill == "WarBannerPlayer" and calls[0][0].spender.use_s == Fraction(1, 2)
    more = banner_score.score_banner(Scorer(), build(), None, WAR, bn.Scenario(enemies=3))
    assert more.uptime > r.uptime and more.dps > r.dps and more.digest != r.digest
    longer = banner_score.score_banner(Scorer([("n", "banner_duration_+%", 50)]), build(), None, WAR)
    assert longer.report["duration_ms"] == 14850 and longer.dps > r.dps
    none = banner_score.score_banner(Scorer(), build("Bolt"), None, WAR)
    assert none.dps == none.dps_without and none.uptime == 0 and "no Glory" in none.report["not_placed"]
    extra["extra"] = 5
    assert banner_score.score_banner(Scorer(), build("Bolt"), None, WAR).uptime > 0


def test_a_banner_that_gives_no_dps_is_placed_only_at_a_declared_rate(glory):
    glory[1]["extra"] = 50
    for gain in (1, Fraction(101, 100)):  # nothing, or less than the time of placing costs
        r = banner_score.score_banner(Scorer((), gain), build(), None, WAR)
        assert r.dps == r.dps_without == 100 and r.uptime == 0 and r.report["placed"] is False
    r = banner_score.score_banner(Scorer((), 1), build(), None, WAR, bn.Scenario(every_s=20))
    assert r.dps == Fraction(975, 10) and r.uptime == Fraction(99, 200) and r.report["placed"]
    glory[1]["extra"] = 0
    assert banner_score.score_banner(Scorer(), build("Bolt"), None, WAR, bn.Scenario(every_s=20)).status == "refused"


def test_score_refuses_what_it_cannot_place():
    war = BuffSkill("WarBannerPlayer", 1)
    for b, banner in ((build(), BuffSkill("Haste", 1)), (build(), BuffSkill("WarBannerPlayer", 1, uptime=0.5)), (build(buffs=(war,)), war)):
        assert banner_score.score_banner(Scorer(), b, None, banner).status == "refused"
    for missing in ("buffs", "resources"):
        none = Scorer()
        setattr(none, missing, None)
        assert missing in banner_score.score_banner(none, build(), None, war).reasons[0]


def test_claims_say_how_many_banners_change_the_dps():
    mods, skills = bn.claims()
    assert "banner_duration_+%" in mods and all(st == "partial" and "1 of 3" in why for st, _, why in mods.values())
    assert set(skills) == {"WarBannerPlayer"}
    from pob2opt.combat import resources
    assert "1 of 3" in resources.partial_claims()[resources.PER_S_BANNER][1] and not set(mods) & set(resources.partial_claims())
