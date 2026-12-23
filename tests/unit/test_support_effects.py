"""Support effects (opt-in, #379): the plan of a skill's supports, the stats it gives other models, and `score_supported`."""
import dataclasses
import functools
import json
import sys
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402
import test_stun as stun_tests  # noqa: E402
from test_crowd_control import RULES as CONTROL_RULES  # noqa: E402
from test_ailments import snap as ailment_snap  # noqa: E402
from test_client_score import ALL_V3, attack_engine, bare, build  # noqa: E402
from test_dot_rules import snapshot as dot_snapshot  # noqa: E402
from test_elemental_ailments import SNAP as ELEMENTAL  # noqa: E402
from test_leech import SNAP as LEECH  # noqa: E402

from pob2opt.catalog import action_stats, dot_rules as dot_catalog, elemental_ailments  # noqa: E402
from pob2opt.catalog.support_effects import DRAWBACKS, SCHEMA, SHAPE, SHAPE_UP, VOCAB, load  # noqa: E402
from pob2opt.combat import client_hits, crowd_control, dot_rules, elemental as em, stun as sm, support_effects as se, support_pace, support_stats  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402
from pob2opt.evaluation import support_score  # noqa: E402
from pob2opt.evaluation.support_score import Scenario  # noqa: E402

RULES = {"exposure_points": 30, "exposure_less": {"magic": 15, "rare": 30, "unique": 50},
         "arcane_surge_cast_speed": 15, "repeat_time_pct": 5, "recently_s": 4,
         "vampiric_physical_more": 30, "vampiric_life_leech": 30, "mysticism_spell_damage_more": 15,
         "ancestral_boost_more": 30, "ancestral_strike_echoes": 2, "clone_echo_less": 50}


def support(*stats, added=(), allowed=(), excluded=(), weapons=(), cost_pct=100, gems_only=False, **level):
    return {"allowed": list(allowed), "excluded": list(excluded), "added": list(added), "weapons": list(weapons), "gems_only": gems_only,
            "levels": {"1": {"stats": [list(s) for s in stats], "cost_pct": cost_pct, **level}}}


def snapshot(**supports):
    return {"schema": SCHEMA, "rules": RULES, "stats": sorted(VOCAB), "supports": supports, "rows": {}, "sources": {}}


def gems(**extra):
    """The gem levels snapshot of the supports A to H; extra: more fields of some."""
    return {"gems": {n: {"family": [n], **extra.get(n, {})} for n in "ABCDEFGH"}, "runeforged_limits": [[1, 1], [50, 2]]}


def plan(*stats, tags=("Attack", "Damage"), seconds=None, distance_dm=None, others=(), **kw):
    data = snapshot(A=support(*stats, **kw), **{o: support() for o in others})
    return se.plan(data, frozenset(tags), (("A", 1), *((o, 1) for o in others)), (), distance_dm, seconds)


# ---------------------------------------------------------------- the plan

def test_a_support_that_changes_who_uses_the_skill_or_when_is_refused():
    for added in ("Triggered", "UsedByProxy", "HasUsageCondition", "Trap"):
        with pytest.raises(ValueError, match="changes who uses the skill"):
            plan(added=(added,))
    with pytest.raises(ValueError, match="changes who uses the skill"):
        plan(("skill_disabled_unless_cloned", 2))
    with pytest.raises(ValueError, match="weapon"):
        plan(weapons=("Bow",))
    plan(("skill_unusable_until_moved_X_distance", 100), added=("HasUsageCondition",))
    with pytest.raises(ValueError, match="cannot support"):
        plan(allowed=("Spell",))
    with pytest.raises(ValueError, match="cannot support"):
        plan(excluded=("Attack",))


def test_a_type_one_support_adds_lets_another_support_the_skill():
    data = snapshot(A=support(added=("Cooldown",)), B=support(allowed=("Cooldown",)))
    assert "Cooldown" in se.eligible(data, {"Attack"}, (("A", 1), ("B", 1)))
    with pytest.raises(ValueError, match="B"):
        se.eligible(data, {"Attack"}, (("B", 1),))


def test_the_supports_the_client_does_not_let_a_build_hold_are_refused(make):
    sc = make(**{n: support() for n in "ABCDEFGH"})
    sc.gems = gems(A={"family": ["X", "Y"]}, B={"family": ["Y"]}, D={"single": True}, E={"runeforged": True}, F={"runeforged": True},
                   G={"runeforged": True})

    def reasons(*ids, **kw):
        return " ".join(sc.score_supported(build(supports=tuple((i, 1) for i in ids), **kw), bare(), Scenario(enemy_level=50)).reasons)
    assert "A and B are both of the support family Y" in reasons("A", "B") and "C is listed twice" in reasons("C", "C")
    assert "7 supports" in reasons("A", "C", "D", "E", "F", "H", "B") and "3 runeforged" in reasons("E", "F", "G", level=60)
    out = sc.score_supported(build(supports=(("D", 1),)), bare(), Scenario(enemy_level=50, persistent=(("D", 1),)))
    assert "copies" in out.reasons[0]
    assert score(sc, "A", "C", "D").status == "scored"


def test_a_global_support_of_persistent_skills_is_used_once(make):
    sc = make(A=support(("support_clarity_mana_regeneration_rate_+%", 30)))
    sc.gems = gems(A={"single": True})
    out = sc.score_supported(build(), bare(), Scenario(enemy_level=50, persistent=(("A", 1), ("A", 1))))
    assert out.status == "refused" and "A: 2 copies" in out.reasons[0]


def test_the_limits_count_over_every_skill_of_the_build_in_one_call(make, monkeypatch):
    from pob2opt.combat import gem_levels
    from pob2opt.evaluation import support_score
    calls, real = [], gem_levels.socketing
    monkeypatch.setattr(gem_levels, "socketing", lambda snap, skills, raw, level: calls.append(skills) or real(snap, skills, raw, level))
    sc = make(D=support(), E=support())
    main = build(supports=(("D", 1),), reservations=(SimpleNamespace(effect="aura", supports=(("E", 1),)), SimpleNamespace(effect="fire", supports=(("D", 1),))))
    sc.gems = gems(D={"single": True}, E={"single": True})
    assert support_score._socketing(sc, main, Scenario(enemy_level=50)) == []  # the main skill named again is one skill
    assert "E: 2 copies" in support_score._socketing(sc, main, Scenario(enemy_level=50, persistent=(("E", 1),)))[0]
    assert len(calls) == 2 and [effect for effect, _ in calls[0]] == ["fire", "aura"]


def test_gem_levels_need_the_type_and_the_number_of_supports():
    assert plan(("supported_active_skill_gem_level_+", 2)).level == 2
    assert plan(("supported_fire_skill_gem_level_+", 1)).level == 0
    assert plan(("supported_fire_skill_gem_level_+", 1), tags=("Attack", "Fire")).level == 1
    assert plan(("supported_active_skill_gem_level_+_if_one_other_support", 1)).level == 0
    assert plan(("supported_active_skill_gem_level_+_if_one_other_support", 1), others=("B",)).level == 1


def test_a_stat_of_declared_seconds_is_capped_and_needs_the_time():
    stats = (("support_unmoving_damage_+%_final_per_250_ms_stationary", 3), ("support_unmoving_damage_multiplier_cap", 20))
    assert [r["value"] for r in plan(*stats, seconds={"stationary": 1}).hit.rows] == [12]
    assert [r["value"] for r in plan(*stats, seconds={"stationary": 9}).hit.rows] == [20]
    none = plan(*stats)
    assert not none.hit.rows and any("not declared" in u[2] for u in none.hit.unread)


def test_a_stat_outside_the_vocabulary_is_named_unread():
    assert ("support:A", "some_new_stat", "no channel in the support vocabulary") in plan(("some_new_stat", 1)).hit.unread


def test_aftershocks_and_echoes_are_hits_of_a_use():
    p = plan(("slam_aftershock_chance_%", 25), ("chance_to_aftershock_+%_per_250_ms_attack_time", 10))
    assert se.hit_count(p, {"Attack"}, F(1))[0] == 1 + F(25, 100) * F(140, 100)
    assert se.hit_count(p, {"Spell"}, F(1))[0] == 1
    assert se.hit_count(plan(("support_slam_chance_for_two_additional_aftershocks_%", 50)), {"Attack"}, F(1))[0] == 2
    longer = plan(("support_slam_chance_for_two_additional_aftershocks_%", 50), ("chance_to_aftershock_+%_per_250_ms_attack_time", 10))
    assert se.hit_count(longer, {"Attack"}, F(1))[0] == 1 + F(140, 100) and len(se.hit_count(longer, {"Attack"}, F(1))[1]) == 2
    assert se.hit_count(plan(("support_spell_echo_number_of_echo_cascades", 1)), {"Spell"}, F(1))[0] == 2


# ---------------------------------------------------------------- the stats of the other models

def test_each_ailment_stat_has_one_reader_that_applies_it_once():
    """Shock, Chill, Freeze and Electrocute stats of supports are read by the elemental model, Bleeding, Poison, Ignite and Withered stats by
    the damage over time rules; neither the hit rows nor the stun model take them too."""
    for stat, (channel, models, _) in VOCAB.items():
        if channel != "model" or not set(models) & {"ailments", "elemental"}:
            continue
        row = ("support:A", stat, 10)
        got = plan(row[1:])
        assert row in got.raw and row not in got.stats and not got.hit.rows, stat
        assert stat not in support_stats.side() and row not in sm.read_stats(stun_tests.SNAP, got.raw).consumed
        assert (stat in dot_catalog.VOCAB) == ("ailments" in models), stat
        assert (stat in elemental_ailments.VOCAB) == ("elemental" in models), stat


def test_a_shared_more_factor_reaches_each_elemental_ailment_once():
    for stat, role, names in (("support_conduction_chance_to_shock_+%_final", "chance_more", ("shock",)),
                              ("support_winterblast_chill_effect_+%_final", "effect_more", ("chill",)),
                              ("support_hypothermia_hit_damage_freeze_multiplier_+%_final", "buildup_more", ("freeze",)),
                              ("active_skill_electrocute_duration_+%_final", "duration_more", ("electrocute",))):
        row = ("support:A", stat, 40)
        inp = em.read_stats(plan(row[1:]).raw)
        assert inp.consumed == [row]
        for final in ("chance_more", "damage_more", "effect_more", "duration_more", "buildup_more"):
            for ailment, values in getattr(inp, final).items():
                assert values == ([40] if final == role and ailment in names else []), (stat, final, ailment)


def test_each_stat_of_the_stun_score_has_one_reader():
    """The client's functions (`combat.crowd_control`) read the final multipliers, flags and Culling Strikes, `support_stats` the others."""
    for stat, (channel, args, _) in VOCAB.items():
        if channel != "side" or stat in stun_tests.SNAP["stats"]:
            continue
        rows = [("support:A", stat, 10)]
        control = crowd_control.read(rows, frozenset({"Attack"}), True, crowd_control.Scenario(rarity="rare"))["used"]
        assert (rows[0] in control) == (args[1] == "control") == (stat not in support_stats.side()), stat


def test_every_side_stat_has_a_role_the_stun_model_knows():
    for stat in support_stats.side():
        rows = [("support:A", stat, 10)]
        assert rows[0] in sm.read_stats(stun_tests.SNAP, rows).consumed, stat
        assert not sm.read_stats(stun_tests.SNAP, [("item:x", stat, 10)]).consumed


def test_a_support_whose_drawback_is_not_scored_is_refused():
    for stat in DRAWBACKS:
        with pytest.raises(ValueError, match="drawback that is not scored"):
            plan((stat, 10), ("damage_+%", 90))
        assert DRAWBACKS[stat] in se.refusal((), (stat,))
    assert not (set(DRAWBACKS) | set(SHAPE_UP)) & set(VOCAB)


@pytest.fixture
def make(monkeypatch):
    monkeypatch.setattr(tcs, "DamageReplay", functools.partial(tcs.DamageReplay, round3=True))

    def scorer(cooldown=None, **supports):
        engine, costs = attack_engine(ALL_V3, "v3", cooldown=cooldown)
        sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, ailments=ailment_snap(), stun=stun_tests.SNAP, leech=LEECH)
        sc.elemental = ELEMENTAL
        sc.actions = {"schema": action_stats.SCHEMA, "rules": CONTROL_RULES, "stats": [], "effects": {}, "supports": {}}
        dots = dot_snapshot()
        sc.dot_rules = dot_catalog.load(dots, content_hash(dots))
        sc.gems = gems()
        sc.support_effects = snapshot(**supports)
        return sc
    return scorer


def score(sc, *ids, scn=None, **kw):
    out = sc.score_supported(build(supports=tuple((i, 1) for i in ids), **kw), bare(), scn or Scenario(enemy_level=50))
    assert out.status == "scored", out.reasons
    return out


def test_no_support_gives_the_hit_dps_and_the_default_score_keeps_its_digest(make):
    sc, plain = make(), make()
    plain.support_effects = None
    out = score(sc)
    levelled = build(enemy_level=50)
    assert out.hit_dps == sc.score(levelled, bare()).dps == out.supported.dps
    assert sc.score(levelled, bare()).digest == plain.score(levelled, bare()).digest
    with pytest.raises(ValueError, match="support effects snapshot"):
        plain.score_supported(build(), bare(), Scenario(enemy_level=50))


def test_a_refused_support_refuses_the_score_and_names_it(make):
    out = make(A=support(weapons=(1,))).score_supported(build(supports=(("A", 1),)), bare(), Scenario(enemy_level=50))
    assert out.status == "refused" and "A" in out.reasons[0]
    bare_scorer = make()
    bare_scorer.leech = None
    out = bare_scorer.score_supported(build(), bare(), Scenario(enemy_level=50))
    assert out.status == "refused" and "lacks the snapshots" in out.reasons[0] and out.reasons[0].endswith(": leech")
    out = make().score_supported(build(supports=(("Nope", 1),)), bare(), Scenario(enemy_level=50))
    assert out.status == "refused" and "Nope" in out.reasons[0]


def test_a_culling_strike_of_a_support_and_of_an_item_count_once(make):
    stat, other = "culling_strike_vs_rare_or_unique_enemy", "kill_enemy_on_hit_if_under_10%_life"
    sc = make(A=support((stat, 1)))
    normal, plain = score(sc, "A"), score(sc, scn=Scenario(enemy_level=50, rarity="unique"))
    assert normal.kill_dps == normal.dps and ("support:A", stat, 1, "the enemy is not rare or unique") in normal.skipped
    for extra in ((), (("item:x", other, 1),)):
        unique = score(sc, "A", scn=Scenario(enemy_level=50, rarity="unique"), extra_stats=extra)
        assert unique.kill_dps == unique.dps * 100 / 95 and unique.dps == plain.dps and ("support:A", stat, 1) in unique.consumed
    assert score(sc, scn=Scenario(enemy_level=50, rarity="unique"), extra_stats=(("item:x", other, 1),)).kill_dps == plain.dps * 100 / 95


def test_no_support_levels_are_added_to_a_level_that_holds_them(make):
    sc = make(A=support(("supported_active_skill_gem_level_+", 0)), B=support(("supported_active_skill_gem_level_+", 3)))
    row = ("support:B", "supported_active_skill_gem_level_+", 3)
    out = score(sc, "B", level_final=True)
    assert out.skill_level == build().skill_level and out.dps == score(sc, "A", level_final=True).dps
    assert row not in out.consumed and any(r[:3] == row and "level_final" in r[3] for r in out.skipped)


def test_a_poison_support_adds_ailment_damage(make):
    sc = make(A=support(("base_chance_to_poison_on_hit_%", 100)), B=support(("base_chance_to_poison_on_hit_%", 100),
                                                                           ("support_deadly_poison_poison_effect_+%_final", 50)))
    none, a, b = score(sc), score(sc, "A"), score(sc, "B")
    assert none.ailment_dps == 0 < a.ailment_dps
    assert abs(b.ailment_dps / a.ailment_dps - F(3, 2)) < F(1, 10 ** 6)
    assert ("support:B", "support_deadly_poison_poison_effect_+%_final", 50) in b.consumed
    assert b.dps == b.hit_dps * b.damage_taken_multiplier * (1 - b.player_stunned) + b.ailment_dps


def test_the_hits_that_consume_a_freeze_deal_their_bonus_in_the_supported_score(make):
    eat = ("item:x", "active_skill_consume_enemy_freeze_to_gain_damage_+%_final", 200)
    sc, scn = make(), Scenario(enemy_level=50, elemental=em.Scenario(enemy_level=50, supplied=(("freeze", F(1, 10)),)))
    plain, out = score(sc, scn=scn), score(sc, scn=scn, extra_stats=(eat,))
    assert out.hit_dps == plain.hit_dps * F(11, 10) and out.dps == plain.dps * F(11, 10)


def test_a_stunned_enemy_hits_less_often_in_the_survival(make):
    stat = "support_overpower_hit_damage_stun_multiplier_+%_final"
    sc = make(A=support((stat, 400)))
    none, more = score(sc), score(sc, "A")
    assert more.dps == none.dps and more.enemy_output_factor < none.enemy_output_factor <= 1
    assert more.survival["time_to_death"] > none.survival["time_to_death"]
    assert more.survival["total_hits"] == none.survival["total_hits"]
    for out in (none, more):
        assert abs(out.survival["enemy_hit_rate"] / (bare().hit.hit_rate * float(out.enemy_output_factor)) - 1) < 1e-9
        assert abs(out.survival["time_to_death"] * out.survival["enemy_hit_rate"] / out.survival["total_hits"] - 1) < 1e-9


def test_leech_of_a_support_reaches_the_recovery(make):
    sc = make(A=support(("base_life_leech_from_physical_attack_damage_permyriad", 500)))
    row = ("support:A", "base_life_leech_from_physical_attack_damage_permyriad", 500)
    out = score(sc, "A")
    assert row in out.consumed
    assert out.survival["recovery"] != score(sc).survival["recovery"]


def test_a_drawback_of_reach_keeps_the_score_from_being_ranked(make):
    sc = make(A=support(("support_concentrated_effect_skill_area_of_effect_+%_final", -50)), B=support(("projectiles_nova", 1)))
    for one in "AB":
        out = score(sc, one)
        assert not out.ranked and any("drawback" in r for r in out.reasons)
    assert not any("drawback" in r for r in score(sc).reasons) and SHAPE


def test_two_buffs_add_their_gains_in_one_hit(make):
    gain = ("support_charged_shots_%_damage_to_gain_as_lightning", 100), ("support_charged_shots_applies_every_X_shots", 2)
    sc = make(A=support(*gain), B=support(*gain))
    none, one, two = score(sc), score(sc, "A"), score(sc, "A", "B")
    single, both = one.hit_dps / none.hit_dps - 1, two.hit_dps / none.hit_dps - 1
    assert single > 0 and both == pytest.approx(float(2 * single), rel=1e-6)  # not (1 + single) squared - 1


def test_the_boost_of_one_use_each_interval_takes_whole_uses(make):
    sc = make(A=support(("support_vampiric_strikes_empower_after_x_ms", 1000)))
    none = score(sc)
    period = 1 / none.supported.rate
    share, slower = support_pace.boost(period, 1, F(13, 10))
    got = score(sc, "A")
    assert got.buffs[0]["uptime"] == share and 1 / share == int(1 / share)
    assert got.hit_dps == pytest.approx(float(none.hit_dps * slower * (1 + share * F(3, 10))), rel=1e-3)


def test_exposure_is_not_added_when_the_build_declares_it(make):
    stat = "inflict_exposure_for_x_ms_on_shock"
    sc = make(A=support((stat, 4000)))
    out = score(sc, "A")
    assert [b["stat"] for b in out.buffs] == [stat] and out.buffs[0]["uptime"] == 0  # a physical attack never shocks
    assert (("support:A", stat, 4000, "the event never happens")) in out.skipped


FIST = (("ancestral_slam_interval_duration", 5000), ("support_ancestral_slam_big_hit_max_count", 1))
CALL = (("ancestral_call_spirit_strike_interval_ms", 5000), ("support_ancestral_call_strike_is_ancestral_boosted", 1))


def with_types(monkeypatch, sc, *types):
    tags = sc.replay.skill_tags
    monkeypatch.setattr(sc.replay, "skill_tags", lambda skill: (frozenset(tags(skill)) - {"Strike"}) | set(types))


@pytest.mark.parametrize("hit_rules", [False, True])
def test_an_ancestral_boost_is_more_damage_or_echoes_of_a_strike_once(make, monkeypatch, hit_rules):
    sc = make(A=support(*FIST), B=support(*FIST, ("double_ancestral_boost_effect", 1)), C=support(*CALL), D=support(("strikes_are_ancestrally_boosted", 1)),
              E=support(FIST[0]), F=support(CALL[0], (CALL[1][0], 0)))
    sc.replay.hit_rules = hit_rules
    with_types(monkeypatch, sc, "Slam", "Strike")
    plain = score(sc).dps
    monkeypatch.setattr(client_hits, "double_damage", lambda *_: (100, []))
    none = score(sc)
    assert none.dps == plain * (2 if hit_rules else 1)  # the opt-in rules are in the hit
    uses = 5 * none.supported.rate
    assert uses.denominator == 1 and none.assumptions == ()
    for one, gain in (("A", F(3, 10)), ("B", F(6, 10)), ("C", 1)):  # two Echoes with half the damage
        # the boost of one use is spread over all of them, and whole damage rounds that mean: a step of this small hit
        assert score(sc, one).dps == pytest.approx(float(none.dps * (1 + gain / uses)), rel=2e-3 if hit_rules else 1e-3), one
    always = score(sc, "D")
    assert any("counts as 50% of a full hit" in text for text, _ in always.assumptions)
    assert always.dps == pytest.approx(float(2 * none.dps)) and always.assumptions[0][1] == pytest.approx(float(none.dps))
    assert score(sc, "D", scn=Scenario(enemy_level=50, overlap=F(1, 2))).dps == pytest.approx(float(none.dps * F(3, 2)))
    for off in ("E", "F"):  # the client asks for the count and for the flag
        got = score(sc, off)
        assert got.dps == none.dps and any("needs support_ancestral" in r[3] for r in got.skipped)


def test_one_ancestral_boost_at_a_time_and_echoes_only_of_a_strike(make, monkeypatch):
    sc = make(A=support(*FIST), D=support(("strikes_are_ancestrally_boosted", 1)), C=support(FIST[0], (FIST[1][0], 2)))
    with_types(monkeypatch, sc, "Slam", "Strike")

    def reason(*ids):
        out = sc.score_supported(build(supports=tuple((i, 1) for i in ids)), bare(), Scenario(enemy_level=50))
        assert out.status == "refused"
        return out.reasons[0]
    assert "one Ancestral Boost at a time" in reason("A", "D") and "stored boost" in reason("C")
    with_types(monkeypatch, sc, "Slam")
    assert "no Strike" in reason("D")


PACED = (("support_measured_speed_attack_speed_+%_final_per_stack", 5), ("support_measured_speed_maximum_stacks", 6),
         ("support_measured_speed_disabled_ms", 1000))
SPIRITS = (("skill_has_spectral_arrows", 1), ("support_spectral_arrows_damage_+%_final_with_spectral_projectiles", -20),
           ("support_spectral_arrows_damage_+%_final_with_non_spectral_projectiles", -50), ("support_spectral_arrows_base_duration_ms", 500),
           ("support_spectral_arrows_delay_between_projectiles_ms", 100), ("support_spectral_arrows_maximum_spectral_arrows", 6))


def test_a_spectral_projectile_is_a_second_hit_and_each_damage_stat_counts_once(make):
    sc = make(A=support(*SPIRITS))
    row = {"name": "Damage", "kind": "MORE", "part": None, "types": None, "tags": []}  # as the real snapshot holds the two damage stats
    sc.support_effects["rows"] = {"A": {s: {**row, "requires": [w]} for s, w in zip((SPIRITS[1][0], SPIRITS[2][0]), ("with spectral projectiles", "with non spectral projectiles"))}}
    none, got = score(sc), score(sc, "A")
    more, slower = support_pace.spectral(1 / none.supported.rate, F(1, 2), F(1, 10), 6, F(80, 50))
    assert more == F(13, 5)
    assert got.dps == pytest.approx(float(none.dps * F(1, 2) * more * slower), rel=2e-3)
    assert {s for _, s, _ in got.consumed} >= {s for s, _ in SPIRITS} - {SPIRITS[2][0]}
    (text, without), (size, _) = got.assumptions
    assert "160% of a full hit" in size
    assert got.hits_per_use == more and got.pace == slower
    assert "Spectral" in text and without == pytest.approx(float(none.dps / 2), rel=2e-3)
    for wording, share in (("with spectral projectiles", 0.8), ("with non spectral projectiles", 0.5)):  # a declared one: only that hit
        one = score(sc, "A", conditions=frozenset({wording}))
        assert one.dps == pytest.approx(float(none.dps) * share, rel=2e-3)
    sc.support_effects["supports"]["B"] = support(*PACED)  # its pace changes from use to use
    out = sc.score_supported(build(supports=(("A", 1), ("B", 1))), bare(), Scenario(enemy_level=50))
    assert out.status == "refused" and "changes the pace" in out.reasons[0]
    with pytest.raises(ValueError, match="lacks"):
        plan(*SPIRITS[:3])
    with pytest.raises(ValueError, match="deals no damage"):
        plan(*((s, -100 if "non_spectral" in s else v) for s, v in SPIRITS))


def test_a_support_for_some_weapon_classes_needs_one_of_them(make):
    data = snapshot(A=support(weapons=("Bow", "Spear")))
    assert se.eligible(data, {"Attack"}, (("A", 1),), "Bow")
    for worn in (None, "Claw"):
        with pytest.raises(ValueError, match="weapon of the class Bow or Spear"):
            se.eligible(data, {"Attack"}, (("A", 1),), worn)
    sc = make(A=support(("slam_aftershock_chance_%", 40)))
    worn = support_score._weapon(sc, build())
    assert worn == next(w["class_id"] for w in sc.weapons if w["base_id"] == build().items[0]["base_id"])
    sc.support_effects["supports"]["A"]["weapons"] = [worn]
    assert score(sc, "A").dps == score(sc).dps * F(7, 5)


def test_a_skill_that_needs_standing_still_or_moving_first(make):
    still = support(("skill_cannot_be_used_unless_stationary_for_X_ms", 1500), added=("HasUsageCondition",))
    move = support(("skill_unusable_until_moved_X_distance", 100), added=("HasUsageCondition",))
    sc = make(A=still, B=move, C=support(*PACED))
    none = score(sc)
    assert score(sc, "A", scn=Scenario(enemy_level=50, seconds=(("stationary", 1.5),))).dps == none.dps
    for ids, scn, text in (("A", Scenario(enemy_level=50, seconds=(("stationary", 1),)), "stationary"), ("B", Scenario(enemy_level=50), "move_speed"),
                           ("BC", Scenario(enemy_level=50, move_speed=5), "changes the pace")):
        out = sc.score_supported(build(supports=tuple((i, 1) for i in ids)), bare(), scn)
        assert out.status == "refused" and text in out.reasons[0]
    period = 1 / none.supported.rate
    sc.mana = True
    slowly, fastly = (score(sc, "B", scn=Scenario(enemy_level=50, move_speed=v)) for v in (5, 10))
    slow, fast = slowly.dps, fastly.dps
    assert slowly.hits_per_use == 1 and slowly.pace == period / (period + 2) and slowly.supported.rate == none.supported.rate * slowly.pace
    cost = [x.survival["mana"]["cost_per_second"] for x in (score(sc), slowly, fastly)]  # fewer uses cost less mana
    assert cost[0] > 0 and cost[1:] == [pytest.approx(cost[0] * float(x.pace)) for x in (slowly, fastly)]
    assert slow == pytest.approx(float(none.dps * period / (period + 2))) and fast == pytest.approx(float(none.dps * period / (period + 1)))
    with pytest.raises(ValueError, match="move_speed"):
        Scenario(enemy_level=50, move_speed=0)


def test_a_channelled_skill_that_needs_a_move_first_is_refused(make, monkeypatch):
    sc = make(B=support(("skill_unusable_until_moved_X_distance", 100), added=("HasUsageCondition",)), D=support(*FIST))
    with_types(monkeypatch, sc, "Channel", "Slam")
    out = sc.score_supported(build(supports=(("B", 1),)), bare(), Scenario(enemy_level=50, move_speed=5))
    assert out.status == "refused" and "channelled skill" in out.reasons[0]
    assert any("counts as one use for the boost" in text for text, _ in score(sc, "D").assumptions)


@pytest.mark.parametrize("spirit", [-20, -30, -50])
def test_the_spectral_damage_row_counts_as_read_whatever_its_value(make, spirit):
    """The hit rules leave the row out for its condition; the loss of the skill's own projectile has another value, the same, or none."""
    for own in (0, -50):
        stats = tuple((s, {SPIRITS[1][0]: spirit, SPIRITS[2][0]: own}.get(s, v)) for s, v in SPIRITS)
        sc = make(A=support(*stats))
        row = {"name": "Damage", "kind": "MORE", "part": None, "types": None, "tags": []}
        sc.support_effects["rows"] = {"A": {s: {**row, "requires": [w]} for s, w in ((SPIRITS[1][0], "with spectral projectiles"), (SPIRITS[2][0], "with non spectral projectiles"))}}
        got = score(sc, "A")
        assert got.ranked and got.coverage == 1, (own, got.reasons)
        assert any("not as a hit of its own size" in text for text, _ in got.assumptions) == (spirit != own)
        for wording in ("with spectral projectiles", "with non spectral projectiles"):
            assert score(sc, "A", conditions=frozenset({wording})).coverage < 1  # the build declares one projectile: the other row is not read


def test_the_spectral_damage_row_is_found_by_its_condition_not_its_value():
    @dataclasses.dataclass(frozen=True)
    class Read:
        applied: tuple
        unapplied: tuple
    p = plan(*((s, -30 if "damage" in s else v) for s, v in SPIRITS))
    rows = [("support:A", "Damage", "MORE", -30, "requires " + w) for w in ("enemy Bleeding", "with spectral projectiles")]
    got = support_score._spectral_read(Read((), tuple(rows)), p, list(p.spectral[0]))
    assert got.unapplied == (rows[0],) and got.applied == (("support:A", SPIRITS[1][0], "", -30),)
    assert support_score._spectral_read(Read((), tuple(rows)), p, []).unapplied == tuple(rows)  # the pace did not use it
    merged = Read((("support:A", "Damage", "MORE", -30),), (rows[0],))  # equal losses are one unit of the coverage: none is added
    assert support_score._spectral_read(merged, p, list(p.spectral[0])) == merged


def test_a_repeat_with_less_damage_is_named_as_a_smaller_hit():
    assert support_score._smaller(plan(*UNLEASH, tags=("Spell",))) == [("a repeat of a sealed use", 50)]


def test_waiting_for_a_boost_lowers_the_mana_cost(make, monkeypatch):
    sc = make(A=support(("ancestral_slam_interval_duration", 1100), FIST[1]))
    sc.mana = True
    with_types(monkeypatch, sc, "Slam")
    monkeypatch.setattr(support_pace, "boost", lambda *_: (F(1), F(1, 2)))
    none, got = score(sc), score(sc, "A")
    assert got.pace == F(1, 2) and got.hits_per_use == 1
    assert got.survival["mana"]["cost_per_second"] == pytest.approx(none.survival["mana"]["cost_per_second"] / 2)


def test_the_gain_of_a_support_that_needs_moving_is_read_with_the_pace_only():
    """Hit and Run is in the hit catalog too, where its speed waits for a declared condition: one reader, or it counts twice."""
    data = snapshot(A=support(("speed", 40), ("skill_unusable_until_moved_X_distance", 100), added=("HasUsageCondition",)))
    data["rows"] = {"A": {"speed": {"name": "Speed", "kind": "MORE", "part": None, "types": None, "tags": [], "requires": []}}}
    p = se.plan(data, frozenset({"Attack"}), (("A", 1),), {("A", 1)})
    assert p.catalog == () and p.read == (("A", 1),) and p.move[1] == 10
    assert [(r["name"], r["value"], r["requires"]) for r in p.hit.rows] == [("Speed", 40, ())]


def test_a_stat_of_a_boost_names_the_skills_its_supports_can_support():
    skills = {"a": ["Slam"], "b": ["Slam", "Triggered"], "c": ["Slam", "Strike"], "d": ["Attack", "Projectile", "Spear"], "e": ["Attack", "Projectile"]}
    kinds = se.supported_kinds(skills, {"a", "d"})
    assert kinds[se.SLAM] == (1, 2, 0) and kinds[se.STRIKE] == (0, 1, 0) and kinds[se.SHOT] == (1, 1, 0) and kinds[se.FIRE_SPELL] == (0, 0, 0)
    slam = [s for s, _ in FIST] + ["double_ancestral_boost_effect"]
    assert {se.claim("A", s, "", set(slam), kinds) for s in slam} == {("partial", "scored for 1 of 2 supported Slam skills")}
    assert {se.claim("A", s, "", {s for s, _ in SPIRITS}, kinds) for s, _ in SPIRITS if "damage" not in s} == {("modeled", "")}
    assert se.claim("A", SPIRITS[1][0], "") is None  # the hit rows read the two damage stats
    # skills that score only with the opt-in snapshot are named and never complete a kind
    kinds = se.supported_kinds(skills, {"a"}, {"c", "d"})
    assert kinds[se.SLAM] == (2, 2, 1) and kinds[se.SHOT] == (1, 1, 1)
    status, why = se.claim("A", FIST[0][0], "", set(slam), kinds)
    assert status == "partial" and why.startswith("scored for 2 of 2 supported Slam skills, 1 of them only") and "open_skills" in why
    assert se.claim("A", SPIRITS[0][0], "", {s for s, _ in SPIRITS}, kinds)[0] == "partial"


def test_the_coverage_map_counts_the_opt_in_skills_apart(monkeypatch, tmp_path):
    import coverage_map as cm
    record = tmp_path / "real-score.json"
    record.write_text(json.dumps({"kinds": {"spell": {"scored": ["aPlayer"], "open": ["bPlayer"], "skills": 2}},
                                  "left_out": {"unused": [], "ammunition": [], "no_cost": [], "no_damage": []}}), encoding="utf-8")
    monkeypatch.setattr(cm, "SKILL_KINDS", record)
    stats = [s for s, _ in FIST] + ["spell_daze_on_critical_hit_dealing_physical_damage"]
    skills = [{"id": "aPlayer", "types": ["Slam"]}, {"id": "bPlayer", "types": ["Slam"]}]
    got = cm.support_effect_claims({"A": ""}, [{"id": "A", "stats": stats}], cm.skill_kind_counts(), skills)[1]["A"]
    for stat in stats:
        assert got[stat][0] == "partial" and "2 of 2" in got[stat][1] and "1 of them only with the open skills" in got[stat][1], stat


def test_the_claims_of_a_support_that_needs_moving_are_partial():
    move = "skill_unusable_until_moved_X_distance"
    for stat in (move, "supported_active_skill_gem_level_+"):
        status, why = se.claim("A", stat, "", {move, stat})
        assert status == "partial" and "channelled skill is refused" in why
    assert se.claim("A", "supported_active_skill_gem_level_+", "", set()) == ("modeled", "")


# ---------------------------------------------------------------- snapshot and claims

def test_load_checks_the_hash_and_the_vocabulary():
    snap = snapshot()
    assert load(snap, content_hash(snap)) is snap
    with pytest.raises(ValueError, match="stale"):
        load(snap, "0" * 64)
    old = {**snap, "schema": "catalog.support_effects/1"}  # its weapon rows and rules have another shape
    with pytest.raises(ValueError):
        load(old, content_hash(old))
    other = {**snap, "stats": []}
    with pytest.raises(ValueError, match="vocabulary"):
        load(other, content_hash(other))


def test_claims_name_declared_inputs_and_refused_supports():
    assert se.claim("A", "supported_active_skill_gem_level_+", "") == ("modeled", "")
    assert se.claim("A", "supported_active_skill_gem_level_+", "Triggered") is None
    assert se.claim("A", "some_new_stat", "") is None
    assert se.claim("A", "support_unmoving_damage_multiplier_cap", "")[0] == "modeled_declared"
    assert se.claim("A", "always_pierce", "")[0] == "partial"
    assert se.refusals(snapshot(A=support(added=("Triggered",)), B=support())) == {"A": "Triggered", "B": ""}


# ---------------------------------------------------------------- values that change from use to use

UNLEASH = (("skill_rapid_fire_repeats_per_broken_seal", 1), ("base_maximum_seals_for_skill", 2),
           ("support_%_of_total_cast_time_as_base_skill_seal_gain_interval", 200), ("support_spell_rapid_fire_repeat_use_damage_+%_final", -50))


def test_seals_give_repeats_that_make_the_use_longer():
    n, share, slower = se.repeats(plan(*UNLEASH, tags=("Spell",)), F(1), F(1), F(0), 5)
    # a use of 1 + 0.05 n seconds finds (1 + 0.05 n) / 2 seals
    assert n == (1 + F(5, 100) * n) / 2 and share == F(1, 2) and slower == 1 / (1 + F(5, 100) * n)
    n, _, slower = se.repeats(plan(*UNLEASH, tags=("Spell",)), F(1), F(1), F(10), 5)
    assert n == 2 and slower == 1  # the cooldown sets the pace and the seals are full
    assert se.repeats(plan(tags=("Spell",)), F(1), F(1), F(0), 5) == (0, 1, 1)
    # twice the cast speed: the interval stays, so a use finds half as many seals
    fast = se.repeats(plan(*UNLEASH, tags=("Spell",)), F(1, 2), F(1), F(0), 5)[0]
    assert fast == F(1, 2) * (1 + F(5, 100) * fast) / 2
    with pytest.raises(ValueError, match="lacks"):
        plan(UNLEASH[0], tags=("Spell",))
    never = tuple((s, 0 if "seal_gain_interval" in s else v) for s, v in UNLEASH)
    with pytest.raises(ValueError, match="positive"):
        se.repeats(plan(*never, tags=("Spell",)), F(1), F(1), F(0), 5)


def test_a_count_of_zero_uses_is_refused(make):
    charged = (("support_charged_shots_%_damage_to_gain_as_lightning", 40), ("support_charged_shots_applies_every_X_shots", 0))
    out = make(A=support(*charged)).score_supported(build(supports=(("A", 1),)), bare(), Scenario(enemy_level=50))
    assert out.status == "refused" and "positive" in out.reasons[0]


def test_the_delivery_takes_every_support_and_the_hit_only_those_of_its_catalog(make):
    import test_delivery as dt
    sc = make(A=support(("number_of_chains", 1)))
    sc.delivery, sc.skill_geometry = dt.SNAP, dt.geo({"base_number_of_projectiles": 1})
    scn = Scenario(enemy_level=50, delivery=dt.model.Scenario(dt.line(1)))
    assert score(sc, scn=scn).delivery["total_dps"] == score(sc, scn=scn).dps
    refused = score(sc, "A", scn=scn).delivery["refused"]  # the geometry snapshot of the test does not know A; the hit is not asked
    assert not any("community" in r for r in refused) and any("A" in r for r in refused)


def test_the_time_since_the_last_critical_hit_is_a_renewal():
    half = se.since_crit(F(1), [F(1, 2)] * 3, 2)
    # uses at 1, 2, 3 ... seconds after a critical hit: 1 use in state 1, then 1/2 + 1/4 + ... in state 2
    assert half == [0, F(1, 2), F(1, 2)]
    assert se.since_crit(F(1), [F(0), F(0), F(0)], 2) == [0, 0, 1]
    assert se.since_crit(F(1), [F(1), F(1), F(1)], 2) == [0, 1, 0]
    assert abs(sum(se.since_crit(F(1, 7), [F(1, 10), F(1, 5), F(3, 10), F(1, 2)], 3)) - 1) < F(1, 10 ** 9)


def test_recent_uses_end_in_the_time_the_skill_is_unusable():
    uses, seconds, stops = se.recent_uses([F(1, 2)] * 4, 4, 3, F(10))
    assert (uses, seconds, stops) == ([1, 1, 1, 0], F(3, 2) + 10, 1)
    uses, seconds, stops = se.recent_uses([F(3)] * 4, 4, 3, F(10))  # one or two uses in four seconds: never unusable
    assert stops == 0 and uses[1] == 200 and seconds == 600


def test_a_support_whose_value_changes_from_use_to_use_changes_the_hit_dps(make):
    speed = "support_measured_speed_attack_speed_+%_final_per_stack"
    sc = make(A=support((speed, 10), ("support_measured_speed_maximum_stacks", 6), ("support_measured_speed_disabled_ms", 10000)))
    out, none = score(sc, "A"), score(sc)
    assert out.hit_dps < none.hit_dps  # two uses a second: the six uses are soon spent, then ten seconds without the skill
    assert {r[1] for r in out.consumed} >= {speed, "support_measured_speed_maximum_stacks", "support_measured_speed_disabled_ms"}
    crit = "support_inevitable_criticals_critical_strike_chance_+%_per_second"
    sc = make(A=support((crit, 10), (crit.replace("per_second", "cap"), 100)))
    assert score(sc, "A").hit_dps >= none.hit_dps


def test_a_player_does_not_lock_himself_out_when_pacing_deals_more(make):
    stats = (("support_measured_speed_attack_speed_+%_final_per_stack", 10), ("support_measured_speed_maximum_stacks", 6))
    long, short = (make(A=support(*stats, ("support_measured_speed_disabled_ms", ms))) for ms in (10 ** 7, 1))
    none = score(long)
    rate = none.supported.rate
    assert score(long, "A").hit_dps == pytest.approx(float(none.hit_dps * F(5, 4) / rate))  # five uses in four seconds, for ever
    assert score(short, "A").hit_dps > none.hit_dps
    gains = []
    for speed in range(0, 220, 20):  # more attack speed never deals less
        use = [F(1, 2) / (1 + F(speed * n, 100)) for n in range(7)]
        uses, seconds, _ = se.best_pace(use, 4, 6, F(3), [1] * 7)
        gains.append(sum(uses) / seconds)
    assert all(b >= a * F(99, 100) for a, b in zip(gains, gains[1:]))


def test_a_speed_of_two_factors_need_not_be_a_whole_percent(make):
    stats = (("support_measured_speed_attack_speed_+%_final_per_stack", 5), ("support_measured_speed_maximum_stacks", 6),
             ("support_measured_speed_disabled_ms", 3000))
    sc = make(A=support(*stats))
    rates = [score(sc, "A", speed_pct=pct).hit_dps for pct in (100, 110, 120, 130, 150)]
    assert rates == sorted(rates) and rates[-1] > rates[0]  # paced below the limit until the lock-out pays


def test_the_default_score_refuses_a_speed_that_is_not_a_whole_percent(make):
    sc = make(A=support(("support_measured_speed_attack_speed_+%_final_per_stack", 5)))
    own = {"speed_pct": 115, "extra_rows": (se._hit_row("own", "own", "Speed", "INC", 13),)}
    got = sc.score(build(**own), bare())
    assert got.status == "refused" and "whole percent" in got.reasons[0]
    assert score(sc, **own).dps > score(sc, speed_pct=115).dps


COOLDOWN = "base_cooldown_speed_+%"


def cooled(sc, recovery, *ids, **kw):
    return score(sc, *ids, extra_stats=(("node:1", COOLDOWN, recovery),), **kw)


def test_the_cooldown_recovery_of_the_build_counts_without_a_support_too(make):
    sc = make(cooldown=(9_900_000, 2), A=support(("support_cooldown_reduction_cooldown_recovery_+%", 30)), B=support((COOLDOWN + "_final", -40)))
    plain = cooled(sc, 0)
    for own in (0, 50, 288):
        none = cooled(sc, own)
        assert float(none.dps / plain.dps) == pytest.approx((100 + own) / 100, rel=1e-4) and none.recovery_pct == 100 + own
        assert none.without.dps == none.supported.dps > plain.without.dps or not own
        assert float(cooled(sc, own, "A").dps / none.dps) == pytest.approx((130 + own) / (100 + own), rel=1e-4)
        assert float(cooled(sc, own, "B").dps / none.dps) == pytest.approx(F(6, 10), rel=1e-2)
    assert ("node:1", COOLDOWN, 50) in cooled(sc, 50).consumed
    assert score(sc, recovery_pct=150).dps == cooled(sc, 50).dps  # the quality of the gem


def test_the_recovery_of_the_build_shortens_a_cooldown_a_support_gives(make):
    sc = make(A=support(cooldown_ms=9900, stored_uses=2))
    assert cooled(sc, 100).dps == cooled(sc, 0).dps == score(sc).dps  # no cooldown
    assert float(cooled(sc, 100, "A").dps / cooled(sc, 0, "A").dps) == pytest.approx(2, rel=1e-4)


OWN = {"recovery": lambda v: {"extra_stats": (("node:1", COOLDOWN, v),)},
       "speed": lambda v: {"extra_rows": (se._hit_row("own", "own", "Speed", "INC", v),)},
       "crit": lambda v: {"extra_rows": (se._hit_row("own", "own", "CritChance", "INC", v),)},
       "poison": lambda v: {"extra_stats": (("node:1", "base_chance_to_poison_on_hit_%", v), ("node:1", "base_chance_to_inflict_bleeding_%", v))}}
FLAGS = {"no", "never_ignite", "never_freeze", "never_shock", "cannot_cause_bleeding", "cannot_inflict_elemental_ailments",
         "active_skill_never_freeze_shock_ignite", "cannot_pin", "cannot_daze", "cannot_cause_stun_but_allow_stun_buildup",
         "support_pin_buildup_pin_instead_of_stun"}
LESS = [s for s, (channel, args, _) in VOCAB.items() if channel in ("row", "cooldown", "max_more", "model", "side") and args[:1] != ("added",)
        and ("+%" in s or s.endswith("multiplier_+"))]


@pytest.mark.parametrize("cooldown", [None, (2_000_000, 1)])
def test_a_support_that_only_has_a_drawback_never_raises_the_dps(make, cooldown):
    stats = [(s, -30) for s in LESS] + [(s, 1) for s in VOCAB if s in FLAGS]
    assert {COOLDOWN, COOLDOWN + "_final", "support_slow_cast_cast_speed_+%_final", "never_shock"} < {s for s, _ in stats}
    sc = make(cooldown=cooldown)
    for name, own in OWN.items():
        for v in (0, 50, 288):
            sc.support_effects = snapshot()
            none = score(sc, **own(v))
            for stat, value in stats:
                sc.support_effects = snapshot(A=support((stat, value), *([("support_ruthless_big_hit_max_count", 3)] if "ruthless" in stat else [])))
                need = VOCAB[stat][1][3] if VOCAB[stat][0] == "row" else ()
                got = score(sc, "A", **own(v), conditions=frozenset(need))
                assert got.dps <= none.dps * (1 + F(1, 10 ** 9)), (stat, name, v)


def test_a_drawback_of_the_hit_catalog_is_read(make):
    sc = make(A=support(("global_cannot_crit", 1)))
    data, tags = sc.support_effects, frozenset({"Attack"})
    got = se.plan(data, tags, (("A", 1),), {("A", 1)})
    assert not got.hit.unread and ("support:A", "global_cannot_crit", 1) in got.used
    assert se.plan(data, tags, (("A", 1),), ()).hit.unread  # nobody applies it


SPECTRAL = {"spectral": ("with spectral projectiles", -30), "own": ("with non spectral projectiles", -30)}


def test_a_loss_that_needs_an_undeclared_condition_is_shown(make):
    sc = make(A=support(*((s, v) for s, (_, v) in SPECTRAL.items())), B=support(("set_one", -15)))
    row = {"name": "Damage", "kind": "MORE", "part": None, "types": None, "tags": []}
    sc.support_effects["rows"] = {"A": {s: {**row, "requires": [w]} for s, (w, _) in SPECTRAL.items()}, "B": {"set_one": {**row, "requires": ["in weapon set one"]}}}
    none = score(sc).dps
    got = score(sc, "A")  # a projectile is spectral or it is not: one of the two losses holds
    assert float(got.dps / none) == pytest.approx(0.7) and "not a spectral one" in got.assumptions[0][0] and got.assumptions[0][1] == got.dps
    spectral = score(sc, "A", conditions=frozenset({SPECTRAL["spectral"][0]}))
    assert spectral.dps == got.dps and spectral.assumptions == ()
    (text, dps), = score(sc, "B").assumptions
    assert "in weapon set one" in text and float(dps / none) == pytest.approx(0.85) and score(sc, "B").dps == none
    assert score(sc, "B", conditions=frozenset({"in weapon set one"})).assumptions == ()


def test_what_only_moves_the_time_of_death_in_the_timeline_is_partial():
    for stat in ("base_life_leech_from_physical_attack_damage_permyriad", "support_vitality_life_regeneration_rate_per_minute_%",
                 "support_herbalism_life_recovery_+%_from_life_flasks"):
        assert se.claim("A", stat, "") == ("partial", se.LIFE)


def test_the_overlap_of_echoes_is_declared_or_reported(make):
    sc = make(A=support(("slam_aftershock_chance_%", 40)))
    assumed, none = score(sc, "A"), score(sc)
    declared = [score(sc, "A", scn=Scenario(enemy_level=50, overlap=x)) for x in (0, F(1, 2), 1)]
    assert [d.assumptions for d in declared] == [()] * 3 and none.assumptions == ()
    assert assumed.dps == declared[2].dps == none.dps * F(7, 5) and declared[1].dps == none.dps * F(6, 5)
    (text, without), = assumed.assumptions
    assert "Aftershock" in text and without == declared[0].dps == none.dps
    with pytest.raises(ValueError, match="overlap"):
        Scenario(enemy_level=50, overlap=2)


def test_a_stat_of_one_kind_of_skill_is_partial_while_some_of_the_kind_are_refused():
    stat = "support_deceleration_projectile_damage_+%_final"
    assert se.claim("A", stat, "", None, {"Projectile": (37, 93)}) == ("partial", "scored for 37 of 93 Projectile skills")
    assert se.claim("A", stat, "", None, {"Projectile": (93, 93)}) == ("modeled", "")
    assert se.claim("A", stat, "", None, {"Projectile": (0, 93)}) is None


def test_a_number_of_another_stat_is_claimed_only_with_that_stat():
    seal = "base_maximum_seals_for_skill"
    assert se.claim("A", seal, "", {seal}) is None
    assert se.claim("A", seal, "", {seal, UNLEASH[0][0]}) == ("modeled", "")


def test_every_modeled_claim_moved_a_score_in_the_real_client_ablation():
    path = Path(__file__).resolve().parents[2] / "docs/evidence/SUPPORTS-379/ablation.json"
    rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
    pairs = [(support_id, stat, r) for support_id, stats in rows.items() for stat, r in stats.items()]
    assert len(pairs) > 200
    assert [(a, b) for a, b, r in pairs if r["claim"] != "partial" and not set(r["changed"]) - {"died_at_s"}] == []
    assert [(a, b) for a, b, r in pairs if r["claim"] == "partial" and se.claim(a, b, "")[0] == "modeled"
            and se.VOCAB.get(b, ("",))[0] != "side"] == []  # a buildup claim also needs the support's other stats


def test_a_fuse_support_changes_the_blasts_of_a_use_and_a_repeat_adds_none(make, monkeypatch):
    from test_blasts import DELAY, blasting
    sc = make(A=support((DELAY, 100)), B=support(("slam_aftershock_chance_%", 50)))
    held = lambda fuse: blasting(monkeypatch, fuse=fuse, most=1, part=1, keeps=False, parts=()).open_skills  # noqa: E731
    without = score(sc, "A")
    assert not without.ranked and any(DELAY in r for r in without.reasons)
    sc.open_skills = sc.replay.open_skills = held(4000)
    plain, slow = score(sc), score(sc, "A")
    assert plain.status == slow.status == "scored" and slow.supported.rate == plain.supported.rate / 2
    assert ("support:A", DELAY, 100) in slow.consumed and not any(DELAY in r for r in slow.reasons)
    for fuse in (300, 4000):  # a repeat is one more blast that takes a place: the use counts one, and the row says so
        sc.open_skills = sc.replay.open_skills = held(fuse)
        again = score(sc, "B")
        assert again.hit_dps == again.supported.dps == score(sc).supported.dps and any("not covered yet" in r[-1] for r in again.skipped)


def test_a_duration_support_changes_the_hits_of_a_placed_object_and_a_repeat_is_refused(make, monkeypatch):
    import test_open_skills as tos
    from pob2opt.catalog import open_skills
    from pob2opt.combat.open_skills import Open
    monkeypatch.setitem(open_skills.PULSES, "fire", ("x_hit_interval_ms", "x_most"))
    stat = "support_reduced_duration_skill_effect_duration_+%_final"
    sc = make(A=support((stat, -50)), B=support(("slam_aftershock_chance_%", 50)))
    without = score(sc, "A")
    assert not without.ranked and any(stat in r for r in without.reasons)
    sc.open_skills = sc.replay.open_skills = Open(tos.snapshot(stats=("x_hit_interval_ms",), values=tos.values(
        x_hit_interval_ms=1000, x_most=1, **{open_skills.DURATION: 10_000})))
    plain, short = score(sc), score(sc, "A")
    assert short.supported.damage == plain.supported.damage / 2 and short.hit_dps == plain.hit_dps
    assert (("support:A", stat, -50) in short.consumed) and not any(stat in r for r in short.reasons)
    again = sc.score_supported(build(supports=(("B", 1),)), bare(), Scenario(enemy_level=50))
    assert again.status == "refused" and "more objects than last at once" in again.reasons[0]
