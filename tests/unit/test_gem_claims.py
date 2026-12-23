"""What the coverage map counts for the gem level model (#373)."""
import json

import pytest

from pob2opt.catalog.gem_levels import PINNED_HASH
from pob2opt.combat import gem_levels as gl
from pob2opt.evaluation import gem_claims as gc

SUP_MINION = "supported_minion_skill_gem_level_+"
REC = {
    "stats": {"spell": {"gems": 3, "scored": 3, "by": {"main skill": 3}}, "fire": {"gems": 9, "scored": 4, "by": {"main skill": 3, "buff skill": 1}}, "sword": {"gems": 1, "scored": 1, "by": {"main skill": 1}}, "trap": {"gems": 4, "scored": 2, "by": {"deployed skill": 2}},
              "mark": {"gems": 4, "scored": 0, "by": {}}, "bow": {"gems": 0, "scored": 0, "by": {}},
              gl.CORRUPTED: {"gems": 3, "scored": 3, "by": {"main skill": 3}}, gl.JEWEL_LEVEL: {"gems": 2, "scored": 1, "by": {"main skill": 1}},
              "supported_fire": {"gems": 1, "scored": 1, "by": {"main skill": 1}}, SUP_MINION: {"gems": 6, "scored": 1, "by": {"main skill": 1}}},
    "sources": {"spell": ["mod/A", "X", "moves"], gl.CORRUPTED: ["mod/B", "X", "moves"], "sword": ["node/9", "X", "no score number moves"]},
    "quality": {"a": {"gems": 5, "scored": 2, "read": True}, "b": {"gems": 4, "scored": 6, "read": False}, "c": {"gems": 3, "scored": 0, "read": True}},
    "supports": {"SupFire": ["supported_fire"], "SupMinion": [SUP_MINION], "SupStill": ["supported_fire"], "SupAll": [gl.SUPPORT_QUALITY]},
    "support_sources": {"SupFire": ["X", "moves"], "SupMinion": ["X", "moves"], "SupStill": ["X", "no score number moves"]},
    "grants": {"node/1": [["A", "modeled", ""]], "mod/M": [["A", "declared", ""]], "node/2": [["B", "", "no hit"]],
               "base/x": [["A", "modeled", ""], ["B", "", "no hit"]], "node/3": [["T", "deployed", ""]]}}


def test_stats_count_by_how_their_gems_are_scored():
    got = {k: v[0] for k, v in gc.stat_claims(REC).items()}
    assert got["spell"] == "modeled" and got["trap"] == got["mark"] == "partial" and "bow" not in got and "supported_fire" not in got
    assert got[gl.CORRUPTED] == "modeled_declared"  # the build record does not say which gems are corrupted
    assert gc.stat_claims(REC)["fire"] == ("partial", gc.READER, "scored for 4 of 9 gems")  # modeled by itself once all nine are scored
    assert gc.stat_claims(REC)["sword"] == ("partial", gc.READER, "no real source of it moves the score (node/9: no score number moves)")
    assert got[gl.LINEAGE] == got[gl.SLOTS] == "partial"
    assert got[gl.JEWEL_LEVEL] == got[gl.JEWEL_SKILL] == "partial"  # unique jewels are refused by the jewel reader
    assert got[gl.QUALITY] == "partial" and "reads 1 of 3 quality stats, on 2 of the 12" in gc.stat_claims(REC)[gl.QUALITY][2]


def test_supports_and_grants():
    sup = gc.support_claims(REC)
    assert sup["SupFire"]["supported_fire"][0] == "modeled" and sup["SupStill"]["supported_fire"][0] == "partial"
    assert sup["SupMinion"][SUP_MINION][0] == sup["SupAll"][gl.SUPPORT_QUALITY][0] == "partial"
    assert {k: v[0] for k, v in gc.grant_claims(REC).items()} == {
        "node/1": "modeled", "mod/M": "modeled_declared", "node/2": "missing", "base/x": "partial", "node/3": "partial"}


def test_a_record_of_another_snapshot_is_refused(tmp_path):
    f = tmp_path / "reach.json"
    f.write_text(json.dumps({"pins": {"gems": "0"}}), encoding="utf-8")
    with pytest.raises(ValueError):
        gc.load(f)


def test_the_committed_record_is_current():
    rec = gc.load()
    assert rec["pins"]["gems"] == PINNED_HASH and gc.stat_claims(rec)["spell_skill_gem_level_+"][0] == "partial"
