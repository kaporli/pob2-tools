"""Rules read from the client's functions (#388): critical damage bonus, evade and deflect rolls, inherent attribute bonuses.
The expected numbers are the client's formulas computed by hand (docs/evidence/CLIENT-DIFF-388/README.md)."""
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
from test_client_score import bare, build, class_with, profile  # noqa: E402
from test_keystones import snapshot as keystone_snapshot  # noqa: E402
from test_typed_hit6 import gear2  # noqa: E402

from pob2opt.catalog import client_stats  # noqa: E402
from pob2opt.combat import client_rules as rules, incoming  # noqa: E402
from pob2opt.combat.damage_replay import DamageReplay  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

# game-style text: the real wording of the client, which the lexicon reads as a FLAG row marked "open subject"
TEXT = {rules.CRIT_250: "Your Critical Damage Bonus is 250%", rules.NO_CRIT_BONUS: "You have no Critical Damage Bonus",
        rules.EVADE_50: "Maximum Chance to Evade is 50%", rules.CANNOT_EVADE: "Cannot Evade Enemy Attacks",
        rules.EVADE_LUCKY_STEALTH: "Chance to Evade Hits is Lucky if Stealth has broken Recently",
        rules.DEFLECT_LUCKY_STEALTH: "Chance to Deflect Hits is Lucky if Stealth has broken Recently",
        rules.DEFLECT_LUCKY_LOW_LIFE: "Chance to Deflect is Lucky while on Low Life",
        rules.STR_TO_ACCURACY: "Inherent bonus of Strength grants +5 to Accuracy per Strength instead",
        rules.DEX_TO_MANA: "Inherent bonus of Dexterity grants +2 to Mana per Dexterity instead",
        rules.INT_TO_LIFE: "Inherent bonus of Intelligence grants +2 to Life per Intelligence instead",
        rules.DOUBLED: "Inherent bonuses gained from Attributes are doubled",
        rules.NONE_FROM["Str"]: "Gain no inherent bonus from Strength", rules.NONE_FROM["Dex"]: "Gain no inherent bonus from Dexterity",
        rules.NONE_FROM["Int"]: "Gain no inherent bonus from Intelligence"}
EXTRA = {s: entry(s, t, semantic=4) for s, t in TEXT.items()}
GRAPH = {s: 100 + i for i, s in enumerate(sorted(TEXT))}
STR_100, DEX_100, INT_100, CRIT, EVASION = 200, 201, 202, 203, 204


@pytest.fixture(scope="module")
def scorer():
    nodes = [(g, [(s, 1)]) for s, g in GRAPH.items()] + [
        (STR_100, [("base_strength", 100)]), (DEX_100, [("base_dexterity", 100)]), (INT_100, [("base_intelligence", 100)]),
        (CRIT, [("critical_strike_chance_+%", 100), ("base_critical_strike_multiplier_+", 50)]),
        (EVASION, [("base_evasion_rating", 10000)])]
    pas, gears = passive_snapshot(*nodes, extra=EXTRA), gear2()
    gears = copy.deepcopy(gears)
    gears["mods"].append({"id": "NoCritBonusWeapon", "level": 1, "granted": False, "stats": [[rules.LOCAL_NO_CRIT_BONUS, [1, 1]]]})
    gears["stat_text"].update(stat_text({rules.LOCAL_NO_CRIT_BONUS},
                                        {rules.LOCAL_NO_CRIT_BONUS: entry(rules.LOCAL_NO_CRIT_BONUS,
                                                                          "Hits with this Weapon have no Critical Damage Bonus", local=True)}))
    args = damage(True)
    engine = DamageReplay(*args, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)), conversions=conversions2(),
                          class_base=class_with(camp.SNAPSHOT))
    return cs.ClientScorer(engine, args[0], None, {"damage": "t"}, F(0))


def score(s, *stats, nodes=(), enemy=None, **kw):
    out = s.score(build(nodes=tuple(GRAPH[x] for x in stats) + tuple(nodes), **kw), enemy or bare())
    assert out.status == "scored", out.reasons
    return out


def test_the_lexicon_gives_each_stat_as_an_open_flag_row():
    for stat, item in EXTRA.items():
        got = client_stats.rows(stat, 1, "n", client_stats.derive(stat, item["row"], item["entry"]))
        assert [(r["name"], r["kind"], r["unapplied"]) for r in got] == [(stat, "FLAG", "open subject")]


# ---------------------------------------------------------------- item 1: critical damage bonus

def test_a_fixed_critical_damage_bonus_replaces_the_modifiers(scorer):
    crit = (CRIT,)  # 10% critical chance (5 doubled), bonus 100 x 1.5 = 150; the hit without a critical is 22.5
    assert score(scorer, nodes=crit).average_hit == F(45, 2) * (1 + F(1, 10) * F(3, 2))
    fixed = score(scorer, rules.CRIT_250, nodes=crit)
    assert fixed.average_hit == F(45, 2) * (1 + F(1, 10) * F(5, 2))
    assert ("passive:%d" % GRAPH[rules.CRIT_250], rules.CRIT_250, "FLAG", 1) in fixed.applied and not fixed.unapplied


def test_no_critical_damage_bonus_wins_over_250(scorer):
    for stats in ((rules.NO_CRIT_BONUS,), (rules.NO_CRIT_BONUS, rules.CRIT_250)):
        out = score(scorer, *stats, nodes=(CRIT,))
        assert out.average_hit == F(45, 2) and not out.unapplied


def test_the_local_stat_counts_for_the_weapon_that_carries_it(scorer):
    bow = wear("Weapon 1", "bow1", ("NoCritBonusWeapon", [1]))
    out = score(scorer, nodes=(CRIT,), items=(bow,))
    assert out.average_hit == F(45, 2)
    assert not [r for r in out.refused if r[1] == rules.LOCAL_NO_CRIT_BONUS]  # applied by the hit, refused by the defences only
    from types import SimpleNamespace
    got = SimpleNamespace(rows=[], refused=[("item:Weapon 2:M", rules.LOCAL_NO_CRIT_BONUS, "item-local stat")], partial=[])
    assert rules.crit_bonus(got, True, "Weapon 1") == (None, []) and len(got.refused) == 1
    assert rules.crit_bonus(got, False, None) == (None, [])
    assert rules.crit_bonus(got, True, "Weapon 2")[0] == 0 and got.refused == []


# ---------------------------------------------------------------- items 2 to 4: evade and deflect

def test_evade_numbers_of_the_client():
    # accuracy 500, evasion 10000: p = 0.95 x 10000 / (2000 + 10000) = 0.79167
    chance = lambda **kw: incoming.evade_chance(10000, 500, rules=cc.RULES, **kw)
    assert chance() == 79 and chance(cap=50) == 50 and chance(cap=0) == 0
    assert round(chance(rolls=1)) == 96   # 1 - 0.20833^2 = 95.66
    assert round(chance(rolls=-1)) == 63  # 0.79167^2 = 62.67
    assert chance(cap=50, rolls=1) == 75 and chance(cap=50, rolls=-1) == 25  # the cap comes before the rolls
    assert incoming.evade_chance(0, 500, rules=cc.RULES, rolls=1) == 0


def test_deflect_numbers_of_the_client():
    # accuracy 1000, rating 1050: 1.5 x (1 - 1000 / 1126) = 0.16785, truncated (the engine rounded to 17)
    assert incoming.deflect_chance(1050, 1000) == 16
    assert incoming.deflect_chance(1050, 1000, 1) == 30   # 1 - 0.83215^2 = 0.30752
    assert incoming.deflect_chance(1050, 1000, -1) == 2   # 0.16785^2 = 0.02817
    assert incoming.deflect_chance(10 ** 9, 1000) == 95 and incoming.deflect_chance(10 ** 9, 1000, -1) == 90
    assert incoming.deflect_chance(0, 1000, 1) == 0


def test_rolls_reads_the_stats_the_conditions_allow():
    from types import SimpleNamespace

    def got(*stats):
        return SimpleNamespace(rows=[{"source": "n", "name": s, "kind": "FLAG", "value": 1} for s in stats], refused=[], partial=[])

    every = (rules.EVADE_LUCKY_STEALTH, rules.DEFLECT_LUCKY_STEALTH, rules.DEFLECT_LUCKY_LOW_LIFE)
    c = got(*every)
    assert rules.rolls(c, frozenset(), ()) == ({}, []) and len(c.rows) == 3  # nothing declared: all stay unread
    c = got(*every)
    assert rules.rolls(c, frozenset(), {rules.STEALTH_BROKEN})[0] == {"evade_rolls": 1, "deflect_rolls": 1} and len(c.rows) == 1
    # Glancing Blows and a lucky source cancel on evade; two lucky sources of deflect are still one extra roll
    glancing = frozenset({"evade_unlucky", "deflect_lucky"})
    assert rules.rolls(got(*every), glancing, {rules.STEALTH_BROKEN})[0] == {"deflect_rolls": 1}
    assert rules.rolls(got(), glancing, ())[0] == {"evade_rolls": -1, "deflect_rolls": 1}
    # without the opt-in defence stats deflection is not read
    c = got(*every)
    assert rules.rolls(c, glancing, {rules.STEALTH_BROKEN, "while on Low Life"}, False)[0] == {} and len(c.rows) == 2


def test_one_side_of_a_passive_is_not_scored_alone(scorer):
    from types import SimpleNamespace
    flag = lambda source, name: {"source": source, "name": name, "kind": "FLAG", "value": 1}  # noqa: E731
    both = [flag("passive:1", rules.EVADE_50), flag("passive:1", rules.DOUBLE_ARMOUR)]
    got = SimpleNamespace(rows=list(both), refused=[], partial=[])
    assert rules.rolls(got, frozenset(), ())[0] == {} and len(got.rows) == 2  # Stay Light, Use Cover: the doubled armour is not read
    got = SimpleNamespace(rows=both + [flag("item:Ring 1:m", rules.EVADE_50)], refused=[], partial=[])
    assert rules.rolls(got, frozenset(), ()) == ({"evade_cap": 50}, [("item:Ring 1:m", rules.EVADE_50, "FLAG", 1)]) and len(got.rows) == 2


def test_a_replay_of_the_score_meets_the_same_evade_chance(scorer):
    from pob2opt.evaluation import workloads
    from workload_fixtures import NOVA
    plain, capped = score(scorer, enemy=profile(), nodes=(EVASION,)), score(scorer, rules.EVADE_50, enemy=profile(), nodes=(EVASION,))
    assert "rolls" not in plain.survival and capped.survival["rolls"] == {"evade_cap": 50}
    inputs = [workloads.BuildInputs.from_score(s, NOVA, "area") for s in (plain, capped)]
    assert type(inputs[0].defences) is incoming.Defences  # and so the hash of a build without these stats
    hit = profile().hit
    assert [incoming.taken_per_hit(i.defences, hit, rules=cc.RULES).evade_chance for i in inputs] == [77, 50]


def test_the_score_uses_the_evade_cap_and_rolls(scorer):
    def landed(*stats, **kw):
        out = score(scorer, *stats, enemy=profile(), nodes=(EVASION,), **kw).survival
        return out["hits"] / out["total_hits"]  # the share of the hits that is not evaded
    # accuracy 600, evasion 10007: p = 0.95 x 10007 / 12407 = 0.76623, 77% on the sheet
    assert landed() == pytest.approx(0.23) and landed(rules.EVADE_50) == pytest.approx(0.5) and landed(rules.CANNOT_EVADE) == 1
    p = 0.95 * 10007 / 12407
    assert landed(rules.EVADE_LUCKY_STEALTH, conditions=frozenset({rules.STEALTH_BROKEN})) == pytest.approx((1 - p) ** 2, rel=1e-5)
    unread = score(scorer, rules.EVADE_LUCKY_STEALTH, enemy=profile(), nodes=(EVASION,))
    assert rules.EVADE_LUCKY_STEALTH in [r[1] for r in unread.unapplied] and landed(rules.EVADE_LUCKY_STEALTH) == landed()


def test_mitigated_defences_checks_the_new_fields():
    base = incoming.Defences(100, 0, 0, 100, (("fire", 0),))
    for bad in ({"evade_cap": 101}, {"evade_rolls": 2}, {"deflect_rolls": True}):
        with pytest.raises(ValueError):
            incoming.mitigated(base, **bad)


# ---------------------------------------------------------------- inherent attribute bonuses

A = {"Str": 100, "Dex": 80, "Int": 60}


@pytest.mark.parametrize("stats, life, mana, accuracy", [
    ((), 200, 120, 480),
    ((rules.DOUBLED,), 400, 240, 960),
    ((rules.STR_TO_ACCURACY,), 0, 120, 1080),
    ((rules.DEX_TO_MANA,), 200, 280, 0),
    ((rules.INT_TO_LIFE,), 320, 0, 480),
    ((rules.NONE_FROM["Int"],), 200, 0, 480),
    ((rules.INT_TO_LIFE, rules.NONE_FROM["Int"]), 200, 0, 480),
    ((rules.STR_TO_ACCURACY, rules.DEX_TO_MANA, rules.INT_TO_LIFE, rules.DOUBLED), 240, 320, 1200),
])
def test_inherent_bonus_numbers_of_the_client(stats, life, mana, accuracy):
    s = frozenset(stats)
    assert (2 * rules.life_points(A, s), 2 * rules.mana_points(A, s), 6 * rules.accuracy_points(A, s)) == (life, mana, accuracy)


@pytest.mark.parametrize("stat, removed", [("keystone_iron_grip", "Str"), ("keystone_iron_will", "Str"), ("keystone_supreme_prodigy", "all"),
                                           ("keystone_alternate_strength_bonus", "Str"), ("keystone_alternate_dexterity_bonus", "Dex"),
                                           ("keystone_alternate_intelligence_bonus", "Int")])
def test_keystones_that_remove_an_inherent_bonus(stat, removed):
    from types import SimpleNamespace
    got = SimpleNamespace(rows=[{"source": "item:Gloves:m", "name": stat, "kind": "FLAG", "value": 1}], refused=[], partial=[])
    found, rows = rules.inherent(got, rules.INHERENT)
    assert rows == [] and len(got.rows) == 1  # the rest of the keystone is not read, so its row stays unapplied
    a = {"Str": 200, "Dex": 50, "Int": 30}
    gone = lambda x: removed in (x, "all")  # noqa: E731
    # 200 Strength with Iron Will: no 400 Life (functions 0x281d980, 0x281d9f0, 0x281da40)
    assert (2 * rules.life_points(a, found), 2 * rules.mana_points(a, found), 6 * rules.accuracy_points(a, found)) == (
        0 if gone("Str") else 400, 0 if gone("Int") else 60, 0 if gone("Dex") else 300)


def test_the_score_uses_the_inherent_bonuses(scorer):
    life = lambda *stats, nodes=(STR_100,): score(scorer, *stats, nodes=nodes, enemy=profile()).survival["life"]
    own = life(nodes=()) - life(rules.NONE_FROM["Str"], nodes=())  # 2 per point of the class's own Strength
    assert life() - life(nodes=()) == 200 and life(rules.DOUBLED) - life() == own + 200
    assert life() - life(rules.STR_TO_ACCURACY) == own + 200
    assert life(rules.INT_TO_LIFE, nodes=(INT_100,)) - life(rules.INT_TO_LIFE, nodes=()) == 200

    def hit_pct(*stats):
        return score(scorer, *stats, nodes=(DEX_100, STR_100), enemy=profile()).hit_pct
    none = rules.NONE_FROM["Dex"]
    assert hit_pct(rules.DEX_TO_MANA) == hit_pct(none) < hit_pct(none, rules.STR_TO_ACCURACY) <= hit_pct()


def test_every_claimed_stat_is_applied_and_leaves_no_unread_row(scorer):
    for stat, (status, _, reason) in rules.claims().items():
        assert status in ("modeled", "modeled_declared", "partial") and bool(reason) == (status == "partial")
        if (status == "modeled" and stat != rules.LOCAL_NO_CRIT_BONUS) or stat == rules.NONE_FROM["Int"]:
            out = score(scorer, stat, enemy=profile())
            assert stat in [a[1] for a in out.applied] and not out.unapplied, stat


def test_glancing_blows_makes_evade_unlucky_and_deflect_lucky():
    from pob2opt.catalog import keystones
    snap = keystone_snapshot()
    snap = snap[0] if isinstance(snap, tuple) else snap
    index = keystones.load(snap, content_hash(snap))
    rule = index["keystone_glancing_blows"]
    assert (rule.status, set(rule.flags)) == ("partial", {"evade_unlucky", "deflect_lucky"})
    assert set(rule.flags) <= keystones.DEFENCE_FLAGS
    # both sides or neither: without the opt-in defence stats the keystone stays an unapplied row
    row = {"source": "passive:19288", "stat": rule.stat, "name": rule.stat, "kind": "FLAG", "value": 1, "requires": ()}
    off, on = keystones.read(index, [row]), keystones.read(index, [row], True)
    assert off.flags == frozenset() and off.partial == [] and "one side of it" in off.rows[0]["unapplied"]
    assert on.flags == set(rule.flags) and on.rows == [] and on.partial == [("passive:19288", (rule.stat,))]
