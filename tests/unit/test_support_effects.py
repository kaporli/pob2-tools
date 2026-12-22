"""Support effects (opt-in, #379): the plan of a skill's supports, the stats it gives other models, and `score_supported`."""
import functools
import json
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_client_score as tcs  # noqa: E402
import test_stun as stun_tests  # noqa: E402
from test_ailments import snap as ailment_snap  # noqa: E402
from test_client_score import ALL_V3, attack_engine, bare, build  # noqa: E402
from test_elemental_ailments import SNAP as ELEMENTAL  # noqa: E402
from test_leech import SNAP as LEECH  # noqa: E402

from pob2opt.catalog.support_effects import SCHEMA, VOCAB, load  # noqa: E402
from pob2opt.combat import ailments as am, elemental as em, stun as sm, support_effects as se, support_stats  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402
from pob2opt.evaluation.support_score import Scenario  # noqa: E402

RULES = {"exposure_points": 30, "exposure_less": {"magic": 15, "rare": 30, "unique": 50}, "withered_dot_taken": 5, "withered_max": 10,
         "arcane_surge_cast_speed": 15, "repeat_time_pct": 5, "recently_s": 4,
         "vampiric_physical_more": 30, "vampiric_life_leech": 30, "mysticism_spell_damage_more": 15,
         "culling": {"normal": 35, "magic": 20, "rare": 10, "unique": 5}}


def support(*stats, added=(), allowed=(), excluded=(), weapons=(), cost_pct=100, gems_only=False, **level):
    return {"allowed": list(allowed), "excluded": list(excluded), "added": list(added), "weapons": list(weapons), "gems_only": gems_only,
            "levels": {"1": {"stats": [list(s) for s in stats], "cost_pct": cost_pct, **level}}}


def snapshot(**supports):
    return {"schema": SCHEMA, "rules": RULES, "stats": sorted(VOCAB), "supports": supports, "rows": {}, "sources": {}}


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
        plan(weapons=(10,))
    with pytest.raises(ValueError, match="cannot support"):
        plan(allowed=("Spell",))
    with pytest.raises(ValueError, match="cannot support"):
        plan(excluded=("Attack",))


def test_a_type_one_support_adds_lets_another_support_the_skill():
    data = snapshot(A=support(added=("Cooldown",)), B=support(allowed=("Cooldown",)))
    assert "Cooldown" in se.eligible(data, {"Attack"}, (("A", 1), ("B", 1)))
    with pytest.raises(ValueError, match="B"):
        se.eligible(data, {"Attack"}, (("B", 1),))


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
    assert se.hit_count(plan(("support_spell_echo_number_of_echo_cascades", 1)), {"Spell"}, F(1))[0] == 2


# ---------------------------------------------------------------- the stats of the other models

def test_only_support_rows_reach_the_side_inputs():
    row = ("support_deadly_poison_poison_effect_+%_final", 50)
    inp = am.read_stats(ailment_snap(), [("support:A", *row)], attack=True, spell=False)
    assert inp.effect_more["poison"] == F(3, 2) and inp.consumed
    inp = am.read_stats(ailment_snap(), [("item:x", *row)], attack=True, spell=False)
    assert inp.effect_more["poison"] == 1 and not inp.consumed


def test_a_stat_in_the_vocabulary_of_the_model_is_not_applied_a_second_time(monkeypatch):
    from pob2opt.catalog import elemental_ailments
    row = ("support:A", "support_pure_shock_shock_duration_+%_final", 50)
    assert em.read_stats([row]).duration_more["shock"] == F(3, 2)
    monkeypatch.setattr(elemental_ailments, "VOCAB", {**elemental_ailments.VOCAB, row[1]: ("duration", ("shock",))})
    assert row[1] not in support_stats.side("elemental") and row[1] in VOCAB
    inp = em.read_stats([])
    support_stats.apply("elemental", inp, [row])
    assert inp.duration_more["shock"] == 1 and row not in inp.consumed


def test_every_side_stat_has_a_role_its_model_knows():
    for model in ("ailments", "elemental", "stun"):
        for stat in support_stats.side(model):
            rows = [("support:A", stat, 10)]
            inp = (am.read_stats(ailment_snap(), rows, attack=True, spell=True) if model == "ailments"
                   else em.read_stats(rows) if model == "elemental" else sm.read_stats(stun_tests.SNAP, rows))
            assert rows[0] in inp.consumed, (model, stat)


# ---------------------------------------------------------------- the scorer

@pytest.fixture
def make(monkeypatch):
    monkeypatch.setattr(tcs, "DamageReplay", functools.partial(tcs.DamageReplay, round3=True))

    def scorer(**supports):
        engine, costs = attack_engine(ALL_V3, "v3")
        sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, ailments=ailment_snap(), stun=stun_tests.SNAP, leech=LEECH)
        sc.elemental = ELEMENTAL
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
    out = make().score_supported(build(supports=(("Nope", 1),)), bare(), Scenario(enemy_level=50))
    assert out.status == "refused" and "Nope" in out.reasons[0]


def test_a_culling_support_counts_the_life_it_leaves(make):
    stat = next(s for s, v in VOCAB.items() if v[0] == "cull")
    sc = make(A=support((stat, 1)))
    assert VOCAB[stat][1][0] == ("rare", "unique")
    normal, unique = score(sc, "A"), score(sc, "A", scn=Scenario(enemy_level=50, rarity="unique"))
    assert normal.kill_dps == normal.dps and (("support:A", stat, 1, "the enemy is not rare or unique")) in normal.skipped
    assert unique.kill_dps == unique.dps * 100 / 95 and unique.dps == score(sc, scn=Scenario(enemy_level=50, rarity="unique")).dps


def test_a_poison_support_adds_ailment_damage(make):
    sc = make(A=support(("base_chance_to_poison_on_hit_%", 100)), B=support(("base_chance_to_poison_on_hit_%", 100),
                                                                           ("support_deadly_poison_poison_effect_+%_final", 50)))
    none, a, b = score(sc), score(sc, "A"), score(sc, "B")
    assert none.ailment_dps == 0 < a.ailment_dps
    assert abs(b.ailment_dps / a.ailment_dps - F(3, 2)) < F(1, 10 ** 6)
    assert ("support:B", "support_deadly_poison_poison_effect_+%_final", 50) in b.consumed
    assert b.dps == b.hit_dps * b.damage_taken_multiplier * (1 - b.player_stunned) + b.ailment_dps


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


def test_exposure_is_not_added_when_the_build_declares_it(make):
    stat = "inflict_exposure_for_x_ms_on_shock"
    sc = make(A=support((stat, 4000)))
    out = score(sc, "A")
    assert [b["stat"] for b in out.buffs] == [stat] and out.buffs[0]["uptime"] == 0  # a physical attack never shocks
    assert (("support:A", stat, 4000, "the event never happens")) in out.skipped


# ---------------------------------------------------------------- snapshot and claims

def test_load_checks_the_hash_and_the_vocabulary():
    snap = snapshot()
    assert load(snap, content_hash(snap)) is snap
    with pytest.raises(ValueError, match="stale"):
        load(snap, "0" * 64)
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


def test_a_number_of_another_stat_is_claimed_only_with_that_stat():
    seal = "base_maximum_seals_for_skill"
    assert se.claim("A", seal, "", {seal}) is None
    assert se.claim("A", seal, "", {seal, UNLEASH[0][0]}) == ("modeled", "")


def test_every_modeled_claim_moved_a_score_in_the_real_client_ablation():
    path = Path(__file__).resolve().parents[2] / "docs/evidence/SUPPORTS-379/ablation.json"
    rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
    pairs = [(support_id, stat, r) for support_id, stats in rows.items() for stat, r in stats.items()]
    assert len(pairs) > 200
    assert [(a, b) for a, b, r in pairs if r["claim"] != "partial" and not r["changed"]] == []
    assert [(a, b) for a, b, r in pairs if r["claim"] == "partial" and se.claim(a, b, "")[0] == "modeled"
            and se.VOCAB[b][0] != "side"] == []  # a buildup claim also needs the support's other stats
