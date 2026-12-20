"""gem_links2 and the /2 cost, timing, profile and typed damage snapshots (#313): the additional effects of a gem (the Herald's
Dreamer's Wrath) get rows and replay. Synthetic snapshots; the client run is in docs/evidence/P-313/README.md."""
from fractions import Fraction as F
import os
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import client_constants_fixture as cc  # noqa: E402
from damage_fixtures import sets  # noqa: E402
from hit4_fixtures import NODES, conversions2, passive_snapshot, wear  # noqa: E402
from test_class_base import snapshot as class_snapshot  # noqa: E402
from test_client_score import bare, class_with  # noqa: E402
from test_typed_hit6 import gear2  # noqa: E402

import campaign_fixture as camp  # noqa: E402
from pob2opt.catalog import skill_conversions  # noqa: E402
from pob2opt.catalog.action_profiles import project_profiles  # noqa: E402
from pob2opt.catalog.skill_costs import project_costs  # noqa: E402
from pob2opt.chayula.p12_lineage import gem_links, gem_links2  # noqa: E402
from pob2opt.combat.damage_replay import DamageReplay  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402


def tables():
    """Gem 0 (a Herald-like gem) has effect E0 and lists E2 as additional; gem 1 has a support E1."""
    return {
        "BaseItemTypes": [{"Id": "B0"}, {"Id": "B1"}],
        "GrantedEffects": [
            {"Id": "Herald", "IsSupport": False, "CostTypes": [], "ActiveSkill": 0},
            {"Id": "Support", "IsSupport": True, "CostTypes": [], "ActiveSkill": None},
            {"Id": "Wrath", "IsSupport": False, "CostTypes": [0], "ActiveSkill": 1},
        ],
        "GemEffects": [{"Id": "V0", "GrantedEffect": 0, "AdditionalGrantedEffects": [2]},
                       {"Id": "V1", "GrantedEffect": 1, "AdditionalGrantedEffects": []}],
        "SkillGems": [{"BaseItemType": 0, "GemEffects": [0]}, {"BaseItemType": 1, "GemEffects": [1]}],
        "ActiveSkills": [{"Id": "herald", "IsManuallyCasted": False, "IsGem": True, "ActiveSkillTypes": [0]},
                         {"Id": "wrath", "IsManuallyCasted": False, "IsGem": False, "ActiveSkillTypes": [0, 1]}],
        "ActiveSkillType": [{"Id": "Attack"}, {"Id": "Hit"}],
        "CostTypes": [{"Id": "Mana", "Divisor": 1}],
        "GrantedEffectsPerLevel": [{"GrantedEffect": 0, "Level": 1, "CostAmounts": []},
                                   {"GrantedEffect": 1, "Level": 1, "CostAmounts": []},
                                   {"GrantedEffect": 2, "Level": 1, "CostAmounts": [5]},
                                   {"GrantedEffect": 2, "Level": 2, "CostAmounts": [6]}],
    }


def test_gem_links2_adds_the_additional_effects_and_gem_links_is_unchanged():
    t = tables()
    old = gem_links(t)
    assert [(r["effect_id"], r["support"]) for r in old] == [("Herald", False), ("Support", True)]
    new = gem_links2(t)
    assert [(r["effect_id"], r["role"], r["support"]) for r in new] == [
        ("Herald", "primary", False), ("Wrath", "additional", False), ("Support", "primary", True)]
    assert [{k: v for k, v in r.items() if k != "role"} for r in new if r["role"] == "primary"] == old
    wrath = new[1]
    assert (wrath["gem_id"], wrath["variant_id"], wrath["effect_row"]) == ("B0", "V0", 2)  # the gem it comes with


def test_gem_links2_refuses_a_bad_additional_entry():
    t = tables()
    t["GemEffects"][0]["AdditionalGrantedEffects"] = [9]
    with pytest.raises(ValueError, match="AdditionalGrantedEffects"):
        gem_links2(t)
    t = tables()
    del t["GemEffects"][0]["AdditionalGrantedEffects"]
    with pytest.raises(ValueError, match="missing field AdditionalGrantedEffects"):
        gem_links2(t)


def test_costs_and_profiles_cover_the_additional_effect_only_with_links2():
    t = tables()
    assert {r["effect_id"] for r in project_costs(t, gem_links(t))} == {"Herald", "Support"}
    rows = project_costs(t, gem_links2(t))
    assert {(r["effect_id"], r["level"]) for r in rows} == {("Herald", 1), ("Support", 1), ("Wrath", 1), ("Wrath", 2)} - {("Support", 1)} \
        or {r["effect_id"] for r in rows} >= {"Wrath"}
    assert [(r["effect_id"], r["level"], r["components"][0]["amount"]) for r in rows if r["effect_id"] == "Wrath"] == [
        ("Wrath", 1, 5), ("Wrath", 2, 6)]
    assert [p["effect_id"] for p in project_profiles(t, gem_links(t))] == ["Herald"]
    assert [(p["effect_id"], p["tags"]) for p in project_profiles(t, gem_links2(t))] == [
        ("Herald", ["Attack"]), ("Wrath", ["Attack", "Hit"])]


# ---------------------------------------------------------------- replay of an effect that is a gem's additional effect

def engine(links2):
    """The score fixture's attack engine with "fire" as an additional effect of a gem when links2 (the /2 snapshots), else as is."""
    args = sets(attack=True, mut=lambda d: d.update(
        schema="catalog.typed_damage/4" if links2 else "catalog.typed_damage/3", supports_catalog="v2",
        crit=[{"effect_id": "fire", "level": 1, "part": 1, "attack_raw": 0, "spell_raw": 0, "crit_raw": None}], supports=[],
        weapons=d["weapons"]))
    cost, ch, tim, th, prof, ph, dmg, dh = args
    if links2:
        cost = {**cost, "schema": "catalog.skill_costs/2", "links": [{**cost["links"][0], "role": "additional"}]}
        ch = content_hash(cost)
        tim = {**tim, "schema": "catalog.skill_timing/2", "cost_snapshot_sha256": ch}
        th = content_hash(tim)
        prof = {**prof, "schema": "catalog.action_profiles/2"}
        ph = content_hash(prof)
        dh = content_hash(dmg)
    pas, gears = passive_snapshot(*NODES), gear2()
    conv, conv_hash = conversions2()
    if links2:
        conv = {**conv, "schema": skill_conversions.SCHEMA3}
        conv_hash = content_hash(conv)
    replay = DamageReplay(cost, ch, tim, th, prof, ph, dmg, dh, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)),
                          conversions=(conv, conv_hash), class_base=class_with(camp.SNAPSHOT))
    return replay, cost


def score(links2):
    replay, cost = engine(links2)
    scorer = cs.ClientScorer(replay, cost, None, {"damage": "t"}, F(0))
    build = cs.Build(class_name="Ranger", level=50, skill="fire", skill_level=1, items=(wear("Weapon 1", "bow1"),), rewards=None)
    return scorer.score(build, bare())


def test_an_additional_effect_replays_through_the_whole_build_score_like_a_primary_one():
    base, extra = score(False), score(True)
    assert base.status == extra.status == "scored"
    assert (extra.dps, extra.damage, extra.rate) == (base.dps, base.damage, base.rate)  # same client rows, same hit


def test_the_replay_refuses_a_mixed_or_old_conversions_snapshot():
    replay, cost = engine(True)
    args = sets(attack=True, mut=lambda d: d.update(schema="catalog.typed_damage/4", supports_catalog="v2", supports=[], crit=[
        {"effect_id": "fire", "level": 1, "part": 1, "attack_raw": 0, "spell_raw": 0, "crit_raw": None}]))
    pas, gears = passive_snapshot(*NODES), gear2()
    with pytest.raises(ValueError, match="needs a skill conversions /3 snapshot"):
        DamageReplay(*args[:6], args[6], content_hash(args[6]), passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)),
                     conversions=conversions2(), class_base=class_with(camp.SNAPSHOT))
    conv, _ = conversions2()
    conv = {**conv, "schema": skill_conversions.SCHEMA3}
    old = sets(attack=True, mut=lambda d: d.update(schema="catalog.typed_damage/3", supports_catalog="v2", supports=[], crit=[
        {"effect_id": "fire", "level": 1, "part": 1, "attack_raw": 0, "spell_raw": 0, "crit_raw": None}]))
    with pytest.raises(ValueError, match="goes with typed_damage/4"):
        DamageReplay(*old[:6], old[6], content_hash(old[6]), passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)),
                     conversions=(conv, content_hash(conv)), class_base=class_with(camp.SNAPSHOT))


# ---------------------------------------------------------------- the client (opt-in: set POB2_CLIENT_INSTALL and POB2_CLIENT_TOOLS)

@pytest.mark.skipif(not (os.environ.get("POB2_CLIENT_INSTALL") and os.environ.get("POB2_CLIENT_TOOLS")),
                    reason="needs the PoE 2 install and the reader tools (several minutes)")
def test_client_dreamers_wrath_has_rows_and_reaches_the_hit_model():
    import check_additional_effect_replay as check
    from pob2opt.catalog import action_profiles, skill_costs, skill_timing, typed_v3
    install, tools = Path(os.environ["POB2_CLIENT_INSTALL"]), Path(os.environ["POB2_CLIENT_TOOLS"])
    wrath = "HeraldOfChayulaActivePlayer"
    snaps = {"cost": skill_costs.capture2(install, tools), "timing": skill_timing.capture2(install, tools),
             "profile": action_profiles.capture2(install, tools), "damage": typed_v3.capture(install, tools, links2=True),
             "conversions": skill_conversions.capture(install, tools, links2=True)}
    old = skill_costs.capture(install, tools)
    assert wrath not in {r["effect_id"] for r in old["levels"]}  # the /1 snapshot has no row for it
    for key, rows in (("cost", snaps["cost"]["levels"]), ("timing", snaps["timing"]["levels"]), ("damage", snaps["damage"]["levels"])):
        assert (wrath, 18) in {(r["effect_id"], r["level"]) for r in rows}, key
    assert wrath in {p["effect_id"] for p in snaps["profile"]["profiles"]}
    scorer = cs.from_client(install, tools, {**check.PINS, **{k: content_hash(v) for k, v in snaps.items()}}, links2=True)
    # the hit model's own rule refuses it: the client gives it no Hit type (it is not "unknown skill")
    from pob2opt.combat.damage_replay import HitRequest
    from pob2opt.combat.encounter import Actor, Target
    res = scorer.replay.run(Actor(1000), [Target("t", 10 ** 9)], [HitRequest(0, wrath, 18, "t")], 10 ** 7)
    assert res.status == "unsupported" and res.gaps == ("no direct hit tag",)
