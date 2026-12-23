"""Skill delivery (#361, opt-in): the snapshot, the counts with their chances, the shotgun rule, the area radius and
`ClientScorer.score_delivery`. The snapshot is the committed one of docs/evidence/delivery (Steam build 27491293); the geometry is the
pinned /4 snapshot of docs/evidence/P07/geometry-2e216b1 or a synthetic one; the scorer runs on the synthetic engine of test_client_score."""
import copy
import json
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402
from test_client_score import attack_engine, build, profile  # noqa: E402

from pob2opt.catalog import delivery as catalog  # noqa: E402
from pob2opt.catalog import skill_geometry as sg  # noqa: E402
from pob2opt.combat import delivery as model  # noqa: E402
from pob2opt.combat import geometry  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

RAW = json.loads((ROOT / "docs/evidence/delivery/delivery-snapshot.json").read_text(encoding="utf-8"))
SNAP = catalog.load(RAW, content_hash(RAW))
REAL_GEO = sg.load(json.loads((ROOT / "docs/evidence/P07/geometry-2e216b1/skill_geometry_4.json").read_text(encoding="utf-8")))


def geo(constants, types=("Attack", "Projectile"), effect="fire", flags=None):
    s = {"schema": sg.SCHEMA_4, "radius_units_per_metre": 10, "pathfinding_base_speed": 37,
         "effects": {effect: {"constants": dict(constants), "levels": {}}}, "conflicts": {}, "gem_levels": {effect: [[1, 20]]},
         "flags": {effect: {"1": list(flags)}} if flags else {}, "parts": {},
         "skill_types": {"types": sorted(set(types)), "active": {effect: list(types)}, "supports": {}, "cannot_be_supported": []}}
    return sg.load(s, content_hash(s))


def line(n, spacing=50):
    return tuple(geometry.Place(f"t{i}", spacing * (i + 1), 0, 1000) for i in range(n))


def rows(*pairs):
    return [("declared", s, v) for s, v in pairs]


def run(g, *pairs, places=None, effect="fire", types=(), **kw):
    return model.evaluate(SNAP, g, effect, 1, 1, (), rows(*pairs), types, model.Scenario(places or line(5), **kw))


# ---- the snapshot ---------------------------------------------------------------------------------------------------------------

def test_the_snapshot_holds_the_popup_rules_the_roles_and_the_skill_flags():
    r = SNAP["rules"]
    assert r["one_hit_per_target"] and r["surpassing"] and r["fork_into_two"] and r["split_range_m"] == 6
    assert set(SNAP["stats"]) == set(catalog.VOCAB)
    assert all(SNAP["stats"][s]["role"] == catalog.VOCAB[s][0] for s in catalog.VOCAB)
    assert SNAP["stats"]["base_chance_to_pierce_%"]["wording"] == "{0:+d}% Surpassing chance to Pierce a target"
    assert SNAP["skill_flags"]["IncendiaryShotPlayer"] == {"1": ["projectiles_can_shotgun"]}
    assert "always_pierce" in SNAP["skill_flags"]["GlacialLancePlayer"]["1"]
    assert all(k.isdigit() for v in SNAP["skill_flags"].values() for k in v)


def test_a_snapshot_with_another_digest_or_a_changed_popup_or_wording_is_refused():
    with pytest.raises(ValueError, match="stale"):
        catalog.load(RAW, "0" * 64)
    popups = dict(SNAP["popups"])
    popups["Projectile"] = popups["Projectile"].replace("only one Projectile", "every Projectile")
    with pytest.raises(ValueError, match="Projectile popup"):
        catalog.rules_from_text(popups)
    csd = '\t1 base_chance_to_pierce_%\n\t1\n\t\t# "{0}% chance to Pierce"\n'
    with pytest.raises(ValueError, match="stats missing|does not match"):
        catalog.build(SNAP["popups"], list(catalog.VOCAB) + list(catalog.SKILL_FLAGS), csd, {})


def test_wording_reads_a_block_of_several_stats_and_resolves_links():
    csd = '\t2 mode_stat number_of_additional_projectiles\n\t2\n\t\t0 1 "Skills fire an additional [Projectile|Projectile]"\n'
    assert catalog.wording(csd, "number_of_additional_projectiles") == "Skills fire an additional Projectile"
    assert catalog.unlink("[Pierce|Piercing] or [Fork]") == "Piercing or Fork"


# ---- reading the stats ----------------------------------------------------------------------------------------------------------

def test_scope_projectile_and_gate_types_skip_a_stat_with_the_reason():
    inp = model.read_stats(SNAP, rows(("spells_number_of_additional_projectiles", 1), ("number_of_additional_projectiles", 1),
                                      ("number_of_chains", 2)), {"Attack", "Projectile"})
    assert inp.sums["projectiles"] == 1 and inp.sums["chains"] == 2 and "scope: needs Spell" in inp.skipped[0][-1]
    inp = model.read_stats(SNAP, rows(("number_of_additional_projectiles", 1), ("number_of_chains", 1)), {"Spell", "Area"})
    assert inp.sums["projectiles"] == 0 and inp.sums["chains"] == 1 and inp.skipped[0][-1] == "not a projectile skill"
    inp = model.read_stats(SNAP, rows(("number_of_additional_projectiles", 1), ("number_of_chains", 1)),
                           {"Projectile", "ProjectilesNumberModifiersNotApplied", "CannotChain"})
    assert inp.sums["projectiles"] == 0 and inp.sums["chains"] == 0 and len(inp.skipped) == 2


# ---- counts and hits ------------------------------------------------------------------------------------------------------------

def test_a_surpassing_chance_occurs_per_hundred_and_rolls_the_rest():
    out = run(geo({"base_number_of_projectiles": 1}), ("chance_to_fire_1_additional_projectile_%_with_rollover", 150))
    assert out["expected"]["projectiles"] == F(5, 2) and out["outcomes"] == 2
    assert out["hits"]["total"] == F(5, 2) and out["hits"]["primary"] == 1


def test_a_chance_that_is_not_surpassing_caps_at_one_hundred():
    out = run(geo({"base_number_of_projectiles": 1}, types=("Spell", "Projectile")),
              ("spell_skills_fire_2_additional_projectiles_final_chance_%", 150))
    assert out["expected"]["projectiles"] == 3 and out["outcomes"] == 1


def test_without_shotgun_a_target_takes_one_hit_of_a_use_and_with_it_every_projectile():
    one = line(1)
    plain = run(geo({"base_number_of_projectiles": 10}), places=one)
    assert plain["hits"]["primary"] == 1 and plain["hits"]["total"] == 1 and not plain["shotgun"]
    shot = model.evaluate(SNAP, REAL_GEO, "IncendiaryShotPlayer", 1, 1, (), [], (), model.Scenario(one, mode="contact"))
    assert shot["shotgun"] and shot["hits"]["primary"] == 10


def test_pierce_chain_and_fork_raise_the_targets_up_to_the_layout():
    g = geo({"base_number_of_projectiles": 1})
    assert run(g, ("projectile_base_number_of_targets_to_pierce", 2))["hits"]["targets"] == 3
    assert run(g, ("number_of_chains", 1))["hits"]["targets"] == 2
    fork = run(g, ("projectile_chance_to_fork_%", 50))
    # Fork popup: the first hit ends the forking projectile and its two halves carry the budget: 1 + 2 x 1 targets.
    assert fork["expected"]["forks"] == F(1, 2) and fork["hits"]["targets"] == 2
    extra = run(geo({"base_number_of_projectiles": 1}, flags=()), ("attack_projectiles_fork", 1), ("chance_to_fork_extra_projectile_%", 100))
    assert extra["expected"]["forks"] == 2 and extra["hits"]["targets"] == 4
    blocked = run(geo({"base_number_of_projectiles": 1}, flags=("projectiles_cannot_fork",)), ("attack_projectiles_fork", 1))
    assert blocked["expected"]["forks"] == 0 and blocked["consumed"] == () and "cannot fork" in blocked["skipped"][0][-1]


def test_the_arrow_pierce_counts_of_a_build_add_one_target_in_all():
    inp = model.read_stats(SNAP, rows(("arrow_base_number_of_targets_to_pierce", 1), ("arrow_base_number_of_targets_to_pierce", 2),
                                      ("projectile_base_number_of_targets_to_pierce", 2)), ("Attack", "Bow", "Projectile"))
    assert inp.sums["pierce"] == 3 and len(inp.feeds) == 3


def test_a_cannot_chain_flag_stops_the_mod_chains_too():
    g = geo({"base_number_of_projectiles": 1}, flags=("base_projectiles_cannot_chain",))
    out = run(g, ("number_of_chains", 2), ("base_additional_chain_chance_%", 50))
    assert out["expected"]["chains"] == 0 and out["hits"]["targets"] == 1 and out["consumed"] == ()
    assert all("cannot chain" in x[-1] for x in out["skipped"])


def test_negative_counts_floor_at_one_projectile_and_no_pierce():
    out = run(geo({"base_number_of_projectiles": 1}), ("number_of_additional_projectiles", -3),
              ("projectile_base_number_of_targets_to_pierce", -2))
    assert out["expected"]["projectiles"] == 1 and out["expected"]["pierce"] == 0 and out["hits"]["targets"] == 1


def test_the_path_model_refuses_a_skill_that_forks_and_pierces():
    from pob2opt.combat import geometry_model
    g = geo({"base_number_of_projectiles": 1})
    paths = geometry_model.Paths(pierce_half_width_units=10, fork_range_units=60)
    with pytest.raises(ValueError, match="Fork popup"):
        run(g, ("attack_projectiles_fork", 1), ("projectile_base_number_of_targets_to_pierce", 1), paths=paths, chain_range_units=60)


def test_always_pierce_reaches_every_target_on_the_line():
    out = model.evaluate(SNAP, geo({"base_number_of_projectiles": 1}, effect="GlacialLancePlayer"), "GlacialLancePlayer", 1, 1, (), [],
                         (), model.Scenario(line(4), mode="contact"))
    assert out["always_pierce"] and out["hits"]["targets"] == 4
    assert run(geo({"base_number_of_projectiles": 1}, types=("Attack", "Projectile", "Bow")),
               ("base_arrows_always_pierce", 1))["hits"]["targets"] == 5


def test_area_stats_scale_the_radius_of_an_area_use_and_change_nothing_for_a_contact_use():
    g = geo({sg.RADIUS: 50}, types=("Attack", "Area"))
    places = line(3)
    base = run(g, places=places, aim=(50, 0))
    wide = run(g, ("base_skill_area_of_effect_+%", 300), ("spell_area_of_effect_+%", 50), places=places, aim=(50, 0))
    assert base["mode"] == "area" and base["radius_units"] == 50 and base["hits"]["targets"] == 2
    assert wide["radius_units"] == 100 and wide["hits"]["targets"] == 3
    assert [c[1] for c in wide["consumed"]] == ["base_skill_area_of_effect_+%"] and "scope: needs Spell" in wide["skipped"][0][-1]
    contact = run(geo({"base_number_of_projectiles": 1, sg.RADIUS: 50}), ("base_skill_area_of_effect_+%", 100))
    assert contact["consumed"] == () and "radius changes nothing" in contact["skipped"][0][-1]


# ---- the scorer -----------------------------------------------------------------------------------------------------------------

def scorer(snap=SNAP, g=None):
    engine, costs = attack_engine()
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    s.delivery, s.skill_geometry = snap, g if g is not None else geo({"base_number_of_projectiles": 1})
    return s


def test_score_delivery_needs_the_snapshots_and_changes_nothing_else():
    with pytest.raises(ValueError, match="delivery"):
        scorer(None).score_delivery(build(), profile(), model.Scenario(line(1)))
    plain, on = tcs.scorer(), scorer()
    assert on.rule == plain.rule and on.score(build(), profile()).digest == plain.score(build(), profile()).digest


def test_a_scored_delivery_multiplies_the_community_dps_by_the_hits():
    s = scorer()
    out = s.score_delivery(build(), profile(), model.Scenario(line(5), stats=rows(("number_of_additional_projectiles", 2))))
    assert out.status == "scored" and out.rule.endswith("+delivery") and out.mode == "contact"
    assert out.dps == out.community.dps and out.total_dps == 3 * out.community.dps
    assert [c[1] for c in out.consumed] == ["number_of_additional_projectiles"]
    assert out.as_dict()["schema"] == "evaluation.delivery_score/1" and out.digest
    again = s.score_delivery(build(), profile(), model.Scenario(line(5), stats=rows(("number_of_additional_projectiles", 2))))
    assert again.digest == out.digest


def test_a_refused_geometry_refuses_the_delivery_score():
    s = scorer(g=geo({"base_number_of_projectiles": 1}, effect="other"))
    out = s.score_delivery(build(), profile(), model.Scenario(line(1)))
    assert out.status == "refused" and out.reasons


def test_a_consumed_stat_moves_its_unapplied_lexicon_row_into_the_coverage():
    s = scorer()
    reason = "modifier name not used by the hit"
    score = cs.Score("scored", (), False, unapplied=(("node:7", "PierceChance", "CHANCE", 100, reason),
                                                     ("node:8", "AreaOfEffect", "INC", 30, reason),
                                                     ("node:9", "AdditionalProjectileChance", "CHANCE", 150, reason)),
                     applied=(("node:1", "Damage", "INC", 10),))
    consumed = (("node:7", "base_chance_to_pierce_%", 100), ("node:8", "base_skill_area_of_effect_+%", 30),
                ("node:9", "chance_to_fire_1_additional_projectile_%_with_rollover", 150))
    cov, moved = s._coverage_with_ailments(score, consumed, model.ROW_NAMES)
    assert cov == 1 and [m[-1] for m in moved] == ["unapplied row PierceChance", "unapplied row AreaOfEffect",
                                                     "unapplied row AdditionalProjectileChance"]


def test_every_vocabulary_stat_is_partial_with_the_case_it_is_read_in():
    full, part = model.claims(), model.partial_claims()
    assert full == {} and set(part) == set(catalog.VOCAB)
    assert part["attack_area_of_effect_+%"][1] == model.SCOPED and part["base_skill_area_of_effect_+%"][1] == model.AREA_ONLY
    assert part["number_of_chains"][1] == model.CHAIN_ONLY and part["base_chance_to_pierce_%"][1] == model.PROJECTILE_ONLY
    assert set(model.SKILL_STATS) == set(catalog.SKILL_FLAGS)


def test_a_copy_of_the_snapshot_with_another_schema_is_refused():
    bad = copy.deepcopy(RAW)
    bad["schema"] = "x"
    with pytest.raises(ValueError):
        catalog.load(bad, content_hash(bad))
