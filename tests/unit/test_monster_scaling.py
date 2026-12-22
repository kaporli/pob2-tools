"""Calculated monster armour and evasion (#388). Expected numbers: the client's formula by hand (docs/evidence/CLIENT-DIFF-388/README.md)."""
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import client_constants_fixture as cc  # noqa: E402
from test_client_score import monsters  # noqa: E402
from workload_fixtures import client_data, monsters as wl_monsters, varieties  # noqa: E402

from pob2opt.catalog import monster_scaling as ms, monster_stats  # noqa: E402
from pob2opt.combat import enemy_presets  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import workloads as w  # noqa: E402

SNAP = {"schema": ms.SCHEMA, "sources": {}, "constants": {
    "MonsterArmourBase": [2, 1], "MonsterArmourIncremental": [7, 4], "MonsterArmourStrengthRatioMultiplier": [3, 1],
    "MonsterArmourImprovement": [450, 100], "MonsterEvasionBase": [18, 1], "MonsterEvasionIncremental": [6, 1],
    "MonsterEvasionDexterityRatioMultiplier": [2, 1], "MonsterEvasionImprovement": [75, 100]}}
PAIR = SNAP, content_hash(SNAP)
S = ms.load(*PAIR)


def test_the_rating_of_a_level_and_a_type():
    # level 82: b = trunc(143.5 + 2) = 145, g = trunc(100 x 1.045^82) = 3694; 3694 x 145 / 100 = 5356
    assert ms.rating(S, "armour", 82) == 5356 and ms.rating(S, "evasion", 82) == 938
    assert ms.rating(S, "armour", 100) == 14439 and ms.rating(S, "evasion", 100) == 1303
    # the ratio is added: 50 armour is 150% of b on top, 217 + 145 = 362
    assert ms.rating(S, "armour", 82, 50) == 3694 * 362 // 100 == 13372
    assert ms.rating(S, "evasion", 82, 50) == 184 * (510 + 510) // 100 == 1876


def test_the_float_decides_level_80():
    # 1.045^80 x 100 is 3383.01, the client's 32 bit power gives 3382.9985: truncated to 3382
    assert ms.rating(S, "armour", 80) == 3382 * 142 // 100


def test_wrong_input_is_refused():
    with pytest.raises(ValueError, match="stale"):
        ms.load(SNAP, "0" * 64)
    bad = {**SNAP, "constants": {**SNAP["constants"], "MonsterArmourBase": [2, 0]}}
    with pytest.raises(ValueError, match="armour"):
        ms.load(bad, content_hash(bad))
    for args in (("life", 1), ("armour", 0), ("armour", 101), ("armour", 5, -1), ("armour", True)):
        with pytest.raises(ValueError):
            ms.rating(S, *args)


def test_the_preset_and_the_workload_are_opt_in():
    levels = monster_stats.load(*monsters())
    plain, mine = enemy_presets.natural(levels, cc.RULES, 50), enemy_presets.calculated(levels, cc.RULES, 50, S, 50, 0)
    assert (mine.enemy.armour, mine.enemy.evasion) == (ms.rating(S, "armour", 50, 50), ms.rating(S, "evasion", 50))
    assert mine.stats.accuracy == plain.stats.accuracy and plain.enemy.armour == levels[50].armour
    data, wl = w.load_data(wl_monsters(), varieties(), PAIR), w.WORKLOADS_3[0]
    kind = data.tables.types[w.variety(wl, data).type]
    enemy = w.preset(wl, data, cc.RULES).enemy
    level = wl.value("monster_level")
    assert enemy.armour == ms.rating(S, "armour", level, kind["armour"]) and enemy.evasion == ms.rating(S, "evasion", level, kind["evasion"])
    old = w.preset(wl, client_data(), cc.RULES).enemy
    assert old.armour == data.levels[level].armour and old.resistances == enemy.resistances
