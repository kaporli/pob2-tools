"""Level and base values of granted skills (#313). Synthetic client tables; expected values are stated in each test."""
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts")]

from pob2opt.catalog import granted_skills as gs  # noqa: E402
from pob2opt.combat import granted  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

LEVEL_TEXT = {
    "chaos_skill_gem_level_+": "{0:+d} to Level of all [Chaos] Skills",
    "attack_skill_gem_level_+": "{0:+d} to Level of all [Attack] Skills",
    "spell_skill_gem_level_+": "{0:+d} to Level of all [Spell|Spell] Skills",
    "fire_spell_skill_gem_level_+": "{0:+d} to Level of all [Fire|Fire] [Spell|Spell] Skills",
    "all_skill_gem_level_+": "{0:+d} to Level of all Skills",
    "intelligence_skill_gem_level_+": "{0:+d} to Level of all Skills with an [Intelligence] requirement",
    "herald_skill_gem_level_+": "{0:+d} to Level of all [Herald] Skill Gems",
    "totem_skill_gem_level_+": "{0:+d} to Level of all [Totem] Skill Gems",  # Totem is no skill type here: unclassified
    "local_socketed_chaos_gem_level_+": "{0:+d} to Level of Socketed Chaos Gems",
    "supported_chaos_skill_gem_level_+": "",
    "supported_active_skill_gem_level_+_if_no_other_supports": "",
    "bolt_gem_level_+": "{0:+d} to Level of [Bolt] Skills",  # named by SkillGems.GlobalSkillLevelStat of the bolt gem
}
STATS = sorted({*LEVEL_TEXT, "decay_per_hit", "base_duration", "not_a_level_stat", "grants_bolt_level", "grants_nothing_level"})
SID = {s: i for i, s in enumerate(STATS)}
CSD = "description\n" + "\n".join(f'\t1 {s}\n\t1\n\t\t# "{x}"' if x else f"\t1 {s}" for s, x in LEVEL_TEXT.items())
CSD += '\n\t1 grants_bolt_level\n\t1\n\t\t# "Grants Level {0} Bolt Skill"'
CSD += '\n\t1 grants_nothing_level\n\t1\n\t\t# "Grants Level {0} Nothing Skill"'
TYPES = ["Attack", "Spell", "Chaos", "Fire", "Herald", "SingleLevelSkill"]
TID = {x: i for i, x in enumerate(TYPES)}
STRINGS = [{"Id": i, "Text": f"text of {i}"} for i in gs.WORDING_IDS]
# Gem level L needs player level 5L - 20 (never below 0): 17 -> 65, 18 -> 70, 19 -> 75, 20 -> 80.
REQ = [{"ItemExperienceType": 0, "ItemCurrentLevel": L, "Level": max(0, 5 * L - 20)} for L in range(1, 21)]
LEVELS = list(range(1, 23))  # the effects have 22 gem levels, two more than the table


PERCENT = {"StrengthRequirementPercent": 0, "DexterityRequirementPercent": 0, "IntelligenceRequirementPercent": 0}


def level_row(effect, level):
    return {"GrantedEffect": effect, "Level": level}


def stat_row(sset, level, **over):
    row = {"StatSet": sset, "GemLevel": level, "SpellCritChance": 0, "AttackCritChance": 700 if sset == 0 else 0,
           "FloatStats": [SID["decay_per_hit"]] if sset == 0 else [], "BaseResolvedValues": [80 + level] if sset == 0 else [],
           "AdditionalStats": [], "AdditionalStatsValues": [], "BaseMultiplier": -1200 if sset == 1 else 0}
    return {**row, **over}


def tables():
    # effects: 0 herald (primary, Attack Chaos Herald), 1 its explosion (additional, Attack Chaos), 2 chaos mastery (support),
    # 3 a Spell Fire skill the item and the base item grant.
    return {
        "Stats": [{"Id": s} for s in STATS],
        "ActiveSkillType": [{"Id": x} for x in TYPES],
        "ActiveSkills": [{"Id": "herald", "ActiveSkillTypes": [TID["Attack"], TID["Chaos"], TID["Herald"]]},
                         {"Id": "explosion", "ActiveSkillTypes": [TID["Attack"], TID["Chaos"]]},
                         {"Id": "bolt", "ActiveSkillTypes": [TID["Spell"], TID["Fire"]]}],
        "GrantedEffects": [
            {"Id": "HeraldPlayer", "IsSupport": False, "ActiveSkill": 0, "StatSet": 0, "AdditionalStatSets": [],
             "AllowedActiveSkillTypes": [], "ExcludedActiveSkillTypes": []},
            {"Id": "ExplosionPlayer", "IsSupport": False, "ActiveSkill": 1, "StatSet": 1, "AdditionalStatSets": [],
             "AllowedActiveSkillTypes": [], "ExcludedActiveSkillTypes": []},
            {"Id": "ChaosMasteryPlayer", "IsSupport": True, "ActiveSkill": None, "StatSet": 2, "AdditionalStatSets": [],
             "AllowedActiveSkillTypes": [TID["Chaos"]], "ExcludedActiveSkillTypes": [TID["SingleLevelSkill"]]},
            {"Id": "BoltPlayer", "IsSupport": False, "ActiveSkill": 2, "StatSet": 3, "AdditionalStatSets": [],
             "AllowedActiveSkillTypes": [], "ExcludedActiveSkillTypes": []},
        ],
        "GrantedEffectsPerLevel": [level_row(e, lv) for e in (0, 1, 3) for lv in LEVELS] + [level_row(2, 1)],
        "GrantedEffectStatSets": [
            {"ConstantStats": [SID["base_duration"]], "ConstantStatsValues": [6000]},
            {"ConstantStats": [], "ConstantStatsValues": []},
            {"ConstantStats": [SID["supported_chaos_skill_gem_level_+"]], "ConstantStatsValues": [1]},
            {"ConstantStats": [], "ConstantStatsValues": []}],
        "GrantedEffectStatSetsPerLevel": [stat_row(s, lv) for s in (0, 1, 3) for lv in LEVELS] + [stat_row(2, 1)],
        "GemEffects": [{"Id": "Herald", "GrantedEffect": 0, "AdditionalGrantedEffects": [1], "SupportText": ""},
                       {"Id": "ChaosMastery", "GrantedEffect": 2, "AdditionalGrantedEffects": [],
                        "SupportText": "Supports [Chaos] Skills, granting them an additional level."},
                       {"Id": "Bolt", "GrantedEffect": 3, "AdditionalGrantedEffects": [], "SupportText": ""}],
        "SkillGems": [{"BaseItemType": 0, "GemEffects": [0], "ItemExperienceType": 0, "Tier": 0, "GlobalSkillLevelStat": None,
                       **PERCENT},
                      {"BaseItemType": 1, "GemEffects": [1], "ItemExperienceType": 0, "Tier": 0, "GlobalSkillLevelStat": None,
                       **PERCENT},
                      {"BaseItemType": 2, "GemEffects": [2], "ItemExperienceType": 0, "Tier": 0,
                       "GlobalSkillLevelStat": SID["bolt_gem_level_+"], **PERCENT, "IntelligenceRequirementPercent": 100}],
        "ItemExperiencePerLevel": REQ,
        "PassiveSkills": [{"Id": "HeraldNode", "PassiveSkillGraphId": 777, "GrantedSkill": 0},
                          {"Id": "Plain", "PassiveSkillGraphId": 778, "GrantedSkill": None}],
        "Mods": [{"Id": "ItemGrantsBolt", **{f"Stat{k}": (SID["base_duration"] if k == 1 else None) for k in range(1, 9)}}],
        "BaseItemTypes": [{"Id": "Staff"}],
        "ModGrantedSkills": [{"Mod": 0, "Skill": 2}],
        "CharacterSkillDisplayMods": [],
        "ItemInherentSkills": [{"BaseItemType": 0, "SkillsGranted": [2]}],
        "ClientStrings": STRINGS,
    }


@pytest.fixture(scope="module")
def snap():
    return {**gs.build(tables(), CSD), "sources": {"steam_build": "0"}}


# ---------------------------------------------------------------- the snapshot

def test_grants_name_every_source_and_the_additional_effect(snap):
    node = gs.grants_of(snap, "node/777")
    assert [(g["kind"], g["tier"]) for g in node] == [("node", 0)]
    assert node[0]["effects"] == [{"effect_id": "HeraldPlayer", "role": "primary"},
                                  {"effect_id": "ExplosionPlayer", "role": "additional"}]
    assert gs.grants_of(snap, "mod/ItemGrantsBolt")[0]["mod_stats"] == ["base_duration"]
    assert gs.grants_of(snap, "base/Staff")[0]["effects"] == [{"effect_id": "BoltPlayer", "role": "primary"}]
    assert gs.grants_of(snap, "node/778") == []  # no GrantedSkill


def test_requirements_follow_the_experience_table_and_the_end_holds(snap):
    assert [gs.required(snap, "HeraldPlayer", n) for n in (1, 2, 17, 18, 19, 20)] == [0, 0, 65, 70, 75, 80]
    assert gs.required(snap, "HeraldPlayer", 22) == 80  # beyond the table the last requirement holds
    assert gs.natural_max(snap, "HeraldPlayer") == 20
    assert snap["effects"]["ExplosionPlayer"]["exp_type"] == 0  # it came with the gem row


def test_requirement_never_falls():
    rows = [{"ItemExperienceType": 0, "ItemCurrentLevel": 1, "Level": 0}, {"ItemExperienceType": 0, "ItemCurrentLevel": 2, "Level": 30},
            {"ItemExperienceType": 0, "ItemCurrentLevel": 3, "Level": 10}]
    assert gs.requirements(rows) == {"0": {"1": 0, "2": 30, "3": 30}}


def test_base_values_per_level_and_parts(snap):
    v = gs.base_values(snap, "HeraldPlayer", 18)
    assert v["float"] == {"decay_per_hit": 98} and v["constants"] == {"base_duration": 6000}
    assert v["attack_crit"] == 700 and v["base_multiplier"] == 0
    assert gs.base_values(snap, "ExplosionPlayer", 18)["base_multiplier"] == -1200
    assert gs.base_values(snap, "HeraldPlayer", 22)["float"] == {"decay_per_hit": 102}
    with pytest.raises(ValueError, match="no gem level 23"):
        gs.base_values(snap, "HeraldPlayer", 23)
    with pytest.raises(ValueError, match="no part 2"):
        gs.base_values(snap, "HeraldPlayer", 18, part=2)
    with pytest.raises(ValueError, match="unknown granted effect"):
        gs.base_values(snap, "Nope", 1)


def test_support_keeps_only_its_level_stats(snap):
    e = snap["effects"]["ChaosMasteryPlayer"]
    assert e["support"] and e["parts"][0]["constants"] == {"supported_chaos_skill_gem_level_+": 1}


def test_build_refuses_bad_tables():
    t = tables()
    t["GrantedEffectStatSetsPerLevel"][0] = stat_row(0, 1, FloatStats=[0, 1])
    with pytest.raises(ValueError, match="unpaired"):
        gs.build(t, CSD)
    with pytest.raises(ValueError, match="client strings missing"):
        gs.build({**tables(), "ClientStrings": []}, CSD)
    t = tables()
    t["GrantedEffectStatSetsPerLevel"].append(stat_row(0, 1))
    with pytest.raises(ValueError, match="duplicate"):
        gs.build(t, CSD)
    with pytest.raises(ValueError, match="missing"):
        gs.build({k: v for k, v in tables().items() if k != "Mods"}, CSD)


def test_load_checks_the_digest(snap):
    assert gs.load(snap, content_hash(snap)) is snap
    with pytest.raises(ValueError):
        gs.load(snap, "0" * 64)
    with pytest.raises(ValueError):
        gs.load({"schema": "other"}, "0" * 64)


def test_level_stats_are_classified_from_the_client_text_and_gems(snap):
    c = snap["level_stats"]
    assert c["global"]["chaos_skill_gem_level_+"]["types"] == ["Chaos"]
    assert c["global"]["fire_spell_skill_gem_level_+"]["types"] == ["Fire", "Spell"]  # both keywords, the skill needs both
    assert c["global"]["all_skill_gem_level_+"]["types"] == []
    assert c["global"]["intelligence_skill_gem_level_+"]["requires"] == "Intelligence"
    assert c["global"]["herald_skill_gem_level_+"]["wording"].endswith("[Herald] Skill Gems")
    assert c["per_gem"]["bolt_gem_level_+"]["effects"] == ["BoltPlayer"]  # SkillGems.GlobalSkillLevelStat
    assert "local_socketed_chaos_gem_level_+" in c["socketed"]
    assert list(c["support"]) == ["supported_chaos_skill_gem_level_+"]
    assert list(c["conditional"]) == ["supported_active_skill_gem_level_+_if_no_other_supports"]
    assert c["unclassified"]["totem_skill_gem_level_+"]["reason"] == "keyword 'Totem' is no skill type"
    assert "not_a_level_stat" not in str(c)  # only level-modifier ids are classified
    classes = [set(v) for v in c.values()]  # every candidate id is in exactly one class
    assert sum(map(len, classes)) == len(set().union(*classes)) == len(LEVEL_TEXT)


def test_text_that_names_no_skill_type_is_unclassified_not_dropped():
    types = {"Fire", "Spell"}
    assert gs.parse_level_text("{0:+d} to Level of all [Fire|Fire] Skills", types)[0] == {"types": ["Fire"], "requires": None}
    assert gs.parse_level_text("{0:+d} to Level of all [Elemental] Skills", types)[1] == "keyword 'Elemental' is no skill type"
    assert gs.parse_level_text("{0:+d} to Level of Skills", types)[0] is None
    assert gs.parse_level_text("", types)[1] == "no English text"
    assert gs.parse_level_text("{0:+d} to Level of all Skills with a [Dex] requirement", types)[0] is None


def test_client_strings_are_kept_as_evidence(snap):
    assert set(snap["client_strings"]) == set(gs.WORDING_IDS)


# ---------------------------------------------------------------- the level

@pytest.mark.parametrize("character, level, limit", [(65, 17, "character"), (69, 17, "character"), (70, 18, "character"),
                                                      (79, 19, "character"), (80, 20, "ceiling"), (100, 20, "ceiling")])
def test_node_grant_is_the_highest_level_the_character_meets(snap, character, level, limit):
    herald, explosion = granted.resolve(snap, "node/777", character)
    assert (herald.level, herald.base_level, herald.bonus, herald.limited_by) == (level, level, 0, limit)
    assert (explosion.role, explosion.level) == ("additional", level)  # follows the primary skill
    assert herald.required_level == max(0, 5 * level - 20)


def test_character_below_every_requirement_is_refused():
    t = tables()
    t["ItemExperiencePerLevel"] = [{"ItemExperienceType": 0, "ItemCurrentLevel": L, "Level": 10 + L} for L in range(1, 21)]
    s = gs.build(t, CSD)
    with pytest.raises(ValueError, match="meets no gem level requirement"):
        granted.resolve(s, "node/777", 10)
    assert granted.resolve(s, "node/777", 11)[0].level == 1


def test_item_grant_level_is_the_stated_one_unless_gated(snap):
    with pytest.raises(ValueError, match="pass source_level"):
        granted.resolve(snap, "mod/ItemGrantsBolt", 80)
    held = granted.level_of(snap, "BoltPlayer", "mod/ItemGrantsBolt", 60, source_level=19)  # no client text limits it
    assert (held.level, held.ceiling, held.limited_by) == (19, 19, "stated")
    gated = granted.level_of(snap, "BoltPlayer", "mod/ItemGrantsBolt", 72, source_level=19, item_gate=True)
    assert (gated.level, gated.limited_by) == (18, "character")  # 19 needs 75
    assert granted.level_of(snap, "BoltPlayer", "mod/ItemGrantsBolt", 99, source_level=19, item_gate=True).limited_by == "ceiling"
    with pytest.raises(ValueError, match="positive int"):
        granted.resolve(snap, "mod/ItemGrantsBolt", 80, source_level=0)
    with pytest.raises(ValueError, match="no gem level 30"):
        granted.resolve(snap, "mod/ItemGrantsBolt", 80, source_level=30)


def test_base_item_grant_has_no_stated_level(snap):
    assert granted.level_of(snap, "BoltPlayer", "base/Staff", 75).level == 19
    with pytest.raises(ValueError, match="no stated level"):
        granted.resolve(snap, "base/Staff", 75, source_level=5)


def test_unknown_source_and_effect_are_refused(snap):
    with pytest.raises(ValueError, match="grants no skill"):
        granted.resolve(snap, "node/778", 80)
    with pytest.raises(ValueError, match="does not grant"):
        granted.level_of(snap, "BoltPlayer", "node/777", 80)
    with pytest.raises(ValueError, match="character_level"):
        granted.resolve(snap, "node/777", 0)


# ---------------------------------------------------------------- level stats

def test_level_stats_apply_by_skill_type_attribute_and_gem(snap):
    stats = [("passive:1", "chaos_skill_gem_level_+", 1), ("item:a", "attack_skill_gem_level_+", 1),
             ("item:b", "spell_skill_gem_level_+", 2), ("item:c", "all_skill_gem_level_+", 1),
             ("item:d", "not_a_level_stat", 9), ("item:e", "herald_skill_gem_level_+", 1)]
    herald, explosion = granted.resolve(snap, "node/777", 70, stats=stats)
    assert (herald.base_level, herald.bonus, herald.level) == (18, 4, 22)  # chaos, attack, all, herald; not spell
    assert (explosion.bonus, explosion.level) == (4, 22)  # the gem's level: the explosion follows the Herald
    assert [r[1] for r in herald.bonus_rows] == ["chaos_skill_gem_level_+", "attack_skill_gem_level_+", "all_skill_gem_level_+",
                                                 "herald_skill_gem_level_+"]
    # Bolt: a Spell, Fire skill with an Intelligence requirement and a per-gem stat of its own
    stats = [("item:b", "spell_skill_gem_level_+", 1), ("item:c", "all_skill_gem_level_+", 1),
             ("item:f", "intelligence_skill_gem_level_+", 1), ("item:g", "bolt_gem_level_+", 1),
             ("item:h", "fire_spell_skill_gem_level_+", 1), ("item:i", "chaos_skill_gem_level_+", 1)]
    bolt = granted.level_of(snap, "BoltPlayer", "base/Staff", 65, stats=stats)
    assert (bolt.base_level, bolt.bonus, bolt.level) == (17, 5, 22)  # everything but the Chaos stat


def test_fire_spell_needs_both_keywords(snap):
    stats = [("n", "fire_spell_skill_gem_level_+", 1)]
    assert granted.level_of(snap, "BoltPlayer", "base/Staff", 70, stats=stats).bonus == 1  # a Fire Spell skill
    assert granted.level_of(snap, "HeraldPlayer", "node/777", 70, stats=stats).bonus == 0  # neither


def test_socketed_stats_are_listed_not_applied_and_unclassifiable_ones_refuse(snap):
    herald = granted.level_of(snap, "HeraldPlayer", "node/777", 70, stats=[("item:x", "local_socketed_chaos_gem_level_+", 2)])
    assert herald.bonus == 0 and herald.skipped_rows == (("item:x", "local_socketed_chaos_gem_level_+",
                                                         "modifies the gems socketed in its item"),)
    with pytest.raises(ValueError, match="cannot be classified from the client"):
        granted.resolve(snap, "node/777", 70, stats=[("item:y", "totem_skill_gem_level_+", 1)])
    with pytest.raises(ValueError, match="is a support stat"):
        granted.resolve(snap, "node/777", 70, stats=[("item:y", "supported_chaos_skill_gem_level_+", 1)])
    with pytest.raises(ValueError, match="not in the snapshot"):
        granted.resolve(snap, "node/777", 70, stats=[("item:y", "made_up_gem_level_+", 1)])


def test_a_level_outside_the_client_is_refused(snap):
    with pytest.raises(ValueError, match="level 23 is not in the client"):
        granted.resolve(snap, "node/777", 80, stats=[("n", "all_skill_gem_level_+", 3)])
    with pytest.raises(ValueError, match="must be an int"):
        granted.resolve(snap, "node/777", 80, stats=[("n", "all_skill_gem_level_+", 1.5)])


# ---------------------------------------------------------------- supports

def test_support_snapshot_keeps_type_lists_and_the_text(snap):
    e = snap["effects"]["ChaosMasteryPlayer"]
    assert (e["allowed"], e["excluded"]) == (["Chaos"], ["SingleLevelSkill"])
    assert e["support_text"].startswith("Supports [Chaos] Skills, granting them an additional level")
    assert e["parts"][0]["constants"] == {"supported_chaos_skill_gem_level_+": 1}


def test_support_level_needs_the_client_type_lists_to_allow_it(snap):
    herald = granted.level_of(snap, "HeraldPlayer", "node/777", 70, supports=[("ChaosMasteryPlayer", 1)])
    assert (herald.bonus, herald.level, herald.bonus_rows[0][0]) == (1, 19, "support:ChaosMasteryPlayer")
    with pytest.raises(ValueError, match="cannot support BoltPlayer"):  # a Spell Fire skill: Chaos is not allowed
        granted.resolve(snap, "base/Staff", 70, supports=[("ChaosMasteryPlayer", 1)])
    with pytest.raises(ValueError, match="unknown support"):
        granted.resolve(snap, "node/777", 70, supports=[("HeraldPlayer", 1)])
    with pytest.raises(ValueError, match="no gem level 2"):
        granted.resolve(snap, "node/777", 70, supports=[("ChaosMasteryPlayer", 2)])


def test_support_excluded_type_refuses():
    t = tables()
    t["ActiveSkills"][0] = {**t["ActiveSkills"][0],
                            "ActiveSkillTypes": t["ActiveSkills"][0]["ActiveSkillTypes"] + [TID["SingleLevelSkill"]]}
    with pytest.raises(ValueError, match="cannot support HeraldPlayer"):
        granted.resolve(gs.build(t, CSD), "node/777", 70, supports=[("ChaosMasteryPlayer", 1)])


def test_the_additional_effect_takes_the_level_of_the_gem(snap):
    # the explosion skill is Attack Chaos, the Herald also has the Herald type: a stat worded for Herald gems reaches both
    stats = [("n", "herald_skill_gem_level_+", 1)]
    herald, explosion = granted.resolve(snap, "node/777", 70, stats=stats, supports=[("ChaosMasteryPlayer", 1)])
    assert (herald.level, explosion.level) == (20, 20)
    assert (explosion.role, explosion.bonus, explosion.base_level, explosion.bonus_rows) == ("additional", 2, 18, herald.bonus_rows)
    # supports are checked on the primary skill; an additional effect that does not itself fit does not refuse
    t = tables()
    t["ActiveSkills"][1] = {**t["ActiveSkills"][1], "ActiveSkillTypes": [TID["Attack"]]}
    assert [g.level for g in granted.resolve(gs.build(t, CSD), "node/777", 70, supports=[("ChaosMasteryPlayer", 1)])] == [19, 19]


def test_support_level_stat_that_depends_on_other_supports_refuses():
    t = tables()
    t["GrantedEffectStatSets"][2] = {"ConstantStats": [SID["supported_active_skill_gem_level_+_if_no_other_supports"]],
                                     "ConstantStatsValues": [1]}
    with pytest.raises(ValueError, match="depends on the other supports"):
        granted.resolve(gs.build(t, CSD), "node/777", 70, supports=[("ChaosMasteryPlayer", 1)])


def test_several_primaries_with_an_additional_effect_are_refused():
    t = tables()
    t["SkillGems"][0] = {**t["SkillGems"][0], "GemEffects": [0, 2]}
    t["GemEffects"][1] = {"Id": "Second", "GrantedEffect": 3, "AdditionalGrantedEffects": [], "SupportText": ""}
    with pytest.raises(ValueError, match="several primary effects"):
        granted.resolve(gs.build(t, CSD), "node/777", 80)


# ---------------------------------------------------------------- exposure to the models

def test_models_run_at_the_resolved_level(snap):
    from pob2opt.combat.damage_replay import HitRequest
    from pob2opt.combat.timed_replay import TimedRequest
    from pob2opt.evaluation import client_score as cs

    herald = granted.level_of(snap, "HeraldPlayer", "node/777", 70, stats=[("n", "chaos_skill_gem_level_+", 1)])
    req = herald.hit_request(supports=(("S", 1),))
    assert isinstance(req, HitRequest) and (req.skill, req.level, req.target, req.supports) == ("HeraldPlayer", 19, "target", (("S", 1),))
    timed = herald.timed_request("action", "attack", speed_pct=110)
    assert isinstance(timed, TimedRequest) and (timed.level, timed.kind, timed.speed_pct) == (19, "attack", 110)
    build = cs.Build("Monk", 70, "Main", 5, supports=(("Sup", 1),))
    mine = herald.scored_build(build)
    assert (mine.skill, mine.skill_level, mine.supports, mine.level) == ("HeraldPlayer", 19, (), 70)
    assert herald.scored_build(build, supports=[("X", 2)]).supports == (("X", 2),)
    assert build.skill == "Main"  # the build itself is unchanged
    assert herald.base_values(snap)["float"] == {"decay_per_hit": 99}  # base values of level 19
    assert herald.as_dict()["bonus_rows"] == [["n", "chaos_skill_gem_level_+", 1]]


def test_item_level_comes_from_the_mod_value():
    t = tables()
    t["Mods"] = t["Mods"] + [{"Id": "ItemGrantsBoltL7", **{f"Stat{k}": None for k in range(1, 9)},
                              "Stat1": SID["grants_bolt_level"], "Stat1Value": [7, 7]}]
    t["ModGrantedSkills"] = t["ModGrantedSkills"] + [{"Mod": 1, "Skill": 2}]
    snap = {**gs.build(t, CSD), "sources": {"steam_build": "0"}}
    assert gs.grants_of(snap, "mod/ItemGrantsBolt")[0]["level"] is None
    assert gs.grants_of(snap, "mod/ItemGrantsBoltL7")[0]["level"] == 7
    assert granted.level_of(snap, "BoltPlayer", "mod/ItemGrantsBoltL7", 99).base_level == 7
    assert granted.level_of(snap, "BoltPlayer", "mod/ItemGrantsBoltL7", 99, source_level=9).base_level == 9  # override
    with pytest.raises(ValueError):  # a mod with no level in the client still needs one
        granted.resolve(snap, "mod/ItemGrantsBolt", 80)
    for bad in ([7, 8], [0, 0], None):
        t["Mods"][1]["Stat1Value"] = bad
        with pytest.raises(ValueError):
            gs.build(t, CSD)


def test_level_mods_outside_mod_granted_skills_link_by_skill_name_when_unique():
    t = tables()
    stats = {f"Stat{k}": None for k in range(1, 9)}
    t["Mods"] = t["Mods"] + [{"Id": "LinkedByName", **stats, "Stat1": SID["grants_bolt_level"], "Stat1Value": [12, 12]},
                             {"Id": "NoSuchSkill", **stats, "Stat1": SID["grants_nothing_level"], "Stat1Value": [5, 5]}]
    snap = {**gs.build(t, CSD), "sources": {"steam_build": "0"}}
    got = gs.grants_of(snap, "mod/LinkedByName")
    assert len(got) == 1 and got[0]["level"] == 12 and got[0]["link"] == "name"
    assert [e["effect_id"] for e in got[0]["effects"]] == ["BoltPlayer"]
    assert gs.grants_of(snap, "mod/NoSuchSkill") == []
    assert granted.level_of(snap, "BoltPlayer", "mod/LinkedByName", 99).base_level == 12
    # a second effect with the same name makes the match ambiguous: no link
    t["GrantedEffects"] = t["GrantedEffects"] + [{"Id": "Bolt", "IsSupport": False, "ActiveSkill": None, "StatSet": 3,
                                                   "AdditionalStatSets": [], "AllowedActiveSkillTypes": [],
                                                   "ExcludedActiveSkillTypes": []}]
    t["GemEffects"] = t["GemEffects"] + [{"Id": "Bolt2", "GrantedEffect": 4, "AdditionalGrantedEffects": [], "SupportText": ""}]
    t["SkillGems"] = t["SkillGems"] + [{"BaseItemType": 2, "GemEffects": [3], "ItemExperienceType": 0, "Tier": 0,
                                        "GlobalSkillLevelStat": None, **PERCENT}]
    assert gs.grants_of({**gs.build(t, CSD), "sources": {"steam_build": "0"}}, "mod/LinkedByName") == []
