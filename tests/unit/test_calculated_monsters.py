"""Calculated monster armour and evasion in the enemy preset and the workloads (#388). The formula has its tests with `monster_base`."""
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import client_constants_fixture as cc  # noqa: E402
from test_client_score import monsters  # noqa: E402
from workload_fixtures import client_data, monsters as wl_monsters, varieties  # noqa: E402

from pob2opt.catalog import monster_base, monster_stats  # noqa: E402
from pob2opt.combat import enemy_presets  # noqa: E402
from pob2opt.evaluation import workloads as w  # noqa: E402

RAW = {"armour_base": [2, 1], "armour_incremental": [7, 4], "armour_multiplier": [3, 1], "armour_improvement": [450, 100],
       "evasion_base": [18, 1], "evasion_incremental": [6, 1], "evasion_multiplier": [2, 1], "evasion_improvement": [75, 100],
       "energy_shield_share": [100, 1]}
BASE = monster_base.load(RAW)


def test_the_preset_takes_the_calculated_values():
    levels = monster_stats.load(*monsters())
    plain, mine = enemy_presets.natural(levels, cc.RULES, 50), enemy_presets.calculated(levels, cc.RULES, 50, BASE, 50, 0)
    # b = 89, growth 1.045^50 = 9.03, ratio 50 x 3: 903 x (133 + 89) / 100; evasion b = 318, growth 1.45
    assert (mine.enemy.armour, mine.enemy.evasion) == (903 * 222 // 100, 145 * 318 // 100)
    assert mine.stats.accuracy == plain.stats.accuracy and plain.enemy.armour == levels[50].armour


def test_the_workload_reads_the_type_of_its_variety():
    data, wl = w.load_data(wl_monsters(), varieties(), RAW), w.WORKLOADS_3[0]
    kind, level = data.tables.types[w.variety(wl, data).type], wl.value("monster_level")
    enemy, old = w.preset(wl, data, cc.RULES).enemy, w.preset(wl, client_data(), cc.RULES).enemy
    assert enemy.armour == BASE.armour(level, kind["armour"]) and enemy.evasion == BASE.evasion(level, kind["evasion"])
    assert old.armour == data.levels[level].armour and old.resistances == enemy.resistances
