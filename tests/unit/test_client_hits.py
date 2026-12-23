"""Bifurcated critical hits and double damage (#388). The expected numbers are the client's formulas computed by hand
(docs/evidence/CLIENT-DIFF-388/README.md)."""
import copy
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import campaign_fixture as camp  # noqa: E402
import client_constants_fixture as cc  # noqa: E402
from hand_stat_text import entry, stat_text  # noqa: E402
from hit4_fixtures import conversions2, damage, passive_snapshot, wear  # noqa: E402
from test_client_score import bare, build, class_with  # noqa: E402
from test_typed_hit6 import gear2  # noqa: E402

from pob2opt.combat import client_hits as hits, modifiers, typed_hit  # noqa: E402
from pob2opt.combat.damage_replay import DamageReplay  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

TEXT = {hits.NO_REROLL: "No second roll of the critical chance",
        hits.DOUBLE_PER_STR: "{0}% chance of twice the damage for each 500 Strength",
        hits.FAR_PENALTY: "{0}% increased far penalty", hits.FAR_NEVER: "No far penalty",
        hits.DOUBLE_FULL_LIFE: "Twice the damage against a full bar"}
NODE = {s: 100 + i for i, s in enumerate(TEXT)}
CRIT, STR = 200, 201


@pytest.fixture(scope="module")
def scorer():
    return make()


def make(implicit=None, on=True):
    nodes = [(NODE[s], [(s, {hits.DOUBLE_PER_STR: 20, hits.FAR_PENALTY: -50}.get(s, 1))]) for s in TEXT] + [
        (CRIT, [("critical_strike_chance_+%", 100), ("base_critical_strike_multiplier_+", 50)]), (STR, [("base_strength", 1000)])]
    pas = passive_snapshot(*nodes, extra={s: entry(s, t, semantic=4) for s, t in TEXT.items()})
    gears = copy.deepcopy(gear2())
    for mod, stat, text in (("Twice", hits.TWICE, "Two critical rolls"),
                            ("Chilled", hits.DOUBLE_CHILLED, "This weapon deals twice the damage to the chilled")):
        gears["mods"].append({"id": mod, "level": 1, "granted": False, "stats": [[stat, [1, 1]]]})
        gears["stat_text"].update(stat_text({stat}, {stat: entry(stat, text, local=True)}))
    args = list(damage(True))
    if implicit:
        at = next(i for i, a in enumerate(args) if isinstance(a, dict) and "weapons" in a and "implicits" in a)
        args[at] = copy.deepcopy(args[at])
        next(w for w in args[at]["weapons"] if w["base_id"] == "bow1")["implicit_rows"] = [0]
        args[at]["implicits"].append({"mod_row": 0, "granted": False, "stats": [{"stat_id": implicit, "min": 1, "max": 1}]})
        args[at + 1] = content_hash(args[at])
    engine = DamageReplay(*args, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)), conversions=conversions2(),
                          class_base=class_with(camp.SNAPSHOT))
    engine.hit_rules = on
    return cs.ClientScorer(engine, args[0], None, {"damage": "t"}, F(0))


def score(s, *stats, nodes=(), mod=None, **kw):
    items = (wear("Weapon 1", "bow1", *(((mod, [1]),) if mod else ())),)
    out = s.score(build(nodes=tuple(NODE[x] for x in stats) + tuple(nodes), items=items, **kw), bare())
    assert out.status == "scored", out.reasons
    return out


def test_the_chances_of_the_client():
    assert hits.twice(F(30)) == (51, 9)      # 1 - 0.7^2, 0.3^2
    assert hits.twice(F(5)) == (F(975, 100), F(25, 100)) and hits.twice(F(100)) == (100, 100) and hits.twice(F(0)) == (0, 0)
    assert hits.twice(F(1234, 100)) == (F(2316, 100), F(152, 100))  # 23.157 and 1.5228 to a hundredth


def test_each_outcome_is_mitigated_on_its_own():
    # 100 physical, 50% critical, bonus 100%, 20% of the hits double critical; armour 1000 takes a / (a + 10 x hit)
    enemy, left = Enemy(armour=1000), lambda x: x - x * F(1000, 1000 + 10 * x)
    crit = typed_hit.CritInput(100, F(50), F(2), F(20), F(0))
    raw, after, chance = typed_hit.expected({"physical": F(100)}, enemy, crit, cc.RULES)
    assert raw["physical"] == F(5, 10) * 100 + F(3, 10) * 200 + F(2, 10) * 300 and chance == 50
    assert crit.average_multiplier == 2 + F(20, 50)
    exact = F(5, 10) * left(100) + F(3, 10) * left(200) + F(2, 10) * left(300)
    assert float(after["physical"]) == pytest.approx(float(exact), rel=0.01)  # the reduction is a whole percent
    double = typed_hit.CritInput(100, F(0), F(2), F(0), F(100))
    raw, after, _ = typed_hit.expected({"physical": F(100)}, enemy, double, cc.RULES)
    assert raw["physical"] == 200 and float(after["physical"]) == pytest.approx(float(left(200)), rel=0.01)


def test_a_weapon_that_rolls_twice(scorer):
    # 10% critical chance, bonus 150: critical 19%, double critical 1%, so 1 + (0.19 + 0.01) x 1.5
    plain, twice = score(scorer, nodes=(CRIT,), mod=None), score(scorer, nodes=(CRIT,), mod="Twice")
    assert plain.average_hit == F(45, 2) * F(115, 100) and twice.average_hit == F(45, 2) * F(130, 100)
    assert not [r for r in twice.refused if r[1] == hits.TWICE] and hits.TWICE in [a[1] for a in twice.applied]
    off = score(scorer, hits.NO_REROLL, nodes=(CRIT,), mod="Twice")
    assert off.average_hit == plain.average_hit and not off.unapplied
    base = make(implicit=hits.TWICE)  # the implicit of the weapon base (a flail) counts as the modifier does
    assert score(base, nodes=(CRIT,)).average_hit == twice.average_hit
    assert score(base, hits.NO_REROLL, nodes=(CRIT,)).average_hit == plain.average_hit
    alone = score(scorer, hits.NO_REROLL)
    assert hits.NO_REROLL in [r[1] for r in alone.unapplied]  # nothing to turn off: the row stays unread


def test_minimum_and_maximum_are_whole_numbers():
    unit = 10_000
    got = hits.whole({"fire": (F(24_999, 10), 14_999), "cold": (15_000, F(25_000)), "chaos": (-20_000, 4_999)})
    assert got == {"fire": (0, unit), "cold": (2 * unit, 3 * unit), "chaos": (0, 0)}
    assert all(type(x) is F for r in got.values() for x in r)


def test_the_hit_works_on_the_whole_numbers_of_each_type():
    # 13% more on 15 to 30: 16.95 to 33.9, whole 17 to 34. 5% critical hits for double damage: x 1.05
    on, off = (score(make(on=x), extra_more=((13, None),)) for x in (True, False))
    assert off.average_hit == F(1695 + 3390, 200) * F(105, 100) and on.average_hit == F(17 + 34, 2) * F(105, 100)
    # more damage never lowers the hit
    steps = [score(make(), extra_more=((n, None),)).average_hit for n in range(0, 12)]
    assert steps == sorted(steps) and len(set(steps)) > 1


def test_double_damage(scorer):
    base = score(scorer).average_hit
    # 1000 Strength and the class's own: 2 x 20%
    assert score(scorer, hits.DOUBLE_PER_STR, nodes=(STR,)).average_hit == base * F(14, 10)
    assert score(scorer, hits.DOUBLE_PER_STR).average_hit == base
    assert score(scorer, hits.DOUBLE_FULL_LIFE).average_hit == base
    assert score(scorer, hits.DOUBLE_FULL_LIFE, conditions=frozenset({hits.FULL_LIFE})).average_hit == 2 * base
    both = score(scorer, hits.DOUBLE_FULL_LIFE, hits.DOUBLE_PER_STR, nodes=(STR,), conditions=frozenset({hits.FULL_LIFE}))
    assert both.average_hit == 2 * base  # at most 100%
    assert score(scorer, mod="Chilled").average_hit == base
    assert score(scorer, mod="Chilled", conditions=frozenset({hits.CHILLED})).average_hit == 2 * base


def test_the_claims_name_what_is_missing():
    for stat, (status, reader, reason) in hits.claims().items():
        assert status in ("modeled", "modeled_declared", "partial") and bool(reason) == (status == "partial"), stat


def test_accuracy_at_a_distance():
    def far(*rows, dm=70, implicit=(), slot="Weapon 1"):
        got = modifiers.Collected([{"source": "t", "name": n, "kind": k, "value": v, "stat": n} for n, k, v in rows], {})
        return hits.accuracy_far(got, slot, dm, implicit)[0]
    # 90% less at full range, from 2 metres to 12
    assert far() == F(55, 100) and far(dm=20) == 1 and far(dm=120) == F(10, 100) and far(dm=400) == F(10, 100)
    assert far(dm=None) == 1 and far(slot=None) == 1
    # 50% reduced: -45. 25% increased: -112.5 to -113. More than 100% reduced: no penalty
    assert far((hits.FAR_PENALTY, "INC", -50)) == 1 - F(45, 200) and far((hits.FAR_PENALTY, "INC", 25)) == 1 - F(113, 200)
    assert far((hits.FAR_PENALTY, "INC", -150)) == 1
    assert far((hits.FAR_NEVER, "FLAG", 1)) == 1 and far(implicit=((hits.FAR_NEVER_WEAPON, 1),)) == 1


def test_the_hit_chance_at_a_distance(scorer):
    enemy = cs.EnemyProfile("evasive", Enemy(evasion=500), bare().hit, 10.0)

    def chance(s, *stats, distance=None):
        out = s.score(build(nodes=tuple(NODE[x] for x in stats), items=(wear("Weapon 1", "bow1"),), distance=distance), enemy)
        assert out.status == "scored", out.reasons
        return out.hit_pct, out
    near, _ = chance(scorer)
    seven, _ = chance(scorer, distance=7)
    assert chance(scorer, distance=2)[0] == near > seven
    less, out = chance(scorer, hits.FAR_PENALTY, distance=7)
    assert seven < less < near and hits.FAR_PENALTY not in {r[1] for r in out.unapplied}
    assert chance(scorer, hits.FAR_NEVER, distance=7)[0] == near
    assert chance(make(implicit=hits.FAR_NEVER_WEAPON), distance=7)[0] == near
    assert chance(scorer, hits.FAR_NEVER)[1].unapplied  # no declared distance: the row stays unread
