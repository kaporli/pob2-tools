"""Skills that detonate after a delay (#333, opt-in open skills). Synthetic snapshots only; the client run is `scripts/check_fused_skills.py`."""
import json
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace as N

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_open_skills import PLAIN, bare, build, charged, off, opened, score, stat_set, wear, with_stats  # noqa: E402

from pob2opt.catalog import open_skills as catalog  # noqa: E402
from pob2opt.combat import blasts, open_skills  # noqa: E402
from pob2opt.evaluation import blast_score  # noqa: E402
from pob2opt.combat.blasts import FINAL, Blast, between_uses_ms, fuse_ms, gate, limit, pace  # noqa: E402

MOST = "x_most"
DELAY, MELEE_DELAY, FRAGMENT_DELAY, GRENADE_DELAY = blasts.INCREASES
ITEMS = (wear("Weapon 1", "bow1"),)


def blasting(monkeypatch, fuse=4000, most=4, keeps=True, part=2, **kw):
    """The test skill (0.5 s a use) with a second stat set that detonates after `fuse` ms, or with its only hit delayed (part 1)."""
    monkeypatch.setitem(catalog.FUSES, "fire", (None if most is None else MOST, part))
    if part > 1:
        monkeypatch.setitem(open_skills.LATER_SETS, ("fire", part), 0)
    monkeypatch.setattr(blasts, "KEEPS_OLD", frozenset({"fire"} if keeps else ()))
    stats = {catalog.FUSE: {"base": fuse, "levels": {}}, **({} if most is None else {MOST: {"base": most, "levels": {}}})}
    kw.setdefault("parts", (stat_set(2, multiplier_bp=12000),))
    return opened(stats=tuple(stats), values={"fire": {"1": stats}}, **kw)


def hits(s):
    """The damage of one hit of each stat set."""
    return [s._score_one(replace(build(items=ITEMS), part=p), bare(), step=True).damage for p in (1, 2)]


# --- the client's numbers ---------------------------------------------------------------------------------------------------------------

def test_the_detonation_time_takes_the_increases_of_its_kind_and_the_support_factor():
    rows = [("a", DELAY, 30), ("a", MELEE_DELAY, 20), ("a", FRAGMENT_DELAY, 7), ("a", GRENADE_DELAY, 9), ("s", FINAL, -50), ("a", "other", 80)]
    assert fuse_ms(4000, rows, {"Melee"}) == (3000, [rows[0], rows[1], rows[4]])  # 4000 * 1.5 * 0.5
    assert fuse_ms(4000, rows, {"Fragment"})[0] == 2740 and fuse_ms(4000, rows, {"Grenade"})[0] == 2780 and fuse_ms(4000, rows, set())[0] == 2600
    assert fuse_ms(4000, [], {"Melee"}) == (4000, [])


def test_the_detonation_time_rounds_a_half_up_and_never_goes_below_zero():
    assert fuse_ms(150, [("a", DELAY, 1)], set())[0] == 152 and fuse_ms(150, [("a", DELAY, -1)], set())[0] == 149  # 151.5, 148.5
    assert fuse_ms(4000, [("a", DELAY, -130)], set())[0] == 0 == fuse_ms(4000, [("s", FINAL, -130)], set())[0]
    assert fuse_ms(4000, [("a", DELAY, -130)], {"Grenade"})[0] == 40  # a grenade keeps 1%


def test_the_limit_adds_the_points_of_its_kinds_and_doubles_the_sum():
    rows = [("a", blasts.ANY_LIMIT, 1), ("b", "orb_skill_limit_+", 2), ("b", "maximum_number_of_orbs_+", 3)]
    double = ("c", next(iter(blasts.DOUBLE_LIMIT)), 1)
    assert limit(2, rows, {"Spell"}) == (3, rows[:1]) and limit(2, rows, {"Orb"}) == (8, rows)
    assert limit(2, [*rows, double, double], {"Spell"})[0] == 6
    assert limit(1, [("a", blasts.ANY_LIMIT, -3)], {"Spell"})[0] == 0
    assert limit(2, [("a", blasts.ANY_LIMIT, 0)], {"Spell"}) == (2, [])


# --- the pace -----------------------------------------------------------------------------------------------------------------------------

def test_below_the_limit_every_use_gives_a_blast():
    for most in (None, 8, 9):
        assert pace(F(1, 2), Blast(2, 4000, most, True), 1, 1) == (2, 2)
    assert pace(F(1, 2), Blast(2, 4000, 7, True), 1, 1) == (2, F(7, 4))


def simulated(use, fuse, most, uses=4000):
    """Blasts per second of a player who never waits, when a use at the limit leaves nothing."""
    waiting, made = [], 0
    for n in range(uses):
        waiting = [t for t in waiting if t > n * use]
        if len(waiting) < most:
            waiting.append(n * use + fuse)
            made += 1
    return made / (uses * use)


@pytest.mark.parametrize("use, fuse, most", [(F(1, 2), 4000, 4), (F(3, 5), 4000, 2), (F(7, 10), 2500, 1), (F(1, 3), 1500, 3)])
def test_going_on_at_the_limit_gives_what_a_simulation_counts(use, fuse, most):
    uses, more = pace(use, Blast(2, fuse, most, True), 1000, 1)  # the hit is worth the most, so the player goes on
    assert uses == 1 / use and float(more) == pytest.approx(float(simulated(use, F(fuse, 1000), most)), rel=0.01)


def test_the_player_waits_when_the_blast_is_worth_more():
    kept = Blast(2, 4000, 2, True)
    assert pace(F(3, 5), kept, 1, 100) == (F(6, 4), F(2, 4)) and pace(F(3, 5), kept, 100, 1) == (F(5, 3), F(2) / (7 * F(3, 5)))
    lost = Blast(2, 4000, 2, False)  # a use too many removes a blast that waits, or its rule is not known
    assert pace(F(1, 2), lost, 1, 100) == (F(1, 2), F(1, 2)) and pace(F(1, 2), lost, 100, 1) == (2, 0)
    assert pace(F(1, 2), Blast(2, 4000, 0, False), 1, 100) == (2, 0) == pace(F(1, 2), Blast(2, 4000, 0, True), 1, 100)


@pytest.mark.parametrize("keeps", [True, False])
@pytest.mark.parametrize("hit, after", [(1, 0), (1, 1), (1, 5), (0, 1)])
def test_more_speed_a_shorter_fuse_or_a_higher_limit_never_lower_the_damage(keeps, hit, after):
    def worth(use, fuse, most):
        uses, more = pace(use, Blast(2, fuse, most, keeps), hit, after)
        return uses * hit + more * after
    for got in ([worth(F(ms, 1000), 4000, 3) for ms in range(2000, 100, -7)], [worth(F(3, 5), fuse, 3) for fuse in range(6000, 0, -37)],
                [worth(F(3, 5), 4000, most) for most in range(9)]):
        assert got == sorted(got)


def test_a_skill_that_is_nothing_but_its_blast_waits_for_a_free_place():
    assert between_uses_ms(Blast(1, 4000, 3, False)) == 1334 and between_uses_ms(Blast(1, 4000, None, False)) == 0
    assert between_uses_ms(Blast(1, 4000, 0, False)) == -1


def test_which_blast_a_use_leaves():
    held = N(value=lambda skill, stat, level, part=1: {catalog.FUSE: 2500}.get(stat, 3))
    of = lambda skill, types=frozenset(), charges=None, **kw: blasts.of(held, skill, 20, [], types, charges, **kw)  # noqa: E731
    assert of("EarthquakePlayer") == Blast(2, 2500, 3, True) and of("ExplosiveSpearPlayer", charges=N(charges=0)) == Blast(2, 2500, 3, False)
    assert of("ExplosiveSpearPlayer", charges=N(charges=1)) == Blast(3, 0, None, False)
    assert of("PestilentVolleyPlayer") == Blast(2, 2500, None, False) and of("FrostBombPlayer") == Blast(1, 2500, 3, False)
    totem = frozenset({"UsedByTotem"})
    assert of("OtherPlayer") is None and of("EarthquakePlayer", totem) is None and of("EarthquakePlayer", deployed=True) is None
    assert of("EarthquakePlayer", totem, deployed=True) == Blast(2, 2500, 3, True)


# --- the score ----------------------------------------------------------------------------------------------------------------------------

def test_a_use_is_its_hit_and_its_blast_from_any_stat_set(monkeypatch):
    s = blasting(monkeypatch, most=None)
    one, two = hits(s)
    got = score(s)
    assert got.rate == 2 and got.dps == 2 * (one + two) == got.damage * got.rate and one != two
    assert s.score(build(items=ITEMS, part=2), bare()).dps == got.dps
    assert got.gaps["blast"] == {"part": 2, "fuse_ms": 4000, "limit": None, "changes": False, "read": [], "uses_per_second": 2, "blasts_per_second": 2}


def test_the_limit_holds_the_blasts_back_and_not_the_hits(monkeypatch):
    s = blasting(monkeypatch)
    one, two = hits(s)
    got = score(s)
    assert (got.rate, got.dps) == (2, 2 * one + two) and got.gaps["blast"]["blasts_per_second"] == 1 and got.gaps["unread"] == []
    assert got.average_hit == (2 * s._score_one(build(items=ITEMS), bare(), step=True).average_hit + s._score_one(
        build(items=ITEMS, part=2), bare(), step=True).average_hit) / 3
    assert with_stats(s, (blasts.ANY_LIMIT, 4)).dps == 2 * (one + two)
    shorter = with_stats(s, (DELAY, -25))
    assert shorter.dps == 2 * one + F(4, 3) * two and shorter.gaps["blast"]["fuse_ms"] == 3000 and shorter.gaps["blast"]["read"] == [["t", DELAY, -25]]


def test_a_repeated_hit_leaves_one_blast_and_the_gap_is_named(monkeypatch):
    from pob2opt.combat.support_effects import HitEffects
    s = blasting(monkeypatch)
    one, two = hits(s)
    real = s._score_one

    def step_of(b, *a, step=False, **k):  # the fixture takes no support, so the factor is put on by hand
        got = real(replace(b, support_effects=None) if step else b, *a, step=step, **k)
        return replace(got, damage=got.damage * s._hits(b), dps=got.dps * s._hits(b)) if step else got
    monkeypatch.setattr(s, "_score_one", step_of)
    got = s.score(build(items=ITEMS, support_effects=HitEffects(hits=F(3, 2))), bare())
    assert got.dps == 3 * one + two and got.gaps["blast"]["open"] == blast_score.REPEATS and "open" not in score(s).gaps["blast"]
    assert got.not_covered is None
    s.mode, s.open_skills.repeats = "standard/1", {}
    got = s.score(build(items=ITEMS, support_effects=HitEffects(hits=F(3, 2))), bare())
    assert got.not_covered["hits_err"] == "low" and not got.fully_covered and score(s).not_covered is None


PAIR = dict(items=(wear("Weapon 1", "bow1"), wear("Weapon 2", "bow1")), hands=("Weapon 1", "Weapon 2"))


def paired(monkeypatch, both=True, **kw):
    """The test skill with a weapon class worn in both hands. both: a use hits with both weapons, at 30% less."""
    monkeypatch.setitem(catalog.FUSES, "fire", (MOST, 2))
    s = blasting(monkeypatch, weapon="One Hand Sword", **kw)
    if both:
        s.open_skills.values["fire"]["1"][catalog.DUAL_DAMAGE] = {"base": -30, "levels": {}}
        s.open_skills.skills["fire"][0][1].extend([catalog.BOTH_WEAPONS, catalog.DUAL_DAMAGE])
    return s


def test_a_use_that_hits_with_both_weapons_leaves_the_blast_of_both(monkeypatch):
    s = paired(monkeypatch)
    one, two = hits(s)
    got = [s.score(build(part=p, **PAIR), bare()) for p in (1, 2)]
    assert got[0].status == "scored", got[0].reasons
    assert got[0].dps == got[1].dps and got[0].rate == 2 and float(got[0].dps) == pytest.approx(1.4 * float(2 * one + two))
    shown = got[0].gaps["blast"]
    assert shown["uses_per_second"] == 2 and shown["blasts_per_second"] == 1 == F(4 * 1000, shown["fuse_ms"]) and shown["both_weapons_more_pct"] == -30
    assert not {catalog.BOTH_WEAPONS, catalog.DUAL_DAMAGE, catalog.FUSE, MOST} & set(got[0].gaps["unread"])
    single = score(s)  # one weapon: neither rule applies
    assert single.dps == 2 * one + two and {catalog.BOTH_WEAPONS, catalog.DUAL_DAMAGE} <= set(single.gaps["unread"])


def test_a_skill_that_alternates_its_weapons_leaves_one_blast_a_use_under_one_limit(monkeypatch):
    s = paired(monkeypatch, both=False)
    one, two = hits(s)
    for part in (1, 2):
        got = s.score(build(part=part, **PAIR), bare())
        assert got.dps == 2 * one + two and got.gaps["blast"]["blasts_per_second"] == 1 and "both_weapons_more_pct" not in got.gaps["blast"]
    assert s.score(build(extra_stats=(("t", blasts.ANY_LIMIT, 4),), **PAIR), bare()).dps == 2 * (one + two)
    assert "blast" not in (off(s).score(build(**PAIR), bare()).gaps or {})


def test_the_reports_of_two_weapons_take_the_pace_the_player_keeps(monkeypatch):
    s, probe, plain = paired(monkeypatch), {}, {}
    s._score(build(**PAIR), bare(), plain)
    monkeypatch.setattr(blasts, "pace", lambda *a: (F(1, 2), F(1, 2)))  # the player waits
    s._score(build(**PAIR), bare(), probe)
    assert probe["rate"] == F(1, 2) and len(probe["hands"]) == 2
    landing = lambda p: [q["ailment_hit"][4] * share for _, q, share in p["hands"]]  # noqa: E731
    assert landing(plain) == [2, 2] and landing(probe) == [F(1, 2), F(1, 2)]  # each use hits once with each weapon


def test_recovery_with_two_weapons_follows_the_pace_the_player_keeps(monkeypatch):
    from pob2opt.combat.leech import Scenario as LeechScenario
    from test_leech import SNAP as LEECH
    s, seen = paired(monkeypatch), []
    monkeypatch.setattr(blasts, "pace", lambda *a: (F(1, 2), F(1, 2)))
    monkeypatch.setattr(s, "leech", LEECH)
    monkeypatch.setattr(s, "leech_scenario", LeechScenario(enemy_level=30))
    real = s._leech
    s._leech = lambda b, d, strikes, rate, *a, **k: seen.append((rate, len(strikes))) or real(b, d, strikes, rate, *a, **k)
    got = s.score(build(**PAIR), bare())
    assert got.status == "scored", got.reasons
    assert seen[-1] == (F(1, 2), 2)


def test_a_skill_whose_one_hit_is_its_explosion_counts_that_set_once_and_names_the_gap(monkeypatch):
    s = blasting(monkeypatch, most=None)
    monkeypatch.setattr(blasts, "ONE_HIT", frozenset({"fire"}))
    _, two = hits(s)
    for part in (1, 2):
        got = s.score(build(items=ITEMS, part=part), bare())
        assert got.dps == 2 * two and got.gaps["blast"]["open"] == blast_score.IMPACT and got.gaps["blast"]["blasts_per_second"] == 2
        assert got.not_covered is None
    s.mode, s.open_skills.repeats = "standard/1", {}
    got = score(s)  # the hit of the projectile as it lands is not counted: a gap in the standard mode
    assert got.not_covered["missing"] == [blast_score.IMPACT.removeprefix("not covered yet: ")] and got.not_covered["hits_err"] == "low"
    assert blast_score.IMPACT.startswith("not covered yet") and "PestilentVolleyPlayer" in {k for k, (most, _) in catalog.FUSES.items() if most is None}


def test_the_blasts_of_a_totem_share_one_limit(monkeypatch):
    s = blasting(monkeypatch, tags=("UsedByTotem",))
    one, two = hits(s)
    for part in (1, 2):
        own, blast = blast_score.in_totem(s, build(items=ITEMS, part=part))
        assert own.part == 1 and blast.most == 4
    shown, more, after = blast_score.deployed(s, own, bare(), blast, F(1, 2), F(1, 2))  # 2 s a use, less than one totem on average
    assert (shown["blasts_per_second"], more, after.damage) == (F(1, 2), two / 2, two) and one != two
    shown, more, _ = blast_score.deployed(s, own, bare(), blast, F(2), F(3))
    assert shown["blasts_per_second"] == F(4) / (4 + F(1, 6)) / 3 and more == two * shown["blasts_per_second"]
    assert blast_score.deployed(s, own, bare(), blast, F(2), F(1, 2))[0]["blasts_per_second"] == F(4) / F(9, 2)  # while it stands it is one totem
    assert blast_score.in_totem(off(s), build(items=ITEMS))[1] is None
    other = blasting(monkeypatch, keeps=False, tags=("UsedByTotem",))
    shown, more, after = blast_score.deployed(other, *blast_score.in_totem(other, build(items=ITEMS))[:1], bare(), Blast(2, 4000, 4, False), F(2), F(1))
    assert (shown["open"], more, after) == (blast_score.IN_TOTEM, 0, None) and blast_score.in_totem(other, build(items=ITEMS))[1] is not None
    bomb = blasting(monkeypatch, part=1, parts=(), tags=("UsedByTotem",))
    assert blast_score.in_totem(bomb, build(items=ITEMS))[1] is None


@pytest.mark.parametrize("use, fuse, most", [(F(1, 2), 4000, 4), (F(3, 5), 4000, 2), (F(7, 10), 2500, 1), (F(1, 3), 1500, 3), (F(2), 4000, 4)])
def test_the_blasts_of_a_totem_are_a_lower_bound_of_what_a_simulation_counts(use, fuse, most):
    got = blasts.unwaited(use, Blast(2, fuse, most, True))
    assert 0.75 * simulated(use, F(fuse, 1000), most) < got <= simulated(use, F(fuse, 1000), most) * 1.001


def test_a_faster_totem_a_shorter_fuse_or_a_higher_limit_never_lower_its_blasts():
    made = lambda use, fuse, most: blasts.unwaited(use, Blast(2, fuse, most, True))  # noqa: E731
    for got in ([made(F(ms, 1000), 4000, 3) for ms in range(2000, 100, -7)], [made(F(3, 5), fuse, 3) for fuse in range(6000, 0, -37)],
                [made(F(3, 5), 4000, most) for most in range(9)]):
        assert got == sorted(got)
    assert made(F(1, 2), 4000, None) == 2


def test_the_factor_for_two_weapons_is_kept_for_the_skills_with_a_blast_and_is_no_read_of_the_hit():
    assert catalog.DUAL_DAMAGE in catalog.USE_STATS and catalog.DUAL_DAMAGE not in open_skills.READ


def test_the_default_a_totem_and_a_trigger_leave_the_blast_out(monkeypatch):
    s = blasting(monkeypatch)
    trigger = blasting(monkeypatch, tags=("Triggered",))
    assert "blast" not in with_stats(trigger, triggered_us=500_000).gaps
    totem = blasting(monkeypatch, tags=("UsedByTotem",))
    assert "blasts_per_second" not in (score(totem).gaps or {}).get("blast", {})
    assert score(off(s)).dps == PLAIN.dps


def test_a_blast_that_cannot_be_scored_refuses_the_use(monkeypatch):
    got = score(blasting(monkeypatch, parts=(stat_set(2, status="no stat level", stat_level_row=None, multiplier_bp=None),)))
    assert got.status == "refused" and "blast, stat set 2" in got.reasons[0]
    assert "no limit" in score(blasting(monkeypatch, most=0)).reasons[0]


def test_the_report_of_one_hit_takes_the_hit_of_the_use_at_the_pace_kept(monkeypatch):
    s, probe = blasting(monkeypatch, most=2, keeps=False), {}
    monkeypatch.setattr(blasts, "pace", lambda *a: (F(1, 2), F(1, 2)))  # the player waits
    s._score_one(build(items=ITEMS), bare(), probe)
    assert probe["rate"] == F(1, 2) and probe["blast"] == {"part": 2, "per_second": F(1, 2)} and probe["ailment_hit"][4] == F(1, 2)


def test_recovery_and_cost_follow_the_pace_the_player_keeps(monkeypatch):
    from pob2opt.combat.leech import Scenario as LeechScenario
    from test_leech import SNAP as LEECH
    s, seen = blasting(monkeypatch, most=2, keeps=False), []
    monkeypatch.setattr(blasts, "pace", lambda *a: (F(1, 2), F(1, 2)))
    monkeypatch.setattr(s, "leech", LEECH)
    monkeypatch.setattr(s, "leech_scenario", LeechScenario(enemy_level=30))
    real = s._leech
    s._leech = lambda b, d, strikes, rate, *a, **k: seen.append(rate) or real(b, d, strikes, rate, *a, **k)
    got = score(s)
    assert got.status == "scored", got.reasons
    assert seen[-1] == F(1, 2)


def test_a_skill_that_is_its_blast_is_held_back_only_when_the_limit_is_the_longer_time(monkeypatch):
    s = blasting(monkeypatch, most=1, part=1, keeps=False, parts=())
    assert score(s).rate == F(1, 4) and score(s).gaps["blast"]["changes"]
    assert with_stats(s, (DELAY, -50)).rate == F(1, 2) and with_stats(s, (DELAY, -90)).rate == PLAIN.rate
    assert with_stats(s, (blasts.ANY_LIMIT, 1)).rate == F(1, 2)
    assert "no blast can wait" in with_stats(s, (blasts.ANY_LIMIT, -1)).reasons[0]
    assert score(blasting(monkeypatch, most=1, part=1, keeps=False, parts=(), tags=("UsedByTotem",))).rate == PLAIN.rate
    assert score(off(s)).dps == PLAIN.dps


def test_a_fuse_without_a_blast_model_is_reported_and_changes_nothing():
    s = opened(stats=(catalog.FUSE,), values={"fire": {"1": {catalog.FUSE: {"base": 1500, "levels": {}}}}})
    got = with_stats(s, (DELAY, 20))
    assert got.dps == PLAIN.dps and got.gaps["blast"] == {"fuse_ms": 1800, "limit": None, "changes": False, "read": [["t", DELAY, 20]]}
    assert got.gaps["unread"] == [catalog.FUSE] and "blast" not in score(opened()).gaps


def test_the_wait_is_timed_only_when_the_limit_binds(monkeypatch):
    def wait(fuse):
        probe = {}
        blasting(monkeypatch, fuse=fuse, most=1, part=1, keeps=False, parts=())._score(build(items=ITEMS), bare(), probe)
        return probe["bound"].wait_us
    assert (wait(4000), wait(500), wait(499)) == (4_000_000, 0, 0)


def test_the_rows_of_the_supports_count_with_those_of_the_build():
    held = N(raw_stats=lambda b: [("a", DELAY, 1)])
    assert blast_score.rows_of(held, N(support_effects=N(duration=(("s", FINAL, 2),)))) == [("a", DELAY, 1), ("s", FINAL, 2)]
    assert blast_score.rows_of(held, N(support_effects=None)) == [("a", DELAY, 1)]


def test_the_third_set_of_explosive_spear_needs_a_charge():
    assert open_skills.LATER_SETS["ExplosiveSpearPlayer", 3] == 1 and open_skills.LATER_SETS["ExplosiveSpearPlayer", 2] == 0
    assert charged(0).status == "scored"


# --- what the coverage map claims -----------------------------------------------------------------------------------------------------------

ROW = {"opened": False, "hit": ["moves"], "delivery": ["reach"], "tried_hit": ["moves", "still"], "tried_delivery": ["reach", "flag"]}


def test_a_stat_counts_as_modeled_only_when_a_score_with_one_opt_in_moved():
    ask = lambda row, stat, status="modeled", reader="r": gate(row, stat, status, reader, "why" if status == "partial" else "")  # noqa: E731
    assert ask(ROW, "moves", "missing") == ("modeled", blasts.READER, "") and ask(ROW, "moves") == ("modeled", "r", "")
    assert ask(ROW, "still") == ask(ROW, "flag") == ("partial", "r", blasts.SAME) and ask(ROW, "reach") == ("modeled", "r", "")
    assert ask(ROW, "radius", reader=blasts.GEOMETRY)[2] == blasts.UNPLACED and ask(ROW, "reach", reader=blasts.GEOMETRY)[0] == "modeled"
    assert ask(ROW, "none", "missing")[0] == "missing" and ask(ROW, catalog.FUSE, "missing")[2] == blasts.REPORTED
    second = {**ROW, "opened": True}
    assert ask(second, "moves")[0] == "modeled" and ask(second, "reach") == ("partial", "r", blasts.SECOND)
    assert ask(second, "reach", "modeled_declared")[0] == "partial" and ask(second, "reach", "partial")[2] == blasts.SECOND + "; why"
    assert ask({**ROW, "corpse": True}, "moves") == ("partial", "r", blasts.CORPSE)
    assert ask({**ROW, "default_only": ["still"]}, "still") == ("partial", "r", blasts.DEFAULT_ONLY)


def test_the_fuse_stats_are_claimed_by_the_skills_they_reach():
    fuse, skills = {"hit": [catalog.FUSE]}, [("a", ["Melee"], [catalog.FUSE]), ("b", ["Grenade"], [catalog.FUSE]), ("c", ["Melee"], ["x"])]
    mods, supports = blasts.claims({"a": fuse, "b": {"hit": []}}, skills)
    assert mods[MELEE_DELAY][0] == "modeled" and mods[GRENADE_DELAY][0] == "partial" and "1 of 2" in supports[FINAL][1]
    more = blasts.claims({"a": fuse}, [*skills, ("d", ["Melee"], [catalog.FUSE])])[0]
    assert more[MELEE_DELAY][0] == "partial" and "1 of 2" in more[MELEE_DELAY][2]
    assert MELEE_DELAY not in blasts.claims({}, skills)[0] and FRAGMENT_DELAY not in mods


def test_the_refusal_names_what_the_hit_model_said():
    row = {"before": {"1": {"hit: x": []}}, "after": {"1": {"hit: no weapon": []}, "2": {"hit: y": []}}}
    assert blasts.refusal(row) == "not covered yet: no weapon" and not blasts.scored(row)
    assert blasts.refusal({**row, "after": {"1": {"hit: stat set 1 deals no damage (x)": []}}}).startswith("no hit to score")
    assert blasts.scored({"before": {"1": {"hit: x": []}}, "after": {"1": {"scored": []}}}) and blasts.scored({"before": {"1": {"scored": []}}, "after": "as before"})


def test_the_map_files_the_stats_of_a_measured_skill_by_what_they_do(monkeypatch, tmp_path):
    import coverage_map as cm
    path = tmp_path / "moving.json"
    path.write_text(json.dumps({"skills": {"FrostBombPlayer": {**ROW, "hit": [catalog.FUSE]}}}), encoding="utf-8")
    monkeypatch.setattr(cm, "FUSED_SKILLS", path)
    records, refused, mods, _ = cm.fused_claims([{"id": "FrostBombPlayer", "types": ["Melee"], "stats": [catalog.FUSE]}])
    assert set(records) == {"FrostBombPlayer"} and "FrostBombPlayer" not in refused and refused and mods[MELEE_DELAY][0] == "modeled"
    assert cm.skill_family(["Hit", "DetonatesAfterTime"], ())[0] == blasts.FAMILY


def test_the_map_scores_a_measured_skill_as_a_hit_and_names_the_refusal_of_another(monkeypatch):
    import coverage_map as cm
    import standard_units
    from test_coverage_map import collection, find, srow
    monkeypatch.setattr(standard_units, "tried", lambda record: {"Bomb", "Other"})
    stats, types = ["spell_minimum_base_fire_damage", catalog.FUSE, "unknown_stat_x"], ["Spell", "Hit", "DetonatesAfterTime"]
    row = {**ROW, "hit": [stats[0]], "tried_hit": stats[:2]}
    monkeypatch.setattr(cm, "fused_claims", lambda skills: ({"Bomb": row}, {"Other": "refused: x"}, {MELEE_DELAY: ("modeled", blasts.READER, "")}, {}))
    data = collection()
    data["stats"].update({s: {"row": srow(s), "entry": None} for s in (catalog.FUSE, MELEE_DELAY)})
    data["skills"] += [{"id": i, "name": i, "types": types, "stats": stats} for i in ("Bomb", "Other")]
    data["mods"].append({"id": "Delay", "domain": "item", "kind": "prefix", "stats": [MELEE_DELAY], "granted": False})
    got = cm.analyse(data)
    bomb, other = ([find(got, "skills", i, s) for s in stats] for i in ("Bomb", "Other"))
    assert [u["status"] for u in bomb] == ["modeled", "partial", "missing"] and bomb[1]["reason"] == blasts.REPORTED and bomb[2]["family"] != blasts.FAMILY
    assert [u["status"] for u in other] == ["missing"] * 3 and {u["reason"] for u in other} == {"refused: x"} and other[2]["family"] == blasts.FAMILY
    assert find(got, "mods", "Delay", MELEE_DELAY)["status"] == "modeled"


def test_the_open_skills_claims_leave_the_fuse_to_the_blasts():
    row = {"before": {"1": {"scored": []}}, "after": "as before", "use": {s: [1] for s in catalog.FUSE_STATS}, "role": "primary"}
    assert not open_skills.claims({"FrostBombPlayer": row})


def test_the_measured_record_agrees_with_the_census():
    import check_fused_skills as check
    import coverage_map as cm
    record = json.loads(cm.FUSED_SKILLS.read_text(encoding="utf-8"))["skills"]
    census = json.loads(cm.OPEN_SKILLS.read_text(encoding="utf-8"))["skills"]
    assert all(blasts.scored(census[i]) and "out" not in census[i] for i in record) and {i for i in catalog.FUSES} <= set(record)
    for row in record.values():
        assert set(row["hit"]) <= set(row["tried_hit"]) and set(row["delivery"]) <= set(row["tried_delivery"])
    assert check.population({"a": ["Hit", "DetonatesAfterTime"], "b": ["DetonatesAfterTime"], "c": ["Hit"]}, dict.fromkeys("abc", {
        "before": {"1": {"scored": []}}, "after": "as before"})) == ["a"]
