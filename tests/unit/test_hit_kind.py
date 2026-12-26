"""Projectile, melee and arrow by the stat set of the hit, and its projectile count (#361, standard mode): `combat.hit_kind`, `combat.projectile_count`, the hit and
`score_delivery`. The scorers run on the synthetic engine; docs/evidence/HIT-KIND/proof.json is the run on the client's data."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(Path(__file__).resolve().parent)]
import check_hit_kind  # noqa: E402
import coverage_map  # noqa: E402
import test_crowd_control as tc  # noqa: E402
import test_delivery as td  # noqa: E402
import test_elemental_ailments as te  # noqa: E402
import test_open_skills as opens  # noqa: E402
from test_client_score import build, profile, wear  # noqa: E402

from pob2opt.catalog import action_stats  # noqa: E402
from pob2opt.combat import blasts, crowd_control, delivery, geometry, geometry_model, hit_kind, projectile_count, projectile_flight  # noqa: E402
from pob2opt.evaluation import modes  # noqa: E402

PROOF = json.loads((ROOT / "docs/evidence/HIT-KIND/proof.json").read_text(encoding="utf-8"))
P, A = hit_kind.PROJECTILE, hit_kind.ARROWS
ATTACK = frozenset({"Attack", "Hit"})


def damage(flag):
    return ({"source": "t", "stat": "t", "name": "Damage", "kind": "INC", "value": 100, "damage_types": None, "tags_required": (flag,), "keywords_required": (), "requires": ()},)


def raised(stats, flag, tags=(), weapon="Bow", mode=True):
    """Whether more damage of a kind raises the score."""
    s = opens.opened(stats=stats, tags=tags, weapon=weapon)
    if mode:
        modes.set_mode(s)
    got = s.score(build(extra_rows=damage(flag)), profile())
    assert got.status == "scored", got.reasons
    return got.dps > s.score(build(), profile()).dps


# ---- the rule

@pytest.mark.parametrize("stats, weapon, projectile, arrows, melee", [
    ((P,), "Two Hand Mace", True, False, False), ((P, hit_kind.NOT_PROJECTILE), "Two Hand Mace", False, False, True),
    ((A,), "Bow", True, True, False), ((A,), "Spear", False, False, True), ((A,), "Crossbow", False, False, False),
    ((), "Two Hand Mace", False, False, True), ((), None, False, False, True), ((), "Bow", False, False, False), ((), "Flail", False, False, True),
    *(((), ranged, False, False, False) for ranged in ("Wand", "Staff", "Sceptre", "TrapTool")),
    ((hit_kind.NOT_MELEE,), "Two Hand Mace", False, False, False), ((P, hit_kind.MELEE), "Bow", True, False, True)])
def test_the_flags_and_the_weapon_decide_the_kind(stats, weapon, projectile, arrows, melee):
    got = hit_kind.tags(ATTACK | {"Projectile", "Melee", "Bow"}, frozenset(stats), weapon)
    assert ("Projectile" in got, hit_kind.fires_arrows(stats, weapon), "Melee" in got) == (projectile, arrows, melee) and ATTACK | {"Bow"} <= got


def test_a_spell_is_never_melee_and_an_unknown_effect_keeps_its_types():
    assert "Melee" not in hit_kind.tags({"Spell", "Melee"}, frozenset(), None)
    assert hit_kind.tags({"Spell", "Melee"}, None, None) == {"Spell", "Melee"}


def test_a_use_is_an_area_use_when_the_stat_set_of_a_projectile_skill_is_a_blast():
    assert hit_kind.mode({"Projectile"}, {"Projectile"}, True) == "contact" and hit_kind.mode({"Projectile"}, set(), True) == "area"
    assert hit_kind.mode({"Projectile"}, set(), False) == "contact" and hit_kind.mode(set(), {"Projectile"}, True) == "area"


# ---- the hit

def test_projectile_damage_follows_the_stat_set_and_not_the_type():
    assert raised((P,), "Projectile") and raised((A,), "Projectile")
    assert not raised((), "Projectile", tags=("Projectile",))  # the blast of a projectile skill
    assert not raised((P,), "Projectile", mode=False) and raised((), "Projectile", tags=("Projectile",), mode=False)  # the minimal scorer keeps the types


def test_melee_damage_needs_a_melee_weapon_and_no_projectile():
    assert raised((), "Melee", weapon="Two Hand Mace") and not raised((P,), "Melee", weapon="Two Hand Mace")
    assert not raised((), "Melee", tags=("Melee",)) and raised((hit_kind.MELEE,), "Melee")


# ---- the count

def test_added_projectiles_count_unless_a_stat_keeps_them_out():
    assert projectile_count.of({P}).projectiles(3, 2) == 5 and projectile_count.of(None).projectiles(3, 2) == 5
    for stat in ("number_of_projectiles_cannot_be_modified", "base_modifiers_to_projectile_count_do_not_apply", projectile_count.REPEATS):
        got = projectile_count.of({P, stat})
        assert got.projectiles(3, 2) == 3 and stat in got.why
    none = projectile_count.of(set())
    assert none.projectiles(3, 2) == 1 and "fires no projectile" in none.why
    assert projectile_count.of({"show_number_of_projectiles"}).projectiles(3, 2) == 5 and projectile_count.of({A}, arrows=True).projectiles(3, 2) == 5


def test_two_weapons_double_the_count_only_with_the_stat():
    assert projectile_count.of({P, projectile_count.DOUBLE}, True).projectiles(1, 2) == 6
    assert projectile_count.of({P, projectile_count.DOUBLE}).projectiles(1, 2) == 3 and projectile_count.of({P}, True).projectiles(1, 2) == 3


def test_projectiles_become_splits_or_pierced_targets():
    split, pierce = projectile_count.of({P, projectile_count.SPLITTING}), projectile_count.of({P, projectile_count.PIERCING})
    assert (split.projectiles(1, 2), split.instead("split", 2), split.instead("pierce", 2), split.why) == (1, 2, 0, None)
    assert (pierce.projectiles(1, 2), pierce.instead("pierce", 2)) == (1, 2)


# ---- score_delivery

def delivered(stats, *pairs, tags=("Projectile",), weapon="Bow", places=5, mode="contact", constants=None, flags=None, **kw):
    s = opens.opened(stats=stats, tags=tags, weapon=weapon)
    s.delivery, s.skill_geometry = td.SNAP, td.geo(constants or {"base_number_of_projectiles": 1}, flags=flags)
    modes.set_mode(s)
    got = s.score_delivery(build(**kw), profile(), delivery.Scenario(td.line(places, 20), mode=mode, stats=td.rows(*pairs)))
    assert got.status == "scored", got.reasons
    return got, float(got.total_dps / got.community.dps)


ONE = ("number_of_additional_projectiles", 1)


def test_an_arrow_stat_needs_a_skill_that_fires_arrows_and_a_bow():
    pierce = ("arrow_base_number_of_targets_to_pierce", 1)
    assert delivered((P, A), pierce)[1] == 2 and delivered((P,), pierce, tags=("Projectile", "Bow"))[1] == 1
    assert delivered((P, A), pierce, weapon="Spear")[1] == 1


def test_a_stat_of_bow_attacks_asks_the_type_of_the_skill():
    extra = delivery.BOW_ATTACKS, 100
    assert delivered((P,), extra, tags=("Projectile", "Bow"))[1] == 2 and delivered((P, A), extra)[1] == 1


def test_an_added_projectile_needs_a_stat_set_that_fires_projectiles():
    assert delivered((P,), ONE)[1] == 2 and delivered((P,), ONE, tags=())[1] == 2
    assert delivered((), ONE)[1] == 1 and delivered((A,), ONE)[1] == 2 and delivered((A,), ONE, weapon="Spear")[1] == 1  # arrows are projectiles
    got, hits = delivered((P, "number_of_projectiles_cannot_be_modified"), ONE)
    assert hits == 1 and not got.consumed and "cannot_be_modified" in got.skipped[0][-1]


def test_the_blast_of_a_projectile_skill_hits_everything_in_its_radius():
    area = {"active_skill_base_area_of_effect_radius": 200}
    assert delivered((), mode=None, constants=area)[1] == 5 and delivered((), mode=None, constants=area)[0].mode == "area"
    assert delivered((P,), mode=None, constants=area)[1] == 1 and delivered((), mode=None)[0].mode == "contact"


def nearer(stats, tags=("Projectile",), radius=None, scenario=delivery.Scenario, by_types=False, **kw):
    """The hits on the primary target, and in total, with a second target nearer the character."""
    got = near(stats, tags, radius, scenario, by_types, **kw)
    return tuple(float(x / got.community.dps) for x in (got.dps, got.total_dps)) if got.status == "scored" else got.reasons


def near(stats, tags=("Projectile",), radius=None, scenario=delivery.Scenario, by_types=False, **kw):
    s = opens.opened(stats=stats, tags=tags, weapon="Bow")
    s.delivery, s.skill_geometry = td.SNAP, td.geo({"base_number_of_projectiles": 1, **({"active_skill_base_area_of_effect_radius": radius} if radius else {})}, types=tags)
    modes.set_mode(s)
    s.replay.hit_kinds, s.actions = not by_types, {"schema": action_stats.SCHEMA, "rules": {}, "stats": [], "effects": {}, "supports": {}}
    return s.score_delivery(build(), profile(), scenario((geometry.Place("far", 30, 0, 1), geometry.Place("near", 18, 12, 1)), primary="far", **kw))


@pytest.mark.parametrize("radius", [None, 5])
@pytest.mark.parametrize("mode", [None, "contact"])
def test_the_primary_target_is_hit_when_another_one_is_nearer(mode, radius):
    assert nearer((), mode=mode, radius=radius) == nearer((P,), mode=mode, radius=radius) == nearer((), mode=mode, radius=radius, by_types=True) == (1, 1)
    assert nearer((), mode=mode, radius=radius, scenario=projectile_flight.Scenario) == (1, 1)


def test_a_contact_use_of_another_skill_and_a_declared_path_keep_their_order():
    assert nearer((), tags=("Attack",), mode="contact") == (0, 1)
    paths = geometry_model.Paths()
    assert nearer((), paths=paths) == nearer((), paths=paths, by_types=True) and nearer((), paths=paths, radius=50) == nearer((), paths=paths)


def test_a_flight_that_counts_connecting_projectiles_needs_a_projectile():
    assert "needs a projectile skill" in nearer((), scenario=projectile_flight.Scenario, connecting=1)[0]
    assert nearer((P,), tags=("Attack",), scenario=projectile_flight.Scenario, connecting=1) == (1, 1)


def test_a_declared_flight_of_a_projectile_is_used_as_it_is():
    s = opens.opened(stats=(P,), tags=("Projectile",), weapon="Bow")
    modes.set_mode(s)
    flown = projectile_flight.Scenario(td.line(2), misses_meet_terrain=True)
    assert delivery.kind_of(s, build(), flown, ())[0] is flown


def test_the_flight_of_a_skill_without_the_projectile_type_stays_a_flight():
    got = nearer((P,), tags=("Attack",), radius=50, scenario=projectile_flight.Scenario)
    assert got == (1, 1)  # an area use would hit both
    assert all(near((P,), tags=tags, scenario=projectile_flight.Scenario).rule.endswith("+flight") for tags in (("Attack",), ("Projectile",)))
    assert not near((), scenario=projectile_flight.Scenario).rule.endswith("+flight")


def test_added_projectiles_of_melee_attacks_ask_the_type_of_the_skill():
    more = "melee_attacks_number_of_additional_projectiles", 1
    assert delivered((P,), more, tags=("Projectile", "Melee"))[1] == 2 and delivered((P,), more)[1] == 1
    assert delivered((P, hit_kind.MELEE), more)[1] == 1  # a melee hit of a skill without the type


def test_the_result_names_what_the_count_and_the_shape_leave_out():
    pair = dict(weapon="One Hand Mace", items=(wear("Weapon 1", "bow1"), wear("Weapon 2", "bow1")), hands=("Weapon 1", "Weapon 2"))
    named = lambda *a, **kw: set(delivered(*a, **kw)[0].not_modelled)  # noqa: E731
    assert projectile_count.LEFT_OUT in named((P, projectile_count.REPEATS)) and projectile_count.LEFT_OUT not in named((P,))
    assert projectile_count.TOO_FAST in named((P, projectile_count.DOUBLE), **pair) and projectile_count.TOO_FAST not in named((P, projectile_count.DOUBLE))
    assert hit_kind.notes("FallingThunderPlayer", 1, "area") == (hit_kind.CONE,)
    assert not hit_kind.notes("FallingThunderPlayer", 2, "area") and not hit_kind.notes("FallingThunderPlayer", 1, "contact")


def test_the_result_of_a_cone_says_that_it_is_taken_for_a_circle(monkeypatch):
    monkeypatch.setattr(hit_kind, "CONES", {(build().skill, 1)})
    area = {"active_skill_base_area_of_effect_radius": 200}
    assert hit_kind.CONE in delivered((), mode=None, constants=area)[0].not_modelled and hit_kind.CONE not in delivered((), constants=area)[0].not_modelled


FORKED = (("SupportMultishotPlayer", 1),)  # one more projectile


def supported(stat, module, scenario, *pairs):
    return module.evaluate(td.SNAP, td.REAL_GEO, "FireballPlayer", 20, 1, FORKED, td.rows(*pairs), {"Projectile", "Spell"}, scenario, count=projectile_count.of({P, stat}))


def test_the_projectiles_of_a_support_become_splits_or_pierced_targets_too():
    split = supported(projectile_count.SPLITTING, projectile_flight, projectile_flight.Scenario(td.line(5, 80)))
    assert split["expected"]["split"] == 1 and split["expected"]["projectiles"] == 1
    assert supported(projectile_count.SPLITTING, projectile_flight, projectile_flight.Scenario(td.line(5, 80)), ONE)["expected"]["split"] == 2
    pierce = supported(projectile_count.PIERCING, delivery, delivery.Scenario(td.line(5), mode="contact"))
    assert pierce["hits"]["total"] == 2
    assert supported(projectile_count.PIERCING, delivery, delivery.Scenario(td.line(5), mode="contact"), ONE)["hits"]["total"] == 3


def test_a_flight_does_not_add_the_types_of_the_snapshot():
    args = td.SNAP, td.geo({"base_number_of_projectiles": 1}, types=("Attack", "Projectile")), "fire", 1, 1, (), td.rows(ONE), {"Attack"}, projectile_flight.Scenario(td.line(3))
    assert projectile_flight.evaluate(*args)["hits"]["total"] == 2
    with pytest.raises(ValueError, match="needs a projectile skill"):
        projectile_flight.evaluate(*args, count=projectile_count.of({P}))


def flight(count, *pairs):
    g = td.geo({"base_number_of_projectiles": 1})
    return projectile_flight.evaluate(td.SNAP, g, "fire", 1, 1, (), td.rows(*pairs), {"Projectile", "Attack"}, projectile_flight.Scenario(td.line(5, 80)), count=count)


def test_a_projectile_that_splits_instead_reaches_only_what_is_near():
    split = projectile_count.of({P, projectile_count.SPLITTING})
    assert flight(projectile_count.of({P}), ONE)["hits"]["total"] == 2
    got = flight(split, ONE)
    assert got["hits"]["total"] == 1 and got["expected"]["split"] == 1 and got["expected"]["projectiles"] == 1  # the next target is 80 units away


def test_the_types_of_the_snapshot_are_not_added_to_those_of_the_hit():
    g = td.geo({"base_number_of_projectiles": 1}, types=("Attack", "Projectile"))
    args = td.SNAP, g, "fire", 1, 1, (), td.rows(ONE), {"Attack"}, delivery.Scenario(td.line(3), mode="contact")
    assert delivery.evaluate(*args)["hits"]["total"] == 2 and delivery.evaluate(*args, count=projectile_count.of({P}))["hits"]["total"] == 1


def test_added_projectiles_pierce_instead_where_the_skill_says_so():
    assert delivered((P, projectile_count.PIERCING), (ONE[0], 2))[1] == 3  # one projectile through two targets into a third


def test_two_weapons_double_the_projectiles_a_use_fires():
    pair = dict(weapon="One Hand Mace", items=(wear("Weapon 1", "bow1"), wear("Weapon 2", "bow1")), hands=("Weapon 1", "Weapon 2"))
    doubled = P, projectile_count.DOUBLE
    assert delivered(doubled, ONE, **pair)[1] == 4 and delivered((P,), ONE, **pair)[1] == 2
    assert delivered(doubled, ONE, weapon="One Hand Mace")[1] == 2
    s = opens.opened(stats=doubled, tags=("Projectile",), weapon="One Hand Mace")
    for hands in (("Weapon 1",), ("Weapon 2",), ()):  # two weapons worn, not both declared to hit
        assert s.score(build(items=pair["items"], hands=hands), profile()).status == "refused"
    assert not hit_kind.dual(["One Hand Mace", "Sceptre"]) and not hit_kind.dual(["One Hand Mace"])


def test_the_minimal_scorer_delivers_by_the_types():
    s = opens.opened(stats=(P,), tags=("Projectile",))
    assert "Projectile" in s.replay.hit_tags(build()) and "Melee" not in s.replay.hit_tags(build())
    blast = opens.opened(stats=(), tags=("Projectile",))
    assert "Projectile" in blast.replay.hit_tags(build())
    modes.set_mode(blast)
    assert "Projectile" not in blast.replay.hit_tags(build())


@pytest.mark.parametrize("more", range(4))
def test_more_projectiles_never_lower_a_score(more):
    for stats in ((P,), (P, A), (P, "number_of_projectiles_cannot_be_modified"), ()):
        assert delivered(stats, (ONE[0], more + 1))[1] >= (delivered(stats, (ONE[0], more))[1] if more else delivered(stats)[1])


# ---- ailments, stun and pin ask the hit, not the skill

def as_hit(s, *kinds):
    s.replay.hit_tags = lambda b: ATTACK | set(kinds)
    return s


def test_stun_and_pin_of_projectiles_and_melee_hits_follow_the_hit():
    more = ("melee_hit_damage_stun_multiplier_+%", 100), ("projectile_hit_damage_stun_multiplier_+%", 100), ("all_projectile_damage_can_pin", 1)
    ask = lambda *kinds: as_hit(tc.on(), *kinds).score_stun(build(), profile(), crowd_control.Scenario(enemy_level=1, stats=tc.rows(*more)))  # noqa: E731
    none, melee, projectile = ask(), ask("Melee"), ask("Projectile")
    assert {r[1] for r in none.consumed}.isdisjoint(s for s, _ in more) and "pin" not in none.dealt
    assert more[0] in {r[1:] for r in melee.consumed} and melee.dealt["heavy_stun"]["per_hit"] > none.dealt["heavy_stun"]["per_hit"]
    assert set(more[1:]) <= {r[1:] for r in projectile.consumed} and "pin" in projectile.dealt


def test_the_ailment_chance_of_projectiles_follows_the_hit():
    ask = lambda *kinds: as_hit(te.scorer(), *kinds).score_elemental(  # noqa: E731
        build(), te.bare(), te.em.Scenario(enemy_level=82, stats=te.stats(("all_damage_can_shock", 1), ("projectile_shock_chance_%", 20))))
    row = "projectile_shock_chance_%", 20
    assert row in {r[1:] for r in ask("Projectile").consumed} and row not in {r[1:] for r in ask().consumed}


def test_the_time_an_enemy_is_stunned_follows_the_hit():
    s, b, probe, got = tc.scorer(), build(enemy_level=1), {}, []
    s._score(b, profile(), probe)
    for kinds in (("Melee",), ()):
        got.append({})
        as_hit(s, *kinds)._stun_states(b, profile(), probe, [("t", "melee_hit_damage_stun_multiplier_+%", 100)], None, None, got[-1])
    assert got[0]["heavy_stun"]["uptime"] > got[1]["heavy_stun"]["uptime"]


# ---- the record

def test_a_claim_is_modeled_only_where_the_score_itself_moves():
    got = hit_kind.claims({"s": {"X": ["", "projectile damage", 2, 1], "Y": ["", "added projectile", 2, 1]}, projectile_count.REPEATS: {"X": ["", "added projectile", 2, 1]}})
    assert got["X"]["s"][0] == "modeled" and got["Y"]["s"][0] == "modeled_declared" and got["X"][projectile_count.REPEATS][0] == "partial"
    assert hit_kind.claims({projectile_count.DOUBLE: {"X": ["", "added projectile", 2, 1]}})["X"][projectile_count.DOUBLE][0] == "partial"


def test_the_coverage_map_takes_the_claims_of_the_run():
    got = coverage_map.open_skill_claims()
    for skill, rows in hit_kind.claims(PROOF["proof"]).items():
        assert rows.items() <= got[skill].items(), skill


def test_every_probe_of_the_run_measures_something():
    assert set(PROOF["states"]) == set(check_hit_kind.STATES) and set(check_hit_kind.DAMAGE) <= set(PROOF["moved"])


def test_the_layout_numbers_can_be_recomputed_and_no_primary_target_is_lost():
    assert {k: [list(p) for p in v] for k, v in check_hit_kind.LAYOUTS.items()} == PROOF["layouts"]["places"]
    assert PROOF["layouts"]["moved"] and PROOF["primary"]["compared"] > 60
    for runs in PROOF["primary"]["differs"].values():
        assert all(now >= (was or 0) for was, now in runs.values())


def test_a_claim_of_this_run_holds_for_a_fused_skill_but_not_for_a_corpse():
    claim = "modeled", hit_kind.READER, ""
    record = {"hit": (), "delivery": (), "default_only": (), "corpse": False, "opened": True, "tried_hit": ()}
    assert blasts.gate(record, P, *claim) == claim and blasts.gate(record, P, "modeled", "another reader", "") != ("modeled", "another reader", "")
    assert blasts.gate(record | {"corpse": True}, P, *claim) != claim


def test_every_recorded_run_changed_the_score_and_no_skill_is_listed_twice():
    for stat, skills in PROOF["proof"].items():
        assert not set(skills) & set(PROOF["still"][stat])
        assert all(now != without for _, _, now, without in skills.values()), stat
    assert len(PROOF["proof"][P]) > 70 and len(PROOF["proof"][A]) > 15
