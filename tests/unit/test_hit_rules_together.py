"""The opt-ins that read the same stats, together (#388): Energy Shield bypass and critical hits each count once, whichever are on."""
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_ascendancy as ta  # noqa: E402
import test_client_hits as tch  # noqa: E402
import test_dot_taken as td  # noqa: E402
import test_window as tw  # noqa: E402
from hand_stat_text import entry  # noqa: E402
from hit4_fixtures import passive_snapshot  # noqa: E402

from pob2opt.combat import ascendancy as A, block, client_hits, client_pools as P, defence_taken, incoming as I, modifiers, typed_hit  # noqa: E402
from pob2opt.combat.damage_replay import DamageReplay  # noqa: E402

RULES = ta.RULES
TEXT = {P.ALL: "{0}% of all damage goes past the shield", P.CHAOS: "{0}% of chaos goes past the shield", P.NEVER: "Nothing goes past the shield",
        A.ETERNAL: "Life stays while the shield holds", P.MANA_FROM_LIFE: "{0} mana a minute"}
STATS = ({P.ALL: 30}, {P.ALL: 90}, {P.CHAOS: 40}, {P.ALL: 30, P.CHAOS: 40}, {P.ALL: 30, P.NEVER: 1})


def scorer(monkeypatch, stats, hit_rules, ascendancy, shield=3000):
    """A scorer with the leech model, a node 60 with the stats and a node 61 with Energy Shield."""
    extra = {s: entry(s, TEXT[s], semantic=4) for s in stats if s in TEXT}
    with monkeypatch.context() as m:
        m.setattr(td.tl.tcs, "passive_snapshot", lambda *nodes: passive_snapshot(*nodes, extra=extra))
        sc = td.scorer(m, nodes=(*td.NODES, (60, list(stats.items())), (61, [("base_maximum_energy_shield", shield)])))
    sc.replay.hit_rules = hit_rules
    sc.ascendancy = ta.SNAP if ascendancy else None
    return sc


BUILD = td.build(nodes=(19, 60, 61))


def probe_of(sc):
    probe = {}
    out = sc._score(BUILD, td.bare(), probe)
    assert out.status == "scored", out.reasons
    return out, probe


def by_hand(life, shield, damage, share):
    """Whole hits, and of the one that kills the share of its damage a pool took; share: {type: percent past Energy Shield}."""
    hits = 0
    while True:
        over = 0
        for kind in ("chaos", *(k for k in damage if k != "chaos")):
            size, cost = damage.get(kind, 0), 2 if kind == "chaos" else 1
            held = min(size * (1 - share.get(kind, 0) / 100), shield / cost)
            shield -= held * cost
            over += max(size - held - life, 0)
            life = max(life - (size - held), 0)
        if life <= 0:
            return hits + 1 - over / sum(damage.values())
        hits += 1


@pytest.mark.parametrize("stats", STATS)
def test_bypass_counts_once_with_every_opt_in(monkeypatch, stats):
    never, everything = P.NEVER in stats, stats.get(P.ALL, 0)
    share = {} if never else {t: min(everything + (stats.get(P.CHAOS, 0) if t == "chaos" else 0), 100) for t in P.TYPES}
    share = {t: v for t, v in share.items() if v}
    alone, one = probe_of(scorer(monkeypatch, stats, True, False))
    both, two = probe_of(scorer(monkeypatch, stats, True, True))
    assert dict(one["pools"].bypass) == dict(two["pools"].bypass) == share if share else not getattr(two["pools"], "bypass", ())
    order = getattr(two["pools"], "order", None)
    assert order is None or order.bypass == 0
    assert {k: both.survival[k] for k in alone.survival} == alone.survival and both.coverage == alone.coverage <= 1
    # the count by hand, on the damage that gets through
    pools, hit = replace(one["pools"], order=None) if hasattr(one["pools"], "order") else one["pools"], one["enemy_hit"]
    taken = I.taken_per_hit(pools, hit, rules=RULES)
    dealt = {k: v * taken.damage_chance / 100 for k, v in taken.taken.items()}
    assert I.survival(pools, hit, 10.0, rules=RULES).hits == pytest.approx(by_hand(pools.life, pools.energy_shield, dealt, share), rel=0.02)
    # without the hit rules only the ascendancy order reads the share of all damage
    off, none = probe_of(scorer(monkeypatch, stats, False, False))
    assert not getattr(none["pools"], "bypass", ())
    if everything and share:  # chaos past the shield alone may help: it costs two Energy Shield there
        assert alone.survival["ehp"] < off.survival["ehp"]


@pytest.mark.parametrize("stats", STATS)
def test_the_hits_taken_walk_reads_bypass_once(monkeypatch, stats):
    """`score_hit_taken` walks the pools from the stats: the field in the pools changes nothing there."""
    got = [scorer(monkeypatch, stats, rules, asc).score_hit_taken(BUILD, td.bare()) for rules in (False, True) for asc in (False, True)]
    assert all(g.status == "scored" and g.coverage <= 1 for g in got), [g.reasons for g in got]
    assert len({g.survival["hits"] for g in got}) == 1
    assert got[2].survival["hits"] == pytest.approx(got[2].community.survival["hits"], rel=0.02)


def test_the_recovery_answer_stands_when_only_bypass_is_read(monkeypatch):
    # Life regenerates faster than the share past the shield takes it: the recovery timeline survives, a count without recovery does not
    s = scorer(monkeypatch, {P.ALL: 30, P.CHAOS: 40}, True, False)
    got = s.score_hit_taken(BUILD, td.light(100.0))
    assert got.survival["time_to_death"] < 100 and got.community.survival["survives"] and got.survival["survives"]


@pytest.mark.parametrize("stats", STATS)
def test_the_damage_over_time_timeline_reads_bypass_once(monkeypatch, stats):
    source = td.m.Scenario(sources=(td.m.Source("caustic_ground", 100),))
    off, alone, both = (scorer(monkeypatch, stats, *on).score_dot_taken(BUILD, td.bare(), source) for on in ((False, False), (True, False), (True, True)))
    assert alone.status == both.status == "scored" and both.coverage <= 1
    # damage over time reads its own stats, the hits the field: the same with the order of the ascendancy rules
    assert alone.without_hits == both.without_hits == off.without_hits and alone.survival == both.survival


def test_a_life_that_cannot_change_takes_the_share_once(monkeypatch):
    hit = ta.hit(physical=100)
    order = A.PoolOrder(eternal=True)
    base = I.Defences(100, 1800)
    past = I.mitigated(base, bypass=tuple((t, 10) for t in P.TYPES))
    old = A.PoolOrder(eternal=True, bypass=10).counted(base, hit, RULES)
    new = order.counted(past, hit, RULES)
    assert (new.life, new.energy_shield, new.bypass) == (old.life, old.energy_shield, ()) == (100, 2000, ())
    # chaos costs two Energy Shield: a hit of 100 and 100 with half of the chaos past it takes 200 of 300, a third less
    mixed = order.counted(I.mitigated(I.Defences(100, 2000), bypass=(("chaos", 50),)), ta.hit(physical=100, chaos=100), RULES)
    assert mixed.energy_shield == 3000 and not mixed.bypass
    # an ordinary order leaves the field to the search
    assert A.PoolOrder(mana=50, mana_first=20).counted(past, hit, RULES).bypass == past.bypass


def test_a_drawback_beside_its_unread_gain_stands_down_in_both(monkeypatch):
    stats = {P.ALL: 30, P.MANA_FROM_LIFE: 600}
    for on in ((True, False), (True, True), (False, True)):
        out, probe = probe_of(scorer(monkeypatch, stats, *on))
        assert not getattr(probe["pools"], "bypass", ()) and not getattr(getattr(probe["pools"], "order", None), "bypass", 0), on
        assert P.ALL not in {a[1] for a in out.applied}


@pytest.mark.parametrize("kind", tw.KINDS)
def test_the_timelines_agree_with_the_search_under_bypass(kind):
    seen = set()
    for i, (pools, hit) in enumerate(tw.cases()):
        share = ((("fire", 35), ("physical", 20), ("chaos", 60)), (("chaos", 100),), (("physical", 100), ("cold", 50)))[i % 3]
        pools = I.mitigated(pools, bypass=share)
        want = not I.survival(pools, hit, 10.0, rules=RULES).dies_before
        assert tw.lasts(kind, pools, hit, 10.0) == want, (pools, hit)
        seen.add(want)
    assert seen == {True, False}


# ---------------------------------------------------------------- critical hits and double damage

def average(chance, double, bonus):
    """The mean of a hit in units of the plain hit; chance and double as fractions, bonus the critical bonus."""
    return (1 - chance) + (chance - double) * (1 + bonus) + double * (1 + 2 * bonus)


def test_two_rolls_and_rolling_until_critical_count_once(monkeypatch):
    s = tch.make()
    real = type(s.replay)._crit_input
    bonus = F(3, 2)
    plain = tch.score(s, nodes=(tch.CRIT,), mod="Twice").average_hit
    unit = plain / average(F(19, 100), F(1, 100), bonus)

    def until_critical(self, req, *args, **kw):
        return real(self, replace(req, crit_reroll_less=50), *args, **kw)
    monkeypatch.setattr(type(s.replay), "_crit_input", until_critical)
    got = tch.score(s, nodes=(tch.CRIT,), mod="Twice").average_hit
    # an attempt is critical with 19%, a nineteenth of that double; the chance and the bonus are those of the reroll rule
    chance, multiplier = A.inevitable(F(19), 1 + bonus, 50)
    want = unit * average(chance / 100, chance / 100 / 19, multiplier - 1)
    assert float(got) == pytest.approx(float(want), rel=1e-6) and got > plain
    # one roll an attempt: 10%
    chance, multiplier = A.inevitable(F(10), 1 + bonus, 50)
    assert float(tch.score(s, nodes=(tch.CRIT,)).average_hit) == pytest.approx(float(unit * average(chance / 100, 0, multiplier - 1)), rel=1e-6)


def test_critical_chance_added_by_another_rule_is_rolled_twice_with_the_rest(monkeypatch):
    s = tch.make()
    real, plain = type(s.replay)._crit_input, tch.score(s, nodes=(tch.CRIT,), mod="Twice").average_hit
    unit = plain / average(F(19, 100), F(1, 100), F(3, 2))
    monkeypatch.setattr(type(s.replay), "_crit_input", lambda self, req, *a, **k: real(self, replace(req, crit_add=5), *a, **k))
    # (5 + 5) x 2 = 20%: 36% critical, 4% double
    assert tch.score(s, nodes=(tch.CRIT,), mod="Twice").average_hit == unit * average(F(36, 100), F(4, 100), F(3, 2))


def test_double_damage_doubles_a_critical_hit_once():
    crit = typed_hit.CritInput(100, F(19), F(5, 2), F(1), F(40))
    raw, after, _ = typed_hit.expected({"physical": F(100)}, tch.Enemy(), crit, RULES)
    assert raw["physical"] == after["physical"] == 100 * average(F(19, 100), F(1, 100), F(3, 2)) * F(14, 10)


def test_lucky_damage_double_critical_and_double_damage_count_once_each():
    # 90 to 180 lucky: 150. Two critical rolls at 10%, bonus 150%, and 40% double damage
    req = SimpleNamespace(enemy=tch.Enemy(), followups=(), supports=(), skill="s")
    meta = {"prohibited": False, "offset_ms": 0}
    crit = typed_hit.CritInput(100, F(19), F(5, 2), F(1), F(40))
    got = typed_hit.resolve_hit(req, {"physical": (900_000, 1_800_000)}, (), {}, meta, (), crit, rules=RULES, lucky={"physical": 2})
    assert dict(got.after)["physical"] == 150 * average(F(19, 100), F(1, 100), F(3, 2)) * F(14, 10)


def test_off_leaves_every_stat_unread():
    on, off = tch.make(), tch.make(on=False)
    stats = (client_hits.DOUBLE_PER_STR, client_hits.DOUBLE_FULL_LIFE, client_hits.FAR_PENALTY)
    kw = dict(nodes=(tch.STR, tch.CRIT), mod="Twice", conditions=frozenset({client_hits.FULL_LIFE}), distance=7)
    a, b = tch.score(on, *stats, **kw), tch.score(off, *stats, **kw)
    bare = tch.score(off, nodes=(tch.STR, tch.CRIT), conditions=kw["conditions"])
    assert (b.average_hit, b.hit_pct) == (bare.average_hit, bare.hit_pct) and a.average_hit > b.average_hit
    assert not {x[1] for x in b.applied} & {*stats, client_hits.TWICE} and b.coverage < a.coverage <= 1
    # doubled against Full Life and two critical rolls (10%: x1.30 for x1.15); 7 m with the penalty stat costs accuracy
    assert a.average_hit == b.average_hit * 2 * F(130, 115)
    assert a.hit_pct == b.hit_pct == 100  # no evasion: the distance shows against an enemy that has some
    evasive = tch.cs.EnemyProfile("evasive", tch.Enemy(evasion=500), tch.bare().hit, 10.0)
    far, near = (s.score(tch.build(items=(tch.wear("Weapon 1", "bow1"),), distance=7), evasive).hit_pct for s in (on, off))
    assert far < near


def test_the_excess_hit_chance_uses_the_accuracy_the_replay_rolls_with(monkeypatch):
    # over 100% near; a tenth of the accuracy at 12 metres is under 100%
    def crit_add(stats, conditions=(), distance=None, hit_rules=True, asc=True):
        nodes = (*td.NODES, (60, [("accuracy_rating", 5000), *stats.items()]))
        with monkeypatch.context() as m:
            sc = td.scorer(m, nodes=nodes)
        sc.replay.hit_rules, sc.ascendancy = hit_rules, ta.SNAP if asc else None
        enemy = tch.cs.EnemyProfile("evasive", tch.Enemy(evasion=500), tch.bare().hit, 10.0)
        probe = {}
        out = sc._score(replace(td.build(nodes=(60,)), distance=distance), enemy, probe)
        assert out.status == "scored", out.reasons
        return probe["crit_pct"], out.survival.get("ascendancy", {}).get("excess_hit_chance"), out.hit_pct
    stats = {A.EXCESS_CRIT: 40}
    near, far, off = crit_add(stats), crit_add(stats, distance=12), crit_add(stats, distance=12, hit_rules=False)
    assert near[1] > 0 and near == off
    base = crit_add(stats, distance=12, asc=False)
    assert far[1] == 0 and far[0] == base[0]


def test_the_excess_counts_more_accuracy_and_the_distance_by_hand(monkeypatch):
    p, request = ta.plan(monkeypatch, {A.EXCESS_CRIT: 40}), SimpleNamespace(enemy=tch.Enemy(evasion=500), accuracy=None)

    def rolled(base, **bucket):
        return DamageReplay._accuracy(request, modifiers.Bucket(**bucket), base)
    assert (rolled(2000), rolled(1000, acc_more=[100]), rolled(2000, accuracy_far=F(1, 10))) == (2000, 2000, 200)
    # 2000 x 125 / 2150 = 116.3: 40% of 16. 200 x 125 / 350 = 71
    assert p._crit_add(request, SimpleNamespace(accuracy=2000)) == F(64, 10)
    assert p._crit_add(request, SimpleNamespace(accuracy=200)) == 0 == p._crit_add(request, SimpleNamespace(accuracy=None))


def test_the_two_block_models_round_a_projectile_alike():
    got = defence_taken.block_chances(defence_taken.Mitigation(block_base=15, block_projectile=5, block_inc=10), 75)[0]
    assert got == {"strike": 17, "projectile": 22}
    state = {"shield": False, "dual": False, "staff": False, "claws": False, "focus": False, "action": None}
    inp = block.read([("t", "additional_block_%", 15), ("t", "additional_block_chance_against_projectiles_%", 5), ("t", "block_chance_+%", 10)],
                     state, block.Scenario())
    assert {k: block.block_chance(inp, state, k, None, 75)["chance"] for k in got} == got  # 16.5 and 22
