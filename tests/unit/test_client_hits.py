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

from pob2opt.combat import client_hits as hits, typed_hit  # noqa: E402
from pob2opt.combat.damage_replay import DamageReplay  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

TEXT = {hits.NO_REROLL: "Your Critical Hit Chance cannot be Rerolled",
        hits.DOUBLE_PER_STR: "{0}% chance to deal Double Damage per 500 Strength",
        hits.DOUBLE_FULL_LIFE: "Deal Double Damage to Enemies that are on Full Life"}
NODE = {s: 100 + i for i, s in enumerate(TEXT)}
CRIT, STR = 200, 201


@pytest.fixture(scope="module")
def scorer():
    return make()


def make(implicit=None):
    nodes = [(NODE[s], [(s, 20 if s == hits.DOUBLE_PER_STR else 1)]) for s in TEXT] + [
        (CRIT, [("critical_strike_chance_+%", 100), ("base_critical_strike_multiplier_+", 50)]), (STR, [("base_strength", 1000)])]
    pas = passive_snapshot(*nodes, extra={s: entry(s, t, semantic=4) for s, t in TEXT.items()})
    gears = copy.deepcopy(gear2())
    for mod, stat, text in (("Twice", hits.TWICE, "Bifurcates Critical Hits"),
                            ("Chilled", hits.DOUBLE_CHILLED, "Attacks with this Weapon deal Double Damage to Chilled Enemies")):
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
