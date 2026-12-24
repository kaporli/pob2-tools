"""Whole-build client score (#267): rewards in the base accuracy, support catalog v3 (typed-hit/8), monster presets,
coverage, ranking. Synthetic snapshots only; the client runs are in docs/evidence/P07/score-2e216b1/README.md."""
import copy
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import campaign_fixture as camp  # noqa: E402
import client_constants_fixture as cc  # noqa: E402
from damage_fixtures import BOW, LIMIT, make, sets  # noqa: E402
from hit4_fixtures import NODES, conversions2, damage, gear_snapshot, passive_snapshot, wear  # noqa: E402
from test_class_base import CLASSES, snapshot as class_snapshot  # noqa: E402
from test_typed_hit6 import gear2  # noqa: E402

from pob2opt.catalog import class_base, hit_supports, monster_stats, passives  # noqa: E402
from pob2opt.combat import enemy_presets, incoming  # noqa: E402
from pob2opt.combat.damage_replay import DamageReplay, HitRequest  # noqa: E402
from pob2opt.combat.encounter import Actor, Target  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

TATTOO = "passive:QuestFlagRewardPassiveTattoo1Used"  # +5 Dexterity, a choice reward


def class_with(campaign):
    """class_base snapshot whose campaign rewards are `campaign` (a campaign_fixture snapshot)."""
    snap, _ = class_snapshot()
    snap = {**snap, "campaign_rewards": campaign, "campaign_rewards_sha256": content_hash(campaign)}
    return snap, content_hash(snap)


def monsters(top=60):
    """Levels 1..top: damage 20 at level 1 and 130 at level 50, the other columns 10, 12, 8 and 50 per level."""
    snap = {"schema": monster_stats.SCHEMA, "sources": {}, "levels": [
        {"level": n, "damage": float(20 + 110 * (n - 1) // 49), "evasion": 10 * n, "accuracy": 12 * n, "armour": 8 * n,
         "life": 50 * n, "more_elemental_damage": 17, "more_chaos_damage": 0, "difficulty": 1}
        for n in range(1, top + 1)]}
    return snap, content_hash(snap)


def attack_engine(supports=(), catalog="v2", campaign=camp.SNAPSHOT, cooldown=None):
    def conv(d):
        d["schema"] = "catalog.typed_damage/3"
        d["supports_catalog"] = catalog
        d["crit"] = [{"effect_id": "fire", "level": 1, "part": 1, "attack_raw": 0, "spell_raw": 0, "crit_raw": None}]
        d["supports"] = list(supports)
        d["weapons"].append({**BOW, "base_id": "bow2", "weapon_row": 1, "base_row": 4})
    if cooldown:
        import damage_fixtures
        import timed_fixtures
        real = timed_fixtures.build
        damage_fixtures.build = lambda: real(tamper=lambda t: t["levels"][0].update(
            cooldown_us=cooldown[0], stored_uses=cooldown[1]))
        try:
            args = sets(attack=True, mut=conv)
        finally:
            damage_fixtures.build = real
    else:
        args = sets(attack=True, mut=conv)
    pas, gears = passive_snapshot(*NODES), gear2()
    engine = DamageReplay(*args, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)),
                          conversions=conversions2(), class_base=class_with(campaign))
    return engine, args[0]


def scorer(threshold=cs.THRESHOLD, **kw):
    engine, costs = attack_engine(**kw)
    return cs.ClientScorer(engine, costs, None, {"damage": "t"}, threshold)


def build(**kw):
    base = dict(class_name="Ranger", level=50, skill="fire", skill_level=1, items=(wear("Weapon 1", "bow1"),), rewards=None)
    return cs.Build(**{**base, **kw})


def bare(window=10.0):
    """An enemy with no armour or evasion: expected damage is linear in the hit."""
    return cs.EnemyProfile("bare", Enemy(), profile().hit, window)


def profile(level=50, window=10.0):
    levels = monster_stats.load(*monsters())
    preset = enemy_presets.natural(levels, cc.RULES, level)
    return cs.profile(preset, {"physical": 1, "fire": 1, "cold": 1, "lightning": 1, "chaos": F(2, 5)}, F(1, 2),
                      crit_chance=5, hit_rate=1 / 0.7, window_s=window)


# ---------------------------------------------------------------- campaign rewards in the base accuracy

def accuracy(engine, rewards):
    req = HitRequest(0, "fire", 1, "t", character=("Ranger", 50), items=(wear("Weapon 1", "bow1"),), rewards=rewards)
    out = engine.run(Actor(30), (Target("t", 10 ** 6),), [req], LIMIT)
    assert out.status == "modeled", out.gaps
    return dict(out.hits[0].breakdown.base)["accuracy"]


def test_reward_dexterity_reaches_the_base_accuracy():
    engine, _ = attack_engine(campaign=camp.FULL)
    none, tattoo = accuracy(engine, None), accuracy(engine, [TATTOO])
    assert tattoo - none == 6 * 5  # +5 Dexterity, 6 accuracy per Dexterity
    # the result of a request without rewards is the old one
    plain = HitRequest(0, "fire", 1, "t", character=("Ranger", 50), items=(wear("Weapon 1", "bow1"),))
    assert plain.rewards is None
    assert accuracy(engine, None) == class_base.accuracy(engine.inputs[0], "Ranger", 50)


def test_rewards_need_a_character_and_known_ids():
    engine, _ = attack_engine(campaign=camp.FULL)
    for req in (HitRequest(0, "fire", 1, "t", accuracy=700, rewards=[TATTOO]),
                HitRequest(0, "fire", 1, "t", character=("Ranger", 50), items=(wear("Weapon 1", "bow1"),),
                           rewards=["passive:nope"])):
        assert engine.run(Actor(30), (Target("t", 10 ** 6),), [req], LIMIT).status == "unsupported"


# ---------------------------------------------------------------- monster presets

def test_monster_snapshot_is_pinned_and_validated():
    snap, digest = monsters()
    levels = monster_stats.load(snap, digest)
    assert levels[50].damage == 130 and levels[50].armour == 400 and levels[50].evasion == 500
    with pytest.raises(ValueError):
        monster_stats.load(snap, "0" * 64)
    bad = copy.deepcopy(snap)
    bad["levels"][1]["level"] = 3
    with pytest.raises(ValueError):
        monster_stats.load(bad, content_hash(bad))


def test_preset_uses_client_values_and_monster_ot():
    levels = monster_stats.load(*monsters())
    preset = enemy_presets.natural(levels, cc.RULES, 50)
    assert preset.enemy == Enemy(armour=400, evasion=500)
    hit = preset.hit({"physical": 1, "chaos": F(2, 5)}, F(1, 2), crit_chance=5, hit_rate=2)
    assert dict(hit.damage) == {"physical": 65.0, "chaos": 26.0}
    assert (hit.accuracy, hit.crit_bonus) == (600, cc.RULES.monster_crit_bonus)  # 30, from Monster.ot
    assert preset.unapplied() == (("more_elemental_damage", 17),)
    with pytest.raises(ValueError):
        enemy_presets.natural(levels, cc.RULES, 61)
    with pytest.raises(ValueError):
        preset.hit({"fire": 1}, 0)


# ---------------------------------------------------------------- the score

def test_score_is_the_hit_times_the_rate_and_survival_uses_the_defences():
    s = scorer()
    got = s.score(build(nodes=(1,)), profile())
    assert got.status == "scored" and got.ranked and got.coverage == 1
    req = HitRequest(0, "fire", 1, "t", character=("Ranger", 50), nodes=(1,), items=(wear("Weapon 1", "bow1"),),
                     enemy=profile().enemy)
    out = s.replay.run(Actor(cs.MANA), (Target("t", 10 ** 12),), [req], cs.WINDOW_US)
    damage = sum(dict(out.hits[0].breakdown.after).values(), F(0))
    rate = F(10 ** 6, out.timed.bindings[0].duration_us)
    assert (got.damage, got.rate, got.dps) == (damage, rate, damage * rate)
    assert got.hit_pct == out.hits[0].breakdown.hit_pct and got.average_hit == damage * 100 / got.hit_pct
    life = class_base.character(s.index, "Ranger", 50, rewards=None)["Life"]
    pools = incoming.Defences(life, 0, 0, 7, (("fire", -60), ("cold", -60), ("lightning", -60)))
    want = incoming.survival(pools, profile().hit, 10.0, rules=s.rules)
    assert got.survival["ehp"] == cs._sig(want.ehp) and got.survival["survives"] == (not want.dies_before)
    assert got.rule == cs.RULE and got.pins == (("damage", "t"),)


def test_score_is_deterministic_and_the_digest_covers_the_result():
    s = scorer()
    a, b = s.score(build(nodes=(1, 2)), profile()), s.score(build(nodes=(1, 2)), profile())
    assert a == b and a.digest == b.digest != ""
    assert a.digest != s.score(build(nodes=(1,)), profile()).digest


def test_a_refused_hit_is_not_a_low_score():
    s = scorer()
    bad = s.score(build(items=()), profile())  # an attack with no weapon
    assert bad.status == "refused" and not bad.ranked and bad.dps is None and bad.reasons[0].startswith("hit: ")
    assert s.score(build(skill_level=2), profile()).status == "refused"


def test_coverage_counts_each_row_once_across_both_consumers():
    s = scorer()
    # node 1: damage (hit), 18: life (defence), 17: an unknown stat (refused) and damage; 16: strength (defence)
    got = s.score(build(nodes=(1, 16, 17, 18)), profile())
    applied = {(a[0], a[1]) for a in got.applied}
    assert ("passive:1", "Damage") in applied and ("passive:18", "Life") in applied and ("passive:16", "Str") in applied
    assert not [u for u in got.unapplied if (u[0], u[1]) in applied]  # nothing is both
    unread = {(r[0], r[1]) for r in got.refused}
    assert unread == {("passive:17", "some_unknown_stat")}
    units = len(got.applied) + len(got.unapplied) + len(unread)
    assert got.coverage == F(len(got.applied), units) and 0 < got.coverage < 1


def test_defence_read_coverage_does_not_count_a_local_armour_stat_the_defences_applied():
    stat = "local_base_physical_damage_reduction_rating"
    src = "item:Helmet:Mod"
    hit = ([], [(src, "Armour", "BASE", 50, "name not used by the hit")], [(src, stat, "item-local stat")], [])
    defence = ([(src, "Armour", "BASE", 50)], [], [], [])
    pinned = cs.coverage_of(hit, defence, [])
    opt_in = cs.coverage_of(hit, defence, [], defence_read=True)
    assert pinned[0] == F(1, 2) and pinned[5] == (1, 0, 1)  # the pinned rule counts the stat unread
    assert opt_in[0] == 1 and opt_in[5] == (1, 0, 0)
    # an applied row of the same name but another kind is not this stat's row
    inc = cs.coverage_of(([], [], [(src, stat, "item-local stat")], []), ([(src, "Armour", "INC", 50)], [], [], []), [],
                         defence_read=True)
    assert inc[5] == (1, 0, 1)
    # a refused local stat no consumer applied stays unread
    other = cs.coverage_of(([], [], [(src, stat, "item-local stat")], []), ([], [], [], []), [], defence_read=True)
    assert other[5] == (0, 0, 1)


def test_coverage_rule_is_named_and_validated():
    assert cs.COVERAGES == {"rows": "client-score/1", "defence-read": "client-score/1+defence-read",
                            "settled": "client-score/1+settled"}
    engine, costs = attack_engine()
    with pytest.raises(ValueError):
        cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, coverage="effect")
    got = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, coverage="defence-read").score(build(), profile())
    assert got.rule == "client-score/1+defence-read" and scorer().score(build(), profile()).rule == cs.RULE


def test_support_wording_has_its_own_rule_id_and_combines_with_defence_read():
    engine, costs = attack_engine()
    engine.support_wording = {"stat": ("against X",)}
    for coverage, want in (("rows", "client-score/1+support-wording"),
                           ("defence-read", "client-score/1+defence-read+support-wording")):
        got = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, coverage=coverage).score(build(), profile())
        assert got.rule == want
    assert cs.support_wording_hash({"a": ("x",)}) == cs.support_wording_hash({"a": ["x"]})
    assert cs.support_wording_hash({"a": ("x",)}) != cs.support_wording_hash({"a": ("y",)})


def test_a_build_below_the_threshold_is_refused_from_ranking_not_scored_low():
    s = scorer(threshold=F(95, 100))
    low = s.score(build(nodes=(1, 17)), profile())  # 17 carries an unknown stat
    assert low.status == "scored" and not low.ranked and low.reasons and "below threshold" in low.reasons[0]
    good = s.score(build(nodes=(1,)), profile())
    ranking, excluded, report = cs.rank([("low", 0, low), ("good", 0, good)])
    assert [i for i, _ in ranking] == ["good"] and set(excluded) == {"low"}
    assert "unsupported:0" in report.excluded["low"]  # the frontier's own exclusion
    assert cs.to_candidate("low", 0, low).obs[0].stat_dps is None


def test_ranking_is_by_dps_then_identity():
    s = scorer()
    a, b = s.score(build(nodes=(1,)), profile()), s.score(build(nodes=()), profile())
    ranking, _, _ = cs.rank([("b", 0, b), ("a", 0, a), ("c", 0, a)])
    assert [i for i, _ in ranking] == ["a", "c", "b"]
    with pytest.raises(ValueError):
        cs.rank([("a", 0, a), ("a", 0, a)])


def test_threshold_and_types_are_validated():
    engine, costs = attack_engine()
    with pytest.raises(ValueError):
        cs.ClientScorer(engine, costs, threshold=0.9)
    with pytest.raises(TypeError):
        scorer().score("build", profile())


# ---------------------------------------------------------------- support catalog v3 (typed-hit/8)

def v3_entry(eid, *mods, allowed=(), excluded=(), level=1):
    """A catalog v3 entry. mods: (stat, name, kind, value, types, tags, requires, part)."""
    rows = [{"stat": st, "name": n, "kind": k, "value": v, "types": t, "tags": list(tags), "requires": list(req),
             "part": part, "source": "grammar"} for st, n, k, v, t, tags, req, part in mods]
    return {"effect_id": eid, "level": level, "effect_row": 1, "level_row": 1, "stat_level_row": 1,
            "required": sorted({t for m in rows for t in m["tags"]}), "allowed": list(allowed), "excluded": list(excluded),
            "added": [], "mods": rows, "neutral": [], "ignored": [], "implicit": [], "cannot_crit": False}


MORE = v3_entry("SupMore", ("support_x_damage_+%_final", "Damage", "MORE", 30, None, (), (), None))
SPEED = v3_entry("SupSpeed", ("attack_speed_+%", "Speed", "INC", 25, None, ("Attack",), (), None))
ADDED = v3_entry("SupAdded", ("minimum_added_fire_damage", "AddedDamage", "BASE", 10, ("fire",), (), (), "minimum"),
                 ("maximum_added_fire_damage", "AddedDamage", "BASE", 20, ("fire",), (), (), "maximum"))
CONDITIONAL = v3_entry("SupVs", ("critical_strike_chance_+%_vs_immobilised_enemies", "CritChance", "INC", 100, None, (),
                                 ("vs_immobilised_enemies",), None))
COUNTED = v3_entry("SupPer", ("support_cast_speed_+%_per_num_unique_spells_cast_in_last_8_seconds", "Speed", "INC", 10,
                              None, (), ("per_num_unique_spells_cast_in_last_8_seconds",), None))
ELEMENTAL = v3_entry("SupElem", ("support_elemental_damage_+%_final", "Damage", "MORE", 40, ("cold", "fire", "lightning"),
                                 (), (), None))
ALL_V3 = (MORE, SPEED, ADDED, CONDITIONAL, COUNTED, ELEMENTAL)


def hit(engine, *supports, **kw):
    req = HitRequest(0, "fire", 1, "t", character=("Ranger", 50), items=(wear("Weapon 1", "bow1"),),
                     supports=tuple((e, 1) for e in supports), **kw)
    out = engine.run(Actor(30), (Target("t", 10 ** 6),), [req], LIMIT)
    assert out.status == "modeled", out.gaps
    return out


def test_v3_supports_select_typed_hit_8_and_a_snapshot_without_supports_stays_typed_hit_6():
    v3, _ = attack_engine(ALL_V3, "v3")
    v2, _ = attack_engine()
    assert (v3.rule, v2.rule) == ("typed-hit/8", "typed-hit/6")
    assert hit(v3).rule == "typed-hit/8"
    with pytest.raises(ValueError):  # v3 supports need the gear lexicon (typed-hit/6)
        args = sets(attack=True, mut=lambda d: d.update(schema="catalog.typed_damage/3", supports_catalog="v3", supports=[MORE],
                                                        crit=[{"effect_id": "fire", "level": 1, "part": 1, "attack_raw": 0,
                                                               "spell_raw": 0, "crit_raw": None}]))
        DamageReplay(*args, constants=cc.PAIR)


def test_v3_support_rows_go_through_the_character_model():
    engine, _ = attack_engine(ALL_V3, "v3")
    base = hit(engine).hits[0].breakdown
    more = hit(engine, "SupMore").hits[0].breakdown
    assert dict(more.after)["physical"] == dict(base.after)["physical"] * F(130, 100)
    assert ("support:SupMore", "Damage", "MORE", 30) in more.applied
    fast = hit(engine, "SupSpeed")
    assert fast.timed.bindings[0].duration_us < hit(engine).timed.bindings[0].duration_us
    added = hit(engine, "SupAdded").hits[0].breakdown
    assert dict((k, (lo, hi)) for k, lo, hi in added.ranges)["fire"] == (10 * 15000 / 10000 * 1, 20 * 15000 / 10000 * 1)
    elemental = hit(engine, "SupAdded", "SupElem").hits[0].breakdown
    assert dict(elemental.after)["fire"] == dict(added.after)["fire"] * F(140, 100)
    assert dict(elemental.after)["physical"] == dict(added.after)["physical"]  # not an elemental type


def test_v3_conditions_and_counts_apply_to_supports():
    engine, _ = attack_engine(ALL_V3, "v3")
    off = hit(engine, "SupVs").hits[0].breakdown
    assert any(u[0] == "support:SupVs" and u[4] == "requires vs immobilised enemies" for u in off.unapplied)
    on = hit(engine, "SupVs", conditions=frozenset({"vs immobilised enemies"})).hits[0].breakdown
    assert ("support:SupVs", "CritChance", "INC", 100) in on.applied and on.conditions == ("vs immobilised enemies",)
    assert on.base_crit_pct == 2 * off.base_crit_pct
    word = "per num unique spells cast in last 8 seconds"
    none = hit(engine, "SupPer").hits[0].breakdown
    assert any(u[4] == "count required" for u in none.unapplied)
    three = hit(engine, "SupPer", counts={word: 3}).hits[0].breakdown
    assert ("support:SupPer", "Speed", "INC", 30) in three.applied and three.counts == ((word, 3),)


def test_v3_support_row_with_a_tag_the_hit_lacks_is_unapplied():
    area = v3_entry("SupArea", ("support_area_concentrate_area_damage_+%_final", "Damage", "MORE", 30, None, ("Area",), (), None))
    engine, _ = attack_engine((area,), "v3")
    b = hit(engine, "SupArea").hits[0].breakdown
    assert ("support:SupArea", "Damage", "MORE", 30) not in b.applied
    assert any(u[0] == "support:SupArea" and u[4] == "scope: needs Area" for u in b.unapplied)


def test_typed_hit_8_is_selected_by_the_presence_of_v3_support_entries():
    with_supports, _ = attack_engine((MORE,), "v3")
    empty, _ = attack_engine((), "v3")
    assert (with_supports.rule, empty.rule) == ("typed-hit/8", "typed-hit/6")


def test_v3_cannot_crit_support_zeroes_crit_and_is_traced():
    quiet = {**v3_entry("SupQuiet", ("support_x_damage_+%_final", "Damage", "MORE", 30, None, (), (), None)),
             "cannot_crit": True, "implicit": ["global_cannot_crit"]}
    engine, _ = attack_engine((quiet, MORE), "v3")
    assert hit(engine, "SupMore").hits[0].breakdown.base_crit_pct > 0
    b = hit(engine, "SupQuiet").hits[0].breakdown
    assert (b.base_crit_pct, b.crit_pct) == (0, 0)
    assert b.modifiers[-1] == ("SupQuiet", 1, "global_cannot_crit", "FLAG", 1)


def test_v3_support_must_suit_the_skill_and_v2_entries_are_not_touched():
    engine, _ = attack_engine((v3_entry("SupSpell", ("support_x_damage_+%_final", "Damage", "MORE", 30, None, (), (), None),
                                        allowed=("Spell",)),), "v3")
    out = engine.run(Actor(30), (Target("t", 10 ** 6),), [HitRequest(
        0, "fire", 1, "t", character=("Ranger", 50), items=(wear("Weapon 1", "bow1"),), supports=(("SupSpell", 1),))], LIMIT)
    assert out.status == "unsupported" and "does not support" in out.gaps[0]
    assert not hit_supports.is_v3({"mods": [{"stat": "damage_+%", "kind": "INC", "value": 1}]})


def test_the_whole_build_score_takes_v3_supports_and_their_coverage():
    s = scorer(catalog="v3", supports=ALL_V3)
    plain = s.score(build(), bare())
    boosted = s.score(build(supports=(("SupMore", 1),)), bare())
    assert boosted.dps == plain.dps * F(130, 100)
    assert ("support:SupMore", "Damage", "MORE", 30) in boosted.applied
    gated = s.score(build(supports=(("SupVs", 1),)), bare())
    assert gated.coverage < 1 and any(u[0] == "support:SupVs" for u in gated.unapplied)


# ---------------------------------------------------------------- the #259 cleanup

def test_pob_row_is_test_tooling_now():
    from pob2opt.catalog import gear
    assert not hasattr(passives, "pob_row") and not hasattr(gear, "pob_row")


def test_an_enemy_that_deals_no_damage_gives_infinite_survival_and_still_a_digest():
    harmless = cs.EnemyProfile("harmless", Enemy(), incoming.Hit((("physical", 0.0),), 100, 0, 30, (), 0, 1.0), 10.0)
    got = scorer().score(build(), harmless)
    assert got.survival["ehp"] == float("inf") and got.survival["survives"] and got.digest


def test_survival_floats_are_rounded_so_interpreters_agree():
    import math
    assert cs._sig(510.25711793316674) == cs._sig(510.2571179331667) == 510.257117933
    assert cs._sig(math.inf) == math.inf and cs._sig(0.0) == 0.0
    got = scorer().score(build(), profile())
    for key in ("ehp", "hits", "total_hits", "time_to_death"):
        assert got.survival[key] == cs._sig(got.survival[key])


def replayed_uses(s, seconds):
    """Casts the replay itself makes when the skill is requested every 100 ms for `seconds`."""
    reqs = [HitRequest(i * 100_000, "fire", 1, "t", character=("Ranger", 50), items=(wear("Weapon 1", "bow1"),))
            for i in range(seconds * 10)]
    out = s.replay.run(Actor(cs.MANA), (Target("t", 10 ** 12),), reqs, seconds * 1_000_000 + 1)
    assert out.status == "modeled", out.gaps
    return sum(1 for r in out.result.trace if r.kind == "cast")


def test_a_cooldown_sets_the_rate_not_the_action_time():
    s = scorer(cooldown=(4_000_000, 1))
    got = s.score(build(), bare())
    # one use holds the next back for the cooldown, rounded up to the 33 ms tick (4.026 s), not 1 / action time (0.5 s)
    assert got.rate == F(10 ** 6, 4_026_000)
    assert replayed_uses(s, 40) == 10  # 40 s / 4.026 s, the first at 0
    assert replayed_uses(s, 200) / 200 == pytest.approx(float(got.rate), abs=0.005)
    free = scorer().score(build(), bare())
    assert free.rate == 2 and got.dps == got.damage * got.rate


def test_stored_uses_do_not_raise_the_sustained_rate():
    s = scorer(cooldown=(4_000_000, 3))
    got = s.score(build(), bare())
    assert got.rate == F(1, 4)
    # the opening burst (3 stored uses) is the only difference from one use per cooldown
    assert replayed_uses(s, 40) > 40 // 4
    assert replayed_uses(s, 400) / 400 == pytest.approx(0.25, abs=0.01)


def test_chaos_inoculation_removes_chaos_from_the_enemy_hit_in_survival(monkeypatch):
    """A keystone immunity (#258) is not a resistance: the chaos part of the enemy hit is not taken."""
    s = scorer()
    real = cs.defences

    def immune(*a, **k):
        return {**real(*a, **k), "keystones": {"flags": ["chaos_immune"], "immune": ["chaos"]}}
    plain = s.score(build(nodes=(1,)), profile())
    monkeypatch.setattr(cs, "defences", immune)
    got = s.score(build(nodes=(1,)), profile())
    enemy = profile()
    assert dict(enemy.hit.damage).get("chaos")
    kept = cs.replace(enemy.hit, damage=tuple((k, v) for k, v in enemy.hit.damage if k != "chaos"))
    d = real(s.index, "Ranger", 50, (1,), (wear("Weapon 1", "bow1"),), s.passives, s.gear, -60, None, s.weapons, s.armour,
             frozenset(), {}, (), s.replay.jewel_index)
    pools = incoming.Defences(d["Life"], d["EnergyShield"], d["Armour"], d["Evasion"],
                              tuple((n.lower(), r["capped"]) for n, r in d["resistances"].items() if r["capped"]))
    want = incoming.survival(pools, kept, 10.0, rules=s.rules)
    assert got.survival["ehp"] == cs._sig(want.ehp) and got.survival["ehp"] != plain.survival["ehp"]


def test_an_immunity_in_the_standard_mode_leaves_the_size_of_the_hit_and_never_lowers_the_ehp(monkeypatch):
    """The enemy hit keeps its chaos part, the build takes nothing of it, and the EHP counts it (#388)."""
    from pob2opt.evaluation import modes
    s, real = modes.set_mode(scorer()), cs.defences
    enemy = profile()
    plain = s.score(build(nodes=(1,)), enemy)
    monkeypatch.setattr(cs, "defences", lambda *a, **k: {**real(*a, **k), "keystones": {"flags": ["chaos_immune"], "immune": ["chaos"]}})
    probe = {}
    got = s._score(build(nodes=(1,)), enemy, probe)
    whole = sum(v for _, v in enemy.hit.damage)
    assert got.survival["ehp"] == pytest.approx(got.survival["total_hits"] * whole) and got.survival["ehp"] > plain.survival["ehp"]
    assert probe["enemy_hit"].damage == enemy.hit.damage and incoming.taken_per_hit(probe["pools"], enemy.hit, rules=s.rules).taken["chaos"] == 0
    assert got.survival["immune"] == ("chaos",) and "immune" not in plain.survival
    only = cs.replace(enemy, hit=cs.replace(enemy.hit, damage=(("chaos", 50),)))
    assert s.score(build(nodes=(1,)), only).survival["ehp"] == float("inf")
    assert scorer().score(build(nodes=(1,)), only).status == "refused"  # the minimal scorer keeps its rule, and its digest


@pytest.mark.parametrize("resist", [0, 60, 75, 90])
def test_an_immunity_is_worth_at_least_any_resistance(resist):
    from pob2opt.combat.incoming import Defences, Hit, immune, survival
    rules = scorer().rules
    hit = Hit((("physical", 100), ("fire", 100), ("chaos", 40)), 1000, 5, 130, (), 0, 1.0)
    pools = Defences(1000, 0, 0, 0, (("chaos", resist),))
    assert survival(immune(pools, ("chaos",)), hit, 10.0, rules=rules).ehp >= survival(pools, hit, 10.0, rules=rules).ehp
    shifted = immune(incoming.mitigated(pools, taken=(("chaos", 0.5), ("fire", 0.5))), ("chaos",))
    assert dict(shifted.taken) == {"chaos": 0, "fire": 0.5}
