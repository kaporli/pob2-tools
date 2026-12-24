"""Skill to variety link of the minion model (#356): the rules the client holds, the declared override and the PoB oracle record.
Values come from the committed client snapshots (docs/evidence/MINIONS)."""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

from pob2opt.catalog import minion_links, minion_stats  # noqa: E402
from pob2opt.combat import minions as mn  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

EVIDENCE = ROOT / "docs/evidence/MINIONS"
LS = json.loads((EVIDENCE / "links.json").read_text(encoding="utf-8"))
LINKS = minion_links.load(LS, content_hash(LS))
SNAPSHOT = json.loads((EVIDENCE / "snapshot.json").read_text(encoding="utf-8"))
DATA = minion_stats.load(SNAPSHOT, content_hash(SNAPSHOT))
V = "Metadata/Monsters/"
ANCESTRAL = V + "FallenKarui/PlayerSummoned/AncestralWarriorPlayerSummoned_"
ZOMBIE = V + "Zombies/PlayerSummoned/PlayerSummonedZombie_"


def test_snapshot_is_the_pinned_client_build():
    assert LS["sources"]["steam_build"] == "27615557" and LS["schema"] == minion_links.SCHEMA
    with pytest.raises(ValueError):
        minion_links.load(LS, "0" * 64)


def test_display_type_key_resolves_ancestral_warrior_only():
    assert LINKS.resolve("SummonAncestralWarriorPlayer") == minion_links.Link(ANCESTRAL, "display_type")
    assert LINKS.display_types == {31: ANCESTRAL}
    # 1, 2, 8 and 20 are display groups: the executable returns 0 for a value with no row
    for skill in ("RaiseZombiePlayer", "SummonSkeletalWarriorsPlayer", "SummonInfernalHoundPlayer", "RagingSpiritsPlayer"):
        assert LINKS.rule_of(skill) == "art_variation"


def test_the_art_row_names_the_minion_of_a_skill():
    assert LINKS.resolve("RaiseZombiePlayer") == minion_links.Link(ZOMBIE, "art_variation")
    # one row holds the eight skeleton skills and their minions in the same order
    for skill, name in (("SummonSkeletalWarriorsPlayer", "SkeletonWarrior"), ("SummonSkeletalSnipersPlayer", "SkeletonArcher"),
                        ("SummonSkeletalClericsPlayer", "SkeletonCleric"), ("SummonSkeletalReaversPlayer", "SkeletonReaver")):
        assert name in LINKS.resolve(skill).variety
    assert LINKS.resolve("SummonFireDjinnPlayer").variety == V + "MarakethTimeDjinn/FireDjinn"
    # a class dependent minion keeps its class rule, a placeholder skill has none
    assert LINKS.skill("DeadRingerPlayer").art_variety is None and LINKS.rule_of("SummonBloodboundCourtesanPlayer") is None
    assert all(DATA.variety_of(i) == s.art_variety for i, s in LINKS.skills.items() if s.art_variety)


def tables(art, skills=("A", "B"), names=("A", "B"), minion_type=None):
    """Tables of one art row for two summon skills."""
    return {"MinionType": [{"Id": "DeadRinger"}], "ActiveSkillType": [{"Id": "CreatesMinion"}],
            "MonsterVarietiesArtVariations": [{"Id": "x", "MonsterVarietiesKeys": [7]}, {"Id": "y", "MonsterVarietiesKeys": [8]},
                                              {"Id": "y", "MonsterVarietiesKeys": [9]}],
            "SkillArtVariations": [{"Id": "s", "ActiveSkill": [0, 1], "MonsterVarieties": art}],
            "ActiveSkills": [{"Id": n, "DisplayedName": m, "ActiveSkillTypes": [0]} for n, m in zip(skills, names)],
            "GrantedEffects": [{"IsSupport": False, "ActiveSkill": k, "MinionType": minion_type} for k in (0, 1)]}


def test_an_art_row_is_read_by_position_or_for_all_its_skills():
    link = minion_stats.linked_varieties
    assert link(tables([0, 1])) == {0: 7, 1: 8} and link(tables([0])) == {0: 7, 1: 7} and link(tables([])) == {}
    assert link(tables([0, 1], names=("[DNT] A", "B"))) == {1: 8} and link(tables([0, 1], minion_type=0)) == {}
    with pytest.raises(ValueError, match="3 minion art rows for 2 skills"):
        link(tables([0, 1, 1]))
    with pytest.raises(ValueError, match="not the base art row"):
        link(tables([2]))


def test_variety_hash_is_the_monster_variety_hash16():
    for skill, variety in (("SummonSpectreRogueExileWitch1_1", "TitanWalker/TitanWalker"),
                           ("SummonSpectreRogueExileWitch1_2", "PitifulFabrications/PitifulFabrication01"),
                           ("SummonSpectreRogueExileWitch1_3", "PitifulFabrications/PitifulFabrication02"),
                           ("SummonSpectreRogueExileWitch2_1", "SandLeaper02/DesertLeaper1_"),
                           ("SummonBeastRogueExileHuntress2", "Quadrilla/Quadrilla")):
        assert LINKS.resolve(skill) == minion_links.Link(V + variety, "variety_hash")
        assert len(LINKS.skill(skill).hash_varieties) == 1


def test_character_class_rule_needs_the_class():
    link = LINKS.resolve("DeadRingerPlayer", character_class="Witch")
    assert link.rule == "character_class" and link.variety.endswith("DeadRingerWitch")
    assert len({LINKS.resolve("DeadRingerPlayer", character_class=c).variety for c in LINKS.classes["DeadRinger"]}) == 12
    with pytest.raises(ValueError, match="class"):
        LINKS.resolve("DeadRingerPlayer")
    with pytest.raises(ValueError, match="no DeadRinger variety"):
        LINKS.resolve("DeadRingerPlayer", character_class="Nobody")


def test_spectre_goes_through_the_override_table_when_it_has_a_row():
    (monster, spectre), = [(m, s) for m, s in LINKS.spectre_overrides.items() if m.endswith("SkeletonProwlerDead")]
    assert LINKS.resolve("SummonSpectrePlayer", monster=monster) == minion_links.Link(spectre, "spectre_override")
    other = V + "Spiker/Spiker"
    assert other not in LINKS.spectre_overrides  # a row with no spectre is no override
    assert LINKS.resolve("SummonSpectrePlayer", monster=other).variety == other
    with pytest.raises(ValueError, match="declare"):
        LINKS.resolve("SummonSpectrePlayer")


def test_declared_is_the_override_and_unlinked_skills_need_it():
    with pytest.raises(ValueError, match="no skill to variety link"):
        LINKS.resolve("SummonBeastPlayer")
    assert LINKS.resolve("RaiseZombiePlayer", declared=ZOMBIE) == minion_links.Link(ZOMBIE, "declared")
    assert LINKS.resolve("SummonAncestralWarriorPlayer", declared=ZOMBIE).variety == ZOMBIE
    with pytest.raises(ValueError, match="unknown minion skill"):
        LINKS.resolve("NoSuchSkill")


def test_player_summon_skills_resolved_and_unresolved_are_counted():
    summon = [i for i, s in LINKS.skills.items() if s.summon]
    assert len(summon) == 62
    by_rule = {}
    for i in summon:
        by_rule.setdefault(LINKS.rule_of(i), []).append(i)
    assert len(by_rule["art_variation"]) == 45 and by_rule["character_class"] == ["DeadRingerPlayer"]
    assert by_rule["display_type"] == ["SummonAncestralWarriorPlayer"] and by_rule["spectre_override"] == ["SummonSpectrePlayer"]
    assert LINKS.unresolved() == sorted(by_rule[None]) == [
        "AncestralSpiritsPlayer", "BloodstalkerPlayer", "CurtainCallPlayer", "DuplicityPlayer", "GraveCommandPlayer", "IntoTheShadowsPlayer",
        "ShadowAssaultPlayer", "ShadowExtractionPlayer", "ShadowstepPlayer", "ShroudPlayer", "SoulCrystalPlayer", "SummonBeastPlayer",
        "SummonBloodboundCourtesanPlayer", "TameBeastPlayer"]
    assert LS["not_wired"] and "MercenaryCompanionVarieties" in LS["not_wired"]


def test_minion_model_takes_the_resolved_or_declared_variety():
    assert mn.resolve_variety(DATA, LINKS, "SummonAncestralWarriorPlayer").variety == ANCESTRAL
    assert mn.resolve_variety(DATA, LINKS, "RaiseZombiePlayer", declared=ZOMBIE).rule == "declared"
    with pytest.raises(ValueError, match="not a player summoned variety"):
        mn.resolve_variety(DATA, LINKS, "SummonSpectreRogueExileWitch1_1")


def test_pob_names_agree_with_the_client_where_both_name_a_minion():
    ev = json.loads((EVIDENCE / "varieties.json").read_text(encoding="utf-8"))
    assert ev["snapshot"] == content_hash(SNAPSHOT) and ev["links"] == content_hash(LS)
    rows = {r["skill"]: r for r in ev["rows"]}
    assert len(rows) == 33
    assert sum("agrees" in r for r in rows.values()) == 28 and all(r["agrees"] for r in rows.values() if "agrees" in r)
    # the varieties the minion tests declare are among PoB's numeric candidates
    for skill, variety in (("RaiseZombiePlayer", ZOMBIE), ("RagingSpiritsPlayer", V + "RagingSpirit/RagingSpiritPlayerSummoned"),
                           ("UnearthPlayer", V + "SkeletalConstruct/BoneConstructPlayerSummoned"),
                           ("RavenousSwarmPlayer", V + "Daemon/RavenousSwarmPlayer/RavenousSwarmPlayerSummoned"),
                           ("WolfPackPlayer", V + "Wolves/WolfCompanionPlayerSummoned"),
                           ("RhoaMountPlayer", V + "RhoaPlayerSummoned/RhoaPlayerSummoned")):
        assert any(variety in c for c in rows[skill]["candidates"].values()), skill
