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
    assert LS["sources"]["steam_build"] == "27491293" and LS["schema"] == minion_links.SCHEMA
    with pytest.raises(ValueError):
        minion_links.load(LS, "0" * 64)


def test_display_type_key_resolves_ancestral_warrior_only():
    assert LINKS.resolve("SummonAncestralWarriorPlayer") == minion_links.Link(ANCESTRAL, "display_type")
    assert LINKS.display_types == {31: ANCESTRAL}
    # 1, 2, 8 and 20 are display groups: the executable returns 0 for a value with no row
    for skill in ("RaiseZombiePlayer", "SummonSkeletalWarriorsPlayer", "SummonInfernalHoundPlayer", "RagingSpiritsPlayer"):
        assert LINKS.rule_of(skill) is None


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
        LINKS.resolve("RaiseZombiePlayer")
    assert LINKS.resolve("RaiseZombiePlayer", declared=ZOMBIE) == minion_links.Link(ZOMBIE, "declared")
    assert LINKS.resolve("SummonAncestralWarriorPlayer", declared=ZOMBIE).variety == ZOMBIE
    with pytest.raises(ValueError, match="unknown minion skill"):
        LINKS.resolve("NoSuchSkill")


def test_player_summon_skills_resolved_and_unresolved_are_counted():
    summon = [i for i, s in LINKS.skills.items() if s.summon]
    assert len(summon) == 62
    resolved = sorted(i for i in summon if LINKS.rule_of(i))
    assert resolved == ["DeadRingerPlayer", "SummonAncestralWarriorPlayer", "SummonSpectrePlayer"]
    assert len(LINKS.unresolved()) == 59 and "RaiseZombiePlayer" in LINKS.unresolved()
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
    for r in rows.values():
        if "agrees" in r:
            assert r["agrees"]
    # the varieties the minion tests declare are among PoB's numeric candidates
    for skill, variety in (("RaiseZombiePlayer", ZOMBIE), ("RagingSpiritsPlayer", V + "RagingSpirit/RagingSpiritPlayerSummoned"),
                           ("UnearthPlayer", V + "SkeletalConstruct/BoneConstructPlayerSummoned"),
                           ("RavenousSwarmPlayer", V + "Daemon/RavenousSwarmPlayer/RavenousSwarmPlayerSummoned"),
                           ("WolfPackPlayer", V + "Wolves/WolfCompanionPlayerSummoned"),
                           ("RhoaMountPlayer", V + "RhoaPlayerSummoned/RhoaPlayerSummoned")):
        assert any(variety in c for c in rows[skill]["candidates"].values()), skill
