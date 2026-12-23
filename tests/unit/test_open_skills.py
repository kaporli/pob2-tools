"""Weapon bases and skills the hit takes only with the open skills snapshot (#391). Synthetic snapshots only; the client run is in
docs/evidence/OPEN-SKILLS/README.md."""
import copy
import json
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(Path(__file__).resolve().parent)]
import refused_skills as census  # noqa: E402
from damage_fixtures import BOW, sets  # noqa: E402
from hit4_fixtures import NODES, conversions2, passive_snapshot, wear  # noqa: E402
from test_client_score import bare, build, class_with  # noqa: E402
from test_typed_hit6 import gear2  # noqa: E402
import campaign_fixture as camp  # noqa: E402

from pob2opt.catalog import open_skills as catalog  # noqa: E402
from pob2opt.catalog.implicits import weapon_ranges  # noqa: E402
from pob2opt.combat import modifiers  # noqa: E402
from pob2opt.combat.damage_replay import DamageReplay  # noqa: E402
from pob2opt.combat.open_skills import BASE_STATS, UNSETTLED, Open  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

DISPLAY, DEFLECT, LUCKY = "SpearDisplay", "base_damage_%_deflected", "physical_damage_is_lucky"
FIRE = "local_weapon_implicit_hidden_%_base_damage_is_fire"


def snapshot(stats=("some_skill_stat",), own=(), ignored=()):
    return {"schema": catalog.SCHEMA, "sources": {}, "display_only": [DISPLAY], "lucky_rolls": 2,
            "skills": {"fire": [["s", sorted(stats), []], ["s2", sorted(own), sorted(ignored)]]}}


def scorer(implicits=((DISPLAY,),), opened=None, **weapon):
    """implicits: per implicit mod (mod id, (stat, value), ...)."""
    def conv(d):
        d.update(schema="catalog.typed_damage/3", supports_catalog="v2")
        d["crit"] = [{"effect_id": "fire", "level": 1, "part": 1, "attack_raw": 0, "spell_raw": 0, "crit_raw": None}]
        d["implicits"] = [{"mod_row": i, "mod_id": m, "granted": False, "stats": [{"stat_id": s, "min": v, "max": v} for s, v in st]}
                          for i, (m, *st) in enumerate(implicits)]
        d["weapons"] = [{**BOW, "implicit_rows": list(range(len(implicits))), **weapon}]
    args = sets(attack=True, mut=conv)
    pas, gears = passive_snapshot(*NODES), gear2()
    engine = DamageReplay(*args, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)), conversions=conversions2(), class_base=class_with(camp.SNAPSHOT))
    s = cs.ClientScorer(engine, args[0], None, {"damage": "t"})
    if opened:
        s.open_skills = engine.open_skills = Open(opened)
    return s


def score(s, enemy=None):
    return s.score(build(items=(wear("Weapon 1", "bow1"),)), enemy or bare())


def test_a_display_only_implicit_is_refused_by_default_and_read_when_opened():
    before = score(scorer())
    assert before.status == "refused" and "no stats" in before.reasons[0] and before.gaps is None and "gaps" not in before.as_dict()
    after, plain = score(scorer(opened=snapshot())), score(scorer(implicits=()))
    assert after.status == "scored" and after.dps == plain.dps and after.coverage == plain.coverage


def test_only_the_named_display_mods_are_skipped():
    s = score(scorer(implicits=(("OtherMod",),), opened=snapshot()))
    assert s.status == "refused" and "no stats" in s.reasons[0]
    with pytest.raises(ValueError, match="no stats"):
        weapon_ranges({"damage_min": 1, "damage_max": 2, "implicit_rows": [0]},
                      {0: {"mod_row": 0, "mod_id": DISPLAY, "granted": False, "stats": []}})


def test_a_skipped_base_stat_is_listed_and_lowers_the_coverage():
    s = score(scorer(implicits=((DISPLAY,), ("Deflect", (DEFLECT, 6))), opened=snapshot()))
    plain = score(scorer(implicits=()))
    assert s.status == "scored" and s.dps == plain.dps and s.coverage < 1
    assert ("base:bow1", DEFLECT, BASE_STATS[DEFLECT]) in [tuple(r) for r in s.refused]


def test_a_base_stat_that_is_not_known_stays_refused():
    s = score(scorer(implicits=(("Speed", ("skill_speed_+%", 5)),), opened=snapshot()))
    assert s.status == "refused" and "skill_speed_+%" in s.reasons[0]


def test_lucky_physical_damage_is_the_mean_of_the_better_of_two_rolls():
    lucky, plain = score(scorer(implicits=(("Lucky", (LUCKY, 1)),), opened=snapshot())), score(scorer(implicits=()))
    # bow1 deals 10 to 20: the mean of one roll is 15, of the better of two 10 + 10 * 2/3.
    assert F(lucky.dps) / F(plain.dps) == (10 + F(20, 3)) / 15
    assert ("base:bow1", LUCKY, "FLAG", 1) in [tuple(r) for r in lucky.applied]


def test_every_worn_base_is_read():
    mods = {0: {"stats": [{"stat_id": LUCKY}]}, 1: {"stats": [{"stat_id": DEFLECT}, {"stat_id": FIRE}]}}
    worn = [{"base_id": "a", "implicit_rows": [1]}, {"base_id": "b", "implicit_rows": [0]}]
    o = Open(snapshot())
    assert o.lucky(worn, mods) == {"physical": 2} and o.lucky(worn[:1], mods) == {} == o.lucky([], mods)
    assert o.base_rows(worn, mods) == ([("base:b", LUCKY, "FLAG", 1)], [("base:a", DEFLECT, BASE_STATS[DEFLECT])])


def test_a_damage_range_that_starts_at_zero_is_kept_only_when_opened():
    assert score(scorer(implicits=(), damage_min=0)).status == "refused"
    opened = score(scorer(implicits=(), damage_min=0, opened=snapshot()))
    assert opened.status == "scored" and F(opened.dps) / F(score(scorer(implicits=())).dps) == F(10, 15)
    assert score(scorer(implicits=(), damage_min=0, damage_max=0, opened=snapshot())).status == "refused"
    ranges = {"lightning": (0, 1330000), "physical": (100000, 200000)}
    assert set(modifiers.local_ranges(ranges, modifiers.NO_LOCAL)) == {"physical"}
    assert set(modifiers.local_ranges(ranges, modifiers.NO_LOCAL, True)) == {"lightning", "physical"}


def test_a_stat_the_default_skips_is_no_row_so_a_ranked_base_stays_ranked():
    sockets = ("Sockets", ("local_item_max_sockets_+", 1))
    default, opened = score(scorer(implicits=(sockets,))), score(scorer(implicits=(sockets,), opened=snapshot()))
    assert default.ranked and opened.ranked and opened.coverage == default.coverage == 1 and opened.dps == default.dps


@pytest.mark.parametrize("stat", ["local_weapon_implicit_strikes_are_ancestral_boosted_once_every_x_ms", "repeat_last_step_of_combo_attack"])
def test_a_base_stat_that_adds_hits_stays_refused(stat):
    s = score(scorer(implicits=(("More", (stat, 1)),), opened=snapshot()))
    assert s.status == "refused" and stat in s.reasons[0]


def test_an_attack_whose_weapons_the_tables_do_not_settle_is_refused():
    assert Open.check("MeleeSpearPlayer") is None
    for skill in UNSETTLED:
        with pytest.raises(ValueError, match="do not say which weapons"):
            Open.check(skill)


def test_gaps_name_the_stats_of_the_skill_the_hit_does_not_read():
    s = score(scorer(opened=snapshot(("some_skill_stat", "base_deal_no_damage"))))
    assert s.gaps == {"skill": "fire", "part": 1, "set": "s", "unread": ["some_skill_stat"]} and s.as_dict()["gaps"] == s.gaps
    o = Open(snapshot(("a_stat", "b_stat"), own=("c_stat",), ignored=("a_stat",)))
    assert o.gaps("fire", 2)["unread"] == ["b_stat", "c_stat"]
    assert o.gaps("unknown", 1)["note"]


def mod(mid, family, stat=None, granted=()):
    return {"Id": mid, "Families": family, "GrantedEffectsPerLevel": list(granted), **{f"Stat{n}": stat if n == 1 else None for n in range(1, 9)}}


def tables(**over):
    t = {"Stats": [{"Id": x} for x in ("a", "b", "c")], "ModFamily": [{"Id": catalog.FAMILY}, {"Id": "Other"}],
         "Mods": [mod("Show", [0]), mod("Real", [1], 0)], "BaseItemTypes": [{"Id": "spear", "Implicit_Mods": [1, 0]}],
         "WeaponTypes": [{"BaseItemType": 0}], "ModGrantedSkills": [],
         "GemEffects": [{"GrantedEffect": 0, "AdditionalGrantedEffects": [1]}],
         "GrantedEffects": [{"Id": "Strike", "IsSupport": False, "StatSet": 0, "AdditionalStatSets": [1]},
                            {"Id": "Sup", "IsSupport": True, "StatSet": 0, "AdditionalStatSets": []}],
         "GrantedEffectStatSets": [{"Id": "one", "ImplicitStats": [0], "ConstantStats": [], "IgnoredStats": []},
                                   {"Id": "two", "ImplicitStats": [], "ConstantStats": [2], "IgnoredStats": [0]}],
         "GrantedEffectStatSetsPerLevel": [{"StatSet": 0, "FloatStats": [1], "AdditionalStats": [], "AdditionalFlags": []}]}
    return {**t, **over}


def test_the_catalog_lists_display_implicits_and_stat_sets():
    assert catalog.display_only(tables()) == ["Show"]
    assert catalog.skill_sets(tables()) == {"Strike": [["one", ["a", "b"], []], ["two", ["c"], ["a"]]]}


@pytest.mark.parametrize("over", [{"Mods": [mod("Show", [1]), mod("Real", [1], 0)]}, {"Mods": [mod("Show", [0], granted=[3]), mod("Real", [1], 0)]},
                                  {"ModGrantedSkills": [{"Mod": 0}]}])
def test_an_implicit_without_stats_that_does_more_than_print_stops_the_capture(over):
    with pytest.raises(ValueError, match="not display only"):
        catalog.display_only(tables(**over))


def test_the_snapshot_is_pinned():
    snap = snapshot()
    assert catalog.load(snap, content_hash(snap)) is snap
    bad = copy.deepcopy(snap)
    bad["lucky_rolls"] = 1
    for s, h in ((snap, "0" * 64), (bad, content_hash(bad))):
        with pytest.raises(ValueError, match="stale"):
            catalog.load(s, h)


# --- the committed census ---------------------------------------------------------------------------------------------------------

def test_the_census_summary_follows_from_its_rows():
    data = json.loads((ROOT / "docs/evidence/OPEN-SKILLS/census.json").read_text(encoding="utf-8"))
    assert data["schema"] == census.SCHEMA
    assert json.loads(json.dumps(census.summary(data))) == data["summary"]
    for when in ("before", "after"):
        s = data["summary"][when]
        assert s["skills_scored"] + sum(g["count"] for g in s["skills"].values()) == data["summary"]["total_skills"] == len(data["skills"])
        assert s["bases_scored"] + sum(s["bases"].values()) == data["summary"]["total_bases"] == len(data["bases"])
    spears = [r for r in data["bases"].values() if r["class"] == "Spear"]
    assert spears and all(r["before"] != "scored" for r in spears)
    assert {r["after"].split()[-1] for r in spears if r["after"] != "scored"} == {
        "local_weapon_implicit_strikes_are_ancestral_boosted_once_every_x_ms", "repeat_last_step_of_combo_attack"}
    assert not data["summary"]["bases_no_longer_ranked"]
    assert {census.group_of(r["before"]) for r in spears} == {"weapon base: no stats", "invalid base weapon"}  # one starts at 0


def test_the_always_hit_claim_states_the_census_counts():
    from pob2opt.combat.block import SKILL_STATS
    n = json.loads((ROOT / "docs/evidence/OPEN-SKILLS/census.json").read_text(encoding="utf-8"))["summary"]["always_hit"]
    assert f"{n['default']} of {n['parts']} gem skill parts" in SKILL_STATS["global_always_hit"]


def test_the_census_groups_drop_the_ids():
    assert census.group_of("hit: mod[1993]: no stats") == "weapon base: no stats"
    assert census.group_of("hit: stat set 2 deals no damage (x); without that flag: 1") == "the stat set deals no damage"
    assert census.group_of("hit: skill damage conversion refused: x (y)") == "skill damage conversion refused"
    assert census.main_reason({"1": {"hit: a": ["Bow"], "hit: b": ["Claw", "Spear"]}}) == "b"
    assert census.main_reason({"1": {"hit: a": []}, "2": {"scored": []}}) == "scored"
